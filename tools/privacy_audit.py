#!/usr/bin/env python3
"""Check candidate public files without echoing matched secret values."""
from __future__ import annotations

import argparse
import ipaddress
from pathlib import Path
import re
import subprocess
import sys

SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "work", "runs", "private", "downloads", "cache"}
RAW_SUFFIXES = {".log", ".npy", ".mp4", ".pem", ".key", ".zip", ".gz"}
PATTERNS = {
    "private-home-path": re.compile(r"(?:/Users/|/home/)[A-Za-z0-9_.-]+"),
    "private-key": re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    "api-token": re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|hf_[A-Za-z0-9]{25,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|(?:AKIA|ASIA)[A-Z0-9]{16})\b"),
    "gpu-uuid": re.compile(r"\bGPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b"),
    "machine-uuid": re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b"),
    "email-address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "mac-address": re.compile(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b"),
    "internal-hostname": re.compile(r"\b[A-Za-z0-9][A-Za-z0-9_.-]*\.(?:internal|localdomain|local)\b"),
}
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
IPV6 = re.compile(r"(?<![0-9A-Fa-f:])[0-9A-Fa-f:]*:[0-9A-Fa-f:]+(?![0-9A-Fa-f:])")
ALLOWED_EMAILS = {"git@github.com"}
ALLOWED_DOTTED_VERSIONS = {"5.1.0.0"}


def findings(path, data):
    issues = []
    if path.suffix.lower() in RAW_SUFFIXES:
        issues.append((0, "raw-or-private-artifact"))
    if path.name == ".env" or (path.name.startswith(".env.") and not path.name.endswith(".example")):
        issues.append((0, "environment-file"))
    if b"\0" in data:
        if path.suffix.lower() == '.png' and data.startswith(b'\x89PNG\r\n\x1a\n'):
            offset = 8
            while offset + 12 <= len(data):
                size = int.from_bytes(data[offset:offset + 4], 'big')
                kind = data[offset + 4:offset + 8]
                if kind in (b'tEXt', b'zTXt', b'iTXt', b'eXIf'):
                    issues.append((0, 'image-metadata-needs-review'))
                offset += size + 12
        else:
            issues.append((0, "unreviewed-binary"))
        return issues
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return issues + [(0, "unreviewed-binary")]
    for n, line in enumerate(text.splitlines(), 1):
        for category, pattern in PATTERNS.items():
            matches = pattern.findall(line)
            if category == "email-address":
                matches = [m for m in matches if m not in ALLOWED_EMAILS]
            if matches:
                issues.append((n, category))
        for candidate in IPV4.findall(line):
            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            # A package lock line is version data; allow the one Isaac package
            # version that otherwise resembles an IPv4 address. Other literals
            # require review, including unlabelled addresses copied from logs.
            prefix = line[:line.find(candidate)]
            package_pin = re.search(r"(?:^|\s|[\"'])[A-Za-z0-9_.-]+(?:==|>=|<=|~=)$", prefix)
            if str(address) not in {"127.0.0.1", "0.0.0.0"} and candidate not in ALLOWED_DOTTED_VERSIONS and not package_pin:
                issues.append((n, "network-endpoint"))
        for candidate in IPV6.findall(line):
            try:
                address = ipaddress.IPv6Address(candidate)
            except ValueError:
                continue
            if not address.is_loopback and not address.is_unspecified:
                issues.append((n, 'network-endpoint'))
    return sorted(set(issues))


def scan(root, staged=False, tracked=False):
    if staged or tracked:
        command = ["git", "-C", str(root), "ls-files", "-z"] if tracked else ["git", "-C", str(root), "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"]
        names = subprocess.check_output(command).decode().split("\0")
        candidates = [Path(n) for n in names if n]
    else:
        candidates = [p.relative_to(root) for p in root.rglob("*") if (p.is_file() or p.is_symlink()) and not any(part in SKIP_DIRS for part in p.relative_to(root).parts)]
    result = []
    for relative in sorted(candidates):
        if staged or tracked:
            if any(part in {"work", "runs", "private", "downloads", "cache", ".venv", ".codex", ".claude"} for part in relative.parts):
                result.append((relative.as_posix(), 0, 'private-output-directory'))
            mode = subprocess.check_output(["git", "-C", str(root), "ls-files", "-s", "--", relative.as_posix()]).decode().split()[0]
            if mode == '120000':
                result.append((relative.as_posix(), 0, 'symlink-requires-review'))
                continue
            data = subprocess.check_output(["git", "-C", str(root), "show", f":{relative.as_posix()}"])
        else:
            if (root / relative).is_symlink():
                result.append((relative.as_posix(), 0, 'symlink-requires-review'))
                continue
            data = (root / relative).read_bytes()
        result.extend((relative.as_posix(), n, category) for n, category in findings(relative, data))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--staged", action="store_true", help="Audit changed Git index contents, not working files")
    selection.add_argument("--tracked", action="store_true", help="Audit all tracked Git index contents (for CI)")
    args = parser.parse_args()
    issues = scan(args.root.resolve(), args.staged, args.tracked)
    for path, line, category in issues:
        print(f"{path}:{line}: {category}")
    if issues:
        print(f"Privacy audit found {len(issues)} issue(s); matched values were not printed.")
        return 1
    print("Privacy audit passed. Manually review publication scope and image metadata as well.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
