"""Create and test the R6D3 installer against the pinned R6D2 baseline."""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
import struct, gzip, json, os, subprocess, re, shlex, shutil

if not __debug__:
    raise RuntimeError("Run with verification enabled")
def digest(data):
    return sha256(data).hexdigest()

def verified_zip(path, expected):
    data = path.read_bytes()
    assert digest(data) == expected, path.name
    z = ZipFile(BytesIO(data))
    assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))
    return z

def header(length):
    return struct.pack('<8s9I', b'ANDROID!', length, 0, 469762476, 1584, 0, 0, 0, 0, 4).ljust(4096, b'\0')

FILE = "R10-R6D3-S928B-EZL1-EUX-BYH4-Nova35204-KPM-Interface-AnyKernel3-TEST.zip"
CAPACITY = 100663296
KERNEL = "a3da2e129b821f23a47144f08fe776e85d5a1aa5f5586964ba59089487b34608"
R6D2 = "bdcc62806196736d71dbdae835019ce7910ca114e5515bc6caf7779970d22bdf"
# Expected deterministic image produced by the R6D2 repacker with the exact EZL1 AVB page.
# This is a calculated allowlist value, not a readback from a physical R6D2 partition.
BOOT_R6D2 = "94e22469c53105a8d9b1677826a916bc4f8ff62cf661a4462cc29b717c610be3"
R6D = "3c77db5a1c065e52f9071064e47021ebc684f6d8a6c2afed9c2a11379408f65b"
R6C = "8fd583505f156288669e55c190609d767e52b579762b0e8758e5fc363c6e2e54"
STOCK = "57501919304e21dc20c9b173bae6211da8cd5856d2b461e31c4baf52b2239411"
BOOT_STOCK = "b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668"
BOOT_R6D = "6962533098b9c67d6d159e8f7ed437aebc3a141e87f6ae6784879e6a0d87cc62"
BOOT_R6C = "e42f0e7b9979b9dc28f6a1f0bedbc5a5fd0f76af6dbaa53a3b36f656f860c9b1"
ROOT = Path(os.environ["RUNNER_TEMP"]) / "r6d3-boot"
BINARY = "META-INF/com/google/android/update-binary"
linked = verified_zip(ROOT/"linked.zip", "12bf87c8000a1f75700177e21de1cb80db028edbc5ffc434e31de9ca35d82026")
report = verified_zip(ROOT/"report.zip", "aef7659413b80ee045b30086c3d3903d23cd3dcaea79b034c1a27e273b912bc5")
baseline = verified_zip(ROOT/"baseline.zip", "ab8280e5ca5269cf83d638739f82d56b47b63865436575af5d9a5aac30088802")
prior = verified_zip(ROOT/"prior.zip", "643cf31480353fd18df1a2ec3c18bdaf652b6e6e87e6c023e302130774563f05")
template = verified_zip(ROOT/"template.zip", "7cbdc1fe4b865f31b19cda6ccb5bd3d5a6a85bb24f8d6c76cabfdefa1feb4320")
old_name, = (n for n in template.namelist() if n.endswith(".zip"))
payload = template.read(old_name)
assert digest(payload) == "18766634df2903a2f97932f382ef75895516cc89975db50f33da19e8e8223b43"
ref = ZipFile(BytesIO(payload))
assert ref.testzip() is None and len(ref.namelist()) == len(set(ref.namelist()))
old = ref.read("Image")
assert digest(old) == R6C and len(old) == 53438976
img = linked.read("arch/arm64/boot/Image")
priorD = prior.read("arch/arm64/boot/Image")
assert len(priorD) == 54225408 and digest(priorD) == R6D
priorD2 = baseline.read("arch/arm64/boot/Image")
assert len(priorD2) == 54225408 and digest(priorD2) == R6D2
assert len(img) % 512 == 0 and len(img) > 40 * 1024**2
assert KERNEL != R6D2 and KERNEL in report.read("image.sha256").decode().split()
newpage = 1 + (len(img)+4095)//4096
assert (newpage+2)*4096 <= CAPACITY-64
assert KERNEL not in (R6D, R6C, STOCK) and digest(img) == KERNEL and img[56:60] == b'ARM\x64'
assert b"Linux version 6.1.162-android14-11-34343818-abS928BXXS6EZL1 " in img
versions = re.findall(rb"Linux version 6.1.162-[^\x00]{20,480}",img)
banner, = (b for b in versions if b"#1 SMP PREEMPT " in b)
assert digest(banner) == "f3eb7f4c21d32717ba64eaf061076b511b898639f8e2e4145b53665482116556" and banner.endswith(b"\n")
start = img.index(b"IKCFG_ST\x1f\x8b") + 8
config = gzip.decompress(img[start:img.index(b"IKCFG_ED", start)])
assert config == report.read("linked.config")
assert digest(config) == "e3ef3b73c8178b23159fb23c200ee4c0a2f44c8e7e61e2cff117de60216ae533"
cfg = dict(s.split("=", 1) for s in config.decode().splitlines() if s.startswith("CONFIG_"))
for option in ("SECURITY_SELINUX", "KDP", "RKP", "MODVERSIONS", "KDP_CRED", "KDP_NS", "ZSMALLOC_STAT", "LTO_CLANG_THIN", "TCP_CONG_BBR3", "NTSYNC", "GUNYAH", "SECURITY_DEFEX"):
    assert cfg["CONFIG_" + option] == "y", option
