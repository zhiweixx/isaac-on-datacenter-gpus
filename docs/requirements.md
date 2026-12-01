# Requirements and hardware coverage

## Validated configuration

The following combination completed the camera and RoboDojo smoke tests. These
are observed versions, not a claim that every nearby version is compatible.

| Component | Validated value |
|---|---|
| GPU | NVIDIA H200 NVL, full GPU; MIG disabled |
| GPU count used | One |
| Loaded host driver | 580.196.07, NVIDIA open kernel module |
| CPU/container architecture | Linux x86_64 / amd64 |
| Container OS | Ubuntu 22.04.5 LTS |
| Base image family | `nvidia/cuda:12.8.1-devel-ubuntu22.04` |
| Python | 3.11.17 |
| PyTorch | 2.7.0+cu128 |
| Isaac Sim | 5.1.0.0 |
| IsaacLab | 0.54.3 from the pinned fork, with the recorded dependency-metadata patch |
| RoboDojo | The pinned pre-December-1 stack in [the version config](../configs/isaac51-robodojo.env) |

The NVIDIA image is pinned by its amd64 manifest digest in the configuration and
[deployment example](deployment.md). Python package locks are in `locks/`; the
editable projects have separate Git revision pins.

## What is required versus recommended

**Required for the implemented installation path:**

- A Linux x86_64 Ubuntu 22.04 GPU container with a visible full GPU and working
  `nvidia-smi`.
- Container-root access for Ubuntu packages and the optional missing-library
  installation. This is not a request for host-root access or a privileged container.
- A loaded host driver compatible with the selected software stack. Extracted
  NVIDIA userspace components must match that driver's **exact** version.
- GPU devices and the driver's compute libraries supplied by the container runtime.
  Set `NVIDIA_DRIVER_CAPABILITIES=all` when the container is created to request
  available graphics components too.
- A writable work directory with sufficient space for packages, source, assets,
  caches, and results.
- Access to the required package repositories, NVIDIA downloads, GitHub, and the
  public RoboDojo asset dataset during installation.
- Acceptance of the NVIDIA Omniverse license before using Isaac Sim.

**Planning recommendations, not measured minimums:**

| Resource | Starting allowance for one simulator |
|---|---|
| CPU | About 16 vCPUs |
| System RAM | 64–128 GB |
| Writable disk | About 250 GB |
| Shared memory | A 16 GB allowance in a user-managed Docker container |

Lower CPU/RAM configurations were not benchmarked. Download caches can occupy
substantial disk space: the recorded RoboDojo checkout used roughly 39 GiB for
assets plus 27 GiB in Git LFS storage. Package and shader caches are additional.
The graphics probe itself uses generated primitives and needs none of those robot
assets, so run it first.

One GPU is enough for these compatibility tests. More GPUs do not make an
unsupported driver/renderer combination compatible.

## GPU families and execution status

| Family | CUDA compute capability | Status in this repository |
|---|---:|---|
| H200 NVL | 9.0 | Validated only on the configuration above |
| Other H200 variants | 9.0 | Not independently validated |
| H100 | 9.0 | Experimental use of the Hopper recipe; no H100 result published here |
| B200 / GB200 GPU | 10.0 | Diagnostics and porting guidance only; the full stack is unvalidated |
| B300 / GB300 GPU | 10.3 | Diagnostics and porting guidance only; the full stack is unvalidated |

Compute capability is a CUDA instruction/build target. It is not a rendering
compatibility certificate. NVIDIA lists these capabilities in its
[official GPU table](https://developer.nvidia.com/cuda/gpus).

The bundled installer is gated to the tested **x86_64 Hopper stack**. It does not
silently compile Blackwell workloads for `9.0` or reuse a Hopper package lock as a
validated B200/B300 recipe. Run the read-only preflight without `--check-stack`
to collect information about an experimental platform.

### CPU architecture is a separate decision

The GPU name alone does not identify the host CPU architecture. Grace-based
GB200/GB300 systems can be aarch64. Check `uname -m` before selecting an image,
Python build, NVIDIA runfile, or wheel set. This repository's x86_64 extraction
and installation scripts are not an ARM recipe.

An ARM port must select compatible ARM container images and Isaac distributions,
verify their Python/wheel availability, and establish a separate test report.
Changing an image tag alone does not perform that port.

## Official support and empirical results

NVIDIA's [Isaac Sim requirements](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/installation/requirements.html)
list RTX-class graphics hardware and explicitly exclude GPUs without RT cores,
including H100 and A100. The successful H200 run recorded here is a community
reproduction result, not a change to NVIDIA's support policy.

The pinned Isaac 5.1 stack is retained for reproduction. Its documentation marks
that release as superseded. A different Isaac version is a different stack and
needs compatible RoboDojo/IsaacLab dependencies and new validation; do not replace
the pinned version with `latest` and retain the old validation label.

## Model requirements

Installation, generated-scene testing, and the fixed-action RoboDojo smoke test
need no model API key, trained weights, or paid model call. A task-solving agent
is separate: it can be a local learned policy or an external model service. Its
model, compute, authentication, and evaluation protocol are outside this smoke
test's requirements.
