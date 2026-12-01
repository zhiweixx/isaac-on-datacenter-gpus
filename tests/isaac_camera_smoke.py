#!/usr/bin/env python3
"""Exercise Isaac Sim 5.1 RGB/depth rendering and rigid-body physics.

Run with the Python that has Isaac Sim installed, using a NEW output directory:

    OMNI_KIT_ACCEPT_EULA=YES timeout 900 python isaac_camera_smoke.py \
        --gpu 0 --output /workspace/results/isaac-camera-after

The scene consists only of generated USD primitives and a texture-free light.
No robot or scene assets are downloaded. The test writes RGB PNGs, raw depth NPY
files, a physics trajectory, and result.json. Success requires real images,
plausible metric depth, a falling/settling cube, and a fresh rendered observation
after moving the camera. GPU dynamics are requested by default; the explicit
--physics-device cpu option isolates rendering from GPU physics during diagnosis.

Isaac APIs:
https://docs.isaacsim.omniverse.nvidia.com/5.1.0/py/source/extensions/isaacsim.sensors.camera/docs/index.html
https://docs.isaacsim.omniverse.nvidia.com/5.1.0/py/source/extensions/isaacsim.core.api/docs/index.html

The final os._exit is intentional: some Kit close paths exit with status 0 even
after a failed assertion. Files and streams are flushed before preserving the
actual result status. This process is a disposable standalone probe.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import traceback


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", type=int, default=0, help="Vulkan renderer GPU index")
    parser.add_argument("--physics-gpu", type=int, default=0, help="CUDA logical GPU index after visibility filtering")
    parser.add_argument("--output", type=Path, required=True, help="New or empty results directory")
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--physics-device", choices=("gpu", "cpu"), default="gpu")
    args = parser.parse_args()
    if args.gpu < 0 or args.physics_gpu < 0 or args.width < 160 or args.height < 120:
        parser.error("GPU index must be nonnegative; resolution must be at least 160x120")
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        parser.error("--output must be empty so old images cannot be mistaken for this run's evidence")
    return args


def run(args: argparse.Namespace) -> int:
    began = time.monotonic()
    report = {
        "status": "running",
        "phase": "initializing",
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "gpu_index": args.gpu,
        "physics_gpu_index": args.physics_gpu,
        "physics_device_requested": args.physics_device,
        "renderer_requested": "RayTracedLighting",
        "resolution": [args.width, args.height],
        "python": platform.python_version(),
        "cuda_visibility_filter_present": bool(os.environ.get("CUDA_VISIBLE_DEVICES")),
        "checks": {},
    }
    result_path = args.output / "result.json"

    def finite_json(value):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        if isinstance(value, dict):
            return {key: finite_json(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [finite_json(item) for item in value]
        return value

    def save_report() -> None:
        report["elapsed_seconds"] = round(time.monotonic() - began, 3)
        with result_path.open("w") as handle:
            json.dump(finite_json(report), handle, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

    def record_graphics_libraries() -> None:
        maps = Path('/proc/self/maps')
        if not maps.exists():
            return
        names = ('libGLX_nvidia', 'libEGL_nvidia', 'libnvidia-glcore',
                 'libnvidia-eglcore', 'libnvidia-rtcore', 'libnvoptix')
        loaded = sorted({line.split()[-1] for line in maps.read_text().splitlines()
                         if any(name in line for name in names)})
        report['loaded_graphics_libraries'] = loaded
        expected = os.environ.get('EXPECTED_GRAPHICS_ROOT')
        if expected:
            prefix = Path(expected).resolve()
            report['expected_graphics_root'] = str(prefix)
            report['checks']['extracted_graphics_libraries_used'] = bool(
                loaded and all(Path(path).resolve().is_relative_to(prefix) for path in loaded)
            )

    save_report()
    print("ISAAC_CAMERA_SMOKE_START", str(args.output), flush=True)
    try:
        try:
            report["isaacsim_package_version"] = importlib.metadata.version("isaacsim")
        except importlib.metadata.PackageNotFoundError:
            report["isaacsim_package_version"] = "package metadata unavailable"
        try:
            report["nvidia_smi_gpu_inventory"] = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=index,name,driver_version", "--format=csv,noheader"],
                text=True,
                stderr=subprocess.STDOUT,
                timeout=15,
            ).strip().splitlines()
        except (OSError, subprocess.SubprocessError) as exc:
            report["nvidia_smi_inventory_error"] = str(exc)

        # Isaac/Omniverse modules must be imported only after SimulationApp starts.
        # Kit receives launch configuration below, not this probe's custom CLI flags.
        sys.argv[:] = [sys.argv[0]]
        from isaacsim import SimulationApp

        app = SimulationApp({
            "headless": True,
            "multi_gpu": False,
            "active_gpu": args.gpu,
            "physics_gpu": args.physics_gpu,
            "renderer": "RayTracedLighting",
            "width": args.width,
            "height": args.height,
            "extra_args": [
                "--/crashreporter/url=",
                "--/crashreporter/log=false",
                "--/structuredLog/enable=false",
            ],
        })
        import numpy as np
        import omni.kit.app
        import omni.replicator.core as rep
        from PIL import Image
        from isaacsim.core.api import World
        from isaacsim.core.api.objects import DynamicCuboid, FixedCuboid
        from isaacsim.sensors.camera import Camera
        from pxr import UsdLux

        report["kit_app_version"] = omni.kit.app.get_app().get_app_version()
        report["phase"] = "building_primitives"
        save_report()

        world = World(stage_units_in_meters=1.0, physics_dt=1.0 / 60.0, rendering_dt=1.0 / 60.0)
        physics = world.get_physics_context()
        gpu_physics = args.physics_device == "gpu"
        physics.enable_gpu_dynamics(gpu_physics)
        physics.set_broadphase_type("GPU" if gpu_physics else "MBP")
        report["gpu_dynamics_enabled"] = bool(physics.is_gpu_dynamics_enabled())
        assert report["gpu_dynamics_enabled"] == gpu_physics, "Requested physics mode was not enabled"

        UsdLux.DomeLight.Define(world.stage, "/World/light").CreateIntensityAttr(1500.0)
        world.scene.add(FixedCuboid(
            prim_path="/World/floor", name="floor",
            position=np.array([0.0, 0.0, -0.05]), scale=np.array([6.0, 6.0, 0.1]),
            color=np.array([0.45, 0.45, 0.45]),
        ))
        cube = world.scene.add(DynamicCuboid(
            prim_path="/World/falling_cube", name="falling_cube",
            position=np.array([0.0, 0.0, 1.2]), size=0.3, mass=1.0,
            color=np.array([0.95, 0.05, 0.03]),
        ))
        world.scene.add(FixedCuboid(
            prim_path="/World/blue_marker", name="blue_marker",
            position=np.array([0.35, 0.30, 0.12]), scale=np.array([0.18, 0.18, 0.24]),
            color=np.array([0.03, 0.1, 0.95]),
        ))
        # World camera convention: +X forward, +Z up. +90 degrees about Y looks down.
        down_quat = np.array([2.0 ** -0.5, 0.0, 2.0 ** -0.5, 0.0])
        camera = Camera(
            prim_path="/World/camera", name="probe_camera",
            position=np.array([0.0, 0.0, 3.0]), orientation=down_quat,
            resolution=(args.width, args.height),
        )
        world.reset()
        camera.initialize()
        camera.add_distance_to_image_plane_to_frame()
        initial_position = np.asarray(cube.get_world_pose()[0], dtype=float).copy()
        trajectory = [{"step": 0, "position": initial_position.tolist()}]

        def step(number: int) -> None:
            for _ in range(number):
                if not app.is_running():
                    raise RuntimeError("Isaac stopped before the test finished")
                world.step(render=True)

        report["phase"] = "advancing_physics"
        save_report()
        for i in range(90):
            step(1)
            if (i + 1) % 10 == 0:
                trajectory.append({
                    "step": i + 1,
                    "position": np.asarray(cube.get_world_pose()[0], dtype=float).tolist(),
                })
        final_position = np.asarray(cube.get_world_pose()[0], dtype=float).copy()
        final_velocity = np.asarray(cube.get_linear_velocity(), dtype=float).copy()
        (args.output / "physics_trajectory.json").write_text(json.dumps(trajectory, indent=2) + "\n")
        report["physics"] = {
            "initial_position_m": initial_position.tolist(),
            "final_position_m": final_position.tolist(),
            "final_velocity_m_s": final_velocity.tolist(),
            "drop_m": float(initial_position[2] - final_position[2]),
            "simulated_seconds": 90.0 / 60.0,
        }
        report["checks"]["cube_fell_and_settled"] = bool(
            np.isfinite(final_position).all()
            and initial_position[2] - final_position[2] > 0.7
            and 0.08 < final_position[2] < 0.25
            and np.linalg.norm(final_velocity) < 0.2
        )

        def capture(label: str) -> tuple[np.ndarray, np.ndarray, dict]:
            # Explicitly render an observation at the current physics time. This is
            # NVIDIA's documented headless Replicator capture fence; loop iterations
            # alone do not guarantee that asynchronous annotators have produced data.
            rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)
            report.setdefault('camera_diagnostics', {})[label] = {
                'render_product_path': str(camera.get_render_product_path()),
                'camera_paused': bool(camera.is_paused()),
                'capture_fence': 'rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)',
            }
            # The annotators need render frames to become ready. Never accept an empty frame.
            rgba = depth = None
            for _ in range(60):
                rgba = camera.get_rgba()
                depth = camera.get_depth()
                if rgba is not None and depth is not None and np.asarray(rgba).size and np.asarray(depth).size:
                    break
                step(1)
            if rgba is None or depth is None:
                raise RuntimeError(f"{label}: camera returned no RGB or depth data")
            rgba = np.asarray(rgba).copy()
            depth = np.asarray(depth, dtype=np.float32).squeeze().copy()
            if rgba.ndim != 3 or rgba.shape[:2] != (args.height, args.width) or rgba.shape[2] < 3:
                raise RuntimeError(f"{label}: invalid RGBA shape {rgba.shape}")
            if depth.shape != (args.height, args.width):
                raise RuntimeError(f"{label}: invalid depth shape {depth.shape}")
            rgb = rgba[..., :3]
            if np.issubdtype(rgb.dtype, np.floating) and np.nanmax(rgb) <= 1.01:
                rgb = rgb * 255.0
            rgb = np.clip(rgb, 0, 255).astype(np.uint8)
            Image.fromarray(rgb).save(args.output / f"{label}_rgb.png")
            np.save(args.output / f"{label}_depth.npy", depth)
            finite = np.isfinite(depth) & (depth > 0)
            rgbf = rgb.astype(np.float32)
            red = (rgbf[..., 0] > rgbf[..., 1] * 1.25 + 15) & (rgbf[..., 0] > rgbf[..., 2] + 15)
            stats = {
                "rgb_shape": list(rgb.shape),
                "rgb_spatial_std": float(np.std(rgbf, axis=(0, 1)).mean()),
                "rgb_mean": float(rgbf.mean()),
                "red_pixel_fraction": float(red.mean()),
                "finite_positive_depth_fraction": float(finite.mean()),
                "depth_median_m": float(np.median(depth[finite])) if finite.any() else None,
                "depth_min_m": float(depth[finite].min()) if finite.any() else None,
                "depth_max_m": float(depth[finite].max()) if finite.any() else None,
                "rgb_sha256": hashlib.sha256(rgb.tobytes()).hexdigest(),
            }
            report.setdefault("frames", {})[label] = stats
            return rgb, depth, stats

        report["phase"] = "capturing_camera_a"
        save_report()
        rgb_a, depth_a, stats_a = capture("camera_a")
        # Changing camera height gives an independent metric check against stale frames.
        camera.set_world_pose(
            position=np.array([0.0, 0.0, 2.5]), orientation=down_quat, camera_axes="world",
        )
        step(30)
        rgb_b, depth_b, stats_b = capture("camera_b")
        report["phase"] = "checking_observations"
        for label, stats, expected_floor in (("camera_a", stats_a, 3.0), ("camera_b", stats_b, 2.5)):
            report["checks"][f"{label}_nonblank_rgb"] = bool(
                stats["rgb_spatial_std"] > 2.0 and stats["red_pixel_fraction"] > 0.001
            )
            report["checks"][f"{label}_metric_depth"] = bool(
                stats["finite_positive_depth_fraction"] > 0.9
                and stats["depth_median_m"] is not None
                and abs(stats["depth_median_m"] - expected_floor) < 0.2
            )
        diff = np.abs(rgb_a.astype(np.float32) - rgb_b.astype(np.float32))
        changed_fraction = float((diff.max(axis=2) > 10).mean())
        median_a, median_b = stats_a["depth_median_m"], stats_b["depth_median_m"]
        depth_shift = median_a - median_b if median_a is not None and median_b is not None else None
        report["camera_motion"] = {
            "commanded_height_change_m": -0.5,
            "rgb_mean_abs_difference": float(diff.mean()),
            "changed_pixel_fraction": changed_fraction,
            "observed_depth_median_drop_m": depth_shift,
        }
        report["checks"]["fresh_rgb_after_camera_motion"] = changed_fraction > 0.005
        report["checks"]["fresh_depth_after_camera_motion"] = bool(depth_shift is not None and 0.35 < depth_shift < 0.65)
        record_graphics_libraries()
        report["status"] = "pass" if all(report["checks"].values()) else "fail"
        report["phase"] = "finished"
        report["completed_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        save_report()
        print(json.dumps({"status": report["status"], "checks": report["checks"], "output": str(args.output)}), flush=True)
        print(f"ISAAC_CAMERA_SMOKE_{report['status'].upper()}", flush=True)
        return 0 if report["status"] == "pass" else 1
    except BaseException as exc:
        record_graphics_libraries()
        report["status"] = "fail"
        report["exception_type"] = type(exc).__name__
        report["exception"] = str(exc)
        report["traceback"] = traceback.format_exc()
        save_report()
        traceback.print_exc()
        print("ISAAC_CAMERA_SMOKE_FAIL", flush=True)
        return 1


if __name__ == "__main__":
    options = arguments()
    exit_code = run(options)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(exit_code)