for option in ("KSU", "KSU_MANUAL_SU", "KPM", "KALLSYMS_ALL", "CFI_CLANG", "ARM64_PTR_AUTH_KERNEL",
               "STRICT_KERNEL_RWX", "STRICT_MODULE_RWX", "MODULE_SIG", "MODULE_SIG_PROTECT"):
    assert cfg.get("CONFIG_" + option) == "y", option
assert not any(re.search("KSU_DISABLE_MANAGER|KSU_DISABLE_POLICY|KSU_DEBUG|SELINUX_HIDE|SUSFS|ZEROMOUNT|SPOOF", k) and v in ("m","y") for k,v in cfg.items())
nv = json.loads(report.read("verification.json"))
assert nv["nova_build"] == 35204 and nv["manager_package"] == "com.sukisu.nova"
assert nv["nova_source"] == "0635e35c6e6348f3be3502b1cadc56dfa9684ba5" and nv["susfs"] is False
assert b"v3.0.1-0635e35c@ezl1-r6d3" in img and b"com.sukisu.nova\0" in img
assert nv["manager_certificate_sha256"] == "947ae944f3de4ed4c21a7e4f7953ecf351bfa2b36239da37a34111ad29993eef"
assert nv["manager_certificate_sha256"].encode() in img
sym = set(line.split()[-1] for line in linked.read("System.map").decode().splitlines() if line.strip())
assert not any(re.match(r"^(susfs_|ksu_(selinux_hide|avc_spoof|mount_hide|version_spoof|spoof_version|extension_cpu_spoof))",x) for x in sym)
assert {"ksu_ksud_init", "ksu_load_allow_list", "ksu_supercalls_init", "ksu_observer_init"} <= sym
assert {"ksu_extension_kpm_get", "ksu_extension_kpm_io", "ksu_extension_kpm_apply_forced"} <= sym
assert b"SukiSU version: 35204 [v3.0.1-0635e35c@ezl1-r6d3]" in report.read("components.log")
assert b"-- KPM is enabled" in report.read("components.log")
assert digest(report.read("Module.symvers")) == "3d72e850b8ab1eba9fad199bf600d92b2228b804ebf2b47293263ef0e9ecc92f"
assert b"e1200a7b89414a802acd24ac2a5993c31ff812b6" in report.read("kpm-source-tree.txt")
def lsm_layout(image, symbol_map, config):
    """Check linked security-module records in this exact arm64 Samsung ABI."""
    symbols = {p[2]: int(p[0], 16) for line in symbol_map.decode().splitlines() if len(p:=line.split()) >= 3}
    start = symbols["_text"]
    def addr(ptr):
        assert start <= ptr < start+len(image)
        return ptr-start
    table = addr(symbols["__start_lsm_info"])
    end = addr(symbols["__end_lsm_info"])
    assert end > table and (end-table) % 48 == 0
    assert "kdp_init" in symbols and "kdp_cred_init" in symbols and "init_sec" in symbols
    requested = {}
    providers = []
    for pos in range(table, end, 48):
        name_addr, order, flags, enabled, init, sizes = struct.unpack_from("<Qi4xQ3Q",image,pos)
        here = addr(name_addr)
        name = image[here:image.index(b"\0",here,here+64)].decode()
        assert name not in providers and init and order == (-1 if name=="capability" else 0)
        providers.append(name)
        if sizes:
            requested[name], = struct.unpack_from("<I", image, addr(sizes))
            if name == "selinux":
                assert sizes == symbols["selinux_blob_sizes"]
    names = config["CONFIG_LSM"].strip('"').split(",")
    assert set(requested) <= set(names)
    assert "lsm=" not in config.get("CONFIG_CMDLINE", "")
    offset = 0
    offsets = {}
    for name in names:
        if requested.get(name):
            offsets[name] = offset
            offset += requested[name]
    return {"registered":providers, "cred_bytes":requested, "default_offsets":offsets,
            "total_bytes":offset, "samsung_kdp_bytes":32}

