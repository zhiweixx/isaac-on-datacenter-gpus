# Documentation

This repository provides a reproducible Isaac Sim and RoboDojo installation and
validation workflow for data-center GPUs. Its currently validated configuration
is **H200 NVL, driver 580.196.07, Ubuntu 22.04 x86_64, Isaac Sim 5.1.0**.
H100 and Blackwell entries have different validation status; read the matrix
before selecting a stack.

## Start here

1. [Requirements and hardware coverage](requirements.md): distinguish the tested
   configuration from planning allowances and experimental hardware.
2. [Container and provider setup](deployment.md): obtain a usable GPU container
   without replacing the host driver.
3. [Installation](installation.md): inspect, install, render, then install and
   validate RoboDojo.
4. [Validation and public reports](validation.md): understand what a pass proves
   and produce a report that contains no private machine details.

## Reference guides

| Guide | Use it when |
|---|---|
| [Graphics-library method](graphics-method.md) | CUDA works but graphics libraries are absent, or an extracted-library comparison is required |
| [RoboDojo setup and smoke test](robodojo.md) | Installing the benchmark, its assets, or the local fixed-action policy |
| [Troubleshooting](troubleshooting.md) | An installation phase or camera check fails |
| [Deployment](deployment.md) | Moving between Docker, a container rental, and a shared compute cluster |

The [version config](../configs/isaac51-robodojo.env) holds the stack pins.
The [hardware matrix](../configs/hardware-matrix.json) is machine-readable.
The [runtime configuration example](../configs/runtime.env.example) contains
non-secret tunables. Keep connection details and credentials outside this checkout.

## Scope of the evidence

The published H200 validation covers generated-scene RGB/depth rendering, GPU
rigid-body physics, an extracted-driver comparison, and one real RoboDojo episode.
The episode used a fixed-action demo policy, not a language model. It verifies
that the pipeline runs; it does not establish task-solving performance or training
throughput. See the [sanitized report](../reports/h200-nvl-580.196.07/report.json).

The host already supplied a working graphics stack. Loading the extracted copies
also passed. Those observations demonstrate an operational userspace-library route
on that configuration, not that a missing-library repair was necessary there.
