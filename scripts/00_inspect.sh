#!/usr/bin/env bash
# Read-only system/driver inspection, except for its own logs and XDG runtime directory.
set -euo pipefail
umask 077
[[ $(uname -s) == Linux ]] || { echo 'Run this on the Linux GPU container.' >&2; exit 1; }
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
dc_work_root
WORK_DIR=$WORK_ROOT
LOG_DIR=${LOG_DIR:-$WORK_DIR/logs}
mkdir -p "$LOG_DIR"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
LOG=$LOG_DIR/inspect-$STAMP.log
exec > >(tee "$LOG") 2>&1
printf 'UTC: %s\n' "$STAMP"
printf 'Architecture: %s; kernel: %s; uid: %s\n' "$(uname -m)" "$(uname -r)" "$(id -u)"
[[ -r /etc/os-release ]] && cat /etc/os-release
printf '\nNVIDIA GPU / loaded driver\n'
command -v nvidia-smi >/dev/null || { echo 'nvidia-smi is unavailable.'; exit 1; }
nvidia-smi --query-gpu=index,name,driver_version,memory.total --format=csv,noheader
[[ -r /proc/driver/nvidia/version ]] && cat /proc/driver/nvidia/version
printf '\nCPU / memory / disk\n'
getconf _NPROCESSORS_ONLN
awk '/^MemTotal:/ {print}' /proc/meminfo
for path in /sys/fs/cgroup/memory.max /sys/fs/cgroup/cpu.max; do
  if [[ -r $path ]]; then printf '%s: ' "$path"; cat "$path"; fi
done
df -h / /dev/shm "$WORK_DIR"
printf '\nGraphics libraries already visible to the loader\n'
if command -v ldconfig >/dev/null; then
  ldconfig -p | awk '/lib(GLX_nvidia|EGL_nvidia|nvidia-(glcore|eglcore|rtcore|glvkspirv|gpucomp)|nvoptix|vulkan)/'
fi
printf '\nVulkan ICDs\n'
for directory in /etc/vulkan/icd.d /usr/share/vulkan/icd.d; do
  if [[ -d $directory ]]; then
    for path in "$directory"/*.json; do
      [[ -f $path ]] || continue
      printf '%s\n' "$path"
      cat "$path"
    done
  fi
done
printf '\nVulkan device probe\n'
if command -v vulkaninfo >/dev/null && command -v timeout >/dev/null; then
  export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/tmp/pear-xdg-$(id -u)}
  mkdir -p "$XDG_RUNTIME_DIR"
  chmod 700 "$XDG_RUNTIME_DIR"
  set +e
  timeout 60 vulkaninfo --summary
  rc=$?
  set -e
  printf 'VULKANINFO_EXIT=%s\n' "$rc"
else
  echo 'VULKANINFO_NOT_RUN: install vulkan-tools and coreutils inside the container first.'
fi
printf '\nInspection log: %s\n' "$LOG"
