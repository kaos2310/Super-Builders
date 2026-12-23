#!/usr/bin/env python3
"""Rebuild private CLI for pinned R10 SUSFS; retain verified module reference trees."""
from pathlib import Path, PurePosixPath
import argparse, base64, hashlib, io, json, os, re, shutil, stat, subprocess, zipfile

NOVA='0635e35c6e6348f3be3502b1cadc56dfa9684ba5'
SUSFS='a660a45bb3c41394d62a91b505e003f0ee6c59f5'
DELTA='64856654606b82efc46c645915aa8877a68951f33397e153fcabe81503c4ca50'
FIRMWARE='S928BXXS6EZL1'
RELEASE='6.1.162-android14-11-34343818-abS928BXXS6EZL1'
BASE={'resusfs':(15439988110,'261f96e52f3c092e7b2ec30907d1ed9f6dfa2e98ebf793da67de2b2ab9d5922f'),
      'zeromount':(15440472746,'cb37a3bfb283b2e55bec1847092759677f8948688a9f47eb51c022bf3f6b199e')}
REF={'resusfs':'95679c68ea595aec8724171de4767534470766ad4a5a4c4541cec61b59edc330',
     'zeromount':'b4d412b0963534825a5cc91557fdb41baa664c63a7947ac3d9726ca567993bfd'}
HELPER='c9080086b19463776b26a4c90ab9108ef8a59e5c06aee015f1be5bc19083c3a3'
CORE='2144cf2f40f3f8a5dd41e848a56047598cc6307165a6ae084107bd6f833b3d91'
def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def file_sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write_json(p,v):p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def once(s,old,new):
    require(s.count(old)==1,'Expected one edit anchor: '+old[:100]);return s.replace(old,new,1)
def members(root):
    return {p.relative_to(root).as_posix():file_sha(p) for p in root.rglob('*') if p.is_file()}
def safe(name):
    p=PurePosixPath(name)
    require(not p.is_absolute() and '..' not in p.parts and '\\' not in name and name!='','Unsafe path '+name)
    return Path(*p.parts)
def verify_sums(root,name):
    for line in (root/name).read_text().splitlines():
        d,n=line.split('  ',1)
        require(file_sha(root/safe(n))==d,'Reference checksum mismatch '+n)

def reconstruct(work,delta_path):
    blob=base64.b64decode(delta_path.read_text().strip(),validate=True)
    require(sha(blob)==DELTA,'Unexpected reference delta')
    meta={}
    with zipfile.ZipFile(io.BytesIO(blob)) as delta:
        require(delta.testzip() is None,'Corrupted delta')
        manifest=json.loads(delta.read('REFERENCE.json'))
        for key,(artifact_id,artifact_sha) in BASE.items():
            ref=manifest[key];require(ref['artifact_id']==artifact_id and ref['artifact_sha256']==artifact_sha,'Unexpected baseline ID/digest')
            require(ref['source_archive_sha256']==REF[key],'Unexpected user reference')
            path=work/(key+'-base.zip');require(file_sha(path)==artifact_sha,'Reference baseline download digest mismatch')
            stage=work/key;stage.mkdir()
            with zipfile.ZipFile(path) as outer,zipfile.ZipFile(io.BytesIO(outer.read(ref['nested']))) as baseline:
                for name,check in ref['files'].items():
                    rel=safe(name); dst=stage/rel;dst.parent.mkdir(parents=True,exist_ok=True)
                    data=delta.read(key+'/'+name) if name in ref['delta'] else baseline.read(name)
                    require(len(data)==check['size'] and sha(data)==check['sha256'],'Exact reference file differs: '+name)
                    dst.write_bytes(data);dst.chmod(check['mode'] or 0o644)
            verify_sums(stage,'SHA256SUMS')
            if key=='zeromount':verify_sums(stage,'COMPAT-SHA256SUMS')
            meta[key]={'reference_zip_name':ref['source_archive_name'],'reference_archive_sha256':REF[key],
                       'baseline_artifact_id':artifact_id,'baseline_artifact_sha256':artifact_sha,
                       'verified_reference_files':len(ref['files']),'reference_file_tree_verified':True,
                       'zip_container_reconstructed_byte_exact':False}
    write_json(work/'REFERENCE-VERIFIED.json',meta)
    return meta

