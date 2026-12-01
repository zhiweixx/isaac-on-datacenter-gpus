# Isaac on data-center GPUs

Reproducible setup, graphics diagnostics, and simulator validation for **Isaac Sim
and RoboDojo on NVIDIA data-center GPUs**. Includes pinned configurations,
installation scripts, troubleshooting guides, and an installable agent skill.

**Validated:** H200 NVL, driver **580.196.07**, Linux x86_64, Ubuntu 22.04,
Isaac Sim **5.1.0**, and a pinned RoboDojo stack. RGB, metric depth, GPU physics,
and one real RoboDojo episode passed. [Read the validation report](reports/h200-nvl-580.196.07/README.md).

The host kernel driver is kept unchanged. This is an empirical community recipe,
not an NVIDIA support statement or a promise that every data-center GPU works.

## Hardware coverage

| Hardware | Status in this repository | Available path |
|---|---|---|
| **H200 NVL / driver 580.196.07 / x86_64** | **Validated** | Complete pinned installation and smoke tests |
| H100 / other H200 variants on x86_64 | Experimental | Hopper candidate; validate cameras before assets |
| B200 / GB200 | Unvalidated | Inventory and porting guidance; no claimed working stack |
| B300 / GB300 | Unvalidated | Inventory and porting guidance; no claimed working stack |
| Grace/ARM systems | Architecture must be checked separately | The bundled full installer is currently x86_64-only |

Hopper compute capability 9.0, B200 capability 10.0, and B300 capability 10.3 are
different build targets. A matching driver number does not make an x86_64 Hopper
environment a validated Blackwell/ARM environment. See the
[requirements](docs/requirements.md) and [machine-readable matrix](configs/hardware-matrix.json).

## What was demonstrated

- **Real rendering:** colored objects, metric depth, and new observations after camera movement.
- **GPU physics:** a cube falling and settling, with GPU dynamics enabled.
- **Extracted-library loading:** process maps confirmed NVIDIA graphics libraries
  were loaded from the verified extraction directory.
- **Real RoboDojo execution:** one `stack_bowls` episode, three RGB camera feeds,
  and normal completion at the 800-step limit.

The RoboDojo check uses a **local fixed-action demo policy**. It needs no model API
key and does not demonstrate learned behavior: the task failed as expected while
the simulation pipeline passed. See [what the smoke test means](docs/robodojo.md).

The tested host already supplied working graphics libraries. Both the original
stack and the extracted copies passed. This validates the extracted route; it
does **not** show restoration was necessary on that host. The
[graphics-method guide](docs/graphics-method.md) explains the comparison.

## Start here

Obtain a checkout on a machine with Git, then record the revision you use:

```bash
git clone https://github.com/zhiweixx/isaac-on-datacenter-gpus.git
cd isaac-on-datacenter-gpus
git rev-parse HEAD
```

1. Read [requirements](docs/requirements.md) and choose a path from the coverage matrix.
2. Create or enter an authorized GPU container using [deployment](docs/deployment.md).
3. Follow the [installation workflow](docs/installation.md), one phase at a time.
4. Keep raw diagnostics in a private work directory. Export only a reviewed
   [public validation report](docs/validation.md).

