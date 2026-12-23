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
    'ro.build.fingerprint':fp,'ro.boot.bootloader':target,'ro.bootloader':target
}
stock={key:value for key,value in fox.items() if not key.startswith('orangefox.')}
stock.update({'ro.build.PDA':target,'ro.csc.sales_code':'EUX'})
cases=[]
def case(name, base, expected, message=None, **changes):
    props=dict(base);props.update(changes)
    cases.append((name,props,expected,message))
case('normal_exact_ezl1',stock,True)
case('orangefox_missing_pda_csc_exact_ezl1',fox,True)
case('actual_adb_snapshot_mixed_bootloader',fox,False,'Unverified bootloader: S928BXXS4BYH4',**{'ro.boot.bootloader':'S928BXXS4BYH4','ro.bootloader':'S928BXXS4BYH4'})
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
    p=subprocess.run(['sh','-c',mock+guard+'\nprintf "GUARD-PASS\\n"\n'],capture_output=True,text=True,timeout=10)
    passed=p.returncode==0 and 'GUARD-PASS' in p.stdout
    assert passed==expected,(name,p.returncode,p.stdout,p.stderr)
    if not expected:
        assert p.returncode==91 and message in p.stdout and 'GUARD-PASS' not in p.stdout,(name,p.stdout)
    if name=='actual_adb_snapshot_mixed_bootloader':
        assert 'Firmware identity confirmed using OrangeFox ROM metadata.' in p.stdout
    report.append({'case':name,'expected_allow':expected,'observed_allow':passed,'passed':True,'output':p.stdout.strip()})
print(json.dumps({'guard_tests_passed':True,'cases':report,'physical_flash_tested':False},indent=2))
