#!/usr/bin/env python3
"""Read only Samsung's exact EZL1 Odin archive; extract original module partitions."""
from pathlib import Path, PurePosixPath
import argparse, gzip, hashlib, io, json, os, re, shutil, stat, struct, subprocess, tarfile, zipfile

AP='AP_S928BXXS6EZL1_S928BXXS6EZL1_MQB118238350_REV00_user_low_ship_MULTI_CERT_meta_OS17.tar.md5'
TARGET='S928BXXS6EZL1'; RELEASE='6.1.162-android14-11-34343818-abS928BXXS6EZL1'
PARTS=('vendor_boot','vendor_dlkm','system_dlkm')
SUFFIX=('.ko','.ko.gz','.ko.xz','.ko.zst')
SAMFW_MD5='3be6a2e80fad0a92eef96d52939dbe65'
def req(ok,msg):
    if not ok: raise RuntimeError(msg)
def hashfile(path,algorithm='sha256'):
    with path.open('rb') as f:return hashlib.file_digest(f,algorithm).hexdigest()
def json_write(path,obj):path.write_text(json.dumps(obj,indent=2,sort_keys=True)+'\n')
def align(n,a):return (n+a-1)//a*a
def exact(src,n):
    b=src.read(n);req(len(b)==n,'Unexpected end of image');return b
def copy_size(src,dst,n):
    while n:
        b=exact(src,min(n,4*1024*1024));dst.write(b);n-=len(b)
def safe_rel(name):
    p=PurePosixPath(name)
    req(not p.is_absolute() and '..' not in p.parts and '\\' not in name,'Unsafe member: '+name)
    return Path(*p.parts)
def module_path(name):return name.endswith(SUFFIX)
def verify_odin(path):
    size=path.stat().st_size
    with path.open('rb') as f:
        offset=max(0,size-4096);f.seek(offset);tail=f.read()
        # Samsung appends md5sum output (or a bare 32-byte digest) after TAR padding.
        hits=list(re.finditer(rb'([0-9a-fA-F]{32})(?:[ \t]+\*?[^\x00\r\n]+)?\r?\n?\Z',tail))
        req(len(hits)==1,'Original Odin checksum trailer missing')
        match=hits[0];end=offset+match.start();wanted=match.group(1).decode().lower()
        req(end>0 and end%512==0,'Unexpected Odin TAR length')
        f.seek(0);h=hashlib.md5();n=end
        while n:
            b=exact(f,min(n,4*1024*1024));h.update(b);n-=len(b)
        req(h.hexdigest()==wanted,'Original Odin AP MD5 mismatch')
    return wanted
def unpack_ap(archive,work):
    details={'firmware_archive_sha256':hashfile(archive),'firmware_archive_md5':hashfile(archive,'md5')}
    details['samfw_published_md5_matches']=details['firmware_archive_md5']==SAMFW_MD5
    with zipfile.ZipFile(archive) as z:
        names=[n for n in z.namelist() if PurePosixPath(n).name==AP]
        req(len(names)==1,'Exact AP not found in Samsung ZIP')
        for prefix in ('BL_'+TARGET,'CP_'+TARGET,'CSC_OXM_S928BOXM6EZL1','HOME_CSC_OXM_S928BOXM6EZL1'):
            req(any(PurePosixPath(n).name.startswith(prefix) for n in z.namelist()),'Firmware missing expected component '+prefix)
        ap=work/AP
        with z.open(names[0]) as src,ap.open('wb') as dst:shutil.copyfileobj(src,dst,4*1024*1024)
    details.update(ap_filename=AP,ap_sha256=hashfile(ap),ap_tar_md5=verify_odin(ap),ap_md5_verified=True)
    # This file came from the exact selected direct FUS download in this job.
    # No repacked or previously modified AP is accepted.
    archive.unlink()
    with tarfile.open(ap,'r:') as tar:
        wanted=('boot.img.lz4','vendor_boot.img.lz4','super.img.lz4')
        for name in wanted:
            matches=[m for m in tar.getmembers() if PurePosixPath(m.name).name==name]
            req(len(matches)==1 and matches[0].isfile(),'Original AP member missing: '+name)
            with tar.extractfile(matches[0]) as src,(work/name).open('wb') as dst:shutil.copyfileobj(src,dst,4*1024*1024)
    ap.unlink()
    for name in ('boot','vendor_boot','super'):
        compressed=work/(name+'.img.lz4');out=work/(name+'.img')
        subprocess.run(['lz4','-q','-d',str(compressed),str(out)],check=True)
        compressed.unlink()
    return details
