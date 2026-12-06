"""Integrate the reviewed BRENE 0.0.77 adapter and WebUI."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import stat
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
BRENE_SHA256 = "e6b1383bb1324c8a88be4e4bdf1abd1f05f45c8d9fe913e19443c1f7cfb0a47e"
SUMS = {"SHA256SUMS", "COMPAT-SHA256SUMS"}
MUTABLE = {"module.prop", "customize.sh", "webroot/cache.json", "webroot/zm-init.js"}
NEW_KEYS = ("filter_tmp_with_exceptions", "filter_sdcard_with_exceptions", "hide_gapps")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def read_package(archive):
    members = {}
    modes = {}
    for entry in archive.infolist():
        name = entry.filename
        path = PurePosixPath(name)
        mode = entry.external_attr >> 16
        if (
            name in members or path.is_absolute() or ".." in path.parts
            or str(path) != name or "\\" in name or ":" in name
            or not stat.S_ISREG(mode)
        ):
            raise ValueError(f"Unexpected ZIP entry: {name!r}")
        members[name] = archive.read(entry)
        modes[name] = mode
    return members, modes


def check_sums(members, name, excluded):
    expected = members.keys() - excluded
    checked = set()
    for line in members[name].decode().splitlines():
        checksum, file = line.split("  ", 1)
        if file not in expected or file in checked or checksum != digest(members[file]):
            raise ValueError(f"{name}: invalid file or hash for {file}")
        checked.add(file)
    if checked != expected:
        raise ValueError(f"{name}: unexpected omissions {sorted(expected - checked)}")


def make_sums(members, excluded):
    return "".join(
        f"{digest(members[name])}  {name}\n" for name in sorted(members.keys() - excluded)
    ).encode()


def read_text(members, name):
    return members[name].decode().replace("\r\n", "\n")


def replace_once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError(f"Expected one occurrence of {anchor!r}")
    return text.replace(anchor, replacement, 1)


def integrate_adapter(original):
    adapter = original.replace("BRENE76", "BRENE77").replace("0.0.76", "0.0.77")
    adapter = adapter.replace("usage: zm brene76", "usage: zm brene77")
    key = "sanitize_build_fingerprint"
    adapter = replace_once(adapter, key + '"\n', key + " " + " ".join(NEW_KEYS) + '"\n')
    for suffix in (") return 0", ")$/"):
        adapter = replace_once(adapter, key + suffix, "|".join((key, *NEW_KEYS)) + suffix)
    # BRENE 77 keeps the Nova paths and drops HMA and Termux from the built-in list.
    adapter = replace_once(
        adapter, "com.sukisu.nova org.frknkrc44.hma_oss com.termux; do", "com.sukisu.nova; do"
    )
    # Accept the existing environment variable names and the installed state directory.
    helpers = (HERE / "adapter-paths.sh").read_text(encoding="utf-8").strip()
    adapter = replace_once(adapter, "late_features() {", helpers + "\n\nlate_features() {")
    adapter = replace_once(
        adapter, "    late_properties\n}\nstatus() {",
        "    late_properties || return $?\n    apply_brene77_paths\n}\nstatus() {",
    )
    adapter = replace_once(
        adapter,
        """    printf '}},\"sus_path_uid_filter_packages\":\"%s\",\"application\":\"next_boot\",\"device_tested\":false}\\n' "$filter"\n""",
        """    printf '}},\"sus_path_uid_filter_packages\":\"%s\",\"application\":\"next_boot\",\"device_tested\":false' "$filter"\n"""
        """    paths_status || return $?\n    printf '}\\n'\n""",
    )
    return replace_once(
        adapter,
        '    get) [ "$#" -eq 2 ] || exit 64; get_option "$2";;',
        '    paths-get) [ "$#" -eq 2 ] || exit 64; get_path_list "$2";;\n'
        '    paths-set) [ "$#" -eq 3 ] || exit 64; set_path_list "$2" "$3";;\n'
        '    get) [ "$#" -eq 2 ] || exit 64; get_option "$2";;',
    ).replace(
        "status|get KEY|set KEY true|false|late",
        "status|get KEY|set KEY true|false|paths-get SCOPE|paths-set SCOPE LIST|late",
    )


def integrate_ui(original):
    ui = original.replace("brene76", "brene77").replace("0.0.76", "0.0.77").replace("BRENE76", "BRENE77")
    ui = (
        "import { PATH_SCOPES, formatPathControls, pathSaveCommand, readPaths } from './path-lists.mjs';\n"
        + ui
    )
    ui = replace_once(
        ui, "'sanitize_build_fingerprint']);",
        "'sanitize_build_fingerprint', " + ", ".join(repr(key) for key in NEW_KEYS) + "]);",
    )
    ui = replace_once(ui, "];\nexport function filterSaveCommand", """ ['TMP-Filter mit Ausnahmen','Verbirgt Einträge unter /data/local/tmp und lässt passende Ausnahmen sichtbar.'],
 ['SD-Karten-Filter mit Ausnahmen','Verbirgt zusätzliche Einträge im Stammordner. Android-Standardordner und passende Ausnahmen bleiben sichtbar.'],
 ['GApps-Dateisichten verbergen','Wendet beim nächsten Boot SuSFS-Pfad- und Map-Regeln auf passende GApps-Einträge an. Benötigt Path Hiding und Maps Hiding.'],
];
export function filterSaveCommand""")
    ui = replace_once(ui, "  let savedFilter = ',';", "  let savedFilter = ',';\n  let savedPaths;")
    ui = replace_once(ui, "    for (const input of inputs.values()) input.disabled = value;", """    for (const pathScope of PATH_SCOPES) {
      byId('paths-' + pathScope).disabled = value;
      byId('paths-' + pathScope + '-save').disabled = value;
    }
    for (const input of inputs.values()) input.disabled = value;""")
    ui = replace_once(ui, "    const settings = report.settings;", """    if (report.version !== '0.0.77') throw new Error('Unerwartete Adapterversion');
    const settings = report.settings;""")
    ui = replace_once(ui, "    savedFilter = report.sus_path_uid_filter_packages;", """    const pathLists = readPaths(report);
    const pathControls = formatPathControls(report);
    savedFilter = report.sus_path_uid_filter_packages;
    savedPaths = pathLists;
    byId('path-controls-state').textContent = pathControls;
    for (const pathScope of PATH_SCOPES) byId('paths-' + pathScope).value = savedPaths.get(pathScope);""")
    return replace_once(ui, "  byId('refresh').addEventListener('click', refresh);", """  for (const pathScope of PATH_SCOPES) {
    const field = byId('paths-' + pathScope);
    const button = byId('paths-' + pathScope + '-save');
    const baseCommand = BIN + ' brene77';
    button.addEventListener('click', async () => {
      if (pending) return;
      let command;
      try { command = pathSaveCommand(baseCommand, pathScope, field.value); }
      catch (error) { message(error.message); return; }
      if (!scope.confirm('Pfadliste speichern? Die Liste wirkt ab dem nächsten Boot.')) return;
      pending = true; disableAll(true);
      try {
        await exec(command, scope);
        applySettings(JSON.parse(await exec(STATUS_COMMAND, scope)));
        if (pathSaveCommand(baseCommand, pathScope, savedPaths.get(pathScope)) !== command) {
          throw new Error('Gespeicherte Pfadliste stimmt nicht überein');
        }
        disableAll(false); message('Pfadliste gespeichert und zurückgelesen.');
      } catch (error) {
        message('Speicherstatus unklar. Status neu lesen. ' + error.message);
        byId('refresh').disabled = false;
      } finally { pending = false; }
    });
  }
  byId('refresh').addEventListener('click', refresh);""")


def make_changes(base, nova, version_code):
    changes = {}
    changes["bin/zm-brene77"] = integrate_adapter(read_text(base, "bin/zm-brene76"))
    changes["bin/zm-brene76"] = '#!/system/bin/sh\nexec "${0%/*}/zm-brene77" "$@"\n'
    dispatcher = read_text(base, "bin/zm")
    dispatcher = replace_once(dispatcher, "brene71|brene75|brene76)", "brene71|brene75|brene76|brene77)")
    changes["bin/zm"] = dispatcher.replace('$BINDIR/zm-brene75"', '$BINDIR/zm-brene77"')
    boot = read_text(base, "boot-completed.sh")
    changes["boot-completed.sh"] = boot.replace("BRENE71 optional", "BRENE77 optional").replace(
        ' brene75 late ', ' brene77 late '
    ).replace("BRENE71 feature pending", "BRENE77 feature pending")

    props = replace_once(
        read_text(base, "module.prop"),
        f".brene76.susfs240.nova{nova}.",
        f".brene77.susfs240.nova{nova}.",
    )
    props = replace_once(
        props, f"versionCode={version_code}\n", f"versionCode={version_code + 1}\n"
    )
    changes["module.prop"] = replace_once(props, "Guard6.13, 3D WebUI", "Guard6.13, BRENE 0.0.77, 3D WebUI")
    changes["customize.sh"] = replace_once(
        read_text(base, "customize.sh"), " / BRENE76 / ", " / BRENE77 / "
    )

    page = read_text(base, "webroot/brene76.html")
    page = page.replace("brene76", "brene77").replace("0.0.76", "0.0.77")
    page = replace_once(page, "Nova 35004", f"Nova {nova}").replace("wie in BRENE 76", "wie bisher")
    marker = '  <button id="refresh"'
    controls = (HERE / "path-controls.html").read_text(encoding="utf-8").rstrip()
    changes["webroot/brene77.html"] = replace_once(page, marker, controls + "\n" + marker)
    for name in ("brene69", "susfs-brene", "susfs-rules"):
        key = f"webroot/{name}.html"
        changes[key] = read_text(base, key).replace("brene76.html", "brene77.html")
    redirect = read_text(base, "webroot/brene71.html").replace("brene76.html", "brene77.html")
    for version in (71, 75, 76):
        changes[f"webroot/brene{version}.html"] = redirect
    changes["webroot/assets/brene77.mjs"] = integrate_ui(read_text(base, "webroot/assets/brene76.mjs"))
    changes["webroot/assets/brene76.mjs"] = "export * from './brene77.mjs';\n"
    changes["webroot/assets/path-lists.mjs"] = (HERE / "path-lists.mjs").read_text(encoding="utf-8")
    nova_readme = f"README-Guard6.13-Nova{nova}.md"
    notes = replace_once(read_text(base, nova_readme), " / BRENE76 / ", " / BRENE77 / ")
    changes[nova_readme] = replace_once(
        notes,
        "Runtime-Helfer wird in diesem Build aus dem passenden Quellstand neu für Android ARM64 gebaut.",
        "Das Modul enthält den ARM64-Laufzeithelfer aus der Nova-Vorlage.",
    )
    manager_readme = f"README-SukiSU{nova}.md"
    changes[manager_readme] = replace_once(
        read_text(base, manager_readme), " / BRENE75 / ", " / BRENE77 / "
    )
    changes["README-Guard6.13-BRENE77.md"] = replace_once(
        (HERE / "release-notes.md").read_text(encoding="utf-8"), "Nova 35095", f"Nova {nova}"
    )
    return {name: text.encode() for name, text in changes.items()}


def integration_receipt(base, changes, upstream, baseline_hash):
    with ZipFile(io.BytesIO(base["upstream/BRENE-v0.0.76.zip"])) as old_zip:
        old = {entry.filename: old_zip.read(entry) for entry in old_zip.infolist() if not entry.is_dir()}
    with ZipFile(io.BytesIO(upstream)) as new_zip:
        new = {entry.filename: new_zip.read(entry) for entry in new_zip.infolist() if not entry.is_dir()}
    if "version=v0.0.77\n" not in new["module.prop"].decode().replace("\r\n", "\n"):
        raise ValueError("BRENE input version mismatch")
    if new["tools/susfs"] != old["tools/susfs"]:
        raise ValueError("BRENE upstream helper changed")
    delta = {
        "added": sorted(new.keys() - old.keys()),
        "removed": sorted(old.keys() - new.keys()),
        "changed": sorted(name for name in new.keys() & old.keys() if new[name] != old[name]),
    }
    return {
        "schema": 1,
        "version": "0.0.77",
        "baseline_zip_sha256": baseline_hash,
        "upstream_archive_sha256": BRENE_SHA256,
        "upstream_files_sha256": {name: digest(data) for name, data in sorted(new.items())},
        "upstream_delta": delta,
        "changed_files_sha256": {name: digest(raw) for name, raw in sorted(changes.items())},
        "configuration_directory": "/data/adb/zeromount/brene71",
        "new_switches_default_enabled": False,
        "new_path_lists_default_empty": True,
        "application": "boot-completed",
        "app_folder_action": "SuSFS visibility only",
        "standalone_brene_hooks_installed": False,
        "native_binaries_rebuilt": False,
        "device_installation_tested": False,
        "device_boot_tested": False,
    }
