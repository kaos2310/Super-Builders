#!/usr/bin/env python3
"""Turn the measured EZL1 bundle into the profile consumed by firmware_profile.py.

Every firmware dependent value comes from the bundle. EZJB data supplies only the
layout, the audited strict CRC baseline and the list of EZIF strings to migrate.
"""
from datetime import datetime
from pathlib import Path
import argparse
import hashlib
import json
import re
import shlex
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from firmware_profile import crcs

OLD, NEW = 'S928BXXU6EZJB', 'S928BXXS6EZL1'
OLD_CSC, NEW_CSC = 'S928BOXM6EZJB', 'S928BOXM6EZL1'
RELEASE = '6.1.162-android14-11-34343818-ab' + NEW
MISSING = 'not-supplied'
KEEP = {'PACKAGE': 'name', 'TAR_MD5': 'tar_md5', 'ARCHIVE_SHA256': 'sha256', 'VBMETA_SHA256': 'vbmeta_img_sha256',
        'VBMETA_FLAGS': 'vbmeta_flags', 'COMPATIBILITY': 'compatibility'}
IMAGES = {'boot.img': 'boot_img', 'init_boot.img': 'init_boot_img', 'vendor_boot.img': 'vendor_boot_img',
          'dtbo.img': 'dtbo_img', 'system_dlkm.img': 'system_dlkm_img', 'vendor_dlkm.img': 'vendor_dlkm_img',
          'vbmeta.img': 'vbmeta_img', 'NON-HLOS.bin': 'apnhlos_bin', 'modem.bin': 'modem_bin'}


