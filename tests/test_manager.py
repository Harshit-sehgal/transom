"""The manager is an optional CLI client. Run GTK only on our test display."""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_transom import Base, ROOT, needs_bwrap, needs_x

SCRIPT = ROOT / 'tools/transom-manager'
loader = SourceFileLoader('transom_manager', str(SCRIPT))
manager = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(manager)
DATA_DIRS = os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share')


class Manager(Base):
    def test_real_cli_reads_only(self):
        self.w.app(name='unfinished', installing=True)
        app = self.w.app()
        before = app.conf_file.read_bytes()
        self.assertEqual(manager.apps(), [{'name': 'demo', 'title': 'Demo'}])
        with patch.object(manager, 'invoke', wraps=manager.invoke) as invoke:
            result = dict(manager.describe('demo'))
            invoke.assert_called_once_with('inspect', 'demo')
        self.assertIn('effective', result['Desktop'])
        self.assertIn('camera', result['Permissions'])
        self.assertIsNone(result['Compatibility profile']['match'])
        self.assertIn('issues', result['Diagnostics'])
        self.assertEqual(app.conf_file.read_bytes(), before)
        self.assertFalse((app.data / 'calls.log').exists())

    def test_bad_response_and_partial_failure(self):
        with patch.object(manager, 'query', return_value=[{'name': '--help', 'title': 'Demo'}]):
            with self.assertRaisesRegex(RuntimeError, 'Unexpected'):
                manager.apps()
        with patch.object(manager, 'query', return_value={'desktop': {'unavailable': 'no desktop'},
                                                         'diagnostics': {'app': 'demo', 'issues': []}}):
            result = dict(manager.describe('demo'))
            self.assertEqual(result['Desktop']['unavailable'], 'no desktop')
            self.assertEqual(result['Diagnostics'], {'issues': []})

    def test_run_uses_cli_identifier(self):
        with patch.object(subprocess, 'Popen') as popen:
            manager.launch('demo-1')
            popen.assert_called_once_with([ROOT / 'transom', 'run', 'demo-1'], start_new_session=True)

    def installed(self):
        app = self.w.app()
        exe = app.unix(app.conf['entries']['demo']['exe'])
        exe.parent.mkdir()
        exe.write_bytes(b'MZ')
        return app

    def test_cli_changes(self):
        app = self.installed()
        manager.change('demo', 'Desktop', 'theme', 'system', 'dark')
        self.assertEqual(app.conf['desktop']['theme'], 'dark')
        manager.change('demo', 'Permissions', 'downloads', 'rw', 'ro')
        self.assertEqual(app.conf['downloads'], 'ro')
        manager.change('demo', 'Permissions', 'network', True, False)
        self.assertFalse(app.conf['network'])
        folder = str(self.w.home / 'Shared Files')
        os.mkdir(folder)
        manager.change('demo', 'Permissions', 'share', [], folder)
        self.assertEqual(app.conf['share'], [folder])
        manager.change('demo', 'Permissions', 'share', [folder], folder)
        self.assertEqual(app.conf['share'], [])
        path = self.w.menu / 'transom-demo.demo.desktop'
        path.unlink(missing_ok=True)
        manager.change('demo', 'Diagnostics', 'missing_launchers', 1, 0)
        self.assertTrue(path.exists())
        self.assertFalse((app.data / 'calls.log').exists())

    def test_guards(self):
        app = self.installed()
        before = app.conf_file.read_bytes()
        for args in [('demo', 'Permissions', 'shell', None, True), ('--help', 'Desktop', 'theme', 'system', 'dark'),
                     ('demo', 'Desktop', 'display', 'auto', 'shell'), ('demo', 'Desktop', 'theme', 'light', 'dark'),
                     ('demo', 'Permissions', 'share', [], str(self.w.home))]:
            with self.assertRaises(RuntimeError):
                manager.change(*args)
        self.assertEqual(app.conf_file.read_bytes(), before)
        app.save(dict(app.conf, runtime_pending={}))
        with self.assertRaisesRegex(RuntimeError, 'Health'):
            manager.change('demo', 'Desktop', 'theme', 'system', 'dark')
        self.assertNotIn('desktop', app.conf)

    def test_open_with_and_login(self):
        self.installed()
        menu = self.w.menu / 'transom-demo.demo.desktop'
        start = self.w.home / '.config/autostart/transom-demo.desktop'
        with self.assertRaisesRegex(RuntimeError, 'file type'):
            manager.change('demo', 'Desktop', 'mime', [], 'application/x-shellscript')
        manager.change('demo', 'Desktop', 'mime', [], 'text/plain')
        self.assertIn('text/plain;', menu.read_text())
        manager.change('demo', 'Desktop', 'mime', ['text/plain'], 'text/plain')
        self.assertNotIn('text/plain;', menu.read_text())
        manager.change('demo', 'Desktop', 'autostart', False, True)
        self.assertIn('X-Transom-Managed=true', start.read_text())
        manager.change('demo', 'Desktop', 'autostart', True, False)
        self.assertFalse(start.exists())
        start.write_text('user-owned')
        with self.assertRaisesRegex(RuntimeError, 'unmanaged'):
            manager.change('demo', 'Desktop', 'autostart', False, True)
        self.assertEqual(start.read_text(), 'user-owned')

    def test_stale_target_and_failed_readback(self):
        with patch.object(manager, 'invoke') as call:
            call.return_value = '{"app":"other","issues":[]}'
            with self.assertRaisesRegex(RuntimeError, 'identity changed'):
                manager.change('demo', 'Desktop', 'theme', 'system', 'dark')
            call.assert_called_once_with('diagnose', 'demo')
            call.side_effect = ['{"app":"demo","issues":[]}', '{"theme":"system"}', '', '{"theme":"light"}']
            with self.assertRaisesRegex(RuntimeError, 'could not verify'):
                manager.change('demo', 'Desktop', 'theme', 'system', 'dark')

    def test_local_install_and_transfer_guards(self):
        path = "/tmp/Démo's - Setup.EXE"
        with patch.object(manager, 'invoke') as call, patch.object(manager, 'apps', return_value=[{'name': 'demo'}]):
            manager.transfer('install', 'demo', path, portable=True)
            call.assert_called_once_with('install', '--name', 'demo', '--portable', path, timeout=None)
            call.reset_mock()
            for args in [('remove', 'demo', path), ('install', '--all', path), ('install', 'demo', 'file.exe'),
                         ('install', 'demo', '/tmp/file.lnk'), ('install', 'demo', '/tmp/file.zip', True),
                         ('backup', 'demo', '/tmp/hidden\nfile'), ('restore', '../other', path)]:
                with self.assertRaises(RuntimeError):
                    manager.transfer(*args)
            call.assert_not_called()
            call.return_value = '{"action":"backup","app":"other"}'
            with self.assertRaisesRegex(RuntimeError, 'confirmed'):
                manager.transfer('backup', 'demo', path)

    def test_single_file_access(self):
        self.installed()
        path = self.w.home / 'Résumé.txt'
        path.write_text('original')
        self.assertEqual(manager.documents('demo'), [])
        for access in ('ro', 'rw'):
            manager.update_document('demo', str(path), access)
            self.assertEqual(manager.documents('demo'), [dict(path=str(path), access=access, status='active')])
            self.assertNotIn(path.name, str(manager.describe('demo')))
        path.unlink()
        self.assertEqual(manager.documents('demo')[0]['status'], 'missing')
        manager.update_document('demo', str(path), None)
        self.assertEqual(manager.documents('demo'), [])
        with patch.object(manager, 'invoke') as call:
            for target, access in [(str(path), 'bad'), ('relative', 'rw'), ('bad\nfile', 'ro')]:
                with self.assertRaises(RuntimeError):
                    manager.update_document('demo', target, access)
            call.assert_not_called()

    def test_backup_and_restore(self):
        app = self.installed()
        archive = str(self.w.home / 'New backup #1.transom.tar.gz')
        original = app.prefix / 'drive_c/saved.txt'
        original.write_text('before')
        manager.transfer('backup', 'demo', archive)
        original.write_text('after')
        with self.assertRaisesRegex(RuntimeError, 'already exists'):
            manager.transfer('restore', 'demo', archive)
        self.assertEqual(original.read_text(), 'after')
        app.dir.rename(self.w.root / 'previous')
        manager.transfer('restore', 'demo', archive)
        self.assertEqual(original.read_text(), 'before')
        self.assertEqual(manager.describe('demo')['Diagnostics']['issues'], [])

    def test_system_checks_show_failures(self):
        with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, 'FAIL no runtime', '')):
            self.assertIn('no runtime', manager.invoke('doctor'))
            with self.assertRaises(RuntimeError):
                manager.invoke('logs', 'demo')

    def test_runtime_evidence_is_advisory(self):
        valid = {'id': 'test-1', 'desktop': 'xvfb+kwin', 'tested': 86400, 'build': 'a' * 64}
        rows = [None, {}, dict(valid, tested=-1), dict(valid, build='bad'),
                dict(valid, id='--shell'), dict(valid, desktop='bad\nvalue'), valid]
        with patch.object(manager, 'invoke') as command:
            self.assertEqual(list(manager.runtime_results({'tested_runtimes': rows})),
                             ['test-1 · xvfb+kwin · 1970-01-02 · build aaaaaaaaaaaa'])
            command.assert_not_called()

    def test_runtime_guards(self):
        app = self.installed()
        missing = self.w.base / 'runtimes/broken'
        missing.mkdir(parents=True)
        self.assertEqual(manager.runtime_choices(), ['default'])
        state = manager.describe('demo')['Runtime']
        self.assertEqual(state, dict(pending=False, rollback=False, selection='default'))
        for action, target in [('use', 'broken'), ('use', 'default'), ('use', '../evil'), ('recover', None),
                               ('rollback', None), ('forget', None)]:
            with self.assertRaises(RuntimeError):
                manager.switch_runtime('demo', state, action, target)
        app.save({**app.conf, 'runtime_pending': {'target': 'local'}})
        with self.assertRaisesRegex(RuntimeError, 'changed'):
            manager.switch_runtime('demo', state, 'use', 'local')

    @needs_bwrap
    def test_runtime_roundtrip(self):
        self.installed()
        manager.invoke('runtime', 'add', 'local', self.w.base / 'runtime')
        self.assertIn('local', manager.runtime_choices())
        manager.switch_runtime('demo', manager.describe('demo')['Runtime'], 'use', 'local')
        current = manager.describe('demo')['Runtime']
        self.assertEqual(current, dict(pending=False, rollback=True, selection='local'))
        manager.switch_runtime('demo', current, 'rollback')
        self.assertEqual(manager.describe('demo')['Runtime']['selection'], 'default')

    @needs_x
    @needs_bwrap
    def test_gtk_install_backup_restore(self):
        # Script only file selection. The UI confirms each choice and runs the packaged CLI.
        from test_transom import PE_GUI
        installer = self.w.root / 'Demo.exe'
        installer.write_bytes(PE_GUI)
        archive = self.w.root / 'demo.transom.tar.gz'
        check = r"""
from pathlib import Path
import os, runpy, sys
try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, GLib, Gio
except (ImportError, ValueError):
    sys.exit(77)

class Chooser:
    def __init__(self, **kwargs):
        self.path = sys.argv[2] if stage in (1, 7) else sys.argv[3]
    def connect(self, signal, response):
        self.response = response
    def set_current_name(self, name):
        assert name == 'demo.transom.tar.gz'
    def add_filter(self, _):
        pass
    def show(self):
        GLib.idle_add(self.response, self, Gtk.ResponseType.ACCEPT)
    def get_file(self):
        return Gio.File.new_for_path(self.path)
    def destroy(self):
        pass

Gtk.FileChooserNative = Chooser
app = Gtk.Application()
app.connect('activate', runpy.run_path(sys.argv[1])['activate'], Gtk, GLib)
stage = 0
last = ''
def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child:
        yield from walk(child)
        child = child.get_next_sibling()
def inspect():
    global stage, last
    dialog = next((w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog) and w.get_visible()), None)
    if dialog:
        if stage == 1:
            next(w for w in walk(dialog) if isinstance(w, Gtk.CheckButton)).set_active(True)
        assert dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT).is_sensitive()
        stage += 1
        dialog.response(Gtk.ResponseType.ACCEPT)
    elif app.get_active_window():
        items = {w.get_name(): w for w in walk(app.get_active_window())}
        last = items['status'].get_text()
        if stage == 0 and last == 'No apps installed.':
            stage = 1
            items['install'].emit('clicked')
        elif stage == 2 and last == 'App installed.':
            stage = 3
            items['backup'].emit('clicked')
        elif stage == 4 and last == 'Backup saved.':
            folder = Path(os.environ['TRANSOM_HOME']) / 'apps' / 'demo'
            folder.rename(folder.parent.parent / 'original')
            stage = 5
            items['restore'].emit('clicked')
        elif stage == 6 and last == 'App restored.':
            stage = 7
            items['remember-file'].emit('clicked')
        elif stage == 8 and last == 'File permission saved.':
            stage = 9
            items['review-files'].emit('clicked')
        elif stage == 9 and 'revoke-file' in items:
            stage = 10
            items['revoke-file'].emit('clicked')
        elif stage == 11 and last == 'File permission revoked.':
            stage = 12
            app.quit()
            return False
    return True
GLib.timeout_add(100, inspect)
GLib.timeout_add_seconds(60, app.quit)
app.run(['transom-manager'])
assert stage == 12, (stage, last)
"""
        result = subprocess.run([sys.executable, '-IBc', check, SCRIPT, installer, archive], capture_output=True,
                                text=True, timeout=75, env={**self.w.env, 'GDK_BACKEND': 'x11', 'GTK_A11Y': 'none',
                                                          'GSK_RENDERER': 'cairo', 'XDG_DATA_DIRS': DATA_DIRS})
        if result.returncode == 77:
            self.skipTest('requires GTK4 and PyGObject')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertEqual((self.w.base / 'apps/demo/prefix/drive_c/app/Demo.exe').read_bytes(), PE_GUI)

    @needs_x
    def test_optional_gtk(self):
        installed = self.installed()
        # Keep GTK and its connection to the private display in an isolated process.
        check = r"""
import runpy, sys
try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, GLib
except (ImportError, ValueError):
    sys.exit(77)
app = Gtk.Application()
app.connect('activate', runpy.run_path(sys.argv[1])['activate'], Gtk, GLib)
stage = 0
def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child:
        yield from walk(child)
        child = child.get_next_sibling()
def inspect():
    global stage
    window = next((w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog) and w.get_visible()), app.get_active_window())
    if isinstance(window, Gtk.MessageDialog):
        if stage == 1:
            stage = 2
            window.response(Gtk.ResponseType.CANCEL)
        elif stage == 3:
            stage = 4
            window.response(Gtk.ResponseType.ACCEPT)
    elif window and window.get_child():
        widgets = list(walk(window.get_child()))
        theme = next((w for w in widgets if w.get_name() == 'theme'), None)
        search = next(w for w in widgets if isinstance(w, Gtk.SearchEntry))
        if stage == 5 and theme is None:
            stage = 6
            search.set_text('DEMO')
        if theme and theme.is_sensitive():
            if stage in (0, 2) and theme.get_selected() == 0:
                stage += 1
                theme.set_selected(2)
            elif stage == 4 and theme.get_selected() == 2:
                status = next(w for w in widgets if w.get_name() == 'status')
                assert 'Saved' in status.get_text()
                stage = 5
                search.set_text('missing-app')
            elif stage == 6 and theme.get_selected() == 2:
                stage = 7
                next(w for w in walk(window.get_titlebar()) if w.get_name() == 'refresh').emit('clicked')
            elif stage == 7 and theme.get_selected() == 2:
                stage = 8
                app.quit()
                return False
    return True
GLib.timeout_add(100, inspect)
GLib.timeout_add_seconds(30, app.quit)
app.run(['transom-manager'])
assert stage == 8, f'Manager did not complete GTK round trip, stage {stage}'
"""
        p = subprocess.run([sys.executable, '-IBc', check, SCRIPT], capture_output=True, text=True, timeout=40,
                           env={**self.w.env, 'GDK_BACKEND': 'x11', 'GTK_A11Y': 'none', 'GSK_RENDERER': 'cairo',
                                'XDG_DATA_DIRS': DATA_DIRS})
        if p.returncode == 77:
            self.skipTest('requires GTK4 and PyGObject')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn('Traceback', p.stderr)
        self.assertEqual(installed.conf['desktop']['theme'], 'dark')


if __name__ == '__main__':
    unittest.main()
