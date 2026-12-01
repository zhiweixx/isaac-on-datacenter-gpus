import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


export = module('export_report')
privacy = module('privacy_audit')


class PublicReportTests(unittest.TestCase):
    def probe(self):
        return {
            'status': 'pass', 'checks': {key: True for key in export.CAMERA_CHECKS},
            'resolution': [320, 240], 'python': '3.11.17', 'isaacsim_package_version': '5.1.0.0',
            'gpu_dynamics_enabled': True, 'physics': {'drop_m': 1.05},
            'camera_motion': {'observed_depth_median_drop_m': 0.5},
        }

    def test_private_fields_and_nested_strings_are_not_exported(self):
        raw = self.probe()
        secret = 'sk-' + 'x' * 40
        home = '/' + 'Users' + '/private-person'
        raw.update({'api_key': secret, 'traceback': home, 'cuda_visible_devices': 'GPU-' + 'a' * 32,
                    'nvidia_smi_gpu_inventory': [home], 'exception': secret})
        raw['physics']['private_note'] = secret
        raw['camera_motion']['private_note'] = home
        output = json.dumps(export.probe_summary(raw))
        self.assertNotIn(secret, output)
        self.assertNotIn(home, output)
        self.assertNotIn('cuda_visible_devices', output)

    def test_missing_checks_cannot_be_published_as_pass(self):
        raw = self.probe()
        del raw['checks']['camera_a_metric_depth']
        self.assertEqual(export.probe_summary(raw)['status'], 'fail')

    def test_cpu_physics_diagnostic_does_not_qualify_as_gpu_validation(self):
        raw = self.probe()
        raw['gpu_dynamics_enabled'] = False
        report = export.probe_summary(raw)
        self.assertEqual(report['status'], 'fail')
        self.assertFalse(report['checks']['gpu_dynamics_enabled'])

    def test_extracted_route_requires_matching_library_paths(self):
        raw = self.probe()
        raw['checks']['extracted_graphics_libraries_used'] = True
        raw['expected_graphics_root'] = '/workspace/private-driver'
        raw['loaded_graphics_libraries'] = ['/usr/lib/libGLX_nvidia.so.580.196.07']
        self.assertEqual(export.probe_summary(raw, True)['status'], 'fail')
        raw['loaded_graphics_libraries'] = ['/workspace/private-driver/libGLX_nvidia.so.580.196.07']
        report = export.probe_summary(raw, True)
        self.assertEqual(report['status'], 'pass')
        self.assertNotIn('/workspace/', json.dumps(report))
        raw['loaded_graphics_libraries'] = ['/workspace/private-driver/../other/libGLX_nvidia.so.580.196.07']
        self.assertEqual(export.probe_summary(raw, True)['status'], 'fail')

    def test_false_task_success_is_not_confused_with_pipeline_failure(self):
        summary = {'pipeline_pass': True, 'completed_episodes': 1,
                   'policy_kind': 'official_fixed_action_demo',
                   'camera_frames': [{'key': f'obs/vision/{name}/color', 'shape': [480, 640, 3], 'spatial_std': 20.0}
                                     for name in ('cam_head', 'cam_left_wrist', 'cam_right_wrist')]}
        report = export.episode_summary(summary, {'eval_time': 1, 'success_rate': 0.0, 'score': 0.0},
            '[Model] Generated action\n' * 400, 'env0 step: \x1b[92m800 / 800\x1b[0m\n')
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(report['task_success_rate'], 0.0)
        self.assertEqual(report['fixed_action_responses'], 400)
        self.assertEqual(report['maximum_observed_step'], 800)
        self.assertFalse(report['external_model_api_used'])
        del summary['policy_kind']
        self.assertIsNone(export.episode_summary(summary, {'eval_time': 1})['external_model_api_used'])
        self.assertEqual(export.episode_summary(summary, {'eval_time': 2})['status'], 'fail')
        summary['camera_frames'].pop()
        self.assertEqual(export.episode_summary(summary, {'eval_time': 1})['status'], 'fail')

    def test_nonfinite_values_do_not_leak_invalid_json(self):
        raw = self.probe()
        raw['physics']['drop_m'] = float('nan')
        raw['python'] = '.'.join(['203', '0', '113', '7'])
        report = export.probe_summary(raw)
        self.assertIsNone(report['cube_drop_m'])
        self.assertIsNone(report['python_version'])
        json.dumps(report, allow_nan=False)


class PrivacyAuditTests(unittest.TestCase):
    def test_detects_sensitive_values_without_returning_them(self):
        token = 'hf_' + 'z' * 35
        endpoint = '.'.join(['203', '0', '113', '7'])
        email = 'private.person' + '@' + 'example.test'
        home = '/' + 'home' + '/private-person'
        data = f'{token}\n{endpoint}\n{email}\n{home}\n'.encode()
        result = privacy.findings(Path('notes.md'), data)
        categories = {kind for _, kind in result}
        self.assertTrue({'api-token', 'network-endpoint', 'email-address', 'private-home-path'} <= categories)
        self.assertNotIn(token, repr(result))
        self.assertNotIn(endpoint, repr(result))

    def test_version_pins_and_loopback_are_allowed(self):
        cudnn = '.'.join(['9', '7', '1', '26'])
        text = f'isaacsim==5.1.0.0\nnvidia-cudnn-cu12=={cudnn}\nhttp://127.0.0.1:9000\n'
        self.assertEqual(privacy.findings(Path('config.txt'), text.encode()), [])
        self.assertEqual(privacy.findings(Path('install.sh'), b'uv pip install opencv-python-headless==4.11.0.86 pillow'), [])

    def test_raw_artifacts_are_rejected(self):
        self.assertIn((0, 'raw-or-private-artifact'), privacy.findings(Path('run.log'), b'no secrets here'))

    def test_ipv6_and_internal_hosts_are_reported_without_values(self):
        endpoint = ':'.join(['2001', 'db8', '', '7'])
        host = 'private-node' + '.' + 'internal'
        result = privacy.findings(Path('notes.md'), f'{endpoint}\n{host}'.encode())
        self.assertEqual({kind for _, kind in result}, {'network-endpoint', 'internal-hostname'})
        self.assertNotIn(endpoint, repr(result))

    def test_symlinks_are_not_followed(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / 'repo'
            root.mkdir()
            outside = Path(name) / 'outside.txt'
            outside.write_text('sk-' + 'x' * 40)
            (root / 'link.txt').symlink_to(outside)
            self.assertEqual(privacy.scan(root), [('link.txt', 0, 'symlink-requires-review')])

    def test_staged_scan_checks_the_index_not_clean_working_copy(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            token = 'sk-' + 'q' * 35
            path = root / 'notes.md'
            path.write_text(token)
            subprocess.run(['git', '-C', str(root), 'add', 'notes.md'], check=True)
            path.write_text('clean working file')
            findings = privacy.scan(root, staged=True)
            self.assertTrue(any(kind == 'api-token' for _, _, kind in findings))
            self.assertNotIn(token, repr(findings))

    def test_tracked_scan_does_not_skip_forced_private_directories(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            (root / 'work').mkdir()
            (root / 'work' / 'inventory.json').write_text('{}')
            subprocess.run(['git', '-C', str(root), 'add', '-f', 'work/inventory.json'], check=True)
            self.assertIn(('work/inventory.json', 0, 'private-output-directory'), privacy.scan(root, tracked=True))


if __name__ == '__main__':
    unittest.main()
