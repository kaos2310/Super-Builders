#!/usr/bin/env python3
"""Compare a CI-built R10 symbol table to the pinned R9 EZL1 control.
This is a regression check, not independent stock vendor_dlkm validation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

PIN = "5ede5fe2b272caa5b105b054ee8c64486e994685725994b132b40ab9f9841691"
RELEASE = "6.1.162-android14-11-34343818-abS928BXXS6EZL1"

def parse(data):
    entries = {}
    for line in data.decode("ascii").splitlines():
        fields = line.split("\t")
        if len(fields) != 5 or not re.fullmatch(r"0x[0-9a-f]{8}", fields[0]):
            raise ValueError(f"invalid Module.symvers record: {line!r}")
        crc, name, provider, export, namespace = fields
        key = (provider, name)
        if key in entries:
            raise ValueError(f"duplicate export record: {key}")
        entries[key] = (crc, export, namespace)
    if not entries:
        raise ValueError("empty Module.symvers")
    return entries

def main():
    p = argparse.ArgumentParser()
    p.add_argument("reference_zip", type=Path)
    p.add_argument("candidate_symvers", type=Path)
    p.add_argument("report", type=Path)
    a = p.parse_args()
    with zipfile.ZipFile(a.reference_zip) as z:
        old = z.read("Module.symvers")
        identity = json.loads(z.read("verification.json"))
    digest = hashlib.sha256(b"\n".join(sorted(old.splitlines())) + b"\n").hexdigest()
    if digest != PIN or identity["module_symvers_fingerprint"] != PIN or identity["kernel_release"] != RELEASE:
        raise SystemExit("R9 reference identity mismatch")
    baseline = parse(old)
    candidate = parse(a.candidate_symvers.read_bytes())
    missing = [{"provider": k[0], "symbol": k[1]} for k in sorted(baseline.keys() - candidate.keys())]
    changed = [{"provider": k[0], "symbol": k[1], "reference": baseline[k], "candidate": candidate[k]}
               for k in sorted(baseline.keys() & candidate.keys()) if baseline[k] != candidate[k]]
    report = {"reference_run": 51178787654, "reference_artifact": 17600142482,
              "reference_fingerprint": digest, "reference_records": len(baseline),
              "candidate_records": len(candidate), "new_records": len(candidate.keys() - baseline.keys()),
              "missing": missing, "changed": changed, "r9_regression_passed": not missing and not changed,
              "stock_dlkm_independently_verified": False}
    a.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: len(v) if k in ("missing","changed") else v for k,v in report.items()}, indent=2))
    return int(bool(missing or changed))

if __name__ == "__main__":
    sys.exit(main())
