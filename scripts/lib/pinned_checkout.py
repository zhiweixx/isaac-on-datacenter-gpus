#!/usr/bin/env python3
"""Recover an interrupted clean asset checkout without replacing local work."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess


def git(path, *args, check=True):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    return subprocess.run(["git", "-C", str(path), *args], text=True, capture_output=True,
                          check=check, env=env)


def ensure_checkout(path, origin, commit, configure_lfs=True):
    """Create or resume a matching-origin clean repository at an exact commit.

    An existing different HEAD, unknown origin, or tracked edit is preserved
    and rejected. A clean unborn repo is the only recovery case that checks out.
    Untracked files on an already-correct HEAD are left alone (generated robot
    configs are commonly untracked); no checkout operation runs in that case.
    """
    path = Path(path)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected a full immutable Git commit SHA")
    if not (path / ".git").is_dir():
        if path.exists():
            raise ValueError("Asset cache exists but is not a Git repository; preserved")
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", str(path)], check=True, capture_output=True, text=True)
        git(path, "remote", "add", "origin", origin)
    actual_origin = git(path, "remote", "get-url", "origin", check=False)
    if actual_origin.returncode != 0 or actual_origin.stdout.strip() != origin:
        raise ValueError("Asset cache origin does not match; preserved without fetching")
    head = git(path, "rev-parse", "--verify", "HEAD", check=False)
    if head.returncode == 0 and head.stdout.strip() != commit:
        raise ValueError("Asset cache has a different HEAD; preserved without checkout")
    if head.returncode == 0:
        if git(path, "diff", "--quiet", "HEAD", "--", check=False).returncode != 0:
            raise ValueError("Asset cache has tracked edits; preserved without checkout")
        return "already_at_pin"
    if git(path, "status", "--porcelain", "--untracked-files=all").stdout.strip():
        raise ValueError("Unborn asset cache has local files; preserved without checkout")
    # Retry-safe for interruption after init, fetch, or sparse-checkout setup.
    if configure_lfs:
        git(path, "lfs", "install", "--local")
    git(path, "sparse-checkout", "init", "--cone")
    git(path, "sparse-checkout", "set", "Assets")
    available = git(path, "cat-file", "-e", commit + "^{commit}", check=False)
    if available.returncode != 0:
        git(path, "fetch", "--depth", "1", "origin", commit)
    git(path, "checkout", "--detach", commit)
    if git(path, "rev-parse", "HEAD").stdout.strip() != commit:
        raise RuntimeError("Asset checkout did not reach the requested commit")
    return "checked_out_pin"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("origin")
    parser.add_argument("commit")
    args = parser.parse_args()
    try:
        print(ensure_checkout(args.path, args.origin, args.commit))
    except (ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Pinned asset checkout failed: {exc}") from exc


if __name__ == "__main__":
    main()
