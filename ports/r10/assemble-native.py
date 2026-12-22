#!/usr/bin/env python3
"""Assemble the exact upstream-35204 manual-hook source candidate.

Source applicability is not boot, runtime, ABI or release evidence.
"""
from pathlib import Path
import hashlib
import re
import sys
old, replacement, output = map(Path, sys.argv[1:])
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(old) == "5c3ba699fc7a1db821d3b8555218e5e67c47d0ab754606d0385de0bc0be5b3c8"
assert sha(replacement) == "d62315db71b2bbd8b832f919b20e7e0fc21aff67dcfc032cbf2855c2ca92e9b5"
def sections(p):
    out = {}
    for chunk in re.split(rb"(?m)(?=^diff --git a/)", p.read_bytes()):
        if not chunk.strip():
            continue
        m = re.match(rb"diff --git a/(\S+) b/(\S+)\n", chunk)
        assert m and m[1] == m[2]
        key = m[1].decode()
        assert key not in out
        out[key] = chunk
    return out
original, corrected = sections(old), sections(replacement)
assert set(corrected) == {
    "kernel/core/init.c", "kernel/hook/setuid_hook.c",
    "kernel/policy/app_profile.c", "kernel/supercall/dispatch.c",
}
assert set(corrected) <= set(original)
output.write_bytes(b"".join(corrected.get(k,v) for k,v in original.items()))
print("Native candidate merged SHA256:", sha(output))
