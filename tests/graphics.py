"""Compile and run Windows rendering probes in a disposable prefix."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World
from virtual_display import weston


class Graphics(unittest.TestCase):
    def check_backend(self, world, display):
        app = world.app(desktop={'display': display})
        (app.prefix / 'system.reg').unlink()
        for arch in arches:
            with self.subTest(arch=arch):
                subprocess.run([arch + '-w64-mingw32-gcc', Path(__file__).with_suffix('.c'),
                                '-o', app.home / f'{arch}.exe', '-lgdi32', '-lopengl32', '-ld3d9'], check=True)
                with patch.object(T, 'RUNTIME', runtime):
                    result = T.sandbox(app, f'timeout 80 wine "$HOME/{arch}.exe"', work=False)
                trace = T.read_log(app)
                self.assertEqual(result, 0, trace[-1500:])
                self.assertIn('OpenGL renderer:', trace)
                self.assertIn('graphics passed ' + arch, trace)
                print(display, arch, [line for line in trace.splitlines() if 'OpenGL renderer:' in line][-1])

    def test_x11(self):
        self.check_backend(World(self), 'x11')

    def test_wayland(self):
        world = World(self)
        # Keep the probe windows at their requested size. Weston's kiosk
        # shell forces fullscreen and can crash between the two launches.
        with weston(world.run, desktop=True) as socket, patch.dict(os.environ, WAYLAND_DISPLAY=socket):
            self.check_backend(world, 'wayland')


if __name__ == '__main__':
    runtime = Path(sys.argv[1]).resolve()
    arches = sys.argv[2:] or ['x86_64', 'i686']
    if not set(arches) <= {'x86_64', 'i686'}:
        sys.exit('choose x86_64 or i686')
    del sys.argv[1:]
    unittest.main()
