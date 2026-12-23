#!/usr/bin/env python3
"""Fail-closed AnyKernel3 packaging from the reviewed linked and KPM Images."""
from pathlib import Path
import argparse, gzip, hashlib, json, shutil, zipfile
PIN="e1e9dce98430c5c6f231f7094a8c7f4ecaf50948"
FIRMWARE="S928BXXS6EZL1"
RELEASE="6.1.162-android14-11-34343818-abS928BXXS6EZL1"
NOVA="0635e35c6e6348f3be3502b1cadc56dfa9684ba5"
SUSFS="a660a45bb3c41394d62a91b505e003f0ee6c59f5"
ENGINE="6816e5ad0bbcdec7e4b77c72a63281cfc0cf0678"
def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def load(p):return json.loads(p.read_text())
def template_check(template,manifest,script):
    expected=load(manifest)
    for name,value in expected.items():
        p=template/name
        require(p.is_file() and not p.is_symlink() and sha(p)==value, "AnyKernel3 tool hash differs: "+name)
    content=script.read_text()
    for x in ('do.devicecheck=1','device.name1=e3q','device.name2=e3qxeea',
              '[ "$s928b_pda" = "S928BXXS6EZL1" ]','[ "$s928b_csc" = "EUX" ]',
              "SM-S928B|SM-S928B/DS)",'[ "$s928b_bl" = "S928BXXS6EZL1" ]','[ "$s928b_bl" = "S928BXXS4BYH4" ]',
              'b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668','blockdev --getsize64','sha256sum "$r10_boot"',
              'orangefox.system.incremental','orangefox.system.fingerprint','ro.boot.sales_code','ro.boot.bootloader','block=boot','do.modules=0','do.systemless=0'):
        require(x in content,"Installer safety invariant missing: "+x)
    require(content.index('# BEGIN R10 TARGET GUARD') < content.index('[ "$s928b_csc" = "EUX" ]') < content.index('[ "$s928b_bl" = "S928BXXS6EZL1" ]') < content.index('# END R10 TARGET GUARD') < content.index("\nsplit_boot\n"),"Flash guard ordering")
    require("S928BXXU6EZJB" not in content and "/data/adb/" not in content,"Wrong firmware or persistent module mutation")
    require('patch_cmdline ' not in content,"R4 must not append legacy boot cmdline overrides")
    require(content.index('\nsplit_boot\n') < content.index('# BEGIN R4 STOCK CMDLINE POLICY') < content.index('# END R4 STOCK CMDLINE POLICY') < content.index('\n    flash_boot\n'),"R4 cmdline policy must precede boot write")
    require('b63d37ebc77b0e25c9b670966fa59fbbf8f582ced89c43da1338cbec9f27b40d' in content,"Audited failed R3 baseline missing")
    return expected
