#!/usr/bin/env python3
"""Package the separately authorized kernel-only TEST scope; never label a full release."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, shutil, subprocess, sys, zipfile

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(p.read_text())
def main():
    p=argparse.ArgumentParser()
    for n in ('template','manifest','script','original','patched','kpm','r9','stock','symvers','review','stability','r5-abi','output'):
        p.add_argument('--'+n,required=True,type=Path)
    a=p.parse_args()
    require(a.output.name.endswith('-AnyKernel3-KERNEL-TEST.zip'),'Use an unmistakable TEST filename')
    require(not a.output.exists(),'Refuse overwrite')
    packager=Path(__file__).with_name('package-anykernel.py')
    args=[sys.executable,str(packager),'--audit-only']
    for n in ('template','manifest','script','original','patched','kpm','r9','stock','symvers','review'):
        args.extend(('--'+n,str(getattr(a,n))))
    result=json.loads(subprocess.check_output(args,text=True))
    require(all(result.get(k) is True for k in ('stock_abi_passed','r9_regression_passed','kpm_static_review_passed','image_config_equal','installer_template_validated')),'Independent release evidence did not pass')
    require(result['target']=='S928BXXS6EZL1' and result['csc']=='EUX' and result['image_sha256']==sha(a.patched),'Wrong exact target or image')
    require(result['full_release_ready'] is False and result['zeromount_legacy_abi_validated'] is False and result['zip_created'] is False,'This test packager only handles the explicitly limited scope')
    src=load(a.stability)
    require(src['stability_source_checks_passed'] is True and all(src['checks'].values()),'ZeroMount safety source checks failed')
    require(src['legacy_compat_directory_parity_passed'] is False and src['native_lkm_rebuilt'] is False and src['device_boot_tested'] is False and src['release_ready'] is False,'Unexpected source proof status')
    k=load(a.kpm); stock=load(a.stock)
    require(k['linked_input_run_id']==51228746590 and k['linked_input_artifact_id']==17619942035,'Unexpected test image lineage')
    require(sha(a.patched)=='31e5b50cf0c260a0fddc7bfd8c51c8b6b6c933d139e75bcca62aa10b49080e27','Image differs from the R5 verified artifact')
    abi=load(a.r5_abi)
    require(abi['firmware']=='S928BXXS6EZL1' and abi['bootloader']=='S928BXXS4BYH4','Wrong ABI target')
    require(abi['r4_image_sha256']=='9a864b9a48139a4ecc9f861545974d86e42953a2f0e9e62f178db40c50cf9303' and abi['r5_image_sha256']==sha(a.patched) and abi['linked_original_sha256']==sha(a.original),'R5 audit hash mismatch')
    require(abi['r4_virtual_api_selection_confirmed'] and abi['r5_physical_api_selection_confirmed'] and abi['legacy_api_offset']==0x347180 and abi['physical_api_offset']==0x3471d4,'Physical-address API selection not proven')
    require(abi['patch_sha256']=='d70eabcc6762c1e93606c1dd85d023139e6d80e3208affccf01a49588311f309' and k['engine']['r5_memblock_phys_free_patch_sha256']==abi['patch_sha256'],'R5 patch provenance mismatch')
    require(abi['runtime_boot_tested'] is False and abi['bootloop_root_cause_proven'] is False,'Unexpected runtime status')
    require(stock['stock_unique_imports']==5471 and sum(stock['partition_module_counts'].values())==882,'Stock input inventory mismatch')
    spec=importlib.util.spec_from_file_location('strict_packager',packager);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    expected=mod.template_check(a.template,a.manifest,a.script)
    a.output.parent.mkdir(exist_ok=True,parents=True)
    stage=a.output.parent/'kernel-test-stage'
    require(not stage.exists(),'Stale staging directory')
    stage.mkdir()
    for path in expected:
        dst=stage/path;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(a.template/path,dst)
    script=a.script.read_text()
    old='kernel.string=KAOSLAB R10 - SM-S928B S928BXXS6EZL1 EUX'
    require(script.count(old)==1,'Unexpected installer label')
    script=script.replace(old,'kernel.string=KAOSLAB R10 R5 KERNEL TEST - SM-S928B S928BXXS6EZL1 EUX',1)
    old='# boot install\nsplit_boot'
    require(script.count(old)==1,'Unexpected installer flow')
    script=script.replace(old,'ui_print "  -> KERNEL TEST: not a full release; device boot untested."\nui_print "  -> No external ReSuSFS/ZeroMount module or old LKM included."\nui_print "  -> Legacy ZeroMount compatibility remains unverified."\n\n'+old,1)
    (stage/'anykernel.sh').write_text(script)
    shutil.copymode(a.script,stage/'anykernel.sh')
    mod.template_check(a.template,a.manifest,stage/'anykernel.sh')
    subprocess.run(['bash','-n',str(stage/'anykernel.sh')],check=True)
    require(script.index('KERNEL TEST: not a full release') < script.index('\nsplit_boot\n'),'TEST notice must precede boot operations')
    shutil.copy2(a.patched,stage/'Image')
    for srcpath,name in ((a.kpm,'R10-KPM-IMAGE-AUDIT.json'),(a.r9,'R9-ABI-REGRESSION.json'),(a.stock,'EZL1-STOCK-ABI.json'),(a.review,'R10-REVIEW.json'),(a.stability,'R10-ZEROMOUNT-STABILITY.json'),(a.r5_abi,'R5-KPM-MEMBLOCK-ABI.json')):
        shutil.copy2(srcpath,stage/name)
    receipt={
      'model':'SM-S928B','firmware':'S928BXXS6EZL1','csc':'EUX','kernel_release':'6.1.162-android14-11-34343818-abS928BXXS6EZL1',
      'nova_build':35204,'nova_pin':mod.NOVA,'susfs_version':'2.4.0','susfs_pin':mod.SUSFS,'kpm_engine_pin':mod.ENGINE,'anykernel3_pin':mod.PIN,
      'image_sha256':sha(a.patched),'source_build_run':51228746590,'source_linked_artifact':17619942035,'source_kpm_artifact':17672220589,'r5_kpm_build_run':51353662464,'r5_memblock_abi_passed':True,'r5_memblock_patch_sha256':abi['patch_sha256'],
      'stock_abi_passed':True,'r9_regression_passed':True,'kpm_static_review_passed':True,
      'zeroMount_safety_source_checks_passed':True,'zeroMount_legacy_compat_validated':False,'filesystem_cookie_collision_free_proven':False,
      'external_modules_included':False,'legacy_lkm_included':False,'runtime_symbol_switch_supported':False,'device_boot_tested':False,
      'scope':'explicitly authorized kernel-only test ZIP, not the complete release','test_build':True,'full_release_ready':False,
      'installer_boot_only':True,'module_settings_changed_by_installer':False,
      'accepted_bootloaders':['S928BXXS6EZL1','S928BXXS4BYH4'],'orangefox_rom_identity_fallback':True,
      'byh4_source_boot_sha256':'b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668','byh4_r4_historical_repack_preflight_passed':True,'byh4_r5_repack_preflight_passed':False,'byh4_physical_boot_tested':False,'bootloader_update_included':False,
      'revision':'R5','r4_stock_cmdline_restore_roundtrip_passed':True,'r3_failed_boot_sha256':'b63d37ebc77b0e25c9b670966fa59fbbf8f582ced89c43da1338cbec9f27b40d','r10_r3_physical_boot_failed':True,'r4_physical_boot_tested':True,'r4_physical_boot_failed':True,'stock_ezl1_byh4_boot_tested':True,'stock_ezl1_byh4_boot_completed':True,'r5_physical_boot_tested':False,'root_cause_proven':False
    }
    evidence=load(Path(__file__).with_name('byh4-adb-preflight.json'))
    require(evidence['r10_image_sha256']==abi['r4_image_sha256'] and evidence['source_boot_sha256']==receipt['byh4_source_boot_sha256'] and evidence['repack_roundtrip_passed'] is True and evidence['actual_adb_target_guard_passed'] is True and evidence['boot_partition_unchanged'] is True and evidence['r10_physical_boot_tested'] is False,'BYH4 preflight evidence mismatch')
    (stage/'BYH4-R4-HISTORICAL-ADB-PREFLIGHT.json').write_text(json.dumps(evidence,indent=2)+'\n')
    r4=load(Path(__file__).with_name('r4-bootloop-diagnostic.json'))
    require(r4['r10_image_sha256']==abi['r4_image_sha256'] and r4['r3_failed_boot_sha256']==receipt['r3_failed_boot_sha256'] and r4['stock_cmdline_roundtrip_passed'] is True and r4['boot_partition_unchanged'] is True and r4['r4_physical_boot_tested'] is False,'R4 diagnostic evidence mismatch')
    (stage/'R4-HISTORICAL-PREFLIGHT.json').write_text(json.dumps(r4,indent=2)+'\n')
    (stage/'FIRMWARE-TARGET.json').write_text(json.dumps(receipt,indent=2)+'\n')
    (stage/'TEST-SCOPE.txt').write_text(
       'KAOSLAB R10 R5 KERNEL TEST ONLY\n'
       'SM-S928B / SM-S928B/DS, EUX, S928BXXS6EZL1 only.\n'
       'Stock ABI, R9 comparison, R5 KPM physical-memory ABI, byte-exact recovery and installer preflight passed.\n'
       'Physical boot and full ZeroMount legacy/runtime compatibility are NOT verified.\n'
       'No old ZeroMount LKM or separate ReSuSFS/ZeroMount module ZIP is bundled.\n'
       'Existing module settings are not altered by the installer. Existing incompatible modules can still cause boot problems.\n'
       'The runtime SUSFS symbol switch is unsupported. Not an all-functions final release.\n'
       'Keep a verified original boot backup and a recovery path before testing. The installer refuses mismatched or unavailable device identification.\n'
       'OrangeFox ROM metadata requires matching firmware and CSC. BYH4 accepts only the verified original EZL1 boot or exact failed R3 boot hash, capacity and unlocked state. No bootloader update.\n'
       'R4 physically bootlooped with a watchdog reset; verified original EZL1 boot completed on BYH4. R5 corrects an exact Linux 6.1 physical-memory API mismatch while retaining the KPM engine and linked kernel. R5 physical boot is UNTESTED; the complete root cause is not proven. The original boot is the verified recovery baseline.\n'
    )
    paths={x.relative_to(stage).as_posix() for x in stage.rglob('*') if x.is_file()}
    require(not any(x.endswith(('.ko','.ko.gz','.ko.xz','.ko.zst','.zip')) or x.startswith('modules/') for x in paths),'Unexpected bundled external module')
    with zipfile.ZipFile(a.output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for path in sorted(stage.rglob('*')):
            if path.is_file():z.write(path,path.relative_to(stage).as_posix())
    with zipfile.ZipFile(a.output) as z:
        require(z.testzip() is None and set(z.namelist())==paths,'Corrupt or unexpected ZIP contents')
        require(hashlib.sha256(z.read('Image')).hexdigest()==receipt['image_sha256'],'Image hash changed during packaging')
        require(json.loads(z.read('FIRMWARE-TARGET.json'))['test_build'] is True,'Missing test scope evidence')
    (a.output.parent/(a.output.name+'.sha256')).write_text(sha(a.output)+'  '+a.output.name+'\n')
    print(json.dumps({'test_zip_created':True,'filename':a.output.name,'zip_sha256':sha(a.output),'bytes':a.output.stat().st_size,'full_release_ready':False,'device_boot_tested':False,'external_modules_included':False},indent=2))
if __name__=='__main__':main()