def enforce_layout(candidate, previous, prior_cfg, fresh_cfg):
    assert candidate["registered"] == ["capability","selinux","safesetid","integrity"]
    assert candidate["cred_bytes"] == {"selinux":32}
    assert candidate["default_offsets"] == {"selinux":0}
    assert candidate["total_bytes"] == candidate["samsung_kdp_bytes"]
    assert candidate == previous, (candidate, previous)
    delta = {k for k in set(prior_cfg) | set(fresh_cfg) if prior_cfg.get(k) != fresh_cfg.get(k)}
    print("R6D2 to R6D3 config delta:", sorted(delta), flush=True)
    assert delta == {"CONFIG_KSU", "CONFIG_KSU_MANUAL_SU", "CONFIG_KPM"}, sorted(delta)
    print("R6D2 and R6D3 Samsung security layout is identical.", candidate, flush=True)

i = priorD2.index(b"IKCFG_ST\x1f\x8b")+8
prior_config = gzip.decompress(priorD2[i:priorD2.index(b"IKCFG_ED",i)])
assert digest(prior_config) == "5807e78651e53ddc6dec0fea352e5a5ccce50ffe48c24f7a0dbf347cb500af28"
prior_cfg = dict(s.split("=",1) for s in prior_config.decode().splitlines() if s.startswith("CONFIG_"))
candidate_layout = lsm_layout(img,linked.read("System.map"),cfg)
previous_layout = lsm_layout(priorD2, baseline.read("System.map"),prior_cfg)
enforce_layout(candidate_layout, previous_layout, prior_cfg, cfg)
abi = json.loads(report.read("EZL1-STOCK-ABI.json"))
assert abi["stock_abi_passed"] is True and abi["firmware"] == "S928BXXS6EZL1" and abi["csc"] == "EUX"
assert digest(report.read("Module.symvers")) == abi["linked_symvers_sha256"]
assert abi["partition_module_counts"] == dict(vendor_boot=411, vendor_dlkm=351, system_dlkm=120)
assert abi["stock_unique_imports"] == 5471 == abi["kernel_imports_checked"] + abi["unchanged_stock_module_imports_checked"]
assert all(not abi[k] for k in ("missing","changed","stock_provider_crc_unverified","stock_crc_conflicts","duplicate_kernel_stock_exports"))
mount = json.loads(report.read("R6C-MOUNT-CHECK.json"))
assert mount["original_vfsmount_used"] and mount["locks_and_namespace_checks_retained"] and mount["host_layout_checks_passed"] == 6
print("R6D3 kernel, Nova identity, boot layout, mount correction and ABI verified.",flush=True)

# Reuse the known working AK3 entry point, helpers, vendor/model and ROM metadata rules.
# All allowed sources are exact partition digests. The R6D2 value is derived from its verified parts.
base = ref.read("anykernel.sh").decode()
setup = base[:base.index("# GKI check")]
setup = (setup.replace("R6C MOUNT FIX TEST", "R6D3 BYH4 TEST - NOVA 35204 - KPM INTERFACE ONLY")
         .replace("do.check_boot_version=0", "do.check_boot_version=1")
         .replace("block=boot", "block=/dev/block/by-name/boot")
         .replace("is_slot_device=auto", "is_slot_device=0")
         .replace("patch_vbmeta_flag=auto", "patch_vbmeta_flag=0"))
