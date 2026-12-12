# Sources and notices for the Android Python wheels

For build 1, publish `parseh-android-wheels-cp312-sources.zip` and its `.sha256` alongside `parseh-android-wheels-cp312.zip`. The wheelhouse contains 33 wheels for CPython 3.12 (arm64-v8a, x86_64 and architecture-independent packages) and one Chinese tokenizer. Its SHA-256 is `65e71439c6858e883fb73b66988e175544a29e50ed02eeaa70bc04230e1da5d1`.

## Source bundle

* `source-inputs.json` records each included archive’s URL and SHA-256. `inputs/chaquopy/server/pypi/packages/` holds the original sources for every cross-compiled package, including the full PyMuPDF and MuPDF release source archives with their upstream third-party code, fonts and licenses.
* `inputs/sources/` includes the Chaquopy builder and recipes at commit `1f63c93d8beaf7062fbe51888ab9235475df3bb8`, the source distributions for Pillow, cffi, catalogue, pycparser and pypinyin, libffi 3.3, and the two pinyin dictionary source revisions identified by pypinyin v0.55.0. `inputs/crates/` includes the registry sources and notices for the packages in cryptography’s own Cargo.lock.
* `tools/wheels/` contains the Android build order, local recipes, patches, dependency hashes and packaging scripts. `notices/wheels/` carries license and attribution files from the actual arm64-v8a and x86_64 wheels. The original component and dependency notices also accompany their sources.
* Chaquopy’s packaged `libc++_shared.so` comes from Android’s LLVM runtime. Its wheel contains the Apache 2.0 license with LLVM Exceptions, included under `notices/wheels/chaquopy_libcxx/`. The bundle contains the libc++, libc++abi and libunwind source trees from Android LLVM commit `d8003a456d14a3deb8054cdaa529ffbf02d9b262`. [Android LLVM source](https://android.googlesource.com/toolchain/llvm-project/+/d8003a456d14a3deb8054cdaa529ffbf02d9b262/) · [Android C++ runtime](https://developer.android.com/ndk/guides/cpp-support)

The shell is GPL-3.0-or-later. The upstream releases of PyMuPDF and MuPDF in this wheelhouse use the AGPL. Each includes its COPYING file. libheif and its libde265 decoder are LGPL shared libraries. The recipes under `tools/wheels/recipes/` specify the decoder and shared-library build options and the changes used for Android. A recipient can modify those sources and recipes, rebuild the wheels, build the APK from the shell source and sign the resulting APK with their own key. [PyMuPDF license](https://github.com/pymupdf/PyMuPDF/blob/1.27.1/COPYING) · [libheif COPYING](https://github.com/strukturag/libheif/blob/v1.23.7/COPYING) · [libde265 COPYING](https://github.com/strukturag/libde265/blob/v1.1.3/COPYING)

Portions of this software are copyright © 2018 The FreeType Project (www.freetype.org). All rights reserved. This software is based in part on the work of the Independent JPEG Group. See `notices/FreeType/FTL.TXT`, the libjpeg-turbo license and its source distribution for the other copyright notices.

## Chinese models

The packaged `spacy_ontonotes.zip` has SHA-256 `b216e7f92de7ae285aeab8feba2faa8ea8216e5995ff6fb3d391cc8356db1bfe`. The two files below are byte-identical to the tokenizer published in Explosion’s MIT-licensed `zh_core_web_sm` at revision `e24daa32dbac9cef1d43a0cf0dffab90db725a13`. The APK includes the publisher’s MIT notice in its assets. The companion carries it under `inputs/notices/spacy-zh_core_web_sm-LICENSE.txt`. The packager verifies both file hashes. [Publisher’s tokenizer files](https://huggingface.co/spacy/zh_core_web_sm/tree/e24daa32dbac9cef1d43a0cf0dffab90db725a13/tokenizer/pkuseg_model) · [Publisher’s license](https://huggingface.co/spacy/zh_core_web_sm/blob/e24daa32dbac9cef1d43a0cf0dffab90db725a13/LICENSE) · [Tokenizer ZIP release](https://github.com/explosion/spacy-pkuseg/releases/tag/v0.0.26)

| File | SHA-256 |
|---|---|
| features.msgpack | `fd4322482a7018b9bce9216173ae9d2848efe6d310b468bbb4383fb55c874a18` |
| weights.npz | `5ada075eb25a854f71d6e6fa4e7d55e7be0ae049255b1f8f19d05c13b1b68c9e` |

The earlier development build also contained the optional `postag.zip` from PKUSEG v0.0.16. Its release identifies it as the part-of-speech model. The download contains `features.pkl` and `weights.npz`. The authors license their code under MIT, and the release and archive give no separate grant for redistributing these weights. The public wheelhouse omits this optional download. The published word model and pypinyin provide offline segmentation and readings. Parseh checks separately whether a part-of-speech model is installed. [Original POS release](https://github.com/lancopku/pkuseg-python/releases/tag/v0.0.16) · [Release README](https://github.com/lancopku/pkuseg-python/blob/v0.0.16/README.md) · [spaCy’s Chinese model provenance](https://spacy.io/usage/models/#chinese-language-support)

## ONNX Runtime

From build 8 the APK carries ONNX Runtime 1.32.0 to run OPUS-MT's translation models. It is Microsoft's own Android library, `com.microsoft.onnxruntime:onnxruntime-android:1.32.0`, fetched from Maven Central as the shell's other Java libraries are. The AAR's SHA-1 `e66a7eab2d1ce3118eb0cfb75ef190c2f4a83024` matches Maven Central's published checksum. Its SHA-256 is `8e8dbb412ed4939675a157702f0c1e3621b436a645af7f7244536ac20bfad628`. ONNX Runtime is MIT-licensed. The APK includes its `LICENSE` and `ThirdPartyNotices.txt` from the `v1.32.0` tag as `assets/licenses/onnxruntime-LICENSE.txt` and `assets/licenses/onnxruntime-ThirdPartyNotices.txt`. The library is used as published and is not rebuilt. Its sources are at that tag. [ONNX Runtime v1.32.0](https://github.com/microsoft/onnxruntime/tree/v1.32.0) · [The app's translator](translator.md)

The translation models are not in the APK. Parseh downloads them from the `parseh/*` repositories on Hugging Face when a person asks, and its Settings door shows each model's licence.

## Rebuild

From the Android source checkout use a Linux x86-64 host, Python 3.12, Rust, and an Android SDK at `ANDROID_HOME` with NDK 27.3.13750724. Build the wheels or package the tested copies as follows.

```sh
tools/wheels/build.sh build/wheels
python3 tools/wheels/package.py build/wheels build/distributions/parseh-android-wheels-cp312.zip
```

The companion packager needs Python 3.11 or later and the exact published wheelhouse. It checks the wheelhouse digest in `gradle/wheelhouse.lock` and verifies the source inputs before writing its output. The download flag fills the local cache. Omit the flag to repeat the source packaging offline.

```sh
python3 tools/wheels/source_bundle.py --download \
    build/distributions/parseh-android-wheels-cp312.zip \
    build/native-source-cache build/distributions/parseh-android-wheels-cp312-sources.zip
cd build/distributions
sha256sum --check parseh-android-wheels-cp312.zip.sha256
sha256sum --check parseh-android-wheels-cp312-sources.zip.sha256
```

Publish the matching Android source commit and link the pinned Parseh release with the APK. Android’s NDK and Gradle build tools and the APK’s separately delivered Chaquopy Python runtime are identified in the shell’s build configuration. [Chaquopy 17.2.0 source and runtime recipes](https://github.com/chaquo/chaquopy/tree/1f63c93d8beaf7062fbe51888ab9235475df3bb8)
