#!/usr/bin/env bash
set -euo pipefail
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APK="$ROOT/apps/android/app/build/outputs/apk/debug/app-debug.apk"

if ! adb get-state >/dev/null 2>&1; then
  echo "No ADB device connected. Connect device or check 'adb devices'." >&2
  exit 1
fi

cd "$ROOT/apps/android"
./gradlew assembleDebug
adb install -r "$APK"
adb shell monkey -p com.lifeform.app -c android.intent.category.LAUNCHER 1
