#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

wheelhouse="$RUNNER_TEMP/wheelhouse"
if [[ -n "${WHEELS_URL:-}" ]]; then
    [[ "$WHEELS_URL" == https://* && "$WHEELS_SHA256" =~ ^[0-9a-f]{64}$ ]]
    archive="$RUNNER_TEMP/wheelhouse.zip"
    curl --fail --location --proto '=https' --proto-redir '=https' --output "$archive" "$WHEELS_URL"
    printf '%s  %s\n' "$WHEELS_SHA256" "$archive" | sha256sum --check --strict
    unzip -q "$archive" -d "$wheelhouse"
else
    sdkmanager 'ndk;27.3.13750724'
    tools/wheels/build.sh "$wheelhouse"
fi
for model in postag spacy_ontonotes; do
    test -s "$wheelhouse/models/$model.zip"
done
