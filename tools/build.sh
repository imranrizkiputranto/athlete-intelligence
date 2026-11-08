#!/usr/bin/env bash
# tools/build.sh: compile, upload and monitor a sketch with arduino-cli, using the
# pinned versions in its sketch.yaml. Default sketch: bench_test; for the logger:
#   RUNPOD_SKETCH=pod_logger tools/build.sh compile feather_c6
#
#   tools/build.sh compile feather_c6            # or nano_every
#   tools/build.sh upload  feather_c6 /dev/cu.usbmodemXXXX
#   tools/build.sh monitor /dev/cu.usbmodemXXXX
#   tools/build.sh ports                          # list connected boards
#
# By default this uses the arduino-cli bundled inside the Arduino IDE and the
# IDE's normal data folder (~/Library/Arduino15). To keep a separate, isolated
# install (so another project's ESP32 core version is untouched), set
#   export RUNPOD_ARDUINO_CONFIG=/path/to/arduino-cli.yaml
# with its own `directories.data` and `directories.user`. See README.md.
#
# Written by Claude Code (AI), 2026-11-04. See docs/ai-use.md.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKETCH="$REPO_ROOT/firmware/${RUNPOD_SKETCH:-bench_test}"   # RUNPOD_SKETCH=pod_logger for the logger
CLI="${ARDUINO_CLI:-/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli}"
BAUD=115200

if [[ ! -x "$CLI" ]]; then
  echo "arduino-cli not found at: $CLI" >&2
  echo "Set ARDUINO_CLI=/path/to/arduino-cli" >&2
  exit 1
fi

cli() {
  if [[ -n "${RUNPOD_ARDUINO_CONFIG:-}" ]]; then
    "$CLI" --config-file "$RUNPOD_ARDUINO_CONFIG" "$@"
  else
    "$CLI" "$@"
  fi
}

cmd="${1:-}"
case "$cmd" in
  compile)
    profile="${2:-feather_c6}"
    cli compile --profile "$profile" --warnings default \
      --build-path "$REPO_ROOT/build/${RUNPOD_SKETCH:-bench_test}-$profile" "$SKETCH"
    ;;
  upload)
    profile="${2:?profile needed: feather_c6 or nano_every}"
    port="${3:?serial port needed, see: tools/build.sh ports}"
    cli compile --profile "$profile" --warnings default \
      --build-path "$REPO_ROOT/build/${RUNPOD_SKETCH:-bench_test}-$profile" "$SKETCH"
    cli upload --profile "$profile" --input-dir "$REPO_ROOT/build/${RUNPOD_SKETCH:-bench_test}-$profile" \
      --port "$port" "$SKETCH"
    ;;
  monitor)
    port="${2:?serial port needed, see: tools/build.sh ports}"
    cli monitor --port "$port" --config "baudrate=$BAUD"
    ;;
  ports)
    cli board list
    ;;
  *)
    sed -n '2,15p' "$0"
    exit 1
    ;;
esac
