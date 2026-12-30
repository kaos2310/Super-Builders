"""Integrate the reviewed BRENE 0.0.79 functions into the BRENE77 package."""
import io
import json
from pathlib import Path
from zipfile import ZipFile

from brene77.apply import BRENE_SHA256 as BRENE77_SHA256
from brene77.apply import digest, read_text, replace_once

HERE = Path(__file__).resolve().parent
BRENE_SHA256 = "9dec830f5e9bb4f256d48c87b12b4c9a9ae10c6b87951b1f89b4d29d3fd52abc"
NOTICE = "brene-v0.0.79-modules"
OLD_NOTICE = "brene-v0.0.77-zygisk-detach"

EARLY = """# BRENE79: the saved verified boot hash must be visible before zygote starts.
"$MODDIR/bin/zm" brene79 early > /data/adb/zeromount/.brene79-early.log 2>&1 || \\
    echo "zeromount: BRENE79 boot hash not applied; inspect .brene79-early.log" > /dev/kmsg 2>/dev/null

"""


def bump(text):
    return text.replace("BRENE77", "BRENE79").replace("0.0.77", "0.0.79")


def cut(text, start, end):
    """Remove the block from start up to end; return the rest and the block."""
    if text.count(start) != 1:
        raise ValueError(f"Expected one occurrence of {start!r}")
    first = text.index(start)
    last = text.index(end, first)
    return text[:first] + text[last:], text[first:last]


def integrate_adapter(original):
    adapter = replace_once(bump(original), "usage: zm brene77", "usage: zm brene79")
    key = "hide_gapps"
    adapter = replace_once(adapter, key + '"\n', key + ' hide_adb_socket"\n')
    adapter = replace_once(adapter, key + ") return 0", key + "|hide_adb_socket|brezygisk_unmount) return 0")
    adapter = replace_once(adapter, key + ")$/", key + "|hide_adb_socket)$/")
    adapter = replace_once(
        adapter,
        "    key_valid \"$1\" || return 64\n    local value\n",
        "    key_valid \"$1\" || return 64\n"
        "    if [ \"$1\" = brezygisk_unmount ]; then get_brezygisk_unmount; return $?; fi\n"
        "    local value\n",
    )
    adapter = replace_once(
        adapter,
        "    case \"$2\" in true|false) ;; *) return 64;; esac\n",
        "    case \"$2\" in true|false) ;; *) return 64;; esac\n"
        "    if [ \"$1\" = brezygisk_unmount ]; then set_brezygisk_unmount \"$2\"; return $?; fi\n",
    )
    adapter = replace_once(
        adapter, "for key in hide_ksu_directories hide_third_party_apps",
        "for key in hide_adb_socket hide_ksu_directories hide_third_party_apps",
    )
    # The kernel resolves loop paths at every app start, so the socket may be
    # created after this call. The private official tool accepts missing paths.
    adapter = replace_once(
        adapter,
        '    if [ "$(get_option hide_ksu_directories)" = true ]; then\n        require_feature',
        '    if [ "$(get_option hide_adb_socket)" = true ]; then\n'
        '        require_owners || return $?\n'
        '        require_feature CONFIG_KSU_SUSFS_SUS_PATH || return 65\n'
        '        [ -x "$SUSFS_TOOL" ] || { echo \'BRENE79: matching private SuSFS tool missing\' >&2; return 65; }\n'
        '        "$SUSFS_TOOL" add_sus_path_loop /dev/socket/adbd || return $?\n'
        '    fi\n'
        '    if [ "$(get_option hide_ksu_directories)" = true ]; then\n        require_feature',
    )
    adapter = replace_once(
        adapter, "com.resukisu.resukisu com.sukisu.ultra",
        "com.resukisu.resukisu com.resukisu.resukisu.dev com.sukisu.ultra",
    )
    modules = '"${ZM76_MODULES_ROOT:-/data/adb/modules}"/zygisk_vector/zygisk/'
    adapter = replace_once(adapter, f"{modules}arm64-v8a.so {modules}armeabi-v7a.so; do", f"{modules}*; do")
    # Android's own chcon has no --reference option, so every redirect failed there.
    adapter = replace_once(
        adapter, 'chcon --reference="$target" "$replacement"', 'chcon "$(stat -c %C "$target")" "$replacement"'
    )
    # Rules for user storage move behind the first unlock; everything else stays immediate.
    adapter, folders = cut(
        adapter, '    if [ "$(get_option hide_ksu_directories)" = true ]; then\n',
        '    if [ "$(get_option hide_third_party_apps)" = true ]',
    )
    for condition, stage in (
        ('[ "$tmp" = true ]; then', "now"), ('[ "$sdcard" = true ]; then', "storage"),
        ('[ -n "$app_dirs" ]; then', "storage"), ('[ "$gapps" = true ]; then', "now"),
    ):
        adapter = replace_once(adapter, "if " + condition, f'if [ "$1" = {stage} ] && {condition}')
    adapter, _ = cut(adapter, "late_features() {\n", "status() {\n")
    additions = "\n\n".join((
        (HERE / "adapter-additions.sh").read_text(encoding="utf-8").strip(),
        "apply_ksu_directories() {\n" + folders + "}",
        (HERE / "late.sh").read_text(encoding="utf-8").strip(),
    ))
    adapter = replace_once(adapter, "status() {\n    # Status performs", additions + "\nstatus() {\n    # Status performs")
    adapter = replace_once(
        adapter, "    paths_status || return $?\n",
        "    paths_status || return $?\n    value=$(get_boot_hash) || value=\n"
        "    printf ',\"verified_boot_hash\":\"%s\"' \"$value\"\n",
    )
    adapter = replace_once(
        adapter, '    late) [ "$#" -eq 1 ]',
        '    hash-set) [ "$#" -eq 2 ] || exit 64; set_boot_hash "$2";;\n'
        '    early) [ "$#" -eq 1 ] || exit 64; early_features;;\n'
        '    late) [ "$#" -eq 1 ]',
    )
    adapter = replace_once(adapter, "SCOPE LIST|late'", "SCOPE LIST|hash-set HASH|early|late'")
    return replace_once(
        adapter, "    for key in $KEYS; do\n        value=$(get_option \"$key\") || return $?\n",
        "    for key in $KEYS brezygisk_unmount; do\n        value=$(get_option \"$key\") || return $?\n",
    )


