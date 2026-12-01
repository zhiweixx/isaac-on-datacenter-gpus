#!/usr/bin/env python3
"""Verified userspace graphics staging and reversible container-only additions.

The CLI never accepts a system-root override. Tests call the pure filesystem
functions with temporary directories; normal install/rollback always targets
the current container and refuses execution outside it.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

LIBRARIES = (
    "libGLX_nvidia", "libEGL_nvidia", "libnvidia-glcore", "libnvidia-eglcore",
    "libnvidia-glsi", "libnvidia-tls", "libnvidia-rtcore", "libnvidia-glvkspirv",
    "libnvidia-gpucomp", "libnvoptix", "libnvidia-ngx",
)


def validate_driver(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", version):
        raise ValueError("Invalid or ambiguous NVIDIA driver version")


def expected_files(version):
    validate_driver(version)
    return [f"{name}.so.{version}" for name in LIBRARIES] + ["libnvidia-api.so.1", "nvoptix.bin", "nvidia_icd.json"]


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_package(package, checksum):
    hashes = re.findall(r"\b[0-9a-fA-F]{64}\b", Path(checksum).read_text())
    if len(hashes) != 1 or sha(package) != hashes[0].lower():
        raise ValueError("Driver package checksum is ambiguous or does not match; no extraction performed")
    return hashes[0].lower()


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def validate_receipt(stage, receipt, driver):
    stage = Path(stage)
    validate_driver(driver)
    if receipt.get("driver_version") != driver or receipt.get("architecture") != "x86_64":
        raise ValueError("Extracted userspace version/architecture does not match the loaded driver")
    files = receipt.get("files", {})
    if set(files) != set(expected_files(driver)):
        raise ValueError("Unexpected files in extraction receipt")
    for name, digest in files.items():
        path = stage / name
        if path.is_symlink() or not path.is_file() or sha(path) != digest:
            raise ValueError(f"Staged artifact changed or is not a regular file: {name}")


def stage_files(source, stage, driver, package_url, checksum_text, pear_commit):
    source, stage = Path(source), Path(stage)
    names = expected_files(driver)
    if stage.exists() and any(stage.iterdir()):
        receipt = json.loads((stage / "extracted.json").read_text())
        validate_receipt(stage, receipt, driver)
        return receipt
    for name in names:
        path = source / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Required artifact missing from exact-version package: {name}")
    stage.mkdir(parents=True, exist_ok=True)
    for name in names:
        if name != "nvidia_icd.json":
            shutil.copy2(source / name, stage / name)
    icd = (source / "nvidia_icd.json").read_text().replace("__NV_VK_ICD__", "libGLX_nvidia.so.0")
    json.loads(icd)
    (stage / "nvidia_icd.json").write_text(icd)
    receipt = {
        "driver_version": driver, "architecture": "x86_64", "package_url": package_url,
        "package_sha256_text": checksum_text.strip(), "pear_commit": pear_commit,
        "files": {name: sha(stage / name) for name in names},
    }
    write_json(stage / "extracted.json", receipt)
    return receipt


class Layout:
    def __init__(self, root=Path("/"), mountinfo=None):
        self.root = Path(root).resolve()
        self.libdir = self.root / "usr/lib/x86_64-linux-gnu"
        self.icd = self.root / "etc/vulkan/icd.d/nvidia_icd.json"
        self.optix = self.root / "usr/share/nvidia/nvoptix.bin"
        self.cache = self.root / "etc/ld.so.cache"
        self.mountinfo = Path("/proc/self/mountinfo").read_text() if mountinfo is None else mountinfo

    def is_mounted(self, path):
        path = Path(path).absolute()
        candidates = {str(path), str(path.parent.resolve() / path.name)}
        for line in self.mountinfo.splitlines():
            fields = line.split()
            if len(fields) < 5:
                continue
            mount = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), fields[4])
            if mount != "/" and any(candidate == mount or candidate.startswith(mount.rstrip("/") + "/") for candidate in candidates):
                return True
        return False

    def assert_allowed(self, path):
        path = Path(path).absolute()
        if not path.parent.resolve().is_relative_to(self.root):
            raise ValueError("Destination escapes the installation filesystem")
        if path in (self.icd, self.optix):
            return
        if path.parent != self.libdir:
            raise ValueError("Unexpected installation destination")
        library_names = (*LIBRARIES, "libnvidia-api")
        if not any(re.fullmatch(re.escape(name) + r"\.so(?:\.[0-9]+)+", path.name) for name in library_names):
            raise ValueError("Unexpected NVIDIA library destination")


def exists(path):
    return Path(path).exists() or Path(path).is_symlink()


def read_soname(path):
    text = subprocess.check_output(["readelf", "-d", str(path)], text=True)
    match = re.search(r"\(SONAME\).*\[(.*?)\]", text)
    return match[1] if match else None


def plan_install(stage, receipt, layout, soname_reader=read_soname):
    stage = Path(stage)
    validate_receipt(stage, receipt, receipt["driver_version"])
    operations, preserved = [], []
    if layout.cache.is_symlink() or layout.is_mounted(layout.cache):
        raise ValueError("Refusing to update a mounted loader cache")

    def file(source, target, strict=True):
        layout.assert_allowed(target)
        digest = sha(source)
        if exists(target):
            if strict and (not target.is_file() or sha(target) != digest):
                raise ValueError(f"Existing file differs; preserved without overwrite: {target}")
            preserved.append(str(target))
            return
        if layout.is_mounted(target):
            raise ValueError(f"Refusing an addition under a separate/bind mount: {target}")
        operations.append({"kind": "file", "path": str(target), "source": str(source), "sha256": digest})

    for name in receipt["files"]:
        if name.startswith("lib"):
            file(stage / name, layout.libdir / name)
    for name in receipt["files"]:
        if not name.startswith("lib"):
            continue
        soname = soname_reader(stage / name)
        if not soname or soname == name:
            continue
        alias = layout.libdir / soname
        layout.assert_allowed(alias)
        if Path(soname).name != soname:
            raise ValueError("Invalid SONAME")
        if exists(alias):
            if not alias.is_file() or sha(alias) != receipt["files"][name]:
                raise ValueError(f"Existing SONAME differs; preserved without overwrite: {alias}")
            preserved.append(str(alias))
        elif layout.is_mounted(alias):
            raise ValueError(f"Refusing mounted SONAME destination: {alias}")
        else:
            operations.append({"kind": "symlink", "path": str(alias), "target": name})
    file(stage / "nvidia_icd.json", layout.icd, strict=False)
    file(stage / "nvoptix.bin", layout.optix)
    return operations, preserved


def ldconfig():
    subprocess.run(["ldconfig", "-X"], check=True)


def apply_install(operations, preserved, receipt, manifest_path, layout, rebuild_cache=ldconfig):
    manifest_path = Path(manifest_path)
    if manifest_path.exists() and json.loads(manifest_path.read_text()).get("state") != "rolled_back":
        raise ValueError("An install manifest already exists; inspect it or rollback before reinstalling")
    backup = manifest_path.parent / ("loader-cache-before-" + datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    backup.mkdir()
    if layout.cache.exists():
        shutil.copy2(layout.cache, backup / "ld.so.cache")
    manifest = {"driver_version": receipt["driver_version"], "state": "installing", "created": [],
                "planned": operations, "preserved_existing_paths": preserved,
                "loader_cache_backup": str(backup), "pear_commit": receipt["pear_commit"]}
    write_json(manifest_path, manifest)
    try:
        for item in operations:
            target = Path(item["path"])
            layout.assert_allowed(target)
            if layout.is_mounted(target):
                raise ValueError("Destination became mounted after planning")
            target.parent.mkdir(parents=True, exist_ok=True)
            if item["kind"] == "symlink":
                target.symlink_to(item["target"])
            else:
                fd, temporary = tempfile.mkstemp(prefix=".graphics-copy-", dir=target.parent)
                try:
                    with os.fdopen(fd, "wb") as out, Path(item["source"]).open("rb") as src:
                        shutil.copyfileobj(src, out)
                        out.flush()
                        os.fsync(out.fileno())
                    if sha(temporary) != item["sha256"]:
                        raise ValueError("Artifact changed during copy")
                    os.chmod(temporary, 0o644)
                    # Hard-link creation is atomic and cannot replace an existing file.
                    os.link(temporary, target)
                finally:
                    os.unlink(temporary)
            manifest["created"].append(item)
            write_json(manifest_path, manifest)
        rebuild_cache()
        manifest["state"] = "installed"
        write_json(manifest_path, manifest)
        return manifest
    except Exception:
        manifest["state"] = "failed"
        write_json(manifest_path, manifest)
        raise


def rollback(manifest, manifest_path, driver, layout, rebuild_cache=ldconfig):
    if manifest["driver_version"] != driver:
        raise ValueError("Loaded driver changed since installation")
    if layout.cache.is_symlink() or layout.is_mounted(layout.cache):
        raise ValueError("Refusing to update a mounted loader cache")
    removable, conflicts = [], []
    for item in reversed(manifest["created"]):
        path = Path(item["path"])
        layout.assert_allowed(path)
        if not exists(path):
            continue
        matches = ((path.is_symlink() and os.readlink(path) == item["target"])
                   if item["kind"] == "symlink"
                   else (path.is_file() and not path.is_symlink() and sha(path) == item["sha256"]))
        if layout.is_mounted(path) or not matches:
            conflicts.append(str(path))
        else:
            removable.append(path)
    if conflicts:
        raise ValueError("Rollback preserved changed/mounted paths: " + ", ".join(conflicts))
    for path in removable:
        path.unlink()
    rebuild_cache()
    manifest["state"] = "rolled_back"
    write_json(manifest_path, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    check = commands.add_parser("verify-package")
    check.add_argument("package", type=Path)
    check.add_argument("checksum", type=Path)
    stage = commands.add_parser("stage")
    for name in ("source", "stage", "driver", "package_url", "checksum", "pear_commit"):
        stage.add_argument(name)
    for name in ("install", "rollback"):
        command = commands.add_parser(name)
        command.add_argument("stage", type=Path)
        command.add_argument("manifest", type=Path)
        command.add_argument("driver")
    args = parser.parse_args()
    if args.action == "verify-package":
        print("Verified NVIDIA package SHA-256:", verify_package(args.package, args.checksum))
    elif args.action == "stage":
        stage_files(args.source, args.stage, args.driver, args.package_url, Path(args.checksum).read_text(), args.pear_commit)
        print("Verified userspace artifacts staged; no system or kernel installation performed.")
    else:
        if os.geteuid() != 0 or not (Path("/.dockerenv").is_file() or Path("/run/.containerenv").is_file()):
            raise SystemExit("Installation/rollback requires root inside a recognized container")
        validate_driver(args.driver)
        actual = subprocess.check_output(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"], text=True)
        if set(actual.split()) != {args.driver}:
            raise SystemExit("Requested userspace version does not match the loaded NVIDIA driver")
        layout = Layout()
        if args.action == "rollback":
            rollback(json.loads(args.manifest.read_text()), args.manifest, args.driver, layout)
            print("Removed only unchanged recipe-added files/links and rebuilt the loader cache.")
        else:
            receipt = json.loads((args.stage / "extracted.json").read_text())
            validate_receipt(args.stage, receipt, args.driver)
            operations, preserved = plan_install(args.stage, receipt, layout)
            apply_install(operations, preserved, receipt, args.manifest, layout)
            print(f"Installed {len(operations)} missing files/links; preserved {len(preserved)} existing paths.")


if __name__ == "__main__":
    main()
