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
r10_cmdline_mode=preserve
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
    case "$r10_digest" in
        b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668) r10_cmdline_mode=stock_empty ;;
        b63d37ebc77b0e25c9b670966fa59fbbf8f582ced89c43da1338cbec9f27b40d) r10_cmdline_mode=restore_failed_r3 ;;
        *) abort "  -> BYH4 source boot hash differs from audited EZL1 baseline or failed R3." ;;
    esac
    ui_print "  -> BYH4/EZL1 exact source boot verified; no bootloader update."
else
    abort "  -> Unverified bootloader: ${s928b_bl:-unknown}. No boot image written."
fi
ui_print "  -> Firmware target SM-S928B S928BXXS6EZL1 (EUX)."
# END R10 TARGET GUARD

# boot install
split_boot

# BEGIN R4 STOCK CMDLINE POLICY
# EZL1 stock and R10 both have KASAN enabled in their embedded config.
# The failed R3 added kasan=off and log_buf_len=4M despite an empty stock
# boot cmdline. Do not copy earlier EZJB command-line mutations.
if [ "$r10_cmdline_mode" != "preserve" ]; then
    if [ -f "$SPLITIMG/cmdline.txt" ]; then
        r10_cmdline_file="$SPLITIMG/cmdline.txt"
        r10_cmdline=$(cat "$r10_cmdline_file")
        r10_header_mode=0
    elif [ -f "$SPLITIMG/header" ]; then
        r10_cmdline_file="$SPLITIMG/header"
        [ "$(grep -c '^cmdline=' "$r10_cmdline_file")" = 1 ] ||
            abort "  -> Cannot identify unique boot cmdline."
        r10_cmdline=$(sed -n 's/^cmdline=//p' "$r10_cmdline_file")
        r10_header_mode=1
    else
        abort "  -> Missing boot cmdline metadata."
    fi
    case "$r10_cmdline_mode" in
        stock_empty)
            [ -z "$r10_cmdline" ] ||
                abort "  -> Original EZL1 cmdline differs from verified empty baseline."
            ;;
        restore_failed_r3)
            [ "$r10_cmdline" = "kasan=off log_buf_len=4M" ] ||
                abort "  -> Failed R3 cmdline differs from verified state."
            if [ "$r10_header_mode" = 1 ]; then
                sed -i 's/^cmdline=.*$/cmdline=/' "$r10_cmdline_file" ||
                    abort "  -> Could not restore stock cmdline."
                [ "$(grep -c '^cmdline=$' "$r10_cmdline_file")" = 1 ] ||
                    abort "  -> Stock cmdline restoration failed."
            else
                : > "$r10_cmdline_file" || abort "  -> Could not restore stock cmdline."
                [ ! -s "$r10_cmdline_file" ] || abort "  -> Stock cmdline restoration failed."
            fi
            ;;
        *) abort "  -> Unexpected cmdline mode." ;;
    esac
    ui_print "  -> Verified empty EZL1 stock boot cmdline; no forced KASAN or log settings."
else
    ui_print "  -> Preserving existing boot cmdline."
fi
# END R4 STOCK CMDLINE POLICY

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