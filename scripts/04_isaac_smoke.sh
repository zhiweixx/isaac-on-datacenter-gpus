#!/usr/bin/env bash
# A single-GPU synthetic RGB/depth/physics check; no model calls or robot assets.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
dc_work_root
dc_require_linux_x86_64
dc_require_eula
LABEL=${1:-camera-after}
[[ $LABEL =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Use a simple result label.' >&2; exit 2; }
dc_require_fresh_camera_label "$LABEL"
# Reserve the result directory before any per-label telemetry/exit file is opened.
mkdir -p "$WORK_ROOT/results"
dc_new_run_dir "$WORK_ROOT/results/$LABEL"
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
RECIPE_DIR=$(cd "$SCRIPT_DIR/.." && pwd -P)
export PYTHONNOUSERSITE=1
GPU_ID=${GPU_ID:-0}
[[ $GPU_ID =~ ^[0-9]+$ ]] || { echo 'GPU_ID must be a nonnegative NVML/Vulkan index.' >&2; exit 2; }
# Vulkan keeps its physical index while CUDA sees one device as logical cuda:0.
GPU_UUID=$(nvidia-smi --id="$GPU_ID" --query-gpu=uuid --format=csv,noheader)
[[ $GPU_UUID == GPU-* && $GPU_UUID != *$'\n'* ]] || { echo 'Could not select one GPU UUID.' >&2; exit 2; }
export CUDA_VISIBLE_DEVICES="$GPU_UUID"
export XDG_RUNTIME_DIR="$WORK_ROOT/runtime/xdg"
export __GL_SHADER_DISK_CACHE_PATH="$WORK_ROOT/cache/gl"
export OPTIX_CACHE_PATH="$WORK_ROOT/cache/optix"
mkdir -p "$XDG_RUNTIME_DIR" "$__GL_SHADER_DISK_CACHE_PATH" "$OPTIX_CACHE_PATH" "$WORK_ROOT/logs"
chmod 700 "$XDG_RUNTIME_DIR"
# Use exactly one ICD, avoiding duplicated NVIDIA devices from /etc and /usr/share.
if [[ -n ${NVIDIA_ICD_PATH:-} ]]; then
  [[ -f $NVIDIA_ICD_PATH ]] || { echo 'NVIDIA_ICD_PATH does not exist.' >&2; exit 2; }
else
  for candidate in /etc/vulkan/icd.d/nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json; do
    if [[ -f $candidate ]]; then NVIDIA_ICD_PATH=$candidate; break; fi
  done
fi
if [[ -n ${NVIDIA_ICD_PATH:-} ]]; then
  export VK_ICD_FILENAMES="$NVIDIA_ICD_PATH" VK_DRIVER_FILES="$NVIDIA_ICD_PATH"
fi
printf 'NVIDIA_ICD_PATH=%s\n' "${NVIDIA_ICD_PATH:-not-found}"
nvidia-smi --query-gpu=timestamp,index,name,utilization.gpu,memory.used \
  --format=csv --loop=2 > "$WORK_ROOT/logs/$LABEL-gpu.csv" 2>&1 &
MONITOR_PID=$!
cleanup() { kill "$MONITOR_PID" 2>/dev/null || true; wait "$MONITOR_PID" 2>/dev/null || true; }
trap cleanup EXIT
set +e
timeout --signal=TERM --kill-after=30 "${SMOKE_TIMEOUT_S:-900}" \
  "$WORK_ROOT/envs/isaac/bin/python" "$RECIPE_DIR/tests/isaac_camera_smoke.py" \
  --gpu "$GPU_ID" --physics-gpu 0 --output "$WORK_ROOT/results/$LABEL"
result=$?
set -e
printf '%s\n' "$result" > "$WORK_ROOT/logs/$LABEL.exit"
exit "$result"
