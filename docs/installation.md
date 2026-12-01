# Installation workflow

Run these phases inside an existing GPU container. Use
[deployment](deployment.md) to create one and [requirements](requirements.md) to
check whether the pinned stack applies to the hardware.

Run from the root of this repository. The examples use a generic writable work
location; it is separate from the source checkout:

```bash
export WORK_ROOT=/workspace/isaac-datacenter
mkdir -p "$WORK_ROOT/logs"
set -o pipefail
```

`WORK_ROOT` is the canonical setting. The older `WORK_DIR` alias is accepted by
some graphics scripts for compatibility, but new instructions should use
`WORK_ROOT`. Keep the work directory out of Git. It contains machine-specific
paths, diagnostic logs, downloaded software, and large assets.

## Phase 1: prerequisites and preflight

First inspect the basic platform:

```bash
uname -m
cat /etc/os-release
nvidia-smi --query-gpu=index,name,driver_version,mig.mode.current --format=csv
```

If the GPU is absent or the driver cannot be queried, correct the container's GPU
access before installing simulator software. A CUDA image does not install a
host kernel driver.

Install the container's build, loader, diagnostic and image/video dependencies:

```bash
bash scripts/02_isaac_runtime.sh prerequisites "$WORK_ROOT" \
  2>&1 | tee "$WORK_ROOT/logs/prerequisites.log"
python3 scripts/preflight.py --gpu 0 \
  --output "$WORK_ROOT/results/preflight.json" --check-stack
bash scripts/00_inspect.sh
```

The prerequisites phase includes Python tooling, compilers, Git LFS, FFmpeg,
Vulkan utilities, EGL/OpenGL loader packages and the X11 runtime libraries used
by Isaac even in headless mode. It installs no NVIDIA kernel-driver package.

