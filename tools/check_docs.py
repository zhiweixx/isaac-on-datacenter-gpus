#!/usr/bin/env python3
"""Check local Markdown targets and configuration JSON without network requests."""
from __future__ import annotations
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


def slug(text):
    text = re.sub(r'<[^>]*>', '', text).strip().lower()
    text = re.sub(r'[^\w\- ]', '', text)
    return text.replace(' ', '-')


def main():
    root = Path(__file__).resolve().parents[1]
    errors = []
    checked = 0
    for path in sorted(root.rglob('*.md')):
        if any(part in {'.git', '.venv', 'work', 'runs', 'private'} for part in path.relative_to(root).parts):
            continue
        text = re.sub(r'```.*?```', lambda m: '\n' * m.group(0).count('\n'), path.read_text(), flags=re.S)
        for match in re.finditer(r'!?\[[^\]]*\]\(([^\s)]+)(?:\s+"[^"]*")?\)', text):
            target = match[1].strip('<>')
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc:
                continue
            relative = unquote(parsed.path)
            resolved = ((root / relative.lstrip('/')) if relative.startswith('/') else path.parent / relative).resolve() if relative else path
            line = text.count('\n', 0, match.start()) + 1
            if not resolved.is_relative_to(root) or not resolved.exists():
                errors.append(f'{path.relative_to(root)}:{line}: missing or outside-repository target')
                continue
            if parsed.fragment and resolved.suffix == '.md':
                headings = set()
                counts = {}
                for heading in re.findall(r'^#{1,6}\s+(.+?)\s*#*$', resolved.read_text(), flags=re.M):
                    value = slug(heading)
                    number = counts.get(value, 0)
                    counts[value] = number + 1
                    headings.add(value if number == 0 else f'{value}-{number}')
                if unquote(parsed.fragment) not in headings:
                    errors.append(f'{path.relative_to(root)}:{line}: missing Markdown heading')
            checked += 1
    for path in (root / 'configs').glob('*.json'):
        json.loads(path.read_text())
    matrix = json.loads((root / 'configs/hardware-matrix.json').read_text())
    for profile in matrix['profiles']:
        if profile.get('status') == 'validated':
            evidence = profile.get('evidence')
            if not evidence or not (root / evidence).is_file():
                errors.append('configs/hardware-matrix.json: validated profile lacks evidence')
                continue
            report = json.loads((root / evidence).read_text())
            environment = report.get('environment', {})
            if (environment.get('gpu_model', '').removeprefix('NVIDIA ') != profile['gpu']
                    or environment.get('driver_version') != profile.get('driver')
                    or environment.get('cpu_arch') != profile.get('cpu_architecture')):
                errors.append('configs/hardware-matrix.json: validated profile does not match its report')
            camera_pass = any(report.get(key, {}).get('status') == 'pass'
                              and report.get(key, {}).get('gpu_dynamics_enabled') is True
                              for key in ('isaac_original', 'isaac_extracted'))
            robo = report.get('robodojo', {})
            if not camera_pass or robo.get('status') != 'pass' or robo.get('required_camera_set_complete') is not True:
                errors.append('configs/hardware-matrix.json: validated profile lacks complete rendering/episode checks')
    for error in errors:
        print(error)
    print(f'Checked {checked} local Markdown links; {len(errors)} error(s).')
    return bool(errors)


if __name__ == '__main__':
    sys.exit(main())