def integrate_ui(original):
    ui = bump(original).replace("brene77", "brene79")
    ui = replace_once(ui, "'hide_gapps']);", "'hide_gapps', 'hide_adb_socket', 'brezygisk_unmount']);")
    ui = replace_once(
        ui, "'SUS_MAP für vorhandene arm64-/arm32-Dateien von zygisk_vector;",
        "'SUS_MAP für alle Dateien im Zygisk-Ordner von zygisk_vector;",
    )
    ui = replace_once(ui, "export function saveCommand(", """export function hashSaveCommand(value) {
  const hash = typeof value === 'string' ? value.trim().toLowerCase() : null;
  if (hash === null || !/^([0-9a-f]{64})?$/.test(hash)) throw new Error('Der Boot-Hash braucht genau 64 Hex-Zeichen');
  return `${BIN} brene79 hash-set '${hash}'`;
}
export function saveCommand(""")
    ui = replace_once(ui, "  function disableAll(value) {\n", """  function disableAll(value) {
    byId('boot-hash').disabled = value;
    byId('boot-hash-save').disabled = value;
""")
    ui = replace_once(ui, "    savedPaths = pathLists;\n", """    savedPaths = pathLists;
    hashSaveCommand(report.verified_boot_hash);
    byId('boot-hash').value = report.verified_boot_hash;
""")
    ui = replace_once(ui, "  byId('refresh').addEventListener('click', refresh);", """  byId('boot-hash-save').addEventListener('click', async () => {
    if (pending) return;
    let command;
    try { command = hashSaveCommand(byId('boot-hash').value); } catch (error) { message(error.message); return; }
    if (!scope.confirm('Boot-Hash speichern? Er wirkt ab dem nächsten Boot. Ein leeres Feld schaltet die Funktion aus.')) return;
    pending = true; disableAll(true);
    try {
      await exec(command, scope);
      const report = JSON.parse(await exec(STATUS_COMMAND, scope));
      applySettings(report);
      if (hashSaveCommand(report.verified_boot_hash) !== command) throw new Error('Gespeicherter Boot-Hash stimmt nicht überein');
      disableAll(false); message('Boot-Hash gespeichert und zurückgelesen.');
    } catch (error) {
      message('Speicherstatus unklar. Status neu lesen. ' + error.message);
      byId('refresh').disabled = false;
    } finally { pending = false; }
  });
  byId('refresh').addEventListener('click', refresh);""")
    return replace_once(ui, "];\nexport function filterSaveCommand", """ ['ADB-Socket verbergen','Verbirgt /dev/socket/adbd vor Apps über SUS_PATH. ADB selbst bleibt nutzbar.'],
 ['BreZygisk Unmount','Setzt oder entfernt /data/adb/brezygisk/unmount. Wirkt nur mit dem separaten Modul BreZygisk und erst nach einem Neustart.'],
];
export function filterSaveCommand""")


