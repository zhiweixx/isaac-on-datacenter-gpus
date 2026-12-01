#!/usr/bin/env bash
# Pinned PEAR-era RoboDojo in the Isaac venv created by 02_isaac_runtime.sh.
# No host/kernel driver installation; no learned policy or paid model calls.
set -euo pipefail

MODE=${1:-help}
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

usage() {
  cat <<'EOF'
Usage: bash scripts/03_robodojo.sh PHASE [work-root]
PHASE: checkout | dependencies | assets | doctor | smoke | manifest
Run 02_isaac_runtime.sh and its camera test before dependencies/assets/smoke.
Defaults: work-root=/workspace/isaac-datacenter; TASK=stack_bowls; GPU_ID=0.
SMOKE_TIMEOUT_S defaults to 900; SMOKE_RUN_ID defaults to a UTC timestamp.
The smoke test uses official demo_policy fixed dummy actions. PASS verifies one real
simulator episode and nonblank camera observations, not task-solving success.
EOF
}
[[ "$MODE" != help && "$MODE" != --help && "$MODE" != -h ]] || { usage; exit 0; }
dc_work_root "${2:-}"
dc_require_linux_x86_64
dc_require_container
mkdir -p "$WORK_ROOT"/{src,cache,logs,manifests,results,envs}
WORK_ROOT=$(cd "$WORK_ROOT" && pwd -P)
RD_ROOT="$WORK_ROOT/src/RoboDojo"
ISAAC_ENV="$WORK_ROOT/envs/isaac"
POLICY_ENV="$WORK_ROOT/envs/demo-policy"
UV="$WORK_ROOT/tools/uv"
PYTHON="$ISAAC_ENV/bin/python"
CONSTRAINTS="$WORK_ROOT/manifests/robodojo-runtime-constraints.txt"
RECIPE_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
export UV_CACHE_DIR="$WORK_ROOT/cache/uv" UV_LINK_MODE=copy
export UV_PYTHON_INSTALL_DIR="$WORK_ROOT/tools/python"
export UV_HTTP_TIMEOUT=${UV_HTTP_TIMEOUT:-600} UV_HTTP_RETRIES=${UV_HTTP_RETRIES:-5}
export UV_CONCURRENT_DOWNLOADS=${UV_CONCURRENT_DOWNLOADS:-4}
export PIP_USER=0 PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1
export GIT_TERMINAL_PROMPT=0
export TERM=xterm-256color
export CUDA_HOME=${CUDA_HOME:-/usr/local/cuda}
export MAX_JOBS=${MAX_JOBS:-8}
export FORCE_CUDA=1
export PATH="$ISAAC_ENV/bin:$WORK_ROOT/tools:$PATH"
export PYTHONPATH="$RD_ROOT:$RD_ROOT/XPolicyLab${PYTHONPATH:+:$PYTHONPATH}"
DRIVER_CHECK="$WORK_ROOT/manifests/kernel-driver-before-robodojo-$MODE.sha256"
[[ ! -r /proc/driver/nvidia/version ]] || sha256sum /proc/driver/nvidia/version > "$DRIVER_CHECK"

need_runtime() {
  [[ -x "$PYTHON" && -x "$UV" ]] || { echo 'Run 02_isaac_runtime.sh first.' >&2; exit 2; }
  "$PYTHON" - "$PYTHON_VERSION" "$ISAAC_VERSION" "$TORCH_VERSION" <<'PY'
from importlib.metadata import version
import sys
assert sys.version_info[:3] == tuple(map(int, sys.argv[1].split('.'))), sys.version
assert version('isaacsim').startswith(sys.argv[2]), version('isaacsim')
assert version('torch').split('+')[0] == sys.argv[3], version('torch')
PY
  export VIRTUAL_ENV="$ISAAC_ENV"
  unset CONDA_PREFIX CONDA_DEFAULT_ENV || true
}

