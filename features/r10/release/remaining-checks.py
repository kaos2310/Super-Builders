#!/usr/bin/env python3
"""Read-only checks on exact candidate artifacts; never load/run device binaries."""
import argparse, hashlib, io, json, re, struct, tempfile, zipfile
from pathlib import Path, PurePosixPath
import importlib.util

def load(name, path):
    s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(data): return hashlib.sha256(data).hexdigest()
def req(cond,msg):
    if not cond: raise AssertionError(msg)

def zip_members(z):
    req(z.testzip() is None,'ZIP CRC failure')
    files={}
    for i in z.infolist():
        p=PurePosixPath(i.filename)
        req(not p.is_absolute() and '..' not in p.parts and '\\' not in i.filename,'unsafe ZIP path')
        if i.is_dir(): continue
        req(i.filename not in files,'duplicate ZIP path')
        req((i.external_attr>>16)&0o170000!=0o120000,'ZIP symlink')
        files[i.filename]=z.read(i)
    return files

def body(text, anchor):
    start=text.index(anchor); end=text.index('\n}\n',start)+3;return text[start:end]

def source_checks(f):
    rd=f['fs/readdir.c'].decode();zm=f['fs/zeromount.c'].decode();mm=f['fs/proc/task_mmu.c'].decode();h=f['include/linux/zeromount.h'].decode()
    r={}
    for name,anchor in [('getdents64','SYSCALL_DEFINE3(getdents64,'),('native_getdents','SYSCALL_DEFINE3(getdents,'),('compat_getdents','COMPAT_SYSCALL_DEFINE3(getdents,')]:
        b=body(rd,anchor)
        r[name]={'injection_hook_present':'zeromount_inject_dents' in b,'empty_read_only':bool(re.search(r'error == 0\s*&&\s*!buf.prev_reclen',b)),'uses_callback_cursor':'void __user *cursor = dirent' in b}
    r['map_metadata_hook_present']='zeromount_spoof_mmap_metadata(' in body(mm,'show_map_vma(struct seq_file')
    inject=body(zm,'void zeromount_inject_dents_common(')
    # Detect the exact current injection loop, rather than unrelated RCU readers.
    start=inject.index('list_for_each_entry_rcu(zm_child');end=inject.index('rcu_read_unlock();',start)
    r['usercopy_inside_rcu']=bool(re.search(r'\b(?:put_user|copy_to_user)\s*\(',inject[start:end]))
    r['native_record_align_4']=bool(re.search(r'offsetof\(struct linux_dirent, d_name\).*?,\s*4\)',inject))
    r['compat_record_layout_defined']=bool(re.search(r'struct\s+compat_linux_dirent\s*\{',zm))
    magic=int(re.search(r'#define\s+ZEROMOUNT_MAGIC_POS\s+(0x[0-9a-fA-F]+)',h).group(1),16)
    r['magic_pos_fits_compat_u32']=magic<=0xffffffff
    # ARM64 native record uses two 64-bit words, u16 width; compat uses two u32.
    # Check every legal filename length, including alignment-sensitive ones.
    align=lambda n,a:(n+a-1)//a*a
    r['native_record_length_mismatch_count']=sum(align(18+n+2,4)!=align(18+n+2,8) for n in range(1,256)) if r['native_record_align_4'] else 0
    r['kernel_source_parity_passed']=all(r[n]['injection_hook_present'] and r[n]['empty_read_only'] for n in ('getdents64','native_getdents','compat_getdents')) and r['map_metadata_hook_present'] and not r['usercopy_inside_rcu'] and not r['native_record_length_mismatch_count'] and r['compat_record_layout_defined'] and r['magic_pos_fits_compat_u32']
    return r

def normalize(n):return PurePosixPath(n).name