guard = base[base.index("# BEGIN R10 TARGET GUARD"):base.index("# Accept the exact stock")]
installer = setup + guard + r'''
[ "$(r10_prop ro.boot.bootloader)" = S928BXXS4BYH4 ] &&
[ "$(r10_prop ro.bootloader)" = S928BXXS4BYH4 ] ||
    abort "Requires the verified S928BXXS4BYH4 bootloader."
[ "$(r10_prop ro.boot.vbmeta.device_state)" = unlocked ] &&
[ "$(r10_prop ro.boot.verifiedbootstate)" = orange ] ||
    abort "Device is locked or the recovery state is unknown."
[ -z "$(r10_prop ro.boot.slot_suffix)" ] || abort "Unexpected slot device."
[ "$fox_incremental" = S928BXXS6EZL1 ] &&
[ "$(r10_prop ro.build.version.incremental)" = "$fox_incremental" ] &&
[ "$(r10_prop ro.build.fingerprint)" = "$fox_fingerprint" ] ||
    abort "Requires matching EZL1 system information in OrangeFox."
[ "$fox_fingerprint" = "samsung/e3qxxx/e3q:14/UP1A.231005.007/S928BXXS6EZL1:user/release-keys" ] ||
    abort "The system fingerprint differs from the verified OrangeFox device."

r6d_hash() {
    local value
    value=$(sha256sum "$1") || return 1
    [ "${#value}" -ge 64 ] || return 1
    echo "${value%% *}"
}
r6d_page() {
    (set -o pipefail; dd if="$1" bs=4096 skip="$2" count=1 2>/dev/null | sha256sum | cut -d' ' -f1)
}
r6d_target() {
    [ "$BLOCK" = /dev/block/by-name/boot ] && [ -b "$BLOCK" ] &&
    [ "$(readlink -f "$BLOCK")" = "$real_boot" ] &&
    [ "$(blockdev --getsize64 "$BLOCK")" = 100663296 ] &&
    [ "$(blockdev --getro "$BLOCK")" = 0 ] ||
        abort "Wrong boot target, capacity or write status."
}
real_boot=$(readlink -f /dev/block/by-name/boot) || abort "No boot partition."
[ -n "$real_boot" ] || abort "Unresolved boot target."
r6d_target
source_sha=$(r6d_hash "$BLOCK") || abort "Cannot read boot."
case "$source_sha" in
    @STOCKBOOT@)
        source_name="EZL1 stock"
        source_kernel=@STOCK@
        source_header=@SH@
        avb_page=9314
        ;;
    @R6CBOOT@)
        source_name=R6C
        source_kernel=@R6C@
        source_header=@CH@
        avb_page=13049
        ;;
    @R6DBOOT@)
        source_name=R6D
        source_kernel=@R6D@
        source_header=@D1H@
        avb_page=13241
        ;;
    @R6D2BOOT@)
        source_name=R6D2
        source_kernel=@R6D2@
        source_header=@D2H@
        avb_page=13241
        ;;
    *) abort "Unknown boot partition. Expected an approved EZL1 stock, R6C, R6D or R6D2 image." ;;
esac
# END R10 TARGET GUARD
ui_print "Verified $source_name on SM-S928B / EZL1 EUX / BYH4."
ui_print "R6D3 test / Nova 35204 / built-in KPM interface only."
ui_print "No backup is made. Keep your working boot backup."
ui_print "No SELinux Hide or external KPM engine. Requires a boot backup."
expected=@KERNEL@
avb_sha=@AVBPAGE@
[ "$(r6d_hash "$AKHOME/Image")" = "$expected" ] || abort "R6D3 Image checksum mismatch."
[ "$(r6d_hash "$BIN/magiskboot")" = "@MAGISKBOOT@" ] || abort "Invalid repack tool."
[ ! -e "$AKHOME/boot-new.img" ] && [ ! -e "$BOOTIMG" ] &&
[ ! -e "$SPLITIMG" ] || abort "Restart recovery for a clean working directory."
CUSTOMDD=bs=1048576
split_boot
[ "$(r6d_hash "$BOOTIMG")" = "$source_sha" ] || abort "Source copy mismatch."
[ "$(r6d_page "$BOOTIMG" 0)" = "$source_header" ] &&
[ "$(r6d_page "$BOOTIMG" "$avb_page")" = "$avb_sha" ] ||
    abort "Unexpected boot v4 header or AVB metadata."
[ ! -e "$SPLITIMG/chromeos" ] && [ ! -s "$SPLITIMG/ramdisk.cpio" ] &&
[ ! -s "$SPLITIMG/kernel_dtb" ] && [ ! -s "$SPLITIMG/dtb" ] &&
[ "$(r6d_hash "$SPLITIMG/kernel")" = "$source_kernel" ] ||
    abort "Unexpected kernel or ramdisk layout."
[ "$(grep -c '^cmdline=' "$SPLITIMG/header")" = 1 ] &&
grep -qx 'cmdline=' "$SPLITIMG/header" || abort "The EZL1 cmdline must be empty."

stage="$AKHOME/boot-new.img"
ui_print "Preparing boot image in recovery storage."
cp -f "$AKHOME/Image" "$SPLITIMG/kernel" || abort "Cannot stage kernel."
(cd "$SPLITIMG" && PATCHVBMETAFLAG=false "$BIN/magiskboot" repack "$BOOTIMG" "$stage") ||
    abort "Boot image repack failed."
[ -f "$stage" ] && [ "$(wc -c < "$stage")" -eq 100663296 ] ||
    abort "Boot image is not the expected 96 MiB."
[ "$(r6d_page "$stage" 0)" = "@DH@" ] ||
    abort "Invalid staged kernel length, v4 header, ramdisk or command line."
payload_sha=$(set -o pipefail; dd if="$stage" bs=512 skip=8 count=@COUNT@ 2>/dev/null | sha256sum | cut -d' ' -f1) ||
    abort "Cannot read staged kernel."
[ "$payload_sha" = "$expected" ] || abort "Staged kernel mismatch."
[ "$(r6d_page "$stage" @MARKER@)" = "@SEPAGE@" ] &&
[ "$(r6d_page "$stage" @METADATA@)" = "$avb_sha" ] &&
[ "$(tail -c 64 "$stage" | sha256sum | cut -d' ' -f1)" = "@FOOTER@" ] ||
    abort "Invalid Samsung marker, AVB metadata or footer."
staged_sha=$(r6d_hash "$stage") || abort "Cannot verify staged image."
r6d_target
[ "$(r6d_hash "$BLOCK")" = "$source_sha" ] || abort "Source changed before write."
ui_print "All preflight checks passed. Writing only boot."
dd if="$stage" of="$BLOCK" bs=1048576 && sync ||
    abort "Write failed. Stay in recovery and restore the verified boot backup."
[ "$(r6d_hash "$BLOCK")" = "$staged_sha" ] ||
    abort "Readback failed. Stay in recovery and restore the verified boot backup."
ui_print "R6D3 boot write verified by SHA-256."
ui_print "$staged_sha"
'''
avb_digest = "095e11c5bf4ea7d328640d25f422a62a9301b6efba94b3bd8960ee0cef028def"
marker = b"SEANDROIDENFORCE".ljust(4096, b"\0")
def footer(page):
    return struct.pack(">4sIIQQQ28x", b"AVBf", 1, 0, page*4096, (page+1)*4096, 2112)

