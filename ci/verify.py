from pathlib import Path
import gzip
import hashlib
import json
import re
import subprocess
import sys


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


work = Path(sys.argv[1])
release, symvers_hash = sys.argv[2:]
build = work / "build"
image = (build / "arch/arm64/boot/Image").read_bytes()
manager_cert = "947ae944f3de4ed4c21a7e4f7953ecf351bfa2b36239da37a34111ad29993eef"
module_cert = "3731f9b9d9c38d36bbd549b3e23bb88a9f82e5ff35c9835c79be31b0b87d6442"
nova_pin = "0635e35c6e6348f3be3502b1cadc56dfa9684ba5"
nova_banner = b"v3.0.1-0635e35c@ezl1-root-r9"

require(image[56:60] == b"ARM\x64", "Wrong image architecture")
require(b"Linux version " + release.encode() + b" " in image, "Wrong kernel release")
require(nova_banner in image, "Missing pinned Nova version")
require(b"com.sukisu.nova\0" in image and manager_cert.encode() in image,
        "Missing Nova manager package or signing certificate binding")
config_start = image.index(b"IKCFG_ST") + len(b"IKCFG_ST")
config_end = image.index(b"IKCFG_ED", config_start)
require(gzip.decompress(image[config_start:config_end]) == (build / ".config").read_bytes(),
        "Image configuration differs from the checked configuration")

symbols = subprocess.check_output(
    ["llvm-nm", "--defined-only", build / "vmlinux"], text=True
)
symbol_names = {line.split()[-1] for line in symbols.splitlines() if line.strip()}
required = {"ksu_handle_setresuid", "ksu_load_allow_list", "ksu_supercalls_init",
            "ksu_observer_init", "ksu_ksud_init"}
require(required <= symbol_names, f"Missing Nova symbols: {required - symbol_names}")
blocked = re.compile(r"^(susfs_|ksu_(selinux_hide|avc_spoof|mount_hide|version_spoof|spoof_version|extension_cpu_spoof)|kpm_load_)")
require(not any(blocked.match(name) for name in symbol_names), "Unexpected linked kernel extension")

pac_code = subprocess.check_output(
    ["llvm-objdump", "--mattr=+pauth",
     "--disassemble-symbols=do_execveat_common,schedule,kernel_init", build / "vmlinux"],
    text=True,
)
pac_sign = re.search(r"\b(?:paciasp|pacibsp)\b", pac_code)
pac_verify = re.search(r"\b(?:autiasp|autibsp|retaa|retab)\b", pac_code)
require(pac_sign and pac_verify, "Expected pointer signing and authentication instructions")

certificate_list = (build / "certs/x509_certificate_list").read_bytes()
pem = (work / "common/certs/samsung-ezl1-gki-certificates.pem").read_bytes()
certificates = re.findall(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem, re.S)
for certificate in certificates:
    der = subprocess.check_output(["openssl", "x509", "-outform", "DER"], input=certificate + b"\n")
    if hashlib.sha256(der).hexdigest() == module_cert:
        require(der in certificate_list and der in image, "Missing Samsung public module signing certificate")
        break
else:
    raise SystemExit("Samsung public module signing certificate missing from source profile")

result = {
    "model": "SM-S928B",
    "firmware": "S928BXXS6EZL1",
    "csc": "EUX",
    "kernel_release": release,
    "samsung_source_release": "S928BXXS6EZK1",
    "samsung_source_baseline": "a0b4d20cf92723c7746d3b2fbcd2b042efd20612",
    "nova_build": 35204,
    "nova_source": nova_pin,
    "manager_package": "com.sukisu.nova",
    "manager_certificate_sha256": manager_cert,
    "pointer_authentication_instructions": [pac_sign.group(), pac_verify.group()],
    "samsung_module_certificate_sha256": module_cert,
    "module_symvers_fingerprint": symvers_hash,
    "susfs": False,
    "device_boot_tested": False,
}
(work / "artifact/verification.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
