#!/usr/bin/env python3
"""Host-only type check of the public Linux kallsyms match iterator.
Use a simulated symbol table. Do not execute or package an engine or device image.
"""
import json, re, hashlib, subprocess, sys, tempfile, zipfile, difflib
from pathlib import Path
src,report=map(Path,sys.argv[1:])
report.mkdir(exist_ok=True)
def require(cond,why):
    if not cond: raise ValueError(why)
def pinned(name,digest):
    raw=(src/name).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==digest,name+' checksum mismatch')
    return raw.decode()
samsung=pinned('kallsyms.c','c31d5c7b27b7dc435a0764fd3e21c9698b1df0024e9757895c014cd9b319659d')
old=pinned('old.c','e3707552a5bb92f67773417eb51083033366bf3c8b92e5dc1c91b15ea2fab98e')
current=pinned('current.c','66ffb869bef8287dcfc4c0ae879c1fb13b23e21d0ccf504a1cf30623f73bc733')
require('fn(data, namebuf, NULL, kallsyms_sym_address(i))' in samsung,'unexpected 6.1 Samsung callback signature')
with zipfile.ZipFile(src/'baseline.zip') as archive:
    system_map=archive.read('r10-sources/build/System.map').decode()
    img=archive.read('r10-sources/build/arch/arm64/boot/Image')
    require(hashlib.sha256(img).hexdigest()=='a85690e88a16783ce355718f87dfe2f704a137988ae6012992e33382af176415','wrong R6B image')
    require(b'Linux version 6.1.162-android14-11-34343818-abS928BXXS6EZL1 ' in img,'wrong release')
    for symbol in ('kallsyms_on_each_match_symbol','kallsyms_on_each_symbol'):
        require(re.search(r'^\w+ [Tt] '+symbol+'$',system_map,re.M),'missing '+symbol)
def body(s):
    first=s.index('static int kallsyms_on_each_match_symbol_cb(')
    last=s.index('KP_EXPORT_SYMBOL(kallsyms_on_each_match_symbol)',first)
    return s[first:last]
legacy=body(old); candidate=body(current)
require(legacy.count('kver <= VERSION(6, 1, 0)')==1,'unknown baseline')
fixed=legacy.replace('kver <= VERSION(6, 1, 0)','kver < VERSION(6, 2, 0)')
require(fixed==candidate,'unexpected non-ABI change')
require(old.count(legacy)==1,'ambiguous edit')
repaired=old.replace(legacy,fixed)
patch=''.join(difflib.unified_diff(old.splitlines(True),repaired.splitlines(True),fromfile='a/kernel/base/start.c',tofile='b/kernel/base/start.c'))
require(patch.count('\n@@ ')==1,'unexpected patch scope')
(report/'match-iterator-6.1.patch').write_text(patch)
# For the legacy branch, fail the test before any call with the wrong type.
# Both stubs do real callback dispatch using exact, compatible C types.
pre=r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define likely(x) (x)
#define unlikely(x) (x)
#define kp_symbol_scan_strcmp strcmp
#define VERSION(a,b,c) (((a)<<16)+((b)<<8)+(c))
struct module;
struct kallsyms_match_symbol_context {
    int (*fn)(void*, unsigned long);
    const char *name;
    void *data;
};
typedef int (*iter4_t)(int (*)(void *,const char *,struct module *,unsigned long),void *);
typedef int (*iter3_t)(int (*)(void *,const char *,unsigned long),void *);
static unsigned kver;
static int route;
static int (*kernel_kallsyms_on_each_match_symbol)(int (*)(void*,unsigned long),const char*,void*);
static iter4_t kallsyms_on_each_symbol;
static iter3_t test_iterator3;
static int four(int (*cb)(void*,const char*,struct module*,unsigned long),void *data) {
    route=4;
    if(cb(data,"skip",NULL,11UL)) return -1;
    return cb(data,"fixture",NULL,77UL);
}
static int three(int (*cb)(void*,const char*,unsigned long),void *data) {
    route=3;
    if(cb(data,"skip",11UL)) return -1;
    return cb(data,"fixture",77UL);
}
static int exact(int (*cb)(void*,unsigned long),const char *name,void *data) {
    route=2;
    return strcmp(name,"fixture")==0 ? cb(data,77UL) : -1;
}
"""
post=r"""
static int receive(void *data,unsigned long number) {
    *(unsigned long *)data=number;
    return 17;
}
int main(void) {
    const unsigned versions[]={VERSION(6,1,0),VERSION(6,1,1),VERSION(6,1,162),VERSION(6,2,0)};
    kallsyms_on_each_symbol=four;test_iterator3=three;
    for(int i=0;i<4;i++) {
        kver=versions[i];
        for(int fast=0;fast<2;fast++){
            unsigned long value=0;
            route=0;
            kernel_kallsyms_on_each_match_symbol=fast?exact:NULL;
            if(kallsyms_on_each_match_symbol(receive,"fixture",&value)!=17 || value!=77UL) return 1;
            printf("%d %d %d\n",i,fast,route);
        }
    }
    kernel_kallsyms_on_each_match_symbol=NULL; kallsyms_on_each_symbol=NULL;
    if(kallsyms_on_each_match_symbol(receive,"fixture",NULL)) return 2;
    if(kallsyms_on_each_match_symbol(NULL,"fixture",NULL)) return 3;
    if(kallsyms_on_each_match_symbol(receive,NULL,NULL)) return 4;
    return 0;
}
"""
def test(unit,label):
    match=re.search(r'    kallsyms_on_each_symbol_nomod_t kallsyms_on_each_symbol_nomod =\s*\(kallsyms_on_each_symbol_nomod_t\)kallsyms_on_each_symbol;',unit)
    require(match,'unrecognized iterator cast')
    unit=unit[:match.start()]+'    iter3_t kallsyms_on_each_symbol_nomod = test_iterator3;'+unit[match.end():]
    with tempfile.TemporaryDirectory() as d:
        exe=Path(d)/label
        subprocess.run(['cc','-x','c','-std=c11','-Wall','-Wextra','-Werror','-O2','-fsanitize=undefined','-fno-sanitize-recover=all','-o',str(exe),'-'],input=pre+unit+post,text=True,check=True)
        return [list(map(int,l.split())) for l in subprocess.check_output([str(exe)],text=True).splitlines()]
a=test(legacy,'legacy');b=test(body(repaired),'repaired')
require(a==[[i,f,2 if f else 4 if i==0 else 3] for i in range(4) for f in (0,1)],'legacy control did not match')
require(b==[[i,f,2 if f else 4 if i<3 else 3] for i in range(4) for f in (0,1)],'unexpected corrected dispatch')
result={'target':'S928BXXS6EZL1','base':'R6B','linux':'6.1.162','public_match_iterator_present':True,
 'host_test_only':True,'mock_callbacks':True,'direct_match_path_passed_before_and_after':True,
 'fallback_arity_required':4,'fallback_arity_before':a[4][2],'fallback_arity_corrected':b[4][2],
 'selection_tests_per_variant':8,'negative_tests_per_variant':3,'upstream_public_iterator_equivalent':True,
 'patch_scope':'public match iterator only','engine_integrated':False,'phone_test_of_fix':False,
 'earlier_watchdog_cause_established':False,'flashable_artifact':False}
(report/'callback-compatibility.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
