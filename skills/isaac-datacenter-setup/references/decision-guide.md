# Decision guide

Use this reference when hardware differs from the validated matrix, a rendering
check fails, or a run must become a public report. It works without assuming the
rest of the repository was installed with the skill. Obtain the companion checkout
for executable scripts and current pins.

## Separate three compatibility questions

1. **CUDA compute:** can the allocated device execute the chosen CUDA/PyTorch
   workload? This does not establish Vulkan or camera rendering.
2. **Graphics software:** are matching NVIDIA graphics libraries, the Vulkan ICD,
   shader compiler and OptiX data available to the process? Compute-only driver
   packaging may omit these userspace components.
3. **Simulator behavior:** does this exact Isaac/driver/device combination render
   valid observations and advance the required physics? Official support lists,
   CUDA capability and a Vulkan feature flag do not substitute for this test.

The validated H200 experiment already had a working host-provided graphics stack.
It also passed using independently extracted, checksum-verified copies. Do not
retell that result as repairing missing graphics on that host, or as proof of all
H100/H200/B200/B300 configurations.

## Unvalidated hardware

Inspect both GPU compute capability and CPU instruction-set architecture.
CUDA/PyTorch binaries, extension compilation targets, Isaac packages and
RoboDojo's pinned forks must agree.

- **H100:** shares Hopper compute capability 9.0 with H200, but a different model
  or driver remains an unvalidated combination until the checks pass.
- **B200/GB200:** compute capability 10.0. Verify the selected toolkit and PyTorch
  wheel support that target before compiling extensions.
- **B300/GB300:** compute capability 10.3. Do not force the validated CUDA 12.8 /
  `sm_90` recipe onto it. Establish a matching toolchain and Isaac combination;
  changing one component can invalidate RoboDojo's older pins.
- **Grace/aarch64:** identify the CPU architecture explicitly. The initial public
  installation scripts are x86_64-specific. ARM needs matching NVIDIA packages,
  runfile architecture and an independently validated dependency set.

For an authorized experiment, start with read-only inspection and a small
primitive-scene camera probe on one allocated GPU. Record the experimental
configuration separately. Do not download large assets or declare general
support while an earlier compatibility gate is unresolved.

Primary sources:

- [NVIDIA GPU compute capability](https://developer.nvidia.com/cuda/gpus)
- [Isaac Sim requirements](https://docs.isaacsim.omniverse.nvidia.com/latest/installation/requirements.html)
- [Isaac Sim 5.1 Python installation](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/installation/install_python.html)
- [NVIDIA driver capabilities](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html#driver-capabilities)

## Missing graphics versus a working baseline

`NVIDIA_DRIVER_CAPABILITIES=all` requests libraries the host has available. It
does not supply missing packages or alter the GPU's hardware.

Match the graphics package to the loaded **kernel driver**, not the CUDA toolkit
version from `nvcc`. Do not infer the exact version from a marketplace's “Max CUDA”
label. Verify the official package checksum before extraction.

Preserve runtime-mounted libraries. Conflicting existing content, a driver version
change, an unavailable exact package, or an unexpected architecture requires
inspection; do not overwrite files or substitute a nearby version. A private
loader directory permits a controlled comparison while leaving the mounted stack
in place. Select one NVIDIA Vulkan ICD to avoid duplicate device enumeration.

For an extracted-library result, save the comparison configuration and inspect
the running simulator's loaded library paths. Staged files or a successful copy
do not establish that Isaac used those files.

## Camera failures

| Observation | Interpretation and next check |
|---|---|
| `nvidia-smi` works; no Vulkan device | Inspect ICD selection and matching graphics dependencies. |
| Vulkan detects a device; Isaac rejects it | Record the selected device and startup error; check the version/architecture matrix. |
| Physics advances; camera buffer is empty | Inspect the render product and use the capture fence below. |
| Image is spatially uniform | Inspect pose, lighting and annotator readiness; do not count it as the expected scene. |
| Image/depth is unchanged after camera movement | Check for stale buffers and synchronized capture. |
| RGB/depth and physics pass; demo-policy task fails | Installation may pass; learned task performance has not been tested. |

The validated probe explicitly captures an observation at the current physics time:

```python
rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)
```

This fixed empty annotator buffers without weakening RGB/depth/physics assertions.
It is not a universal fix for unsupported devices. CPU physics can be a separately
labeled diagnostic; do not report a CPU fallback as a GPU-physics pass.

## Installation pitfalls worth preserving

- Pin Git submodules. Upstream `--remote` updates can move them away from recorded
  revisions.
- Fetch an exact historical asset revision before checkout. A shallow clone of
  today's default branch may not contain it.
- Propagate extension-install failures. A shell `find -exec` loop previously
  returned success while core IsaacLab was absent.
- The validated Isaac 5.1 stack uses NumPy 1.26.0. Its FastAPI pin requires Starlette
  below 0.46; the companion recipe records a metadata-only compatibility patch for
  the selected IsaacLab fork.
- Isolate the demo-policy server when its WebSocket dependencies conflict with
  Isaac. Do not upgrade the simulator's dependency set merely to satisfy the server.

## Evidence and public reporting

Keep detailed diagnostics private. Public reporting is a separate transformation,
not a bulk copy of the run folder.

A useful public result identifies the hardware class, CPU architecture, container
OS, software versions and source revisions. State whether the original graphics
stack passed and extracted copies were verified as loaded. Include the checks
actually completed, policy type, task outcome, unstable episodes and limitations.

Exclude SSH endpoints, public/private IP addresses, GPU UUIDs, host/account IDs,
personal names/emails, absolute personal paths, credentials, environment dumps and
raw command logs. Use the companion report exporter, then inspect its output;
export success alone is not a privacy review. Check media for overlays and metadata.

The local demo needs neither API credentials nor trained weights. It emits fixed
end-effector/gripper commands, two per response in the validated configuration.
The recorded 800 steps were simulator control steps, not 800 language-model
decisions. Learned-policy evaluation is a separate workload using the user's
chosen model and authorization.
