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

For Slurm and similar schedulers, use this general lifecycle:

**Allocate nodes → check drivers → mount existing software/libraries → restart
workers → resume checkpoint.**

An allocation ending does not require rebuilding the software. Separate reusable
installation files from the processes and temporary state of each job. Use the
site's approved scheduler, storage and GPU container runtime. This is planning
guidance, not an independently validated Slurm/Apptainer/Kubernetes adapter.

### Prepare reusable files once

Keep a pinned container image, source checkouts, Python dependencies, benchmark
assets and extracted graphics bundles on persistent storage visible to the jobs.
Organize graphics bundles by CPU architecture and exact **compute-node kernel
driver version**, not the login node's driver or the container's CUDA toolkit.
Prepare a new matching bundle when that driver changes; do not replace the
administrator-managed host driver.

Login, build or transfer nodes can prepare files where site policy permits.
Use the appropriate allocated resources for heavy builds. Installing packages
into a login node's system directories does not install them on compute nodes.
If jobs lack container-root access, prepare the permitted userspace image before
launching them instead of running the package installer in every allocation.

The current extraction entry point discovers the driver with `nvidia-smi`, and
runtime installation performs GPU preflight. GPU-less preparation therefore
needs a separate build workflow or a short preparation allocation; an explicit
driver-version override is not currently implemented. Do not bypass the
container/root guards to install packages on a shared host.

### Initialize each allocation

1. **Check every allocated node.** Record its architecture, allocated GPUs, MIG
   state, loaded driver and container OS. Select the matching cached graphics
   bundle and confirm that the intended software stack is compatible.
2. **Preserve scheduler device restrictions.** Resolve CUDA and Vulkan device
   selection from the job's allocation. Some current wrappers default to NVML
   GPU index zero and replace `CUDA_VISIBLE_DEVICES`; a cluster launcher must
   choose the allocated device explicitly rather than assuming that default is
   valid on every node. Do not broaden visibility beyond the allocation.
3. **Mount existing software and libraries.** Use stable paths inside the
   container for dependencies and assets. Bind the GPU devices and required
   graphics libraries/data, then select one matching Vulkan ICD. Apptainer's
   `--nv` supplies basic CUDA support; do not assume it supplies every Vulkan or
   OptiX dependency. See the [graphics-method guide](graphics-method.md).
4. **Separate mutable state.** Keep caches, temporary files, generated settings,
   logs and result labels unique to the job/node or explicitly coordinate their
   writers. Shared dependencies and assets can remain read-only. Node-local
   copies and shader caches may need staging or warming again, but the complete
   software stack should not need downloading and installing again.
5. **Restart workers and validate access.** Recreate application services using
   the current allocation's node addresses. Run read-only preflight and an
   appropriately scoped camera check before the requested workload.

The private-prefix helper currently creates SONAME links and rewrites a private
ICD in its staging directory on each invocation. To use a prepared read-only
bundle, an adapted launcher must set the verified loader/ICD paths directly
without invoking that helper. Otherwise, use a writable job-local copy. Do not
run concurrent writers against one shared staging directory. A rootless container
launch must also provide supporting data at the paths the driver expects; the
private library directory alone is not a complete runtime adapter.

### Resume application state

Save completed results and application checkpoints to persistent storage
periodically and before the allocation ends. The application's checkpoint may
need model, optimizer, scheduler, random-number and data/progress state. Requeue
or resubmission starts the batch script again; it does not preserve live process
or GPU memory. Relaunch the workers and use the application's supported resume
mechanism. Unfinished simulator episodes may need restarting unless their state
is explicitly recoverable.

Checkpoint format and scheduler signal handling belong to the application and
site-specific launcher, not this setup skill. Follow the site's submission and
requeue policies when arranging the next allocation.

Only the job processes created for a test should be cleaned up. Do not use broad
process-name kills that can terminate another user's job or an unrelated session.

References: [Slurm batch jobs and requeue behavior](https://slurm.schedmd.com/sbatch.html),
[Apptainer GPU support](https://apptainer.org/docs/user/latest/gpu.html), and
[Apptainer bind paths](https://apptainer.org/docs/user/latest/bind_paths_and_mounts.html).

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
