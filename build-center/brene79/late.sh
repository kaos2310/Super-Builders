storage_needed() {
    [ "$(get_option hide_ksu_directories)" = true ] || [ "$(get_option filter_sdcard_with_exceptions)" = true ] ||
        [ -n "$(get_path_list app-dirs)" ]
}
wait_storage() {
    # User storage appears after the first unlock, which may be hours after the
    # start. Like BRENE, wait without a limit; only tests set one.
    local root=${ZM75_STORAGE_ROOT:-/storage/emulated/0/Android} left=${ZM79_STORAGE_WAIT:-}
    until [ -d "$root" ]; do
        [ "$left" != 0 ] || { echo 'BRENE79: Benutzerspeicher nicht bereit.' >&2; return 66; }
        [ -z "$left" ] || left=$((left - 1))
        sleep 1
    done
}
late_locked() (
    mkdir "$STATE/apply.lock" 2>/dev/null || exit 75
    trap 'rmdir "$STATE/apply.lock"' EXIT
    "$@"
)
apply_now() {
    if [ "$(get_option shrink_buffer_size)" = true ]; then
        logcat -G 64K || return $?
        "$RP" -n -p persist.logd.size 65536 || return $?
    fi
    if [ "$(get_option disable_child_process_restrictions)" = true ]; then
        "$RP" -n persist.sys.fflag.override.settings_enable_monitor_phantom_procs false || return $?
    fi
    apply_redirects || return $?
    apply_brene75 || return $?
    late_properties || return $?
    apply_brene77_paths now
}
apply_storage() {
    local rc=0
    require_owners || return $?
    apply_ksu_directories || rc=$?
    apply_brene77_paths storage || rc=$?
    return "$rc"
}
late_features() {
    boot_complete || { echo 'BRENE79: boot not completed' >&2; return 75; }
    require_owners || return $?
    local key rc=0
    for key in $KEYS; do get_option "$key" >/dev/null || return 65; done
    get_filter >/dev/null || return 65
    get_path_list app-dirs >/dev/null || return 65
    umask 077
    mkdir -p "$STATE" || return 1
    late_locked apply_now || rc=$?
    # The lock is free while waiting, so saving works and a restart leaves no lock.
    storage_needed || return "$rc"
    wait_storage || return $?
    late_locked apply_storage || rc=$?
    return "$rc"
}
