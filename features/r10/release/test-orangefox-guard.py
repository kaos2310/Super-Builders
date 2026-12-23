#!/usr/bin/env python3
"""Exercise only the target guard; no updater, mount or boot image I/O."""
import json, shlex, subprocess, sys, zipfile
from pathlib import Path

path=Path(sys.argv[1])
if path.suffix=='.zip':
    with zipfile.ZipFile(path) as z:
        script=z.read('anykernel.sh').decode()
else:
    script=path.read_text()
begin='# BEGIN R10 TARGET GUARD\n'
end='# END R10 TARGET GUARD\n'
assert script.count(begin)==1 and script.count(end)==1
guard=script.split(begin,1)[1].split(end,1)[0]
assert script.index(end)<script.index('\nsplit_boot\n')
subprocess.run(['sh','-n'],input=guard,text=True,check=True)
target='S928BXXS6EZL1'
fp='samsung/e3qxxx/e3q:14/UP1A.231005.007/S928BXXS6EZL1:user/release-keys'
fox={
    'ro.product.model':'SM-S928B','ro.product.vendor.model':'SM-S928B',
    'ro.product.device':'e3q','ro.build.PDA':'','ro.csc.sales_code':'',
    'ro.boot.sales_code':'EUX','orangefox.system.incremental':target,
    'orangefox.system.fingerprint':fp,'ro.build.version.incremental':target,
    'ro.build.fingerprint':fp,'ro.boot.bootloader':target,'ro.bootloader':target,
    'ro.boot.vbmeta.device_state':'unlocked'
}
stock={key:value for key,value in fox.items() if not key.startswith('orangefox.')}
stock.update({'ro.build.PDA':target,'ro.csc.sales_code':'EUX'})
cases=[]
def case(name, base, expected, message=None, **changes):
    props=dict(base);props.update(changes)
    cases.append((name,props,expected,message))
case('normal_exact_ezl1',stock,True)
case('orangefox_missing_pda_csc_exact_ezl1',fox,True)
byh4={**fox,'ro.boot.bootloader':'S928BXXS4BYH4','ro.bootloader':'S928BXXS4BYH4'}
case('actual_adb_snapshot_mixed_bootloader',byh4,True)
case('exact_failed_R3_source_boot',byh4,True,__hash='b63d37ebc77b0e25c9b670966fa59fbbf8f582ced89c43da1338cbec9f27b40d')
case('byh4_wrong_boot_digest',byh4,False,'source boot hash differs',__hash='0'*64)
case('byh4_wrong_boot_capacity',byh4,False,'boot partition capacity differs',__capacity='33554432')
case('byh4_wrong_target_partition',byh4,False,'boot target differs',__target='/dev/block/other')
case('byh4_locked_device',byh4,False,'requires the previously verified unlocked',**{'ro.boot.vbmeta.device_state':'locked'})
case('byh4_missing_bootloader_property',byh4,False,'requires concordant bootloader',**{'ro.bootloader':''})
case('byh4_hash_unavailable',byh4,False,'Cannot verify BYH4',__hash_error='1')
case('wrong_bootloader',fox,False,'Unverified bootloader',**{'ro.boot.bootloader':'S928BXXS5OTHER','ro.bootloader':'S928BXXS5OTHER'})
case('wrong_pda_even_with_fox_target',fox,False,'Requires firmware',**{'ro.build.PDA':'S928BXXU6EZJB'})
case('wrong_fox_incremental',fox,False,'Missing PDA',**{'orangefox.system.incremental':'S928BXXU6EZJB'})
case('missing_fox_incremental',fox,False,'Missing PDA',**{'orangefox.system.incremental':''})
case('wrong_fox_fingerprint',fox,False,'fingerprint does not match',**{'orangefox.system.fingerprint':fp.replace(target,'S928BXXU6EZJB')})
case('conflicting_android_incremental',fox,False,'incremental disagree',**{'ro.build.version.incremental':'other'})
case('conflicting_android_fingerprint',fox,False,'fingerprints disagree',**{'ro.build.fingerprint':'other'})
case('wrong_model',fox,False,'Requires SM-S928B',**{'ro.product.model':'SM-S926B'})
case('wrong_vendor_model',fox,False,'Conflicting vendor model',**{'ro.product.vendor.model':'SM-S926B'})
case('wrong_device',fox,False,'Requires e3q',**{'ro.product.device':'e2s'})
case('wrong_csc',fox,False,'Requires EUX',**{'ro.boot.sales_code':'XAA'})
case('missing_csc',fox,False,'Requires EUX',**{'ro.boot.sales_code':''})
case('conflicting_csc',stock,False,'Conflicting boot CSC',**{'ro.boot.sales_code':'XAA'})
case('missing_bootloader',fox,False,'Unverified bootloader: unknown',**{'ro.boot.bootloader':'','ro.bootloader':''})
case('conflicting_bootloader',fox,False,'Conflicting bootloader',**{'ro.bootloader':'S928BXXS4BYH4'})
report=[]
for name,props,expected,message in cases:
    mock='getprop() { case "$1" in\n'
    mock+=''.join('  '+shlex.quote(k)+') printf "%s\\n" '+shlex.quote(v)+' ;;\n' for k,v in props.items())
    mock+='  *) printf "\\n" ;;\nesac; }\n'
    mock+='ui_print() { printf "%s\\n" "$*"; }\nabort() { printf "%s\\n" "$*"; exit 91; }\n'
    # Mock read-only block probes. No actual block device is used by this test.
    mock+='BLOCK=/dev/block/bootdevice/by-name/boot\n'
    mock+='readlink() { case "$2" in /dev/block/by-name/boot) printf "%s\\n" /dev/block/sda27 ;; *) printf "%s\\n" '+shlex.quote(props.get('__target','/dev/block/sda27'))+' ;; esac; }\n'
    mock+='blockdev() { printf "%s\\n" '+shlex.quote(props.get('__capacity','100663296'))+'; }\n'
    if props.get('__hash_error'):
        mock+='sha256sum() { return 1; }\n'
    else:
        mock+='sha256sum() { printf "%s  /dev/block/by-name/boot\\n" '+shlex.quote(props.get('__hash','b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668'))+'; }\n'
    p=subprocess.run(['sh','-c',mock+guard+'\nprintf "GUARD-PASS\\nCMDLINE-MODE=%s\\n" "$r10_cmdline_mode"\n'],capture_output=True,text=True,timeout=10)
    passed=p.returncode==0 and 'GUARD-PASS' in p.stdout
    assert passed==expected,(name,p.returncode,p.stdout,p.stderr)
    if not expected:
        assert p.returncode==91 and message in p.stdout and 'GUARD-PASS' not in p.stdout,(name,p.stdout)
    if name=='actual_adb_snapshot_mixed_bootloader':
        assert 'Firmware identity confirmed using OrangeFox ROM metadata.' in p.stdout and 'BYH4/EZL1 exact source boot verified' in p.stdout
    if name=='exact_failed_R3_source_boot':
        assert 'CMDLINE-MODE=restore_failed_r3' in p.stdout
    report.append({'case':name,'expected_allow':expected,'observed_allow':passed,'passed':True,'output':p.stdout.strip()})
print(json.dumps({'guard_tests_passed':True,'cases':report,'physical_flash_tested':False},indent=2))
