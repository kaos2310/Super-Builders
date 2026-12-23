#!/usr/bin/env python3
"""A/B diagnostic: unchanged linked kernel; intentionally omit KPM post-link engine."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, shutil, struct, subprocess, zipfile

def require(test, message):
    if not test: raise ValueError(message)
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def load(p): return json.loads(p.read_text())

def main():
    parser=argparse.ArgumentParser()
    for n in ('template','manifest','script','original','previous','stock','symvers','system-map','r5-abi','output'):
        parser.add_argument('--'+n,type=Path,required=True)
    a=parser.parse_args()
    require(a.output.name.endswith('-DIAGNOSTIC-NO-KPM-ENGINE.zip'),'Diagnostic filename required')
    require(not a.output.exists(),'Refuse overwrite')
    raw='e7af223ce81fec20bc0c5d057dabde9fc1f4b0bfc00477d7bfa1c0ff8b58bb00'
    r5='31e5b50cf0c260a0fddc7bfd8c51c8b6b6c933d139e75bcca62aa10b49080e27'
    r5boot='e2f964a70488803cd521f6f1438207fd1e8d3087d34592476c688d966df0bfa7'
    oldstock='b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668'
    require(sha(a.original)==raw and sha(a.previous)==r5,'Input images differ from exact reviewed build')
    abi=load(a.r5_abi)
    require(abi['linked_original_sha256']==raw and abi['r5_image_sha256']==r5 and abi['r5_physical_api_selection_confirmed'] is True,'Incorrect lineage')
    s=load(a.stock)
    require(s['firmware']=='S928BXXS6EZL1' and s['csc']=='EUX' and s['stock_abi_passed'] is True,'Stock ABI not verified')
    require(s['linked_symvers_sha256']==sha(a.symvers) and s['stock_unique_imports']==5471 and sum(s['partition_module_counts'].values())==882,'Stock verification provenance mismatch')
    b=a.original.read_bytes()
    sy={}
    for l in a.system_map.read_text().splitlines():
        p=l.split()
        if len(p)>=3: sy[p[2]]=int(p[0],16)
    branch=struct.unpack_from('<I',b,4)[0]
    require(branch>>26==5,'Expected raw ARM64 entry branch')
    delta=branch&0x3ffffff
    if delta&(1<<25): delta-=1<<26
    entry=4+delta*4
    require(entry==sy['primary_entry']-sy['_text'],'Raw branch does not target original primary_entry')
    require(struct.unpack_from('<Q',b,16)[0]==sy['_end']-sy['_text'],'Raw image memory extent mismatch')
    require(len(b)==53504512,'Unexpected raw image length')
    packager=Path(__file__).with_name('package-anykernel.py')
    spec=importlib.util.spec_from_file_location('strict_packager',packager);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    mod.image_config(a.original)
    require(mod.image_config(a.original)==mod.image_config(a.previous),'Config differs from R5')
    expected=mod.template_check(a.template,a.manifest,a.script)
    a.output.parent.mkdir(exist_ok=True,parents=True)
    stage=a.output.parent/'linked-diagnostic-stage'
    require(not stage.exists(),'Stale staging directory')
    stage.mkdir()
    for path in expected:
        dst=stage/path;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(a.template/path,dst)
    script=a.script.read_text()
    old='kernel.string=KAOSLAB R10 - SM-S928B S928BXXS6EZL1 EUX'
    require(script.count(old)==1,'Unexpected installer label')
    script=script.replace(old,'kernel.string=KAOSLAB R10 R6A LINKED-ONLY DIAGNOSTIC - SM-S928B S928BXXS6EZL1 EUX',1)
    old='        '+oldstock+') r10_cmdline_mode=stock_empty ;;'
    require(script.count(old)==1,'Expected stock hash guard missing')
    script=script.replace(old,old+'\n        '+r5boot+') r10_cmdline_mode=stock_empty ;;',1)
    script=script.replace('audited EZL1 baseline or failed R3.','audited EZL1 baseline or exact failed R3/R5.')
    old='# boot install\nsplit_boot'
    require(script.count(old)==1,'Expected installer flow missing')
    script=script.replace(old,'ui_print "  -> R6A LINKED-ONLY DIAGNOSTIC: no KPM runtime engine."\nui_print "  -> KPM functions not available in this diagnostic."\nui_print "  -> No external modules; no bootloader update."\n\n'+old,1)
    (stage/'anykernel.sh').write_text(script)
    shutil.copymode(a.script,stage/'anykernel.sh')
    mod.template_check(a.template,a.manifest,stage/'anykernel.sh')
    subprocess.run(['bash','-n',str(stage/'anykernel.sh')],check=True)
    shutil.copy2(a.original,stage/'Image')
    shutil.copy2(a.stock,stage/'EZL1-STOCK-ABI.json')
    receipt={'revision':'R6A','scope':'explicitly authorized linked-only diagnostic, not final release','firmware':'S928BXXS6EZL1','csc':'EUX','model':'SM-S928B','bootloader':'S928BXXS4BYH4','image_sha256':raw,'r5_image_sha256':r5,'r5_failed_boot_partition_sha256':r5boot,'verified_stock_boot_sha256':oldstock,'linked_input_run_id':51228746590,'linked_input_artifact_id':17619942035,'kpm_config_enabled':True,'kpm_runtime_engine_included':False,'kpm_runtime_functions_available':False,'stock_abi_passed':True,'linked_config_unchanged_vs_r5':True,'linked_entry_targets_primary_entry':True,'stock_security_config_kept':True,'stock_ezl1_byh4_boot_completed':True,'r5_physical_boot_failed':True,'r5_reset_reason':'TZBSP_ERR_FATAL_NON_SECURE_WDT','physical_boot_tested':False,'full_release_ready':False,'bootloader_update_included':False,'external_modules_included':False,'samsung_source_provenance':'EZJ1 base plus EZK1 overlay; exact EZL1 OSRC source not listed at audit time'}
    (stage/'R6A-DIAGNOSTIC.json').write_text(json.dumps(receipt,indent=2)+'\n')
    (stage/'DIAGNOSTIC-SCOPE.txt').write_text(
      'R6A LINKED-ONLY BOOT DIAGNOSTIC -- NOT A FULL RELEASE\n'
      'Exact R5 linked kernel before KPM post-link transformation. CONFIG_KPM=y remains, but runtime engine is absent; KPM functions cannot be tested.\n'
      'Purpose: distinguish failure of linked kernel from failure introduced by KPM post-link transformation. Boot outcome is not yet known.\n'
      'All original linked kernel settings are unchanged. No bootloader update or external modules.\n'
      'SM-S928B, EUX, EZL1, audited BYH4. Retain the verified stock boot backup and recovery access.\n')
    paths={p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()}
    require(not any(p.endswith(('.ko','.ko.gz','.ko.xz','.ko.zst','.zip')) or p.startswith('modules/') for p in paths),'Unexpected external module')
    with zipfile.ZipFile(a.output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in sorted(stage.rglob('*')):
            if p.is_file(): z.write(p,p.relative_to(stage).as_posix())
    with zipfile.ZipFile(a.output) as z:
        require(z.testzip() is None and set(z.namelist())==paths,'Corrupt or unexpected ZIP')
        require(hashlib.sha256(z.read('Image')).hexdigest()==raw,'Diagnostic Image changed')
    (a.output.parent/(a.output.name+'.sha256')).write_text(sha(a.output)+'  '+a.output.name+'\n')
    print(json.dumps({'diagnostic_zip_created':True,'filename':a.output.name,'sha256':sha(a.output),'image_sha256':raw,'stock_abi_passed':True,'kpm_runtime_engine_included':False,'device_boot_tested':False},indent=2))
if __name__=='__main__':main()
