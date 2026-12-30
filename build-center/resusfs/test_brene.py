#!/usr/bin/env python3
"""Run the BRENE 0.0.79 control for ReSuSFS in isolated fake Android trees."""
from pathlib import Path
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
PARSER = argparse.ArgumentParser()
PARSER.add_argument('--legacy-dir', type=Path, required=True)
PARSER.add_argument('--zip', type=Path)
ARGS, REST = PARSER.parse_known_args()
SHELL = shutil.which('mksh') or shutil.which('sh')
FEATURES = ' '.join('CONFIG_KSU_SUSFS_' + name for name in ('SUS_PATH', 'SUS_MAP', 'PRIORITY_UID_FILTER', 'OPEN_REDIRECT'))
TOOL = '''#!/bin/sh
case "$1 $2" in
 'show version') echo "${MOCK_VERSION:-v2.4.0}";;
 'show enabled_features') printf '%s\\n' $MOCK_FEATURES;;
 *) printf '%s\\n' "$*" >> "$MOCK_CALLS"; exit "${MOCK_FAIL:-0}";;
esac
'''
# Like Android's own tools: chcon knows no --reference, stat prints a label.
CHCON = '#!/bin/sh\ncase $1 in -*) exit 1;; esac\n[ $# = 2 ]\n'
STAT = '#!/bin/sh\n[ "$2" = %C ] && { echo u:object_r:system_file:s0; exit; }\nexec /usr/bin/stat "$@"\n'
PROP = '#!/bin/sh\n[ $# = 1 ] && { echo "$MOCK_PROP"; exit; }\nprintf \'resetprop %s\\n\' "$*" >> "$MOCK_CALLS"\n'
LOGCAT = '#!/bin/sh\nprintf \'logcat %s\\n\' "$*" >> "$MOCK_CALLS"\n'


class BreneTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.phone = Path(temp.name) / 'phone'
        self.mod = self.phone / 'data/adb/modules/ReSuSFS'
        self.saved = self.phone / 'data/adb/ReSuSFS'
        self.storage = self.phone / 'storage/emulated/0'
        self.marker = self.phone / 'data/adb/brezygisk/unmount'
        self.calls = Path(temp.name) / 'calls'
        self.calls.write_text('')
        self.host = Path(temp.name) / 'host'
        control = (ARGS.legacy_dir / 'resusfs-control').read_text().replace('#!/system/bin/sh', '#!/bin/sh', 1)
        self.write(self.mod / 'bin/resusfs-control', control)
        self.write(self.mod / 'bin/ksu_susfs', TOOL)
        for name, text in {'chcon': CHCON, 'stat': STAT, 'resetprop': PROP, 'logcat': LOGCAT, 'sleep': '#!/bin/sh\n'}.items():
            self.write(self.host / name, text)
        self.write(self.phone / 'proc/sys/kernel/random/boot_id', 'boot-one\n')
        self.write(self.phone / 'data/system/packages.list', 'com.a 10001 0\nandroid.sys 1000 0\ncom.b 10002 0\ncom.a 10001 0\n')
        self.env = dict(os.environ, PATH=f"{self.host}:{os.environ['PATH']}", RESUSFS_ROOT=str(self.phone), RESUSFS_MODDIR=str(self.mod),
                        MOCK_CALLS=str(self.calls), MOCK_FEATURES=FEATURES, MOCK_PROP='1', RESUSFS_STORAGE_WAIT='2')

    def write(self, path, text=''):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    def call(self, *args, **env):
        return subprocess.run([SHELL, str(HERE / 'resusfs-brene'), *args], env={**self.env, **env}, text=True, capture_output=True, timeout=20)

    def ok(self, *args, **env):
        result = self.call(*args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def status(self, **env):
        return json.loads(self.ok('status', **env))

    def applied(self):
        return self.calls.read_text().splitlines()

    def test_everything_starts_off_and_nothing_is_written(self):
        state = self.status()
        self.assertTrue(state['write_allowed'])
        self.assertEqual(set(state['values'].values()), {False})
        self.assertEqual(len(state['values']), 15)
        self.assertEqual((state['last_boot'], state['verified_boot_hash']), ('none', ''))
        self.ok('restore')
        self.ok('early')
        self.assertFalse(self.saved.exists() or self.marker.parent.exists())
        self.assertEqual(self.applied(), [])

    def test_saving_waits_for_the_next_start(self):
        self.ok('set', 'hide_adb_socket', 'true')
        self.assertEqual(self.applied(), [])
        self.assertTrue(self.status()['values']['hide_adb_socket'])
        self.ok('restore')
        self.assertEqual(self.applied(), ['add_sus_path_loop /dev/socket/adbd'])
        self.assertEqual(self.status()['last_boot'], 'applied')
        self.write(self.phone / 'proc/sys/kernel/random/boot_id', 'boot-two\n')
        self.assertEqual(self.status()['last_boot'], 'none')
        self.ok('set', 'hide_adb_socket', 'false')
        self.ok('restore')
        self.assertEqual(len(self.applied()), 1)

    def test_existing_settings_and_unknown_keys_stay(self):
        files = {'config.txt': 'USER=keep\n', 'priority-packages': 'com.mine\n', 'open_redirect.txt': '/a /b 0\n'}
        for name, text in files.items():
            self.write(self.saved / name, text)
        self.write(self.saved / 'brene-options', '# note\nfuture=7\nspoof_hosts=true\n')
        self.ok('set', 'hide_gapps', 'true')
        self.assertEqual((self.saved / 'brene-options').read_text(), '# note\nfuture=7\nspoof_hosts=true\nhide_gapps=true\n')
        for name, text in files.items():
            self.assertEqual((self.saved / name).read_text(), text)

    def test_folders_vector_and_uid_filter(self):
        for kind, name in (('data', 'com.resukisu.resukisu.dev'), ('obb', 'com.sukisu.nova'), ('media', 'com.mine'), ('data', 'com.other')):
            (self.storage / 'Android' / kind / name).mkdir(parents=True)
        for name in ('arm64-v8a.so', 'with space.so'):
            self.write(self.phone / 'data/adb/modules/zygisk_vector/zygisk' / name)
        for key in ('hide_ksu_directories', 'hide_vector_injection', 'hide_all_apps_with_uid_10000_and_above'):
            self.ok('set', key, 'true')
        self.ok('paths-set', 'app-dirs', 'com.mine\n')
        self.ok('restore')
        base = '/storage/emulated/0/Android/'
        self.assertEqual(sorted(self.applied()), sorted([
            f'add_sus_path_loop {base}data/com.resukisu.resukisu.dev', f'add_sus_path_loop {base}obb/com.sukisu.nova',
            f'add_sus_path_loop {base}media/com.mine', 'set_priority_uid_filter com.a,com.b',
            'add_sus_map /data/adb/modules/zygisk_vector/zygisk/arm64-v8a.so',
            'add_sus_map /data/adb/modules/zygisk_vector/zygisk/with space.so']))

    def test_filters_respect_exceptions_and_standard_folders(self):
        for name in ('Android', 'Download', 'TWRP', 'my-keep'):
            (self.storage / name).mkdir(parents=True)
        for name in ('frida', 'keep-1', 'a b'):
            self.write(self.phone / 'data/local/tmp' / name)
        self.ok('paths-set', 'tmp', 'keep-*')
        self.ok('paths-set', 'sdcard', 'my-keep')
        for key in ('filter_tmp_with_exceptions', 'filter_sdcard_with_exceptions'):
            self.ok('set', key, 'true')
        self.ok('restore')
        self.assertEqual(sorted(self.applied()), ['add_sus_path_loop /data/local/tmp/a b', 'add_sus_path_loop /data/local/tmp/frida',
                                                  'add_sus_path_loop /storage/emulated/0/TWRP'])

    def test_gapps_files_and_folders(self):
        self.write(self.phone / 'system/etc/GApps-list.xml')
        (self.phone / 'data/gapps').mkdir()
        self.ok('set', 'hide_gapps', 'true')
        self.ok('restore')
        self.assertEqual(self.applied(), ['add_sus_map /system/etc/GApps-list.xml', 'add_sus_path_loop /system/etc/GApps-list.xml',
                                          'add_sus_path_loop /data/gapps'])

    def test_redirects_run_once_per_start_and_user_rules_win(self):
        self.write(self.phone / 'system/etc/hosts', '0.0.0.0 ads\n')
        self.write(self.phone / 'system/lib64/libstagefright.so', 'x')
        self.write(self.phone / 'vendor/etc/init/lineage.rc', 'service lineage\n')
        self.write(self.phone / 'vendor/etc/init/stock.rc', 'service stock\n')
        for key in ('spoof_hosts', 'spoof_libstagefright', 'hide_lineage_strings'):
            self.ok('set', key, 'true')
        self.ok('restore')
        self.ok('restore')
        targets = [line.split()[1] for line in self.applied()]
        self.assertEqual(targets, ['/system/etc/hosts', '/system/lib64/libstagefright.so', '/vendor/etc/init/lineage.rc'])
        self.assertTrue(all(line.startswith('add_open_redirect ') and line.endswith(' 3') for line in self.applied()))
        self.assertIn('/data/adb/ReSuSFS/brene-redirects/hosts', self.applied()[0])
        self.assertEqual((self.phone / 'system/etc/hosts').read_text(), '0.0.0.0 ads\n')
        self.write(self.phone / 'proc/sys/kernel/random/boot_id', 'boot-two\n')
        self.write(self.saved / 'open_redirect.txt', '/system/etc/hosts /data/my 0\n')
        self.calls.write_text('')
        self.assertEqual(self.call('restore').returncode, 65)
        self.assertNotIn('hosts', self.calls.read_text())

    def test_properties(self):
        for key in ('hide_oem_unlocking_toggle', 'sanitize_build_fingerprint', 'disable_child_process_restrictions', 'shrink_buffer_size'):
            self.ok('set', key, 'true')
        self.ok('restore', MOCK_PROP='a/lineage_b:16/userdebug/test-keys')
        self.assertEqual(self.applied(), [
            'resetprop -n ro.oem_unlock_supported 0', 'resetprop -n ro.build.fingerprint a/_b:16/user/release-keys',
            'resetprop -n persist.sys.fflag.override.settings_enable_monitor_phantom_procs false',
            'logcat -G 64K', 'resetprop -n -p persist.logd.size 65536'])

    def test_boot_hash_is_applied_only_early(self):
        self.ok('hash-set', 'AB' * 32)
        self.assertEqual(self.status()['verified_boot_hash'], 'ab' * 32)
        self.ok('restore')
        self.assertEqual(self.applied(), [])
        (self.saved / 'brene.lock').mkdir()
        self.ok('early')
        self.assertEqual(self.applied(), ['resetprop -n ro.boot.vbmeta.digest ' + 'ab' * 32])
        self.assertFalse((self.saved / 'brene.lock').exists())
        self.ok('hash-set', '')
        self.ok('early')
        self.assertEqual(len(self.applied()), 1)
        for value in ('ab', 'zz' * 32, '$(id)', 'ab' * 32 + '\nx'):
            self.assertEqual(self.call('hash-set', value).returncode, 64, value)

    def test_locked_phone_keeps_saving_possible(self):
        folder = self.storage / 'Android/data/com.sukisu.nova'
        self.write(self.host / 'sleep', f"#!/bin/sh\ngrep -q adbd '{self.calls}' && [ ! -e '{self.saved}/brene.lock' ] && mkdir -p '{folder}'\n")
        self.ok('set', 'hide_adb_socket', 'true')
        self.ok('set', 'hide_ksu_directories', 'true')
        self.ok('restore')
        self.assertEqual(self.applied()[-1], 'add_sus_path_loop /storage/emulated/0/Android/data/com.sukisu.nova')

    def test_failure_is_reported_and_other_rules_continue(self):
        self.write(self.phone / 'data/local/tmp/x')
        self.ok('set', 'hide_adb_socket', 'true')
        self.ok('set', 'filter_tmp_with_exceptions', 'true')
        self.assertEqual(self.call('restore', MOCK_FAIL='95').returncode, 95)
        self.assertEqual(len(self.applied()), 2)
        self.assertEqual(self.status()['last_boot'], 'failed')
        self.assertFalse((self.saved / 'brene.lock').exists())

    def test_brezygisk_switch_needs_no_susfs_ownership(self):
        (self.phone / 'data/adb/modules/brene').mkdir()
        self.assertFalse(self.status()['write_allowed'])
        self.ok('set', 'brezygisk_unmount', 'true')
        self.assertTrue(self.marker.is_file())
        self.assertTrue(self.status()['values']['brezygisk_unmount'])
        self.ok('set', 'brezygisk_unmount', 'false')
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.saved.exists())

    def test_other_manager_version_or_feature_blocks(self):
        self.ok('set', 'hide_adb_socket', 'true')
        self.ok('hash-set', 'ab' * 32)
        for env in ({'MOCK_VERSION': 'v2.5.0'}, {'MOCK_FEATURES': 'CONFIG_KSU_SUSFS_SUS_MAP'}):
            self.assertFalse(self.status(**env)['write_allowed'])
            self.assertEqual(self.call('set', 'hide_gapps', 'true', **env).returncode, 65)
            self.assertEqual(self.call('restore', **env).returncode, 65)
        owner = self.phone / 'data/adb/zeromount/susfs-owner'
        self.write(owner, 'ZeroMount\n')
        for args in (('set', 'hide_gapps', 'true'), ('paths-set', 'tmp', 'x'), ('hash-set', ''), ('restore',), ('early',)):
            self.assertEqual(self.call(*args).returncode, 65, args)
        self.assertEqual(owner.read_text(), 'ZeroMount\n')
        self.assertEqual(self.applied(), [])

    def test_bad_input_is_rejected(self):
        for args in (('set', 'nope', 'true'), ('set', 'hide_gapps', '1'), ('set', 'hide_gapps spoof_hosts', 'true'), ('set', '', 'true'),
                     ('paths-set', '../x', 'a'), ('paths-set', 'tmp', 'a/b'), ('paths-set', 'tmp', '$(id)'), ('paths-set', 'app-dirs', 'nodots'), ()):
            self.assertEqual(self.call(*args).returncode, 64, args)
        self.assertFalse(self.saved.exists())