def historical_imports(data):
    """Diagnostic-only reader; does not change the strict original-stock ABI gate."""
    req(len(data)>=64 and data[:6]==b"\x7fELF\x02\x01" and struct.unpack_from('<HH',data,16)==(1,183),'not ARM64 ET_REL')
    off=struct.unpack_from('<Q',data,40)[0];es,n,idx=struct.unpack_from('<HHH',data,58)
    req(es==64 and 0<idx<n and off+es*n<=len(data),'ELF section bounds')
    secs=[struct.unpack_from('<IIQQQQIIQQ',data,off+i*es) for i in range(n)]
    def payload(i):
        x=secs[i];req(x[1]!=8 and x[4]+x[5]<=len(data),'section payload bounds');return data[x[4]:x[4]+x[5]]
    names=payload(idx)
    def label(x):
        req(x<len(names) and b'\0' in names[x:],'section name bounds');return names[x:].split(b'\0',1)[0].decode('ascii')
    labels=[label(x[0]) for x in secs];req('.modinfo' in labels and '__versions' in labels,'no modversion metadata')
    vermagic=[x.decode('ascii').split('=',1)[1] for x in payload(labels.index('.modinfo')).split(b'\0') if x.startswith(b'vermagic=')];req(len(vermagic)==1,'ambiguous vermagic')
    table=payload(labels.index('__versions'));req(len(table)>0 and len(table)%64==0,f'bad CRC table length: {len(table)} bytes')
    imports={}
    for i in range(0,len(table),64):
        crc=struct.unpack_from('<Q',table,i)[0];raw=table[i+8:i+64];req(crc<=0xffffffff and b'\0' in raw,'CRC value or name bounds')
        name=raw.split(b'\0',1)[0].decode('ascii');req(re.fullmatch(r'[A-Za-z0-9_.$]+',name) and name not in imports,'invalid or duplicate symbol');imports[name]=crc
    req('module_layout' in imports,'missing module_layout')
    return vermagic[0], imports

def module_checks(outer, linked, work, abi):
    kernel,_=abi.read_symvers(linked); results={}
    for path,blob in outer.items():
        if not path.endswith('.zip'):continue
        with zipfile.ZipFile(io.BytesIO(blob)) as z:f=zip_members(z)
        req('build-manifest.json' in f and 'SHA256SUMS' in f and 'customize.sh' in f,'incomplete module ZIP')
        manifest=json.loads(f['build-manifest.json']);req(manifest['firmware']=='S928BXXS6EZL1' and manifest['sukisu_version']==35204 and manifest['susfs_version']=='v2.4.0','module identity')
        verified=set()
        for line in f['SHA256SUMS'].decode().splitlines():
            digest,n=line.split('  ',1);req(n in f and sha(f[n])==digest,'module checksum failure: '+n);verified.add(n)
        req(set(f)-{'SHA256SUMS','COMPAT-SHA256SUMS'}==verified,'incomplete module checksums')
        script=f['customize.sh'].decode().splitlines(); first_action=next(x.strip() for x in script if x.strip() and not x.lstrip().startswith('#'))
        blocked=first_action.startswith('abort "R10 EZL1: CI candidate only;')
        req(blocked,'unreleased module installer is not blocked before mutation')
        elf=[]; lkms=[]
        # Unpack only nested ZIPs with candidate artifacts; never execute a binary.
        queue=[(n,b,0) for n,b in f.items()]
        while queue:
            name,data,level=queue.pop()
            if data.startswith(b'\x7fELF') and len(data)>=64:
                machine=struct.unpack_from('<H',data,18)[0]
                typ=struct.unpack_from('<H',data,16)[0]
                elf.append({'file':name,'machine':machine,'elf_type':typ,'sha256':sha(data)})
            if name.endswith(('.ko','.ko.gz','.ko.xz','.ko.zst')):
                target=work/normalize(name);target.write_bytes(data)
                report={'file':name,'sha256':sha(data)}
                try:
                    imports,_,version=abi.read_module(target);report['vermagic']=version;report['imports']=len(imports)
                    report['missing_from_linked_kernel']=[n for n in sorted(imports) if n not in kernel]
                    report['changed_linked_crc']=[n for n,c in sorted(imports.items()) if n in kernel and kernel[n]!=c]
                    report['linked_crc_only_passed']=not(report['missing_from_linked_kernel'] or report['changed_linked_crc'])
                except Exception as e:report.update(strict_release_identity_error=str(e),linked_crc_only_passed=False)
                # Other kernel families are bundled references, not R10 candidates.
                report['r10_kernel_family_candidate']=normalize(name)=='nuke-android14-6.1.ko'
                if report['r10_kernel_family_candidate']:
                    try:
                        vermagic,imports=historical_imports(data)
                        missing=sorted(n for n in imports if n not in kernel)
                        changed=[{'symbol':n,'module_crc':f'0x{c:08x}','linked_crc':f'0x{kernel[n]:08x}'} for n,c in sorted(imports.items()) if n in kernel and kernel[n]!=c]
                        report['historical_binary_diagnostic']={'vermagic':vermagic,'import_count':len(imports),'matching_crc_count':len(imports)-len(missing)-len(changed),'missing_symbols':missing,'changed_crc':changed,'all_import_crcs_match':not(missing or changed),'does_not_override_exact_release_identity':True}
                    except Exception as err:report['historical_binary_diagnostic']={'error':str(err)}
                lkms.append(report);target.unlink()
            if level<2 and name.endswith('.zip') and data.startswith(b'PK\x03\x04'):
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    req(sum(x.file_size for x in z.infolist())<250000000,'unexpected nested archive size')
                    for n,b in zip_members(z).items():queue.append((name+'!/'+n,b,level+1))
        results[manifest['module_id']]={'zip_sha256':sha(blob),'checksum_files_verified':len(verified),'installer_blocked':blocked,'native_binary_inventory':elf,'all_native_elf_arm64':all(x['machine']==183 for x in elf),'lkm_inventory':lkms,'native_core_rebuilt':manifest['native_core_rebuilt'],'reference_lkm_rebuilt':manifest['reference_lkm_rebuilt'],'device_module_installation_tested':False}
    req(set(results)=={'ReSuSFS','meta-zeromount'},'both module candidates are required')
    return results

