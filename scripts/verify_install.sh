#!/usr/bin/env bash
set -Eeuo pipefail

SERVICE_NAME="astroeq-solar-auto-guider.service"
INSTALL_ROOT="/opt/astroeq-solar-auto-guider"
INSTALL_SRC="$INSTALL_ROOT/src"
INSTALL_SCRIPTS="$INSTALL_ROOT/scripts"
VENV="$INSTALL_ROOT/venv"
RUNTIME_DIR="/var/lib/astroeq-solar-auto-guider"
STATE_FILE="/var/lib/astroeq-solar-auto-guider-installer/install-state.env"
UNIT_FILE="/etc/systemd/system/$SERVICE_NAME"
BOOT_CONFIG="/boot/firmware/config.txt"
LUMA_CORE_VERSION="2.4.2"
LUMA_OLED_VERSION="3.16.0"

SOURCE_FILES=(
  asag_pe_shadow.py asag_ra_guard.py
  asag_gps_rotary.py astroeq_camera_calibration_halfarcsec.py astroeq_guide_quality.py
  astroeq_guide_socket.py astroeq_pulse_autoguide.py astroeq_remote_mount.py
  astroeq_startup_oled.py astroeq_sun_position.py
  astroeq_sun_tracking_generic_ch340.py astroeq_sun_tracking_guided.py
  astroeq_tracking_relative_goto_1arcsec.py
  oled_ui_camera_calibration_1arcsec_dev.py oled_ui_dev.py
  run_solar_goto_with_oled.py solar_center_oled_modes_right.py
  ssd1315_encoder.py ssd1315_oled_modes_right.py
)

HARDWARE=0
POST_REBOOT=0
FAILURES=0
WARNINGS=0

usage() {
  cat <<'EOF'
Usage: sudo bash verify_install.sh [--hardware] [--post-reboot]

  --hardware     Check device presence without sending AstroEQ commands.
  --post-reboot  Require the enabled service to be active after reboot.
EOF
}

while (( $# )); do
  case "$1" in
    --hardware) HARDWARE=1; shift ;;
    --post-reboot) POST_REBOOT=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
  esac
done

