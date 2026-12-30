"""Upgrade a verified Guard6/BRENE77 module using the pinned BRENE 0.0.79 release."""
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from brene77.apply import MUTABLE, SUMS, check_sums, digest, json_bytes, make_sums, read_package

from .apply import BRENE_SHA256, NOTICE, integration_receipt, make_changes


def upgrade(baseline, brene77_archive, brene79_archive, output, plan, edition="EZL1"):
    baseline_hash = digest(baseline.read_bytes())
    with ZipFile(baseline) as archive:
        base, modes = read_package(archive)
    check_sums(base, "SHA256SUMS", SUMS)
    check_sums(base, "COMPAT-SHA256SUMS", SUMS | MUTABLE)
    manifest = json.loads(base["build-manifest.json"])
    nova = plan["sukisu_code"]
    if (
        manifest["sukisu_version"] != nova
        or manifest["brene_version"] != "0.0.77"
        or manifest["sukisu_pin"] != plan["sukisu_commit"]
        or manifest["susfs_version"] != "v2.4.0"
        or manifest["susfs_source_pin"] != plan["susfs_commit"]
        or manifest["firmware"] != plan["firmware"]
    ):
        raise ValueError("Guard6 input does not match the reviewed source pair")

    props = dict(line.split("=", 1) for line in base["module.prop"].decode().splitlines())
    changes = make_changes(base, nova, int(props["versionCode"]), plan["firmware"])
    receipt = integration_receipt(
        changes, brene77_archive.read_bytes(), brene79_archive.read_bytes(), baseline_hash
    )
    changes["BRENE79-INTEGRATION.json"] = json_bytes(receipt)
    manifest.update(
        schema=8,
        baseline=baseline_hash,
        previous_build_manifest_sha256=digest(base["build-manifest.json"]),
        revision=manifest["revision"].replace("brene77", "brene79"),
        brene_version="0.0.79",
        brene_upstream_archive_sha256=BRENE_SHA256,
        brene_integration=receipt,
        guard6_compatibility_notice=NOTICE,
        baseline_files_preserved_sha256={
            name: digest(raw) for name, raw in base.items()
            if name not in changes and name not in SUMS and name != "build-manifest.json"
        },
    )
    members = {**base, **changes, "build-manifest.json": json_bytes(manifest)}
    members["SHA256SUMS"] = make_sums(members, SUMS)
    members["COMPAT-SHA256SUMS"] = make_sums(members, SUMS | MUTABLE)
    modes["bin/zm-brene79"] = modes["bin/zm-brene77"]
    modes = {name: modes.get(name, 0o100644) for name in members}

    target = Path(output) / f"ZeroMount-Guard6.13-BRENE79-SUSFS2.4.0-SukiSUNova{nova}-{edition}-3D-arm64.zip"
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path, data in sorted(members.items()):
            info = ZipInfo(path, (2026, 12, 30, 0, 0, 0))
            info.create_system = 3
            info.external_attr = modes[path] << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(target) as archive:
        readback, permissions = read_package(archive)
        if readback != members or permissions != modes:
            raise ValueError("Guard6/BRENE79 ZIP readback mismatch")
        check_sums(readback, "SHA256SUMS", SUMS)
        check_sums(readback, "COMPAT-SHA256SUMS", SUMS | MUTABLE)
    return target