def boot_release(path):
    d=path.read_bytes();req(d[:8]==b'ANDROID!','Invalid stock boot magic')
    version=struct.unpack_from('<I',d,40)[0]
    req(version in (3,4),'Unsupported stock boot header')
    n=struct.unpack_from('<I',d,8)[0];req(0<n<=len(d)-4096,'Invalid stock kernel size')
    image=d[4096:4096+n]
    if image.startswith(b'\x1f\x8b'):image=gzip.decompress(image)
    elif image[:4] in (b'\x04\x22\x4d\x18',b'\x02\x21\x4c\x18'):
        image=subprocess.check_output(['lz4','-q','-d','-c'],input=image)
    elif image.startswith(b'\x28\xb5\x2f\xfd'):image=subprocess.check_output(['zstd','-q','-d','-c'],input=image)
    matches=set(x.decode('ascii') for x in re.findall(rb'Linux version ([A-Za-z0-9._+\-]+) ',image))
    req(matches=={RELEASE},'Stock kernel release mismatch: '+str(matches))
    return RELEASE
def ramdisk_unpack(blob):
    if blob.startswith(b'070701') or blob.startswith(b'070702'):return blob
    if blob.startswith(b'\x1f\x8b'):return gzip.decompress(blob)
    if blob[:4] in (b'\x04\x22\x4d\x18',b'\x02\x21\x4c\x18'):
        return subprocess.check_output(['lz4','-q','-d','-c'],input=blob)
    if blob.startswith(b'\x28\xb5\x2f\xfd'):return subprocess.check_output(['zstd','-q','-d','-c'],input=blob)
    raise RuntimeError('Unknown vendor ramdisk compression')
def extract_newc(blob,dest):
    pos=0;seen=0;archives=0
    while pos<len(blob):
        if blob[pos:pos+6] not in (b'070701',b'070702'):
            # Standard CPIO archive alignment padding only.
            while pos<len(blob) and blob[pos]==0:pos+=1
            if pos==len(blob):break
            req(blob[pos:pos+6] in (b'070701',b'070702'),'Unexpected CPIO data')
        req(pos+110<=len(blob),'Truncated newc header')
        head=blob[pos:pos+110]
        c=[int(head[6+i*8:14+i*8],16) for i in range(13)]
        mode,size,ns=c[1],c[6],c[11]
        req(1<=ns<=4096,'Invalid CPIO filename size')
        name=blob[pos+110:pos+110+ns];req(name.endswith(b'\0'),'CPIO unterminated filename')
        name=name[:-1].decode();pos=align(pos+110+ns,4)
        req(pos+size<=len(blob),'Truncated CPIO data')
        if name=='TRAILER!!!':archives+=1;pos=align(pos+size,4);continue
        rel=safe_rel(name)
        if stat.S_ISREG(mode) and module_path(name):
            target=dest/rel;req(not target.exists(),'Duplicate vendor ramdisk member '+name)
            target.parent.mkdir(parents=True,exist_ok=True)
            data=blob[pos:pos+size];req(bool(data),'Empty vendor module '+name);target.write_bytes(data);seen+=1
        pos=align(pos+size,4)
    req(archives>=1,'Missing CPIO trailer')
    return seen