def build_cli(work,source,ndk):
    require(subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()==SUSFS,'Wrong source pin')
    dirs=[p.parent for p in source.rglob('Android.mk') if (p.parent/'main.c').is_file() and (p.parent/'includes/susfs_defs.h').is_file() and (p.parent/'features').is_dir()]
    require(len(dirs)==1,'Expected exactly one official CLI directory, found '+str(dirs))
    src=dirs[0]
    files=sorted(list(src.glob('*.c'))+list((src/'features').glob('*.c')))
    require(len(files)>=12 and (src/'features/sus_path_uid_filter.c').is_file(),'Incomplete upstream CLI')
    require('set_sus_path_uid_filter' in (src/'main.c').read_text(),'CLI missing expected parser')
    clang=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android26-clang'
    strip=clang.parent/'llvm-strip'
    require(clang.is_file() and strip.is_file(),'NDK not available')
    output=work/'ksu_susfs'
    subprocess.run([str(clang),'-O3','-fstack-protector-strong','-D_FORTIFY_SOURCE=2','-fPIE','-pie','-flto=thin','-ffunction-sections','-fdata-sections','-fvisibility=hidden','-Wl,--gc-sections','-Wl,-z,max-page-size=16384','-I'+str(src/'includes'),*[str(p) for p in files],'-o',str(output)],check=True)
    subprocess.run([str(strip),'--strip-all',str(output)],check=True)
    b=output.read_bytes();require(b[:6]==b'\x7fELF\x02\x01' and int.from_bytes(b[18:20],'little')==183,'New tool not ARM64')
    require(b'set_sus_path_uid_filter' in b,'Compiled parser missing')
    return src,output,{'repository':'https://gitlab.com/simonpunk/susfs4ksu','branch':'gki-android14-6.1','pin':SUSFS,
                       'source_files_sha256':members(src),'native_binary_is_source_build':True,'device_tested':False,
                       'sha256':sha(b),'bytes':len(b),'target':'aarch64-linux-android26',
                       'compiler':subprocess.check_output([str(clang),'--version'],text=True).splitlines()[0],
                       'source_file_count':len(files),'built_from_official_c_sources':True,'device_installation_tested':False}

