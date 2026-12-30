# BRENE 0.0.79: live marker of the separate BreZygisk module. Only its presence
# matters, so it is not duplicated in the ZeroMount options file.
brezygisk_marker() { printf '%s\n' "${ZM79_BREZYGISK_ROOT:-/data/adb/brezygisk}/unmount"; }
get_brezygisk_unmount() { if [ -e "$(brezygisk_marker)" ]; then echo true; else echo false; fi; }
set_brezygisk_unmount() {
    local marker
    marker=$(brezygisk_marker)
    case "$1" in
        true) [ -e "$marker" ] || { mkdir -p "${marker%/*}" && : > "$marker"; };;
        false) rm -f "$marker";;
        *) return 64;;
    esac
}

# BRENE 0.0.79 sets the saved verified boot hash before zygote starts. It is a
# property only; hardware attestation keeps reporting the real value.
normalize_hash() {
    local value
    value=$(printf '%s' "$1" | tr 'A-F' 'a-f')
    case "$value" in *[!0-9a-f]*) return 64;; esac
    [ "${#value}" -eq 64 ] || [ -z "$value" ] || return 64
    printf '%s\n' "$value"
}
get_boot_hash() {
    [ -f "$STATE/boot-hash" ] || return 0
    normalize_hash "$(cat "$STATE/boot-hash")"
}
set_boot_hash() {
    local value rc=0
    value=$(normalize_hash "$1") || return 64
    umask 077
    mkdir -p "$STATE" || return 1
    mkdir "$STATE/config.lock" 2>/dev/null || return 75
    printf '%s\n' "$value" > "$STATE/boot-hash.tmp.$$" && mv -f "$STATE/boot-hash.tmp.$$" "$STATE/boot-hash" || rc=$?
    rm -f "$STATE/boot-hash.tmp.$$"; rmdir "$STATE/config.lock"
    return "$rc"
}
early_features() {
    local value external
    # Nothing can hold a lock this early; one left by a power loss would block
    # saving and applying for good.
    rmdir "$STATE/apply.lock" "$STATE/config.lock" 2>/dev/null
    value=$(get_boot_hash) || { echo 'BRENE79: gespeicherter Boot-Hash ungültig.' >&2; return 65; }
    [ -n "$value" ] || return 0
    external=$(cat "${ZM71_EXTERNAL_FLAG:-/data/adb/zeromount/flags/external_susfs}" 2>/dev/null)
    case "$external" in ''|none) ;; *) return 0;; esac
    "$OWNER" allowed brene && native_enabled prop_spoofing || return 0
    "$RP" -n ro.boot.vbmeta.digest "$value"
}
