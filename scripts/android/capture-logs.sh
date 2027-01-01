#!/usr/bin/env bash
set -euo pipefail
if ! adb get-state >/dev/null 2>&1; then
  echo "No ADB device connected." >&2
  exit 1
fi
PID=$(adb shell pidof -s com.lifeform.app || true)
if [ -n "$PID" ]; then
  adb logcat -d --pid="$PID" | tail -n 120
else
  adb logcat -d | grep -iE "lifeform|AndroidRuntime|Filament" | tail -n 80
fi
