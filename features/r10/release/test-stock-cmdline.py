#!/usr/bin/env python3
"""Exercise R4 boot cmdline transformation in isolated temporary files."""
from pathlib import Path
import tempfile, subprocess, sys, json, zipfile, shlex
p=Path(sys.argv[1])
if p.suffix=='.zip':
    with zipfile.ZipFile(p) as z: content=z.read('anykernel.sh').decode()
else: content=p.read_text()
begin='# BEGIN R4 STOCK CMDLINE POLICY\n'
end='# END R4 STOCK CMDLINE POLICY\n'
assert content.count(begin)==1 and content.count(end)==1
policy=content.split(begin,1)[1].split(end,1)[0]
assert content.index('\nsplit_boot\n')<content.index(begin)<content.index(end)<content.index('\n    flash_boot\n')
subprocess.run(['sh','-n'],input=policy,text=True,check=True)
cases=[
    ('source_stock_empty','stock_empty','header','',True,''),
    ('source_stock_unexpected','stock_empty','header','unexpected',False,'unexpected'),
    ('failed_r3_header','restore_failed_r3','header','kasan=off log_buf_len=4M',True,''),
    ('failed_r3_text','restore_failed_r3','cmdline.txt','kasan=off log_buf_len=4M',True,''),
    ('failed_r3_unexpected','restore_failed_r3','header','kasan=off other=1',False,'kasan=off other=1'),
    ('preserve_other_stock','preserve','header','stock=1',True,'stock=1'),
    ('missing_metadata','restore_failed_r3','none','',False,''),
]
report=[]
for name,mode,kind,start,expect,end_value in cases:
    with tempfile.TemporaryDirectory() as td:
        d=Path(td); f=d/kind
        if kind=='header':f.write_text('name=test\ncmdline='+start+'\n')
        elif kind=='cmdline.txt':f.write_text(start)
        mock='ui_print() { printf "%s\\n" "$*"; }\nabort() { printf "%s\\n" "$*"; exit 91; }\n'
        mock+='r10_cmdline_mode='+shlex.quote(mode)+'\nSPLITIMG='+shlex.quote(td)+'\n'
        res=subprocess.run(['sh','-c',mock+policy+'\nprintf "POLICY-PASS\\n"\n'],capture_output=True,text=True,timeout=10)
        assert (res.returncode==0 and 'POLICY-PASS' in res.stdout)==expect,(name,res.returncode,res.stdout,res.stderr)
        if not expect: assert res.returncode==91
        if kind=='header':
            assert f.read_text()=='name=test\ncmdline='+end_value+'\n',(name,f.read_text())
        elif kind=='cmdline.txt': assert f.read_text()==end_value
        report.append({'case':name,'passed':True,'allow':expect})
print(json.dumps({'stock_cmdline_policy_passed':True,'cases':report,'physical_boot_tested':False},indent=2))