def image_config(path):
    b=path.read_bytes()
    require(b[56:60]==b"ARM\x64","Not an ARM64 Image")
    require(b.count(b"IKCFG_ST")==1,"Embedded configuration missing/duplicated")
    a=b.index(b"IKCFG_ST")+8;end=b.index(b"IKCFG_ED",a)
    cfg=gzip.decompress(b[a:end]).decode()
    for opt in ("KPM","KSU","KSU_SUSFS","KSU_SUSFS_UID_GATED_HIDING",
                "KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS","KSU_SUSFS_OPEN_REDIRECT",
                "KSU_SUSFS_SUS_KSTAT_REDIRECT","KSU_SUSFS_UNICODE_FILTER",
                "KSU_SUSFS_HIDDEN_NAME","ZEROMOUNT","KDP","KDP_CRED","KDP_NS",
                "RKP","KASAN","KASAN_HW_TAGS","ARM64_PTR_AUTH","ARM64_PTR_AUTH_KERNEL","SECURITY_SELINUX","MODVERSIONS"):
        require("CONFIG_"+opt+"=y" in cfg.splitlines(),"Final Image config lacks "+opt)
    require(RELEASE.encode() in b,"Exact kernel release not embedded")
    return cfg
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--template",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--script",type=Path,required=True)
    p.add_argument("--template-only",action="store_true")
    p.add_argument("--audit-only",action="store_true",help="Verify existing artifacts; never write a flash ZIP")
    p.add_argument("--original",type=Path);p.add_argument("--patched",type=Path)
    p.add_argument("--kpm",type=Path);p.add_argument("--r9",type=Path)
    p.add_argument("--stock",type=Path);p.add_argument("--symvers",type=Path)
    p.add_argument("--review",type=Path);p.add_argument("--output",type=Path)
    a=p.parse_args()
    expected=template_check(a.template,a.manifest,a.script)
    if a.template_only:
        print("PASS: prior AnyKernel3 binary/tool hashes and strict EZL1 boot-only installer guard")
        return
    require(all((a.original,a.patched,a.kpm,a.r9,a.stock,a.symvers,a.review)) and (a.audit_only or a.output),
            "No package: original Image, audited KPM, independent stock ABI and reviewed source parity required")
    k,r,s,v=map(load,(a.kpm,a.r9,a.stock,a.review))
    original_hash=sha(a.original);patched_hash=sha(a.patched)
    require(k.get("linked_input_run_id") and k.get("linked_input_artifact_id"),"KPM receipt lacks exact linked input provenance")
    require(k.get("normalized_recovery_matches_original") is True
            and k.get("native_unpatch_is_byte_exact") is True
            and k.get("recovered_sha256")==original_hash,"KPM exact recovery failed")
    require(k.get("engine",{}).get("pac_preservation_source_patch_sha256")=="485a45f76a2b5636946a42ed37be4410702bb174ec7369eca531a2cda39ca9ba",
            "KPM original-instruction preservation source proof missing")
    require(k.get("map_anchor_original_bytes_preserved") is True and k.get("prior_pac_instructions_preserved")==20,
            "KPM original map or prior PAC bytes were not preserved")
    start=k.get("map_anchor_offset");size=k.get("map_anchor_size");section=k.get("map_section_size")
    require(isinstance(start,int) and start>=0 and start%16==0 and size==0x1000
            and isinstance(section,int) and 0<section<=size and start+size<=a.original.stat().st_size,
            "Invalid KPM map region or section size")
    with a.original.open("rb") as f,a.patched.open("rb") as g:
        f.seek(start);g.seek(start)
        require(f.read(size)==g.read(size),"KPM map anchor bytes differ from linked Image")
    require(k.get("original_sha256")==original_hash and k.get("patched_sha256")==patched_hash,"Image hash mismatch")
    require(k.get("engine",{}).get("sukisu_pin")==NOVA and k.get("engine",{}).get("kernelpatch_pin")==ENGINE,"KPM ABI source pair mismatch")
    require(k.get("engine",{}).get("secret_handling_sha256")=="9d1beb752fc002af35a4cb50dcb8f1e7d06427160730dcaa4ce35a7752aab6ae","KPM secret-handling proof missing")
    require(r.get("r9_regression_passed") is True and r.get("missing")==[] and r.get("changed")==[],"R9 ABI regression or malformed receipt")
    require(s.get("stock_abi_passed") is True and s.get("firmware")==FIRMWARE and s.get("csc")=="EUX","Original Stock ABI not passed")
    require(s.get("linked_symvers_sha256")==sha(a.symvers),"Stock audit is not for this exact linked build")
    require(v.get("firmware")==FIRMWARE and v.get("nova_pin")==NOVA and v.get("susfs_pin")==SUSFS,"Reviewed source identity mismatch")
    require(v.get("image_sha256")==patched_hash and v.get("kpm_audit_sha256")==sha(a.kpm)
            and v.get("stock_audit_sha256")==sha(a.stock),"Review does not bind all current artifacts")
    legacy_ready=(v.get("zeromount_legacy_abi_validated") is True and bool(v.get("zeromount_validation_evidence")))
    require(k.get("native_pac_nop_changes")==[] and v.get("pac_changes",[])==[],
            "Permanent PAC transformations refused")
    require(image_config(a.original)==image_config(a.patched),"KPM changed embedded configuration")
    require(original_hash!=patched_hash,"No KPM transformation")
    if a.audit_only:
        print(json.dumps({"target":FIRMWARE,"csc":"EUX","stock_abi_passed":True,"r9_regression_passed":True,"kpm_static_review_passed":True,"image_config_equal":True,"installer_template_validated":True,"image_sha256":patched_hash,"zeromount_legacy_abi_validated":legacy_ready,"full_release_ready":legacy_ready,"device_boot_tested":False,"zip_created":False},indent=2))
        return
    require(legacy_ready,"Legacy ZeroMount/compat and task_mmu parity still unverified")
    a.output.parent.mkdir(parents=True,exist_ok=True)
    stage=a.output.parent/"anykernel-stage"
    require(not stage.exists(),"Stale packaging staging directory")
    stage.mkdir()
    for path in expected:
        dst=stage/path;dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(a.template/path,dst)
    shutil.copy2(a.script,stage/"anykernel.sh")
    shutil.copy2(a.patched,stage/"Image")
    for src,name in ((a.kpm,"R10-KPM-IMAGE-AUDIT.json"),(a.r9,"R9-ABI-REGRESSION.json"),
                     (a.stock,"EZL1-STOCK-ABI.json"),(a.review,"R10-REVIEW.json")):
        shutil.copy2(src,stage/name)
    receipt={"model":"SM-S928B","firmware":FIRMWARE,"csc":"EUX","kernel_release":RELEASE,
             "nova_pin":NOVA,"nova_build":35204,"susfs_pin":SUSFS,"susfs_version":"2.4.0",
             "kpm_engine_pin":ENGINE,"kpm_pac_source_patch_sha256":k["engine"]["pac_preservation_source_patch_sha256"],"anykernel3_pin":PIN,"image_sha256":patched_hash,
             "stock_abi_passed":True,"r9_regression_passed":True,"kpm_static_review_passed":True,
             "runtime_symbol_switch_supported":False,"device_boot_tested":False,
             "installer_boot_only":True,"module_settings_changed_by_installer":False,
             "accepted_bootloaders":[FIRMWARE,"S928BXXS4BYH4"],"orangefox_rom_identity_fallback":True,"byh4_source_boot_sha256":"b5da028694bb5dfa44280a2cbcd0f52bd9615938db1c5a4cc2c2a0e2fc29f668","byh4_repack_preflight_passed":True,"byh4_physical_boot_tested":False}
    (stage/"FIRMWARE-TARGET.json").write_text(json.dumps(receipt,indent=2)+"\n")
    with zipfile.ZipFile(a.output,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for path in sorted(stage.rglob("*")):
            if path.is_file():z.write(path,path.relative_to(stage).as_posix())
    with zipfile.ZipFile(a.output) as z:
        require(z.testzip() is None,"ZIP CRC check failed")
        require(hashlib.sha256(z.read("Image")).hexdigest()==patched_hash,"ZIP Image mismatch")
        require(set(z.namelist())=={x.relative_to(stage).as_posix() for x in stage.rglob("*") if x.is_file()},"ZIP contents differ")
    (a.output.parent/(a.output.name+".sha256")).write_text(sha(a.output)+"  "+a.output.name+"\n")
    print("AnyKernel3 ZIP created after all explicit release gates; physical boot not tested")
if __name__=="__main__":main()
