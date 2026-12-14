"""Run with BH24_X86_APK pointing at the signed local experimental APK."""
import os
import struct
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from packager24 import x86_layout as layout


class LayoutTests(unittest.TestCase):
    def test_wrong_base_rejected(self):
        with self.assertRaises(ValueError):
            layout.expand(b'')
        for va in (layout.CODE_BASE - 1, layout.CODE_BASE + layout.CODE_SIZE):
            with self.assertRaises(ValueError):
                layout.offset(va)


@unittest.skipUnless(os.environ.get('BH24_X86_APK'), 'requires signed B24 x86 build')
class CandidateTests(unittest.TestCase):
    def test_native_package(self):
        with zipfile.ZipFile(os.environ['BH24_X86_APK']) as apk:
            names = apk.namelist()
            self.assertEqual(len(names), len(set(names)))
            self.assertFalse(any('armeabi' in n or 'x86_64' in n for n in names))
            for prefix, count in (('lib/', 20), ('assets/chaquopy/bootstrap-native/', 12)):
                libs = [n for n in names if n.startswith(prefix)]
                self.assertEqual(len(libs), count)
                for n in libs:
                    self.assertTrue(n.startswith(prefix + 'x86/'))
                    with apk.open(n) as f:
                        head = f.read(20)
                    self.assertEqual(head[:6], b'\x7fELF\x01\x01')
                    self.assertEqual(head[18:], b'\x03\x00')
            self.assertIn('assets/chaquopy/stdlib-x86.imy', names)
            self.assertIn('assets/chaquopy/requirements-x86.imy', names)
            self.assertGreater(apk.getinfo('assets/client-resources.zip').file_size, 100000000)
            data = apk.read('lib/x86/libil2cpp.so')
        ph = struct.unpack_from('<I', data, 28)[0]
        loads = [layout.PH.unpack_from(data, ph + i*32) for i in range(6)]
        self.assertEqual([p[6] for p in loads if p[0] == 1], [5, 6, 5])
        self.assertEqual(loads[1][2] + loads[1][5], layout.BSS_END)
        self.assertEqual(loads[3][1:3], (layout.FILE_BASE, layout.CODE_BASE))
        for site, dest in (
            (0x2b80aa9, 0x4520000), (0x1258c3c, 0x4520200), (0x1258c7c, 0x4520240),
            (0x1e345b2, 0x4524000), (0x1ffaa79, 0x4524100), (0x22daeb2, 0x4524300),
            (0x181d63f, 0x4530000), (0x1b1bab4, 0x4530100), (0x2877064, 0x4530200),
        ):
            self.assertEqual(data[site], 0xe8 if site == 0x2877064 else 0xe9)
            self.assertEqual(site + 5 + struct.unpack_from('<i', data, site+1)[0], dest)
            self.assertTrue(any(data[layout.offset(dest):layout.offset(dest)+16]))


if __name__ == '__main__':
    unittest.main()
