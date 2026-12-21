# Android validation for a0.8.5

Build 10 brings the app up to Parseh a0.8.5. The unpublished candidates were checked first. Their records are [rc1](validation-a0.8.5-rc1.md), [rc2](validation-a0.8.5-rc2.md) and [rc3](validation-a0.8.5-rc3.md). Every result here comes from Google's Android 16 x86-64 emulator (API 36, emulator 37.3.10, software graphics), not from a phone.

## The pin (build 10)

Build 10 pins the published Parseh a0.8.5:
- release commit `79b7910cbc8f7707bfc97ab21e7743186e6f3467`;
- zip SHA-256 `331816e216b5234a3b5311b6d8ea4a6fb8060716f981daa9a1ed68776521cff8`, 27,039,096 bytes.

How it was taken:
- The zip and its `.sha256` were fetched from the release's assets with curl. The zip passed `sha256sum --check --strict` and holds `VERSION` a0.8.5.
- Its `.parseh-release.json` names the release commit and 1,430 files.
- The same digest is in `parseh.lock`. `tools/payload.py --variant release` verified the sidecar against the lock and staged the zip.

Parseh says that, against rc3 (`e0ecadde`), the release commit changes only these:
- the dated headings of the changelog and What's new;
- the three compiled guide files;
- two test files.

No page or lib file changed.

The build number in `app/build.gradle.kts` is 10, and the local tag is `android-a0.8.5-10`. The wheelhouse stayed at wheels-cp312-1.
