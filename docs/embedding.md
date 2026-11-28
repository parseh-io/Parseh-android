# Embedding Parseh on Android

## Lane A decision

Use **Chaquopy 17.2.0 with CPython 3.12**. The a0.7.1 checkout pins Python 3.12 in `environment.yml`. The two targets are `arm64-v8a` for devices and `x86_64` for emulator CI. This Python supports 64-bit Android. The plugin supports Android API 24 and later. [Chaquopy compatibility table](https://chaquo.com/chaquopy/doc/current/versions.html) · [Android Gradle plugin configuration](https://chaquo.com/chaquopy/doc/current/android.html)

| | Direct Chaquopy | BeeWare Briefcase |
|---|---|---|
| Python | Gradle selects 3.12 explicitly. A matching 3.12 host interpreter builds pip requirements and bytecode. | Run Briefcase from a 3.12 virtual environment. Its generated Android Gradle project applies the Chaquopy plugin. |
| Native packages | Resolves Android wheels from PyPI and Chaquopy's secondary index. Local wheels can supply missing builds. | Resolves the same Android wheel sources. Changing the project generator leaves the missing binaries below unresolved. |
| CI and ownership | Android Gradle builds the APK and runs instrumentation. The shell owns the WebView activity, share receiver and headless WorkManager entry point directly. | Briefcase generates a Gradle project and supports `briefcase package android -p apk`. The template adds a lifecycle activity. The custom Android components still need maintaining across template upgrades. |

Briefcase 0.4.7 generated a project here using Android Gradle Plugin 9.3.1 and Chaquopy 17.2.0. Direct Gradle integration fits this app because its three Android entry points all need to start or contact one local Parseh installation. The upstream server and pages can be shipped as a separate release asset, extracted to a writable tree. [Briefcase Android template at the measured revision](https://github.com/beeware/briefcase-android-gradle-template/tree/0a2b6eb5562b6d435c6ae60351fd5339895c844c) · [Briefcase Android packages, dependencies and host requirements](https://briefcase.beeware.org/en/stable/reference/platforms/android/gradle/)

## Lane B package evidence

On 28 November 2026, PyPI and Chaquopy's Android wheel indexes offered CPython 3.12 builds of cryptography and Pillow on both target processors. Neither index offered a compatible PyMuPDF, pillow-heif or spacy-pkuseg binary. The initial Android 16 x86-64 run on a 4 KiB kernel reproduced that gap. The server imported, identity key generation and JPEG intake passed, HEIC raised Parseh's missing-package error, and PDF and Chinese analysis raised import errors. [Chaquopy index](https://chaquo.com/pypi-13.1/) · [PyMuPDF files](https://pypi.org/simple/pymupdf/) · [pillow-heif files](https://pypi.org/simple/pillow-heif/) · [spacy-pkuseg files](https://pypi.org/simple/spacy-pkuseg/)

| Parseh operation | Dependencies shipped by the full build | Verified on Android 16 x86-64 with 4 and 16 KiB pages |
|---|---|---|
| Start the app-mode server | Chaquopy CPython 3.12.15 and the upstream release tree | Imported `serve` |
| Pairing identity | cryptography 42.0.8 build 1 and Chaquopy's OpenSSL | Parseh minted its own EC key and certificate and loaded the pair into a TLS context |
| Add a photograph | Pillow 11.0.0, libjpeg-turbo and FreeType | Created and reopened an 8×6 JPEG through Parseh's intake path |
| Add an HEIC photograph | pillow-heif 0.22.0, libheif 1.23.7 and libde265 1.1.3 | Parseh decoded an 8×6 HEIC and returned a JPEG with the expected dimensions |
| Embed a PDF figure | PyMuPDF 1.27.1 with its bundled MuPDF | Created a PDF, ran Parseh's `ensure_pdf_twin` and read the resulting SVG |
| Propose Chinese words | spacy-pkuseg 1.0.1, NumPy 1.26.2, srsly 2.4.8, pypinyin 0.55.0 and the offline models | Parseh split 学习中文 into multiple words that rejoined the entire input |

The Linux x86-64 builder cross-compiles both ARM64 and x86-64 with NDK 27.3.13750724. It pins the Chaquopy builder revision, Python target archives, native source archives and model digests. The PyMuPDF recipe exposes both shared MuPDF libraries to Chaquopy's loader. The HEIF recipe builds its HEVC decoder into the dependency set. The two model archives are 34,567,143 and 41,424,981 bytes. The shell installs both archives and their extracted contents into the private `PKUSEG_HOME` expected by upstream. [Build script](../tools/wheels/build.sh) · [Pinned sources and models](../tools/wheels/sources.json) · [Probe](../diagnostics/python/src/main/python/package_probe.py)

PyMuPDF and its MuPDF renderer use Artifex's open-source AGPL distribution. The built wheel includes `COPYING`. Both source archives are identified by SHA-256 in the pinned inputs, and the local cross-compilation patches are included in the Android source tree. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) · [Android renderer recipe](../tools/wheels/recipes/pymupdf/)

Published cryptography 42.0.8 build 0 was 1,089,972 bytes on ARM64 and 1,157,104 bytes on x86-64. Its extension used 4 KiB ELF load alignment on both. Published Pillow 11.0.0 was 582,565 and 603,425 bytes respectively, with 16 KiB-aligned extensions. Some transitive native libraries still needed rebuilding for 16 KiB pages. The full two-ABI app passed Android's ZIP alignment check. All 226 ELF libraries in the APK and its nested Chaquopy archives met the 16 KiB load-segment checks. The complete feature probe passed on Android 16 x86-64 emulators reporting 4,096-byte and 16,384-byte pages. Both tests also verified that Parseh supplied a pinyin reading for each proposed Chinese word. The ARM64 libraries have been built and inspected. Runtime checks on the owner's ARM64 phones remain. [Android wheel builder](https://github.com/chaquo/chaquopy/blob/1f63c93d8beaf7062fbe51888ab9235475df3bb8/server/pypi/README-old.md) · [APK alignment check](../tools/native_alignment.py) · [Android page-size guidance](https://developer.android.com/guide/practices/page-sizes)

## Size

The local Parseh development archive at commit `9855e77e8525` was 23,447,480 bytes and contained 47,471,435 bytes of uncompressed entries. It was produced by Parseh's own builder. All three debug APKs below stored this archive uncompressed and included both 64-bit ABIs, CPython 3.12, cryptography 42.0.8, Pillow 11.0.0 and their dependencies.

| Built APK | Bytes |
|---|---:|
| Direct Chaquopy with empty Python entry point | 68,281,668 |
| Briefcase 0.4.7 stock activity and dependencies with empty Python entry point | 71,062,581 |
| This repository's direct Chaquopy package probe | 68,281,554 |

The first two used JDK 17, Android API 36, Gradle 9.5.0, Android Gradle Plugin 9.3.1 and Chaquopy 17.2.0. The Briefcase baseline was 2,780,913 bytes larger. The measured baseline includes the published crypto and image wheels. PDF rendering, HEIC conversion, Chinese segmentation and both offline models were added afterward.

The final clean two-ABI development APK with the mobile wheel set and both models was 219,556,113 bytes. The separately built feature-probe APK used for the native checks was 221,893,127 bytes. The tested CI wheelhouse contained 33 wheels and the two model zips and measured 157,264,432 bytes. Packaging those inputs twice reproduced the same SHA-256. Recompiling the native libraries in a clean directory produced a different wheelhouse digest. An offline APK build from that set passed all six feature probes on the 4 KiB emulator and all 226 ELF alignment checks. The two independent release APK builds use the same verified wheelhouse so their comparison holds the Python inputs fixed. To create its archive and SHA-256 sidecar from a clean builder output, run `python3 tools/wheels/package.py /path/to/wheelhouse parseh-android-wheels-cp312.zip`. [Wheelhouse packager](../tools/wheels/package.py)

A full development install on an Android 16 x86-64 emulator with 16 KiB pages, after initial startup and pairing, occupied 247,616 KiB under `no_backup/`, including the 64,928 KiB writable Parseh tree. Android also reported 80,020 KiB under `files/` and 552 KiB of cache. These are allocated storage figures from `du -sk` on the development build before the final MuPDF packaging adjustment. The signed download size will be measured against the published release.

## Memory during offline Chinese segmentation

The tagged Android 16 probes passed server startup, signing identity, JPEG, HEIC, PDF-to-SVG and Chinese segmentation on the hosted phone, tablet and 16 KiB emulator. A repeat on the default 2,560 MB 16 KiB emulator ended during Chinese segmentation. Android recorded a low-memory kill of the foreground probe at 535 MiB RSS. A fresh local emulator with the same Android image completed all six checks. The same hosted 16 KiB profile with 4 GiB of RAM subsequently passed all six, including Chinese segmentation. Users of memory-constrained devices may encounter this during Chinese analysis. [Tagged native checks](https://github.com/parseh-io/Parseh-android/actions/runs/46169204718) · [Memory-pressure diagnostic](https://github.com/parseh-io/Parseh-android/actions/runs/46170848053) · [4 GiB comparison](https://github.com/parseh-io/Parseh-android/actions/runs/46171419508)

## Needs from Parseh

The Android wheel recipes, model installation and feature checks live here. They require no changes to Parseh. Limited development builds expose Parseh's own HEIC refusal (`markdown/app/store.py`, `missing_package_words`) and Chinese analyzer guidance (`lib/segmenter.py`, `why_not`), which direct people to desktop install/update settings. Any mobile wording for those paths belongs in Parseh. The Android release uses the published a0.7.1 zip and its checksum. It includes the offline segmentation model. The optional part-of-speech weights used in the development measurements above have no documented redistribution grant. [Source and model notices](native-sources.md)
