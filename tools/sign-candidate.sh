#!/usr/bin/env bash
# Sign and stage the APK for the owner's phone, once it matches the locally checked build. The private key stays local.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
# It signs only a build whose record (tools/release-check.sh) passed the four device cells. A host-only record,
# where no device ran, is signed only when --accept-host-only is given, and the script says so before signing.
accept_host_only=()
if [[ $# == 4 && $4 == --accept-host-only ]]; then accept_host_only=(--accept-host-only); set -- "$1" "$2" "$3"; fi
if [[ $# != 3 ]]; then
  echo 'Usage: tools/sign-candidate.sh android-aX.Y.Z-BUILD /path/to/keystore alias [--accept-host-only]' >&2
  exit 2
fi
tag=$1
keystore=$(realpath "$2")
alias=$3
[[ "$tag" =~ ^android-[[:alnum:]._-]+-[1-9][0-9]*$ && -f "$keystore" ]]
repo=parseh-io/Parseh-android
cd "$(dirname "$0")/.."
source tools/android-env.sh
release_url=$(gh release view "$tag" -R "$repo" --json apiUrl --jq .apiUrl)
release_id=${release_url##*/}
[[ "$release_id" =~ ^[0-9]+$ ]]
release="repos/$repo/releases/$release_id"
draft=$(gh api "$release")
jq -e --arg tag "$tag" '.tag_name == $tag and .draft and (.prerelease | not)' <<< "$draft" >/dev/null || {
  echo 'Signing requires the tagged draft release.' >&2
  exit 1
}
run=$(jq -r .body <<< "$draft" | sed -nE 's/^Candidate run: ([0-9]+)$/\1/p')
checksum=$(jq -r .body <<< "$draft" | sed -nE 's/^Unsigned SHA-256: ([a-f0-9]{64})$/\1/p')
[[ "$run" =~ ^[0-9]+$ && "$checksum" =~ ^[0-9a-f]{64}$ ]]
commit=$(gh api "repos/$repo/commits/$tag" --jq .sha)
workflow=$(gh api "repos/$repo/actions/workflows/app.yml" --jq .id)
gh api "repos/$repo/actions/runs/$run" | jq -e --arg commit "$commit" --arg tag "$tag" --argjson workflow "$workflow" \
  '.head_sha == $commit and .head_branch == $tag and .workflow_id == $workflow' >/dev/null
# The draft is what you checked: tools/release-check.sh built this commit and passed every check.
checked="build/release-check/$tag/record.json"
signing=$(python3 -B tools/release_record.py verify "$checked" --commit "$commit" --sha "$checksum" "${accept_host_only[@]}") || {
  echo "Signing needs tools/release-check.sh's record for this draft's unsigned APK ($checksum), as above." >&2
  exit 1
}
printf '%s\n' "$signing"
out="build/candidates/$tag"
mkdir -p "$out/input"
scratch=$(mktemp -d "$out/.sign-XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
unsigned="$out/input/app-release-unsigned.apk"
if [[ ! -s "$unsigned" || "$(sha256sum "$unsigned" | cut -d' ' -f1)" != "$checksum" ]]; then
  gh run download "$run" -R "$repo" -n unsigned-primary --dir "$scratch/input"
  printf '%s  %s\n' "$checksum" "$scratch/input/app-release-unsigned.apk" | sha256sum --check --strict
  mv "$scratch/input/app-release-unsigned.apk" "$unsigned"
fi
python3 tools/release_apk.py "$tag" "$unsigned"
sdk_home=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}
signer=apksigner
if [[ -n "$sdk_home" ]]; then signer="$sdk_home/build-tools/37.0.0/apksigner"; fi
apk="$out/parseh-android.apk"
staged=$(jq -r '.assets[] | select(.name == "parseh-android.apk" and .state == "uploaded") | .id' <<< "$draft")
if [[ ! -s "$apk" ]]; then
  if [[ -n "$staged" ]]; then
    # Recover the exact previously staged APK, including its original signature.
    gh release download "$tag" -p parseh-android.apk -O "$scratch/signed.apk" -R "$repo"
  else
    "$signer" sign --ks "$keystore" --ks-key-alias "$alias" --v1-signing-enabled false \
      --v2-signing-enabled true --v4-signing-enabled false --out "$scratch/signed.apk" "$unsigned"
  fi
  python3 tools/release_apk.py "$tag" "$unsigned" --signed "$scratch/signed.apk" > /dev/null
  mv "$scratch/signed.apk" "$apk"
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
  current=$(gh api "$release")
  jq -e --arg tag "$tag" '.draft and .tag_name == $tag' <<< "$current" >/dev/null
  existing=$(jq -c --arg name "$name" '.assets[] | select(.name == $name)' <<< "$current")
  if [[ -n "$existing" ]]; then
    if jq -e '.state == "starter" and .size == 0' <<< "$existing" >/dev/null; then
      # A failed GitHub upload may leave this empty placeholder. Delete only its immutable ID.
      id=$(jq -r .id <<< "$existing")
      [[ "$id" =~ ^[0-9]+$ ]]
      gh api --silent --method DELETE "repos/$repo/releases/assets/$id"
    else
      hash=$(sha256sum "$asset" | cut -d' ' -f1)
      jq -e --arg expected "sha256:$hash" '.state == "uploaded" and .digest == $expected' <<< "$existing" >/dev/null || {
        echo "The existing draft asset differs from $asset. Its bytes have been preserved." >&2
        exit 1
      }
      continue
    fi
  fi
  gh release upload "$tag" "$asset" -R "$repo"
done
printf 'On your phone, open the %s draft at https://github.com/%s/releases and download %s from Assets. Open the APK to install it.\n' "$tag" "$repo" "${apk##*/}"
