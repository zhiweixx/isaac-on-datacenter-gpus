# RoboDojo setup and smoke test

RoboDojo is installed only after a standalone Isaac camera test passes. This
keeps a large asset download and additional dependencies from obscuring a basic
graphics compatibility problem.

## Pinned sources

The recipe records an exact pre-December-1 RoboDojo snapshot and its gitlinks:

| Component | Revision |
|---|---|
| RoboDojo | `c3af1ac6ad7302c0c09d17f4b050fd3a5c68c921` |
| IsaacLab fork | `afca7b09d60d8beb9c1cb28b43066499940b969b` |
| cuRobo fork | `d17b54ce32cba095c0b000c4c58777075d11de0e` |
| XPolicyLab | `5d0be1499634d3176258c8f2e31f5fe816497b0a` |
| RoboDojo asset dataset | `35ab585879d4fa4349b752923c2575ae8e4be599` |

The executable pins live in [the version config](../configs/isaac51-robodojo.env).
These are this repository's tested pins, not a claim that PEAR published its
complete production image or used exactly this benchmark revision.

```bash
export WORK_ROOT=/workspace/isaac-datacenter
bash scripts/03_robodojo.sh checkout "$WORK_ROOT"
```

The script initializes recorded gitlinks instead of following remote submodule
branches. It checks origins/revisions and refuses to replace unexpected local
changes. Do not replace this operation with `git submodule update --remote` in a
reproduction run.

## Environments and dependency alignment

```bash
bash scripts/03_robodojo.sh dependencies "$WORK_ROOT"
```

The simulator reuses `envs/isaac`; a second large Torch/Isaac installation is not
created. A small `envs/demo-policy` environment runs the WebSocket policy server.
That separation accommodates XPolicyLab's newer WebSocket dependency while the
Isaac environment retains `websockets==12.0`.

The pinned IsaacLab has a dependency-metadata conflict:

```text
Isaac Sim kernel 5.1.0.0 → FastAPI 0.115.7 → Starlette >=0.40,<0.46
Pinned IsaacLab setup.py → Starlette 0.49.1
```

The recipe changes only IsaacLab's Starlette declaration to `0.45.3`, the version
compatible with this Isaac stack. The patch is recorded in a manifest. Simulator,
controller and policy implementations are not altered by that patch.

Each editable IsaacLab extension is installed explicitly. The upstream shell
walk could report success after one package failed; this recipe propagates that
failure and verifies the core distribution. Both Python environments must pass
`uv pip check`. Do not suppress dependency resolution with a blanket `--no-deps`.

## Assets and local paths

```bash
bash scripts/03_robodojo.sh assets "$WORK_ROOT"
```

The downloader fetches the exact historical dataset revision before checking it
out, selects `Assets/**`, and completes the Git LFS download. It does not download
training demonstrations or learned-model checkpoints. Merely seeing an asset
directory is not enough; LFS pointers must be replaced by actual content.

The assets include robot descriptions, objects, materials and evaluation layouts.
The initial validation used roughly 39 GiB of checked-out assets and 27 GiB of
LFS storage. Keep sufficient free space for software and shader caches too.

The official path updater expands asset-path templates into local robot YAML
configurations. Run it again after moving the installation. Those generated paths
belong in the local work directory, not in a public source commit or report.
`manifests/generated-asset-configs.json` records the generated configuration names
and hashes; it does not rely on a Git diff that can miss ignored generated files.

## Environment checks

```bash
bash scripts/03_robodojo.sh doctor "$WORK_ROOT"
```

This uses the official asset/configuration checks with Conda-specific checks
disabled, then verifies the virtual environments and relevant modules directly.
The real simulator smoke test is still required: static package checks cannot
establish camera or GPU execution.

## What the demo episode does

The [official demo policy](https://github.com/XPolicyLab/XPolicyLab/blob/5d0be1499634d3176258c8f2e31f5fe816497b0a/policy/demo_policy/model.py)
is a fixed-action Python stub. It has no learned weights and makes no external
model request. In the tested end-effector mode it returns two fixed command
dictionaries per policy response: zero position, identity orientation, and zero
gripper values for each arm. These are dummy setpoints; they should not be
described as a guarantee that the physical robot remains motionless.

The validated run had 400 local policy responses and 800 observations/control
steps. It reached the task's step limit. The policy server communicates with the
simulator over loopback WebSocket; it needs no model API key.

```bash
SMOKE_RUN_ID="stack-bowls-$(date -u +%Y%m%dT%H%M%SZ)" GPU_ID=0 \
  bash scripts/03_robodojo.sh smoke "$WORK_ROOT"
```

For an extracted-library run, select the private library path/ICD as shown in
[installation.md](installation.md#phase-5-robodojo) before executing that command.
Use a new run identifier on every attempt. `TASK` can select another task, but
only `stack_bowls` is part of the published H200 evidence.

The script runs `EVAL_ENV_TYPE=sim`, one episode, a bounded timeout and no learned
policy. An observation hook saves the received RGB arrays as PNGs; it does not
change the controller's returned commands. The script terminates only the local
policy process it created.

## Pass criteria and interpretation

A smoke pass requires a normal simulator exit, a completed episode record, and
nonblank spatially varying camera observations. The saved `smoke-summary.json`
reports `pipeline_pass`; the benchmark's `_result.json` reports task success.
Those fields answer different questions.

The published test completed with three 640×480 camera feeds and three videos,
each containing 801 frames. The benchmark outcome was **zero successes, one
failure, zero unstable episodes**, which is expected from a fixed-action stub.
It demonstrates the installed pipeline, not bowl-stacking competence.

To evaluate a learned agent, supply a real policy and its own execution protocol.
That may use a local checkpoint or a hosted model API. Neither its accuracy nor
its token cost can be inferred from this infrastructure smoke test.
