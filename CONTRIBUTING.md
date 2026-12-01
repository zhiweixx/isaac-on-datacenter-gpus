# Contributing

Useful contributions include independently validated hardware configurations,
diagnosed failures, clearer installation steps, and fixes with focused tests.
Keep the distinction between a tested result and an experimental candidate.

## Before changing a recipe

1. Read `docs/requirements.md` and the hardware matrix.
2. Record public software/source versions and the private baseline inventory.
3. Make the smallest change that addresses an observed problem.
4. Validate real RGB/depth, physics and frame freshness before a benchmark.
5. For RoboDojo, report pipeline completion separately from task-solving success.

Do not change host kernel drivers, MIG configuration, unrelated jobs, or cloud
billing as a side effect of these scripts. A change requiring a different host
setup should be documented as a separate prerequisite.

## Local checks

```bash
python3 -m unittest discover -s tests -v
python3 tools/check_docs.py
python3 tools/privacy_audit.py --root .
```

Run Bash syntax checks for changed shell files. When a change touches installation
or cleanup behavior, add a CPU fixture test for the relevant observable invariant.
Do not present CPU-only CI as proof of GPU rendering compatibility.

## Publishing evidence

Keep raw results outside the checkout. Do not attach raw logs to an issue or PR:
they can contain hostnames, public IPs, SSH ports, usernames, local paths, GPU
UUIDs, environment variables and tokens.

Use `tools/export_report.py` to create an allowlisted summary, review it manually,
and run the privacy audit on both the working tree and staged changes. The scanner
prints locations/categories without repeating matched secrets. It is an additional
check, not a substitute for reviewing what you intend to publish.

Images require a visual and metadata review. Do not include private overlays,
account details, connection information or third-party media without appropriate
redistribution rights. NVIDIA driver binaries, simulator assets, model weights,
private keys and complete machine dumps do not belong in this repository.

Reports should state GPU model, CPU architecture, driver version, container OS,
MIG status, software/source pins, which checks ran, which failed, and what changed.
For a new platform, update the matrix only after evidence is reviewed. An H100,
B200 or B300 must not inherit the H200 validation label from its name or memory size.

## Scope and licensing

Prefer provider-independent setup logic. Provider-specific SSH/container details
belong in documentation, not hardcoded endpoints or credentials. Original
contributions are provided under the repository's Apache-2.0 license; retain
upstream notices when adapting third-party code and document external dependencies.
