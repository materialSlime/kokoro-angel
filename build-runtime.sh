#!/usr/bin/env bash
# Written by Codex for Kokoro Desktop.
set -euo pipefail
prefix=${1:-"$HOME/.local/share/kokoro-reader"}
revision=73ed5710cb37ca0384bc4bfdd7138d13605c9a88
model_revision=b7958cdedd0efa56e8756895e739fbe2852f635d
checksum=e8242a1321e580599c26981692adf088ebfdc4c7b7555959b13f4d6667d0d206
build_backend=${KOKORO_BUILD_BACKEND:-vulkan}
case "$build_backend" in
  vulkan) vulkan=ON ;;
  cpu) vulkan=OFF ;;
  *) printf 'KOKORO_BUILD_BACKEND must be vulkan or cpu.\n' >&2; exit 1 ;;
esac

missing=()
commands=(git cmake c++ curl sha256sum)
if [[ "$build_backend" == vulkan ]]; then commands+=(glslc glslangValidator); fi
for command in "${commands[@]}"; do
  command -v "$command" >/dev/null 2>&1 || missing+=("$command")
done
if ((${#missing[@]})); then
  printf 'Missing build tools: %s\n' "${missing[*]}" >&2
  printf '%s\n' 'Install a C++ compiler, CMake, Git and curl. A Vulkan build also needs Vulkan headers, glslc, glslang and SPIR-V headers.' >&2
  if command -v apt-get >/dev/null 2>&1; then
    printf '%s\n' 'On Debian or Ubuntu: sudo apt install build-essential cmake git curl libvulkan-dev glslc glslang-dev spirv-headers' >&2
  elif command -v pacman >/dev/null 2>&1; then
    printf '%s\n' 'On Arch Linux: sudo pacman -S base-devel cmake git curl vulkan-headers shaderc glslang spirv-headers' >&2
  elif command -v dnf >/dev/null 2>&1; then
    printf '%s\n' 'On Fedora: sudo dnf install gcc-c++ cmake git curl vulkan-headers shaderc glslang-devel spirv-headers' >&2
  fi
  exit 1
fi
mkdir -p "$prefix"
prefix=$(realpath "$prefix")
work=$(mktemp -d "$prefix/.build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
git init -q "$work/source"
git -C "$work/source" fetch --depth=1 https://github.com/tterrasson/kokopop.git "$revision"
git -C "$work/source" checkout -q --detach FETCH_HEAD
git -C "$work/source" submodule update --init --recursive
cmake -S "$work/source" -B "$work/build" -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_SHARED_LIBS=ON -DKOKOPOP_ENABLE_VULKAN="$vulkan" -DCMAKE_INSTALL_LIBDIR=lib
cmake --build "$work/build" --parallel "${KOKORO_JOBS:-4}"
cmake --install "$work/build" --prefix "$work/runtime"
test -f "$work/runtime/lib/libkokopop.so"
test -d "$work/runtime/share/kokopop/espeak-ng-data"
curl -fL --retry 3 "https://huggingface.co/tterrasson/Kokoro-GGUF/resolve/$model_revision/kokoro-v1_0.gguf" -o "$work/kokoro.gguf"
printf '%s  %s\n' "$checksum" "$work/kokoro.gguf" | sha256sum -c -
if [[ -e "$prefix/runtime" || -e "$prefix/kokoro.gguf" ]]; then
  echo "Choose an empty prefix to preserve your installed runtime." >&2
  exit 1
fi
mv "$work/runtime" "$prefix/runtime"
mv "$work/kokoro.gguf" "$prefix/kokoro.gguf"