def fixtures(ex,abi,work):
    def failure(fn):
        try:fn()
        except (RuntimeError, ValueError, AssertionError, struct.error): return True
        return False
    def cpio(name,data,mode):
        nm=name.encode()+b'\0';p=b'070701'+b''.join(f'{x:08x}'.encode() for x in [1,mode,0,0,1,0,len(data),0,0,0,0,len(nm),0]);p+=nm+b'\0'*((-len(p)-len(nm))%4);return p+data+b'\0'*((-len(data))%4)
    # Fixture values are synthetic, NEVER accepted as actual firmware evidence.
    orig=b'X'*1024;odin=work/'fixture.tar.md5';odin.write_bytes(orig+hashlib.md5(orig).hexdigest().encode()+b'  fixture.tar\n')
    good_odin=ex.verify_odin(odin)==hashlib.md5(orig).hexdigest();odin.write_bytes(b'Y'+odin.read_bytes()[1:]);bad_odin=failure(lambda:ex.verify_odin(odin))
    archive=cpio('lib/modules/test.ko',b'synthetic',0o100644)+cpio('TRAILER!!!',b'',0)
    dst=work/'cpio-output';dst.mkdir();good_cpio=ex.extract_newc(archive,dst)==1 and (dst/'lib/modules/test.ko').read_bytes()==b'synthetic'
    bad_cpio=failure(lambda:ex.extract_newc(cpio('../test.ko',b'bad',0o100644)+cpio('TRAILER!!!',b'',0),dst))
    boot=work/'boot-fixture.img';image=('Linux version '+ex.RELEASE+' synthetic\n').encode();header=bytearray(4096);header[:8]=b'ANDROID!';struct.pack_into('<I',header,8,len(image));struct.pack_into('<I',header,40,4);boot.write_bytes(header+image)
    good_boot=ex.boot_release(boot)==ex.RELEASE;boot.write_bytes(header+image.replace(b'EZL1',b'EZJB'));bad_boot=failure(lambda:ex.boot_release(boot))
    # A minimal, non-executable AArch64 ET_REL fixture tests the exact stock ELF reader.
    def elf_fixture(versions):
        names=b'\0.shstrtab\0.modinfo\0__versions\0.strtab\0.symtab\0'
        sections=[(0,b'',0,0,0),(3,names,1,0,0),(1,('vermagic='+ex.RELEASE+' SMP preempt mod_unload modversions aarch64\0').encode(),11,0,0),(1,versions,20,0,0),(3,b'\0',31,0,0),(2,bytes(24),39,4,24)]
        e=bytearray(64);e[:16]=b'\x7fELF\x02\x01\x01'+bytes(9);struct.pack_into('<HHI',e,16,1,183,1);rows=[]
        for kind,b,no,link,entry in sections:
            if not kind:rows.append(bytes(64));continue
            e+=bytes((-len(e))%8);offset=len(e);e+=b
            rows.append(struct.pack('<IIQQQQIIQQ',no,kind,0,0,offset,len(b),link,0,8,entry))
        e+=bytes((-len(e))%8);offset=len(e);e+=b''.join(rows);struct.pack_into('<Q',e,40,offset);struct.pack_into('<HHHHHH',e,52,64,0,0,64,len(rows),1);return bytes(e)
    ko=work/'fixture.ko';versions=struct.pack('<Q56s',0x12345678,b'module_layout');ko.write_bytes(elf_fixture(versions))
    good_elf=abi.read_module(ko)[0]=={'module_layout':0x12345678}
    ko.write_bytes(elf_fixture(versions[:-1]));bad_size=failure(lambda:abi.read_module(ko))
    ko.write_bytes(elf_fixture(struct.pack('<Q56s',0x100000000,b'module_layout')));bad_crc=failure(lambda:abi.read_module(ko))
    return {'synthetic_odin_valid':good_odin,'synthetic_odin_corrupt_rejected':bad_odin,'synthetic_cpio_valid':good_cpio,'synthetic_cpio_traversal_rejected':bad_cpio,'synthetic_boot_identity_valid':good_boot,'synthetic_wrong_boot_identity_rejected':bad_boot,'synthetic_elf_crc_valid':good_elf,'synthetic_elf_bad_size_rejected':bad_size,'synthetic_elf_crc_out_of_range_rejected':bad_crc}

