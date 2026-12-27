"""Run with python3 -I tests/open_with.py RUNTIME. Needs MinGW, Xvfb, xwininfo and gio."""
from pathlib import Path
import json
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World
from virtual_display import window_tree


class DialogTest(unittest.TestCase):
    def test_open_with_while_running(self):
        self.open_with(remember=False)

    def test_open_remembered_while_running(self):
        self.open_with(remember=True)

    def test_staged_replacement_without_portal(self):
        w = World(self)
        T.RUNTIME.rename(w.root / 'fake')
        T.RUNTIME.symlink_to(runtime)
        app = w.app(entries={'editor': dict(title='Editor', exe=r'C:\stage.exe')}, downloads=False)
        (app.prefix / 'system.reg').unlink()
        subprocess.run(['x86_64-w64-mingw32-gcc', '-municode', Path(__file__).with_name('stage.c'),
                        '-o', app.prefix / 'drive_c/stage.exe'], check=True)
        project = w.home / 'Private'
        project.mkdir()
        source = project / "Résumé #2.txt"
        neighbor = project / 'neighbor.txt'
        source.write_bytes(b'original')
        neighbor.write_bytes(b'private')
        result = w.cli('documents', 'stage', app.name, source, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        row, = json.loads(w.cli('documents', 'pending').stdout)
        self.assertEqual(row['files'], [source.name])
        self.assertEqual(source.read_bytes(), b'original')
        self.assertEqual(neighbor.read_bytes(), b'private')
        output = project / 'recovered.txt'
        result = w.cli('documents', 'recover', row['id'], output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_bytes(), b'saved from Wine', T.read_log(app))

    def open_with(self, remember):
        w = World(self)
        T.RUNTIME.rename(w.root / 'fake')
        T.RUNTIME.symlink_to(runtime)
        app = w.app(entries={'notepad': dict(title='Notepad', exe=r'C:\windows\system32\notepad.exe')})
        (app.prefix / 'system.reg').unlink()
        shared = w.home / 'Work files'
        shared.mkdir()
        first = w.home / 'Downloads/first.txt'
        second = shared / "Mélanie's file #2.txt"
        first.write_text('first document')
        second.write_text('second document')
        exe = app.home / 'test-notepad.exe'
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_name('notepad.c'), '-o', exe], check=True)

        def cli(*args):
            result = w.cli(*args, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)

        # Register a pre-existing default handler inside this disposable XDG home.
        menu = w.home / '.local/share/applications'
        menu.mkdir(parents=True)
        w.env.update(TRANSOM_MENU=str(menu), XDG_DATA_DIRS='/usr/share', LC_ALL='C.UTF-8')
        (menu / 'original.desktop').write_text('[Desktop Entry]\nName=Original\nType=Application\n'
                                               'Exec=/usr/bin/true %U\nMimeType=text/plain;\n')
        (w.home / '.config/mimeapps.list').write_text('[Default Applications]\ntext/plain=original.desktop\n')
        entry = menu / 'transom-demo.notepad.desktop'

        def handlers():
            return subprocess.check_output(['gio', 'mime', 'text/plain'], env=w.env, text=True)

        def launch(path):
            subprocess.run(['gio', 'launch', entry, path.as_uri()], env=w.env, check=True, timeout=10)

        def wait_for(check, timeout=60):
            deadline = time.monotonic() + timeout
            while not check():
                if time.monotonic() > deadline:
                    self.fail('Timed out waiting for Notepad: ' + T.read_log(app))
                time.sleep(.2)

        if remember:
            cli('documents', 'remember', app.name, 'rw', str(second))
        else:
            cli('permissions', 'grant', app.name, str(shared))
        cli('desktop', 'associate', app.name, 'text/plain')
        listing = handlers()
        self.assertIn('original.desktop', listing.splitlines()[0])
        self.assertIn(entry.name, listing)
        try:
            launch(first)
            wait_for(lambda: 'first.txt' in window_tree(w.env))
            launch(second)
            cli('exec', app.name, str(exe))
            wait_for(lambda: not (app.inside / 'pid').exists())
            self.assertEqual(first.read_text(), 'first document')
            self.assertEqual(second.read_text(encoding='utf-8-sig'), 'saved from Notepad', T.read_log(app))
        finally:
            if (app.inside / 'pid').exists():
                w.cli('stop', app.name)
        if remember:
            self.assertEqual(json.loads(w.cli('documents', 'list', app.name).stdout),
                             [dict(path=str(second), access='rw', status='active')])
            cli('documents', 'revoke', app.name, str(second))
            self.assertEqual(json.loads(w.cli('documents', 'list', app.name).stdout), [])
        cli('remove', app.name, '--yes')
        self.assertFalse(entry.exists())
        self.assertNotIn(entry.name, handlers())
        self.assertIn('original.desktop', handlers().splitlines()[0])


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
