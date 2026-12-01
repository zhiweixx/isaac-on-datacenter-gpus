# Container and provider setup

The simulator recipe runs inside a GPU container. The host supplies the loaded
NVIDIA kernel driver and GPU device access. The repository configures userspace
inside the container; it does not install a host driver or manage cloud rentals.

Clone the repository on the workstation/host before the Docker example below.
For an already-running rental, clone inside its container. If that minimal
container lacks Git, install only the acquisition prerequisites first:

```bash
apt-get update
apt-get install -y --no-install-recommends git ca-certificates
git clone https://github.com/zhiweixx/isaac-on-datacenter-gpus.git
cd isaac-on-datacenter-gpus
```

These commands are for container-root, not instructions to alter a shared host.

## User-managed Docker

This example assumes Docker and the NVIDIA Container Toolkit already work on the
host. Run it from the repository root on an x86_64 machine:

```bash
mkdir -p work
docker run --rm -it --gpus '"device=0"' --shm-size=16g \
  -e NVIDIA_DRIVER_CAPABILITIES=all \
  -e ACCEPT_EULA=Y -e OMNI_KIT_ACCEPT_EULA=YES \
  -v "$PWD:/opt/isaac-dc:ro" \
  -v "$PWD/work:/workspace/isaac-datacenter" \
  nvidia/cuda:12.8.1-devel-ubuntu22.04@sha256:6617a625f4090c76c545a0e7d63f2e441718ef9af7f4efe7dd1242a29e289fd7 \
  bash
```

Inside the container:

```bash
cd /opt/isaac-dc
export WORK_ROOT=/workspace/isaac-datacenter
```

Then follow [installation.md](installation.md). The source mount can be read-only;
downloads, environments, patches to downloaded third-party source, logs and results
are written under `WORK_ROOT` instead. The `work` directory persists after the
example container exits. No extra public application port is needed for the local
demo-policy smoke test.

The image's CUDA toolkit version and the host's NVIDIA driver version are
different facts. The image cannot replace the host driver. NVIDIA's
[Container Toolkit documentation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html)
describes GPU visibility and graphics capability injection.

## Vast.ai or another container rental

For the tested installation shape, select:

| Field | Value |
|---|---|
| Image | `nvidia/cuda:12.8.1-devel-ubuntu22.04` |
| Version selection | Fixed tag; not an automatic/latest selection |
| CPU architecture | x86_64 / amd64 |
| Launch method | SSH / interactive shell |
| Writable disk | Approximately 250 GB as a planning allowance |
| Initial workload | One full GPU and one simulator |

Container environment variables:

```text
NVIDIA_DRIVER_CAPABILITIES=all
ACCEPT_EULA=Y
OMNI_KIT_ACCEPT_EULA=YES
```

Leave the on-start action minimal while inspecting a new machine. Copy or clone
the repository into the container and use the same phase commands. Do not put a
private key, API token, connection hostname, or account identifier into a shared
template or this repository.

Vast-specific details, checked against its published documentation:

- Ordinary rentals are already Docker containers; Docker-in-Docker is unsupported.
  Install the Python runtime directly inside the rental rather than attempting a
  nested `docker run`.
- SSH launch replaces an image's entrypoint. It is not equivalent to executing
  the image's original application startup command.
- The template's Docker Options field accepts environment variables and ports;
  arbitrary flags such as `--user`, `--privileged`, `--network=host` and
  `--shm-size` should not be assumed to work there.
- Shared memory and baseline CPU/RAM allocations are provider-controlled and
  depend on the GPU allocation. Check the allocated resources, not only the
  physical host's total memory/core count.
- Disk allocation is selected at creation. Size it for assets and caches.
- Custom environment variables may not appear automatically in an SSH session.
  Export the specific required variables when running the commands; do not copy
  every environment variable into a public log or file.

Sources: [template settings](https://docs.vast.ai/guides/templates/template-settings),
[Docker environment](https://docs.vast.ai/guides/instances/docker-environment),
[instance FAQ](https://docs.vast.ai/guides/reference/faq/instances).

The official Isaac Sim image is another possible starting point, but its default
user and entrypoint behavior differ from this plain CUDA-image recipe. The tested
Python installation path avoids depending on an unverified cloud-specific wrapper
around that image.

## Shared compute clusters

Use the site's approved scheduler and GPU container runtime. This project does
not supply an independently validated Slurm/Apptainer/Kubernetes adapter.

Before adapting the recipe, establish:

1. Which CPU architecture, GPU allocation, driver and container OS the job sees.
2. How the site exposes GPU devices and userspace graphics libraries to containers.
3. Whether a prebuilt image is required because runtime container-root is unavailable.
4. A sufficiently large writable work/cache location and permitted network access.
5. How the job's CUDA device visibility maps to Vulkan's device selection.

If runtime package installation is disallowed, build the permitted userspace image
outside the job and retain the same pins. Run read-only preflight and the camera
probe in the allocated job before a benchmark. The system-library installation
script's container/root guards are intentional; do not bypass them to modify a
shared host. A private loader-prefix test can help diagnose graphics libraries,
but still depends on GPU access and compatible supporting data.

Only the job processes created for a test should be cleaned up. Do not use broad
process-name kills that can terminate another user's job or an unrelated session.

## Experimental Blackwell and ARM platforms

The implemented full-stack installer is Hopper/x86_64. B200/B300 and ARM systems
need a new validated configuration rather than a renamed H200 profile.

For a port:

1. Record the GPU model, compute capability, CPU architecture, driver version,
   container OS, and MIG/full-GPU status with read-only preflight.
2. Choose an Isaac/RoboDojo/IsaacLab combination explicitly. Verify package and
   container availability for the CPU architecture; do not substitute `latest`
   while retaining the old source/dependency claims.
3. Match the CUDA compiler and PyTorch build to the actual GPU. B200/GB200 has
   compute capability 10.0; B300/GB300 has 10.3. Check the compiler's advertised
   targets and PyTorch's supported architectures before building cuRobo.
4. Change build targets only when the selected toolchain supports them. Compiling
   a Blackwell extension for the Hopper default `9.0` is not a port. Changing
   `TORCH_CUDA_ARCH_LIST` alone does not fix incompatible binary wheels.
5. Extract only driver libraries for the actual CPU architecture and exact loaded
   driver. The current x86_64 runfile script is not an aarch64 installer.
6. Repeat baseline and extracted-library RGB/depth/physics checks, then one real
   RoboDojo episode. Keep failed attempts as private diagnostics.
7. Submit an allowlisted report and a separate stack/configuration change. A B200
   result does not validate B300, and an x86_64 result does not validate Grace ARM.

Useful local diagnostics when the corresponding tools are installed:

```bash
uname -m
nvcc --list-gpu-arch
python -c 'import torch; print(torch.__version__); print(torch.cuda.get_arch_list()); print(torch.cuda.get_device_capability(0))'
```

The NVIDIA [compute-capability table](https://developer.nvidia.com/cuda/gpus)
identifies the hardware targets. Rendering support and the whole simulator stack
must still be validated separately.