def main():
    p=argparse.ArgumentParser();p.add_argument('--work',type=Path,required=True);p.add_argument('--release',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output;out.mkdir(parents=True,exist_ok=True)
    ex=load('extract_stock',a.release/'extract-stock-abi.py');abi=load('verify_stock',a.release/'verify-stock-abi.py')
    with zipfile.ZipFile(a.work/'source.zip') as z:source=zip_members(z)
    with zipfile.ZipFile(a.work/'modules.zip') as z:modules=zip_members(z)
    with zipfile.ZipFile(a.work/'linked.zip') as z:
        names=[n for n in z.namelist() if normalize(n)=='Module.symvers'];req(len(names)==1,'linked symbol table not unique');linked=a.work/'Module.symvers';linked.write_bytes(z.read(names[0]))
    report={'test_mode':'read-only candidate artifacts and synthetic parser fixtures; NOT a physical device test','stock_abi_passed':False,'device_boot_tested':False}
    report['source']=source_checks(source);report['modules']=module_checks(modules,linked,a.work,abi);report['synthetic_parser_tests']=fixtures(ex,abi,a.work)
    report['all_parser_fixtures_passed']=all(report['synthetic_parser_tests'].values());report['release_ready']=False
    (out/'R10-REMAINING-CHECKS.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'source':report['source'],'synthetic_parser_tests':report['synthetic_parser_tests'],'module_summary':{k:{'checksum_files_verified':v['checksum_files_verified'],'native_elf_count':len(v['native_binary_inventory']),'lkm_count':len(v['lkm_inventory']),'lkm_failed':sum(not x['linked_crc_only_passed'] for x in v['lkm_inventory'])} for k,v in report['modules'].items()}},indent=2))
    req(report['all_parser_fixtures_passed'],'one or more synthetic stock parser checks failed')
    req(report['source']['kernel_source_parity_passed'],'release gate: legacy ZeroMount source parity fails')
    req(all(v['all_native_elf_arm64'] for v in report['modules'].values()),'release gate: non-ARM64 native binary')
    req(all(x['linked_crc_only_passed'] for v in report['modules'].values() for x in v['lkm_inventory'] if x['r10_kernel_family_candidate']),'release gate: R10 native LKM exact compatibility not verified')
if __name__=='__main__':main()
