"""Run with python3 -I tests/picker.py RUNTIME. Needs MinGW and PyGObject."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class DialogTest(unittest.TestCase):
    def test_client(self):
        w = World(self)
        app = w.app()
        (app.prefix / 'system.reg').unlink()
        downloads = w.home / 'Downloads'
        shared = w.home / 'Work files'
        shared.mkdir()
        app.save(dict(app.conf, share=[str(shared)], desktop={'file_picker': 'native'}))
        original = downloads / 'example.txt'
        another = shared / 'another.txt'
        saved = shared / 'new é.txt'
        another.write_bytes(b'unchanged')

        def choose(bus, name, flags, suggestion, patterns, stopped):
            if len(calls) == 3:
                self.assertEqual(suggestion, 'draft.txt')
            calls.append((flags, patterns))
            return next(results)

        # Exercise the real sandbox bindings, request socket and path translation
        # on a desktop with a chooser but no Documents FUSE mount.
        from gi.repository import Gio
        with (patch.object(T, 'RUNTIME', runtime),
              patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent'),
              patch.object(Gio, 'bus_get_sync', return_value=None),
              patch.object(T.documents.Documents, 'call', side_effect=OSError('no Documents mount')),
              patch.object(T.desktop, 'introspect', return_value='org.freedesktop.portal.FileChooser'),
              patch.object(T.documents, 'choose', choose)):
            for arch in arches:
                original.write_bytes(b'original')
                saved.unlink(missing_ok=True)
                results = iter([[original], [], [original, another], [saved]])
                calls = []
                exe = app.home / (arch + '.exe')
                subprocess.run([arch + '-w64-mingw32-gcc', Path(__file__).with_suffix('.c'), '-o', exe,
                                '-lcomdlg32', '-lole32', '-luuid'], check=True)
                rc = T.sandbox(app, f'timeout 90 wine "$HOME/{arch}.exe"', work=False)
                log = T.read_log(app)
                self.assertEqual(rc, 0, arch + log)
                self.assertIn('picker passed', log)
                self.assertEqual(original.read_bytes(), b'edited')
                self.assertEqual(another.read_bytes(), b'unchanged')
                self.assertEqual(saved.read_bytes(), b'saved as')
                self.assertFalse((downloads / 'example.txt.tmp').exists())
                self.assertEqual(calls, [(0, '*.txt'), (1, '*.txt'), (2, ''), (1, '')])



if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    arches = sys.argv[1:] or ['x86_64', 'i686']
    if not set(arches) <= {'x86_64', 'i686'}:
        sys.exit('choose x86_64 or i686')
    unittest.main(argv=sys.argv[:1])
