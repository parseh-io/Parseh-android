#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

if [[ $# != 1 ]]; then
    echo "Usage: tools/wheels/build.sh OUTPUT_DIRECTORY" >&2
    exit 2
fi
: "${ANDROID_HOME:?Set ANDROID_HOME to an SDK with NDK 27.3.13750724 installed}"
if [[ ! -x "$ANDROID_HOME/ndk/27.3.13750724/toolchains/llvm/prebuilt/linux-x86_64/bin/clang" ]]; then
    echo "Install the Android NDK with sdkmanager 'ndk;27.3.13750724'." >&2
    exit 1
fi

recipes="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$1"
output="$(cd "$1" && pwd)"
work="$(mktemp -d "$(dirname "$output")/wheel-build.XXXXXXXX")"
echo "Android wheel build workspace: $work"
chaquopy="$work/chaquopy"
git clone --quiet --depth 1 --branch 17.2.0 https://github.com/chaquo/chaquopy.git "$chaquopy"
test "$(git -C "$chaquopy" rev-parse HEAD)" = "1f63c93d8beaf7062fbe51888ab9235475df3bb8"
git -C "$chaquopy" apply "$recipes/chaquopy.patch"
builder="$chaquopy/server/pypi"
cp -R "$recipes/recipes/." "$builder/packages/"

python3.12 -m venv "$work/venv"
export PATH="$work/venv/bin:$PATH"
python -m pip install -r "$builder/requirements.txt" patchelf==0.17.2.4 ninja==1.13.0
export RUSTUP_TOOLCHAIN=1.88.0
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal
python "$recipes/fetch.py" "$work"

# Cross-compile the runtime wheel first, then compile spacy-pkuseg against those exact headers.
mapfile -t packages < "$recipes/build-order.txt"
cd "$builder"
for package in "${packages[@]}"; do
    for abi in arm64-v8a x86_64; do
        ./build-wheel.py --python 3.12 --abi "$abi" "$package"
    done
done
for package in "${packages[@]}"; do
    if [[ "$package" == chaquopy-openblas ]]; then
        # NumPy's pinned recipe uses 0.2.20 headers. Ship the ABI-compatible
        # 0.3.33 runtime, built without the older x86 libgfortran dependency.
        cp dist/chaquopy-openblas/chaquopy_openblas-0.3.33-*.whl "$output/"
        continue
    fi
    cp "dist/$package/"*.whl "$output/"
done
cp "$work/published/"*.whl "$output/"
mkdir -p "$output/models"
cp "$work/models/spacy_ontonotes.zip" "$output/models/"
