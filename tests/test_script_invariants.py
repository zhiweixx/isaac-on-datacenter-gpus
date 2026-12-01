"""CPU-only behavior tests. No GPU, network, root access, or /usr writes."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import subprocess
import os
import shutil
import unittest

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


graphics = module("graphics", ROOT / "scripts/lib/graphics.py")
preflight = module("preflight", ROOT / "scripts/preflight.py")
camera_evidence = module("camera_evidence", ROOT / "scripts/lib/camera_evidence.py")
pinned_checkout = module("pinned_checkout", ROOT / "scripts/lib/pinned_checkout.py")
DRIVER = "580.196.07"


class GraphicsTransactions(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.stage = self.root / "stage"
        self.source.mkdir()
        for name in graphics.expected_files(DRIVER):
            (self.source / name).write_bytes(("fixture artifact: " + name).encode())
        (self.source / "nvidia_icd.json").write_text(json.dumps({"file_format_version": "1.0.0", "ICD": {"library_path": "__NV_VK_ICD__"}}))
        self.receipt = graphics.stage_files(self.source, self.stage, DRIVER,
                                           "https://example.org/driver.run", "0" * 64, "a" * 40)
        self.layout = graphics.Layout(self.root / "container", mountinfo="")
        self.layout.cache.parent.mkdir(parents=True)
        self.layout.cache.write_bytes(b"original loader cache")
        self.manifest = self.root / "install.json"
        self.rebuilds = 0

    def rebuild(self):
        self.rebuilds += 1

    def soname(self, path):
        return "libGLX_nvidia.so.0" if path.name.startswith("libGLX_nvidia.so.") else path.name

    def plan(self):
        return graphics.plan_install(self.stage, self.receipt, self.layout, self.soname)

    def install(self):
        operations, preserved = self.plan()
        return graphics.apply_install(operations, preserved, self.receipt, self.manifest,
                                      self.layout, self.rebuild)

    def test_checksum_rejects_corruption_and_ambiguity(self):
        package, checksum = self.root / "package.run", self.root / "package.sha256sum"
        package.write_bytes(b"known package")
        digest = hashlib.sha256(package.read_bytes()).hexdigest()
        checksum.write_text(digest + "  package.run\n")
        self.assertEqual(graphics.verify_package(package, checksum), digest)
        package.write_bytes(b"changed package")
        with self.assertRaises(ValueError):
            graphics.verify_package(package, checksum)
        checksum.write_text(digest + "\n" + "1" * 64)
        with self.assertRaises(ValueError):
            graphics.verify_package(package, checksum)

    def test_private_stage_is_idempotent_and_tampering_is_not_overwritten(self):
        before = (self.stage / "extracted.json").read_bytes()
        graphics.stage_files(self.source, self.stage, DRIVER, "unused", "unused", "b" * 40)
        self.assertEqual((self.stage / "extracted.json").read_bytes(), before)
        artifact = self.stage / f"libGLX_nvidia.so.{DRIVER}"
        artifact.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            graphics.stage_files(self.source, self.stage, DRIVER, "unused", "unused", "b" * 40)
        self.assertEqual(artifact.read_bytes(), b"tampered")

    def test_tampered_receipt_cannot_escape_staging_directory(self):
        receipt = copy.deepcopy(self.receipt)
        receipt["files"]["../../outside"] = "0" * 64
        with self.assertRaises(ValueError):
            graphics.validate_receipt(self.stage, receipt, DRIVER)
        self.assertFalse(self.layout.libdir.exists())

    def test_existing_conflicting_library_is_preserved(self):
        target = self.layout.libdir / f"libGLX_nvidia.so.{DRIVER}"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"existing host content")
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(target.read_bytes(), b"existing host content")
        self.assertFalse(self.manifest.exists())

    def test_matching_mounted_library_is_preserved(self):
        target = self.layout.libdir / f"libGLX_nvidia.so.{DRIVER}"
        target.parent.mkdir(parents=True)
        target.write_bytes((self.stage / target.name).read_bytes())
        self.layout.mountinfo = f"3 1 8:1 / {target} ro - ext4 /dev/fixture ro\n"
        operations, preserved = self.plan()
        self.assertIn(str(target), preserved)
        self.assertNotIn(str(target), [item["path"] for item in operations])

    def test_additions_under_mounted_directory_are_rejected(self):
        self.layout.libdir.mkdir(parents=True)
        self.layout.mountinfo = f"3 1 8:1 / {self.layout.libdir} rw - ext4 /dev/fixture rw\n"
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(list(self.layout.libdir.iterdir()), [])

    def test_loader_cache_symlink_is_rejected(self):
        self.layout.cache.unlink()
        foreign = self.root / "foreign-cache"
        foreign.write_bytes(b"keep")
        self.layout.cache.symlink_to(foreign)
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(foreign.read_bytes(), b"keep")

    def test_install_and_rollback_touch_only_recipe_additions(self):
        self.layout.libdir.mkdir(parents=True)
        preserved = self.layout.libdir / f"libEGL_nvidia.so.{DRIVER}"
        preserved.write_bytes((self.stage / preserved.name).read_bytes())
        unrelated = self.layout.libdir / "unrelated.txt"
        unrelated.write_text("keep")
        manifest = self.install()
        self.assertEqual(manifest["state"], "installed")
        self.assertTrue((self.layout.libdir / "libGLX_nvidia.so.0").is_symlink())
        graphics.rollback(manifest, self.manifest, DRIVER, self.layout, self.rebuild)
        self.assertTrue(preserved.exists())
        self.assertEqual(unrelated.read_text(), "keep")
        self.assertFalse((self.layout.libdir / "libGLX_nvidia.so.0").exists())
        self.assertEqual(json.loads(self.manifest.read_text())["state"], "rolled_back")
        self.assertEqual(self.rebuilds, 2)

    def test_failed_install_does_not_claim_or_rollback_a_racing_file(self):
        operations, preserved = self.plan()
        raced = Path(operations[1]["path"])
        raced.parent.mkdir(parents=True)
        raced.write_bytes(b"another process owns this")
        with self.assertRaises(FileExistsError):
            graphics.apply_install(operations, preserved, self.receipt, self.manifest,
                                   self.layout, self.rebuild)
        manifest = json.loads(self.manifest.read_text())
        self.assertEqual(manifest["state"], "failed")
        self.assertNotIn(str(raced), [item["path"] for item in manifest["created"]])
        graphics.rollback(manifest, self.manifest, DRIVER, self.layout, self.rebuild)
        self.assertEqual(raced.read_bytes(), b"another process owns this")
        self.assertFalse(Path(operations[0]["path"]).exists())

    def test_rollback_refuses_a_modified_file_before_removing_anything(self):
        manifest = self.install()
        created = [Path(item["path"]) for item in manifest["created"] if item["kind"] == "file"]
        created[0].write_bytes(b"modified later")
        with self.assertRaises(ValueError):
            graphics.rollback(manifest, self.manifest, DRIVER, self.layout, self.rebuild)
        self.assertTrue(all(path.exists() for path in created))
        self.assertEqual(self.rebuilds, 1)

    def test_rollback_rejects_driver_change(self):
        manifest = self.install()
        with self.assertRaises(ValueError):
            graphics.rollback(manifest, self.manifest, "595.1", self.layout, self.rebuild)
        self.assertEqual(self.rebuilds, 1)


class HardwarePreflight(unittest.TestCase):
    def result(self, name="NVIDIA H200 NVL", capability="9.0", driver=DRIVER,
               cpu="x86_64", mig="Disabled"):
        gpu = {"index": 0, "name": name, "compute_capability": capability,
               "driver_version": driver, "mig_mode": mig}
        return preflight.evaluate(cpu, {"ID": "ubuntu", "VERSION_ID": "22.04"}, [gpu], 0, True)

    def test_reference_match_does_not_claim_rendering_success(self):
        result = self.result()
        self.assertTrue(result["stack_preconditions_passed"])
        self.assertTrue(result["matches_reference_environment"])
        self.assertFalse(result["rendering_validated"])

    def test_h100_can_use_hopper_candidate_without_claiming_validation(self):
        result = self.result(name="NVIDIA H100 SXM")
        self.assertTrue(result["stack_preconditions_passed"])
        self.assertFalse(result["matches_reference_environment"])
        self.assertTrue(result["warnings"])

    def test_blackwell_cannot_silently_use_hopper_build_target(self):
        for name, capability in (("NVIDIA B200", "10.0"), ("NVIDIA B300", "10.3")):
            with self.subTest(name=name):
                self.assertFalse(self.result(name=name, capability=capability)["stack_preconditions_passed"])

    def test_cpu_architecture_and_mig_are_separate_requirements(self):
        self.assertFalse(self.result(cpu="aarch64")["stack_preconditions_passed"])
        self.assertFalse(self.result(mig="Enabled")["stack_preconditions_passed"])


class WorkDirectoryGuards(unittest.TestCase):
    def shell(self, command, *args):
        return subprocess.run(["bash", "-c", 'source "$1/scripts/lib/common.sh"; ' + command,
                               "test", str(ROOT), *args], capture_output=True, text=True)

    def test_root_and_ambiguous_paths_are_rejected_without_writes(self):
        for path in ("/", "///", "/tmp/../", str(ROOT), str(ROOT) + "/"):
            with self.subTest(path=path):
                self.assertNotEqual(self.shell('dc_work_root "$2"', path).returncode, 0)

    def test_work_root_env_and_legacy_alias_are_respected(self):
        with tempfile.TemporaryDirectory() as directory:
            for command in ('WORK_ROOT="$2"; dc_work_root; printf "%s" "$WORK_ROOT"',
                            'unset WORK_ROOT; WORK_DIR="$2"; dc_work_root; printf "%s" "$WORK_ROOT"'):
                result = self.shell(command, directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(result.stdout), Path(directory).resolve())

    def test_fresh_output_guard_preserves_existing_results(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "run"
            self.assertEqual(self.shell('dc_new_run_dir "$2"', str(destination)).returncode, 0)
            sentinel = destination / "result.json"
            sentinel.write_text("existing evidence")
            result = self.shell('dc_new_run_dir "$2"', str(destination))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(sentinel.read_text(), "existing evidence")

    def test_only_ignored_work_subdirectory_is_allowed_inside_repository(self):
        for path in (ROOT / "docs/private-run", ROOT / "scripts/cache", ROOT / "reports/new-run"):
            self.assertNotEqual(self.shell('dc_work_root "$2"', str(path)).returncode, 0)
        self.assertEqual(self.shell('dc_work_root "$2"', str(ROOT / "work/private-run")).returncode, 0)

    def test_ignored_work_symlink_cannot_redirect_state_into_docs(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / 'repo'
            (repo / 'scripts/lib').mkdir(parents=True)
            (repo / 'configs').mkdir()
            (repo / 'docs').mkdir()
            (repo / 'work').mkdir()
            (repo / '.gitignore').write_text('/work/\n')
            shutil.copy2(ROOT / 'scripts/lib/common.sh', repo / 'scripts/lib/common.sh')
            shutil.copy2(ROOT / 'configs/isaac51-robodojo.env', repo / 'configs/isaac51-robodojo.env')
            subprocess.run(['git', 'init', str(repo)], check=True, capture_output=True)
            (repo / 'work/link').symlink_to(repo / 'docs', target_is_directory=True)
            result = subprocess.run(['bash', '-c', 'source "$1/scripts/lib/common.sh"; dc_work_root "$2"',
                                     'test', str(repo), str(repo / 'work/link/private-run')],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((repo / 'docs/private-run').exists())

    def test_actual_camera_script_rejects_reused_label_before_gpu_or_log_writes(self):
        for existing in ("results/previous", "logs/previous-gpu.csv", "logs/previous.exit"):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                mock_bin = root / "bin"
                mock_bin.mkdir()
                (mock_bin / "uname").write_text('#!/bin/sh\ncase "$1" in -s) echo Linux;; -m) echo x86_64;; esac\n')
                marker = root / "gpu-command-called"
                (mock_bin / "nvidia-smi").write_text('#!/bin/sh\ntouch "$GPU_TEST_MARKER"\nexit 88\n')
                for path in mock_bin.iterdir():
                    path.chmod(0o755)
                work = root / "work"
                sentinel = work / existing
                sentinel.parent.mkdir(parents=True, exist_ok=True)
                if existing.startswith("results/"):
                    sentinel.mkdir()
                    sentinel = sentinel / "result.json"
                sentinel.write_bytes(b"prior evidence must survive")
                before = {str(path.relative_to(work)): path.read_bytes() for path in work.rglob('*') if path.is_file()}
                env = dict(os.environ, PATH=str(mock_bin) + os.pathsep + os.environ['PATH'],
                           WORK_ROOT=str(work), OMNI_KIT_ACCEPT_EULA='YES', GPU_TEST_MARKER=str(marker))
                result = subprocess.run(['bash', str(ROOT / 'scripts/04_isaac_smoke.sh'), 'previous'],
                                        env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(marker.exists(), 'GPU inspection/telemetry should not start for a reused label')
                after = {str(path.relative_to(work)): path.read_bytes() for path in work.rglob('*') if path.is_file()}
                self.assertEqual(after, before)


class CompleteCameraEvidence(unittest.TestCase):
    def frames(self):
        return [{'key': 'obs/vision/' + name + '/color', 'shape': [480, 640, 3],
                 'spatial_std': 12.0, 'file': name + '.png'}
                for name in camera_evidence.REQUIRED_ARX_CAMERAS]

    def test_all_three_nonblank_views_are_required_and_returned_in_order(self):
        frames = self.frames()[::-1]
        result = camera_evidence.require_complete_camera_set(frames)
        self.assertEqual([camera_evidence.camera_name_from_key(frame['key']) for frame in result],
                         list(camera_evidence.REQUIRED_ARX_CAMERAS))
        self.assertTrue(camera_evidence.complete_camera_set(frames))

    def test_each_missing_view_prevents_capture_and_pass(self):
        for missing in range(3):
            with self.subTest(missing=missing):
                frames = [frame for index, frame in enumerate(self.frames()) if index != missing]
                self.assertFalse(camera_evidence.complete_camera_set(frames))
                with self.assertRaises(ValueError):
                    camera_evidence.require_complete_camera_set(frames)

    def test_blank_or_nonfinite_view_prevents_capture_and_pass(self):
        for index in range(3):
            for variation in (0.0, float('nan'), float('inf')):
                with self.subTest(index=index, variation=variation):
                    frames = self.frames()
                    frames[index]['spatial_std'] = variation
                    self.assertFalse(camera_evidence.complete_camera_set(frames))
                    with self.assertRaises(ValueError):
                        camera_evidence.require_complete_camera_set(frames)

    def test_duplicate_head_cannot_substitute_for_a_missing_wrist(self):
        frames = self.frames()
        frames[2] = copy.deepcopy(frames[0])
        self.assertFalse(camera_evidence.complete_camera_set(frames))

    def test_unrelated_camera_cannot_substitute_for_required_view(self):
        frames = self.frames()
        frames[2]['key'] = 'obs/vision/other_camera/color'
        self.assertFalse(camera_evidence.complete_camera_set(frames))


class InterruptedPinnedCheckout(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.origin = self.root / 'origin'
        self.origin.mkdir()
        self.git(self.origin, 'init')
        asset = self.origin / 'Assets/Robots/example.txt'
        asset.parent.mkdir(parents=True)
        asset.write_text('first version')
        self.git(self.origin, 'add', '.')
        self.git(self.origin, 'commit', '-m', 'fixture one')
        self.first = self.git(self.origin, 'rev-parse', 'HEAD').stdout.strip()
        asset.write_text('pinned version')
        self.git(self.origin, 'add', '.')
        self.git(self.origin, 'commit', '-m', 'fixture two')
        self.pin = self.git(self.origin, 'rev-parse', 'HEAD').stdout.strip()
        self.cache = self.root / 'cache'
        self.url = self.origin.as_uri()

    def git(self, path, *args):
        fixture_email = 'fixture' + '@' + 'example.invalid'
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME='Test Fixture', GIT_AUTHOR_EMAIL=fixture_email,
                   GIT_COMMITTER_NAME='Test Fixture', GIT_COMMITTER_EMAIL=fixture_email)
        return subprocess.run(['git', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null',
                               '-C', str(path), *args], check=True, text=True, capture_output=True, env=env)

    def unborn(self):
        self.cache.mkdir()
        self.git(self.cache, 'init')
        self.git(self.cache, 'remote', 'add', 'origin', self.url)

    def ensure(self):
        return pinned_checkout.ensure_checkout(self.cache, self.url, self.pin, configure_lfs=False)

    def test_first_checkout_and_repeated_checkout_are_pinned(self):
        self.assertEqual(self.ensure(), 'checked_out_pin')
        self.assertEqual(self.git(self.cache, 'rev-parse', 'HEAD').stdout.strip(), self.pin)
        self.assertEqual((self.cache / 'Assets/Robots/example.txt').read_text(), 'pinned version')
        self.assertEqual(self.ensure(), 'already_at_pin')

    def test_clean_unborn_cache_recovers_after_initialization_interruption(self):
        self.unborn()
        self.assertEqual(self.ensure(), 'checked_out_pin')
        self.assertEqual(self.git(self.cache, 'rev-parse', 'HEAD').stdout.strip(), self.pin)

    def test_clean_unborn_cache_recovers_after_fetch_without_refetch(self):
        self.unborn()
        self.git(self.cache, 'fetch', '--depth', '1', 'origin', self.pin)
        self.origin.rename(self.root / 'temporarily-unavailable-origin')
        self.assertEqual(self.ensure(), 'checked_out_pin')

    def test_wrong_origin_is_preserved(self):
        self.unborn()
        self.git(self.cache, 'remote', 'set-url', 'origin', (self.root / 'different-origin').as_uri())
        before = (self.cache / '.git/config').read_bytes()
        with self.assertRaises(ValueError):
            self.ensure()
        self.assertEqual((self.cache / '.git/config').read_bytes(), before)

    def test_wrong_head_is_preserved(self):
        pinned_checkout.ensure_checkout(self.cache, self.url, self.first, configure_lfs=False)
        with self.assertRaises(ValueError):
            self.ensure()
        self.assertEqual(self.git(self.cache, 'rev-parse', 'HEAD').stdout.strip(), self.first)
        self.assertEqual((self.cache / 'Assets/Robots/example.txt').read_text(), 'first version')

    def test_unborn_local_file_is_preserved(self):
        self.unborn()
        local = self.cache / 'notes.txt'
        local.write_text('local work')
        with self.assertRaises(ValueError):
            self.ensure()
        self.assertEqual(local.read_text(), 'local work')

    def test_tracked_edit_at_correct_head_is_preserved(self):
        self.ensure()
        asset = self.cache / 'Assets/Robots/example.txt'
        asset.write_text('local edit')
        with self.assertRaises(ValueError):
            self.ensure()
        self.assertEqual(asset.read_text(), 'local edit')

    def test_untracked_file_at_correct_head_is_left_alone(self):
        self.ensure()
        local = self.cache / 'notes.txt'
        local.write_text('untracked note')
        self.assertEqual(self.ensure(), 'already_at_pin')
        self.assertEqual(local.read_text(), 'untracked note')


if __name__ == "__main__":
    unittest.main()
