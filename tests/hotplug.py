"""Change virtual Wayland outputs while the same Windows process enumerates displays."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class Hotplug(unittest.TestCase):
    def test_outputs(self):
        world = World(self)
        world.run.chmod(0o700)
        app = world.app(desktop={'display': 'wayland', 'scaling': 'system'})
        (app.prefix / 'system.reg').unlink()
        downloads = world.home / 'Downloads'
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_name('drop.c'), '-o',
                        app.home / 'drop.exe', '-lole32', '-lgdi32', '-lshcore'], check=True)
        config = world.root / 'sway.conf'
        config.write_text('xwayland disable\noutput * mode 1280x800\n'
                          'for_window [title="^Transom outputs$"] floating enable\n')
        env = dict(os.environ, WLR_BACKENDS='headless', WLR_HEADLESS_OUTPUTS='1',
                   WLR_RENDERER='pixman', WLR_LIBINPUT_NO_DEVICES='1')
        for key in ('SWAYSOCK', 'I3SOCK', 'DISPLAY', 'DBUS_SESSION_BUS_ADDRESS'):
            env.pop(key, None)
        sway = subprocess.Popen(['sway', '-c', config], env=env)
        self.addCleanup(sway.wait, 5)
        self.addCleanup(sway.terminate)
        for _ in range(100):
            self.assertIsNone(sway.poll())
            ipc = list(world.run.glob('sway-ipc.*.sock'))
            sockets = [p for p in world.run.glob('wayland-*') if p.is_socket()]
            if ipc and sockets:
                break
            time.sleep(.1)
        self.assertEqual(len(ipc), 1)
        self.assertEqual(len(sockets), 1)

        def change(*args):
            subprocess.run(['swaymsg', '-s', ipc[0], '-q', *args], check=True, timeout=5)

        def expect(*dpi, moved=None):
            expected = sorted(f'{n} {n}' for n in dpi)
            if moved:
                expected.insert(0, ' '.join([str(moved)] * 4))
            path = downloads / 'changes'
            latest = []
            for _ in range(450):
                if task.done():
                    self.fail(f'probe exited {task.result()} {T.read_log(app)[-600:]}')
                if path.exists():
                    samples = path.read_text().split('\n\n')[:-1]
                    latest = []
                    for row in samples[-3:]:
                        window, *outputs = row.splitlines()
                        latest.append(([window] if moved else []) + sorted(outputs))
                    if latest == [expected] * 3:
                        return
                time.sleep(.1)
            self.fail(f'expected {expected}, got {latest}')

        with (patch.dict(os.environ, WAYLAND_DISPLAY=sockets[0].name), patch.object(T, 'RUNTIME', runtime),
              ThreadPoolExecutor(1) as executor):
            task = executor.submit(T.sandbox, app, 'timeout 150 wine "$HOME/drop.exe" --watch', work=False)
            try:
                expect(96)
                change('create_output')
                expect(96, 96)
                change('output', 'HEADLESS-2', 'scale', '1.25')
                expect(96, 120)
                change('output', 'HEADLESS-2', 'scale', '2')
                expect(96, 192)
                # Check the compositor move against the window DPI, its
                # current monitor on both axes, and the WM_DPICHANGED DPI.
                change('[title="^Transom outputs$"] move container to output HEADLESS-2')
                expect(96, 192, moved=192)
                change('[title="^Transom outputs$"] move container to output HEADLESS-1')
                expect(96, 192, moved=96)
                change('output', 'HEADLESS-2', 'disable')
                expect(96)
                change('output', 'HEADLESS-2', 'enable')
                expect(96, 192)
                change('output', 'HEADLESS-2', 'scale', '1.5')
                expect(96, 144)
                # A different output reusing the same display index must not
                # inherit the disabled output's mode or DPI.
                change('output', 'HEADLESS-2', 'disable')
                expect(96)
                change('create_output')
                expect(96, 96)
                change('output', 'HEADLESS-3', 'scale', '1.25')
                expect(96, 120)
                change('[title="^Transom outputs$"] move container to output HEADLESS-3')
                expect(96, 120, moved=120)
                change('[title="^Transom outputs$"] move container to output HEADLESS-1')
                expect(96, 120, moved=96)
            finally:
                (downloads / 'done').touch()
            self.assertEqual(task.result(timeout=20), 0)


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