pass() { printf '[PASS] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; WARNINGS=$((WARNINGS + 1)); }
fail() { printf '[FAIL] %s\n' "$*"; FAILURES=$((FAILURES + 1)); }

if [[ ! -f "$STATE_FILE" ]]; then
  fail "installer state is missing: $STATE_FILE"
  printf 'Verification failed.\n'
  exit 1
fi
# shellcheck disable=SC1090
source "$STATE_FILE"

DETECTED_PLATFORM_MODEL=""
if [[ -r /proc/device-tree/model ]]; then
  MODEL=$(tr -d '\0' </proc/device-tree/model)
  if DETECTED_PLATFORM_MODEL=$(/usr/bin/python3 -B "$INSTALL_SCRIPTS/config_txt_inspector.py" \
      --identify-model "$MODEL"); then
    pass "hardware model: $MODEL ($DETECTED_PLATFORM_MODEL)"
  else
    fail "could not identify a supported model: $MODEL"
  fi
else
  fail "Raspberry Pi model information is unavailable"
fi
if [[ -n "${PLATFORM_MODEL:-}" && -n "$DETECTED_PLATFORM_MODEL" && \
      "$PLATFORM_MODEL" != "$DETECTED_PLATFORM_MODEL" ]]; then
  fail "installed platform ${PLATFORM_MODEL} does not match current hardware ${DETECTED_PLATFORM_MODEL}"
fi

if [[ -n "$DETECTED_PLATFORM_MODEL" ]]; then
  if ARCH_REPORT=$(/usr/bin/python3 -B "$INSTALL_SCRIPTS/config_txt_inspector.py" \
      --check-architecture "$DETECTED_PLATFORM_MODEL" "$(dpkg --print-architecture)" "$(uname -m)" 2>&1); then
    pass "$ARCH_REPORT"
  else
    fail "$ARCH_REPORT"
  fi
fi
if [[ -r /etc/os-release ]]; then
  # shellcheck disable=SC1091
  source /etc/os-release
  if [[ "${VERSION_CODENAME:-}" == trixie && "${VERSION_ID:-}" == 13* ]]; then
    pass "operating system: ${PRETTY_NAME:-Debian 13}"
  else
    fail "operating system is not Debian 13 / trixie"
  fi
else
  fail "/etc/os-release is unavailable"
fi

if [[ -x "$VENV/bin/python" ]]; then
  pass "isolated Python environment exists"
else
  fail "venv Python is missing"
fi
[[ -f "$INSTALL_ROOT/share/source.sha256" ]] || fail "source checksum manifest is missing"
if [[ -f "$INSTALL_ROOT/share/source.sha256" ]]; then
  MANIFEST="$INSTALL_ROOT/share/source.sha256"
  if cmp -s <(cut -c 67- "$MANIFEST") <(printf '%s\n' "${SOURCE_FILES[@]}") && \
      (cd "$INSTALL_SRC" && sha256sum --strict -c "$MANIFEST" >/dev/null); then
    pass "all installed source checksums match"
  else
    fail "installed source checksum mismatch"
  fi
fi

LINKS_OK=1
for file in "${SOURCE_FILES[@]}"; do
  if [[ ! -L "$RUNTIME_DIR/$file" || $(readlink -f "$RUNTIME_DIR/$file") != "$INSTALL_SRC/$file" ]]; then
    fail "runtime link mismatch: $file"
    LINKS_OK=0
  fi
done
if (( LINKS_OK )); then
  pass "runtime links point to the protected source directory"
fi

if [[ -x "$VENV/bin/python" ]]; then
  PYTHON_CHECK=$(HOME="${TARGET_HOME:-/tmp}" PYTHONDONTWRITEBYTECODE=1 "$VENV/bin/python" -B - <<PY 2>&1
import importlib
from importlib.metadata import version

for module in ("cv2", "numpy", "PIL", "serial", "gpiozero", "evdev", "lgpio", "gps",
               "luma.core", "luma.oled.device"):
    importlib.import_module(module)
from luma.oled.device import sh1107
assert version("luma.core") == "$LUMA_CORE_VERSION"
assert version("luma.oled") == "$LUMA_OLED_VERSION"
print("OK")
PY
  ) || true
  if [[ "$PYTHON_CHECK" == *OK* ]]; then
    pass "imports, luma versions, and SH1107 class"
  else
    fail "Python verification failed: $PYTHON_CHECK"
  fi
fi

if [[ -x "$VENV/bin/python" && -x "$INSTALL_SCRIPTS/python_source_validator.py" ]]; then
  SOURCE_CHECK=$(
    "$VENV/bin/python" -B "$INSTALL_SCRIPTS/python_source_validator.py" \
      --directory "$INSTALL_SRC" 2>&1
  ) || true
  if [[ "$SOURCE_CHECK" == Python\ source\ syntax:\ OK* ]]; then
    pass "Python source syntax, including optional UTF-8 BOM"
  else
    fail "Python source syntax validation failed: $SOURCE_CHECK"
  fi
else
  fail "Python source validator is unavailable"
fi

if [[ ! -r "$INSTALL_SCRIPTS/config_txt_inspector.py" ]]; then
  fail "boot configuration inspector is missing"
elif [[ -n "$DETECTED_PLATFORM_MODEL" && -x "$VENV/bin/python" ]]; then
  CONFIG_RESULT=0
  CONFIG_REPORT=$("$VENV/bin/python" -B "$INSTALL_SCRIPTS/config_txt_inspector.py" \
    --model "$DETECTED_PLATFORM_MODEL" --device-tree-model "$MODEL" \
    --config "$BOOT_CONFIG" 2>&1) || CONFIG_RESULT=$?
  if (( CONFIG_RESULT != 0 )); then
    fail "boot configuration inspection failed: $CONFIG_REPORT"
  elif grep -q $'^MISSING\t' <<<"$CONFIG_REPORT"; then
    fail "one or more $MODEL boot settings are missing: $CONFIG_REPORT"
  else
    if [[ "$DETECTED_PLATFORM_MODEL" == pi02 ]]; then
      pass "I2C, Zero 2 W USB host, and rotary encoder settings apply"
    else
      pass "I2C and rotary encoder settings apply on $MODEL"
    fi
  fi
fi

if [[ -f "$UNIT_FILE" ]]; then
  if grep -Fqx 'Restart=no' "$UNIT_FILE"; then
    pass "systemd Restart=no is preserved"
  else
    fail "systemd unit does not contain Restart=no"
  fi
  if grep -Fqx "User=${TARGET_USER:-}" "$UNIT_FILE"; then
    pass "systemd service account: ${TARGET_USER:-unknown}"
  else
    fail "systemd service account mismatch"
  fi
  EXPECTED_ARGV="$VENV/bin/python -u $RUNTIME_DIR/run_solar_goto_with_oled.py --ra-west-dir 0 --dec-south-dir 1 --enable-guide-after-cal --cal-drift off --pec-mode active"
  EFFECTIVE_EXEC=$(systemctl show "$SERVICE_NAME" -p ExecStart --value 2>/dev/null || true)
  if [[ "$EFFECTIVE_EXEC" == *"argv[]=$EXPECTED_ARGV ;"* ]]; then
    pass "systemd launch arguments match the published configuration"
  else
    fail "effective systemd launch arguments mismatch (check service overrides)"
  fi
  if systemd-analyze verify "$UNIT_FILE" >/dev/null 2>&1; then
    pass "systemd unit syntax"
  else
    fail "systemd unit verification failed"
  fi
else
  fail "systemd unit is missing"
fi

if systemctl is-enabled --quiet "$SERVICE_NAME"; then
  pass "$SERVICE_NAME is enabled"
else
  fail "$SERVICE_NAME is not enabled"
fi
if systemctl is-enabled --quiet gpsd.socket; then
  pass "gpsd.socket is enabled"
else
  warn "gpsd.socket is not enabled"
fi

if (( POST_REBOOT )); then
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    pass "$SERVICE_NAME is active after reboot"
  else
    fail "$SERVICE_NAME is not active after reboot"
    systemctl status --no-pager "$SERVICE_NAME" || true
  fi
fi

if (( HARDWARE )); then
  if [[ ${EUID:-$(id -u)} -ne 0 || -z "${TARGET_USER:-}" ]]; then
    fail "run hardware verification via sudo to check device permissions as the service user"
    exit 1
  fi
  as_service_user() (
    cd "$RUNTIME_DIR" || exit 1
    runuser -u "$TARGET_USER" -- env HOME="$TARGET_HOME" "$@"
  )
  GPIO_ARGS=()
  case "$DETECTED_PLATFORM_MODEL" in
    pi2|pi3) GPIO_ARGS+=(--require-bcm2835) ;;
    pi5) GPIO_ARGS+=(--require-rp1) ;;
  esac
  if GPIO_CHECK=$(as_service_user "$VENV/bin/python" -B "$INSTALL_SCRIPTS/check_gpio.py" "${GPIO_ARGS[@]}" 2>&1); then
    pass "$GPIO_CHECK (as $TARGET_USER)"
  elif [[ "$DETECTED_PLATFORM_MODEL" == pi2 || "$DETECTED_PLATFORM_MODEL" == pi3 || "$DETECTED_PLATFORM_MODEL" == pi5 ]]; then
    fail "$GPIO_CHECK (as $TARGET_USER)"
  else
    warn "$GPIO_CHECK (as $TARGET_USER)"
  fi

  if as_service_user test -r /dev/i2c-1 && as_service_user test -w /dev/i2c-1; then
    pass "I2C bus /dev/i2c-1 is accessible to $TARGET_USER"
    if command -v i2cdetect >/dev/null; then
      OLED_SCAN=$(as_service_user i2cdetect -y 1 0x3c 0x3c 2>/dev/null || true)
      if grep -Eq '^30:.*[[:space:]](3c|UU)([[:space:]]|$)' <<<"$OLED_SCAN"; then
        pass "an I2C device responds or is claimed at OLED address 0x3c"
      else
        warn "OLED was not detected at I2C address 0x3c"
      fi
    else
      warn "i2cdetect is unavailable"
    fi
  else
    warn "I2C bus /dev/i2c-1 is missing or inaccessible to $TARGET_USER"
  fi

  if command -v lsusb >/dev/null; then
    if lsusb -d 1546:01a7 >/dev/null 2>&1; then
      pass "known USB GPS is present"
    else
      warn "known USB GPS is not present"
    fi
    if lsusb -d 1a86:7523 >/dev/null 2>&1 || lsusb -d 2341:0042 >/dev/null 2>&1; then
      pass "a published AstroEQ USB interface is present (not opened)"
    else
      warn "a published AstroEQ USB interface is not present"
    fi
  else
    warn "lsusb is unavailable"
  fi

  SERIAL_PORTS=$(as_service_user "$VENV/bin/python" -B - <<'PY' 2>/dev/null || true
import os
from serial.tools import list_ports

for port in list_ports.comports():
    if (port.vid, port.pid) in {(0x1A86, 0x7523), (0x2341, 0x0042)} and \
            os.access(port.device, os.R_OK | os.W_OK):
        print(port.device)
PY
  )
  if [[ -n "$SERIAL_PORTS" ]]; then
    pass "pySerial enumerates a published AstroEQ interface without opening it: $SERIAL_PORTS"
  else
    warn "no published AstroEQ serial interface is accessible to $TARGET_USER"
  fi

  if systemctl is-active --quiet gpsd.socket; then
    pass "gpsd socket is active for the USB GPS client path"
  else
    warn "gpsd socket is not active"
  fi
  if [[ -x "$VENV/bin/python" ]] && command -v gpspipe >/dev/null && command -v timeout >/dev/null; then
    GPS_REPORT=$(as_service_user timeout 5 gpspipe -w -B 2>/dev/null || true)
    GPS_STATUS=$("$VENV/bin/python" -B -c '
import json
import sys

devices = fix = False
for line in sys.stdin:
    try:
        report = json.loads(line)
    except ValueError:
        continue
    if report.get("class") == "DEVICES":
        devices |= any(device.get("path") for device in report.get("devices", []))
    elif report.get("class") == "TPV" and report.get("mode") in (2, 3):
        fix |= all(report.get(field) is not None for field in ("time", "lat", "lon"))
print(f"{int(devices)} {int(fix)}")
' <<<"$GPS_REPORT")
    if [[ "$GPS_STATUS" == "1 "* ]]; then
      pass "gpsd reports at least one GPS device"
      if [[ "$GPS_STATUS" == "1 1" ]]; then
        pass "gpsd reports a valid 2D or 3D fix"
      else
        warn "gpsd sees a device but did not report a valid fix during the 5-second sample"
      fi
    else
      warn "gpsd did not report a GPS device during the 5-second sample"
    fi
  else
    warn "Python, gpspipe, or timeout is unavailable; GPS data path was not sampled"
  fi

  if [[ -e /dev/video0 ]]; then
    pass "guide camera node /dev/video0 exists"
    if command -v v4l2-ctl >/dev/null; then
      if as_service_user v4l2-ctl -d /dev/video0 --all >/dev/null 2>&1; then
        pass "V4L2 can query /dev/video0"
      else
        warn "V4L2 could not query /dev/video0"
      fi
      CAMERA_FORMATS=$(as_service_user env LC_ALL=C v4l2-ctl -d /dev/video0 --list-formats-ext 2>/dev/null || true)
      if awk '
        /^[[:space:]]*\[[0-9]+\]:/ { yuyv = /\047YUYV\047/; size = 0 }
        /Size:/ { size = /Size: Discrete 800x600([[:space:]]|$)/ }
        /Interval: Discrete/ && yuyv && size && /\(15(\.0+)? fps\)/ { found = 1 }
        END { exit !found }
      ' <<<"$CAMERA_FORMATS"; then
        pass "guide camera advertises the stable program's YUYV 800x600 15 fps mode"
      else
        warn "YUYV 800x600 15 fps not found as a discrete mode; inspect v4l2-ctl output"
      fi
    else
      warn "v4l2-ctl is unavailable"
    fi
  else
    warn "guide camera node /dev/video0 is not present"
  fi

  if [[ -x "$VENV/bin/python" ]]; then
    ENCODERS=$(as_service_user "$VENV/bin/python" -B - <<'PY' 2>/dev/null || true
from evdev import InputDevice, list_devices
for path in list_devices():
    device = InputDevice(path)
    try:
        print(device.name)
    finally:
        device.close()
PY
    )
    if grep -Fxq 'rotary@5' <<<"$ENCODERS"; then
      pass "rotary@5 input device is present"
    else
      warn "rotary@5 input device is not present or not readable"
    fi
  fi
fi

printf '\nVerification summary: %d failure(s), %d warning(s).\n' "$FAILURES" "$WARNINGS"
printf 'No AstroEQ serial device was opened and no motor command was sent.\n'
(( FAILURES == 0 ))
