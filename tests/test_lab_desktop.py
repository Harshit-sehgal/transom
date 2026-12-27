"""Desktop reports require evidence from the installed GIO entry and a native workflow."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import lab
import lab_desktop
import compatibility


class DesktopLaunch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.conf = {'entries': {'notepad4': {}, 'matepath': {}}}
        self.app = self.root / 'app'
        self.app.mkdir()
        (self.app / 'app.json').write_text(json.dumps(self.conf))
        self.doc = (self.root / 'a b.txt').as_uri()
        self.env = {'TRANSOM_MENU': str(self.root), 'HOME': str(self.root), 'DISPLAY': ':993'}
        self.entry = self.write('notepad4')
        self.write('matepath')
        self.cli = Mock(return_value=json.dumps({'effective': {'active_display': 'wayland'}}))
        self.row = {'passed': []}

    def write(self, ident):
        entry = self.root / f'transom-notepad4.{ident}.desktop'
        entry.write_text(f'[Desktop Entry]\nExec="transom" "run" "notepad4" "{ident}" "--" %U\n')
        return entry

    def test_wait_for_compositor_registry(self):
        with patch.object(lab_desktop.desktop, 'wayland_protocols', side_effect=[
                {'wl_compositor': 1}, {'wl_compositor': 1, 'wl_shm': 1, 'xdg_wm_base': 1}]) as probe:
            lab_desktop.wait_for_desktop(self.root, 'private-test')
            self.assertEqual(probe.call_count, 2)

    def test_select_primary_or_requested_component(self):
        for ident, inputs in [('notepad4', ['--', self.doc]), ('matepath', ['matepath', '--', self.doc])]:
            with self.subTest(ident=ident):
                chosen, docs = lab_desktop.activation(self.root, 'notepad4', self.conf, inputs)
                self.assertEqual(chosen.stem, 'transom-notepad4.' + ident)
                self.assertEqual(docs, [self.doc])
        self.assertEqual(lab_desktop.activation(self.root, 'notepad4', self.conf, [])[1], [])

    def test_flags_are_never_sent_as_files(self):
        _, docs = lab_desktop.activation(self.root, 'notepad4', self.conf, ['--', '--nologo', self.doc])
        self.assertEqual(docs, [self.doc])
        for inputs in [['--', 'https://example.invalid'], ['--', self.doc, self.doc], ['--', '/tmp/probe']]:
            with self.subTest(inputs=inputs), self.assertRaises(RuntimeError):
                lab_desktop.activation(self.root, 'notepad4', self.conf, inputs)

    def test_forced_display_or_missing_entry(self):
        for mode in ('wayland', 'x11'):
            with self.assertRaisesRegex(RuntimeError, 'explicit display'):
                lab_desktop.activation(self.root, 'notepad4', dict(self.conf, desktop={'display': mode}), [])
        self.entry.unlink()
        with self.assertRaisesRegex(RuntimeError, 'missing'):
            lab_desktop.activation(self.root, 'notepad4', self.conf, [])

    def exercise(self, ident='notepad4', x11=False):
        (self.app / 'last-run.log').write_text(
            f'.set_app_id("transom-notepad4.{ident}")\n.ack_configure(87)\n'
            '.attach(wl_buffer#5)\n.set_title("a b.txt - Notepad4")\n')
        with (patch.object(lab_desktop.subprocess, 'run') as dispatch,
              patch.object(lab_desktop.lab_native, 'exercise') as verify,
              patch.object(lab_desktop.time, 'sleep'), patch.object(lab_desktop.time, 'monotonic', side_effect=[1, 65])):
            lab_desktop.run('notepad4', self.app, self.env, 'private', ['--', self.doc],
                            2, lambda: x11, self.cli, self.row)
        return dispatch, verify

    def test_dispatch_through_installed_desktop_entry(self):
        dispatch, verify = self.exercise()
        self.assertEqual(dispatch.call_args.args[0], ['gio', 'launch', self.entry, self.doc])
        self.assertEqual(dispatch.call_args.kwargs['env']['DISPLAY'], ':993')
        self.assertEqual(dispatch.call_args.kwargs['env']['WAYLAND_DISPLAY'], 'private')
        verify.assert_called_once()
        self.assertEqual(self.row['passed'], ['desktop_launch', 'wayland', 'native_edit'])
        self.cli.assert_called_with('stop', 'notepad4', check=False)

    def test_reject_x11_fallback(self):
        with self.assertRaisesRegex(RuntimeError, 'X11'):
            self.exercise(x11=True)
        self.assertFalse(self.row['passed'])
        self.cli.assert_called_with('stop', 'notepad4', check=False)

    def test_reject_wrong_identity(self):
        with self.assertRaisesRegex(RuntimeError, 'matching'):
            self.exercise(ident='matepath')
        self.assertFalse(self.row['passed'])

    def test_reject_wrong_active_backend(self):
        self.cli.return_value = json.dumps({'effective': {'active_display': 'x11'}})
        with self.assertRaisesRegex(RuntimeError, 'backend'):
            self.exercise()
        self.assertFalse(self.row['passed'])

    def test_reviewed_only_by_default(self):
        self.assertIn('notepad4', lab_desktop.reviewed())
        self.assertNotIn('winmerge', lab_desktop.reviewed())
        with patch.object(lab_desktop.app_profiles, 'defaults', return_value={}):
            self.assertEqual(lab_desktop.reviewed(), [])

    def test_desktop_evidence_is_separate(self):
        profile = lab.APPS['notepad4']
        steps = compatibility.workflow_steps(profile, 'notepad4', automatic=True)
        row = dict(profile, passed=steps, checks=dict.fromkeys(steps, 'passed'), ok=True, desktop_launch_ms=111)
        report = dict(schema=3, desktop=['xvfb', 'weston-desktop'], timestamp=1,
                      build='a' * 64, apps={'notepad4': row})
        record, = compatibility.rows(report)
        self.assertEqual(json.loads(record[-1])['desktop_launch_ms'], 111)
        for desktop in ('weston', 'weston-interactive'):
            with self.assertRaises(ValueError):
                list(compatibility.rows(dict(report, desktop=['xvfb', desktop])))
        with self.assertRaises(ValueError):
            list(compatibility.rows(dict(report, schema=2)))
        del row['checks']['desktop_launch']
        row['passed'].remove('desktop_launch')
        with self.assertRaises(ValueError):
            list(compatibility.rows(report))

    def test_database_retains_same_second_results_from_all_desktops(self):
        profile = lab.APPS['notepad4']
        steps = compatibility.workflow_steps(profile, 'notepad4', automatic=True)
        path = self.root / 'report.json'
        for backend, status in [('weston', 'passed'), ('mutter', 'blocked'), ('kwin', 'failed')]:
            checks = dict.fromkeys(steps, 'passed')
            if status == 'blocked':
                checks = dict.fromkeys(steps, 'untested')
                checks['setup'] = 'blocked'
            elif status == 'failed':
                checks['native_edit'] = 'failed'
                checks['remove'] = 'untested'
            row = dict(profile, checks=checks, ok=status == 'passed',
                       passed=[step for step in steps if checks[step] == 'passed'])
            report = dict(schema=3, desktop=['xvfb', backend + '-desktop'], timestamp=1,
                          build='a' * 64, apps={'notepad4': row})
            path.write_text(json.dumps(report))
            self.assertEqual(compatibility.command(self.root, ['import', str(path)]), ['Imported 1 result(s)'])
        results = compatibility.command(self.root, ['notepad4'])
        self.assertEqual(len(results), 3)
        for summary in ('weston-desktop  passed', 'mutter-desktop  blocked', 'kwin-desktop  failed'):
            self.assertTrue(any(summary in line for line in results))
