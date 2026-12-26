"""The manager is an optional, read-only CLI client. Run GTK only on our test display."""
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
        result = dict(manager.describe('demo'))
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
        with patch.object(manager, 'query', side_effect=[RuntimeError('no desktop'), {}, {}, {'issues': []}]):
            result = dict(manager.describe('demo'))
            self.assertEqual(result['Desktop']['unavailable'], 'no desktop')
            self.assertEqual(result['Diagnostics'], {'issues': []})

    def test_run_uses_cli_identifier(self):
        with patch.object(subprocess, 'Popen') as popen:
            manager.launch('demo-1')
            popen.assert_called_once_with([ROOT / 'transom', 'run', 'demo-1'], start_new_session=True)

    @needs_x
    def test_optional_gtk(self):
        self.w.app()
        # Use an isolated Python process so GTK never keeps our private display open.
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
ready = False
def inspect():
    global ready
    window = app.get_active_window()
    if window and window.get_child():
        box = window.get_child()
        chooser = box.get_first_child()
        status = chooser.get_next_sibling()
        if chooser.get_sensitive() and 'read-only' in status.get_text():
            details = box.get_last_child().get_child().get_child()
            ready = details.get_last_child().get_prev_sibling().get_text() == 'Diagnostics'
            app.quit()
            return False
    return True
GLib.timeout_add(100, inspect)
GLib.timeout_add_seconds(12, app.quit)
app.run(['transom-manager'])
assert ready, 'Manager did not render all four sections'
"""
        p = subprocess.run([sys.executable, '-IBc', check, SCRIPT], capture_output=True, text=True, timeout=20,
                           env={**self.w.env, 'GDK_BACKEND': 'x11', 'GTK_A11Y': 'none', 'GSK_RENDERER': 'cairo',
                                'XDG_DATA_DIRS': DATA_DIRS})
        if p.returncode == 77:
            self.skipTest('requires GTK4 and PyGObject')
        self.assertEqual(p.returncode, 0, p.stderr)


if __name__ == '__main__':
    unittest.main()
