# BRENE 0.0.77 path settings stored alongside existing ZeroMount options.
path_list_file() {
    case "$1" in
        tmp|sdcard|app-dirs) printf '%s/paths-%s\n' "$STATE" "$1";;
        *) return 64;;
    esac
}

normalize_path_list() {
    LC_ALL=C awk -v scope="$1" '
        {
            bytes += length($0) + 1
            if (bytes > 8192) exit 64
            sub(/\r$/, "")
            gsub(/^[ \t]+|[ \t]+$/, "")
            if ($0 == "" || /^#/) next
            if (length($0) > 255 || $0 == "." || $0 == "..") exit 64
            if (scope == "app-dirs") {
                if ($0 !~ /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/) exit 64
            } else {
                invalid = $0
                gsub(/[-A-Za-z0-9_.*? ]|\[|\]/, "", invalid)
                if (invalid != "") exit 64
            }
            if (!seen[$0]++) print
        }
    '
}

get_path_list() {
    local file
    file=$(path_list_file "$1") || return $?
    [ ! -L "$file" ] || return 65
    [ -e "$file" ] || return 0
    [ -f "$file" ] || return 65
    normalize_path_list "$1" < "$file"
}

set_path_list() {
    local file value tmp rc=0
    file=$(path_list_file "$1") || return $?
    value=$(printf '%s' "$2" | normalize_path_list "$1") || return 64
    umask 077
    mkdir -p "$STATE" || return 1
    mkdir "$STATE/config.lock" 2>/dev/null || return 75
    if [ -L "$file" ] || { [ -e "$file" ] && [ ! -f "$file" ]; }; then
        rmdir "$STATE/config.lock"
        return 65
    fi
    tmp=$(mktemp "$STATE/paths.XXXXXXXX") || { rmdir "$STATE/config.lock"; return 1; }
    printf '%s' "$value" > "$tmp" && mv -f "$tmp" "$file" || rc=$?
    rm -f "$tmp"
    rmdir "$STATE/config.lock"
    return "$rc"
}

native_flag() {
    local value
    value=$("$NATIVE" config get "$1" 2>/dev/null) || value=null
    case "$value" in true|false) printf '%s' "$value";; *) printf null;; esac
}

require_native_flag() {
    local value
    value=$(native_flag "$1")
    [ "$value" = "$2" ] && return 0
    printf 'BRENE77: %s muss %s sein (Status: %s).\n' "$1" "$2" "$value" >&2
    return 65
}

path_list_json() {
    local list
    list=$(get_path_list "$1") || return $?
    printf '%s\n' "$list" | awk '
        BEGIN { printf "[" }
        NF { printf "%s\"%s\"", comma, $0; comma = "," }
        END { printf "]" }
    '
}

paths_status() {
    local tmp sdcard app_dirs
    tmp=$(path_list_json tmp) && sdcard=$(path_list_json sdcard) && app_dirs=$(path_list_json app-dirs) || return $?
    printf ',"path_lists":{"tmp":%s,"sdcard":%s,"app-dirs":%s}' "$tmp" "$sdcard" "$app_dirs"
    printf ',"path_controls":{"path_hide":%s,"maps_hide":%s,"auto_hide_tmp":%s,"hide_nonstandard_sdcard":%s}' \
        "$(native_flag susfs.path_hide)" "$(native_flag susfs.maps_hide)" \
        "$(native_flag brene.auto_hide_tmp)" "$(native_flag brene.hide_nonstandard_sdcard)"
}

matches_exception() {
    local name=$1 pattern
    while IFS= read -r pattern; do
        [ -n "$pattern" ] || continue
        # Shell patterns are interpreted only by case. They are never executed.
        case "$name" in $pattern) return 0;; esac
    done <<EOF
$2
EOF
    return 1
}

apply_path_exceptions() {
    local scope=$1 dir=$2 exceptions=$3 path name
    [ -d "$dir" ] && [ ! -L "$dir" ] || { printf 'BRENE77: Pfad nicht bereit: %s\n' "$dir" >&2; return 66; }
    for path in "$dir"/*; do
        [ -e "$path" ] && [ ! -L "$path" ] || continue
        name=${path##*/}
        if [ "$scope" = sdcard ]; then
            case "$name" in
                Alarms|Android|Audiobooks|DCIM|Documents|Download|Movies|Music|Notifications|Pictures|Podcasts|Recordings|Ringtones) continue;;
            esac
        fi
        matches_exception "$name" "$exceptions" && continue
        "$KSUD" susfs add-sus-path-loop "$path" || return $?
    done
}

