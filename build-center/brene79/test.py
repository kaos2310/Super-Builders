#!/usr/bin/env python3
"""Run the packaged BRENE 0.0.79 adapter in isolated fake Android trees."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from brene79.apply import NOTICE, integrate_adapter

PARSER = argparse.ArgumentParser()
PARSER.add_argument("--zip", type=Path, required=True)
ARGS, REST = PARSER.parse_known_args()
SHELL = shutil.which("mksh") or shutil.which("bash")
with zipfile.ZipFile(ARGS.zip) as ARCHIVE:
    FILES = {name: ARCHIVE.read(name) for name in ARCHIVE.namelist()}

FEATURES = "CONFIG_KSU_SUSFS_SUS_PATH\nCONFIG_KSU_SUSFS_SUS_MAP\nCONFIG_KSU_SUSFS_PRIORITY_UID_FILTER\nCONFIG_KSU_SUSFS_OPEN_REDIRECT"
KSUD = """#!/bin/sh
case "$1 $2" in
 'susfs version') echo "${MOCK_VERSION:-v2.4.0}";;
 'susfs features') printf '%s\\n' "$MOCK_FEATURES";;
 *) printf 'ksud %s\\n' "$*" >> "$MOCK_CALLS";;
esac
"""
RECORD = '#!/bin/sh\nprintf \'%s %s\\n\' "${0##*/}" "$*" >> "$MOCK_CALLS"\nexit "${MOCK_FAIL:-0}"\n'
NATIVE = '#!/bin/sh\ncase "$*" in "config get susfs.path_hide"|"config get susfs.maps_hide") echo true;; "config get "*) echo false;; esac\n'


class AdapterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "state"
        self.storage = self.root / "storage/Android"
        self.modules = self.root / "modules"
        self.brezygisk = self.root / "brezygisk"
        self.calls = self.root / "calls"
        self.calls.write_text("")
        self.write("zm-brene79", FILES["bin/zm-brene79"])
        for name, text in {
            "ksud": KSUD, "ksu_susfs": RECORD, "logcat": RECORD, "resetprop": RECORD,
            "native": NATIVE, "getprop": "#!/bin/sh\necho 1\n", "sleep": "#!/bin/sh\nexit 0\n",
            "owner": '#!/bin/sh\n[ "${MOCK_OWNER:-yes}" = yes ]\n',
        }.items():
            self.write(name, text.encode())
        self.packages = self.root / "packages.list"
        self.packages.write_text("com.a 10001 0\ncom.system 1000 0\ncom.b 10002 0\ncom.a 10001 0\n")
        self.env = dict(
            os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", MOCK_CALLS=str(self.calls), MOCK_FEATURES=FEATURES,
            ZM71_NATIVE=str(self.bin / "native"), ZM71_KSUD=str(self.bin / "ksud"), ZM71_RESETPROP=str(self.bin / "resetprop"),
            ZM76_STATE=str(self.state), ZM76_OWNER=str(self.bin / "owner"), ZM76_SUSFS_TOOL=str(self.bin / "ksu_susfs"),
            ZM71_EXTERNAL_FLAG=str(self.root / "external"), ZM75_STORAGE_ROOT=str(self.storage),
            ZM76_MODULES_ROOT=str(self.modules), ZM76_PACKAGES_LIST=str(self.packages),
            ZM79_BREZYGISK_ROOT=str(self.brezygisk), ZM79_STORAGE_WAIT="2",
        )

    def write(self, name, data):
        path = self.bin / name
        path.write_bytes(data)
        path.chmod(0o755)

    def run_adapter(self, *args, **env):
        return subprocess.run(
            [SHELL, str(self.bin / "zm-brene79"), *args], env={**self.env, **env}, text=True, capture_output=True, timeout=20
        )

    def ok(self, *args, **env):
        result = self.run_adapter(*args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def applied(self):
        return self.calls.read_text().splitlines()

    def test_status_reports_new_switches_off_without_writing(self):
        report = json.loads(self.ok("status"))
        self.assertEqual(report["version"], "0.0.79")
        values = report["settings"]["values"]
        self.assertEqual(len(values), 17)
        self.assertEqual({key for key, value in values.items() if value == "true"}, {"shrink_buffer_size"})
        self.assertFalse(self.state.exists() or self.brezygisk.exists())
        self.assertEqual(self.applied(), [])

    def test_defaults_do_not_register_any_susfs_rule(self):
        self.ok("late")
        self.assertEqual([call for call in self.applied() if call.startswith(("ksud", "ksu_susfs"))], [])

    def test_saved_brene77_settings_survive(self):
        self.state.mkdir()
        (self.state / "options").write_text("# note\nhide_third_party_apps=true\nspoof_hosts=true\nfuture_key=7\n")
        (self.state / "paths-tmp").write_text("keep-*\n")
        self.ok("set", "hide_adb_socket", "true")
        saved = (self.state / "options").read_text()
        for line in ("# note", "hide_third_party_apps=true", "spoof_hosts=true", "future_key=7", "hide_adb_socket=true"):
            self.assertIn(line + "\n", saved)
        self.assertNotIn("brezygisk", saved)
        self.ok("set", "hide_adb_socket", "false")
        self.assertEqual((self.state / "options").read_text().count("hide_adb_socket="), 1)
        self.assertEqual(json.loads(self.ok("status"))["path_lists"]["tmp"], ["keep-*"])

    def test_adb_socket_uses_the_loop_rule(self):
        self.ok("set", "hide_adb_socket", "true")
        self.assertEqual(self.applied(), [])
        self.ok("late")
        self.assertIn("ksu_susfs add_sus_path_loop /dev/socket/adbd", self.applied())

    def test_adb_socket_is_blocked_by_owner_version_and_feature(self):
        self.ok("set", "hide_adb_socket", "true")
        cases = ({"MOCK_OWNER": "no"}, {"MOCK_VERSION": "v2.5.0"}, {"MOCK_FEATURES": "CONFIG_KSU_SUSFS_SUS_MAP"})
        for env in cases:
            self.assertEqual(self.run_adapter("late", **env).returncode, 65, env)
        (self.root / "external").write_text("ReSuSFS\n")
        self.assertEqual(self.run_adapter("late").returncode, 65)
        self.assertFalse(any("adbd" in call for call in self.applied()))

    def test_kernel_error_is_reported(self):
        self.ok("set", "shrink_buffer_size", "false")
        self.ok("set", "hide_adb_socket", "true")
        self.assertEqual(self.run_adapter("late", MOCK_FAIL="95").returncode, 95)

    def test_all_vector_files_are_mapped(self):
        folder = self.modules / "zygisk_vector/zygisk"
        (folder / "sub").mkdir(parents=True)
        for name in ("arm64-v8a.so", "x86_64.so", "with space.so"):
            (folder / name).write_text("x")
        self.ok("set", "hide_vector_injection", "true")
        self.ok("late")
        maps = [call.rsplit("/", 1)[1] for call in self.applied() if "add-sus-map" in call]
        self.assertEqual(sorted(maps), ["arm64-v8a.so", "with space.so", "x86_64.so"])

    def test_new_kernelsu_directory_is_hidden(self):
        for name in ("com.resukisu.resukisu.dev", "com.sukisu.nova", "com.other"):
            (self.storage / "data" / name).mkdir(parents=True)
        self.ok("set", "hide_ksu_directories", "true")
        self.ok("late")
        paths = [Path(call.split()[-1]).name for call in self.applied() if "add-sus-path-loop" in call]
        self.assertEqual(sorted(paths), ["com.resukisu.resukisu.dev", "com.sukisu.nova"])

    def test_late_storage_is_awaited(self):
        folder = self.storage / "obb/com.sukisu.nova"
        # Other rules are active and saving works while the phone is still locked.
        self.write("sleep", (
            f"#!/bin/sh\ngrep -q adbd '{self.calls}' || exit 1\n[ ! -e '{self.state}/apply.lock' ] || exit 1\nmkdir -p '{folder}'\n"
        ).encode())
        self.ok("set", "hide_adb_socket", "true")
        self.ok("set", "hide_ksu_directories", "true")
        self.ok("late")
        self.assertTrue(any(call.endswith("obb/com.sukisu.nova") for call in self.applied()))

    def test_locks_left_by_a_power_loss_are_cleared_early(self):
        for name in ("apply.lock", "config.lock"):
            (self.state / name).mkdir(parents=True)
        self.assertEqual(self.run_adapter("late").returncode, 75)
        self.ok("early")
        self.ok("late")
        self.ok("set", "hide_adb_socket", "true")

    def test_missing_storage_ends_with_error_but_keeps_other_rules(self):
        self.ok("set", "hide_ksu_directories", "true")
        self.ok("set", "hide_adb_socket", "true")
        result = self.run_adapter("late")
        self.assertEqual(result.returncode, 66)
        self.assertIn("nicht bereit", result.stderr)
        self.assertTrue(any("adbd" in call for call in self.applied()))
        self.assertFalse((self.state / "apply.lock").exists())

    def test_all_uid_filter_excludes_system_uids(self):
        self.ok("set", "hide_all_apps_with_uid_10000_and_above", "true")
        self.ok("late")
        self.assertIn("ksud susfs set-priority-uid-filter com.a,com.b", self.applied())

    def test_hosts_redirect_works_with_android_chcon(self):
        hosts = self.root / "hosts"
        hosts.write_text("0.0.0.0 ads\n")
        self.write("zm-brene79", FILES["bin/zm-brene79"].replace(b"/system/etc/hosts", str(hosts).encode()))
        self.write("chcon", b"#!/bin/sh\ncase $1 in -*) exit 1;; esac\n[ $# = 2 ]\n")
        self.write("stat", b"#!/bin/sh\n[ \"$2\" = %C ] && { echo u:object_r:system_file:s0; exit; }\nexec /usr/bin/stat \"$@\"\n")
        self.ok("set", "spoof_hosts", "true")
        self.ok("late")
        view = self.state / "fake-files/hosts"
        self.assertIn(f"ksud susfs add-open-redirect {hosts} {view} 3", self.applied())
        self.assertIn("localhost", view.read_text())
        self.assertEqual(hosts.read_text(), "0.0.0.0 ads\n")

    def test_brezygisk_marker_round_trip(self):
        marker = self.brezygisk / "unmount"
        self.brezygisk.mkdir()
        (self.brezygisk / "other").write_text("keep")
        self.ok("set", "brezygisk_unmount", "true")
        self.assertTrue(marker.is_file())
        self.assertEqual(self.ok("get", "brezygisk_unmount"), "true\n")
        self.assertEqual(json.loads(self.ok("status"))["settings"]["values"]["brezygisk_unmount"], "true")
        self.ok("set", "brezygisk_unmount", "false")
        self.assertFalse(marker.exists())
        self.assertEqual((self.brezygisk / "other").read_text(), "keep")

    def test_boot_hash_is_saved_and_applied_early_only(self):
        self.ok("early")
        self.ok("hash-set", "AB" * 32)
        self.assertEqual(json.loads(self.ok("status"))["verified_boot_hash"], "ab" * 32)
        self.assertEqual(self.applied(), [])
        self.write("native", NATIVE.replace("config get susfs.path_hide", "config get brene.prop_spoofing").encode())
        self.ok("early")
        self.assertEqual(self.applied(), ["resetprop -n ro.boot.vbmeta.digest " + "ab" * 32])
        self.ok("early", MOCK_OWNER="no")
        (self.root / "external").write_text("ReSuSFS\n")
        self.ok("early")
        self.assertEqual(len(self.applied()), 1)
        (self.root / "external").unlink()
        self.ok("hash-set", "")
        self.ok("early")
        self.assertEqual(len(self.applied()), 1)

    def test_invalid_boot_hash_is_rejected(self):
        for value in ("ab" * 31, "zz" * 32, "ab" * 33, "$(id)", "ab" * 32 + "\nx"):
            self.assertEqual(self.run_adapter("hash-set", value).returncode, 64, value)
        self.assertFalse(self.state.exists())
        self.state.mkdir()
        (self.state / "boot-hash").write_text("broken\n")
        self.assertEqual(self.run_adapter("early").returncode, 65)
        self.assertEqual(self.applied(), [])

    def test_invalid_input_is_rejected(self):
        for args in (("set", "hide_adb_socket", "1"), ("set", "brezygisk_unmount", "x"), ("set", "$(id)", "true"),
                     ("get", "hide_adb"), ("set", "hide_adb_socket")):
            self.assertEqual(self.run_adapter(*args).returncode, 64, args)
        self.assertFalse(self.state.exists() or self.brezygisk.exists())


class ArchiveTests(unittest.TestCase):
    def test_metadata_and_preserved_files(self):
        manifest = json.loads(FILES["build-manifest.json"])
        self.assertEqual(manifest["brene_version"], "0.0.79")
        self.assertIn(".brene79.susfs240.", FILES["module.prop"].decode())
        self.assertIn(b"id=meta-zeromount\n", FILES["module.prop"])
        for name, checksum in manifest["baseline_files_preserved_sha256"].items():
            self.assertEqual(hashlib.sha256(FILES[name]).hexdigest(), checksum, name)
        for name in ("bin/zm-susfs-owner", "bin/zm-bootguard", "bin/arm64-v8a/zm-native-core", "webroot/index.html"):
            self.assertIn(name, manifest["baseline_files_preserved_sha256"])

    def test_every_entry_point_reaches_the_new_adapter(self):
        self.assertIn(b'" brene79 late ', FILES["boot-completed.sh"])
        self.assertTrue(FILES["boot-completed.sh"].endswith(b"\n) &\n"))
        self.assertLess(FILES["post-fs-data.sh"].index(b" brene79 early "), FILES["post-fs-data.sh"].index(b'"$BIN" detect'))
        self.assertIn(b"brene76|brene77|brene79)", FILES["bin/zm"])
        self.assertIn(b'$BINDIR/zm-brene79"', FILES["bin/zm"])
        for version in (76, 77):
            self.assertIn(b"/zm-brene79", FILES[f"bin/zm-brene{version}"])
            self.assertIn(b"brene79.html", FILES[f"webroot/brene{version}.html"])
        for name in ("brene69", "susfs-brene", "susfs-rules"):
            self.assertNotIn(b"brene77.html", FILES[f"webroot/{name}.html"])
        self.assertIn(f'id="{NOTICE}"'.encode(), FILES["webroot/brene79.html"])

    def test_changed_baseline_is_refused(self):
        with self.assertRaises(ValueError):
            integrate_adapter(FILES["bin/zm-brene79"].decode())


if __name__ == "__main__":
    unittest.main(argv=["test.py", *REST])
