#!/usr/bin/env python3
"""Export an allowlisted public summary; never copy raw logs or machine identifiers."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from pathlib import Path, PurePosixPath
import re

CAMERA_CHECKS = (
    "cube_fell_and_settled", "camera_a_nonblank_rgb", "camera_a_metric_depth",
    "camera_b_nonblank_rgb", "camera_b_metric_depth", "fresh_rgb_after_camera_motion",
    "fresh_depth_after_camera_motion",
)
GPU_MODELS = (
    "NVIDIA H100", "NVIDIA H100 NVL", "NVIDIA H100 SXM", "NVIDIA H200",
    "NVIDIA H200 NVL", "NVIDIA GH200", "NVIDIA B200", "NVIDIA B300",
    "NVIDIA GB200", "NVIDIA GB300",
)
LIBRARY = re.compile(r"^(?:libGLX_nvidia|libEGL_nvidia|libnvidia-(?:glcore|eglcore|rtcore)|libnvoptix)\.so(?:\.\d+)*$")
VERSION = re.compile(r"^\d+(?:\.\d+){1,3}(?:\+[a-z0-9.]+)?$")


def number(value, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if integer and (int(value) != value or value < 0):
        return None
    return int(value) if integer else float(value)


def version(value):
    return value if isinstance(value, str) and VERSION.fullmatch(value) and 0 < int(value.split('.')[0]) < 32 else None


def load(path):
    if path is None:
        return None
    value = json.loads(Path(path).read_text())
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def probe_summary(source, extracted=False):
    if source is None:
        return {"status": "not_run"}
    raw_checks = source.get("checks", {})
    if not isinstance(raw_checks, dict):
        raw_checks = {}
    checks = {name: raw_checks.get(name) is True for name in CAMERA_CHECKS}
    # A CPU-physics diagnostic can produce good pixels but cannot qualify as the
    # repository's full GPU-physics validation.
    checks['gpu_dynamics_enabled'] = source.get('gpu_dynamics_enabled') is True
    loaded = source.get("loaded_graphics_libraries", [])
    loaded = loaded if isinstance(loaded, list) else []
    names = sorted({PurePosixPath(p).name for p in loaded if isinstance(p, str) and LIBRARY.fullmatch(PurePosixPath(p).name)})
    if extracted:
        prefix = source.get("expected_graphics_root")
        valid_paths = isinstance(prefix, str) and prefix.startswith("/") and ".." not in PurePosixPath(prefix).parts
        if valid_paths:
            valid_paths = bool(loaded) and all(
                isinstance(p, str) and ".." not in PurePosixPath(p).parts
                and PurePosixPath(p).is_relative_to(PurePosixPath(prefix))
                and LIBRARY.fullmatch(PurePosixPath(p).name)
                for p in loaded
            )
        checks["extracted_graphics_libraries_used"] = bool(valid_paths and raw_checks.get("extracted_graphics_libraries_used") is True)
    resolution = source.get("resolution")
    resolution = resolution if isinstance(resolution, list) and len(resolution) == 2 and all(number(v, integer=True) for v in resolution) else None
    physics = source.get("physics", {})
    motion = source.get("camera_motion", {})
    physics = physics if isinstance(physics, dict) else {}
    motion = motion if isinstance(motion, dict) else {}
    return {
        "status": "pass" if source.get("status") == "pass" and all(checks.values()) else "fail",
        "checks": checks,
        "resolution": resolution,
        "gpu_dynamics_enabled": source.get("gpu_dynamics_enabled") if isinstance(source.get("gpu_dynamics_enabled"), bool) else None,
        "python_version": version(source.get("python")),
        "isaac_sim_version": version(source.get("isaacsim_package_version")),
        "elapsed_seconds_including_startup": number(source.get("elapsed_seconds")),
        "cube_drop_m": number(physics.get("drop_m")),
        "simulated_seconds": number(physics.get("simulated_seconds")),
        "camera_height_change_m": number(motion.get("commanded_height_change_m")),
        "depth_median_drop_m": number(motion.get("observed_depth_median_drop_m")),
        "changed_pixel_fraction": number(motion.get("changed_pixel_fraction")),
        "loaded_graphics_library_basenames": names,
    }


def episode_summary(summary, result, policy_log="", simulator_log=""):
    if summary is None:
        return {"status": "not_run"}
    cameras = []
    labels = {"cam_head": "head", "cam_left_wrist": "left_wrist", "cam_right_wrist": "right_wrist"}
    for frame in summary.get("camera_frames", []):
        if not isinstance(frame, dict):
            continue
        parts = str(frame.get("key", "")).split("/")
        label = next((labels[p] for p in parts if p in labels), f"camera_{len(cameras)}")
        shape = frame.get("shape")
        if not (isinstance(shape, list) and len(shape) == 3 and all(number(v, integer=True) for v in shape)):
            shape = None
        cameras.append({"camera": label, "shape": shape, "spatial_std": number(frame.get("spatial_std"))})
    episodes = number(summary.get("completed_episodes"), integer=True)
    result = result or {}
    complete_camera_set = len(cameras) == 3 and {c['camera'] for c in cameras} == {'head', 'left_wrist', 'right_wrist'}
    observed = summary.get("pipeline_pass") is True and bool(episodes) and episodes == number(result.get("eval_time"), integer=True) and complete_camera_set and all(
        c["shape"] and c["shape"][-1] == 3 and c["spatial_std"] is not None and c["spatial_std"] > 0 for c in cameras
    )
    clean_log = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", simulator_log)
    steps = [(int(a), int(b)) for a, b in re.findall(r"env0 step:\s*(\d+)\s*/\s*(\d+)", clean_log)]
    demo = summary.get('policy_kind') == 'official_fixed_action_demo' or summary.get('policy') in {
        'official demo_policy, zero actions, no learned model',
        'official demo_policy, fixed actions, no learned model',
    }
    if summary.get('external_model_api_used') is True:
        demo = False
    return {
        "status": "pass" if observed else "fail",
        "completed_episodes": episodes,
        "policy": "official_fixed_action_demo" if demo else "unspecified",
        "external_model_api_used": False if demo else None,
        "fixed_action_responses": policy_log.count("[Model] Generated action\n") if policy_log else None,
        "observations_received": policy_log.count("[Model] Received observation\n") if policy_log else None,
        "maximum_observed_step": max((a for a, _ in steps), default=None),
        "episode_step_limit": max((b for _, b in steps), default=None),
        "task_success_rate": number(result.get("success_rate")),
        "task_score": number(result.get("score")),
        "cameras": cameras,
        "required_camera_set_complete": complete_camera_set,
        "interpretation": "Infrastructure smoke test; not a learned-policy capability evaluation.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("isaac-original", "isaac-extracted", "robodojo-summary", "robodojo-result", "policy-log", "simulator-log"):
        parser.add_argument(f"--{name}", type=Path)
    parser.add_argument("--gpu-model", choices=GPU_MODELS, required=True)
    parser.add_argument("--driver-version", required=True)
    parser.add_argument("--cpu-arch", choices=("x86_64", "aarch64"), required=True)
    parser.add_argument("--container-os", choices=("ubuntu22.04", "ubuntu24.04", "other"), required=True)
    parser.add_argument("--mig-mode", choices=("disabled", "enabled", "unknown"), default="unknown")
    parser.add_argument("--run-date", type=dt.date.fromisoformat, required=True)
    parser.add_argument("--source-pin", action="append", default=[], metavar="COMPONENT=GIT_SHA")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"\d{3}\.\d{1,3}(?:\.\d{1,3})?", args.driver_version):
        parser.error("Invalid numeric driver version")
    pins = {}
    for value in args.source_pin:
        component, sep, sha = value.partition("=")
        if not sep or component not in ("robodojo", "isaaclab", "curobo", "xpolicylab", "assets", "pear") or not re.fullmatch(r"[0-9a-f]{40}", sha):
            parser.error("Source pins must use a known component and full lowercase Git SHA")
        pins[component] = sha
    if args.output.exists() and not args.overwrite:
        parser.error("Output already exists; select a new path or use --overwrite")
    original = probe_summary(load(args.isaac_original))
    extracted = probe_summary(load(args.isaac_extracted), extracted=True)
    report = {
        "schema_version": 1,
        "run_date": args.run_date.isoformat(),
        "environment": {"gpu_model": args.gpu_model, "driver_version": args.driver_version,
                        "cpu_arch": args.cpu_arch, "container_os": args.container_os, "mig_mode": args.mig_mode},
        "source_pins": pins,
        "isaac_original": original,
        "isaac_extracted": extracted,
        "robodojo": episode_summary(load(args.robodojo_summary), load(args.robodojo_result),
            args.policy_log.read_text(errors="replace") if args.policy_log else "",
            args.simulator_log.read_text(errors="replace") if args.simulator_log else ""),
        "publication_note": "Allowlisted summary only. Raw logs, paths, endpoints, GPU UUIDs, process IDs and environment variables are excluded.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print("Public report written. Review it and run the privacy audit before publication.")


if __name__ == "__main__":
    main()