apply_app_dirs() {
    local list=$1 kind package path
    local root=${ZM75_STORAGE_ROOT:-/storage/emulated/0/Android}
    [ -d "$root" ] && [ ! -L "$root" ] || { printf 'BRENE77: Pfad nicht bereit: %s\n' "$root" >&2; return 66; }
    while IFS= read -r package; do
        [ -n "$package" ] || continue
        for kind in data media obb; do
            [ ! -L "$root/$kind" ] || continue
            path=$root/$kind/$package
            [ -d "$path" ] && [ ! -L "$path" ] || continue
            "$KSUD" susfs add-sus-path-loop "$path" || return $?
        done
    done <<EOF
$list
EOF
}

apply_gapps() (
    local root=${ZM77_SCAN_ROOT:-} dir path
    local candidates
    candidates=$(mktemp "$STATE/gapps.XXXXXXXX") || exit 1
    trap 'rm -f "$candidates"' EXIT
    for dir in /system /system_ext /vendor /product /data/misc /data/dalvik-cache /data/resource-cache; do
        [ -d "$root$dir" ] || continue
        find "$root$dir" -iname '*gapps*' \( -type f -o -type d \) -print0 >> "$candidates" || exit $?
    done
    if [ -d "$root/data" ]; then
        find "$root/data" -maxdepth 1 -iname '*gapps*' \( -type f -o -type d \) -print0 >> "$candidates" || exit $?
    fi
    while IFS= read -r -d '' path; do
        if [ -f "$path" ]; then
            "$KSUD" susfs add-sus-map "$path" || exit $?
        fi
        "$KSUD" susfs add-sus-path-loop "$path" || exit $?
    done < "$candidates"
)

apply_brene77_paths() {
    local tmp sdcard gapps app_dirs list external rc=0
    tmp=$(get_option filter_tmp_with_exceptions) || return $?
    sdcard=$(get_option filter_sdcard_with_exceptions) || return $?
    gapps=$(get_option hide_gapps) || return $?
    app_dirs=$(get_path_list app-dirs) || return $?
    [ "$tmp:$sdcard:$gapps" != false:false:false ] || [ -n "$app_dirs" ] || return 0
    require_owners || return $?
    external=$(cat "${ZM71_EXTERNAL_FLAG:-/data/adb/zeromount/flags/external_susfs}" 2>/dev/null)
    case "$external" in ''|none) ;; *) echo 'BRENE77: Externer SuSFS-Verwalter aktiv.' >&2; return 65;; esac
    require_native_flag susfs.path_hide true || return $?
    require_feature CONFIG_KSU_SUSFS_SUS_PATH || { echo 'BRENE77: SuSFS v2.4.0 mit SUS_PATH erforderlich.' >&2; return 65; }
    if [ "$tmp" = true ]; then
        require_native_flag brene.auto_hide_tmp false && list=$(get_path_list tmp) && \
            apply_path_exceptions tmp "${ZM77_TMP_ROOT:-/data/local/tmp}" "$list" || rc=$?
    fi
    if [ "$sdcard" = true ]; then
        require_native_flag brene.hide_nonstandard_sdcard false && list=$(get_path_list sdcard) && \
            apply_path_exceptions sdcard "${ZM77_SDCARD_ROOT:-/storage/emulated/0}" "$list" || rc=$?
    fi
    if [ -n "$app_dirs" ]; then
        apply_app_dirs "$app_dirs" || rc=$?
    fi
    if [ "$gapps" = true ]; then
        if require_native_flag susfs.maps_hide true; then
            if require_feature CONFIG_KSU_SUSFS_SUS_MAP; then
                apply_gapps || rc=$?
            else
                echo 'BRENE77: SUS_MAP erforderlich.' >&2
                rc=65
            fi
        else
            rc=$?
        fi
    fi
    return "$rc"
}
