#!/usr/bin/env python3
"""Read-only hardware preflight. A pass is not a rendering compatibility result."""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


def evaluate(cpu_arch, os_release, gpus, gpu_id, in_container):
    selected = next((gpu for gpu in gpus if gpu["index"] == gpu_id), None)
    errors = []
    warnings = []
    if cpu_arch != "x86_64":
        errors.append("The bundled installer is x86_64-only; CPU architecture is independent of GPU compute capability.")
    if os_release.get("ID") != "ubuntu" or os_release.get("VERSION_ID") != "22.04":
        errors.append("The pinned package recipe targets an Ubuntu 22.04 container.")
    if not in_container:
        errors.append("Run installation inside a recognized container; no host-driver changes are supported.")
    if selected is None:
        errors.append("Requested GPU index is not available through nvidia-smi.")
    else:
        if selected["compute_capability"] != "9.0":
            errors.append("The bundled CUDA/PyTorch build profile is Hopper (compute capability 9.0). B200/GB200 (10.0) and B300/GB300 (10.3) need a separately validated stack; see docs/requirements.md.")
        if selected["mig_mode"].lower() not in ("disabled", "n/a", "[n/a]", "not supported", "[not supported]"):
            errors.append("Use a full GPU with MIG disabled for this rendering test; the scripts do not change MIG mode.")
        if selected["driver_version"] != "580.196.07":
            warnings.append("This driver differs from the recorded H200 NVL run. Extract the exact installed version and validate camera rendering before assets.")
        if "H200 NVL" not in selected["name"]:
            warnings.append("This GPU model has not been validated by this repository. H100 is an experimental Hopper candidate, not a recorded success.")
    reference_match = bool(selected and "H200 NVL" in selected["name"]
                           and selected["driver_version"] == "580.196.07" and not errors)
    return {
        "schema_version": 1,
        "cpu_architecture": cpu_arch,
        "container_os": {key: os_release.get(key) for key in ("ID", "VERSION_ID")},
        "recognized_container": in_container,
        "selected_gpu": selected,
        "stack": "isaac51-robodojo-hopper",
        "stack_preconditions_passed": not errors,
        "matches_reference_environment": reference_match,
        "rendering_validated": False,
        "errors": errors,
        "warnings": warnings,
        "next_step": "Run the RGB/depth/physics camera probe; nvidia-smi or this preflight alone cannot establish rendering support.",
    }


def os_release(path=Path("/etc/os-release")):
    data = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                data[key] = value.strip('"')
    return data


def inventory():
    command = ["nvidia-smi", "--query-gpu=index,name,compute_cap,driver_version,mig.mode.current", "--format=csv,noheader,nounits"]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=20, check=True)
    rows = []
    for row in csv.reader(io.StringIO(proc.stdout)):
        if len(row) != 5:
            raise ValueError("Unexpected nvidia-smi query format")
        index, name, capability, driver, mig = [cell.strip() for cell in row]
        rows.append({"index": int(index), "name": name, "compute_capability": capability,
                     "driver_version": driver, "mig_mode": mig})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", type=int, default=os.environ.get("GPU_ID", "0"))
    parser.add_argument("--output", type=Path, help="Optional private local JSON report")
    parser.add_argument("--check-stack", action="store_true", help="Exit nonzero when the bundled stack prerequisites do not match")
    args = parser.parse_args()
    if args.gpu < 0:
        parser.error("--gpu must be nonnegative")
    try:
        gpus = inventory()
        result = evaluate(platform.machine(), os_release(), gpus, args.gpu,
                          Path("/.dockerenv").is_file() or Path("/run/.containerenv").is_file())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result = {"schema_version": 1, "stack_preconditions_passed": False,
                  "rendering_validated": False, "errors": [f"GPU inspection failed ({type(exc).__name__}). Run nvidia-smi and verify container GPU access."], "warnings": []}
    encoded = json.dumps(result, indent=2) + "\n"
    print(encoded, end="")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    return 2 if args.check_stack and not result["stack_preconditions_passed"] else 0


if __name__ == "__main__":
    sys.exit(main())
