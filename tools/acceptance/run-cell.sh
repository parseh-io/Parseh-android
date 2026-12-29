#!/usr/bin/env bash
# One device cell of the release check, on a fresh emulator. tools/release-check.sh sets the inputs.
# The suites run from SOURCE, the tagged checkout that built the APKs.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
: "${SERIAL:?}" "${ORIENTATION:?}" "${APP:?}" "${SENDER:?}" "${UNSIGNED:?}" "${UPSTREAM:?}" "${PYTHON:?}" "${SOURCE:?}"

bash "$(cd "$(dirname "$0")" && pwd)/release-smoke.sh" "$SERIAL" "$UNSIGNED"
cd "$SOURCE"

suite=("$PYTHON" -Bu tests/android/acceptance.py --serial "$SERIAL" --orientation "$ORIENTATION"
       --app "$APP" --sender "$SENDER" --fixture-checkout "$UPSTREAM")
result=0
permissions=()
if [[ "${DENY_NOTIFICATIONS:-false}" == true ]]; then
    permissions+=(--deny-notifications)
fi
locked=("${permissions[@]}")
if [[ "${TIMEOUT_WORKER:-false}" == true ]]; then
    locked+=(--timeout-worker)
fi
"${suite[@]}" --only locked-sync "${locked[@]}" || result=1
# A fetch cut by a restart of the device goes on by itself, the app unopened (Parseh a0.7.5).
"${suite[@]}" --only locked-sync --lock-case boot "${permissions[@]}" || result=1
"${suite[@]}" "${permissions[@]}" || result=1
# Ten minutes in another app, killed processes and a renderer crash: Parseh comes back on the same page.
"${suite[@]}" --only stays-alive || result=1
# Cold starts, and every tap, back and home within 1 s (2 s while a sync runs): tests/android/responsive.py.
"${suite[@]}" --only responsive || result=1
# A chatbot's answer shared from another app lands on the page that waits for it: tests/android/answers.py.
"${suite[@]}" --only answers || result=1
# A sync, a sent job and work on the device at once, each on a card with its bar: tests/android/work_cards.py.
"${suite[@]}" --only work-cards || result=1
if [[ "${DENY_NOTIFICATIONS:-false}" == true ]]; then
    "${suite[@]}" --only export-recovery || result=1
fi
for check in words-device words-readings words-after words-list words-cards a085-pages sync-device launch-device reading-device; do
    "${suite[@]}" --only "$check" || result=1
done
exit "$result"
