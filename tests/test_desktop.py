import json
from pathlib import Path

import test_transom as base
from test_transom import T


class Desktop(base.Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()

    def cli(self, *args):
        r = self.w.cli(*args)
        self.assertEqual(0, r.returncode, r.stderr)
        return r.stdout

    def test_menu(self):
        self.cli('desktop', 'associate', 'demo', 'text/plain', 'application/pdf')
        file = self.w.menu / 'transom-demo.demo.desktop'
        self.assertIn('text/plain;', self.desktop(file)['MimeType'])
        self.assertFalse((self.w.home / '.config/mimeapps.list').exists())
        self.assertNotEqual(self.w.cli('desktop', 'associate', 'demo', 'x-scheme-handler/http').returncode, 0)
        self.cli('desktop', 'dissociate', 'demo', 'text/plain')
        self.assertNotIn('text/plain', file.read_text())

    def test_startup(self):
        self.cli('autostart', 'enable', 'demo')
        self.assertEqual('demo', self.cli('autostart', 'list').strip())
        path = T.desktop.startup_dir() / 'transom-demo.desktop'
        self.assertIn('run', self.desktop(path)['Exec'])
        self.cli('autostart', 'disable', 'demo')
        self.assertFalse(path.exists())
        self.cli('autostart', 'enable', 'demo')
        self.cli('remove', 'demo', '--yes')
        self.assertFalse(path.exists())

    def test_permissions(self):
        self.assertNotEqual(self.w.cli('permissions', 'grant', 'demo', str(self.w.home)).returncode, 0)
        folder = self.w.home / 'Documents'
        folder.mkdir()
        self.cli('permissions', 'deny', 'demo', 'network')
        self.cli('permissions', 'allow', 'demo', 'printers')
        self.cli('permissions', 'read-only', 'demo', 'downloads')
        self.cli('permissions', 'grant', 'demo', str(folder))
        self.w.tool('xdg-user-dir', 'echo "$HOME/Documents"')
        cmd = T.bwrap(self.app, self.app.conf, self.app.inside)
        self.assertIn('--unshare-net', cmd)
        self.assertIn('/run/cups/cups.sock', cmd)
        self.assertIn(str(self.app.home / 'Documents'), cmd)
        self.assertEqual('ro', json.loads(self.cli('permissions', 'show', 'demo'))['downloads'])
        self.cli('permissions', 'revoke', 'demo', str(folder))
        self.assertEqual([], self.app.conf['share'])
        self.cli('permissions', 'reset', 'demo')
        self.assertEqual(T.desktop.permissions({}), T.desktop.permissions(self.app.conf))

    def test_preserve_unmanaged_login_item(self):
        path = T.desktop.startup_dir() / 'transom-demo.desktop'
        path.parent.mkdir()
        path.write_text('[Desktop Entry]\nName=User\n')
        self.assertNotEqual(0, self.w.cli('autostart', 'enable', 'demo').returncode)
        self.cli('autostart', 'disable', 'demo')
        self.assertIn('Name=User', path.read_text())

    def test_local_file_uris(self):
        uri = 'file://localhost/tmp/a%20%23%25%20%C3%A9.txt'
        self.assertEqual(T.documents.local_path(uri), Path('/tmp/a #% é.txt'))
        for bad in ('file://remote/tmp/a', 'file:relative', 'file:///tmp/a%00b', 'file:///tmp/%ff',
                    'file:////server/name', 'file:///tmp/a?query', 'file:///tmp/a#fragment', 'https://example.org'):
            with self.subTest(uri=bad), self.assertRaises(ValueError):
                T.documents.local_path(bad)
