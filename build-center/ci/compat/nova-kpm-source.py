"""Pin Nova's compatible KPM engine and preserve the audited secret handling."""

import hashlib
import subprocess


ENGINE_URL = 'https://git.zako.shirkneko.top:20004/shirkneko/SukiSU_KernelPatch_patch.git'
ENGINE_PIN = '6816e5ad0bbcdec7e4b77c72a63281cfc0cf0678'
SECRET_HANDLING_REVERT = '65fd4c0741630239d27453ee48e152d52d15cf89'
SECRET_HANDLING_SHA256 = '9d1beb752fc002af35a4cb50dcb8f1e7d06427160730dcaa4ce35a7752aab6ae'


def restore_secret_handling(engine):
    # Reverse the upstream revert of protected input, log redaction and key checks.
    git = ['git', '-C', str(engine)]
    patch = subprocess.check_output([
        *git, 'diff', '--binary', '--full-index', '--no-ext-diff', '--no-color',
        '--src-prefix=a/', '--dst-prefix=b/', SECRET_HANDLING_REVERT,
        SECRET_HANDLING_REVERT + '^', '--',
    ])
    if hashlib.sha256(patch).hexdigest() != SECRET_HANDLING_SHA256:
        raise RuntimeError('KPM secret-handling patch differs from the audited source')
    subprocess.run([*git, 'apply', '--index', '--check', '-'], input=patch, check=True)
    subprocess.run([*git, 'apply', '--index', '-'], input=patch, check=True)


def verify_abi_constants(nova, engine):
    common = (
        'SUKISU_KPM_SUPERCALL_MAGIC', 'SUKISU_KPM_SUPERCALL_MAGIC2',
        'SUKISU_KPM_SUPERCALL_MAGIC3', 'SUKISU_KPM_ABI_VERSION',
        'SUKISU_KPM_PROBE', 'SUKISU_KPM_OUTPUT_MAX',
    )
    pairs = [(name, name) for name in common]
    # Nova's userspace CONFIG command has a separate number from the native op.
    pairs.append(('SUKISU_KPM_OP_CONFIG', 'SUKISU_KPM_CONFIG'))
    for left, right in pairs:
        if left not in nova or nova[left] != engine.get(right):
            raise RuntimeError('Native framing constants differ: ' + left)