def extract_vendor_boot(path,dest):
    d=path.read_bytes();req(d[:8]==b'VNDRBOOT','Invalid vendor boot magic')
    version,page=struct.unpack_from('<II',d,8)
    n=struct.unpack_from('<I',d,24)[0]
    hs,dtb=struct.unpack_from('<II',d,2096)
    req(version in (3,4) and page in (4096,16384,2048) and hs in (2112,2128),'Unsupported vendor boot header')
    start=align(hs,page);req(start+n<=len(d),'Truncated vendor ramdisk')
    if version==3:
        extract_newc(ramdisk_unpack(d[start:start+n]),dest/'ramdisk0');return
    table_sz,count,entry_sz,bconfig=struct.unpack_from('<IIII',d,2112)
    table_start=start+align(n,page)+align(dtb,page)
    req(0<count<=256 and entry_sz>=108 and table_sz==count*entry_sz and table_start+table_sz<=len(d),'Invalid vendor ramdisk table')
    ranges=[]
    for i in range(count):
        size,off,kind=struct.unpack_from('<III',d,table_start+i*entry_sz)
        req(size>0 and off+size<=n,'Vendor fragment out of range')
        ranges.append((off,off+size))
        fragment=d[start+off:start+off+size]
        num=extract_newc(ramdisk_unpack(fragment),dest/f'ramdisk{i}')
        print(f'Vendor boot fragment {i}, type {kind}, modules {num}')
    req(all(a[1]<=b[0] for a,b in zip(sorted(ranges),sorted(ranges)[1:])),'Overlapping vendor ramdisk fragments')
def sparse_expand(path,work):
    with path.open('rb') as f:magic=exact(f,4)
    if magic!=b'\x3a\xff\x26\xed':return path
    raw=work/'super.raw'
    subprocess.run(['simg2img',str(path),str(raw)],check=True)
    path.unlink()
    return raw
def metadata(path):
    size=path.stat().st_size
    with path.open('rb') as f:
        f.seek(4096);g=exact(f,4096);f.seek(8192);backup=exact(f,4096)
        magic,gs=struct.unpack_from('<II',g)
        req(magic==0x616c4467 and gs==52,'LP geometry magic/size')
        expected=g[8:40];req(hashlib.sha256(g[:8]+bytes(32)+g[40:gs]).digest()==expected,'LP geometry checksum')
        req(backup[:gs]==g[:gs],'LP backup geometry mismatch')
        ms,slots,block=struct.unpack_from('<III',g,40)
        req(ms%512==0 and 512<=ms<=4*1024*1024 and 1<=slots<=3 and block%512==0,'LP geometry bounds')
        def read_copy(at):
            f.seek(at);initial=exact(f,128)
            m,major,minor,hs=struct.unpack_from('<IHHI',initial)
            req(m==0x414c5030 and major==10 and minor<=2 and hs in (128,256),'Unsupported LP metadata header')
            f.seek(at);h=exact(f,hs)
            req(hashlib.sha256(h[:12]+bytes(32)+h[44:]).digest()==h[12:44],'LP header checksum')
            ts=struct.unpack_from('<I',h,44)[0];req(ts<=ms-hs,'LP table bounds')
            t=exact(f,ts);req(hashlib.sha256(t).digest()==h[48:80],'LP table checksum')
            def tab(off,entry_size):
                start,count,es=struct.unpack_from('<III',h,off)
                req(es==entry_size and start+count*es<=len(t),'LP table descriptor')
                return [t[start+i*es:start+(i+1)*es] for i in range(count)]
            return tab(80,52),tab(92,24),tab(116,64)
        parts,extents,devices=read_copy(12288)
        bparts,bextents,bdevices=read_copy(12288+ms*slots)
        req((parts,extents,devices)==(bparts,bextents,bdevices),'LP primary/backup metadata differs')
        req(len(devices)==1,'Multi-device super not supported')
        first,_,_,ds=struct.unpack_from('<QIIQ',devices[0])
        req(first*512<size and ds>=size,'LP block device bounds')
        out={}
        for p in parts:
            name=p[:36].split(b'\0',1)[0].decode('ascii')
            _,idx,count,_=struct.unpack_from('<IIII',p,36)
            req(idx+count<=len(extents),'LP extent index bounds')
            entries=[struct.unpack('<QIQI',extents[i]) for i in range(idx,idx+count)]
            for sectors,kind,offset,device in entries:
                req(kind in (0,1) and device==0,'Unsupported LP target')
                if kind==0:req(offset>=first and (offset+sectors)*512<=size,'LP extent out of file')
                else:req(offset==0,'Invalid zero extent')
            req(name not in out,'Duplicate partition');out[name]=entries
        return out