checkout_source() {
  command -v git >/dev/null
  git lfs version >/dev/null
  if [[ ! -d "$RD_ROOT/.git" ]]; then
    [[ ! -e "$RD_ROOT" ]] || { echo "$RD_ROOT exists but is not a Git checkout" >&2; exit 2; }
    git init "$RD_ROOT"
    git -C "$RD_ROOT" remote add origin https://github.com/RoboDojo-Benchmark/RoboDojo.git
  fi
  [[ $(git -C "$RD_ROOT" remote get-url origin) == https://github.com/RoboDojo-Benchmark/RoboDojo.git ]] || {
    echo 'Unexpected RoboDojo origin; refusing to alter it.' >&2; exit 2;
  }
  if [[ $(git -C "$RD_ROOT" rev-parse HEAD 2>/dev/null || true) != "$ROBODOJO_COMMIT" ]]; then
    [[ -z $(git -C "$RD_ROOT" status --porcelain) ]] || {
      echo 'RoboDojo checkout has local changes; refusing to replace them.' >&2; exit 2;
    }
    git -C "$RD_ROOT" fetch --depth 1 origin "$ROBODOJO_COMMIT"
    git -C "$RD_ROOT" checkout --detach "$ROBODOJO_COMMIT"
  fi
  # Never use upstream install.sh's --remote: it overrides these recorded gitlinks.
  git -C "$RD_ROOT" submodule sync
  git -C "$RD_ROOT" submodule update --init --depth 1 \
    third_party/IsaacLab third_party/curobo XPolicyLab
  [[ $(git -C "$RD_ROOT/third_party/IsaacLab" rev-parse HEAD) == "$ISAACLAB_COMMIT" ]]
  [[ $(git -C "$RD_ROOT/third_party/curobo" rev-parse HEAD) == "$CUROBO_COMMIT" ]]
  [[ $(git -C "$RD_ROOT/XPolicyLab" rev-parse HEAD) == "$XPOLICYLAB_COMMIT" ]]
  record_manifest
}

write_constraints() {
  # Upstream's Isaac5.1 compatibility constraints, plus the large runtime pins.
  cat > "$CONSTRAINTS" <<EOF
isaacsim==$ISAAC_VERSION
torch==$TORCH_VERSION
torchvision==$TORCHVISION_VERSION
torchaudio==$TORCHAUDIO_VERSION
numpy==$NUMPY_VERSION
packaging==23.0
typing_extensions==4.12.2
filelock==3.13.1
websockets==12.0
scipy==1.15.3
warp-lang==1.11.0
click==8.1.7
psutil==5.9.8
wheel==0.45.1
starlette==$ISAACLAB_STARLETTE_COMPAT
stable-baselines3<2.8
onnx>=1.18,<1.22
ipython<9
virtualenv==20.30.0
setuptools<82
EOF
  if [[ -f "$RECIPE_DIR/locks/isaac-robodojo.txt" ]]; then
    cat "$RECIPE_DIR/locks/isaac-robodojo.txt" >> "$CONSTRAINTS"
  fi
}

install_dependencies() {
  dc_check_stack
  export TORCH_CUDA_ARCH_LIST=${TORCH_CUDA_ARCH_LIST:-9.0}
  need_runtime
  [[ -f "$RD_ROOT/scripts/requirements.txt" ]] || { echo 'Run checkout first.' >&2; exit 2; }
  write_constraints
  export UV_CONSTRAINT="$CONSTRAINTS" PIP_CONSTRAINT="$CONSTRAINTS"
  # The pinned IsaacLab metadata requests Starlette 0.49.1, but Isaac Sim 5.1
  # pins FastAPI 0.115.7, which requires Starlette <0.46. Change metadata only.
  [[ $(git -C "$RD_ROOT/third_party/IsaacLab" rev-parse HEAD) == "$ISAACLAB_COMMIT" ]]
  "$PYTHON" - "$RD_ROOT/third_party/IsaacLab/source/isaaclab/setup.py" "$ISAACLAB_STARLETTE_ORIGINAL" "$ISAACLAB_STARLETTE_COMPAT" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
text = p.read_text()
old, new = f'"starlette=={sys.argv[2]}"', f'"starlette=={sys.argv[3]}"'
if text.count(old) == 1:
    p.write_text(text.replace(old, new, 1))
elif text.count(new) != 1:
    raise SystemExit('Unexpected IsaacLab dependency declaration; inspect before patching')
PY
  git -C "$RD_ROOT/third_party/IsaacLab" diff -- source/isaaclab/setup.py \
    > "$WORK_ROOT/manifests/isaaclab-isaac51-compat.patch"
  "$UV" pip install --python "$PYTHON" "torchaudio==$TORCHAUDIO_VERSION" --index-url "$TORCH_INDEX_URL"
  "$UV" pip install --python "$PYTHON" -r "$RD_ROOT/scripts/requirements.txt" \
    opencv-python-headless==4.11.0.86 pillow matplotlib scipy==1.15.3 scikit-learn \
    "numpy==$NUMPY_VERSION" pyyaml h5py msgpack msgpack-numpy pydantic 'setuptools<82'
  # Upstream's find -exec loop can hide an individual package failure. Install
  # explicitly so a missing core extension cannot be reported as success.
  for extension in isaaclab isaaclab_assets isaaclab_contrib isaaclab_mimic isaaclab_rl isaaclab_tasks; do
    "$UV" pip install --python "$PYTHON" -e "$RD_ROOT/third_party/IsaacLab/source/$extension"
  done
  "$PYTHON" -c 'from importlib.metadata import version; print("isaaclab", version("isaaclab"))'
  "$UV" pip install --python "$PYTHON" --no-build-isolation -e "$RD_ROOT/third_party/curobo[cu12]"
  "$UV" pip install --python "$PYTHON" "numpy==$NUMPY_VERSION" packaging==23.0 typing_extensions==4.12.2 \
    filelock==3.13.1 websockets==12.0 scipy==1.15.3 warp-lang==1.11.0 click==8.1.7 \
    psutil==5.9.8 wheel==0.45.1 "starlette==$ISAACLAB_STARLETTE_COMPAT" virtualenv==20.30.0
  # XPolicyLab's server needs websockets>=14, while Isaac pins12. Keep the tiny
  # fixed-action server isolated; it does not need Torch, Isaac, or checkpoints.
  unset UV_CONSTRAINT PIP_CONSTRAINT
  if [[ -f "$RECIPE_DIR/locks/demo-policy.txt" ]]; then
    export UV_CONSTRAINT="$RECIPE_DIR/locks/demo-policy.txt"
  fi
  if [[ ! -x "$POLICY_ENV/bin/python" ]]; then
    "$UV" venv --python "$PYTHON" --seed "$POLICY_ENV"
  fi
  "$UV" pip install --python "$POLICY_ENV/bin/python" -e "$RD_ROOT/XPolicyLab" pillow
  "$UV" pip check --python "$PYTHON"
  "$UV" pip check --python "$POLICY_ENV/bin/python"
  record_manifest
}

install_assets() {
  need_runtime
  git lfs version >/dev/null
  [[ -d "$RD_ROOT/.git" ]] || { echo 'Run checkout first.' >&2; exit 2; }
  local cache="$WORK_ROOT/cache/robodojo-assets-$ASSETS_COMMIT"
  "$PYTHON" "$RECIPE_DIR/scripts/lib/pinned_checkout.py" "$cache" \
    https://huggingface.co/datasets/RoboDojo-Benchmark/RoboDojo "$ASSETS_COMMIT"
  git -C "$cache" lfs pull --include='Assets/**' --exclude=''
  for name in Robots Object Material Eval_Layout; do
    [[ -d "$cache/Assets/$name" ]] || { echo "Missing asset directory: $name" >&2; exit 1; }
  done
  if [[ -e "$RD_ROOT/Assets" || -L "$RD_ROOT/Assets" ]]; then
    [[ $(readlink -f "$RD_ROOT/Assets") == "$cache/Assets" ]] || {
      echo 'RoboDojo/Assets already points elsewhere; refusing to replace it.' >&2; exit 2;
    }
  else
    ln -s "$cache/Assets" "$RD_ROOT/Assets"
  fi
  (cd "$RD_ROOT" && "$PYTHON" utils/update_embodiment_config_path.py < /dev/null)
  "$PYTHON" - "$cache/Assets/Robots" "$WORK_ROOT/manifests/generated-asset-configs.json" <<'PY'
from pathlib import Path
import hashlib, json, sys
root, output = map(Path, sys.argv[1:])
items = []
for template in sorted(root.rglob('*_tmp.yml')):
    generated = template.with_name(template.name.replace('_tmp.yml', '.yml'))
    if not generated.is_file():
        raise SystemExit(f'Missing generated config for {template.name}')
    items.append({'template': str(template.relative_to(root)),
                  'generated': str(generated.relative_to(root)),
                  'sha256': hashlib.sha256(generated.read_bytes()).hexdigest()})
output.write_text(json.dumps({'generated_configs': items, 'note': 'Generated for this work directory; regenerate after relocation.'}, indent=2) + '\n')
PY
  record_manifest
}

doctor() {
  need_runtime
  (cd "$RD_ROOT" && bash scripts/robodojo.sh doctor --skip-conda --skip-isaac)
  # Separate import checks replace only the doctor's conda-specific checks.
  "$PYTHON" - <<'PY'
from importlib.metadata import version
from importlib.util import find_spec
assert find_spec('isaaclab') is not None, 'IsaacLab module is not installed'
from curobo.batch_motion_planner import BatchMotionPlanner, MotionPlannerCfg
from curobo.inverse_kinematics import InverseKinematics, InverseKinematicsCfg
from curobo.motion_planner import MotionPlanner
from curobo.types import ToolPoseCriteria
for name in ('isaacsim', 'isaaclab', 'torch', 'numpy', 'websockets'):
    print(name, version(name))
print('ROBODOJO_RUNTIME_IMPORTS_PASS')
PY
  "$POLICY_ENV/bin/python" -c 'from client_server.ws.model_server import PolicyServer; from XPolicyLab.policy.demo_policy.model import Model; print("DEMO_POLICY_IMPORTS_PASS")'
}

smoke() {
  dc_check_stack
  dc_require_eula
  need_runtime
  [[ -x "$POLICY_ENV/bin/python" && -d "$RD_ROOT/Assets" ]] || {
    echo 'Run dependencies and assets first.' >&2; exit 2;
  }
  local task=${TASK:-stack_bowls} gpu=${GPU_ID:-0} port out run_id result_path rc
  SMOKE_POLICY_PID=''
  [[ "$task" =~ ^[A-Za-z0-9_]+$ && "$gpu" =~ ^[0-9]+$ ]] || { echo 'Invalid task or GPU index.' >&2; exit 2; }
  run_id=${SMOKE_RUN_ID:-robodojo_smoke_$(date -u +%Y%m%dT%H%M%SZ)_$$}
  [[ "$run_id" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo 'Invalid SMOKE_RUN_ID.' >&2; exit 2; }
  out="$WORK_ROOT/results/$run_id"
  result_path="$RD_ROOT/eval_result/RoboDojo/$task/demo_policy/arx_x5/0_ckpt_name=demo,action_type=ee/$run_id/_result.json"
  [[ ! -e ${result_path%/_result.json} ]] || { echo 'Simulator result directory already exists; choose a new SMOKE_RUN_ID.' >&2; exit 2; }
  dc_new_run_dir "$out"
  port=$("$POLICY_ENV/bin/python" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
  export ROBODOJO_RUN_ID="$run_id" EVAL_NUM=1 EVAL_ENV_TYPE=sim
  export ROBODOJO_MAX_BASH_RETRIES=1 ROBODOJO_FATAL_RESTART_COUNT=0
  export PROBE_OUTPUT_DIR="$out" PROBE_HELPER_DIR="$RECIPE_DIR/scripts/lib"
  # Instrument observations only; the official demo policy's actions are unchanged.
  cat > "$out/demo_policy_probe.py" <<'PY'
import json
import os
import sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, os.environ['PROBE_HELPER_DIR'])
from camera_evidence import REQUIRED_ARX_CAMERAS, camera_name_from_key, complete_camera_set, require_complete_camera_set
import XPolicyLab.policy.demo_policy.model as demo
import setup_policy_server

output = Path(os.environ['PROBE_OUTPUT_DIR'])
captured = False
original_update = demo.Model.update_obs

def arrays(value, key='obs'):
    if isinstance(value, dict):
        for name, child in value.items():
            yield from arrays(child, key + '/' + str(name))
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            yield from arrays(child, key + '/' + str(index))
    elif isinstance(value, np.ndarray) and value.ndim == 3 and value.shape[-1] in (3, 4):
        if value.shape[0] >= 16 and value.shape[1] >= 16:
            yield key, value

def capture(self, obs):
    global captured
    if not captured:
        frames = []
        pixels_by_camera = {}
        for key, pixels in arrays(obs):
            name = camera_name_from_key(key)
            if name not in REQUIRED_ARX_CAMERAS:
                continue
            rgb = pixels[..., :3]
            if not np.isfinite(rgb).all() or float(np.std(rgb, axis=(0, 1)).max()) == 0:
                continue
            if rgb.dtype != np.uint8:
                rgb = np.clip(rgb * (255 if float(np.max(rgb)) <= 1 else 1), 0, 255).astype(np.uint8)
            index = REQUIRED_ARX_CAMERAS.index(name)
            filename = f'robodojo_camera_{index}.png'
            pixels_by_camera[name] = rgb
            frames.append({'key': key, 'shape': list(rgb.shape), 'std': float(np.std(rgb)),
                           'spatial_std': float(np.std(rgb, axis=(0, 1)).max()),
                           'min': int(rgb.min()), 'max': int(rgb.max()), 'file': filename})
        # Keep trying subsequent observations until every configured view is valid.
        # Save one complete observation, never a mixture accumulated across steps.
        if complete_camera_set(frames):
            frames = require_complete_camera_set(frames)
            for frame in frames:
                name = camera_name_from_key(frame['key'])
                Image.fromarray(pixels_by_camera[name]).save(output / frame['file'])
            (output / 'camera-observations.json').write_text(json.dumps(frames, indent=2))
            captured = True
            print('ROBODOJO_CAMERA_OBSERVATIONS_CAPTURED', len(frames), flush=True)
    return original_update(self, obs)

demo.Model.update_obs = capture
setup_policy_server.main(setup_policy_server.parse_args_and_config())
PY
  (
    cd "$RD_ROOT"
    exec env CUDA_VISIBLE_DEVICES='' "$POLICY_ENV/bin/python" "$out/demo_policy_probe.py" \
      --config_path "$RD_ROOT/XPolicyLab/policy/demo_policy/deploy.yml" \
      --host 127.0.0.1 --port "$port" --overrides bench_name=RoboDojo task_name="$task" \
      ckpt_name=demo env_cfg_type=arx_x5 seed=0 policy_name=demo_policy action_type=ee
  ) > "$out/policy-server.log" 2>&1 &
  SMOKE_POLICY_PID=$!
  cleanup_policy() {
    [[ -z "${SMOKE_POLICY_PID:-}" ]] || {
      kill "$SMOKE_POLICY_PID" 2>/dev/null || true
      wait "$SMOKE_POLICY_PID" 2>/dev/null || true
    }
  }
  trap cleanup_policy EXIT
  "$POLICY_ENV/bin/python" - "$port" "$SMOKE_POLICY_PID" <<'PY'
import os, socket, sys, time
port, pid = map(int, sys.argv[1:])
for _ in range(300):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        raise SystemExit('Demo policy exited; inspect policy-server.log')
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.2):
            break
    except OSError:
        time.sleep(0.2)
else:
    raise SystemExit('Demo policy did not start within 60 seconds')
PY
  printf 'RoboDojo smoke: task=%s gpu=%s output=%s\n' "$task" "$gpu" "$out"
  if (cd "$RD_ROOT" && timeout --signal=TERM --kill-after=15s "${SMOKE_TIMEOUT_S:-900}" \
      bash scripts/eval_policy.sh --root_dir "$RD_ROOT" --task_name "$task" --env_cfg_type arx_x5 \
      --device_id "$gpu" --policy_name demo_policy --port "$port" --protocol ws \
      --policy_server_url "ws://127.0.0.1:$port" --additional_info 'ckpt_name=demo,action_type=ee' \
      --seed 0 --host 127.0.0.1) > "$out/simulator.log" 2>&1; then
    rc=0
  else
    rc=$?
  fi
  cleanup_policy
  SMOKE_POLICY_PID=''
  trap - EXIT
  [[ "$rc" == 0 ]] || { echo "Simulator failed: exit $rc; see $out/simulator.log" >&2; return "$rc"; }
  "$PYTHON" - "$result_path" "$out" "$RECIPE_DIR/scripts/lib" <<'PY'
import json, shutil, sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, sys.argv[3])
from camera_evidence import REQUIRED_ARX_CAMERAS, require_complete_camera_set
result, output = map(Path, sys.argv[1:3])
data = json.loads(result.read_text())
assert int(data.get('eval_time', 0)) >= 1, 'No completed simulator episode'
frames = json.loads((output / 'camera-observations.json').read_text())
frames = require_complete_camera_set(frames)
for frame in frames:
    with Image.open(output / frame['file']) as image:
        pixels = np.asarray(image)
        assert list(pixels.shape) == frame['shape'], 'Saved camera image shape mismatch'
        assert float(np.std(pixels, axis=(0, 1)).max()) > 0, 'Saved camera view is blank'
shutil.copy2(result, output / '_result.json')
summary = {'pipeline_pass': True, 'completed_episodes': int(data['eval_time']),
           'camera_frames': frames, 'policy': 'official demo_policy, fixed pose/gripper commands, no learned model',
           'policy_kind': 'official_fixed_action_demo', 'external_model_api_used': False,
           'fixed_actions_per_response': 2, 'required_camera_names': list(REQUIRED_ARX_CAMERAS),
           'task_success_is_not_required': True, 'source_result': str(result)}
(output / 'smoke-summary.json').write_text(json.dumps(summary, indent=2))
print('ROBODOJO_SMOKE_PASS', json.dumps(summary))
PY
}

