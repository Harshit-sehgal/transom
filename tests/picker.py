"""Run with python3 -I tests/picker.py RUNTIME. Needs MinGW and PyGObject."""
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World
from virtual_display import compositor


class DialogTest(unittest.TestCase):
    def test_client(self):
        address = os.environ.get('DBUS_SESSION_BUS_ADDRESS')
        data_dirs = os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share')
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

        real_choose = T.documents.choose
        screen = os.getenv('TRANSOM_TEST_GTK_DISPLAY') if os.getenv('TRANSOM_TEST_PORTAL_ROOT') else None
        if screen:
            import gtk_chooser
            folder = w.home / 'Batch'
            folder.mkdir()
            multiple = [folder / 'one.txt', folder / 'two.txt']
            for f in multiple:
                f.touch()
        else:
            multiple = [original, another]

        def choose(bus, name, flags, suggestion, patterns, stopped):
            if len(calls) == 3:
                self.assertEqual(suggestion, 'draft.txt')
            calls.append((flags, patterns))
            parents.append(stopped.parent)
            folders.append(stopped.folder_hint)
            targets = next(results)
            if screen:
                return gtk_chooser.select(real_choose, screen, targets, bus, name, flags, suggestion, patterns, stopped)
            return targets

        # Keep FileChooser deterministic in both modes. In the live test no
        # selected directory is mounted into the guest and all files need FUSE.
        from gi.repository import Gio
        with ExitStack() as stack:
            stack.enter_context(patch.object(T, 'RUNTIME', runtime))
            backend = os.getenv('TRANSOM_TEST_PICKER_COMPOSITOR')
            if backend:
                stack.enter_context(patch.dict(os.environ, XDG_DATA_DIRS=data_dirs))
                socket = stack.enter_context(compositor(w.run, backend))
                stack.enter_context(patch.dict(os.environ, WAYLAND_DISPLAY=socket))
                app.save(dict(app.conf, desktop=dict(file_picker='native', display='wayland')))
            if not screen:
                stack.enter_context(patch.object(T.desktop, 'introspect', return_value='org.freedesktop.portal.FileChooser'))
            else:
                stack.enter_context(patch.object(T.documents, 'PICKER_TIMEOUT', 12))
            stack.enter_context(patch.object(T.documents, 'choose', choose))
            if private := os.environ.get('TRANSOM_TEST_PORTAL_ROOT'):
                self.assertEqual(address, 'unix:path=' + private + '/bus')
                stack.enter_context(patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address))
                self.assertTrue((Path(private) / 'doc').is_mount())
                app.save(dict(app.conf, downloads=False, share=[]))
            else:
                stack.enter_context(patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent'))
                stack.enter_context(patch.object(Gio, 'bus_get_sync', return_value=None))
                stack.enter_context(patch.object(T.documents.Documents, 'call', side_effect=OSError('no Documents mount')))
            features = T.desktop.features(T.runtimes.metadata(runtime))
            classic = features['picker_multi'] and not private
            for arch in arches:
                original.write_bytes(b'original')
                saved.unlink(missing_ok=True)
                results = iter([[original], [], multiple, [saved], [another, saved], [another, saved]])
                calls, parents, folders = [], [], []
                exe = app.home / (arch + '.exe')
                subprocess.run([arch + '-w64-mingw32-gcc', Path(__file__).with_suffix('.c'), '-o', exe,
                                '-lcomdlg32', '-lole32', '-luuid'], check=True)
                prefix = 'TRANSOM_TEST_CLASSIC=1 ' if classic else ''
                rc = T.sandbox(app, prefix + f'timeout 90 wine "$HOME/{arch}.exe"', work=False)
                log = T.read_log(app)
                self.assertEqual(rc, 0, arch + log)
                self.assertIn('picker passed', log)
                if features['picker_parent']:
                    for parent in parents:
                        self.assertRegex(parent, r'^wayland:[ -~]+$' if backend else r'^x11:[0-9a-f]+$')
                self.assertEqual(folders[1:3], [downloads, downloads])
                self.assertEqual(original.read_bytes(), b'edited')
                self.assertEqual(another.read_bytes(), b'unchanged')
                self.assertEqual(saved.read_bytes(), b'saved as')
                self.assertFalse((downloads / 'example.txt.tmp').exists())
                expected = [(0, '*.txt'), (1, '*.txt'), (2, '*.txt' if classic else ''), (1, '')]
                if classic:
                    expected.extend([(18, '*.txt')] * 2)
                self.assertEqual(calls, expected)



if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    arches = sys.argv[1:] or ['x86_64', 'i686']
    if not set(arches) <= {'x86_64', 'i686'}:
        sys.exit('choose x86_64 or i686')
    unittest.main(argv=sys.argv[:1])
