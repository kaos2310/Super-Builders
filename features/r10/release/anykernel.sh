### AnyKernel3 Ramdisk Mod Script
## osm0sis @ xda-developers

### AnyKernel setup
# global properties
properties() { '
kernel.string=KAOSLAB R10 - SM-S928B S928BXXS6EZL1 EUX (AnyKernel3 by WildKernels/osm0sis)
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=0
do.check_boot_version=0
device.name1=e3q
device.name2=e3qxeea
device.name3=
device.name4=
device.name5=
supported.versions=
supported.patchlevels=
supported.vendorpatchlevels=
keycheck.timeout=10
'; } # end properties


### AnyKernel install
## boot shell variables
block=boot
is_slot_device=auto
ramdisk_compression=auto
patch_vbmeta_flag=auto
no_magisk_check=1

# import functions/variables and setup patching - see for reference (DO NOT REMOVE)
. tools/ak3-core.sh

# GKI check
kernel_version=$(cat /proc/version | awk -F '-' '{print $1}' | awk '{print $3}')
case $kernel_version in
    5.10*) ksu_supported=true ;;
    5.15*) ksu_supported=true ;;
    6.1*) ksu_supported=true ;;
    6.6*) ksu_supported=true ;;
    6.12*) ksu_supported=true ;;
    *) ksu_supported=false ;;
esac

ui_print " " "  -> Wild Kernels Supported: $ksu_supported"
$ksu_supported || abort "  -> Non-GKI device, abort."

# BEGIN R10 TARGET GUARD
# Strict target checks before split_boot or partition writes. OrangeFox
# exposes the installed ROM identity in distinct properties. Never infer
# firmware from the filename, recovery kernel version, or bootloader alone.
r10_prop() { getprop "$1" 2>/dev/null || true; }
s928b_model=$(r10_prop ro.product.model)
s928b_vendor_model=$(r10_prop ro.product.vendor.model)
[ -n "$s928b_model" ] || s928b_model="$s928b_vendor_model"
case "$s928b_model" in
    SM-S928B|SM-S928B/DS) ;;
    *) abort "  -> Requires SM-S928B; found ${s928b_model:-unknown}" ;;
esac
if [ -n "$s928b_vendor_model" ]; then
    case "$s928b_vendor_model" in
        SM-S928B|SM-S928B/DS) ;;
        *) abort "  -> Conflicting vendor model: $s928b_vendor_model" ;;
    esac
fi
case "$(r10_prop ro.product.device)" in
    e3q|e3qxeea) ;;
    *) abort "  -> Requires e3q/e3qxeea device." ;;
esac

s928b_pda=$(r10_prop ro.build.PDA)
fox_incremental=$(r10_prop orangefox.system.incremental)
fox_fingerprint=$(r10_prop orangefox.system.fingerprint)
if [ -z "$s928b_pda" ]; then
    # The observed OrangeFox recovery has no PDA property. Require
    # concordant installed-ROM incremental and fingerprint evidence.
    [ "$fox_incremental" = "S928BXXS6EZL1" ] ||
        abort "  -> Missing PDA and matching OrangeFox ROM incremental."
    [ "$(r10_prop ro.build.version.incremental)" = "$fox_incremental" ] ||
        abort "  -> OrangeFox and Android incremental disagree."
    case "$fox_fingerprint" in
        samsung/e3q*/e3q:*/S928BXXS6EZL1:user/release-keys) ;;
        *) abort "  -> OrangeFox ROM fingerprint does not match EZL1." ;;
    esac
    [ "$(r10_prop ro.build.fingerprint)" = "$fox_fingerprint" ] ||
        abort "  -> OrangeFox and Android fingerprints disagree."
    s928b_pda="$fox_incremental"
    ui_print "  -> Firmware identity confirmed using OrangeFox ROM metadata."
fi
[ "$s928b_pda" = "S928BXXS6EZL1" ] || abort "  -> Requires firmware S928BXXS6EZL1; found ${s928b_pda:-unknown}"
if [ -n "$fox_incremental" ] || [ -n "$fox_fingerprint" ]; then
    [ "$fox_incremental" = "$s928b_pda" ] ||
        abort "  -> Conflicting OrangeFox ROM incremental."
    case "$fox_fingerprint" in
        samsung/e3q*/e3q:*/S928BXXS6EZL1:user/release-keys) ;;
        *) abort "  -> Conflicting OrangeFox ROM fingerprint." ;;
    esac
fi

s928b_csc=$(r10_prop ro.csc.sales_code)
boot_csc=$(r10_prop ro.boot.sales_code)
[ -n "$s928b_csc" ] || s928b_csc="$boot_csc"
[ "$s928b_csc" = "EUX" ] || abort "  -> Requires EUX CSC; found ${s928b_csc:-unknown}"
[ -z "$boot_csc" ] || [ "$boot_csc" = "$s928b_csc" ] ||
    abort "  -> Conflicting boot CSC: $boot_csc"

# Accept the exact stock EZL1 bootloader or the separately audited
# BYH4/EZL1 configuration. BYH4 is allowed only with matching boot
# properties and the exact previously inspected source boot partition.
s928b_bl=$(r10_prop ro.boot.bootloader)
legacy_bl=$(r10_prop ro.bootloader)
[ -n "$s928b_bl" ] || s928b_bl="$legacy_bl"
[ -z "$legacy_bl" ] || [ "$legacy_bl" = "$s928b_bl" ] ||
    abort "  -> Conflicting bootloader identities. No boot image written."