record_manifest() {
  {
    printf 'RoboDojo\t%s\nIsaacLab\t%s\ncuRobo\t%s\nXPolicyLab\t%s\nAssets\t%s\n' \
      "$ROBODOJO_COMMIT" "$ISAACLAB_COMMIT" "$CUROBO_COMMIT" "$XPOLICYLAB_COMMIT" "$ASSETS_COMMIT"
    for repo in "$RD_ROOT" "$RD_ROOT/third_party/IsaacLab" "$RD_ROOT/third_party/curobo" "$RD_ROOT/XPolicyLab"; do
      if [[ -e "$repo/.git" ]]; then printf '%s\t%s\n' "$repo" "$(git -C "$repo" rev-parse HEAD)"; fi
    done
  } > "$WORK_ROOT/manifests/robodojo-source-pins.tsv"
  if [[ -x "$PYTHON" && -x "$UV" ]]; then
    "$UV" pip freeze --python "$PYTHON" > "$WORK_ROOT/manifests/robodojo-runtime-freeze.txt"
    "$UV" pip freeze --python "$PYTHON" --exclude-editable > "$WORK_ROOT/manifests/robodojo-runtime-resolved.txt"
  fi
  if [[ -x "$POLICY_ENV/bin/python" ]]; then
    "$UV" pip freeze --python "$POLICY_ENV/bin/python" > "$WORK_ROOT/manifests/demo-policy-freeze.txt"
    "$UV" pip freeze --python "$POLICY_ENV/bin/python" --exclude-editable > "$WORK_ROOT/manifests/demo-policy-resolved.txt"
  fi
}

case "$MODE" in
  checkout) checkout_source ;;
  dependencies) install_dependencies ;;
  assets) install_assets ;;
  doctor) doctor ;;
  smoke) smoke ;;
  manifest) record_manifest ;;
  *) usage >&2; exit 2 ;;
esac
[[ ! -f "$DRIVER_CHECK" ]] || sha256sum --check "$DRIVER_CHECK"
printf 'ROBODOJO_%s_COMPLETE\n' "${MODE^^}"