`--check-stack` rejects a platform outside the bundled installer contract.
For B200/B300 or another platform under investigation, omit that flag to obtain
a diagnostic report, then follow [the experimental-platform procedure](deployment.md#experimental-blackwell-and-arm-platforms).
Do not treat a read-only report as permission to apply the Hopper lock files.

## Phase 2: the Python runtime

```bash
bash scripts/02_isaac_runtime.sh runtime "$WORK_ROOT" \
  2>&1 | tee "$WORK_ROOT/logs/isaac-install.log"
```

This creates:

```text
WORK_ROOT/
├── tools/             # checksum-verified uv and managed Python
├── envs/isaac/        # isolated Isaac/PyTorch environment
├── cache/             # reusable download/build caches
├── logs/
├── manifests/         # package versions and driver checksums
└── results/
```

The tested pins include Python 3.11.17, PyTorch 2.7.0+cu128, NumPy 1.26.0 and
`isaacsim[all,extscache]==5.1.0`. The extension-cache packages reduce runtime
extension fetching. See [the central version file](../configs/isaac51-robodojo.env)
and `locks/` for the complete pins.

The installer verifies the uv download checksum and uses bounded HTTP retries.
If a download fails, retain the log and rerun this phase; its cache can avoid
downloading completed packages again. Do not replace pinned versions merely to
make a resolver error disappear. [Troubleshooting](troubleshooting.md) explains
the compatibility fixes included in the recipe.

Before importing or running Isaac, read and accept the
[NVIDIA Omniverse license](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/installation/install_python.html#running-isaac-sim),
then set the required acceptance variables in this shell. A custom SSH launch
may not preserve variables supplied at container creation:

```bash
export ACCEPT_EULA=Y OMNI_KIT_ACCEPT_EULA=YES
```

## Phase 3: record a rendering baseline

Use a new label for each probe. Existing output is rejected so stale images cannot
be mistaken for a new pass:

```bash
RUN_TAG=$(date -u +%Y%m%dT%H%M%SZ)
BASELINE_LABEL="baseline-$RUN_TAG"
bash scripts/04_isaac_smoke.sh "$BASELINE_LABEL" \
  2>&1 | tee "$WORK_ROOT/logs/$BASELINE_LABEL.log"
```

This stage uses no RoboDojo assets or model. Its generated scene contains a floor,
colored objects, and a falling cube. A pass requires all of the following:

- GPU rigid-body dynamics and a cube falling and settling.
- Nonblank RGB and plausible finite metric depth.
- Fresh RGB and the expected depth shift after camera movement.

Read `results/<label>/result.json` and inspect the images. `nvidia-smi`, a successful
Vulkan query, or an initialized Isaac window is not enough. A failed baseline
is useful evidence; classify the error before choosing the next action. Missing
graphics libraries are one possible cause, while failed Python imports, an
unsupported stack, and unsynchronized annotator reads are different causes.

## Phase 4: extract and compare the graphics libraries

```bash
bash scripts/01_graphics_userspace.sh extract
```

This detects the loaded driver version, downloads its matching NVIDIA runfile
and checksum, verifies it, and extracts the selected userspace files into
`WORK_ROOT/nvidia-graphics/<driver-version>/`. It does not install a kernel module.

When container system paths are missing required files, the optional installation
phase adds only those missing files and records them for rollback:

```bash
bash scripts/01_graphics_userspace.sh install
```

The command refuses conflicting existing files or unsafe mounted destinations.
Inspect a refusal; do not resolve it by overwriting runtime-provided libraries.
For a system-path-free diagnostic, the private-path probe can also be used without
this installation phase when the remaining required data files are already
available. See [graphics-method.md](graphics-method.md) for the distinction.

Run the extracted-library comparison:

```bash
EXTRACTED_LABEL="extracted-$RUN_TAG"
bash scripts/05_extracted_graphics_smoke.sh "$EXTRACTED_LABEL" \
  2>&1 | tee "$WORK_ROOT/logs/$EXTRACTED_LABEL.log"
```

This selects a private Vulkan ICD and loader path. A pass also requires the
process's graphics mappings to come from the verified extraction directory.
Simply placing files on disk does not satisfy that check.

If both baseline and extracted-library tests pass, report both. The validated
H200 host was in this category: it already exposed a working graphics stack.

## Phase 5: RoboDojo

After an Isaac camera probe passes:

```bash
bash scripts/03_robodojo.sh checkout "$WORK_ROOT"
bash scripts/03_robodojo.sh dependencies "$WORK_ROOT" \
  2>&1 | tee "$WORK_ROOT/logs/robodojo-dependencies.log"
bash scripts/03_robodojo.sh assets "$WORK_ROOT" \
  2>&1 | tee "$WORK_ROOT/logs/robodojo-assets.log"
bash scripts/03_robodojo.sh doctor "$WORK_ROOT" \
  2>&1 | tee "$WORK_ROOT/logs/robodojo-doctor.log"
```

The source phase checks out exact Git revisions, including submodules. It does
not follow moving submodule branches. The assets phase fetches the exact dataset
revision and `Assets/**` only, then generates local robot configuration paths.
No learned model weights or demonstration dataset are needed.

The dependencies phase installs each IsaacLab extension explicitly, applies the
documented Starlette metadata patch, and checks the simulator and demo-policy
environments separately. A successful subprocess later in an installer must not
hide an earlier failed package.

Run the real one-episode test using the extracted stack selected in Phase 4:

```bash
driver=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | sort -u)
graphics="$WORK_ROOT/nvidia-graphics/$driver"
export LD_LIBRARY_PATH="$graphics${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export VK_ICD_FILENAMES="$graphics/nvidia_icd.private.json"
export VK_DRIVER_FILES="$VK_ICD_FILENAMES"
export XDG_RUNTIME_DIR="$WORK_ROOT/runtime/xdg"
export SMOKE_RUN_ID="smoke-$RUN_TAG"
GPU_ID=0 \
  bash scripts/03_robodojo.sh smoke "$WORK_ROOT" \
  2>&1 | tee "$WORK_ROOT/logs/robodojo-smoke-$RUN_TAG.log"
```

The policy is a local fixed-action stub. A completed episode with saved camera
frames is a pipeline pass even though the policy does not solve the task. Read
[RoboDojo validation semantics](robodojo.md#what-the-demo-episode-does) before
interpreting the outcome.

## Phase 6: record and share

```bash
bash scripts/03_robodojo.sh manifest "$WORK_ROOT"
```

Keep the full work directory private. Export an allowlisted report following
[validation.md](validation.md), inspect it, and run the repository's privacy
audit before publishing. Raw logs, environment dumps, machine identifiers and
download caches do not belong in a public pull request.

## Re-running and changing versions

- Reuse download caches, but use a fresh result label for every camera or episode run.
- The source installer refuses to replace an unexpected dirty checkout.
- Graphics installation has its own manifest; inspect it or use the documented
  rollback before another installation transaction.
- Moving the work directory requires regenerating local asset paths.
- A changed driver, package lock, Isaac version, source revision or asset revision
  is a new configuration. Revalidate it and publish a separate report.
