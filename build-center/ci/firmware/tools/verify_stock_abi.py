#!/usr/bin/env python3
"""Compare original EZL1 stock .ko import CRCs against the exact linked Image build.
This tool only reads module files. It never loads a kernel module.
"""
from pathlib import Path
import argparse, gzip, hashlib, json, lzma, re, struct, subprocess

TARGET = "S928BXXS6EZL1"
RELEASE = "6.1.162-android14-11-34343818-abS928BXXS6EZL1"
SHA_RE = re.compile(r"[0-9a-f]{64}")
SYMBOL = re.compile(r"[A-Za-z0-9_.$]+")
PARTITIONS = ("vendor_boot", "vendor_dlkm", "system_dlkm")
def require(ok, message):
    if not ok:
        raise ValueError(message)
def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
def str_at(data, offset):
    require(0 <= offset < len(data), "ELF string offset out of bounds")
    end = data.find(b"\0", offset)
    require(end >= 0, "ELF unterminated string")
    return data[offset:end].decode("ascii")
def module_data(path):
    if path.name.endswith(".ko"): return path.read_bytes()
    if path.name.endswith(".ko.gz"): return gzip.decompress(path.read_bytes())
    if path.name.endswith(".ko.xz"): return lzma.decompress(path.read_bytes())
    if path.name.endswith(".ko.zst"):
        return subprocess.check_output(["zstd", "-q", "-d", "-c", str(path)])
    raise ValueError("Unsupported module format: "+str(path))
def read_module(path):
    d=module_data(path)
    require(d[:6]==b"\x7fELF\x02\x01" and len(d)>=64,"Not little-endian ELF64: "+str(path))
    require(struct.unpack_from("<HH",d,16)==(1,183),"Not AArch64 ET_REL: "+str(path))
    off=struct.unpack_from("<Q",d,40)[0]
    es,n,shstr=struct.unpack_from("<HHH",d,58)
    require(es==64 and 0<shstr<n and off+es*n<=len(d),"Invalid section table: "+str(path))
    sec=[struct.unpack_from("<IIQQQQIIQQ",d,off+i*es) for i in range(n)]
    def payload(i):
        require(0<=i<n,"Section index")
        x=sec[i]
        require(x[1]!=8 and x[4]+x[5]<=len(d),"Section data out of range") # not SHT_NOBITS
        return d[x[4]:x[4]+x[5]]
    ns=payload(shstr)
    names=[str_at(ns,s[0]) for s in sec]
    require(".modinfo" in names and "__versions" in names and ".symtab" in names,
            "Missing module CRC/identity/symbol section: "+str(path))
    info=payload(names.index(".modinfo")).split(b"\0")
    ver=[v.decode("ascii") for v in info if v.startswith(b"vermagic=")]
    require(len(ver)==1 and " modversions " in ver[0]+" ","Stock module not using modversions: "+str(path))
    version=ver[0].split()[0].removeprefix("vermagic=")
    # Generic Android GKI modules may omit Samsung's build suffix. The exact
    # AP provenance and stock boot release are separately required.
    require(version==RELEASE or version=="6.1.162-android14-11",f"Unexpected vermagic {version} in {path}")
    crc_data=payload(names.index("__versions"))
    require(len(crc_data)>0 and len(crc_data)%64==0,"Invalid __versions size: "+str(path))
    imports={}
    for i in range(0,len(crc_data),64):
        crc=struct.unpack_from("<Q",crc_data,i)[0]
        field=crc_data[i+8:i+64]
        require(crc<=0xffffffff and b"\0" in field,"Invalid CRC entry")
        name=field.split(b"\0",1)[0].decode("ascii")
        require(bool(SYMBOL.fullmatch(name)) and name not in imports,"Bad or duplicate imported symbol")
        imports[name]=crc
    require("module_layout" in imports,"Missing module_layout CRC: "+str(path))
    idx=names.index(".symtab")
    table=payload(idx); strs=payload(sec[idx][6]); entsize=sec[idx][9]
    require(entsize==24 and len(table)%24==0,"Invalid ELF symbol table")
    syms={}
    for i in range(0,len(table),24):
        name_off,info,other,shndx,val,size=struct.unpack_from("<IBBHQQ",table,i)
        name=str_at(strs,name_off)
        if shndx and (name.startswith("__ksymtab_") or name.startswith("__crc_")):
            syms[name]=(shndx,val)
    exported={}
    for name in syms:
        if not name.startswith("__ksymtab_"):continue
        symbol=name[len("__ksymtab_"):]
        if not SYMBOL.fullmatch(symbol):continue
        c=syms.get("__crc_"+symbol); crc=None
        if c:
            ix,value=c
            if ix==0xfff1 and value<=0xffffffff:crc=value # SHN_ABS
            elif 0<ix<n and sec[ix][1]!=8:
                raw=payload(ix)
                if value+4<=len(raw):crc=struct.unpack_from("<I",raw,value)[0]
        exported[symbol]=crc
    return imports,exported,version

