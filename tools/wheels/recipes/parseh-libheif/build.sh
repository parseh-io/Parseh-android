#!/bin/bash
set -eu
cmake -S . -B android-build -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DBUILD_SHARED_LIBS=ON \
    -DWITH_LIBDE265=ON \
    -DWITH_LIBDE265_PLUGIN=OFF \
    -DENABLE_PLUGIN_LOADING=OFF \
    -DWITH_EXAMPLES=OFF \
    -DBUILD_TESTING=OFF \
    -DWITH_X265=OFF \
    -DWITH_DAV1D=OFF \
    -DWITH_AOM_DECODER=OFF \
    -DWITH_AOM_ENCODER=OFF
cmake --build android-build --parallel 4
cmake --install android-build
