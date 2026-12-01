#!/usr/bin/env bash
# Test PEAR-extracted graphics libraries through a private loader path.
# The host/kernel driver and the container's runtime-mounted libraries are untouched.
# First run 01_graphics_userspace.sh extract. The optional install action supplies
# missing system data such as /usr/share/nvidia/nvoptix.bin; the private loader
# path alone does not redirect every driver data-file lookup.
set -euo pipefail
umask 077
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || {
  echo 'This smoke test targets a Linux x86_64 GPU container.' >&2; exit 1;
}
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
dc_work_root
LABEL=${1:-camera-extracted}
for command_name in nvidia-smi python3 readelf; do
  command -v "$command_name" >/dev/null || { echo "Missing $command_name" >&2; exit 1; }
done
DRIVER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | sort -u)
[[ $DRIVER =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || {
  echo 'Could not identify one unambiguous loaded NVIDIA driver version.' >&2; exit 1;
}
STAGE=${NVIDIA_GRAPHICS_STAGE:-$WORK_ROOT/nvidia-graphics/$DRIVER}
[[ -f $STAGE/extracted.json ]] || {
  echo "Missing extraction receipt: $STAGE/extracted.json; run the extract action first." >&2; exit 1;
}
STAGE=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).resolve(strict=True))' "$STAGE")

python3 - "$STAGE" "$DRIVER" <<'PY'
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

stage = pathlib.Path(sys.argv[1])
driver = sys.argv[2]
receipt = json.loads((stage / 'extracted.json').read_text())
if receipt.get('driver_version') != driver or receipt.get('architecture') != 'x86_64':
    raise SystemExit('Extracted graphics version/architecture does not match the loaded driver')

def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()

files = receipt.get('files', {})
required = {f'libGLX_nvidia.so.{driver}', 'nvidia_icd.json', 'nvoptix.bin'}
if not required.issubset(files):
    raise SystemExit('Extraction receipt lacks the Vulkan graphics library, ICD, or OptiX data')
for name, expected in files.items():
    if pathlib.Path(name).name != name or name in ('.', '..'):
        raise SystemExit('Extraction receipt contains an invalid artifact path')
    path = stage / name
    if path.is_symlink() or not path.is_file() or sha(path) != expected:
        raise SystemExit(f'Extracted artifact changed or is not a regular staged file: {name}')

# Resolve ELF SONAMEs without changing the system loader cache or any /usr or /etc path.
aliases = {}
for name in files:
    if not name.startswith('lib'):
        continue
    output = subprocess.check_output(['readelf', '-d', str(stage / name)], text=True)
    match = re.search(r'\(SONAME\).*\[(.*?)\]', output)
    if not match or match[1] == name:
        continue
    soname = match[1]
    if pathlib.Path(soname).name != soname:
        raise SystemExit(f'Invalid ELF SONAME: {soname}')
    if soname in aliases and aliases[soname] != name:
        raise SystemExit(f'Conflicting staged SONAME: {soname}')
    aliases[soname] = name

for soname, name in aliases.items():
    alias, target = stage / soname, stage / name
    if alias.is_symlink():
        if alias.resolve() != target.resolve():
            raise SystemExit(f'Existing private SONAME points elsewhere: {alias}')
    elif alias.exists():
        if not alias.is_file() or sha(alias) != files[name]:
            raise SystemExit(f'Existing private SONAME has different bytes: {alias}')
    else:
        alias.symlink_to(name)

glx = stage / 'libGLX_nvidia.so.0'
if not glx.is_file() or glx.resolve() != (stage / f'libGLX_nvidia.so.{driver}').resolve():
    raise SystemExit('Private Vulkan driver SONAME does not resolve to the verified extracted library')
icd = json.loads((stage / 'nvidia_icd.json').read_text())
icd['ICD']['library_path'] = str(glx)
private_icd = stage / 'nvidia_icd.private.json'
temporary = stage / f'.nvidia_icd.private.{os.getpid()}.tmp'
try:
    temporary.write_text(json.dumps(icd, indent=2) + '\n')
    temporary.replace(private_icd)
finally:
    if temporary.exists():
        temporary.unlink()
print('Verified extracted driver:', driver)
print('Verified staged artifacts:', len(files))
print('Private SONAME aliases:', len(aliases))
print('Private Vulkan ICD:', private_icd)
PY

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
export WORK_ROOT
export LD_LIBRARY_PATH="$STAGE${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export NVIDIA_ICD_PATH="$STAGE/nvidia_icd.private.json"
export VK_ICD_FILENAMES="$NVIDIA_ICD_PATH" VK_DRIVER_FILES="$NVIDIA_ICD_PATH"
# The camera probe records /proc/self/maps and checks this root, so success establishes
# that the extracted graphics libraries were used rather than merely present on disk.
export EXPECTED_GRAPHICS_ROOT="$STAGE"
printf 'EXPECTED_GRAPHICS_ROOT=%s\n' "$EXPECTED_GRAPHICS_ROOT"
exec bash "$SCRIPT_DIR/04_isaac_smoke.sh" "$LABEL"