def compatibility_notice():
    names = json.loads((HERE / "modules.json").read_text(encoding="utf-8"))
    listed = ", ".join(f"<code>{name}</code>" for name in names)
    return (
        f'<section id="{NOTICE}" aria-labelledby="module-compatibility-heading">\n'
        '<h2 id="module-compatibility-heading">Modulkompatibilität</h2>\n'
        '<p class="muted">BRENE 0.0.79 führt diese Module unter „Inkompatibel, ungetestet oder erkennbar“: '
        f"{listed}. Das ist die Einstufung von BRENE; ZeroMount ändert kein anderes Modul.</p>\n</section>"
    )


def make_changes(base, nova, version_code, firmware):
    changes = {}
    changes["bin/zm-brene79"] = integrate_adapter(read_text(base, "bin/zm-brene77"))
    for version in (76, 77):
        changes[f"bin/zm-brene{version}"] = '#!/system/bin/sh\nexec "${0%/*}/zm-brene79" "$@"\n'
    dispatcher = replace_once(read_text(base, "bin/zm"), "brene76|brene77)", "brene76|brene77|brene79)")
    if '$BINDIR/zm-brene77"' not in dispatcher:
        raise ValueError("BRENE77 dispatcher target missing")
    changes["bin/zm"] = dispatcher.replace('$BINDIR/zm-brene77"', '$BINDIR/zm-brene79"')
    # In the background, because it may wait for the first unlock.
    changes["boot-completed.sh"] = bump(replace_once(
        read_text(base, "boot-completed.sh"),
        '"$MODDIR/bin/zm" brene77 late > /data/adb/zeromount/.brene75-late.log 2>&1 || '
        'echo "zeromount: BRENE77 feature pending/failed; inspect .brene75-late.log" > /dev/kmsg 2>/dev/null\n',
        '(\n    "$MODDIR/bin/zm" brene79 late > /data/adb/zeromount/.brene75-late.log 2>&1 || \\\n'
        '        echo "zeromount: BRENE79 feature pending/failed; inspect .brene75-late.log" > /dev/kmsg 2>/dev/null\n) &\n',
    ))
    changes["post-fs-data.sh"] = replace_once(read_text(base, "post-fs-data.sh"), '"$BIN" detect\n', EARLY + '"$BIN" detect\n')

    props = replace_once(
        read_text(base, "module.prop"), f".brene77.susfs240.nova{nova}.", f".brene79.susfs240.nova{nova}."
    )
    props = replace_once(props, f"versionCode={version_code}\n", f"versionCode={version_code + 1}\n")
    changes["module.prop"] = replace_once(props, "BRENE 0.0.77", "BRENE 0.0.79")
    changes["customize.sh"] = replace_once(read_text(base, "customize.sh"), " / BRENE77 / ", " / BRENE79 / ")

    page = read_text(base, "webroot/brene77.html")
    start = page.index(f'<section id="{OLD_NOTICE}"')
    end = page.index("</section>", start) + len("</section>")
    page = page[:start] + compatibility_notice() + page[end:]
    field = (HERE / "boot-hash.html").read_text(encoding="utf-8")
    page = replace_once(page, '  <button id="refresh"', field + '  <button id="refresh"')
    changes["webroot/brene79.html"] = bump(page).replace("brene77", "brene79")
    for name in ("brene69", "susfs-brene", "susfs-rules"):
        key = f"webroot/{name}.html"
        changes[key] = bump(read_text(base, key)).replace("brene77.html", "brene79.html")
    redirect = read_text(base, "webroot/brene76.html").replace("brene77.html", "brene79.html")
    for version in (71, 75, 76, 77):
        changes[f"webroot/brene{version}.html"] = redirect
    changes["webroot/assets/brene79.mjs"] = integrate_ui(read_text(base, "webroot/assets/brene77.mjs"))
    for version in (76, 77):
        changes[f"webroot/assets/brene{version}.mjs"] = "export * from './brene79.mjs';\n"
    for name in (f"README-Guard6.13-Nova{nova}.md", f"README-SukiSU{nova}.md"):
        changes[name] = replace_once(read_text(base, name), " / BRENE77 / ", " / BRENE79 / ")
    notes = (HERE / "release-notes.md").read_text(encoding="utf-8")
    changes["README-Guard6.13-BRENE79.md"] = replace_once(
        replace_once(notes, "@NOVA@", str(nova)), "@FIRMWARE@", firmware
    )
    return {name: text.encode() for name, text in changes.items()}


