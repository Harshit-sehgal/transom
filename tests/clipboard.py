"""Round-trip Linux selections through a real Win32 window on a private KWin seat."""
import base64
import struct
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
from virtual_display import compositor


class Clipboard(unittest.TestCase):
    def test_roundtrip(self):
        world = World(self)
        app = world.app(desktop={'display': 'wayland'})
        (app.prefix / 'system.reg').unlink()
        downloads = world.home / 'Downloads'
        shared = downloads / "Renée's #1.txt"
        second = downloads / '東京 + space.txt'
        second.touch()
        private = world.home / 'private'
        shared.touch()
        private.touch()
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_suffix('.c'), '-o',
                        app.home / 'clipboard.exe', '-lshell32'], check=True)
        samples = [
            ('text/plain;charset=utf-8', 'Héllo 世界\nsecond\r\nthird\n'.encode()),
            ('text/html', b'<strong>Transom</strong>'),
            ('image/png', base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')),
            ('text/uri-list', ('# selection\r\n' + shared.as_uri().replace('file:///', 'file://localhost/') +
                               '\r\n' + private.as_uri() + '\r\n' + second.as_uri() + '\r\n' +
                               shared.as_uri().replace('file:///', 'file://remote/') + '\r\n').encode()),
        ]
        for height, depth in ((1, 24), (-1, 32)):
            bitmap = struct.pack('<2sIHHIIiiHHIIiiII', b'BM', 58, 0, 0, 54, 40, 1, height, 1, depth, 0,
                                 4, 0, 0, 0, 0) + bytes((10, 30, 90, 0))
            samples.append(('image/bmp', bitmap))
        samples.append(('text/rtf', br'{\rtf1\ansi Transom \b bold\b0}'))
        with (compositor(world.run, 'kwin') as socket,
              patch.dict(os.environ, WAYLAND_DISPLAY=socket), patch.object(T, 'RUNTIME', runtime),
              ThreadPoolExecutor(2) as executor):
            env = dict(os.environ, WAYLAND_DISPLAY=socket, XDG_RUNTIME_DIR=str(world.run))
            task = executor.submit(T.sandbox, app, 'timeout 100 wine "$HOME/clipboard.exe"', work=False)

            def ready(i):
                until = time.monotonic() + 45
                while not (downloads / f'ready-{i}').exists():
                    if task.done() or time.monotonic() > until:
                        self.fail(f'clipboard stage {i} failed: {T.read_log(app)[-1000:]}')
                    time.sleep(.05)

            ready(0)
            for i, (mime, data) in enumerate(samples):
                with self.subTest(mime=mime):
                    if mime == 'text/html':
                        (downloads / 'read-text').touch()
                        ready('locked')
                    subprocess.run(['wl-copy', '--type', mime], input=data, env=env, check=True, timeout=5)
                    if mime == 'text/html':
                        # Confirm KWin received the new offer while Win32 still
                        # has the clipboard open, then let the reader release it.
                        types = subprocess.check_output(['wl-paste', '--list-types'], env=env, timeout=5)
                        self.assertIn(b'text/html', types.splitlines())
                        (downloads / 'copied-html').touch()
                    ready(i + 1)
                    for _ in range(30):
                        types = subprocess.check_output(['wl-paste', '--list-types'], env=env, timeout=5)
                        if b'wine' in types.lower():
                            break
                        time.sleep(.1)
                    self.assertIn(b'wine', types.lower())
                    paste = ['wl-paste', '--type', mime, '--no-newline']
                    if mime.startswith('text/plain'):
                        ready('paste')
                        request = executor.submit(subprocess.check_output, paste, env=env, timeout=5)
                        # Give KWin time to request the data under the reader lock.
                        time.sleep(.15)
                        (downloads / 'requested-text').touch()
                        actual = request.result(timeout=6)
                    else:
                        actual = subprocess.check_output(paste, env=env, timeout=5)
                    if mime == 'text/rtf':
                        self.assertIn(b'application/rtf', types.splitlines())
                        alias = subprocess.check_output(['wl-paste', '--type', 'application/rtf', '--no-newline'], env=env, timeout=5)
                        self.assertEqual(alias, data)
                    if mime == 'text/uri-list':
                        self.assertEqual([T.documents.local_path(uri) for uri in actual.decode().splitlines()], [shared, second])
                    elif mime.startswith('text/plain'):
                        self.assertEqual(actual, data.replace(b'\r\n', b'\n'))
                    else:
                        self.assertEqual(actual, data)
            (downloads / 'done').touch()
            self.assertEqual(task.result(timeout=30), 0)


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