def req(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def env(text):
    return {k: shlex.split(v)[0] for k, v in (x.split('=', 1) for x in text.splitlines() if x and x[0] != '#')}


def make(bundle, old, out):
    raw = json.loads((bundle / 'evidence-raw.json').read_text())
    previous = env((old / 'target.env').read_text())
    evidence_old = json.loads((old / 'evidence.json').read_text())
    profile_old = json.loads((old / 'profile.json').read_text())
    req(raw['firmware'] == NEW, 'Bundle is not EZL1')
    match = re.fullmatch(r'Linux version (\S+) \((\S+)@(\S+)\) \((.+? clang version [0-9.]+).*?(#1 SMP PREEMPT (.+))', raw['stock_banner'])
    req(match and match[1] == RELEASE, 'Unexpected stock banner: ' + raw['stock_banner'])
    stamp = datetime.strptime(match[6], '%a %b %d %H:%M:%S UTC %Y').strftime('%Y%m%d%H%M%S')

    rows = [x.split('\t') for x in (bundle / 'imports.tsv').read_text().splitlines()]
    parts = {name: {s for _, s, p in rows if name in p.split(',')} for name in ('vendor_boot', 'vendor_dlkm', 'system_dlkm')}
    stock = {s: c.lower() for c, s, _ in rows}
    strict = crcs((old / 'strict-baseline.tsv').read_text())
    reference = crcs((old / 'stock-import-crcs.tsv').read_text())
    req(len(strict) == 2485, 'Audited strict baseline changed')
    wrong = {s: (c, stock.get(s)) for s, c in strict.items() if stock.get(s) != c}
    req(not wrong, 'EZL1 differs from the strict baseline: ' + str(wrong))
    changed = sorted(s for s in stock.keys() & reference.keys() if stock[s] != reference[s])
    req(not changed, 'EZL1 CRCs differ from EZJB: ' + str(changed))
    count = {p: sum(k.startswith(p + '/') for k in raw['modules']) for p in parts}
    req(raw['images']['vbmeta.img']['avb_flags'] == 0, 'Original vbmeta flags changed')

    values = dict(previous)
    for name in ('FIRMWARE', 'AP', 'CP'):
        values['SAMSUNG_TARGET_' + name] = NEW
    values['SAMSUNG_TARGET_CSC_BUILD'] = NEW_CSC
    for key in ('ap', 'cp', 'csc', 'home_csc'):
        archive, label = raw['archives'][key], '' if key == 'ap' else key.upper() + '_'
        req(archive['md5_verified'] is True, 'Unverified archive ' + key)
        values[f'SAMSUNG_TARGET_{label}PACKAGE'] = archive['name']
        values[f'SAMSUNG_TARGET_{key.upper()}_TAR_MD5'] = archive['tar_md5']
        values[f'SAMSUNG_TARGET_{key.upper()}_ARCHIVE_SHA256'] = archive['sha256']
    stock_images = {field + '_sha256': raw['images'][name]['sha256'] for name, field in IMAGES.items()}
    for field, digest in stock_images.items():
        values['SAMSUNG_TARGET_' + re.sub(r'_(img|bin)_sha256$', '', field).upper() + '_IMAGE_SHA256'] = digest
    values.update({
        'SAMSUNG_TARGET_OTA_SOURCE': 'full-odin-ezl1-archive-set', 'SAMSUNG_TARGET_BUILD_DATETIME': stamp,
        'SAMSUNG_TARGET_KERNEL_RELEASE': RELEASE, 'SAMSUNG_TARGET_KERNEL_VERSION_STRING': match[5],
        'SAMSUNG_TARGET_KERNEL_BUILD_USER': match[2], 'SAMSUNG_TARGET_KERNEL_BUILD_HOST': match[3],
        'SAMSUNG_TARGET_KERNEL_COMPILER': match[4], 'SAMSUNG_TARGET_GUNYAH_QCOM_SHA256': raw['gunyah_qcom']['sha256'],
        'SAMSUNG_TARGET_VENDOR_BOOT_MODULE_COUNT': str(count['vendor_boot']),
        'SAMSUNG_TARGET_VENDOR_BOOT_BASELINE_OVERLAP': str(len(parts['vendor_boot'] & strict.keys())),
        'SAMSUNG_TARGET_VENDOR_DLKM_MODULE_COUNT': str(count['vendor_dlkm']),
        'SAMSUNG_TARGET_VENDOR_DLKM_IMPORT_SYMBOL_COUNT': str(len(parts['vendor_dlkm'])),
        'SAMSUNG_TARGET_VENDOR_DLKM_BASELINE_OVERLAP': str(len(parts['vendor_dlkm'] & strict.keys())),
        'SAMSUNG_TARGET_TOTAL_STOCK_MODULE_COUNT': str(count['vendor_boot'] + count['vendor_dlkm']),
        'SAMSUNG_TARGET_TOTAL_IMPORT_SYMBOL_COUNT': str(len(parts['vendor_boot'] | parts['vendor_dlkm']))})
    values.update({'SAMSUNG_KEEP_BL_' + name: MISSING for name in KEEP})
    req(set(values) == set(previous), 'Target field set changed: ' + str(set(values) ^ set(previous)))
    req(not any('EZJB' in v.upper() for v in values.values()), 'EZJB value left in the EZL1 target')

    archives = dict(raw['archives'])
    archives['bl'] = dict(archives['bl'], images={n: raw['images'][n] for n in ('vbmeta.img', 'NON-HLOS.bin')})
    archives['cp'] = dict(archives['cp'], images={'modem.bin': raw['images']['modem.bin']})
    archives['keep_oem_unlock_bl'] = dict({field: MISSING for field in KEEP.values()}, md5_verified=False)
    same_config = raw['stock_config_sha256'] == evidence_old['stock_config_sha256']
    crc_text = ''.join(f'{c}\t{s}\n' for s, c in sorted(stock.items()))
    evidence = dict(evidence_old, target_firmware=NEW, stock_banner=raw['stock_banner'],
        stock_config_sha256=raw['stock_config_sha256'], stock_config_identical_to_zzi4=same_config,
        stock_config_identical_to_audited_baseline=same_config, archives=archives, stock_images=stock_images,
        module_files=raw['module_files'], unique_modules=raw['unique_module_contents'], module_files_by_partition=count,
        gunyah_import_symbols_verified=len(raw['gunyah_qcom']['imports']), stock_kernel_sha256=raw['stock_kernel_sha256'],
        normalized_stock_import_crcs_sha256=sha(crc_text.encode()),
        stock_gunyah_qcom={'file': raw['gunyah_qcom']['file'], 'sha256': raw['gunyah_qcom']['sha256'],
                           'count_import_crcs': len(raw['gunyah_qcom']['imports']),
                           'matches_reference_stock': raw['gunyah_qcom']['sha256'] == previous['SAMSUNG_TARGET_GUNYAH_QCOM_SHA256']},
        firmware_zip=raw['firmware_zip'], added_stock_imports_since_ezjb=sorted(stock.keys() - reference.keys()),
        removed_stock_imports_since_ezjb=sorted(reference.keys() - stock.keys()),
        common_stock_import_crcs_identical_to_ezjb=True, exact_ezl1_samsung_source_verified=False,
        strict_crc_baseline_revalidation=f'All 2485 entries revalidated against the {len(stock)} import CRCs of the original EZL1 modules')
    for key in ('exact_ezjb_samsung_source_verified', 'all_5470_module_import_crcs_identical_to_zzi4'):
        evidence.pop(key)

    replace = {previous[k]: values[k] for k in previous if previous[k] != values[k] and len(previous[k]) > 8}
    replace.update({OLD: NEW, OLD_CSC: NEW_CSC, previous['SAMSUNG_KEEP_BL_PACKAGE']: MISSING})
    def convert(text):
        for a in sorted(replace, key=len, reverse=True):
            text = text.replace(a, replace[a])
        return text.replace(OLD.lower(), NEW.lower()).replace('EZJB', 'EZL1').replace('ezjb', 'ezl1')

    out.mkdir(parents=True, exist_ok=True)
    def write(name, text):
        (out / name).write_text(text, encoding='utf-8', newline='\n')
    write('target.env', '# Original EZL1 archives and independently extracted stock identities.\n' +
          ''.join(f'{k}={shlex.quote(values[k])}\n' for k in previous))
    write('evidence.json', json.dumps(evidence, indent=2) + '\n')
    write('stock-import-crcs.tsv', crc_text)
    write('gunyah-modversions.tsv', '# EZL1 stock gunyah_qcom imports, extracted from the original firmware.\n' +
          ''.join(f'{s}\t{c}\n' for s, c in sorted(raw['gunyah_qcom']['imports'].items())))
    for name in ('strict-baseline.tsv', 'baseline-target.env'):
        (out / name).write_bytes((old / name).read_bytes())
    profile = dict(profile_old, profile=NEW + '-EUX-android14-6.1.162', firmware=NEW, kernel_release=RELEASE, stock_symbols=len(stock),
                   files={name: sha((out / name).read_bytes()) for name in profile_old['files']},
                   migration={k: convert(v) for k, v in profile_old['migration'].items()})
    write('profile.json', json.dumps(profile, indent=2) + '\n')
    return previous, values


def retarget(path, previous, values):
    """Move the literal expectations of a workflow from EZJB to the measured values."""
    text = path.read_text()
    for k in previous:
        if re.search(r'COUNT|OVERLAP|CHANGES|CONFLICTS|FLAGS', k):
            text = text.replace(f'test "${k}" = {previous[k]}\n', f'test "${k}" = {values[k]}\n')
        elif previous[k] != values[k] and len(previous[k]) > 8:
            shown = previous[k].replace(OLD, NEW).replace(OLD_CSC, NEW_CSC).replace('ezjb', 'ezl1')
            for a in {previous[k], shown}:
                text = text.replace(a, values[k])
    text = text.replace('KEEP_OEM_UNLOCK vbmeta flags: 3', 'KEEP_OEM_UNLOCK vbmeta flags: ' + MISSING)
    text = text.replace('Original BL vbmeta and flags-3 KEEP_OEM_UNLOCK vbmeta were independently hashed and tracked separately.',
                        'Original BL vbmeta was hashed; no KEEP_OEM_UNLOCK BL was supplied for EZL1.')
    for a, key in (('validation covered all {}', 'VENDOR_DLKM_MODULE_COUNT'), ("'{} modules and'", 'TOTAL_STOCK_MODULE_COUNT'),
                   ("'{} imports with'", 'TOTAL_IMPORT_SYMBOL_COUNT')):
        key = 'SAMSUNG_TARGET_' + key
        text = text.replace(a.format(previous[key]), a.format(values[key]))
    path.write_text(text, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--previous', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--retarget', type=Path, nargs='*', default=[])
    a = p.parse_args()
    pair = make(a.bundle, a.previous, a.output)
    for item in a.retarget:
        retarget(item, *pair)
    print((a.output / 'target.env').read_text())