def upstream_files(raw, checksum, version):
    if digest(raw) != checksum:
        raise ValueError(f"Official BRENE {version} archive hash mismatch")
    with ZipFile(io.BytesIO(raw)) as archive:
        files = {entry.filename: archive.read(entry) for entry in archive.infolist() if not entry.is_dir()}
    if f"version=v{version}\n" not in files["module.prop"].decode().replace("\r\n", "\n"):
        raise ValueError("BRENE input version mismatch")
    return files


def integration_receipt(changes, old_raw, new_raw, baseline_hash):
    old = upstream_files(old_raw, BRENE77_SHA256, "0.0.77")
    new = upstream_files(new_raw, BRENE_SHA256, "0.0.79")
    if new["tools/susfs"] != old["tools/susfs"]:
        raise ValueError("BRENE upstream helper changed")
    return {
        "schema": 1,
        "version": "0.0.79",
        "baseline_zip_sha256": baseline_hash,
        "upstream_archive_sha256": BRENE_SHA256,
        "upstream_files_sha256": {name: digest(data) for name, data in sorted(new.items())},
        "upstream_delta": {
            "added": sorted(new.keys() - old.keys()),
            "removed": sorted(old.keys() - new.keys()),
            "changed": sorted(name for name in new.keys() & old.keys() if new[name] != old[name]),
        },
        "changed_files_sha256": {name: digest(raw) for name, raw in sorted(changes.items())},
        "configuration_directory": "/data/adb/zeromount/brene71",
        "new_functions": ["hide_adb_socket", "brezygisk_unmount", "verified_boot_hash"],
        "extended_functions": ["hide_ksu_directories", "hide_vector_injection"],
        "new_switches_default_enabled": False,
        "retained_after_upstream_removal": ["hide_third_party_apps"],
        "application": "post-fs-data for the boot hash, otherwise boot-completed",
        "standalone_brene_hooks_installed": False,
        "native_binaries_rebuilt": False,
        "device_installation_tested": False,
        "device_boot_tested": False,
    }
