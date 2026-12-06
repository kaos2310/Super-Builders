"""Upgrade the runner's verified Guard6 module using the pinned BRENE release."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .apply import (
    BRENE_SHA256, MUTABLE, SUMS, check_sums, digest, integration_receipt,
    json_bytes, make_changes, make_sums, read_package,
)


def upgrade(baseline, upstream_path, output, plan, kernel_target):
    upstream = upstream_path.read_bytes()
    if digest(upstream) != BRENE_SHA256:
        raise ValueError("Official BRENE 0.0.77 archive hash mismatch")

    baseline_hash = digest(baseline.read_bytes())
    with ZipFile(baseline) as archive:
        base, modes = read_package(archive)
    check_sums(base, "SHA256SUMS", SUMS)
    check_sums(base, "COMPAT-SHA256SUMS", SUMS | MUTABLE)
    manifest = json.loads(base["build-manifest.json"])
    nova = plan["sukisu_code"]
    if (
        manifest["sukisu_version"] != nova
        or manifest["brene_version"] != "0.0.76"
        or manifest["sukisu_pin"] != plan["sukisu_commit"]
        or manifest["susfs_source_pin"] != plan["susfs_commit"]
    ):
        raise ValueError("Guard6 input does not match the reviewed source pair")

    props = dict(line.split("=", 1) for line in base["module.prop"].decode().splitlines())
    changes = make_changes(base, nova, int(props["versionCode"]))
    receipt = integration_receipt(base, changes, upstream, baseline_hash)
    changes["BRENE77-INTEGRATION.json"] = json_bytes(receipt)
    manifest.update(
        schema=7,
        baseline=baseline_hash,
        previous_build_manifest_sha256=digest(base["build-manifest.json"]),
        revision=manifest["revision"].replace("brene76", "brene77"),
        brene_version="0.0.77",
        brene_upstream_archive_sha256=BRENE_SHA256,
        brene_integration=receipt,
        kernel_target=kernel_target,
        baseline_files_preserved_sha256={
            name: digest(raw) for name, raw in base.items()
            if name not in changes and name not in SUMS and name != "build-manifest.json"
        },
    )
    members = {**base, **changes, "build-manifest.json": json_bytes(manifest)}
    members["SHA256SUMS"] = make_sums(members, SUMS)
    members["COMPAT-SHA256SUMS"] = make_sums(members, SUMS | MUTABLE)
    modes["bin/zm-brene77"] = modes["bin/zm-brene76"]
    modes = {name: modes.get(name, 0o100644) for name in members}

    name = f"ZeroMount-Guard6.13-BRENE77-SUSFS2.4.0-SukiSUNova{nova}-EZJB-3D-arm64.zip"
    target = Path(output) / name
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path, data in sorted(members.items()):
            info = ZipInfo(path, (2026, 12, 6, 0, 0, 0))
            info.create_system = 3
            info.external_attr = modes[path] << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(target) as archive:
        readback, permissions = read_package(archive)
        if readback != members or permissions != modes:
            raise ValueError("Guard6/BRENE77 ZIP readback mismatch")
        check_sums(readback, "SHA256SUMS", SUMS)
        check_sums(readback, "COMPAT-SHA256SUMS", SUMS | MUTABLE)
    return target
