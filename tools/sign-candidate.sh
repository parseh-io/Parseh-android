#!/usr/bin/env bash
# Sign and stage the APK for the owner's phone. The private key stays local.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
if [[ $# != 3 ]]; then
  echo 'Usage: tools/sign-candidate.sh android-aX.Y.Z-BUILD /path/to/keystore alias' >&2
  exit 2
fi
tag=$1
keystore=$(realpath "$2")
alias=$3
[[ "$tag" =~ ^android-[[:alnum:]._-]+-[1-9][0-9]*$ && -f "$keystore" ]]
repo=parseh-io/Parseh-android
cd "$(dirname "$0")/.."
draft=$(gh release view "$tag" -R "$repo" --json isDraft,body,assets)
jq -e '.isDraft' <<< "$draft" >/dev/null || {
  echo 'This release is already public.' >&2
  exit 1
}
run=$(jq -r .body <<< "$draft" | sed -nE 's/^Candidate run: ([0-9]+)$/\1/p')
checksum=$(jq -r .body <<< "$draft" | sed -nE 's/^Unsigned SHA-256: ([a-f0-9]{64})$/\1/p')
[[ "$run" =~ ^[0-9]+$ && "$checksum" =~ ^[0-9a-f]{64}$ ]]
out="build/candidates/$tag"
mkdir -p "$out"
unsigned="$out/input/app-release-unsigned.apk"
if [[ ! -s "$unsigned" ]]; then
  gh run download "$run" -R "$repo" -n unsigned-primary --dir "$out/input"
fi
printf '%s  %s\n' "$checksum" "$unsigned" | sha256sum --check --strict
python3 tools/release_apk.py "$tag" "$unsigned"
signer=apksigner
if [[ -n ${ANDROID_HOME:-} ]]; then signer="$ANDROID_HOME/build-tools/37.0.0/apksigner"; fi
apk="$out/parseh-android.apk"
if [[ ! -s "$apk" ]]; then
  "$signer" sign --ks "$keystore" --ks-key-alias "$alias" --v1-signing-enabled false \
  --v2-signing-enabled true --v4-signing-enabled false --out "$apk.part" "$unsigned"
  mv "$apk.part" "$apk"
fi
cert=$(python3 tools/release_apk.py "$tag" "$unsigned" --signed "$apk")
registered=$(gh variable list -R "$repo" --json name,value --jq '.[] | select(.name == "ANDROID_SIGNING_CERT_SHA256") | .value')
if [[ -z "$registered" ]]; then
  printf 'First Android release. Compare this public SHA-256 with your backed-up key:\n%s\n' "$cert"
  read -rp 'Register this signing certificate? [y/N] ' answer
  [[ "$answer" == y || "$answer" == Y ]]
  gh variable set ANDROID_SIGNING_CERT_SHA256 -R "$repo" --body "$cert"
elif [[ "${registered,,}" != "$cert" ]]; then
  echo 'This keystore differs from the registered Android signing certificate.' >&2
  exit 1
fi
(cd "$out" && sha256sum parseh-android.apk > parseh-android.apk.sha256)
for asset in "$apk" "$apk.sha256"; do
  name=${asset##*/}
  existing=$(jq -r --arg name "$name" '.assets[] | select(.name == $name) | .name' <<< "$draft")
  if [[ -n "$existing" ]]; then
    gh release download "$tag" -p "$name" -O - -R "$repo" | cmp - "$asset"
  else
    gh release upload "$tag" "$asset" -R "$repo"
  fi
done
printf 'Install %s on the phone. Publish the tagged draft separately.\n' "$apk"