def changes(stage,key,src,cli,receipt,reference,work):
    before=members(stage)
    oldmanifest=json.loads((stage/'build-manifest.json').read_text())
    # Old receipts are historical evidence, not proof for the new firmware.
    history=stage/'reference-ezjb';history.mkdir()
    shutil.copy2(stage/'build-manifest.json',history/'build-manifest.json')
    shutil.copy2(stage/'SUSFS-TOOL-BUILD.json',history/'SUSFS-TOOL-BUILD.json')
    for n in ('LOCAL-DEVICE-READ-VERIFICATION.json','UI-VERIFICATION.json'):
        if (stage/n).exists():shutil.move(stage/n,history/n)
    if (stage/'verification').exists():shutil.move(stage/'verification',history/'verification')
    # Preserve references' private helper, since ABI v1 remains 48 bytes and
    # supported-mask enforcement is done on live readback, not a version label.
    require(file_sha(stage/'bin/susfs-runtime')==HELPER,'Runtime binary is not the uploaded reference')
    old_src=stage/'source/ksu_susfs'
    old_header_files={p.relative_to(old_src).as_posix():file_sha(p) for p in old_src.rglob('*.h')}
    new_header_files={p.relative_to(src).as_posix():file_sha(p) for p in src.rglob('*.h')}
    header_changes=sorted(k for k in set(old_header_files)|set(new_header_files) if old_header_files.get(k)!=new_header_files.get(k))
    shutil.rmtree(old_src)
    shutil.copytree(src,old_src)
    shutil.copy2(cli,stage/'bin/ksu_susfs')
    (stage/'bin/ksu_susfs').chmod(0o755)
    write_json(stage/'SUSFS-TOOL-BUILD.json',receipt)
    p=stage/'module.prop';t=p.read_text()
    if key=='resusfs':
        t=re.sub('^version=.*$', 'version=v26.10.23.kaoslab.susfs240.runtime1.r4.nova35204.ezl1.3d',t,flags=re.M)
        t=re.sub('^versionCode=.*$', 'versionCode=2026122301',t,flags=re.M)
        t=re.sub('^description=.*$', 'description=EZL1 R10 CI candidate; ReSuSFS 3D with private SUSFS 2.4.0 CLI; installation pending release checks.',t,flags=re.M)
        control=stage/'bin/resusfs-control';s=control.read_text()
        old='            case "$value" in 0|1) state=$(read_runtime) && runtime_set "$key" "$value" "$(number "$state" generation)" || return $?;; esac'
        new='''            case "$value" in
                0|1)
                    state=$(read_runtime) || return $?
                    bit=$(feature_bit "$key") || return $?
                    # Keep inactive saved options untouched; never attempt an unavailable setter.
                    [ $(( $(number "$state" supported) & bit )) -ne 0 ] || continue
                    runtime_set "$key" "$value" "$(number "$state" generation)" || return $?
                    ;;
            esac'''
        control.write_text(once(s,old,new))
        ui=stage/'webroot/assets/resusfs-runtime.mjs'
    else:
        t=re.sub('^version=.*$', 'version=v2.0.216-dev.guard6.13.brene77.susfs240.nova35204.ezl1.3d',t,flags=re.M)
        t=re.sub('^versionCode=.*$', 'versionCode=2026122302',t,flags=re.M)
        t=re.sub('^description=.*$', 'description=EZL1 R10 CI candidate; ZeroMount Guard6.13/BRENE77 3D; native and stock checks pending.',t,flags=re.M)
        require(file_sha(stage/'bin/arm64-v8a/zm-native-core')==CORE,'Native core differs from supplied reference')
        ui=stage/'webroot/assets/zm-susfs-hub.mjs'
        html=stage/'webroot/brene77.html'
        html.write_text(once(html.read_text(),'SukiSU Nova 35192 · Guard6.13','SukiSU Nova 35204 · Guard6.13'))
    p.write_text(t)
    ui.write_text(once(ui.read_text(),'Pausiert oder aktiviert den vorhandenen Symbolfilter.','In R10 nicht zur Laufzeit umschaltbar: Symbolverwaltung erfolgt beim Kernel-Build.'))
    # A complete ZIP is built for review, not released for installation.
    p=stage/'customize.sh';s=p.read_text()
    s=once(s,'#!/system/bin/sh\n','#!/system/bin/sh\n# R10 pre-release gate: must not touch configuration or load code.\nabort "R10 EZL1: CI candidate only; stock ABI and native parity release checks are pending"\n')
    if key=='zeromount':s=once(s,'SukiSU35192"','SukiSU35204 / EZL1"')
    p.write_text(s)
    readme='''# R10 EZL1 module candidate
This package targets SM-S928B/DS, EUX, firmware S928BXXS6EZL1 with the exact R10 Nova 35204 and SUSFS 2.4.0 source pair.
It retains the original supplied module configuration, scripts and 3D assets, except for the explicitly recorded changes.
The private SUSFS CLI is rebuilt from the pinned official source. Runtime helper and any native ZeroMount/LKM binaries are reference binaries, not new source builds.
The runtime symbol option is unavailable in R10. No settings are silently reset.
The included original EZJB receipts and README files are historical reference evidence, not device test proof for EZL1.
Installer intentionally aborts before mutation. Original stock ABI, legacy ZeroMount kernel parity and physical-device tests remain pending.
'''
    (stage/'README-R10-EZL1.md').write_text(readme)
    current=members(stage)
    diff={'modified':sorted(k for k in set(before)&set(current) if before[k]!=current[k]),'added':sorted(set(current)-set(before)),'removed':sorted(set(before)-set(current))}
    manifest={'module_id':'ReSuSFS' if key=='resusfs' else 'meta-zeromount','profile':FIRMWARE+'-EUX-android14-6.1.162',
              'firmware':FIRMWARE,'csc':'EUX','model':'SM-S928B','kernel_release':RELEASE,'sukisu_version':35204,'sukisu_pin':NOVA,
              'susfs_version':'v2.4.0','susfs_source_pin':SUSFS,'runtime_abi':1,'runtime_supported_mask_expected':7,
              'runtime_symbol_switch_supported':False,'runtime_helper_sha256':HELPER,'runtime_helper_source_rebuilt':False,
              'susfs_tool_sha256':receipt['sha256'],'ref':reference,'source_header_changes':header_changes,
              'native_core_sha256':CORE if key=='zeromount' else None,'native_core_rebuilt':False,'reference_lkm_rebuilt':False,
              'stock_abi_passed':False,'native_zeromount_legacy_parity_passed':False,'device_boot_tested':False,
              'device_module_installation_tested':False,'candidate_only':True,'installer_hard_blocked':True,
              'changes_from_uploaded_reference':diff,'configuration_defaults_preserved':True}
    write_json(stage/'build-manifest.json',manifest)
    # Verify all unchanged reference files including binaries and configuration.
    current=members(stage)
    for k in set(before)&set(current)-set(diff['modified'])-{'build-manifest.json','SHA256SUMS','COMPAT-SHA256SUMS'}:
        require(before[k]==current[k],'Unexpected reference drift '+k)
    checks=members(stage)
    def sums(exclude):return ''.join(f'{d}  {n}\n' for n,d in sorted(checks.items()) if n not in exclude)
    if key=='zeromount':
        (stage/'COMPAT-SHA256SUMS').write_text(sums({'SHA256SUMS','COMPAT-SHA256SUMS','customize.sh','module.prop'}))
        verify_sums(stage,'COMPAT-SHA256SUMS')
    (stage/'SHA256SUMS').write_text(sums({'SHA256SUMS','COMPAT-SHA256SUMS'}))
    verify_sums(stage,'SHA256SUMS')
    # Parse shell scripts without running device code.
    for p in stage.rglob('*'):
        if p.is_file() and p.read_bytes()[:16].startswith(b'#!') and (p.suffix=='.sh' or 'sh' in p.read_bytes().split(b'\n',1)[0].decode(errors='ignore')):
            # Old Android shell code may rely on the Android interpreter;
            # syntax-check the explicitly edited shell entry points.
            if p==stage/'customize.sh' or p==stage/'bin/resusfs-control':subprocess.run(['bash','-n',str(p)],check=True)
    name=('ReSuSFS-v26.10.23-R10-r4' if key=='resusfs' else 'ZeroMount-Guard6.13-BRENE77-R10')+'-SUSFS2.4.0-Nova35204-S928BXXS6EZL1-EUX-3D-arm64-CANDIDATE-NOT-INSTALLABLE.zip'
    dest=work/'output'/name
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in sorted(stage.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(stage).as_posix())
    with zipfile.ZipFile(dest) as z:
        require(z.testzip() is None,'Corrupt candidate ZIP')
        require('abort "R10 EZL1: CI candidate only;' in z.read('customize.sh').decode(),'Missing installer hard block')
    (dest.parent/(dest.name+'.sha256')).write_text(file_sha(dest)+'  '+dest.name+'\n')
    return manifest

def main():
    a=argparse.ArgumentParser()
    a.add_argument('--work',type=Path,required=True);a.add_argument('--delta',type=Path,required=True);a.add_argument('--source',type=Path,required=True);a.add_argument('--ndk',type=Path,required=True)
    x=a.parse_args();work=x.work.resolve();meta=reconstruct(work,x.delta)
    src,cli,receipt=build_cli(work,x.source.resolve(),x.ndk.resolve())
    (work/'output').mkdir()
    reports={k:changes(work/k,k,src,cli,receipt,v,work) for k,v in meta.items()}
    write_json(work/'output'/'R10-MODULE-CANDIDATE-REPORT.json',reports)
    print('Both complete candidate ZIPs built; install gate remains blocked pending independent release checks.')
if __name__=='__main__':main()
