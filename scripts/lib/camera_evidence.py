"""Required ARX camera evidence, shared by capture and final smoke validation."""
from __future__ import annotations

import math

REQUIRED_ARX_CAMERAS = ("cam_head", "cam_left_wrist", "cam_right_wrist")


def camera_name_from_key(key):
    if not isinstance(key, str):
        return None
    parts = key.split("/")
    for index, part in enumerate(parts[:-2]):
        if part == "vision" and parts[index + 1] in REQUIRED_ARX_CAMERAS and parts[index + 2:] == ["color"]:
            return parts[index + 1]
    return None


def require_complete_camera_set(frames):
    """Return frames in configured order; missing/blank/ambiguous views fail."""
    if not isinstance(frames, list):
        raise ValueError("Camera evidence must be a list")
    found = {}
    for frame in frames:
        if not isinstance(frame, dict):
            raise ValueError("Invalid camera evidence record")
        name = camera_name_from_key(frame.get("key"))
        if name is None:
            continue
        if name in found:
            raise ValueError(f"Duplicate camera evidence: {name}")
        shape = frame.get("shape")
        if (not isinstance(shape, list) or len(shape) != 3 or shape[2] != 3
                or any(not isinstance(size, int) or isinstance(size, bool) for size in shape)
                or shape[0] < 16 or shape[1] < 16):
            raise ValueError(f"Invalid RGB shape for {name}")
        variation = frame.get("spatial_std")
        if (not isinstance(variation, (int, float)) or isinstance(variation, bool)
                or not math.isfinite(variation) or variation <= 0):
            raise ValueError(f"Blank or invalid camera evidence: {name}")
        found[name] = frame
    missing = set(REQUIRED_ARX_CAMERAS) - set(found)
    if missing:
        raise ValueError("Missing configured cameras: " + ", ".join(sorted(missing)))
    return [found[name] for name in REQUIRED_ARX_CAMERAS]


def complete_camera_set(frames):
    try:
        require_complete_camera_set(frames)
    except ValueError:
        return False
    return True