def read_symvers(path):
    kernel={}; other={}
    for row in path.read_text().splitlines():
        p=row.split()
        require(len(p)>=4 and re.fullmatch(r"0x[0-9a-fA-F]{8}",p[0]) is not None,"Invalid linked Module.symvers")
        dest=kernel if p[2]=="vmlinux" else other
        c=int(p[0],16);name=p[1]
        require(name not in dest or dest[name]==c,"Conflicting linked symbol "+name)
        dest[name]=c
    require(len(kernel)>=1000,"Insufficient linked kernel exports")
    return kernel,other

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--modules",required=True,type=Path)
    p.add_argument("--provenance",required=True,type=Path)
    p.add_argument("--symvers",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    evidence=json.loads(a.provenance.read_text())
    for k,v in {"model":"SM-S928B","firmware":TARGET,"csc":"EUX","stock_kernel_release":RELEASE}.items():
        require(evidence.get(k)==v,"Stock identity mismatch: "+k)
    require(evidence.get("ap_md5_verified") is True,"Original Odin AP MD5 verification required")
    require(bool(SHA_RE.fullmatch(evidence.get("firmware_archive_sha256",""))),"Full firmware archive SHA256 missing")
    require(bool(SHA_RE.fullmatch(evidence.get("stock_boot_sha256",""))),"Stock boot SHA256 missing")
    require(evidence.get("ap_filename","").startswith("AP_"+TARGET+"_"),"Wrong AP filename")
    part=evidence.get("partition_sha256",{})
    require(all(SHA_RE.fullmatch(part.get(x,"")) for x in PARTITIONS),"Original partition hashes missing")
    paths=list(sorted(a.modules.rglob("*")))
    files=[f for f in paths if f.is_file() and any(f.name.endswith(x) for x in (".ko",".ko.gz",".ko.xz",".ko.zst"))]
    require(all(not f.is_symlink() for f in paths),"Symlinks not allowed")
    expected=evidence.get("module_sha256",{})
    actual={f.relative_to(a.modules).as_posix():sha(f) for f in files}
    require(actual==expected and len(actual)>0,"Module inventory differs from measured stock provenance")
    counts={x:sum(n.startswith(x+"/") for n in actual) for x in PARTITIONS}
    require(counts["vendor_boot"]>=100 and counts["vendor_dlkm"]>=100 and counts["system_dlkm"]>=1,
            f"Missing or incomplete stock partitions: {counts}")
    require(sum(counts.values())==len(files),"Unexpected module partition; review stock manifest")
    kernel,other=read_symvers(a.symvers); providers={}; imports={}; conflicts=[]
    for f in files:
        i,e,v=read_module(f)
        for k,c in i.items():
            imports.setdefault(k,set()).add(c)
        for k,c in e.items():
            providers.setdefault(k,set()).add(c)
    missing=[];changed=[];provider_unknown=[];duplicates=[];kernel_checked=0;stock_checked=0
    for name,crcs in sorted(imports.items()):
        if len(crcs)!=1:
            conflicts.append({"symbol":name,"crcs":sorted(crcs)});continue
        crc=next(iter(crcs))
        if name in kernel:
            kernel_checked+=1
            if kernel[name]!=crc:changed.append({"symbol":name,"stock":f"0x{crc:08x}","linked":f"0x{kernel[name]:08x}"})
            if name in providers:duplicates.append(name)
        elif name in providers:
            candidates=providers[name]
            if candidates!={crc}:provider_unknown.append({"symbol":name,"stock_consumer":f"0x{crc:08x}","provider_values":[str(x) for x in candidates]})
            else:stock_checked+=1
        else:
            missing.append({"symbol":name,"stock":f"0x{crc:08x}","linked_module_only":name in other})
    passed=kernel_checked>=1000 and not (missing or changed or provider_unknown or duplicates or conflicts)
    receipt={"firmware":TARGET,"csc":"EUX","kernel_release":RELEASE,
             "stock_provenance_sha256":sha(a.provenance),"linked_symvers_sha256":sha(a.symvers),
             "stock_firmware_sha256":evidence["firmware_archive_sha256"],"partition_module_counts":counts,
             "stock_unique_imports":len(imports),"kernel_imports_checked":kernel_checked,"unchanged_stock_module_imports_checked":stock_checked,
             "missing":missing,"changed":changed,"stock_provider_crc_unverified":provider_unknown,
             "duplicate_kernel_stock_exports":duplicates,"stock_crc_conflicts":conflicts,
             "stock_abi_passed":passed,"device_boot_tested":False}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps({k:v if not isinstance(v,list) else len(v) for k,v in receipt.items()},indent=2))
    if not passed:raise SystemExit("Stock ABI gate blocked")
if __name__=="__main__":main()
