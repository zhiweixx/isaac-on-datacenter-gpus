#!/usr/bin/env bash
# Shared paths and immutable stack pins. Source from a trusted checkout only.
DC_SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
RECIPE_DIR=$(cd "$DC_SCRIPT_DIR/.." && pwd -P)
# shellcheck source=../../configs/isaac51-robodojo.env
source "$RECIPE_DIR/configs/isaac51-robodojo.env"

dc_work_root() {
  WORK_ROOT=${1:-${WORK_ROOT:-${WORK_DIR:-/workspace/isaac-datacenter}}}
  while [[ $WORK_ROOT != / && $WORK_ROOT == */ ]]; do WORK_ROOT=${WORK_ROOT%/}; done
  [[ "/${WORK_ROOT#/}/" != */../* && "/${WORK_ROOT#/}/" != */./* ]] || {
    echo 'WORK_ROOT must not contain . or .. path components.' >&2; return 2;
  }
  # Resolve the nearest existing ancestor, including symlinks, without creating
  # a path. This also catches an ignored work/ symlink that points into docs/.
  local probe=$WORK_ROOT suffix='' resolved
  [[ $WORK_ROOT == /* ]] || { echo 'WORK_ROOT must be absolute.' >&2; return 2; }
  [[ ! -e $WORK_ROOT || -d $WORK_ROOT ]] || { echo 'WORK_ROOT is not a directory.' >&2; return 2; }
  while [[ ! -d $probe && $probe != / ]]; do
    suffix="/${probe##*/}$suffix"
    probe=${probe%/*}
    [[ -n $probe ]] || probe=/
  done
  resolved=$(cd "$probe" && pwd -P)
  WORK_ROOT="${resolved%/}$suffix"
  [[ -n $WORK_ROOT ]] || WORK_ROOT=/
  [[ $WORK_ROOT == /* && $WORK_ROOT != / && $WORK_ROOT != "$RECIPE_DIR" ]] || {
    echo 'WORK_ROOT must be an absolute work directory, not / or the repository root.' >&2
    return 2
  }
  if [[ $WORK_ROOT == "$RECIPE_DIR"/* ]]; then
    case "$WORK_ROOT" in
      "$RECIPE_DIR/work"|"$RECIPE_DIR/work/"*)
        git -C "$RECIPE_DIR" check-ignore --quiet --no-index -- "$WORK_ROOT" || {
          echo 'Repository-local work/ must be gitignored; otherwise use an external WORK_ROOT.' >&2
          return 2
        }
        ;;
      *) echo 'Keep generated state outside the repository or in its ignored work/ directory.' >&2; return 2 ;;
    esac
  fi
  export WORK_ROOT
}

dc_require_linux_x86_64() {
  [[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || {
    echo 'The executable stack currently targets Linux x86_64. See docs/requirements.md for other architectures.' >&2
    return 2
  }
}

dc_require_container() {
  [[ -f /.dockerenv || -f /run/.containerenv ]] || {
    echo 'Refusing system/package installation outside a recognized container.' >&2
    return 2
  }
}

dc_require_ubuntu22() {
  [[ -r /etc/os-release ]] || { echo 'Missing OS metadata.' >&2; return 2; }
  local distro release
  distro=$(awk -F= '$1=="ID" {gsub(/"/, "", $2); print $2}' /etc/os-release)
  release=$(awk -F= '$1=="VERSION_ID" {gsub(/"/, "", $2); print $2}' /etc/os-release)
  [[ $distro == ubuntu && $release == 22.04 ]] || {
    echo 'The OS package list targets Ubuntu 22.04; choose the documented base image.' >&2
    return 2
  }
}

dc_require_eula() {
  case "${OMNI_KIT_ACCEPT_EULA:-${ACCEPT_EULA:-}}" in
    YES|yes|Y|y|1) export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y ;;
    *) echo 'Set OMNI_KIT_ACCEPT_EULA=YES after accepting the NVIDIA Omniverse EULA; see docs/installation.md.' >&2; return 2 ;;
  esac
}

dc_check_stack() {
  command -v python3 >/dev/null || { echo 'Install prerequisites first (python3 is needed for preflight).' >&2; return 2; }
  python3 "$DC_SCRIPT_DIR/preflight.py" --gpu "${GPU_ID:-0}" --check-stack
}

dc_new_run_dir() {
  [[ ! -e $1 && ! -L $1 ]] || {
    echo 'This result directory already exists; choose a new run label to avoid stale evidence.' >&2
    return 2
  }
  mkdir "$1"
}

dc_require_fresh_camera_label() {
  local label=$1 candidate
  for candidate in "$WORK_ROOT/results/$label" "$WORK_ROOT/logs/$label-gpu.csv" "$WORK_ROOT/logs/$label.exit"; do
    [[ ! -e $candidate && ! -L $candidate ]] || {
      echo 'Camera result or telemetry already exists; choose a new label to preserve prior evidence.' >&2
      return 2
    }
  done
}
