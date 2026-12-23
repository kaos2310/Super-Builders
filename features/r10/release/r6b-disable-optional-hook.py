#!/usr/bin/env python3
"""Disable the optional SELinux-hide feature in the explicitly authorized diagnostic.
No change to the actual SELinux enforcement, policy, Samsung protections or KPM config.
"""
import difflib, hashlib, json, re, sys
from pathlib import Path
import subprocess
nova,out=map(Path,sys.argv[1:])
assert subprocess.check_output(['git','-C',str(nova),'rev-parse','HEAD'],text=True).strip()=='0635e35c6e6348f3be3502b1cadc56dfa9684ba5'
p=nova/'kernel/feature/selinux_hide.c'
before=p.read_text()
s=before
def insert_after(pattern, extra):
    global s
    found=list(re.finditer(pattern,s,re.M))
    assert len(found)==1, pattern
    pos=found[0].end()
    s=s[:pos]+extra+s[pos:]

# Keep original helper references intact so the compiler can check types,
# but no path may run hook initialization, even on a persisted enable request.
insert_after(r'^static int ksu_selinux_hide_enable\(\)\s*\{\s*int ret;','\n    return -EOPNOTSUPP; /* R6B: unavailable */')
insert_after(r'^static int selinux_hide_feature_set\(u64 value\)\s*\{\s*bool enable = value != 0;\s*int ret = 0;','\n    if (enable) {\n        pr_info("R6B: optional SELinux hide unavailable\\n");\n        return -EOPNOTSUPP;\n    }')
insert_after(r'^void ksu_selinux_hide_handle_second_stage\(\)\s*\{','\n    return; /* R6B: no fake status */')
insert_after(r'^void ksu_selinux_hide_handle_post_fs_data\(\)\s*\{','\n    return; /* R6B: no fake status */')
insert_after(r'^void __init ksu_selinux_hide_init\(\)\s*\{\s*if \(ksu_register_feature_handler\(&selinux_hide_handler\)\) \{\s*pr_err\("Failed to register selinux_hide feature handler\\n"\);\s*\}','\n    pr_info("R6B: optional SELinux hide unavailable\\n");\n    return; /* no hook or fake status setup */')
assert s!=before
p.write_text(s)
sha=lambda t:hashlib.sha256(t.encode()).hexdigest()
out.write_text(json.dumps({'revision':'R6B','nova_pin':'0635e35c6e6348f3be3502b1cadc56dfa9684ba5','file':str(p.relative_to(nova)),'before_sha256':sha(before),'after_sha256':sha(s),'feature_enable_rejected':True,'activation_helper_unreachable':True,'init_hook_setup_unreachable':True,'second_stage_fake_status_disabled':True,'post_fs_data_fake_status_disabled':True,'original_backup_cleanup_kept':True,'actual_selinux_policy_not_modified_by_this_delta':True,'physical_boot_tested':False},indent=2)+'\n')
out.with_suffix('.patch').write_text(''.join(difflib.unified_diff(before.splitlines(True),s.splitlines(True),fromfile='a/kernel/feature/selinux_hide.c',tofile='b/kernel/feature/selinux_hide.c')))
print(out.read_text())
