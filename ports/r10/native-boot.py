#!/usr/bin/env python3
"""Preserve the audited EZL1 direct init.rc path in an experimental manual adapter."""
from pathlib import Path
import re
import sys
common, nova, profile, patch = map(Path, sys.argv[1:])

def once(s, old, new):
    assert s.count(old) == 1, (old[:120], s.count(old))
    return s.replace(old, new, 1)

def bounds(s, sig):
    matches = list(re.finditer(r"(?m)^" + re.escape(sig) + r"\s*\{", s))
    assert len(matches) == 1, (sig,len(matches))
    a=matches[0].start()
    start=matches[0].end()
    depth=1
    for b in range(start,len(s)):
        depth+=(s[b]=="{")-(s[b]=="}")
        if not depth:
            return a,b+1
    raise AssertionError(sig)

def function(s,sig):
    a,b=bounds(s,sig)
    return s[a:b]

def transplant(s, donor, sig):
    a,b=bounds(s,sig)
    return s[:a]+function(donor,sig)+s[b:]

p=nova/"kernel/runtime/ksud_integration.c"
source=p.read_text()
r9=(profile/"nova/kernel/runtime/ksud_integration.c").read_text()
assert "DEFINE_STATIC_KEY_TRUE(ksu_is_init_rc_hook_enabled);" in source
# Retain the exact Samsung PID 1 and mounted path checks and the R9
# file_operations-copy/overflow handling, but use the manual adapter's
# existing static key as its only lifetime state.
source=transplant(source,r9,"static bool is_init_rc(struct file *fp)")
source=transplant(source,r9,"static void ksu_install_rc_hook(struct file *file)")
source=once(source,"    stop_init_rc_hook();","    if (static_key_enabled(&ksu_is_init_rc_hook_enabled))\n        static_branch_disable(&ksu_is_init_rc_hook_enabled);")
wrappers=[]
for sig in ("void ksu_boot_prepare_init_read(unsigned int fd)",
            "void ksu_boot_adjust_init_stat(unsigned int fd, loff_t *size)"):
    assert sig not in source
    f=function(r9,sig)
    f=once(f,"READ_ONCE(init_rc_io_active)","static_key_enabled(&ksu_is_init_rc_hook_enabled)")
    wrappers.append(f)
source+="\n\n"+"\n\n".join(wrappers)+"\n"
for inc in ("#include <linux/ksu_boot_rc.h>", "#include <linux/overflow.h>"):
    if inc not in source:
        source=inc+"\n"+source
# Nova 35204 retains one input-event call to the original deferred stop
# routine. The manual adapter removed its syscall/kprobe implementation.
# Keep the call's asynchronous behavior: input callbacks may hold a spinlock,
# whereas static_branch_disable can sleep. Do not stub the call or disable
# the safe-mode input hook unconditionally.
remaining_stop = "ksu_stop_input_hook_runtime();"
assert source.count(remaining_stop) == 1
assert "#include <linux/workqueue.h>" in source
key = "DEFINE_STATIC_KEY_TRUE(ksu_is_input_hook_enabled);"
source = once(source, key, key + """

static void ksu_manual_stop_input_workfn(struct work_struct *work)
{
    if (static_key_enabled(&ksu_is_input_hook_enabled))
        static_branch_disable(&ksu_is_input_hook_enabled);
}
static DECLARE_WORK(ksu_manual_stop_input_work, ksu_manual_stop_input_workfn);

static void ksu_stop_input_hook_runtime(void)
{
    schedule_work(&ksu_manual_stop_input_work);
}
""")
source = once(source, "void __exit ksu_ksud_exit()\n{",
              "void __exit ksu_ksud_exit()\n{\n    cancel_work_sync(&ksu_manual_stop_input_work);")
p.write_text(source)
# The inherited manual sucompat routine no longer uses the old path local.
# Remove only this unused declaration; keep the existing authorization and
# error-handling logic untouched and continue treating warnings as errors.
p=nova/"kernel/feature/sucompat.c"
s=p.read_text()
sig="static inline int do_ksu_handle_execveat_sucompat(int *fd, const char *filename, struct user_arg_ptr *argv)"
a,b=bounds(s,sig)
body=s[a:b]
assert len(re.findall(r"\bkpath\b",body))==1, "unexpected kpath use"
body=once(body,"    struct path kpath;\n","")
p.write_text(s[:a]+body+s[b:])
print("Reconciled retained deferred input stop and unused sucompat local")
# Remove the additional generic size adjustment. Samsung already calls its
# audited direct boot wrapper in newfstat; there must never be two increments.
p=common/"fs/stat.c"
s=p.read_text()
s=once(s,"#ifdef CONFIG_KSU_SUSFS\n\tif (static_branch_unlikely(&ksu_is_init_rc_hook_enabled))\n\t\tksu_handle_vfs_fstat(fd, &stat->size);\n#endif // #ifdef CONFIG_KSU_SUSFS\n","")
assert s.count("ksu_boot_adjust_init_stat(fd, &stat.size);")==1
p.write_text(s)
# The previous full-feature built-in/manual profile excludes the native
# preinit runner. Keep this explicit in fs/exec.c as well as Nova Kbuild.
p=common/"fs/exec.c"
s=p.read_text()
s=once(s,"#ifdef CONFIG_KSU_SUSFS\n#include <linux/susfs_def.h>","#ifdef CONFIG_KSU_SUSFS\n#define KSU_NO_PREINIT 1\n#include <linux/susfs_def.h>")
p.write_text(s)
assert (common/"fs/read_write.c").read_text().count("ksu_boot_prepare_init_read(fd);")==1
# Native Nova SELinux hooks replace the two conflicting generic manual sections.
parts=re.split(r"(?=^diff --git )",patch.read_text(),flags=re.M)
paths={"security/selinux/hooks.c","security/selinux/selinuxfs.c"}
selected=[]
for part in parts:
    for name in paths:
        if part.startswith(f"diff --git a/{name} b/{name}\n"):
            selected.append(part)
assert len(selected)==2
(common.parent/"susfs-manual-selinux.reverse.patch").write_text("".join(selected))
print("Single EZL1 boot hook preserved in native source candidate")