def extract_dlkm(super_img,work):
    raw=sparse_expand(super_img,work);parts=metadata(raw)
    print('Super metadata partitions:',','.join(sorted(parts)))
    result={}
    with raw.open('rb') as f:
        for name in ('vendor_dlkm','system_dlkm'):
            candidates=[p for p in (name,name+'_a',name+'_b') if p in parts and sum(e[0] for e in parts[p])>0]
            req(len(candidates)==1,'Missing or ambiguous stock partition '+name+': '+str(candidates))
            out=work/(name+'.img')
            with out.open('wb') as dst:
                for sectors,kind,off,_ in parts[candidates[0]]:
                    n=sectors*512
                    if kind==0:f.seek(off*512);copy_size(f,dst,n)
                    else:dst.seek(n,os.SEEK_CUR)
                dst.truncate()
            result[name]=hashfile(out)
    raw.unlink()
    return result
def fs_modules(path,dest,work):
    temp=work/(path.stem+'-files');temp.mkdir()
    with path.open('rb') as f:f.seek(1024);s=exact(f,128)
    if s[:4]==b'\xe2\xe1\xf5\xe0':
        subprocess.run(['fsck.erofs','--extract='+str(temp),str(path)],check=True)
    elif s[56:58]==b'\x53\xef':
        subprocess.run(['debugfs','-R','rdump / '+str(temp),str(path)],check=True)
    else:raise RuntimeError('Unsupported DLKM filesystem '+path.name)
    files=[]
    for base,dirs,names in os.walk(temp,followlinks=False):
        for name in names:
            p=Path(base)/name
            if module_path(name) and p.is_file() and not p.is_symlink():files.append(p)
    req(files,'No modules in '+path.name)
    for p in files:
        target=dest/p.relative_to(temp);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
    shutil.rmtree(temp)
    print(path.stem,'modules:',len(files))
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--archive',type=Path,required=True);a.add_argument('--work',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    x=a.parse_args();work=x.work.resolve();out=x.output.resolve();work.mkdir(exist_ok=True,parents=True);out.mkdir(parents=True)
    ev=unpack_ap(x.archive.resolve(),work)
    release=boot_release(work/'boot.img')
    modules=out/'modules';modules.mkdir()
    ev.update({'model':'SM-S928B','firmware':TARGET,'csc':'EUX','stock_kernel_release':release,
               'stock_boot_sha256':hashfile(work/'boot.img'),'download_source':'Samsung FUS via pinned samloader-rs 3.0.0'})
    part={'vendor_boot':hashfile(work/'vendor_boot.img')}
    extract_vendor_boot(work/'vendor_boot.img',modules/'vendor_boot')
    part.update(extract_dlkm(work/'super.img',work))
    for n in ('vendor_dlkm','system_dlkm'):fs_modules(work/(n+'.img'),modules/n,work)
    ev['partition_sha256']=part
    ev['module_sha256']={p.relative_to(modules).as_posix():hashfile(p) for p in sorted(modules.rglob('*')) if p.is_file()}
    counts={n:sum(k.startswith(n+'/') for k in ev['module_sha256']) for n in PARTS}
    req(counts['vendor_boot']>=100 and counts['vendor_dlkm']>=100 and counts['system_dlkm']>=1,'Incomplete stock module inventory: '+str(counts))
    json_write(out/'stock-provenance.json',ev)
    print('Original stock provenance verified:',counts,'AP MD5',ev['ap_tar_md5'],'full archive SHA256',ev['firmware_archive_sha256'])
if __name__=='__main__':main()
