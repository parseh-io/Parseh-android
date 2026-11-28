#!/bin/bash
set -eu
# The library includes the HEVC decoder. Disable the separate decoder
# and encoder executables, which require desktop libraries.
cmake -S . -B android-build -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DBUILD_SHARED_LIBS=ON \
    -DENABLE_DECODER=OFF \
    -DENABLE_ENCODER=OFF
cmake --build android-build --parallel 4
cmake --install android-build
