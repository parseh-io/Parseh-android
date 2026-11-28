#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

wheelhouse="$RUNNER_TEMP/wheelhouse"
archive="$RUNNER_TEMP/wheelhouse.zip"
url=$(jq -er .url gradle/wheelhouse.lock)
digest=$(jq -er .sha256 gradle/wheelhouse.lock)
[[ "$url" == https://* && "$digest" =~ ^[0-9a-f]{64}$ ]]
curl --fail --location --retry 3 --proto '=https' --proto-redir '=https' --output "$archive" "$url"
printf '%s  %s\n' "$digest" "$archive" | sha256sum --check --strict
unzip -q "$archive" -d "$wheelhouse"
test -s "$wheelhouse/models/spacy_ontonotes.zip"
