import fcntl
import io
import json
import os
import tarfile
import unittest

from test_transom import T, World


class Backups(unittest.TestCase):
    def setUp(self):
        self.w = World(self)
        self.app = self.w.app()
        self.path = self.w.root / 'Résumé 1.tar.gz'

    def run_cmd(self, action, error=False):
        r = self.w.cli(action, 'demo', self.path)
        self.assertNotIn('Traceback', r.stderr)
        if error:
            self.assertNotEqual(r.returncode, 0)
        else:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)['action'], action)
        return r.stderr

    def test_roundtrip(self):
        app = self.app
        (app.data / 'dir').mkdir()
        file = app.data / 'dir/a'
        file.write_bytes(b'document')
        os.link(file, app.data / 'b')
        (app.home / 'link').symlink_to('/')
        (app.dir / 'last-run.log').write_text('private')
        self.run_cmd('backup')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.run_cmd('backup', error=True)
        self.run_cmd('restore', error=True)
        app.dir.rename(self.w.root / 'old')
        self.run_cmd('restore')
        self.assertEqual(file.read_bytes(), b'document')
        self.assertEqual((app.data / 'b').read_bytes(), b'document')
        self.assertEqual(os.readlink(app.home / 'link'), '/')
        self.assertFalse((app.dir / 'last-run.log').exists())
        self.assertTrue((self.w.menu / 'transom-demo.demo.desktop').is_file())

    def test_busy_or_pending(self):
        with self.app.dir.joinpath('app.json').open() as f:
            self.app.inside.mkdir(parents=True)
            with (self.app.inside / 'lock').open('w') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.run_cmd('backup', error=True)
            self.app.save(dict(json.load(f), runtime_pending={}))
            self.run_cmd('backup', error=True)
        self.assertFalse(self.path.exists())

    def test_corrupt_archive(self):
        self.run_cmd('backup')
        self.app.dir.rename(self.w.root / 'old')
        self.path.write_bytes(self.path.read_bytes()[:-3])
        self.run_cmd('restore', error=True)
        self.assertFalse(list(T.APPS.iterdir()))

    def test_damaged_metadata_or_registry_is_never_published(self):
        self.run_cmd('backup')
        self.app.dir.rename(self.w.root / 'old')
        original = self.path.rename(self.w.root / 'original')
        for name, replacement in [('app.json', b'{"entries":{"demo":null}}'),
                                  ('app.json', b'{"entries":{"demo":{"exe":"a","title":"a","schemes":1}}}'),
                                  ('prefix/system.reg', b'')]:
            with self.subTest(replacement=replacement):
                with tarfile.open(original) as src, tarfile.open(self.path, 'w:gz') as dest:
                    for member in src:
                        if member.name == name:
                            member.size = len(replacement)
                            dest.addfile(member, io.BytesIO(replacement))
                        else:
                            dest.addfile(member, src.extractfile(member) if member.isfile() else None)
                self.run_cmd('restore', error=True)
                self.assertFalse(list(T.APPS.iterdir()))

    def test_unsafe_entries(self):
        self.run_cmd('backup')
        self.app.dir.rename(self.w.root / 'old')
        with tarfile.open(self.path) as src:
            header = src.next()
            data = src.extractfile(header).read()
        for name in ['../out', '/out', 'data/../out', 'home/link/escape', 'lib']:
            with self.subTest(name=name):
                with tarfile.open(self.path, 'w:gz') as dest:
                    dest.addfile(header, io.BytesIO(data))
                    folder = tarfile.TarInfo('home')
                    folder.type = tarfile.DIRTYPE
                    dest.addfile(folder)
                    for link in ['home/link', name]:
                        item = tarfile.TarInfo(link)
                        item.type = tarfile.SYMTYPE
                        item.linkname = str(self.w.root)
                        dest.addfile(item)
                self.run_cmd('restore', error=True)
                self.assertFalse(os.path.lexists(self.w.root / 'escape'))
                self.assertFalse(list(T.APPS.iterdir()))

    def test_runtime_inventory(self):
        (self.w.base / 'runtimes/partial').mkdir(parents=True)
        rows = json.loads(self.w.cli('runtime', 'list', '--json').stdout)
        self.assertEqual([r['id'] for r in rows], ['default', 'partial'])
        self.assertIsNone(rows[-1]['build'])
        self.assertEqual(json.loads(self.w.cli('inspect', 'demo').stdout)['runtime'],
                         dict(selection='default', pending=False, rollback=False))
