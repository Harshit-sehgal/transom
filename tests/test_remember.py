import json
import os
import shlex
from unittest.mock import patch
import tarfile

from test_transom import Base, T, needs_bwrap, needs_x


class Remember(Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()
        self.folder = self.w.home / 'Work'
        self.folder.mkdir()
        self.doc = self.folder / "Résumés '26 #1.txt"
        self.doc.write_text('initial')

    def cli(self, *args, fails=False):
        result = self.w.cli(*args)
        self.assertNotIn('Traceback', result.stderr)
        if fails:
            self.assertNotEqual(0, result.returncode)
        else:
            self.assertEqual(0, result.returncode, result.stderr)
        return result.stdout

    def grant(self, access='ro', path=None, fails=False):
        return self.cli('documents', 'remember', 'demo', access, path or self.doc, fails=fails)

    def rows(self):
        return json.loads(self.cli('documents', 'list', 'demo'))

    def session(self):
        return T.remembered_files(self.app, self.app.conf)

    def test_explicit_consent_and_reset(self):
        self.assertEqual(self.rows(), [])
        self.grant()
        self.assertEqual(self.rows(), [dict(path=str(self.doc), access='ro', status='active')])
        self.assertEqual((self.app.dir / T.remember.INDEX).stat().st_mode & 0o777, 0o600)
        self.grant('rw')
        self.assertEqual(self.rows(), [dict(path=str(self.doc), access='rw', status='active')])
        self.cli('permissions', 'reset', 'demo')
        self.assertEqual(self.rows(), [])

    def test_conflicting_share_and_wrong_targets(self):
        self.grant('anything', fails=True)
        link = self.w.home / 'link'
        link.symlink_to(self.doc)
        protected = self.w.home / '.profile'
        protected.touch()
        download = self.w.home / 'Downloads/file'
        download.touch()
        for path in (self.folder, link, protected, download, self.folder / 'missing'):
            self.grant(path=path, fails=True)
        alias = self.folder / 'alias'
        os.link(self.doc, alias)
        self.grant(fails=True)
        alias.unlink()
        self.grant()
        self.cli('permissions', 'grant', 'demo', self.folder, fails=True)
        self.cli('documents', 'revoke', 'demo', self.doc)
        self.cli('permissions', 'grant', 'demo', self.folder)
        self.grant(fails=True)

    def test_disconnected_replaced_and_revoked(self):
        self.grant()
        self.doc.rename(self.folder / 'moved')
        self.assertEqual(self.rows()[0]['status'], 'missing')
        self.cli('run', 'demo', '--', self.doc, fails=True)
        self.doc.write_text('different')
        self.assertEqual(self.rows()[0]['status'], 'changed')
        self.doc.unlink()
        self.doc.symlink_to(self.folder / 'moved')
        self.assertEqual(self.rows()[0]['status'], 'unavailable')
        self.cli('run', 'demo', '--', self.doc, fails=True)
        self.doc.unlink()
        self.cli('documents', 'revoke', 'demo', self.doc)
        self.assertEqual(self.rows(), [])

    def test_closed_app_only_and_backup_exclusion(self):
        self.grant()
        with T.runtime_lock(self.app.dir):
            self.grant('rw', fails=True)
            self.cli('documents', 'revoke', 'demo', self.doc, fails=True)
        path = self.w.root / 'copy.tar.gz'
        self.cli('backup', 'demo', path)
        with tarfile.open(path) as backup:
            self.assertNotIn(T.remember.INDEX, backup.getnames())
            self.assertNotIn(os.fsencode(self.doc), backup.extractfile('app.json').read())

    def test_invalid_grants_fail_closed_and_reset(self):
        data = self.app.dir / T.remember.INDEX
        for damaged in ('[', '[]', '{"rel":0}'):
            data.write_text(damaged)
            self.cli('documents', 'list', 'demo', fails=True)
        self.cli('permissions', 'reset', 'demo')
        self.assertFalse(data.exists())

    def test_picker_scope_with_only_a_remembered_file(self):
        self.grant()
        self.cli('permissions', 'deny', 'demo', 'downloads')
        self.cli('desktop', 'set', 'demo', 'file-picker', 'native')
        (T.RUNTIME / 'BUILD-INFO').write_text('desktop_api=2\nnative_picker=1\n')
        with (patch.object(T.desktop, 'capabilities', return_value=dict(portals=['FileChooser'], documents=False)),
              patch.object(T.desktop, 'gio_available', return_value=True)):
            info = T.desktop_report(self.app, self.app.conf)['effective']
            self.assertEqual(info['file_picker'], 'native')
            self.assertEqual(info['file_scope'], 'remembered files')
            self.doc.unlink()
            self.assertIsNone(T.desktop_report(self.app, self.app.conf)['effective']['file_picker'])

    def test_picker_cannot_upgrade_or_regrant_read_only(self):
        self.grant()
        session = self.session()
        view = object.__new__(T.documents.Documents)
        view.mount, view.unsafe = None, T.unsafe_share
        try:
            session.prepare(view)
            self.assertEqual(view.selection(self.doc, False, False), session.route(self.doc))
            with self.assertRaises(ValueError):
                view.selection(self.doc, True, False)
            with self.assertRaisesRegex(ValueError, 'contains a remembered file'):
                view.grant(self.folder, folder=True)
            with self.assertRaisesRegex(ValueError, 'contains a remembered file'):
                view.selection(self.folder, False, True)
            self.cli('run', 'demo', '--', self.folder, fails=True)
        finally:
            session.close()

    @needs_x
    @needs_bwrap
    def test_direct_binds_and_reopen(self):
        self.grant()
        guest = self.session().route(self.doc, launching=True)
        quoted = shlex.quote(guest)
        self.assertIn('/run/transom-remembered/', guest)
        # The fixture's /bin/sh echo interprets backslashes in Windows paths.
        exe = self.w.base / 'runtime/bin/wine'
        exe.write_text(exe.read_text().replace('echo "$*"', '''printf '%s' "$*"'''))
        self.cli('run', 'demo', '--', self.doc.as_uri())
        self.assertIn('Z:' + guest.replace('/', '\\'), (self.app.data / 'calls.log').read_text())
        self.assertEqual(self.w.sh(self.app, f'cat {quoted}', work=False), (0, 'initial'))
        self.assertNotEqual(self.w.sh(self.app, f'echo bad > {quoted}', work=False)[0], 0)
        self.assertNotEqual(self.w.sh(self.app, f'cat {quoted}', work=True)[0], 0)
        self.assertEqual(self.doc.read_text(), 'initial')
        self.grant('rw')
        self.assertEqual(guest, self.session().route(self.doc, launching=True))
        self.assertEqual(self.w.sh(self.app, f'printf updated > {quoted}', work=False)[0], 0)
        self.assertEqual(self.doc.read_text(), 'updated')
        self.assertEqual(self.w.sh(self.app, f'cat {quoted}', work=False), (0, 'updated'))
        self.cli('documents', 'revoke', 'demo', self.doc)
        self.assertNotEqual(self.w.sh(self.app, f'cat {quoted}', work=False)[0], 0)

    @needs_x
    @needs_bwrap
    def test_older_bubblewrap_rejects_mismatched_mount(self):
        self.grant('rw')
        original = T.bwrap
        signal = self.app.data / 'started'

        def replace_after_pin(*args):
            command = original(*args)
            replacement = self.folder / 'different'
            replacement.write_text('different')
            replacement.replace(self.doc)
            return command

        with (patch.object(T.remember.subprocess, 'check_output', return_value=b'--bind --ro-bind'),
              patch.object(T, 'bwrap', side_effect=replace_after_pin)):
            rc, output = self.w.sh(self.app, f'touch {shlex.quote(str(signal))}', work=False)
        self.assertEqual(rc, 125, output)
        self.assertFalse(signal.exists())
        self.assertEqual(self.rows()[0]['status'], 'changed')

    @needs_x
    @needs_bwrap
    def test_stale_grant_cannot_reopen_another_file(self):
        self.grant('rw')
        guest = self.session().route(self.doc, launching=True)
        replacement = self.folder / 'other'
        replacement.write_text('private')
        replacement.replace(self.doc)
        self.assertNotEqual(self.w.sh(self.app, f'cat {shlex.quote(guest)}', work=False)[0], 0)
        self.cli('run', 'demo', '--', self.doc.as_uri(), fails=True)
        self.assertEqual(self.doc.read_text(), 'private')
