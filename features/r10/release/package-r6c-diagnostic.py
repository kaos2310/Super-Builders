#!/usr/bin/env python3
"""Package a new raw linked R6C image in the immutable verified R6A installer.
This is explicitly a boot diagnostic, not a KPM-enabled release."""
import hashlib,io,json,struct,sys,zipfile
from pathlib import Path,PurePosixPath
work,report,out=map(Path,sys.argv[1:])
def sha(b):return hashlib.sha256(b).hexdigest()
def file_sha(p):return sha(p.read_bytes())
def load(p):return json.loads(p.read_text())
def readone(z,name):
    matches=[i for i in z.infolist() if PurePosixPath(i.filename).name==name and not i.is_dir()]
    assert len(matches)==1,name
    return z.read(matches[0])
new=work/'build/arch/arm64/boot/Image'
image=new.read_bytes()
assert b'R6C: optional SELinux hide unavailable' in image
assert sha(image)!='e7af223ce81fec20bc0c5d057dabde9fc1f4b0bfc00477d7bfa1c0ff8b58bb00'
stock=load(report/'EZL1-STOCK-ABI.json')
assert stock['firmware']=='S928BXXS6EZL1' and stock['csc']=='EUX' and stock['stock_abi_passed'] is True
assert stock['linked_symvers_sha256']==file_sha(report/'Module.symvers') and stock['stock_unique_imports']==5471 and sum(stock['partition_module_counts'].values())==882
hook=load(report/'R6C-HOOK-DISABLED.json')
assert hook['feature_enable_rejected'] and hook['init_hook_setup_unreachable'] and hook['actual_selinux_policy_not_modified_by_this_delta']
cfg=(report/'linked.config').read_bytes()
with zipfile.ZipFile(work/'r6a-linked.zip') as z:
    assert cfg==readone(z,'linked.config'),'Unexpected config drift'
for option in ('KSU','KPM','KSU_SUSFS','ZEROMOUNT','RKP','KDP','KDP_CRED','KDP_NS','ARM64_PTR_AUTH','ARM64_PTR_AUTH_KERNEL','SECURITY_SELINUX','SECURITY_DEFEX','MODVERSIONS'):
    assert ('CONFIG_'+option+'=y').encode() in cfg.splitlines(),option
sy={}
for l in (work/'build/System.map').read_text().splitlines():
    p=l.split()
    if len(p)>=3:sy[p[2]]=int(p[0],16)
branch=struct.unpack_from('<I',image,4)[0]
assert branch>>26==5
delta=branch&0x3ffffff
if delta&(1<<25):delta-=1<<26
assert 4+delta*4==sy['primary_entry']-sy['_text']
assert struct.unpack_from('<Q',image,16)[0]==sy['_end']-sy['_text']
assert image[56:60]==b'ARM\x64'
assert len(image)<100663296-4096
with zipfile.ZipFile(work/'r6a-template.zip') as outer:
    entries=[i for i in outer.infolist() if i.filename.endswith('.zip')]
    assert len(entries)==1
    inner=outer.read(entries[0])
assert sha(inner)=='64137f454c3d579a9c3d55ca921817f9b38413bfc22bfc1b8b05c684b7652202'
mount_fix=load(report/'R6C-MOUNT-CHECK.json')
assert mount_fix['single_mount_reference_change'] and mount_fix['original_vfsmount_used'] and mount_fix['host_layout_checks_passed']==6
assert sha(image)!='a85690e88a16783ce355718f87dfe2f704a137988ae6012992e33382af176415'
assert b'selinux_hide: context_write' not in image and b'selinux_hide: init selinux hide' not in image
assert 'my_write_context' not in sy and 'my_sel_open_handle_status' not in sy
r6bboot='d83a529b05305a1601010c756961848e0f965c38ff912f3055a9b9b184496c6a'
receipt={'revision':'R6C','mount_fix':mount_fix,'previous_r6b_boot_sha256':r6bboot,'scope':'authorized linked-only diagnostic with optional SELinux-hide unavailable; not a full release','firmware':'S928BXXS6EZL1','csc':'EUX','model':'SM-S928B','bootloader':'S928BXXS4BYH4','image_sha256':sha(image),'previous_r6a_failed_boot_partition_sha256':'fed3e84bc15a0d0a1868dcfa2b2c4e870768fa8166b0f4941037707ff777cfdc','stock_abi_passed':True,'kpm_config_enabled':True,'kpm_runtime_engine_included':False,'optional_selinux_hide_enabled':False,'linked_config_unchanged_vs_r6a':True,'device_boot_tested':False,'full_release_ready':False,'external_modules_included':False,'bootloader_update_included':False,'diagnostic_source_receipt':hook}
scope=('R6C MOUNT REFERENCE FIX TEST. Uses the original vfsmount in do_mount_setattr. Not a full release. Optional SELinux-hide hook is unavailable. Actual SELinux enforcement and Samsung security configurations are unchanged. No KPM runtime engine, no external modules, no bootloader update. Stock-module ABI checked. Physical boot not yet tested. Retain the verified stock backup.\n')
with zipfile.ZipFile(io.BytesIO(inner)) as old,zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    assert old.testzip() is None
    assert sha(old.read('Image'))=='e7af223ce81fec20bc0c5d057dabde9fc1f4b0bfc00477d7bfa1c0ff8b58bb00'
    script=old.read('anykernel.sh').decode()
    def replace_one(a,b):
        global script
        assert script.count(a)==1,a
        script=script.replace(a,b,1)
    replace_one('R10 R6A LINKED-ONLY DIAGNOSTIC','R10 R6C MOUNT FIX TEST')
    replace_one('R6A LINKED-ONLY DIAGNOSTIC: no KPM runtime engine.','R6C MOUNT FIX TEST: no SELinux-hide or KPM engine.')
    a='        e2f964a70488803cd521f6f1438207fd1e8d3087d34592476c688d966df0bfa7) r10_cmdline_mode=stock_empty ;;'
    replace_one(a,a+'\n        fed3e84bc15a0d0a1868dcfa2b2c4e870768fa8166b0f4941037707ff777cfdc) r10_cmdline_mode=stock_empty ;;')
    replace_one(a,a+'\n        '+r6bboot+') r10_cmdline_mode=stock_empty ;;')
    replace_one('exact failed R3/R5.','audited R3/R5/R6A/R6B.')
    for info in old.infolist():
        n=info.filename
        assert not n.startswith('/') and '..' not in PurePosixPath(n).parts
        assert not n.endswith(('.ko','.ko.gz','.ko.xz','.ko.zst','.zip')) and not n.startswith('modules/')
        if n=='R6A-DIAGNOSTIC.json':continue
        data={'Image':image,'anykernel.sh':script.encode(),'EZL1-STOCK-ABI.json':(report/'EZL1-STOCK-ABI.json').read_bytes(),'DIAGNOSTIC-SCOPE.txt':scope.encode()}.get(n)
        if data is None:data=old.read(info)
        z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    z.writestr('R6C-DIAGNOSTIC.json',json.dumps(receipt,indent=2)+'\n')
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None and sha(z.read('Image'))==sha(image)
    assert 'R6A-DIAGNOSTIC.json' not in z.namelist()
    assert len(z.namelist())==len(set(z.namelist()))
out.with_name(out.name+'.sha256').write_text(file_sha(out)+'  '+out.name+'\n')
(report/'R6C-PACKAGING.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt,indent=2))