For Slurm and other scheduled environments, read
[reusing setup across cluster allocations](docs/deployment.md#shared-compute-clusters).
The workflow is to allocate nodes, check their drivers, mount existing software
and libraries, restart workers, and resume application checkpoints. Repeated
allocations do not inherently require repeated full installations.

On the tested x86_64/Hopper installation path, the first phases look like this
**inside the container**, from a trusted checkout of this repository:

```bash
export WORK_ROOT=/workspace/isaac-datacenter
mkdir -p "$WORK_ROOT/logs"
bash scripts/02_isaac_runtime.sh prerequisites "$WORK_ROOT"
python3 scripts/preflight.py --gpu 0 --check-stack \
  --output "$WORK_ROOT/results/preflight.json"
bash scripts/00_inspect.sh
bash scripts/02_isaac_runtime.sh runtime "$WORK_ROOT"
# After reading and accepting NVIDIA's Omniverse EULA:
export ACCEPT_EULA=Y OMNI_KIT_ACCEPT_EULA=YES
bash scripts/04_isaac_smoke.sh baseline
```

If graphics restoration/comparison is appropriate, the next commands verify and
extract the **exact installed driver's** userspace package and test a private
loader prefix:

```bash
bash scripts/01_graphics_userspace.sh extract
bash scripts/05_extracted_graphics_smoke.sh extracted
```

Optional additions to the container's system-library directories require
container-root access and explicit `install`; the private-prefix test itself does
not overwrite mounted libraries. [Read the method and rollback behavior first](docs/graphics-method.md).
Do not download large RoboDojo assets until the camera probe works.

## Repository map

| Directory | Purpose |
|---|---|
| [`docs/`](docs/index.md) | Detailed requirements, deployment, installation, graphics, RoboDojo, troubleshooting, and reporting |
| [`configs/`](configs/isaac51-robodojo.env) | Central version/source pins, runtime settings example, hardware coverage |
| [`locks/`](locks/isaac-robodojo.txt) | Resolved Python versions from the validated run |
| [`scripts/`](scripts/00_inspect.sh) | Inspection, extraction, installation, and bounded simulator checks |
| [`skills/isaac-datacenter-setup/`](skills/isaac-datacenter-setup/SKILL.md) | Reusable setup and diagnostic skill for an agent |
| [`reports/`](reports/h200-nvl-580.196.07/README.md) | Curated, non-identifying validation evidence |
| [`tools/`](tools/export_report.py) | Allowlisted report export and publication checks |
| [`tests/`](tests/test_script_invariants.py) | CPU-side behavioral tests and the real GPU camera probe |

For normal setup, follow **Start here** and the linked guides; the scripts consume
the configuration and package locks. The skill is an agent-facing entry point.
Tests, publication tools and report JSON files mainly support maintenance and
review of validation claims; users do not need to read each one to install the
stack. The report's [file guide](reports/h200-nvl-580.196.07/README.md#report-files)
explains the original result, public-script recheck and runtime fingerprint.

## Use the agent skill

The skill can be installed by copying the **entire**
[`skills/isaac-datacenter-setup`](skills/isaac-datacenter-setup/SKILL.md) folder into
your agent's skill directory. For Codex's default personal location:

```bash
mkdir -p "$HOME/.codex/skills"
if test -e "$HOME/.codex/skills/isaac-datacenter-setup"; then
  printf 'Skill already exists; review the update before replacing it.\n'
else
  cp -R skills/isaac-datacenter-setup "$HOME/.codex/skills/"
fi
```

Preserve an existing skill directory rather than overwriting local customizations.
Example request:

> Use $isaac-datacenter-setup to inspect my authorized GPU container, select a
> compatible Isaac/RoboDojo setup, validate real camera output, and prepare a
> public-safe report. Keep the host kernel driver unchanged.

The installed skill does not assume the full repository lives beside it. It finds
a companion checkout supplied by the user or `ISAAC_DC_REPO`, or obtains the public
repository in an authorized workspace. It does not rent machines or start model
training automatically.

## Contribute a result or improvement

Read [CONTRIBUTING.md](CONTRIBUTING.md). New hardware reports should distinguish
baseline rendering, extracted-library rendering, GPU physics, pipeline completion,
and task success. Include exact public software/source versions and failed checks;
do not infer support from `nvidia-smi`, an install exit code, or a video alone.

```bash
python3 -m unittest discover -s tests -v
python3 tools/check_docs.py
python3 tools/privacy_audit.py --root .
```

These are CPU-side checks. They do not replace the GPU validation procedure.
Before a commit, also audit the actual staged content with
`python3 tools/privacy_audit.py --root . --staged`.

## Acknowledgments

- **Robotics PEAR:** [Training Reasoning Models in Simulation to Natively Use Real
  Robots](https://arxiv.org/abs/2611.18562), and the
  [MIT Han Lab PEAR repository](https://github.com/mit-han-lab/pear). Its published
  graphics-library setup informed the exact-driver extraction workflow documented
  and independently tested here.
- The simulator workflow builds on NVIDIA Isaac Sim, RoboDojo, IsaacLab, cuRobo,
  XPolicyLab, and their contributors. Exact source references and software pins
  are recorded in the configuration and documentation.

## License and attribution

Original repository material is provided under [Apache-2.0](LICENSE).
[NOTICE](NOTICE) identifies upstream projects and the PEAR graphics-library
method. NVIDIA software, RoboDojo assets, and third-party packages retain their
own terms; this repository does not redistribute those binaries, assets or model
weights. Raw run logs and credentials are never part of the public recipe.
