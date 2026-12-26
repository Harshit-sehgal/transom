"""The manager is an optional CLI client. Run GTK only on our test display."""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_transom import Base, ROOT, needs_x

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
