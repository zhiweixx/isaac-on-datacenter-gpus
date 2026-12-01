# Validation and public reports

This repository separates an installation recipe, a successful execution, and
a hardware support claim. A configuration is validated only by the recorded
checks below. CI syntax or fixture tests cannot establish GPU rendering support.

## Validation levels

| Level | Required evidence | What it establishes |
|---|---|---|
| Inventory | GPU model, driver, CPU architecture, container OS, stack pins | The configuration under investigation |
| Loader/Vulkan | Intended NVIDIA device and selected driver libraries/ICD | Graphics discovery; not yet a rendered observation |
| Isaac camera/physics | Nonblank RGB, finite metric depth, cube motion/settling, fresh image/depth after camera movement | Real rendering and physics in a generated scene |
| Extracted-library comparison | The camera checks plus mappings under the verified extraction root | The extracted copies were used successfully |
| RoboDojo smoke | Completed real episode and nonblank camera observations | The benchmark/client/policy-server pipeline runs |
| Learned-policy evaluation | A real policy, explicit evaluation protocol, task outcomes and appropriate controls | Agent capability; not part of the included demo smoke |

## Current coverage

| Configuration | Status |
|---|---|
| H200 NVL / driver 580.196.07 / Ubuntu 22.04 x86_64 / Isaac 5.1 | Validated camera, physics and one RoboDojo smoke episode |
| H100 with the bundled Hopper stack | Experimental; no independent H100 validation report here |
| Other H200 variants or driver combinations | Unvalidated |
| B200 / B300 and Grace-based ARM configurations | Diagnostic/porting scope; no full-stack result here |

The [hardware matrix](../configs/hardware-matrix.json) and
[published H200 report](../reports/h200-nvl-580.196.07/report.json) are the
machine-readable records. A pass on one row does not validate another row.

## The recorded H200 comparison

The original host-provided graphics stack passed. The checksum-verified extracted
copies also passed, and runtime mappings confirmed their use by the camera probe
and the real RoboDojo process. The initial host already supplied the graphics
libraries; one missing userspace file was added and its rollback exercised.

Both comparison runs used the corrected capture-fence test. The cube fell from
1.20 m to approximately 0.15 m, and a 0.50 m camera movement changed the RGB image
and reduced median depth by 0.50 m. This validates the library route on that
configuration. It does not establish that restoring missing files caused the
baseline host to become capable of rendering.

The RoboDojo run completed its 800-step limit. It captured three 640×480 views and
saved 801-frame videos. Its fixed-action policy did not solve the task, as expected.
Video encoding FPS and startup-inclusive duration are not rendering-throughput
measurements.

## Keep raw run data local

Full logs and manifests can contain machine identities, local paths, process
identifiers, environment details and temporary download URLs. Keep `WORK_ROOT`
outside tracked source and retain it privately for debugging.

Public reports should include only information needed to assess the result:

- GPU model, CPU architecture, container OS and software/driver versions.
- Source and asset revisions, plus the recipe revision used.
- Check outcomes and numerical image/depth/physics summaries.
- Episode count, camera count/resolution and task outcome semantics.
- Whether extracted library paths were verified, without publishing the paths.
- Whether the host kernel-driver check remained unchanged.

Do not include IP addresses, SSH commands/ports, usernames, home-directory paths,
GPU UUIDs/serials, cloud account/instance identifiers, tokens, raw environment
dumps, or unreviewed logs. Screenshots and videos need their own visual/metadata
review; an allowlisted JSON export does not sanitize arbitrary media.

## Export a report

The report exporter reads the local run artifacts and writes only allowlisted
fields. Substitute the labels used for the actual run:

```bash
python3 tools/export_report.py \
  --isaac-original "$WORK_ROOT/results/baseline-RUN_TAG/result.json" \
  --isaac-extracted "$WORK_ROOT/results/extracted-RUN_TAG/result.json" \
  --robodojo-summary "$WORK_ROOT/results/smoke-RUN_TAG/smoke-summary.json" \
  --robodojo-result "$WORK_ROOT/results/smoke-RUN_TAG/_result.json" \
  --policy-log "$WORK_ROOT/results/smoke-RUN_TAG/policy-server.log" \
  --simulator-log "$WORK_ROOT/results/smoke-RUN_TAG/simulator.log" \
  --gpu-model "NVIDIA H200 NVL" \
  --driver-version "580.196.07" \
  --cpu-arch "x86_64" \
  --container-os "ubuntu22.04" \
  --run-date "2026-12-01" \
  --output report.json
```

The hardware/date arguments describe the actual run; do not copy the example's
values onto another machine. The exporter should not be used to turn a missing
or failed artifact into a positive claim. The public full-probe status requires
GPU dynamics: a successful CPU-physics diagnostic does not qualify. The ARX smoke
status requires all three configured RGB views, not just one nonblank camera.
Inspect the generated report, then run:

```bash
python3 tools/privacy_audit.py --root .
```

For a contribution, repeat the audit against the staged file set:

```bash
python3 tools/privacy_audit.py --root . --staged
```

The audit reports a file, line and category rather than echoing possible secrets.
CI uses `--tracked` to inspect every tracked file from the Git index, including
files forcibly added under otherwise ignored private-work directories.
Automated scanning supplements review; it is not a guarantee that arbitrary input
is safe to publish. Do not add raw work directories merely to make an issue easier
to reproduce.

## Adding a new hardware result

1. Use a new report directory for the exact GPU/driver/software combination.
2. State whether the baseline already worked and what changed for the comparison.
3. Run the full synthetic probe and one real smoke episode; preserve failure data
   privately if either fails.
4. Record any source, dependency, architecture or runtime-setting changes.
5. Export and review a public report, then audit the staged files.
6. Update the hardware matrix only to the extent supported by that report.

H100, B200 and B300 reports are welcome. A proposed configuration without a
completed GPU run remains experimental. Do not infer support from CUDA compute
capability, `nvidia-smi`, Vulkan extension enumeration, or a model-training result.
