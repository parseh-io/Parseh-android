#!/usr/bin/env bash
# What Parseh costs while it waits in recent apps: memory, CPU time and the battery estimate over a held
# idle period, on a fresh emulator, for one release APK. Run it for two builds to compare them.
#   tools/acceptance/measure-idle.sh AVD PORT UNSIGNED_RELEASE_APK OUT_DIR [MINUTES]
# Opens Parseh, waits for its first page, goes Home, turns the screen off, unplugs the virtual battery and
# samples every five minutes. Emulator numbers compare builds; they are not a real phone's drain.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source "$here/../android-env.sh"
avd=$1 port=$2 unsigned=$3 out=$4 minutes=${5:-60}
serial=emulator-$port
app=io.parseh.app
mkdir -p "$out"
work=$(mktemp -d "${TMPDIR:-/tmp}/measure-idle.XXXXXXXX")
emulator -avd "$avd" -port "$port" -wipe-data -no-window -no-boot-anim -no-snapshot -noaudio \
  > "$out/emulator.log" 2>&1 &
emu=$!
cleanup() {
  adb -s "$serial" emu kill >/dev/null 2>&1 || kill "$emu" 2>/dev/null || true
  rm -rf -- "$work"
}
trap cleanup EXIT
note() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$out/log.txt"; }
shell() { adb -s "$serial" shell "$@" | tr -d '\r'; }

timeout 300 adb -s "$serial" wait-for-device
until [[ "$(shell getprop sys.boot_completed)" == 1 ]]; do sleep 2; done
note "Booted $avd as $serial"
keytool -genkeypair -keystore "$work/test.p12" -storepass ephemeral-check -alias fixture -keyalg RSA \
  -validity 1 -dname 'CN=Temporary idle measurement' >/dev/null 2>&1
apksigner sign --ks "$work/test.p12" --ks-pass pass:ephemeral-check --out "$work/test.apk" "$unsigned"
adb -s "$serial" install --no-incremental "$work/test.apk" >/dev/null
shell pm grant "$app" android.permission.POST_NOTIFICATIONS
version=$(shell dumpsys package "$app" | sed -n 's/^ *versionName=//p' | head -1)
uid=$(shell pm list packages -U "$app" | sed -n "s/^package:$app uid://p" | head -1)
note "Installed $app $version (uid $uid)"

shell am start -W -n "$app/.MainActivity" >/dev/null
# The first start unpacks Parseh. Wait for its engine, then for the page to settle.
for _ in {1..150}; do [[ -n "$(shell pidof "$app:engine")" ]] && break; sleep 2; done
sleep 240
note "Engine $(shell pidof "$app:engine"), page $(shell pidof "$app"); going Home"
shell input keyevent KEYCODE_HOME
sleep 10
shell input keyevent KEYCODE_SLEEP
shell dumpsys battery unplug
shell dumpsys batterystats --reset >/dev/null

ticks() {  # utime + stime of a process, in clock ticks
  local pid=$1
  [[ -n "$pid" ]] || { echo 0; return; }
  shell cat "/proc/$pid/stat" 2>/dev/null | awk '{print $14 + $15}' || echo 0
}
printf 'minute\tpage_pid\tengine_pid\tpage_cpu_ticks\tengine_cpu_ticks\n' > "$out/samples.tsv"
for (( minute = 0; minute <= minutes; minute += 5 )); do
  page=$(shell pidof "$app" || true)
  engine=$(shell pidof "$app:engine" || true)
  printf '%s\t%s\t%s\t%s\t%s\n' "$minute" "${page:--}" "${engine:--}" "$(ticks "$page")" "$(ticks "$engine")" \
    >> "$out/samples.tsv"
  shell dumpsys meminfo > "$out/meminfo-$minute.txt"
  shell dumpsys notification --noredact | grep -A3 "pkg=$app" > "$out/notifications-$minute.txt" || true
  (( minute < minutes )) && sleep 300
done
shell dumpsys batterystats --checkin > "$out/batterystats-checkin.txt"
shell dumpsys batterystats "$app" > "$out/batterystats.txt"
shell dumpsys battery reset

python3 - "$out" "$uid" "$version" "$minutes" <<'PY'
import json, pathlib, re, sys
out, uid, version, minutes = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4])

def pss(text):
    """KiB of Parseh's page, its engine and the WebView renderer, from the 'Total PSS by process' list."""
    section = text.split("Total PSS by process:", 1)[-1].split("\n\n", 1)[0]
    found = {"page": 0, "engine": 0, "renderer": 0}
    for line in section.splitlines():
        match = re.match(r"\s*([\d,]+)K: (\S+)", line)
        if not match:
            continue
        kib, name = int(match[1].replace(",", "")), match[2]
        if name == "io.parseh.app":
            found["page"] += kib
        elif name == "io.parseh.app:engine":
            found["engine"] += kib
        elif "sandboxed_process" in name:
            found["renderer"] += kib
    return found

rows = [line.split("\t") for line in (out / "samples.tsv").read_text().splitlines()[1:]]
samples = []
for minute, page, engine, page_cpu, engine_cpu in rows:
    memory = pss((out / f"meminfo-{minute}.txt").read_text())
    samples.append({"minute": int(minute), "page_pid": page, "engine_pid": engine,
                    "cpu_ticks": int(page_cpu) + int(engine_cpu), "pss_kib": memory,
                    "pss_total_mib": round(sum(memory.values()) / 1024, 1)})
checkin = (out / "batterystats-checkin.txt").read_text().splitlines()
power = [line for line in checkin if re.match(rf"\d+,{uid},l,(pwi|cpu|wl|awl),", line)]
alive = {s["engine_pid"] for s in samples}
summary = {"version": version, "minutes": minutes, "samples": samples,
           "engine_alive_throughout": len(alive) == 1 and "-" not in alive,
           # CPU ticks are 1/100 s: the CPU time Parseh used while it sat idle.
           "cpu_seconds_idle": (samples[-1]["cpu_ticks"] - samples[0]["cpu_ticks"]) / 100
               if samples[-1]["page_pid"] == samples[0]["page_pid"] and samples[-1]["engine_pid"] == samples[0]["engine_pid"]
               else None,
           "batterystats_uid_lines": power}
(out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "samples"}, indent=2))
print("PSS MiB by minute:", [(s["minute"], s["pss_total_mib"]) for s in samples])
PY
note "Done"
