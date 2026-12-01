#!/usr/bin/env bash
# Install the Python runtime inside an existing Linux container. No kernel-driver packages.
set -euo pipefail
MODE=${1:-help}
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
[[ $MODE != help && $MODE != --help && $MODE != -h ]] || {
  echo "Usage: $0 {prerequisites|runtime|install} [work-root]"; exit 0;
}
dc_work_root "${2:-}"
dc_require_linux_x86_64
dc_require_container
UV_SHA256=$UV_SHA256_X86_64

mkdir -p "$WORK_ROOT"/{tools,cache,logs,manifests,envs,results}
if [[ -r /proc/driver/nvidia/version ]]; then
  sha256sum /proc/driver/nvidia/version > "$WORK_ROOT/manifests/kernel-driver-before-runtime.sha256"
fi

prerequisites() {
  dc_require_ubuntu22
  [[ $(id -u) == 0 ]] || { echo 'Container root is required for OS dependencies.' >&2; exit 2; }
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y --no-install-recommends \
    ca-certificates curl wget git git-lfs build-essential cmake ninja-build pkg-config \
    python3 python3-venv unzip xz-utils zstd tmux ffmpeg \
    libgl1 libglu1-mesa libegl1 libvulkan1 vulkan-tools mesa-utils \
    libglib2.0-0 libx11-6 libxext6 libxrender1 libsm6 libice6 libxrandr2 \
    libxi6 libxcursor1 libxinerama1 libxt6 libgomp1 libnss3 libasound2
  dpkg-query -W -f='${Package}\t${Version}\n' > "$WORK_ROOT/manifests/apt-packages.tsv"
}

install_uv() {
  local archive="$WORK_ROOT/cache/uv-$UV_VERSION-x86_64.tar.gz"
  if [[ ! -x "$WORK_ROOT/tools/uv" ]] || [[ $("$WORK_ROOT/tools/uv" --version | awk '{print $2}') != "$UV_VERSION" ]]; then
    curl --fail --location --retry 3 \
      "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-unknown-linux-gnu.tar.gz" \
      -o "$archive"
    printf '%s  %s\n' "$UV_SHA256" "$archive" | sha256sum --check
    tar -xzf "$archive" -C "$WORK_ROOT/tools" --strip-components=1 \
      uv-x86_64-unknown-linux-gnu/uv uv-x86_64-unknown-linux-gnu/uvx
  fi
}

install_runtime() {
  dc_check_stack
  install_uv
  export UV_CACHE_DIR="$WORK_ROOT/cache/uv"
  export UV_PYTHON_INSTALL_DIR="$WORK_ROOT/tools/python"
  export UV_LINK_MODE=copy
  # NVIDIA's wheel CDN can pause during large downloads; keep a bounded retry budget.
  export UV_HTTP_TIMEOUT=${UV_HTTP_TIMEOUT:-600}
  export UV_HTTP_RETRIES=${UV_HTTP_RETRIES:-5}
  export UV_CONCURRENT_DOWNLOADS=${UV_CONCURRENT_DOWNLOADS:-4}
  local recipe_dir
  recipe_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
  if [[ -f "$recipe_dir/locks/isaac-robodojo.txt" ]]; then
    export UV_CONSTRAINT="$recipe_dir/locks/isaac-robodojo.txt"
  fi
  "$WORK_ROOT/tools/uv" python install "$PYTHON_VERSION"
  if [[ ! -x "$WORK_ROOT/envs/isaac/bin/python" ]]; then
    "$WORK_ROOT/tools/uv" venv --python "$PYTHON_VERSION" --seed "$WORK_ROOT/envs/isaac"
  fi
  local python="$WORK_ROOT/envs/isaac/bin/python"
  "$python" - "$PYTHON_VERSION" <<'PY'
import sys
expected = tuple(map(int, sys.argv[1].split('.')))
if sys.version_info[:3] != expected:
    raise SystemExit('Existing environment uses a different Python version; choose a fresh WORK_ROOT rather than overwriting it')
PY
  "$WORK_ROOT/tools/uv" pip install --python "$python" \
    "torch==$TORCH_VERSION" "torchvision==$TORCHVISION_VERSION" --index-url "$TORCH_INDEX_URL"
  "$WORK_ROOT/tools/uv" pip install --python "$python" \
    "isaacsim[all,extscache]==$ISAAC_VERSION" "numpy==$NUMPY_VERSION" pillow \
    --extra-index-url https://pypi.nvidia.com --index-strategy unsafe-best-match
  "$WORK_ROOT/tools/uv" pip freeze --python "$python" > "$WORK_ROOT/manifests/isaac-requirements-resolved.txt"
  "$python" -c 'import sys; from importlib.metadata import version; print(sys.version); print("isaacsim", version("isaacsim")); print("torch", version("torch"))'
}

case "$MODE" in
  prerequisites) prerequisites ;;
  runtime) install_runtime ;;
  install) prerequisites; install_runtime ;;
  *) echo "Usage: $0 {prerequisites|runtime|install} [work-root]" >&2; exit 2 ;;
esac
if [[ -f "$WORK_ROOT/manifests/kernel-driver-before-runtime.sha256" ]]; then
  sha256sum --check "$WORK_ROOT/manifests/kernel-driver-before-runtime.sha256"
fi
echo "ISAAC_RUNTIME_${MODE^^}_COMPLETE"
