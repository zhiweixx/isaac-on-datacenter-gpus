# H200 NVL validation

Recorded on **2026-12-01**, using Linux x86_64, an Ubuntu 22.04 container, and
NVIDIA driver **580.196.07** with MIG disabled. One GPU was used for the checks.
This report contains selected non-identifying facts from the completed run;
the original raw logs and machine identifiers are not published.

The [structured report](report.json) was generated using
[`tools/export_report.py`](../../tools/export_report.py). Source revisions are
included there, while the complete validated package pins are in
[`locks/`](../../locks/isaac-robodojo.txt).

## Report files

These files preserve evidence; they are not additional installation steps.

| File | Question it answers |
|---|---|
| This README | What passed, what the result means, and what remains unvalidated |
| [`report.json`](report.json) | What happened in the original H200 validation run |
| [`public-script-recheck.json`](public-script-recheck.json) | Did the refactored public scripts pass a later runtime recheck on the provisioned node? |
| [`recipe-fingerprint.json`](recipe-fingerprint.json) | Exactly which runtime script, configuration, lock and probe contents were used for that recheck? |
| [`camera-before.png`](camera-before.png), [`camera-after.png`](camera-after.png) | What the synthetic camera saw before and after camera movement |

The fingerprint contains SHA-256 hashes of public repository files. It is a
**recipe-content fingerprint**, not a machine identifier, credential or GPU UUID.
It connects the recheck to a specific set of runtime files even when documentation
or CI changes later. Its stated scope excludes documentation and CI tooling.

The two JSON reports describe separate runs. The recheck used already-installed
environments and assets; it is not evidence of another clean installation. Keeping
the result and its file hashes separate is an organizational choice, not a runtime
requirement. Readers can start with this README and consult the JSON for exact
measurements and provenance.

Treat these records as historical evidence. Documentation-only edits do not require
new runtime hashes. If runtime files change, do not simply refresh the fingerprint
to imply the new code was tested: retain the original record and publish a fresh
validation result when the changed recipe has actually been exercised.

## Observed results

| Check | Observed result |
|---|---|
| Original host-provided graphics stack | Passed RGB/depth and GPU physics |
| Private prefix using extracted matching-driver libraries | Passed; loaded-library paths verified privately |
| Falling cube | Approximately 1.20 m to 0.15 m |
| Camera movement | 0.50 m movement produced a 0.50 m median-depth change |
| RoboDojo | One real `stack_bowls` episode completed |
| Camera observations | Head and two wrist cameras, each 640 × 480 |
| Policy | Local official fixed-action demo; no learned model or external model API |
| Control loop | 400 fixed-action responses, two commands each; 800 simulation steps |
| Task outcome | Unsuccessful, as expected for the dummy controller; pipeline passed |
| Host kernel driver | Unchanged; checked before and after |

The host already exposed matching NVIDIA graphics libraries. Only
`libnvidia-api.so.1` was missing from the extraction list. The original stack also
passed after the recipe's addition was rolled back. Therefore this is evidence
that the extracted-library route works on this combination, **not evidence that
library restoration was necessary on this host**.

The initial standalone probe advanced physics but read empty camera buffers.
The validated probe adds an explicit Replicator capture fence before reading the
annotators. That change retained checks for real pixels, metric depth, physical
motion and fresh observations. Startup-inclusive timings in the JSON are not a
simulation-throughput benchmark.

The RoboDojo installation required the recorded IsaacLab dependency-metadata
patch to align Starlette with Isaac Sim 5.1's FastAPI dependency. No simulator or
controller implementation was changed. See [troubleshooting](../../docs/troubleshooting.md).

## Synthetic camera evidence

These images contain only programmatically generated primitives. They are included
without identifying metadata; robot asset images and videos are not redistributed.

| Before camera movement | After camera movement |
|---|---|
| ![Primitive scene before movement](camera-before.png) | ![Primitive scene after movement](camera-after.png) |

Reproduce the checks with the [installation workflow](../../docs/installation.md).
Do not generalize this single result to untested GPU variants, drivers, operating
systems or Isaac versions.

## Public-script recheck

Before the first public commit, the refactored scripts were rechecked on the same
provisioned H200 node. Preflight, the host-library camera probe, the extracted-library
camera probe, and another complete RoboDojo episode passed. The final helper
requires all three configured ARX camera views and reopens the saved PNGs to check
them. No external model API was called.

The [recheck summary](public-script-recheck.json) contains allowlisted results.
The [runtime fingerprint](recipe-fingerprint.json) identifies the exact script,
configuration, lock and probe files used. This was a runtime recheck using the
existing pinned environments and assets, **not a second full cold installation**.
Installation recovery, file-preservation, rollback and report-privacy changes
were additionally exercised by the CPU behavioral tests.
