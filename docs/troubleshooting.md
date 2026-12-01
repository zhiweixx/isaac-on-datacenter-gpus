# Troubleshooting

Keep each attempt in a new result directory and preserve its exit code and log.
Start with the earliest failing phase. A successful later subprocess does not
erase an earlier failure.

## GPU access and preflight

### `nvidia-smi` fails or the allocated GPU is absent

This precedes Isaac and graphics-library restoration. Check the job/container's
GPU allocation and NVIDIA runtime configuration. An installed CUDA toolkit does
not supply GPU device access or a host kernel module. If the container cannot
start at all, its in-container scripts cannot fix the container-runtime failure;
use the provider or site's supported diagnostic path.

### `--check-stack` rejects the machine

Read the diagnostic reason. The bundled runtime is gated to the declared
Hopper/x86_64/Ubuntu 22.04/full-GPU contract. An H100 may be an experimental use of
the same stack, while B200/B300 and ARM require a port. Do not suppress the gate
and then label the run as the validated H200 configuration. See
[experimental deployment](deployment.md#experimental-blackwell-and-arm-platforms).

### A marketplace says “Max CUDA 13.0”

That label is not the exact kernel-driver version. Query the running allocation
with `nvidia-smi`. The extraction script uses the exact driver release and refuses
a guessed replacement package.

## Driver and Vulkan diagnostics

### CUDA works, but Vulkan reports no NVIDIA device

Inspect the selected ICD, driver capability injection and library loader paths.
The expected device must be the NVIDIA GPU, not Mesa `llvmpipe`. A software
renderer can generate pixels but does not validate this GPU-rendering route.

```bash
bash scripts/00_inspect.sh
```

Keep its raw output private. If graphics components are genuinely absent, use
the exact-version extraction procedure in [graphics-method.md](graphics-method.md).

### Duplicate GPUs or a hang at the first frame

Inspect `/etc/vulkan/icd.d` and `/usr/share/vulkan/icd.d`. More than one NVIDIA
ICD can enumerate the same hardware. Select one verified ICD through both
`VK_ICD_FILENAMES` and `VK_DRIVER_FILES`.

Also distinguish CUDA's visible-device ordinals from Vulkan's device ordering.
Compare physical device identity locally when necessary, but omit UUIDs and bus
identifiers from public reports. Start with the validated GPU-0 probe before
changing multi-GPU placement.

### NVIDIA package or checksum is unavailable

Do not substitute a neighboring driver release or execute an unverified runfile.
Confirm the exact loaded version and the official download location. The script
downloads and verifies the package before extracting it. It does not use the
runfile to install a host driver.

### Installation refuses an existing file or mounted path

The script preserves those paths intentionally. Compare the existing version and
the staged receipt. A private loader-prefix test can avoid replacing system
libraries, subject to the supporting data-file requirements. If the container is
inconsistent, reproduce in a clean container rather than overwriting runtime
mounts or changing the host driver.

### An installation manifest already exists

Inspect its state and recorded additions. If a repeat transaction is needed, use
the script's `rollback` action. Rollback removes only unchanged additions owned
by that manifest. Do not delete every NVIDIA library or manually remove a mounted
file to clear the state.

## Python and source installation

### Large NVIDIA wheel downloads time out

Reuse the same work directory so completed cache entries remain available. The
recipe includes bounded retries and these adjustable defaults:

```bash
export UV_HTTP_TIMEOUT=600
export UV_HTTP_RETRIES=5
export UV_CONCURRENT_DOWNLOADS=4
```

If repeated attempts make no progress, inspect the failing URL and network access
instead of retrying indefinitely. Do not publish signed URLs, proxy credentials,
or authentication headers from a download log.

### NumPy resolution fails

The selected Isaac Sim 5.1 kernel pins NumPy **1.26.0**. A nearby patch version
such as 1.26.4 is not equivalent to that exact metadata requirement. Use the
provided lock/configuration; do not force an incompatible install.

### `isaaclab` is missing despite an installer exit code of zero

The pinned upstream shell installer can hide a failed package inside a
`find -exec` loop. The repository's explicit extension-install loop propagates
errors and verifies the core distribution. Inspect the first resolver/build
failure in the dependency log rather than assuming every extension installed.

### Starlette/FastAPI conflict

Isaac Sim 5.1 pins FastAPI 0.115.7, which requires Starlette below 0.46. The pinned
IsaacLab requested 0.49.1. The recorded metadata-only patch selects 0.45.3 and is
applied only to the expected pinned source declaration. No simulator or controller
code is changed. See [dependency alignment](robodojo.md#environments-and-dependency-alignment).

If another source revision has different requirements, investigate that stack
rather than applying the same text replacement blindly.

### WebSocket version conflict

The simulator keeps `websockets==12.0`; the demo-policy server needs a newer
version. They run in separate virtual environments. Do not merge the policy
server dependencies into the Isaac environment to simplify one command.

### Omniverse import-order warnings

Runtime extension imports need a running `SimulationApp`. In a standalone test,
create that application before importing the camera, world and other Omniverse
runtime modules. A metadata check is not a substitute for starting the runtime.

## Rendering and physics checks

### The cube moves, but RGB/depth are empty

Physics and camera rendering are different checks. In the initial H200 probe,
advancing the physics/render loop alone did not guarantee that the annotators
had produced observations. The corrected test uses an explicit capture fence:

```python
rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)
```

This is a documented [Isaac Replicator capture pattern](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/replicator_tutorials/tutorial_replicator_isaac_snippets.html).
If it still returns empty data, inspect the active GPU, render product, camera
configuration and renderer errors. Do not accept an initialized engine or a
moving rigid body as proof of a working camera.

### RGB is constant or depth is implausible

Inspect the saved image, camera pose, scene scale, lighting, clipping planes and
the selected depth annotator. The test checks spatial image variation and metric
depth, then moves the camera to reject stale buffers. Do not relax the thresholds
simply to produce a pass on an empty image.

### Headless display or unselected-GPU warnings appear

GLFW/display warnings occurred in the successful headless run. Warnings about
unselected devices can also appear when CUDA visibility is restricted. They are
not automatically fatal, but neither are all warnings harmless: inspect the
selected device and require the full image/depth/physics checks to pass.

### CUDA graph capture fails during startup

Check the first CUDA error and initialization ordering. PEAR's runtime explicitly
waits for asynchronous OptiX denoiser initialization before taking an episode,
because device synchronization can interfere with a concurrent graph capture.
That is a useful diagnostic clue, not a universal explanation for graph errors
or an extra patch applied to every run here. See
[PEAR's runtime implementation](https://github.com/mit-han-lab/pear/blob/b8dbee647068c3e5bfec389e7236d0b29174e6ef/pear/envs/robodojo/kit_runtime.py).

## Assets and episode outcomes

### Asset directories exist but scenes cannot load

Confirm the pinned Git revision and the Git LFS download. Small text pointers are
not meshes or textures. Read the asset-phase log before retrying the simulator.
For a historical asset revision, fetch that revision explicitly; shallow-cloning
the current main branch and checking out an unfetched historical SHA is insufficient.

### Robot paths refer to an old installation location

Regenerate local asset paths by rerunning the assets phase in the intended work
directory. The path updater expands templates into machine-local configurations.
Do not commit those absolute paths into a shared recipe.

### The episode says “failure” although the smoke test passes

That is expected for the fixed-action demo. The tested outcome was one completed
episode, zero task successes, one task failure, and zero unstable episodes.
The smoke checks the simulator and observation/policy transport. A learned policy
is required for a capability evaluation.

### A run times out or leaves a process behind

Preserve its result directory and inspect the simulator/policy logs. Use a fresh
run identifier for a retry. Stop only the specific processes created for that
attempt; do not use broad process-name kills on shared compute. A timeout is not
a completed episode and must not be recorded as a smoke pass.
