#!/usr/bin/env bash
set -euo pipefail

workspace=$(cd -- "$(dirname -- "$0")/.." && pwd)
work="${RUNNER_TEMP:?}/ezl1"
profile="$workspace/profile"
samsung=a0b4d20cf92723c7746d3b2fbcd2b042efd20612
clang_pin=382db94fa9597402b69e252c36bf9902cc283b82
kernel_tools=e905be252a53d20c52bd9e59df3ff8fdd46b9eab

mkdir -p "$work"
git init -q "$work/samsung"
git -C "$work/samsung" remote add origin https://github.com/bushman74/SM-S928B-Kernel.git
git -C "$work/samsung" sparse-checkout set kernel_platform/common
git -C "$work/samsung" fetch --filter=blob:none --depth=1 origin "$samsung"
git -C "$work/samsung" checkout -q --detach FETCH_HEAD
test "$(git -C "$work/samsung" rev-parse HEAD)" = "$samsung"
mv -- "$work/samsung/kernel_platform/common" "$work/common"

git -C "$work/common" apply --check "$profile/samsung-ezl1.patch"
git -C "$work/common" apply "$profile/samsung-ezl1.patch"
install -m 0644 "$profile/ksu_boot_rc.h" "$work/common/include/linux/ksu_boot_rc.h"
install -m 0644 "$profile/samsung-ezl1-gki-certificates.pem" "$work/common/certs/samsung-ezl1-gki-certificates.pem"
cp -a -- "$profile/nova" "$work/nova"
ln -s ../../uapi "$work/nova/kernel/include/uapi"
ln -s ../../nova/kernel "$work/common/drivers/kernelsu"

fetch_tools() {
    local url=$1
    local destination=$2
    mkdir -p "$destination"
    curl --fail --silent --show-error --location --retry 4 --retry-all-errors \
        --connect-timeout 20 --max-time 600 "$url" | tar -xz -C "$destination"
}

fetch_tools "https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+archive/$clang_pin/clang-r487747c.tar.gz" "$work/clang"
fetch_tools "https://android.googlesource.com/kernel/prebuilts/build-tools/+archive/$kernel_tools/linux-x86.tar.gz" "$work/kernel-tools"
"$work/clang/bin/clang" --version
test "$("$work/kernel-tools/bin/pahole" --version)" = v1.23
