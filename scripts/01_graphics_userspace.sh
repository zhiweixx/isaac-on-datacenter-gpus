#!/usr/bin/env bash
# Exact-driver userspace graphics extraction; never installs a kernel module.
set -euo pipefail
umask 077
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
ACTION=${1:-help}
[[ $ACTION != help && $ACTION != --help && $ACTION != -h ]] || {
  echo 'Usage: WORK_ROOT=/workspace/isaac-datacenter bash scripts/01_graphics_userspace.sh extract|install|rollback'; exit 0;
}
[[ $ACTION == extract || $ACTION == install || $ACTION == rollback ]] || {
  echo 'Expected extract, install, or rollback.' >&2; exit 2;
}
dc_work_root
dc_require_linux_x86_64
for tool in nvidia-smi python3; do command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }; done
DRIVER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | sort -u)
[[ $DRIVER =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || { echo 'Ambiguous installed NVIDIA driver version.' >&2; exit 1; }
STAGE=$WORK_ROOT/nvidia-graphics/$DRIVER
MANIFEST=$WORK_ROOT/graphics-install-$DRIVER.json
HELPER=$DC_SCRIPT_DIR/lib/graphics.py
mkdir -p "$WORK_ROOT/logs"

if [[ $ACTION == extract ]]; then
  for tool in curl tar sh; do command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }; done
  CACHE=$WORK_ROOT/downloads/nvidia-$DRIVER
  mkdir -p "$CACHE"
  RUNFILE=NVIDIA-Linux-x86_64-$DRIVER.run
  BASE_URL=https://us.download.nvidia.com/XFree86/Linux-x86_64/$DRIVER
  for file in "$RUNFILE.sha256sum" "$RUNFILE"; do
    if [[ ! -s $CACHE/$file ]]; then
      curl --fail --location --proto '=https' --tlsv1.2 --retry 3 --connect-timeout 20 \
        --output "$CACHE/$file.part" "$BASE_URL/$file" || {
          echo 'Exact driver package/checksum unavailable. Do not substitute another version.' >&2; exit 1;
        }
      mv "$CACHE/$file.part" "$CACHE/$file"
    fi
  done
  python3 "$HELPER" verify-package "$CACHE/$RUNFILE" "$CACHE/$RUNFILE.sha256sum"
  EXTRACT_DIR=$(mktemp -d "$WORK_ROOT/nvidia-extract.XXXXXX")
  trap 'rm -rf "$EXTRACT_DIR"' EXIT
  sh "$CACHE/$RUNFILE" --extract-only --target "$EXTRACT_DIR/driver"
  python3 "$HELPER" stage "$EXTRACT_DIR/driver" "$STAGE" "$DRIVER" \
    "$BASE_URL/$RUNFILE" "$CACHE/$RUNFILE.sha256sum" "$PEAR_REFERENCE_COMMIT"
else
  dc_require_container
  [[ $(id -u) == 0 ]] || { echo 'Container root is required.' >&2; exit 1; }
  for tool in ldconfig readelf; do command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }; done
  python3 "$HELPER" "$ACTION" "$STAGE" "$MANIFEST" "$DRIVER"
  AFTER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | sort -u)
  [[ $AFTER == "$DRIVER" ]] || { echo 'Loaded driver changed during the operation.' >&2; exit 1; }
  LOG_DIR="$WORK_ROOT/logs/after-$ACTION" bash "$DC_SCRIPT_DIR/00_inspect.sh"
fi
