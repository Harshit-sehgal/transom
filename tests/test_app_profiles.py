"""Offline regression tests for reviewed installer defaults and menu-only repair."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from test_transom import Base, T
import app_profiles as profiles


class Profiles(Base):
    def setUp(self):
        super().setUp()
        self.library = Path(profiles.__file__).parent
        self.fixtures = json.loads((self.library / 'profiles.json').read_text())
        self.source = {k: self.fixtures['putty'][k] for k in ('id', 'version', 'sha256')}
        self.app = self.w.app(winget=self.source, env={'SECRET': 'private value'})
        self.exe = self.app.unix(self.app.conf['entries']['demo']['exe'])
        self.exe.parent.mkdir()
        self.exe.write_bytes(b'MZ')
        self.menu = T.MENU / 'transom-demo.demo.desktop'

    def command(self, action, *args):
        with redirect_stdout(StringIO()) as out:
            profiles.command(T, action, [*args, self.app.name])
        return json.loads(out.getvalue())

    def test_reviewed_installers_only(self):
        for name in ('notepadpp', 'notepad4', 'sumatrapdf'):
            self.assertEqual(profiles.defaults({'portable_source': self.fixtures[name]})['display'], 'wayland')
        for name in ('putty', '7zip'):
            src = self.fixtures[name]
            conf = {'winget': src}
            self.assertEqual(profiles.defaults(conf), {'display': 'wayland', 'file_picker': 'wine'})
            for field in self.source:
                other = src.copy()
                del other[field]
                self.assertFalse(profiles.defaults({'winget': other}))
                other[field] = src[field] + '0'
                self.assertFalse(profiles.defaults({'winget': other}))
        self.assertFalse(profiles.defaults({'name': 'PuTTY'}))
        self.assertFalse(profiles.defaults({'winget': {'id': []}}))

    def test_desktop_reports_requested_and_available_integration(self):
        self.app.save(dict(self.app.conf, desktop={'tray': 'on', 'window_identity': 'on'}))
        result = self.w.cli('desktop', 'show', self.app.name)
        settings = json.loads(result.stdout)
        self.assertEqual(settings['tray'], 'on')
        current = settings['effective']
        self.assertFalse(current['tray'])
        self.assertFalse(current['window_identity'])
        self.assertIsNone(current['active_display'])
        self.assertEqual(current['file_scope'], 'shared folders')
        self.assertEqual(len(current['reasons']), 2)

    def test_reject_unreviewed_or_duplicate_settings(self):
        path = self.w.root / 'rules.json'
        valid = dict(self.source, desktop={'file_picker': 'wine'})
        for rows in ([valid, valid], [dict(valid, env={'X': 'Y'})], [dict(valid, desktop={'camera': True})],
                     [dict(valid, desktop={'file_picker': 'native'})], [dict(valid, sha256='')]):
            path.write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                profiles._load(path)
        with patch.object(profiles, '_PROFILES', None):
            self.assertEqual(profiles.defaults(self.app.conf), {})
            self.assertEqual(self.command('profile', 'show')['catalogue'], 'unavailable')

    def test_apply_disable_update_and_overrides(self):
        conf = dict(self.app.conf, desktop={'file_picker': 'native'}, camera=True)
        self.app.save(conf)
        self.assertTrue(self.command('profile', 'show')['enabled'])
        self.assertEqual(self.app.conf, conf)
        self.command('profile', 'disable')
        self.assertFalse(profiles.defaults(self.app.conf))
        result = self.command('profile', 'apply')
        self.assertEqual(result['overridden'], ['file_picker'])
        self.assertEqual(self.app.conf, dict(conf, profile='auto'))
        with patch.object(T.App, 'save') as write:
            self.command('profile', 'apply')
            write.assert_not_called()
        changed = dict(self.app.conf, winget=dict(self.source, version='next'))
        self.app.save(changed)
        self.assertFalse(profiles.defaults(self.app.conf))
        self.assertIsNone(self.command('profile', 'show')['match'])
        with self.assertRaisesRegex(SystemExit, 'no reviewed profile'):
            self.command('profile', 'apply')
        self.assertEqual(self.app.conf, changed)

    def test_diagnose_and_repair_menu_only(self):
        unchanged = self.app.conf_file.read_bytes()
        other = T.MENU / 'transom-other.demo.desktop'
        other.write_text('untouched')
        result = self.command('diagnose')
        self.assertEqual(result['issues'], [])
        self.assertEqual(result['suggestion'], 'transom repair demo')
        self.assertNotIn('private value', str(result))
        self.assertFalse(self.menu.exists())
        self.assertEqual(self.command('repair')['restored_launchers'], 1)
        self.assertIn('"run" "demo" "demo" "--" %U', self.desktop(self.menu)['Exec'])
        self.assertEqual(self.command('diagnose')['missing_launchers'], 0)
        self.assertEqual(self.app.conf_file.read_bytes(), unchanged)
        self.assertEqual(other.read_text(), 'untouched')
        self.assertEqual(self.exe.read_bytes(), b'MZ')
        self.assertFalse((self.app.data / 'calls.log').exists())

    def assert_blocked(self, reason):
        self.menu.write_text('unchanged')
        previous = self.app.conf_file.read_bytes()
        self.assertIn(reason, str(self.command('diagnose')['issues']))
        for args in [('repair',), ('profile', 'apply')]:
            with self.assertRaisesRegex(SystemExit, reason):
                self.command(*args)
        self.assertEqual(self.menu.read_text(), 'unchanged')
        self.assertEqual(self.app.conf_file.read_bytes(), previous)

    def test_busy(self):
        with T.runtime_lock(self.app.dir):
            self.assert_blocked('busy')
        self.app.inside.mkdir(parents=True)
        with (self.app.inside / 'lock').open('w') as f:
            profiles.fcntl.flock(f, profiles.fcntl.LOCK_EX)
            self.assert_blocked('busy')

    def test_interrupted(self):
        original = self.app.conf
        self.app.save(dict(original, runtime_pending={}))
        self.assert_blocked('runtime recover')
        self.app.save(dict(original, installing=True))
        self.assert_blocked('installation incomplete')
        self.app.save(original)
        T.state_file(self.app).write_text('{"pending":""}')
        self.assert_blocked('update pending')

    def test_broken_prefix_and_missing_entry(self):
        self.exe.unlink()
        self.assert_blocked('missing program')
        registry = self.app.prefix / 'system.reg'
        registry.unlink()
        self.assert_blocked('prefix incomplete')
        registry.symlink_to(self.app.conf_file)
        self.assert_blocked('prefix incomplete')

    def test_missing_runtime(self):
        (T.RUNTIME / 'bin/wine').unlink()
        self.assert_blocked('runtime incomplete')

    def test_malformed_and_linked_entry_preflight(self):
        conf = self.app.conf
        self.app.save(dict(conf, desktop={'mime': [{}]}))
        self.assert_blocked('invalid desktop settings')
        self.app.save(conf)
        self.exe.unlink()
        self.exe.symlink_to(self.app.conf_file)
        self.assert_blocked('missing program')

    def test_cli_uses_profile_without_changing_desktop_preferences(self):
        def cli(*args):
            result = self.w.cli(*args, 'demo')
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertEqual(cli('desktop', 'show')['file_picker'], 'wine')
        self.assertFalse(cli('profile', 'disable')['enabled'])
        self.assertEqual(cli('desktop', 'show')['file_picker'], 'auto')
        self.app.save(dict(self.app.conf, desktop={'file_picker': 'native'}))
        self.assertTrue(cli('profile', 'apply')['enabled'])
        self.assertEqual(cli('desktop', 'show')['file_picker'], 'native')

    def test_diagnose_local_evidence_and_private_log(self):
        import compatibility
        build = 'b' * 64
        (T.RUNTIME / 'BUILD-INFO').write_text('build_id=' + build)
        (self.app.dir / 'last-run.log').write_text('private path err:winediag:nodrv_CreateWindow')
        checks = {k: 'passed' for k in compatibility.workflow_steps(self.fixtures['putty'])}
        checks['wayland'] = 'untested'
        row = dict(self.source, ok=True, checks=checks, passed=[k for k in checks if checks[k] == 'passed'])
        report = self.w.root / 'local.json'

        def record(t):
            report.write_text(json.dumps(dict(schema=3, desktop=['xvfb'], timestamp=t, build=build,
                                              apps={'putty': row})))
            compatibility.command(T.BASE, ['import', str(report)])

        record(1234)
        result = self.command('diagnose')
        self.assertNotIn('private path', str(result))
        self.assertIn('window driver', result['hints'][0])
        self.assertEqual(result['tested_runtimes'], [dict(id='default', build=build, desktop='xvfb', tested=1234)])
        (self.app.dir / 'last-run.log').write_text(
            '0030:err:module:import_dll Library VCRUNTIME140.dll (which is needed by private.exe) not found')
        advice = self.command('diagnose')['hints']
        self.assertEqual(len(advice), 1)
        self.assertIn('Visual C++', advice[0])
        self.assertNotIn('private.exe', advice[0])
        row['ok'] = False
        checks['reopen'] = 'failed'
        row['passed'].remove('reopen')
        record(1235)
        self.assertEqual(self.command('diagnose')['tested_runtimes'], [])

    def test_wayland_install_hints(self):
        self.assertIsNone(T.desktop.wayland_hint([]))
        with patch.object(T.desktop.shutil, 'which', side_effect=lambda tool: tool == 'apt'):
            self.assertEqual(T.desktop.wayland_hint(['libxkbregistry.so.0']), 'sudo apt install libxkbregistry0')
        with patch.object(T.desktop.shutil, 'which', side_effect=lambda tool: tool == 'pacman'):
            self.assertEqual(T.desktop.wayland_hint(['libwayland-client.so.0', 'libwayland-egl.so.1']),
                             'sudo pacman -S wayland')
        with patch.object(T.desktop.shutil, 'which', return_value=None):
            self.assertIn('PACKAGES.md', T.desktop.wayland_hint(['libxkbregistry.so.0']))

    def test_wayland_dependencies_ignore_launcher_library_path(self):
        import types
        folder = T.RUNTIME / 'lib/wine/x86_64-unix'
        folder.mkdir(parents=True)
        (folder / 'winewayland.so').write_bytes(b'libxkbregistry.so.0\0')
        with patch.object(T.desktop.subprocess, 'run', return_value=types.SimpleNamespace(stdout='libxkbregistry.so.0\n')) as run:
            self.assertEqual(T.desktop.wayland_missing(T.RUNTIME), ['libxkbregistry.so.0'])
            self.assertNotIn('LD_LIBRARY_PATH', run.call_args.kwargs['env'])
            (folder / 'libxkbregistry.so.0').touch()
            self.assertEqual(T.desktop.wayland_missing(T.RUNTIME), [])


if __name__ == '__main__':
    unittest.main()