if [ "$s928b_bl" = "S928BXXS6EZL1" ]; then
    ui_print "  -> Matching EZL1 bootloader."
elif [ "$s928b_bl" = "S928BXXS4BYH4" ]; then
    [ "$(r10_prop ro.boot.bootloader)" = "S928BXXS4BYH4" ] &&
        [ "$legacy_bl" = "S928BXXS4BYH4" ] ||
        abort "  -> BYH4 requires concordant bootloader properties."
    [ "$(r10_prop ro.boot.vbmeta.device_state)" = "unlocked" ] ||
        abort "  -> BYH4 requires the previously verified unlocked device state."
    r10_boot=/dev/block/by-name/boot
    r10_target=$(readlink -f "${BLOCK:-}" 2>/dev/null) ||
        abort "  -> Cannot resolve AnyKernel boot target."
    r10_actual=$(readlink -f "$r10_boot" 2>/dev/null) ||
        abort "  -> Cannot resolve BYH4 source boot partition."
    [ -n "$r10_target" ] && [ "$r10_target" = "$r10_actual" ] ||
        abort "  -> BYH4 boot target differs from the audited partition."
    [ "$(blockdev --getsize64 "$r10_boot" 2>/dev/null)" = "100663296" ] ||
        abort "  -> BYH4 boot partition capacity differs from audited source."
    r10_digest=$(sha256sum "$r10_boot" 2>/dev/null) ||
        abort "  -> Cannot verify BYH4 source boot image."
    r10_digest=${r10_digest%% *}
    [ "$r10_digest" = "b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668" ] ||
        abort "  -> BYH4 source boot hash differs from audited EZL1 baseline."
    ui_print "  -> BYH4/EZL1 exact source boot verified; no bootloader update."
else
    abort "  -> Unverified bootloader: ${s928b_bl:-unknown}. No boot image written."
fi
ui_print "  -> Firmware target SM-S928B S928BXXS6EZL1 (EUX)."
# END R10 TARGET GUARD

# boot install
split_boot

# Remove invalid standalone values left by older S928B AnyKernel ZIPs.
# Android GKI bootconfig lives in vendor_boot and is deliberately not
# modified here; this helper only edits the boot image kernel cmdline.
sanitize_s928b_cmdline() {
    local cmdfile header_mode=0
    if [ -f "$SPLITIMG/cmdline.txt" ]; then
        cmdfile="$SPLITIMG/cmdline.txt"
    else
        cmdfile="$AKHOME/cmdtmp"
        header_mode=1
        grep "^cmdline=" "$SPLITIMG/header" | cut -d= -f2- > "$cmdfile"
    fi
    awk '{
        output = ""
        for (i = 1; i <= NF; i++) {
            if ($i != "off" && $i != "4M")
                output = output (output ? " " : "") $i
        }
        print output
    }' "$cmdfile" > "$cmdfile.clean"
    mv -f "$cmdfile.clean" "$cmdfile"
    if [ "$header_mode" = 1 ]; then
        sed -i "s|^cmdline=.*|cmdline=$(cat "$cmdfile")|" "$SPLITIMG/header"
        rm -f "$cmdfile"
    fi
}
sanitize_s928b_cmdline
ui_print "  -> Removed invalid standalone off/4M cmdline tokens"

# S928B daily: remove forced CPUFreq governor policy.
# This artifact is e3q-specific; do not rely on recovery properties.
# Samsung PowerHAL/WALT selects the runtime governor after boot.
patch_cmdline "cpufreq.default_governor=" ""
ui_print "  -> Removed forced CPUFreq default governor"

# Boot-only package: retain existing /data/adb module settings. They can
# be reviewed separately after the kernel boots; do not mutate them here.

# Do not preserve Samsung's explicit KPTI disable. With
# CONFIG_UNMAP_KERNEL_AT_EL0=y the kernel selects its safe default.
patch_cmdline "kpti=" ""
ui_print "  -> Removed explicit kpti=0 override"

# KASAN is compiled out; retain cmdline cleanup for older boot images.
# kasan_flag_enabled is supplied by an inactive ABI-compatible stub.
patch_cmdline "kasan=" "kasan=off"
patch_cmdline "log_buf_len=" "log_buf_len=4M"
ui_print "  -> KASAN compiled out; inactive GKI KMI stub retained"

if [ -f "$SPLITIMG/ramdisk.cpio" ]; then
    unpack_ramdisk
    write_boot
else
    flash_boot
fi

ui_print " "
ui_print "WildKernels Telegram Channel:"
ui_print "https://t.me/WildKernelsTG"
ui_print " "
ui_print "WildKernels Website:"
ui_print "https://wildkernels.dev"
ui_print " "
ui_print "GKI_KernelSU_SUSFS GitHub Repository:"
ui_print "https://github.com/WildKernels/GKI_KernelSU_SUSFS"
ui_print "GKI kernels with KernelSU and SUSFS."
ui_print " "
ui_print "OnePlus_KernelSU_SUSFS GitHub Repository:"
ui_print "https://github.com/WildKernels/OnePlus_KernelSU_SUSFS"
ui_print "OnePlus kernels with KernelSU and SUSFS."
ui_print " "
ui_print "Samsung_KernelSU_SUSFS GitHub Repository:"
ui_print "https://github.com/WildKernels/Samsung_KernelSU_SUSFS"
ui_print "Samsung kernels with KernelSU and SUSFS."
ui_print " "
ui_print "If you have any questions or need support, feel free to join our Telegram channel!" 
ui_print " "
ui_print "Thank you for using Wild Kernels! - TheWildJames"
ui_print " "