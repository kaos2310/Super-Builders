"""Select a reviewed Kbuild patch refresh for one exact official source pin.

Upstream added preinit runner linker flags after the audited 41165 template.
The existing manual-hook profile removes that runner block. Refreshing its
deletion hunk preserves the audited postimage without fuzzy patch application.
"""
from pathlib import Path
import hashlib
import re

SOURCE_PIN = '3af6085d0d26e73ffd1a3e7b34362435dcfb5a03'
REVIEWED_PINS = {
    SOURCE_PIN: (41176, 3991),
    '1c9cca42f8049227d4eea20ab3979db3c5662a7d': (41178, 3993),
    'dae36db016079546b9fc028636a3326d09979777': (41179, 3994),
    '1439545f12bffe0263690ba862139b70ee5f20cf': (35004, 4008),
    '54d6da4e7e792a7d0e70c4f5ec70f1ac1c32fa2b': (35095, 4099),
    '12387d42ba056c84273bda0f0d52727599413cc3': (35102, 4106),
    '0ef923ce45609ca24a4cb505f5cef0359e0c935e': (35134, 4138),
    'fa770b1f0f3069a19a5e46a4389e6b32a11efb46': (35138, 4142),
    '0635e35c6e6348f3be3502b1cadc56dfa9684ba5': (35204, 4208),
    'c8051be35821675e3ccda269f7743a3b840d1144': (35207, 4211),
}
BASE_FRAGMENT_SHA256 = '9077757358943819e7f2ff8833678983cd91afc0a215396e534a72cb682fd98c'
FIXED_FRAGMENT_SHA256 = '822bbc66db146efc304ad9fee0cbd0ec1f764fae96578d284ba74a5e30d14a15'
KBUILD_HEADER = b'diff --git a/kernel/Kbuild b/kernel/Kbuild\n'


def adapt_compat_patch(patch, plan):
    """Change only Kbuild's patch section; reject unreviewed inputs."""
    mapping = REVIEWED_PINS.get(plan['sukisu_commit'])
    if mapping is None:
        return patch
    if (plan['sukisu_code'], plan['sukisu_count']) != mapping:
        raise RuntimeError('Kbuild refresh requires an exact reviewed SukiSU source/version mapping')
    parts = re.split(rb'(?=^diff --git )', patch, flags=re.M)
    matches = [i for i, part in enumerate(parts) if part.startswith(KBUILD_HEADER)]
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one audited Kbuild compatibility section')
    index = matches[0]
    actual = hashlib.sha256(parts[index]).hexdigest()
    fixed = Path(__file__).with_name('compat').joinpath('kbuild-41176.patch').read_bytes()
    if hashlib.sha256(fixed).hexdigest() != FIXED_FRAGMENT_SHA256:
        raise RuntimeError('Reviewed 41176 Kbuild fragment identity changed')
    if actual == FIXED_FRAGMENT_SHA256:
        return patch
    if actual != BASE_FRAGMENT_SHA256:
        raise RuntimeError('Audited baseline Kbuild fragment changed; explicit compatibility review required')
    parts[index] = fixed
    return b''.join(parts)
