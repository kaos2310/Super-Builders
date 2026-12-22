#!/usr/bin/env python3
"""Isolated source compiler probe only; never used to package a kernel."""
from pathlib import Path
import re
import sys

reference, kconfig = map(Path, sys.argv[1:])
patch = reference.read_text()
section = patch.split("diff --git a/kernel/Kconfig b/kernel/Kconfig\n", 1)[1].split("\ndiff --git ", 1)[0]
lines = section.splitlines()
start = lines.index('+menu "KernelSU - SUSFS"')
end = lines.index('+endmenu', start)
menu = "\n".join(line[1:] for line in lines[start:end + 1] if line.startswith("+"))
# Patch context can retain a common help keyword; include its unchanged lines.
menu = "\n".join(line[1:] for line in lines[start:end + 1] if line.startswith(("+", " ")))
assert menu.count('menu "KernelSU - SUSFS"') == 1
assert set(re.findall(r"^config (\S+)", menu, re.M)) == {
    "KSU_SUSFS", "KSU_SUSFS_PRIORITY_UID_FILTER", "KSU_SUSFS_SUS_PATH",
    "KSU_SUSFS_SUS_MOUNT", "KSU_SUSFS_SUS_KSTAT", "KSU_SUSFS_SPOOF_UNAME",
    "KSU_SUSFS_ENABLE_LOG", "KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS",
    "KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG", "KSU_SUSFS_OPEN_REDIRECT",
    "KSU_SUSFS_SUS_MAP",
}
current = kconfig.read_text()
assert "config KSU_SUSFS" not in current
head, tail = current.rsplit("endmenu", 1)
kconfig.write_text(head + menu + "\n\nendmenu" + tail)
