#!/usr/bin/env python3
"""Measure the original EZL1 Odin set: archive/image hashes, stock banner and config, module CRCs.

Reads the archives only. Modules are parsed as ELF data and never loaded. The
result is a small text bundle; no Samsung binary is part of it.
"""
from pathlib import Path, PurePosixPath
import argparse
import base64
import gzip
import hashlib
import io
import json
import lzma
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_stock_abi as stock
import verify_stock_abi as abi

IMAGES = {
    'ap': ('boot.img', 'init_boot.img', 'vendor_boot.img', 'dtbo.img', 'super.img'),
    'bl': ('vbmeta.img', 'NON-HLOS.bin'),
    'cp': ('modem.bin',),
}
PREFIXES = {
    'home_csc': 'HOME_CSC_OXM_S928BOXM6EZL1_', 'csc': 'CSC_OXM_S928BOXM6EZL1_',
    'ap': 'AP_' + stock.TARGET + '_', 'bl': 'BL_' + stock.TARGET + '_', 'cp': 'CP_' + stock.TARGET + '_',
}


def unpack(archive, work):
    archives, images = {}, {}
    with zipfile.ZipFile(archive) as z:
        for key, prefix in PREFIXES.items():
            names = [n for n in z.namelist() if PurePosixPath(n).name.startswith(prefix)]
            stock.req(len(names) == 1, 'Expected exactly one archive for ' + key + ': ' + str(names))
            path = work / PurePosixPath(names[0]).name
            with z.open(names[0]) as src, path.open('wb') as dst:
                shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
            archives[key] = {'name': path.name, 'bytes': path.stat().st_size, 'tar_md5': stock.verify_odin(path),
                             'sha256': stock.hashfile(path), 'md5_verified': True}
            with tarfile.open(path, 'r:') as tar:
                members = {PurePosixPath(m.name).name: m for m in tar.getmembers() if m.isfile()}
                print(key, archives[key], sorted(members), flush=True)
                for name in IMAGES.get(key, ()):
                    out = work / name
                    if name + '.lz4' in members:
                        packed = work / (name + '.lz4')
                        with tar.extractfile(members[name + '.lz4']) as src, packed.open('wb') as dst:
                            shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
                        subprocess.run(['lz4', '-q', '-d', str(packed), str(out)], check=True)
                        packed.unlink()
                    elif name in members:
                        with tar.extractfile(members[name]) as src, out.open('wb') as dst:
                            shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
                    else:
                        raise RuntimeError('Missing original image ' + name)
                    if name != 'super.img':
                        images[name] = {'bytes': out.stat().st_size, 'sha256': stock.hashfile(out)}
            path.unlink()
    return archives, images


def kernel(path):
    d = path.read_bytes()
    stock.boot_release(path)
    size = struct.unpack_from('<I', d, 8)[0]
    image = d[4096:4096 + size]
    if image.startswith(b'\x1f\x8b'):
        image = gzip.decompress(image)
    elif image[:4] in (b'\x04\x22\x4d\x18', b'\x02\x21\x4c\x18'):
        image = subprocess.check_output(['lz4', '-q', '-d', '-c'], input=image)
    banners = {x.decode('ascii') for x in re.findall(rb'Linux version [\x20-\x7e]+', image) if b'#' in x and b'%s' not in x}
    stock.req(len(banners) == 1, 'Ambiguous stock banner: ' + str(banners))
    start = image.index(b'IKCFG_ST') + 8
    config = gzip.decompress(image[start:image.index(b'IKCFG_ED', start)])
    return banners.pop(), config, hashlib.sha256(image).hexdigest(), len(image)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--archive', type=Path, required=True)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    work = a.work.resolve(); work.mkdir(parents=True)
    out = a.output.resolve(); out.mkdir(parents=True)
    firmware = {'bytes': a.archive.stat().st_size, 'sha256': stock.hashfile(a.archive)}
    archives, images = unpack(a.archive, work)
    a.archive.unlink()
    banner, config, kernel_sha, kernel_bytes = kernel(work / 'boot.img')
    (out / 'stock-kernel.config').write_bytes(config)
    vbmeta = (work / 'vbmeta.img').read_bytes()
    stock.req(vbmeta[:4] == b'AVB0', 'Unexpected vbmeta magic')
    images['vbmeta.img']['avb_flags'] = struct.unpack_from('>I', vbmeta, 120)[0]
    modules = work / 'modules'; modules.mkdir()
    stock.extract_vendor_boot(work / 'vendor_boot.img', modules / 'vendor_boot')
    for name, digest in stock.extract_dlkm(work / 'super.img', work).items():
        path = work / (name + '.img')
        images[name + '.img'] = {'bytes': path.stat().st_size, 'sha256': digest}
        stock.fs_modules(path, modules / name, work)
    imports, inventory, gunyah, unique = {}, {}, None, set()
    for path in sorted(p for p in modules.rglob('*') if p.is_file()):
        rel = path.relative_to(modules).as_posix()
        part = rel.split('/')[0]
        table, _, version = abi.read_module(path)
        data = abi.module_data(path)
        inventory[rel] = {'sha256': hashlib.sha256(data).hexdigest(), 'version': version}
        unique.add(inventory[rel]['sha256'])
        for symbol, crc in table.items():
            entry = imports.setdefault(symbol, (crc, set()))
            stock.req(entry[0] == crc, 'Conflicting stock CRC ' + symbol)
            entry[1].add(part)
        if path.name == 'gunyah_qcom.ko':
            stock.req(gunyah is None or gunyah['sha256'] == inventory[rel]['sha256'], 'Ambiguous gunyah_qcom')
            gunyah = {'file': rel, 'sha256': inventory[rel]['sha256'],
                      'imports': {k: f'0x{v:08x}' for k, v in sorted(table.items())}}
    (out / 'imports.tsv').write_text(''.join(
        f'0x{crc:08x}\t{symbol}\t{",".join(sorted(parts))}\n' for symbol, (crc, parts) in sorted(imports.items())))
    (out / 'evidence-raw.json').write_text(json.dumps({
        'firmware': stock.TARGET, 'firmware_zip': firmware, 'archives': archives, 'images': images,
        'stock_banner': banner, 'stock_kernel_sha256': kernel_sha, 'stock_kernel_bytes': kernel_bytes,
        'stock_config_sha256': hashlib.sha256(config).hexdigest(), 'gunyah_qcom': gunyah,
        'module_files': len(inventory), 'unique_module_contents': len(unique),
        'unique_module_names': len({Path(k).name for k in inventory}),
        'modules': inventory}, indent=1, sort_keys=True) + '\n')
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as tar:
        for path in sorted(out.iterdir()):
            tar.add(path, arcname=path.name)
    packed = lzma.compress(buffer.getvalue(), preset=9)
    (out / 'bundle.sha256').write_text(hashlib.sha256(packed).hexdigest() + '\n')
    text = base64.b64encode(packed).decode()
    print('EVIDENCE-SHA256', hashlib.sha256(packed).hexdigest())
    for i in range(0, len(text), 4000):
        print('EVIDENCE|' + text[i:i + 4000])
    print('EVIDENCE-END', len(text))


if __name__ == '__main__':
    main()
