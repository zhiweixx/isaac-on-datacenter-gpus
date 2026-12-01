---
name: isaac-datacenter-setup
description: Set up, diagnose, and validate containerized Isaac Sim and RoboDojo on NVIDIA data-center GPUs, including Hopper/Blackwell and Grace/ARM compatibility triage. Use for userspace graphics-library issues and reproducible rendering or simulator smoke tests. Do not use for model training alone or automatic cloud-rental management.
---

# Isaac data-center setup

Produce a reproducible, evidence-backed simulator setup while keeping the host
kernel driver unchanged. A GPU appearing in `nvidia-smi`, a successful package
install, or a process exiting with code zero is not sufficient evidence of working
camera rendering.

## Find the companion repository

This skill can be installed by itself. Do not assume its parent directories contain
the installation scripts or documentation.

Use a checkout supplied by the user or identified by `ISAAC_DC_REPO`. Otherwise,
obtain [isaac-on-datacenter-gpus](https://github.com/zhiweixx/isaac-on-datacenter-gpus)
in an authorized working directory. Inspect its current instructions and record
the checked-out revision before executing scripts. Preserve existing local changes;
do not reset or update an existing checkout just to match a recipe.

The repository supplies executable scripts, version pins and package locks. Read
its `docs/index.md` and the relevant documents below. These paths are relative to
the **companion checkout**, not this installed skill folder.

| Task | Read in the companion checkout |
|---|---|
| Select a hardware/software path | `configs/hardware-matrix.json`, `docs/requirements.md` |
| Provision an authorized container | `docs/deployment.md`, `docs/installation.md` |
| Plan reuse across Slurm or other scheduled allocations | `docs/deployment.md` → Shared compute clusters |
| Diagnose or restore graphics libraries | `docs/graphics-method.md` |
| Install RoboDojo or check an episode | `docs/robodojo.md` |
| Investigate a failed stage | `docs/troubleshooting.md` |
| Prepare evidence for sharing | `docs/validation.md` |

If the checkout is unavailable, the [decision guide](references/decision-guide.md)
still supports inspection and planning. Do not invent a completed installation or
execute a guessed replacement for a missing script.

## Choose the path from observed facts

Inspect the actual node before selecting a profile: allocated GPU model and
devices, MIG state, CPU architecture, container distribution, loaded driver,
CUDA toolchain, Python, Vulkan devices and writable storage. Keep the detailed
inventory private because it may contain identifying information.

The initial validated combination is **H200 NVL, driver 580.196.07, Linux x86_64,
Ubuntu 22.04, and Isaac Sim 5.1**. Read the repository's current matrix; do not
extend this validation to every Hopper or Blackwell machine.

Use `scripts/preflight.py` for the selected GPU, with private output and
`--check-stack` before the installation stages. The current runnable stack is
Hopper compute capability 9.0 on x86_64 Ubuntu 22.04; H100 is experimental.
Blackwell inspection/extraction is distinct from a validated runnable stack.
Do not bypass a preflight incompatibility merely to reuse the H200 commands.

GPU and CPU architecture are separate: a Grace system may be `aarch64`. Do not
run an x86_64 installer on it or reuse a Hopper `sm_90` build for Blackwell. For an
unvalidated target, read [experimental-path guidance](references/decision-guide.md#unvalidated-hardware)
and establish a compatible stack before downloading large benchmark assets.

## Execute in stages

1. **Establish access and boundaries.** Use the authorized node and existing
   permissions. Preserve SSH host-key verification. Work inside the intended
   container, with output under a private work root outside the public checkout.
   This workflow does not authorize new rentals, billing changes, training runs,
   model API spend, or publication of reports.
2. **Record the baseline.** Inspect the loaded kernel driver and graphics
   libraries already exposed by the container runtime. Select one NVIDIA Vulkan
   ICD. Keep renderer and CUDA selection consistent with allocated devices;
   their enumeration can differ.
3. **Install the pinned runtime and run the small camera test.** Use the companion
   scripts and locks. Require real RGB, metric depth, physics motion, and a fresh
   observation after a camera change before downloading the large RoboDojo assets.
   Preserve failures instead of treating a blank image or GPU detection as success.
4. **Test graphics restoration when relevant.** Use the official NVIDIA runfile
   matching the loaded driver **exactly**, verify its published checksum, and invoke
   only `--extract-only`. Never run the kernel-driver installer. Preserve mounted
   and existing libraries. Prefer the verified private loader path for comparison;
   optional container additions must follow the manifest and rollback rules.
5. **Validate RoboDojo.** Pin the repository, submodules and asset revision. Install
   each extension with failures propagated and check both Python environments.
   Run one real simulator episode with the local fixed-action demo policy before
   any requested learned-policy evaluation. No model API key is needed for this
   smoke test.
6. **Finish with evidence and cleanup.** Report exact versions, completed and
   failed checks, limitations, artifact locations, and process state. Stop only
   processes created for the test. Leave the rental and unrelated sessions alone
   unless the user asks to manage them.

Reuse prior authorization; do not add repeated approval questions for work already
requested. If a required next action is outside the authorized scope, explain that
specific requirement and continue independent preparation.

## Scheduled cluster allocations

For Slurm or a similar scheduler, follow the companion deployment guide's general
lifecycle: **Allocate nodes → check drivers → mount existing software/libraries
→ restart workers → resume checkpoint.** Prepare reusable dependencies, assets and
driver-matched graphics bundles on persistent storage; keep mutable caches and
results scoped to the job/node. Respect allocated GPU visibility and the site's
container permissions. Distinguish application checkpoint/resume from restarting
processes and from setup validation. Do not claim that the current scripts provide
a validated scheduler adapter or can prepare everything on a GPU-less login node.

## Interpret the result correctly

- A working baseline means restoration was **not necessary on that host**. A
  private-library comparison proves the extracted route works only when process
  maps confirm those copies were loaded.
- Empty camera buffers can indicate capture scheduling. Use the documented
  Replicator capture fence and inspect the actual renderer/device before concluding
  incompatibility. Do not suppress failures to obtain a pass.
- The demo policy emits fixed commands, not learned decisions. Report pipeline
  completion, task outcome and unstable episodes separately.
- A video's encoding FPS is not measured rendering throughput. A successful
  installation is not a policy benchmark or a claim of official NVIDIA support.

## Keep publication separate from diagnostics

Raw logs, environment dumps, SSH details, GPU UUIDs, hostnames, machine/account
identifiers and local paths stay in the private work root. Do not copy raw logs
into a public repository or assume a token regex makes them safe.

Construct public reports from an explicit allowlist of hardware class, software
versions, source revisions, relevant configuration, check outcomes and
non-identifying metrics. Use `tools/export_report.py`, inspect its output, and
run `tools/privacy_audit.py` on the intended public directory. Inspect media for
identifying overlays and metadata. Follow the user's publication instructions;
never publish credentials, original driver binaries, benchmark assets, or unrelated
session data.
