#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The app's plain-Java unit tests on the host, without Gradle or an emulator: javac and JUnit 4 from the Gradle
# cache. Only classes with no Android import are listed here; the translator's reference test stays with Gradle.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
java_home="${JAVA_HOME:-$HOME/jdks/temurin-21}"
cache="${GRADLE_USER_HOME:-$HOME/.gradle}/caches/modules-2/files-2.1"
jar() { find "$cache/$1" -name "$2" ! -name '*-sources.jar' | head -n 1; }
cp="$(jar junit/junit junit-4.13.2.jar):$(jar org.hamcrest/hamcrest-core hamcrest-core-1.3.jar):$(jar org.json/json json-20260814.jar)"
out="${PARSEH_HOST_TEST_OUT:-$HOME/.cache/parseh-a087-android/host-java}"
main="$here/app/src/main/java/io/parseh/app"
test="$here/app/src/test/java/io/parseh/app"
sources=("$main/Navigation.java")
tests=(NavigationTest)
for extra in SitePolicy; do [[ -f "$main/$extra.java" ]] && sources+=("$main/$extra.java"); done
for extra in SitePolicyTest SiteCaptureTest; do [[ -f "$test/$extra.java" ]] && tests+=("$extra"); done
mkdir -p "$out"
"$java_home/bin/javac" -d "$out" -cp "$cp" "${sources[@]}" $(printf "$test/%s.java " "${tests[@]}")
classes=(); for t in "${tests[@]}"; do classes+=("io.parseh.app.$t"); done
cd "$here" && "$java_home/bin/java" -cp "$out:$cp" org.junit.runner.JUnitCore "${classes[@]}"