for key, value in dict(STOCKBOOT=BOOT_STOCK, R6CBOOT=BOOT_R6C, STOCK=STOCK, R6C=R6C,
                       R6DBOOT=BOOT_R6D, R6D=R6D, D1H=digest(header(len(priorD))),
                       R6D2BOOT=BOOT_R6D2, R6D2=R6D2, D2H=digest(header(len(priorD2))),
                       COUNT=str(len(img)//512), MARKER=str(newpage), METADATA=str(newpage+1),
                       SH=digest(header(38140416)), CH=digest(header(len(old))), DH=digest(header(len(img))),
                       KERNEL=KERNEL, AVBPAGE=avb_digest, SEPAGE=digest(marker), FOOTER=digest(footer(newpage)),
                       MAGISKBOOT=digest(ref.read("tools/magiskboot"))).items():
    assert installer.count("@"+key+"@") == 1
    installer = installer.replace("@"+key+"@", value)
assert installer.count("ak3-core.sh") == 1 and installer.count('of="$BLOCK"') == 1
assert all(s in installer for s in ("do.check_boot_version=1","do.modules=0","do.devicecheck=1","do.systemless=0","patch_vbmeta_flag=0"))
assert not re.search(r'(?m)^\s*(?:write_boot|flash_boot|flash_generic|reboot|setenforce)\b', installer)

# Use the actual AArch64 repacker under QEMU. Test only scratch files.
# Fixture metadata is synthetic, contains no device image and is not a signature.
test = ROOT/"test"
test.mkdir()
(test/"tools").mkdir()
for tool in ("busybox", "magiskboot", "ak3-core.sh"):
    item = test/"tools"/tool
    item.write_bytes(ref.read("tools/"+tool))
    item.chmod(0o755)
(test/"Image").write_bytes(img)
(test/"anykernel.sh").write_text(installer)
subprocess.run(["qemu-aarch64", "tools/busybox", "ash", "-n", "anykernel.sh"], cwd=test, check=True)
subprocess.run(["qemu-aarch64", "tools/busybox", "ash", "-n", "tools/ak3-core.sh"], cwd=test, check=True)
bb = subprocess.check_output(["qemu-aarch64", "tools/busybox", "--list"], cwd=test).decode().split()
assert {"ash","dd","sha256sum","grep","cut","wc","tail","blockdev","readlink","strings"} <= set(bb)
fingerprint = "samsung/e3qxxx/e3q:14/UP1A.231005.007/S928BXXS6EZL1:user/release-keys"
props = {"ro.product.model":"SM-S928B","ro.product.vendor.model":"SM-S928B","ro.product.device":"e3q",
         "ro.build.version.incremental":"S928BXXS6EZL1","orangefox.system.incremental":"S928BXXS6EZL1",
         "ro.build.fingerprint":fingerprint,"orangefox.system.fingerprint":fingerprint,"ro.boot.sales_code":"EUX",
         "ro.boot.bootloader":"S928BXXS4BYH4","ro.bootloader":"S928BXXS4BYH4",
         "ro.boot.vbmeta.device_state":"unlocked","ro.boot.verifiedbootstate":"orange"}

def getprop(overrides):
    cases = "".join(f'{k}) echo {shlex.quote(v)} ;;\n' for k,v in (props|overrides).items())
    return 'getprop() { case "$1" in\n'+cases+'esac; }\n'

def shell(script, ok=True, label="test"):
    p = subprocess.run(["busybox","ash","-c",script],cwd=test,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       text=True, timeout=100, env=dict(PATH="/usr/bin:/bin",HOME=str(test),LC_ALL="C"))
    if (p.returncode == 0) != ok:
        print(p.stdout,flush=True)
        raise RuntimeError(f"{label} exited with {p.returncode}")
    return p.stdout

# Run the shipping guard in isolation, substitute only the device I/O boundary.
checks = installer[installer.index("# BEGIN R10 TARGET GUARD"):installer.index("# END R10 TARGET GUARD")]
assert checks.count('[ -b "$BLOCK" ]') == 1
checks = checks.replace('[ -b "$BLOCK" ]','[ "$isblock" = 1 ]')
mock = r'''
abort() { echo "$*"; exit 1; }
ui_print() { :; }
readlink() { echo /fixture/boot; }
blockdev() { case "$1" in --getsize64) echo "$size" ;; --getro) echo "$ro" ;; *) return 1 ;; esac; }
sha256sum() { echo "$src  $1"; }
'''
tests = []
def gate(label, ok=False, change=None, src=BOOT_R6C, target="/dev/block/by-name/boot", size=CAPACITY, ro=0, node=1):
    values = f'BLOCK={target}; size={size}; ro={ro}; isblock={node}; src={src}\n'
    s = shell(mock + getprop(change or {}) + values + checks + '\necho "OK-$source_name-$source_kernel"\n',ok,label)
    if ok:
        assert {BOOT_R6C:"OK-R6C-"+R6C,BOOT_STOCK:"OK-EZL1 stock-"+STOCK,BOOT_R6D:"OK-R6D-"+R6D,BOOT_R6D2:"OK-R6D2-"+R6D2}[src] in s
    else:
        assert s.strip() and "OK-" not in s
    tests.append(label)

gate("accept R6C", True)
gate("accept expected R6D2 layout", True, src=BOOT_R6D2)
gate("reject one changed R6D2 digest digit",src=BOOT_R6D2[:-1]+"0")
gate("reject locked R6D2",src=BOOT_R6D2,change={"ro.boot.vbmeta.device_state":"locked"})
gate("reject R6D2 wrong model",src=BOOT_R6D2,change={"ro.product.model":"SM-S928U"})
gate("reject R6D2 wrong CSC",src=BOOT_R6D2,change={"ro.boot.sales_code":"BTU"})
gate("reject R6D2 wrong bootloader",src=BOOT_R6D2,change={"ro.bootloader":"S928BXXS6EZL1"})
gate("reject R6D2 wrong system",src=BOOT_R6D2,change={"orangefox.system.incremental":"S928BXXU6EZJB"})
gate("accept installed R6D",True,src=BOOT_R6D)
gate("reject one changed digest digit",src=BOOT_R6D[:-1]+"0")
gate("reject wrong R6D bootloader",src=BOOT_R6D,change={"ro.bootloader":"S928BXXS6EZL1"})
gate("reject R6D with locked state",src=BOOT_R6D,change={"ro.boot.vbmeta.device_state":"locked"})
gate("accept stock", True, {"ro.build.PDA":"S928BXXS6EZL1","ro.csc.sales_code":"EUX"},src=BOOT_STOCK)
for key,wrong in {"ro.product.model":"SM-S928U","ro.product.vendor.model":"SM-S928N","ro.product.device":"e1q",
                  "ro.build.PDA":"S928BXXU6EZJB","ro.csc.sales_code":"XSG","ro.boot.sales_code":"BTU",
                  "orangefox.system.incremental":"S928BXXU6EZJB","orangefox.system.fingerprint":"",
                  "ro.build.fingerprint":"unknown","ro.build.version.incremental":"S928BXXU6EZJB",
                  "ro.bootloader":"S928BXXS6EZL1","ro.boot.bootloader":"",
                  "ro.boot.vbmeta.device_state":"locked","ro.boot.verifiedbootstate":"green",
                  "ro.boot.slot_suffix":"_a"}.items():
    gate("reject "+key, change={key:wrong})
gate("reject unknown source",src="0"*64)
gate("reject wrong partition",target="/dev/block/by-name/recovery")
gate("reject read-only device", ro=1)
gate("reject non-block device", node=0)
gate("reject incorrect capacity",size=CAPACITY-1)
print(f"Passed {len(tests)} installer target checks",flush=True)

# The modified test copy is never packaged. Exercise AK3 split_boot, repack,
# pre-write checks and readback against regular files, never a device node.
mock_avb = struct.pack(">4sIIQQI", b"AVB0",1,0,0,1856,0).ljust(4096,b"\0")
def fixture(kernel, page, stock=False):
    data = header(len(kernel)) + kernel
    assert (len(data)+4095)//4096 == page
    page_data = b"SEANDROIDENFORCESignerVer02".ljust(4096,b"\0") if stock else marker
    return (data.ljust(page*4096,b"\0") + page_data + mock_avb).ljust(CAPACITY-64,b"\0") + footer(page)

def repack(name, data, pin, kernel, corrupt=False):
    for directory in ("split_img","boot-files"):
        if (test/directory).exists():
            shutil.rmtree(test/directory)
    for n in ("boot.img","boot-new.img"):
        (test/n).unlink(missing_ok=True)
    source = test/"fixture"
    source.write_bytes(data)
    # Model the raw partition with a uniquely named private regular file.
    # Host ash uses native applets. The MagiskBoot operations use the ARM tool.
    prefix = getprop({}) + r'''
OUTFD=1
AKHOME="$PWD"
BIN="$PWD/tools"
BOOTIMG="$PWD/boot.img"
SPLITIMG="$PWD/split_img"
BLOCK="$PWD/fixture"
blockdev() { case "$1" in --getsize64) wc -c < "$2" ;; --getro) echo 0 ;; *) return 1 ;; esac; }
magiskboot() { qemu-aarch64 "$BIN/magiskboot" "$@"; }
'''
    core = ref.read("tools/ak3-core.sh").decode()
    methods = core[core.index("ui_print() {"):core.index("# unpack_ramdisk (extract")]
    methods += core[core.index("extract_kernel_version() {"):core.index('KEY_RESULT=""')]
    methods += "\ndo_check_boot_version || exit 1\n"
    body = installer[installer.index("# BEGIN R10 TARGET GUARD"):]
    body = (body.replace("/dev/block/by-name/boot",'"$AKHOME/fixture"')
                .replace('[ -b "$BLOCK" ]','[ -f "$BLOCK" ]')
                .replace(pin,digest(data)).replace(avb_digest,digest(mock_avb))
                .replace('PATCHVBMETAFLAG=false "$BIN/magiskboot" repack','PATCHVBMETAFLAG=false magiskboot repack'))
    if pin == BOOT_STOCK:
        body = body.replace(STOCK, digest(kernel))
    if corrupt in {"late_source", "readback"}:
        at = ('[ "$(r6d_hash "$BLOCK")" = "$source_sha" ]' if corrupt == "late_source"
              else '[ "$(r6d_hash "$BLOCK")" = "$staged_sha" ]')
        assert body.count(at) == 1
        body = body.replace(at, 'printf X | dd of="$BLOCK" bs=1 count=1 conv=notrunc 2>/dev/null\n' + at)
    elif corrupt == "metadata":
        body = body.replace('[ -f "$stage" ]', 'printf X | dd of="$stage" bs=1 seek='+str((newpage+1)*4096)+' conv=notrunc 2>/dev/null\n[ -f "$stage" ]')
    elif corrupt == "source":
        body = body.replace('split_boot\n','printf X | dd of="$BLOCK" bs=1 seek=8192 conv=notrunc 2>/dev/null\nsplit_boot\n')
    elif corrupt:
        body = body.replace('[ -f "$stage" ]', 'printf X | dd of="$stage" bs=1 seek=8192 conv=notrunc 2>/dev/null\n[ -f "$stage" ]')
    assert '/dev/block/' not in body and 'of="$BLOCK"' in body
    output = shell(prefix+methods+body,not corrupt,name)
    print(output[-1500:],flush=True)
    assert "Kernel version: COMPATIBLE" in output
    if corrupt == "late_source":
        assert source.read_bytes() == b'X' + data[1:]
        assert "Source changed before write" in output and "Writing only boot" not in output
    elif corrupt == "readback":
        assert "Readback failed" in output and "boot write verified" not in output
        assert source.read_bytes()[:4096] == b'X' + header(len(img))[1:]
    elif corrupt == "metadata":
        assert source.read_bytes() == data and "Invalid Samsung marker" in output
    elif corrupt == "source":
        assert source.read_bytes() == data[:8192]+b'X'+data[8193:] and "Source copy mismatch" in output
    elif corrupt:
        assert source.read_bytes() == data and "Staged kernel mismatch" in output
    else:
        result = source.read_bytes()
        assert "R6D3 boot write verified" in output and len(result) == CAPACITY
        assert result[:4096] == header(len(img)) and result[4096:4096+len(img)] == img
        assert result[(newpage+1)*4096:(newpage+2)*4096] == mock_avb and result[-64:] == footer(newpage)
        assert not any(result[(newpage+2)*4096:-64])
    tests.append(name)

repack("R6D to R6D3 with original R6D payload",fixture(priorD,13240),BOOT_R6D,priorD)
repack("R6D concurrent source change refused",fixture(priorD,13240),BOOT_R6D,priorD,"source")
repack("R6D staged metadata damage refused",fixture(priorD,13240),BOOT_R6D,priorD,"metadata")
repack("R6C-shaped v4 image with real R6C payload",fixture(old,13048),BOOT_R6C,old)
repack("corrupted staged kernel refused before write",fixture(old,13048),BOOT_R6C,old,True)
stock_placeholder = old[:38140416]
repack("stock-sized v4 layout with synthetic payload",fixture(stock_placeholder,9313,True),BOOT_STOCK,stock_placeholder)
repack("R6D2 to R6D3 with the verified running kernel",fixture(priorD2,13240),BOOT_R6D2,priorD2)
repack("R6D2 concurrent change refused",fixture(priorD2,13240),BOOT_R6D2,priorD2,"source")
repack("R6D2 staged metadata damage refused",fixture(priorD2,13240),BOOT_R6D2,priorD2,"metadata")
repack("R6D2 staged kernel change refused",fixture(priorD2,13240),BOOT_R6D2,priorD2,True)
repack("R6D2 last-moment change refused before write",fixture(priorD2,13240),BOOT_R6D2,priorD2,"late_source")
repack("R6D2 readback mismatch reported as failure",fixture(priorD2,13240),BOOT_R6D2,priorD2,"readback")
assert len(tests) == 45 and len(set(tests)) == len(tests)
print("All offline repack and readback tests passed.",flush=True)

scope = """R10 R6D3 - SM-S928B / EZL1 / EUX / BYH4 - experimental
Only the boot partition is targeted. The installer refuses an unexpected source.
Nova 35204 includes its built-in KPM interface. No external runtime engine is included.
The Samsung security layout is preserved. No SELinux Hide, SUSFS or ZeroMount.
No bootloader, modules directory, HyperCool configuration or manager APK is written.
The R6D2 source digest is calculated for the expected OrangeFox repack layout.
The original EZL1 module interfaces and synthetic boot fixtures are checked in CI.
Physical boot, root access, installed modules and KPM operation remain untested.
This installer does not create a backup. Keep a verified backup of the working boot partition.
If write or readback fails, stay in recovery and restore the verified boot backup.
Do not install older EZJB add-ons or an external module bundle.
"""
meta = dict(revision="R10-R6D3",distribution="AnyKernel3 test",model="SM-S928B",
            target=abi["firmware"],csc="EUX",bootloader="S928BXXS4BYH4",
            kernel_build=51590558190, source_commit="d33dd9e5058b7ffaa47be9c1f706d8147063a0c4", platform_run=51477860603,
            proc_version_sha256=digest(banner), layout=candidate_layout,
            config_sha256=digest(config), kernel_release=abi["kernel_release"],
            kernel_bytes=len(img), kernel_sha256=digest(img), partition="boot",
            source_boot_sha256=dict(stock=BOOT_STOCK, R6C=BOOT_R6C, R6D=BOOT_R6D, R6D2=BOOT_R6D2),
            R6D2_source_hash_calculated=True, R6D2_source_hash_live_readback=False,
            nova_build=35204, nova_source=nv["nova_source"], nova_manager=nv["manager_package"],
            root_driver_compiled=True, root_access_tested=False, KPM_config=True, kpm_interface=True,
            external_kpm_engine_included=False, kpm_device_tested=False, selinux_hide=False,
            modules_included=False, stock_abi_passed=True, bootloader_update_included=False,
            device_boot_tested=False,tests=tests,install_test="synthetic files only")
updates = {"Image":img, "anykernel.sh":installer.encode(), "DIAGNOSTIC-SCOPE.txt":scope.encode(),
           "EZL1-STOCK-ABI.json":report.read("EZL1-STOCK-ABI.json"),
           "R6D3-TEST.json":(json.dumps(meta,indent=2)+"\n").encode()}
allowed = {"Image","anykernel.sh","DIAGNOSTIC-SCOPE.txt","EZL1-STOCK-ABI.json","R6C-DIAGNOSTIC.json",
           "LICENSE","banner",BINARY,"META-INF/com/google/android/updater-script",
           "tools/ak3-core.sh","tools/busybox","tools/magiskboot","tools/getevent",
           "tools/httools_static","tools/lptools_static","tools/fec","tools/magiskpolicy","tools/snapshotupdater_static"}
assert set(ref.namelist()) == allowed
out = ROOT/"output"
out.mkdir()
dest = out/FILE
with ZipFile(dest,"x") as archive:
    for name in sorted(allowed - {"R6C-DIAGNOSTIC.json"} | set(updates)):
        info = ZipInfo(name, date_time=(2026,12,24,13,0,0))
        info.create_system = 3
        info.external_attr = (ref.getinfo(name).external_attr if name in allowed else 0o100644 << 16)
        content = updates[name] if name in updates else ref.read(name)
        archive.writestr(info, content, compress_type=ZIP_DEFLATED, compresslevel=9)

with ZipFile(dest) as check:
    assert check.testzip() is None and len(check.infolist()) == len(allowed)
    for name in check.namelist():
        assert check.read(name) == (updates[name] if name in updates else ref.read(name))
    for name in (BINARY,"tools/busybox","tools/magiskboot","tools/ak3-core.sh"):
        assert check.getinfo(name).external_attr >> 16 == 0o100755
    assert check.read("anykernel.sh") == (test/"anykernel.sh").read_bytes()
    assert check.read("Image") == (test/"Image").read_bytes()
checksum = digest(dest.read_bytes())
(out/(FILE+".sha256")).write_text(checksum+"  "+FILE+"\n")
print(FILE,checksum,flush=True)
with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary:
    print("### R6D3 AnyKernel3 · EZL1 EUX · BYH4 · test only",file=summary)
    print("Use only the inner ZIP. Nova 35204 with in-tree KPM interface, no external engine, no SELinux Hide. Physical boot and root access untested.\n",file=summary)
    print(f"- `{FILE}`\n- SHA-256 `{checksum}`\n- 882 stock modules, 5471 imports checked in the kernel build",file=summary)
    print(f"- {len(tests)} installer checks passed including synthetic partition tests",file=summary)
