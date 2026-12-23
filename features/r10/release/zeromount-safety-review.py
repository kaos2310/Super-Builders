#!/usr/bin/env python3
"""Conservative source checks for the R10 stability patch (not parity proof)."""
from pathlib import Path
import hashlib,json,re,sys
root=Path(sys.argv[1]);out=Path(sys.argv[2])
s=(root/'fs/zeromount.c').read_text();rd=(root/'fs/readdir.c').read_text();h=(root/'include/linux/zeromount.h').read_text()
def extract(text,anchor):
    start=text.index(anchor);end=text.index('\n}\n',start)+3;return text[start:end]
b=extract(s,'int zeromount_inject_dents_common(');i=extract(s,'static long zeromount_ioctl(');r=extract(rd,'SYSCALL_DEFINE3(getdents64,');pos=extract(s,'bool zeromount_is_injected_pos(')
reads=[m.start() for m in re.finditer(r'rcu_read_lock\(\);',b)];unlocks=[m.start() for m in re.finditer(r'rcu_read_unlock\(\);',b)]
copy=b.index('copy_to_user(*dirent, buffer, used)');commit=b.index('*pos = ZEROMOUNT_MAGIC_POS + v_index;',copy)
checks={
 'usercopy_after_all_rcu_unlocks':len(reads)==len(unlocks)==2 and all(a<c<copy for a,c in zip(reads,unlocks)),
 'buffer_zeroed_and_bounded':'kzalloc(capacity, GFP_KERNEL)' in b and 'min_t(unsigned int, *count, PAGE_SIZE)' in b and 'reclen > capacity - used' in b,
 'no_usercopy_or_put_user_inside_rcu':all(not re.search(r'\b(?:put_user|copy_to_user)\s*\(',b[a:c]) for a,c in zip(reads,unlocks)),
 'cursor_committed_after_successful_copy':copy<commit and '-EFAULT' in b[copy:commit] and 'else {' in b[copy:commit],
 'native_record_word_alignment':bool(re.search(r'offsetof\(struct linux_dirent, d_name\).*?sizeof\(unsigned long\)',b,re.S)),
 'getdents64_propagates_error':'error = zeromount_inject_dents64(' in r and 'if (!error)' in r and 'error == 0 && !buf.prev_reclen' in r,
 'cookie_range_and_enabled_guard':'pos > ZEROMOUNT_MAGIC_POS' in pos and 'pos < ZEROMOUNT_COOKIE_END' in pos and '!zeromount_should_skip()' in pos and 'zeromount_is_injected_pos(f.file)' in r,
 'parent_allocation_guard':bool(re.search(r'dir_node->dir_path = kstrdup\([^\n]+\);\n\s*if \(!dir_node->dir_path\)',s)),
 'child_allocation_guard':bool(re.search(r'child->name = kstrdup\([^\n]+\);\n\s*if \(!child->name\)',s)),
 'control_plane_serialized':'mutex_lock_interruptible(&zeromount_ioctl_lock)' in i and 'mutex_unlock(&zeromount_ioctl_lock)' in i and i.index('mutex_lock_interruptible')<i.index('switch (cmd)')<i.index('mutex_unlock'),
 'no_extra_legacy_hooks_added':'zeromount_inject_dents' not in extract(rd,'SYSCALL_DEFINE3(getdents,') and 'zeromount_inject_dents' not in extract(rd,'COMPAT_SYSCALL_DEFINE3(getdents,'),
 'public_declarations_match':'int zeromount_inject_dents64(' in h and 'int zeromount_inject_dents_common(' in h
}
report={'checks':checks,'stability_source_checks_passed':all(checks.values()),'stock_abi_passed_for_this_image':False,'legacy_compat_directory_parity_passed':False,'generic_filesystem_cookie_collision_free_proven':False,'native_lkm_rebuilt':False,'device_boot_tested':False,'release_ready':False,'files':{x:hashlib.sha256((root/x).read_bytes()).hexdigest() for x in ('fs/zeromount.c','fs/readdir.c','include/linux/zeromount.h')}}
out.write_text(json.dumps(report,indent=2)+'\n');print(out.read_text());assert all(checks.values()),checks