@unittest.skipUnless(ARGS.zip, 'Pass --zip for final artifact tests')
class ArchiveTests(unittest.TestCase):
    def test_functions_are_wired_after_existing_steps(self):
        with zipfile.ZipFile(ARGS.zip) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
            self.assertTrue(archive.getinfo('bin/resusfs-brene').external_attr >> 16 & 0o100)
        self.assertEqual(files['bin/resusfs-brene'], (HERE / 'resusfs-brene').read_bytes())
        manifest = json.loads(files['build-manifest.json'])
        self.assertEqual((manifest['brene_version'], manifest['brene_functions']['new_switches_default_enabled']), ('0.0.79', False))
        boot, early = files['boot-completed.sh'], files['post-fs-data.sh']
        self.assertLess(boot.index(b'--run-bootcompleted-scripts'), boot.index(b'resusfs-brene" restore'))
        self.assertRegex(boot, rb'resusfs-brene" restore > "\$PERSISTENT_DIR/brene.log" 2>&1 &\n')
        self.assertLess(early.index(b'owner-allowed || exit'), early.index(b'resusfs-brene" early'))
        self.assertLess(early.index(b'resusfs-brene" early'), early.index(b'--stage-early'))
        self.assertIn(b'./assets/resusfs-brene.mjs?r=4', files['webroot/index.html'])
        self.assertIn('webroot/assets/resusfs-path-lists.mjs', files)
        for script in (boot, early):
            subprocess.run([SHELL, '-n'], input=script, check=True)


if __name__ == '__main__':
    unittest.main(argv=['test_brene.py', *REST])
