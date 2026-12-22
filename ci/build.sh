#!/usr/bin/env bash
set -euo pipefail

workspace=$(cd -- "$(dirname -- "$0")/.." && pwd)
work="${RUNNER_TEMP:?}/ezl1"
profile="$workspace/profile"
build="$work/build"
artifact="$work/artifact"
release=6.1.162-android14-11-34343818-abS928BXXS6EZL1
config_hash=057cc550d5aa10a563514a6ca35ed32565276272e0ce6e4d1cc019db0b07bfeb

export PATH="$work/clang/bin:$work/kernel-tools/bin:$PATH"
export KBUILD_BUILD_USER=ci
export KBUILD_BUILD_HOST=ezl1-nova-manager-pac
export KBUILD_BUILD_VERSION=10
export KBUILD_BUILD_TIMESTAMP="$(git -C "$workspace" show -s --format=%cD HEAD)"

mkdir -p "$build" "$artifact"
install -m 0644 "$profile/kernel.config" "$build/.config"
install -m 0644 "$profile/abi_symbollist.raw" "$build/abi_symbollist.raw"
printf '%s  %s\n' "$config_hash" "$build/.config" | sha256sum --check

make_args=(-C "$work/common" O="$build" ARCH=arm64 LLVM=1 LLVM_IAS=1 KERNELRELEASE="$release")
make "${make_args[@]}" olddefconfig
cmp "$profile/kernel.config" "$build/.config"

for option in KSU KSU_MANUAL_SU ARM64_PTR_AUTH ARM64_PTR_AUTH_KERNEL MODVERSIONS MODULE_SIG \
    MODULE_SIG_PROTECT DM_VERITY RKP KDP KDP_CRED KDP_NS SECURITY_SELINUX SECCOMP SECCOMP_FILTER; do
    grep -Fx -- "CONFIG_$option=y" "$build/.config"
done
for option in KPM KSU_DISABLE_MANAGER KSU_DISABLE_POLICY; do
    grep -Fx -- "# CONFIG_$option is not set" "$build/.config"
done

make "${make_args[@]}" -j"$(nproc)" prepare
make "${make_args[@]}" -j"$(nproc)" Image modules
cmp "$profile/kernel.config" "$build/.config"

symvers_hash=$(LC_ALL=C sort "$build/Module.symvers" | sha256sum | cut -d' ' -f1)
if [[ "$symvers_hash" != "$(cat "$profile/reference-symvers.sha256")" ]]; then
    printf 'Module.symvers fingerprint differs from the verified EZL1 base: %s\n' "$symvers_hash" >&2
    exit 1
fi

python3 "$workspace/ci/verify.py" "$work" "$release" "$symvers_hash"
install -m 0644 "$build/arch/arm64/boot/Image" "$build/Module.symvers" "$artifact/"
install -m 0644 "$build/.config" "$artifact/kernel.config"
(cd "$artifact" && sha256sum Image Module.symvers kernel.config verification.json > SHA256SUMS)
cat "$artifact/SHA256SUMS"
