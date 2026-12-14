"""Batch selection and shared-video behavior, without game inputs."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from packager24 import build, desktop_runtime


class DualTargetTests(unittest.TestCase):
    def test_default_and_invalid_selection(self):
        with tempfile.TemporaryDirectory() as td, patch.object(build, '_single') as run:
            self.assertEqual(desktop_runtime.load_settings(Path(td))['abi'], 'armeabi-v7a')
            build.build(output_dir=td)
            self.assertEqual(run.call_args.kwargs['abi'], 'armeabi-v7a')
            with self.assertRaises(ValueError):
                build.build(abi='x86_64', output_dir=td)
            self.assertEqual(run.call_count, 1)

    def test_batch_keeps_one_video_and_two_packages(self):
        calls = []

        def fake(*, abi, output_dir, shared, keys_dir):
            calls.append(abi)
            output_dir.mkdir()
            if shared:
                self.assertTrue(shared['video'].exists())
            else:
                shared['video'] = output_dir.parent / 'client-videos-24.zip'
                shared['video'].write_bytes(b'video')
            (output_dir / 'sample.apk').write_text(abi)
            return dict(apk='sample.apk', apk_sha256=abi, video_zip_sha256='hash')

        with tempfile.TemporaryDirectory() as td, patch.object(build, '_single', side_effect=fake):
            out = Path(td)
            summary = build.build(abi='all', output_dir=out)
            self.assertEqual(calls, ['armeabi-v7a', 'x86'])
            self.assertEqual(summary['status'], 'success')
            for abi, label in build.TARGETS.items():
                self.assertEqual((out / ('B24-' + label + '.apk')).read_text(), abi)
                row = json.loads((out / label / 'build-receipt.json').read_bytes())
                self.assertTrue((out / label / row['external_pack']).is_file())
            self.assertEqual(len(list(out.rglob('*.zip'))), 1)

