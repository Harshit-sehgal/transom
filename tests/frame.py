"""Verify the rendered edge of a custom-caption Windows app on a private X server."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class Frame(unittest.TestCase):
    def test_frame(self):
        app = World(self).app(desktop={'theme': 'dark'})
        (app.prefix / 'system.reg').unlink()
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_suffix('.c'),
                        '-o', app.home / 'frame.exe', '-ldwmapi', '-lgdi32'], check=True)
        with patch.object(T, 'RUNTIME', runtime):
            accent = T.theme_line(app.conf, None, 'aa00cc') if T.runtimes.metadata(runtime).get('appearance') == '1' else ''
            command = 'timeout 60 wine "$HOME/frame.exe"'
            result = T.sandbox(app, f'{accent} && {command} check' if accent else command, work=False)
        self.assertEqual(result, 0, T.read_log(app)[-800:])
        self.assertIn('frame passed', T.read_log(app))


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
