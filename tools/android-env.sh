# Android release environment. Load it in your terminal with:  source tools/android-env.sh
# tools/release-check.sh and tools/sign-candidate.sh load it themselves.
# It looks in the usual places. Where yours are others, set ANDROID_HOME, JAVA_HOME or PARSEH_BUILD_PYTHON before
# loading it, or once for all in tools/android-env.local.sh, which Git ignores and this file reads first.
# SPDX-License-Identifier: GPL-3.0-or-later

android_env_local="$(dirname "${BASH_SOURCE[0]:-$0}")/android-env.local.sh"
if [[ -f "$android_env_local" ]]; then source "$android_env_local"; fi
unset android_env_local
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
# Gradle and the signing tools need JDK 21. A system default such as JDK 25 does not provide its compiler to Gradle.
if [[ -z "${JAVA_HOME:-}" || ! -x "$JAVA_HOME/bin/javac" ]] || ! "$JAVA_HOME/bin/java" -version 2>&1 | grep -q '"21\.'; then
  export JAVA_HOME="$HOME/jdks/temurin-21"
  for candidate in "$HOME"/jdks/*21* /usr/lib/jvm/*21*; do
    if [[ -x "$candidate/bin/javac" ]]; then export JAVA_HOME="$candidate"; break; fi
  done
fi
# Python 3.12 for Chaquopy's build and for the device suites' environment.
if [[ -z "${PARSEH_BUILD_PYTHON:-}" ]]; then
  candidate="$(command -v python3.12 || true)"
  if [[ -n "$candidate" ]]; then export PARSEH_BUILD_PYTHON="$candidate"; fi
fi
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/build-tools/37.0.0:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"

android_env_problems=()
[[ -x "$ANDROID_HOME/build-tools/37.0.0/aapt" ]] || android_env_problems+=("Android SDK with Build Tools 37.0.0 at $ANDROID_HOME")
[[ -x "$JAVA_HOME/bin/javac" ]] || android_env_problems+=("JDK 21 at $JAVA_HOME")
[[ -n "${PARSEH_BUILD_PYTHON:-}" ]] || android_env_problems+=("Python 3.12 (set PARSEH_BUILD_PYTHON)")
if (( ${#android_env_problems[@]} )); then
  printf 'Android environment incomplete. Missing: %s\n' "${android_env_problems[*]}" >&2
fi
unset android_env_problems candidate
