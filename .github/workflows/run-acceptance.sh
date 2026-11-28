#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

if [[ "${RELEASE_INPUTS:-false}" == true ]]; then bash .github/workflows/release-smoke.sh; fi

suite=(python -Bu tests/android/acceptance.py --serial emulator-5554 --orientation "$ORIENTATION"
       --app apks/app/build/outputs/apk/debug/app-debug.apk
       --sender apks/tests/sender/build/outputs/apk/debug/sender-debug.apk --fixture-checkout upstream)
if [[ "$DENY_NOTIFICATIONS" == true ]]; then
    result=0
    "${suite[@]}" --deny-notifications || result=1
    "${suite[@]}" --only export-recovery || result=1
    exit "$result"
fi
"${suite[@]}"
