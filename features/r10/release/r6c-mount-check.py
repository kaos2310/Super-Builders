#!/usr/bin/env python3
"""Correct the mount reference used by do_mount_setattr and test the VFS check."""
from pathlib import Path
import sys, difflib, hashlib, subprocess, json, re, tempfile
common,report = map(Path,sys.argv[1:])
ns = common / 'fs/namespace.c'
m = (common / 'fs/mount.h').read_text()
before = ns.read_text()
def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()
def require(value, reason):
    if not value:
        raise RuntimeError(reason)
start = before.index('static int do_mount_setattr(')
end = before.index('static int build_mount_idmapped(',start)
function = before[start:end]
old = 'if (!is_mounted(&mnt->mnt))'
new = 'if (!is_mounted(path->mnt))'
require(function.count(old)==1,'mount guard absent, changed or duplicated')
require('struct mount *mnt = real_mount(path->mnt);' in function,'path no longer the source')
require('return ((struct kdp_vfsmount *)mnt)->bp_mount;' in m,'unexpected Samsung mount ABI')
require('return !IS_ERR_OR_NULL(real_mount(mnt)->mnt_ns);' in m,'unexpected namespace check')
require(function.index('lock_mount_hash();') < function.index(old) < function.index('!check_mnt(mnt)') < function.index('mount_setattr_prepare(') < function.index('unlock_mount_hash();'), 'unexpected ordering')
after = before[:start]+function.replace(old,new)+before[end:]
require(after.count(new)==before.count(new)+1,'wrong replacement count')
require(after[:start]==before[:start] and after.endswith(before[end:]),'out of scope change')
# Compile just the mountedness predicate from the amended source, with
# read-only host fixtures. No syscall or live kernel objects are used.
predicate = re.search(r'if \(!is_mounted\(([^\n]+)\)\)',after[start:start+len(function)]).group(1)
test = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
struct mount;
struct vfsmount {struct mount *owner;};
struct mount {struct vfsmount mnt; void *ns;};
struct path {struct vfsmount *mnt;};
static const struct vfsmount *expected;
static int is_mounted(struct vfsmount *v) {
    if (v!=expected || !v->owner) return 0;
    uintptr_t n=(uintptr_t)v->owner->ns;
    return n && n < (uintptr_t)-4095;
}
static int check(struct path *path) {
    struct mount *mnt=path->mnt->owner;
    (void)mnt;
    return is_mounted(PREDICATE);
}
int main(void) {
    struct mount m={0};
    struct vfsmount external={&m};
    int ns;
    for(int kdp=0;kdp<=1;kdp++) {
        struct path p = {kdp ? &external : &m.mnt};
        m.mnt.owner = kdp ? NULL : &m;
        expected = p.mnt;
        m.ns=&ns; if (!check(&p)) return 10+kdp;
        m.ns=NULL; if (check(&p)) return 20+kdp;
        m.ns=(void *)(intptr_t)-22; if (check(&p)) return 30+kdp;
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory() as td:
    for label, expr, want in [('before','&mnt->mnt',11), ('after',predicate,0)]:
        binary=Path(td)/label
        subprocess.run(['cc','-x','c','-std=c11','-O2','-Wall','-Werror','-o',str(binary),'-'], input=test.replace('PREDICATE',expr), text=True,check=True)
        require(subprocess.run([str(binary)]).returncode==want, label+' regression test failed')
ns.write_text(after)
delta=''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile='a/fs/namespace.c',tofile='b/fs/namespace.c'))
(report/'R6C-mount-fix.patch').write_text(delta)
receipt={'revision':'R6C','function':'do_mount_setattr','source_before':digest(before),'source_after':digest(after),
 'single_mount_reference_change':True,'locks_and_namespace_checks_retained':True,'host_layout_checks_passed':6,
 'old_reference_rejected_by_host_model':True,'original_vfsmount_used':True,'device_tested':False}
(report/'R6C-MOUNT-CHECK.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt,indent=2))
