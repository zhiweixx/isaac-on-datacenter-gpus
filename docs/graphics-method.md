# Exact-driver userspace graphics libraries

The method follows [PEAR's graphics extraction code](https://github.com/mit-han-lab/pear/blob/b8dbee647068c3e5bfec389e7236d0b29174e6ef/scripts/install/sim/robodojo/install.sh).
It addresses a specific deployment gap: a container can have functional CUDA
while lacking the NVIDIA userspace libraries and data files used by Vulkan,
EGL, OpenGL, RTX and OptiX.

## The layers involved

| Layer | Location and role | This recipe |
|---|---|---|
| GPU hardware | The physical accelerator | Does not add hardware features |
| NVIDIA kernel module | Loaded by the host OS | Queries and checks it; never replaces it |
| Compute userspace/device access | Supplied to the container by its runtime | Must already be functional |
| Graphics userspace and data | Driver libraries, Vulkan ICD, OptiX data | Verifies, extracts, and optionally adds missing container files |
| Isaac renderer and sensors | The selected Isaac software stack | Validates actual RGB/depth output |

`NVIDIA_DRIVER_CAPABILITIES=all` asks the container runtime to expose the host's
available driver capabilities. It does not manufacture files absent from a
compute-only host installation. NVIDIA documents `graphics` as the capability
for OpenGL, EGL and Vulkan in its [Container Toolkit guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html#driver-capabilities).

Installing a CUDA toolkit also does not provide the host's graphics driver stack.

## 1. Identify the exact driver

```bash
nvidia-smi --query-gpu=name,driver_version --format=csv
```

Use the version of the loaded driver, not the toolkit version printed by `nvcc`,
the maximum CUDA compatibility label in a marketplace, or a guessed branch.
The scripts reject ambiguous driver versions. Userspace libraries from a different
driver release are not substituted.

## 2. Verify and extract the NVIDIA runfile

```bash
export WORK_ROOT=/workspace/isaac-datacenter
bash scripts/01_graphics_userspace.sh extract
```

The script downloads the exact version's Linux x86_64 runfile and published
SHA-256 file from NVIDIA. After verification it invokes `--extract-only`, then
copies only selected userspace artifacts into the private staging directory.

| Component | Examples |
|---|---|
| GLX/EGL/OpenGL | `libGLX_nvidia`, `libEGL_nvidia`, `libnvidia-glcore`, `libnvidia-eglcore` |
| Shader/compiler support | `libnvidia-glvkspirv`, `libnvidia-gpucomp` |
| RTX/OptiX | `libnvidia-rtcore`, `libnvoptix`, `nvoptix.bin` |
| Additional dependencies | `libnvidia-glsi`, `libnvidia-tls`, `libnvidia-ngx`, `libnvidia-api.so.1` |
| Vulkan discovery | `nvidia_icd.json` |

The receipt records the package source, driver version, PEAR reference revision
and hashes of the staged files. The scripts do not run the NVIDIA installer in
installation mode, install a driver package with apt, load a module, reboot the
host, or alter host GPU allocation.

## 3. Choose how to expose the files

### Optional missing-file installation inside the container

```bash
bash scripts/01_graphics_userspace.sh install
```

This requires container-root access and a recognized container. It preserves
existing libraries, refuses conflicts, and does not overwrite runtime-mounted
paths. New files and SONAME links are tracked in an installation manifest.
`ldconfig -X` refreshes the loader cache without silently rewriting other links.

This phase also supplies fixed-location data files such as `nvoptix.bin` when
they are missing. A library search-path override alone does not necessarily
replace every fixed-location data dependency.

### Private-path comparison

```bash
bash scripts/05_extracted_graphics_smoke.sh extracted-comparison
```

This helper verifies the staged hashes, creates private SONAME links, and writes
an ICD whose library path points directly to the extracted GLX library. It sets
the private directory first in `LD_LIBRARY_PATH` and selects that ICD through
both `VK_ICD_FILENAMES` and `VK_DRIVER_FILES`.

The camera probe records loaded graphics paths from `/proc/self/maps` and requires
them to resolve under the private staging directory for this test. That prevents
a false conclusion where the extracted files merely exist but the original system
libraries did the rendering.

The private-path route does not replace container system files. It was validated
on a host that already supplied the supporting graphics data. On a compute-only
container, missing fixed-location data may still require the optional installation
phase above.

## One Vulkan ICD

Use one verified NVIDIA ICD at a time. Loading NVIDIA ICDs from both `/etc` and
`/usr/share` can enumerate the same device twice and interfere with initialization.
Selecting both environment variables to the same ICD makes the intended choice
explicit. Do not select a Mesa software ICD when claiming NVIDIA GPU rendering.

CUDA's visible-device ordinals and Vulkan's physical-device ordering can differ.
The camera wrapper selects the requested NVML/Vulkan index, resolves its UUID for
CUDA visibility, and uses logical CUDA device 0 within that filtered process.
The empirical test used GPU 0; other indices have not been independently validated.
For a different allocation, inspect the selected device and its runtime mapping
rather than assuming an ordinal means the same thing in both APIs. Keep the UUID
private when sharing a report.

## Rollback

```bash
bash scripts/01_graphics_userspace.sh rollback
```

Rollback removes only additions whose current contents or link targets still
match the recipe's manifest. It preserves subsequently changed or mounted paths
and reports conflicts. It does not uninstall the host driver or indiscriminately
remove NVIDIA libraries.

Use a disposable container when investigating a conflicting library installation.
Changing the loaded host kernel driver is outside this recipe.

## Interpreting the H200 result

On the validated H200 NVL host, all PEAR-listed graphics artifacts already matched
the full driver package except one absent file, `libnvidia-api.so.1`. The original
stack passed after that addition was rolled back. The extracted-copy comparison
also passed, and the real RoboDojo simulator loaded those extracted copies.

This establishes that the userspace route is operational on the recorded
configuration. It does not establish that the added file enabled rendering,
that graphics-library extraction creates RT cores, or that the same behavior is
guaranteed on another driver or GPU. The renderer's internal ray-tracing
implementation was not profiled.
