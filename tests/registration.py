"""Check failed COM registration and retry on an extracted candidate runtime."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class Registration(unittest.TestCase):
    def test_retry_after_failed_marshal(self):
        world = World(self)
        app = world.app(desktop={'display': 'x11'})
        (app.prefix / 'system.reg').unlink()
        for arch, bits in [('x86_64', 64), ('i686', 32)]:
            with self.subTest(arch=arch):
                exe = app.home / f'register-{bits}.exe'
                subprocess.run([arch + '-w64-mingw32-gcc', Path(__file__).with_suffix('.c'),
                                '-o', exe, '-lole32', '-luuid'], check=True)
                with patch.object(T, 'RUNTIME', runtime):
                    code = T.sandbox(app, f'timeout 80 wine "$HOME/{exe.name}"', work=False)
                trace = T.read_log(app)
                self.assertEqual(code, 0, trace[-2000:])
                self.assertIn(f'Registration retry passed ({bits}-bit)', trace)
                self.assertNotIn('wine: Unhandled', trace)


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
