#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

if [[ "${RELEASE_INPUTS:-false}" == true ]]; then bash .github/workflows/release-smoke.sh; fi

suite=(python -Bu tests/android/acceptance.py --serial emulator-5554 --orientation "$ORIENTATION"
       --app apks/app/build/outputs/apk/debug/app-debug.apk
       --sender apks/tests/sender/build/outputs/apk/debug/sender-debug.apk --fixture-checkout upstream)
result=0
permissions=()
if [[ "$DENY_NOTIFICATIONS" == true ]]; then
    permissions+=(--deny-notifications)
fi
locked=("${permissions[@]}")
if [[ "${TIMEOUT_WORKER:-false}" == true ]]; then
    locked+=(--timeout-worker)
fi
"${suite[@]}" --only locked-sync "${locked[@]}" || result=1
"${suite[@]}" "${permissions[@]}" || result=1
if [[ "$DENY_NOTIFICATIONS" == true ]]; then
    "${suite[@]}" --only export-recovery || result=1
fi
exit "$result"
