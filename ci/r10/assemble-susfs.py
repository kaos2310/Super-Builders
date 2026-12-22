#!/usr/bin/env python3
"""Build the exact reviewed Samsung variant of the pinned SUSFS VFS patch."""
import hashlib
import re
import sys
from pathlib import Path

upstream, replacement, output = map(Path, sys.argv[1:])
raw, repl = upstream.read_bytes(), replacement.read_bytes()
assert hashlib.sha256(raw).hexdigest() == 'c35817a81cae4f46440a67f73eac4d9f61eec0bdb4766655681b36d6c2fb1f20', 'SUSFS upstream patch changed'
assert hashlib.sha256(repl).hexdigest() == '440c3fc1bec6e17a41987757df4651fbb07defefd8340533fa353cab94c2ac6c', 'reviewed replacement changed'

def sections(blob):
    chunks = re.split(rb'(?m)(?=^diff --git a/)', blob)
    result = {}
    for chunk in chunks:
        if not chunk.strip():
            continue
        match = re.match(rb'diff --git a/(\S+) b/(\S+)\n', chunk)
        assert match and match[1] == match[2], 'unexpected patch structure'
        key = match[1].decode()
        assert key not in result, f'duplicate patch section: {key}'
        result[key] = chunk
    return result

orig, modified = sections(raw), sections(repl)
expected = {'fs/exec.c', 'fs/namei.c', 'fs/namespace.c', 'fs/proc/base.c'}
assert set(modified) == expected and expected <= set(orig)
assert 'fs/read_write.c' in orig
# EZL1 already performs its init.rc preparation from the existing syscall hook.
# Retain that hook; a native Nova SUSFS runtime port still needs its separate audit.
result = b'\n' + b''.join(modified.get(k, v) for k, v in orig.items() if k != 'fs/read_write.c')
output.write_bytes(result)
print('Replaced exactly four VFS file sections; retained existing EZL1 read hook; preserved all other upstream sections.')
print('Resulting patch SHA-256:', hashlib.sha256(result).hexdigest())
