"""Privacy boundaries and recovery behavior for the host snapshot."""
import io
import json
from unittest.mock import patch
from open_with import NotepadDiagnostics
from test_transom import Base, T

__all__ = ['Diagnostics', 'NotepadDiagnostics']


class Diagnostics(Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()

    def test_installation_confirmation(self):
        view = json.loads(self.w.cli('inspect', 'demo').stdout)['lifecycle']
        self.assertEqual(view['title'], 'Demo')
        self.assertFalse(view['updates'])
        self.assertRegex(view['identity'], '^[0-9a-f]{64}$')
        self.app.save(dict(self.app.conf, network=False))
        args = ['remove', 'demo', '--yes', '--if-instance']
        for suffix in ([], ['x'], [view['identity']]):
            self.assertNotEqual(self.w.cli(*args, *suffix).returncode, 0)
            self.assertTrue(self.app.conf_file.exists())
        current = T.diagnostics.instance(self.app)
        result = self.w.cli(*args, current)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.app.conf_file.exists())

    def test_installation_changes_while_closing(self):
        identity = T.diagnostics.instance(self.app)
        def change(app):
            app.save(dict(app.conf, network=False))
            return io.BytesIO()
        with patch.object(T, 'lock_app', side_effect=change), self.assertRaises(SystemExit):
            T._cmd_remove(self.app, True, identity)
        self.assertTrue(self.app.conf_file.exists())

    def test_inventory(self):
        caps = dict(desktop='User-Secret:GNOME', session='wayland', gpu=['secret'],
                    wayland_protocols={'xdg_activation_v1': 1, 'secret': 2})
        drm = self.w.root / 'devices'
        for i, vendor in enumerate(('0x8086','0x1002','0x10de','0x1af4','secret')):
            d = drm / f'card{i}/device'
            d.mkdir(parents=True)
            (d / 'vendor').write_text(vendor)
            out = drm / f'card{i}-HDMI-A-1'
            out.mkdir()
            (out / 'status').write_text('connected' if i < 2 else 'disconnected')
        report = T.diagnostics.hardware(caps, 'build', drm)
        self.assertEqual([card['vendor'] for card in report['graphics']], ['Intel','AMD','NVIDIA','Virtio','other'])
        self.assertEqual(report['render_nodes'], 1)
        self.assertEqual(report['connected_outputs'], 2)
        self.assertEqual(report['physical_verification'], 'untested')
        self.assertNotIn('secret', str(report).lower())
        self.assertNotIn(str(self.w.root), str(report))

    def test_doctor(self):
        result = self.w.cli('doctor', '--hardware', '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['kind'], 'inventory')

    def test_session_summary(self):
        log = 'PRIVATE FILE.txt Unhandled page fault'
        T.diagnostics.record(self.app, 1, 'wayland', log, {'configuration': 13})
        data = T.diagnostics.result(self.app, self.app.conf, [])
        self.assertEqual(data['failure'], 'APPLICATION_CRASHED')
        self.assertEqual(data['exit_code'], 1)
        self.assertEqual(data['stop'], '')
        self.assertEqual(data['timings_ms'], {'configuration': 13})
        self.assertNotIn('PRIVATE', (self.app.dir / 'session-result.json').read_text())
        T.diagnostics.record(self.app, 0, 'wayland', log, {})
        zero = T.diagnostics.result(self.app, {}, [])
        self.assertEqual(zero['failure'], '')
        self.assertEqual(zero['exit_code'], 0)
        self.assertEqual(zero['stop'], '')

    def test_stop_observability_and_sanitization(self):
        log = 'PRIVATE /home/alice/secret.doc closing'
        T.diagnostics.record(self.app, 137, 'wayland', log, {}, stop='close')
        raw_text = (self.app.dir / 'session-result.json').read_text()
        self.assertNotIn('PRIVATE', raw_text)
        self.assertNotIn('/home/alice', raw_text)
        raw = json.loads(raw_text)
        self.assertEqual(raw['failure'], 'APPLICATION_EXITED')
        self.assertEqual(raw['exit_code'], 137)
        self.assertEqual(raw['stop'], 'close')
        res = T.diagnostics.result(self.app, self.app.conf, [])
        self.assertEqual((res['failure'], res['exit_code'], res['stop']), ('APPLICATION_EXITED', 137, 'close'))

        # Stop stage never downgrades a crash classification and persists negative signal exit codes.
        T.diagnostics.record(self.app, -15, 'x11', 'PRIVATE Unhandled page fault', {}, stop='sigterm')
        crash = T.diagnostics.result(self.app, self.app.conf, [])
        self.assertEqual((crash['failure'], crash['exit_code'], crash['stop']), ('APPLICATION_CRASHED', -15, 'sigterm'))
        self.assertNotIn('PRIVATE', (self.app.dir / 'session-result.json').read_text())

        # Untrusted stop values are rejected on write and read; non-int exit codes (including bool) become None.
        T.diagnostics.record(self.app, 137, 'wayland', '', {}, stop='../secret')
        raw_text = (self.app.dir / 'session-result.json').read_text()
        self.assertNotIn('secret', raw_text)
        self.assertEqual(json.loads(raw_text)['stop'], '')
        self.assertEqual(T.diagnostics.result(self.app, {}, [])['stop'], '')

        for payload, want_rc, want_stop in (
            ({'failure': 'APPLICATION_EXITED', 'exit_code': True, 'stop': '../secret'}, None, ''),
            ({'failure': 'APPLICATION_EXITED', 'exit_code': '137', 'stop': 123}, None, ''),
            ({'failure': 'APPLICATION_EXITED', 'exit_code': 0, 'stop': 'wineserver_kill'}, 0, 'wineserver_kill'),
        ):
            (self.app.dir / 'session-result.json').write_text(json.dumps(payload))
            got = T.diagnostics.result(self.app, {}, [])
            self.assertEqual((got['exit_code'], got['stop']), (want_rc, want_stop))

    def test_unreadable_history(self):
        for s in ('[', '[]', '{"failure":"bogus"}', '{"failure":{}}', 'x' * 5000):
            (self.app.dir / 'session-result.json').write_text(s)
            self.assertEqual(T.diagnostics.result(self.app, {}, [])['failure'], '')

    def test_symptoms(self):
        for symptom, category in [('No space left on device', 'DISK_FULL'), ('bwrap: failed', 'SANDBOX_FAILED'),
                                   ('nodrv_CreateWindow', 'DISPLAY_UNAVAILABLE'),
                                   ('err:module:import_dll', 'DEPENDENCY_MISSING'),
                                   ('Failed to initialize Vulkan', 'GRAPHICS_INITIALIZATION_FAILED'),
                                   ('unknown status', 'APPLICATION_EXITED')]:
            self.assertEqual(T.diagnostics.classify(symptom), category)
            self.assertTrue(T.diagnostics.ADVICE[category])

    def test_reviewed_sizes_only_exclude(self):
        with patch.object(T.app_profiles, '_SIZES', {3}), patch.object(T.app_profiles, 'reviewed_digest') as recognize:
            T.app_profiles.reviewed_archive(io.BytesIO(b'other'))
            recognize.assert_not_called()
            T.app_profiles.reviewed_archive(io.BytesIO(b'abc'))
            recognize.assert_called_once_with(T.hashlib.sha256(b'abc').hexdigest())

    def test_gated_review(self):
        answers = iter(['unknown', '', 'n', 'y', 'q'])
        result = T.diagnostics.observe(lambda _: next(answers))
        self.assertEqual(result['identity'], 'untested')
        self.assertEqual(result['activation'], 'failed')
        self.assertEqual(result['modal'], 'passed')
        self.assertEqual(result['scaling'], 'untested')

    def test_local_evidence(self):
        path = self.w.root / 'report.json'
        result = self.w.cli('test', 'desktop', 'demo', '--output', path)
        self.assertEqual(result.returncode, 0, result.stderr)
        contents = path.read_text()
        self.assertNotIn(str(self.w.home), contents)
        data = json.loads(contents)
        self.assertEqual(set(data['observations'].values()), {'untested'})
        self.assertIsNone(data['package'])
        self.assertNotEqual(self.w.cli('test', 'desktop', 'demo', '--output', path).returncode, 0)
        self.assertEqual(path.read_text(), contents)

    def test_launcher_rewrite(self):
        T.write_menu(self.app, self.app.conf)
        path = T.MENU / 'transom-demo.demo.desktop'
        stamp = path.stat().st_ino
        T.write_menu(self.app, self.app.conf)
        self.assertEqual(stamp, path.stat().st_ino)
        other = self.w.root / 'private'
        other.write_text('unrelated')
        path.unlink()
        path.symlink_to(other)
        T.write_menu(self.app, self.app.conf)
        self.assertFalse(path.is_symlink())
        self.assertEqual(other.read_text(), 'unrelated')

    def test_accent_format(self):
        for value in (None, 4, (), (-1, -1, -1), (1, 2, 3), (0, float('nan'), 0), ('0', 0, 0)):
            self.assertIsNone(T.appearance.accent(value))
        self.assertEqual(T.appearance.accent((0, .5, 1)), '0080ff')
        (T.RUNTIME / 'shim').mkdir(exist_ok=True)
        (T.RUNTIME / 'shim/theme.exe').touch()
        self.assertEqual(T.theme_line({}, None, '0080ff'), '')
        (T.RUNTIME / 'BUILD-INFO').write_text('appearance=1\n')
        self.assertTrue(T.theme_line({}, 1, '0080ff').endswith('dark 0080ff'))
        self.assertEqual(T.theme_line({}, None, '00;exit'), '')

    def test_fallback_copy_is_private(self):
        source = self.w.root / 'input'
        target = self.w.root / 'target'
        source.write_bytes(b'z' * 200000)
        with patch.object(T.fcntl, 'ioctl', side_effect=OSError), target.open('wb') as out:
            T.copy_file(source, out)
        self.assertEqual(source.read_bytes(), target.read_bytes())
        target.write_bytes(b'changed')
        self.assertEqual(source.stat().st_size, 200000)

    def test_local_evidence_separates_desktops_and_versions(self):
        import compatibility as lab
        profile = lab.PROFILES['notepadpp']
        source = {k: profile[k] for k in ('id', 'sha256', 'version')}
        conf = {'portable_source': source}
        build = '2' * 64
        (T.RUNTIME / 'BUILD-INFO').write_text('build_id=' + build)
        path = self.w.root / 'local.json'
        def record(desktop, time, fail=None):
            keys = lab.workflow_steps(profile, 'notepadpp', automatic=desktop.endswith('-desktop'))
            checks = dict.fromkeys(keys, 'passed')
            if fail:
                checks[fail] = 'failed'
                keys.remove(fail)
            row = dict(source, checks=checks, passed=keys, ok=not fail)
            path.write_text(json.dumps(dict(schema=3, desktop=['xvfb', desktop], build=build,
                                            timestamp=time, apps={'notepadpp': row})))
            lab.command(T.BASE, ['import', str(path)])
        record('kwin-desktop', 2)
        record('mutter-interactive', 3)
        ratings = T.app_profiles.local_ratings
        self.assertEqual([x['rating'] for x in ratings(T, conf)], ['Native workflow passed', 'Desktop workflow passed'])
        record('kwin-desktop', 4, 'desktop_launch')
        self.assertEqual(ratings(T, conf)[0]['rating'], 'Partial')
        self.assertEqual(ratings(T, {'winget': dict(source, version='other')}), [])
        (T.RUNTIME / 'BUILD-INFO').write_text('build_id=' + '3' * 64)
        self.assertEqual(ratings(T, conf), [])

    def test_warm_start_guards(self):
        conf = {'desktop': {'warm_start': 'on'}}
        allowed = T.desktop.warm_allowed
        self.assertFalse(allowed({}, False, [], []))
        self.assertTrue(allowed(conf, False, [], []))
        self.assertFalse(allowed(conf, True, [], []))
        self.assertFalse(allowed(conf, False, ['file'], []))
        self.assertFalse(allowed(conf, False, [], ['file']))
        for key in ('_documents', '_remembered', '_picker', 'camera', 'microphone'):
            self.assertFalse(allowed(dict(conf, **{key: True}), False, [], []))

    def test_wpf_settings(self):
        conf = dict(_backend='x11')
        prepare = lambda: T.desktop.prepare(self.app, conf, 'start')
        self.assertEqual(prepare(), 'start')
        T.desktop.configure(conf, ['set', 'wpf-rendering', 'software'])
        self.assertIn('DisableHWAcceleration /t REG_DWORD /d 1', prepare())
        self.assertIn('DisableHWAcceleration', prepare())  # interrupted before confirmation
        for marker, value in conf['_applied'].items():
            marker.write_text(value)
        self.assertEqual(prepare(), 'start')
        T.desktop.configure(conf, ['reset'])
        self.assertIn('DisableHWAcceleration /t REG_DWORD /d 0', prepare())
        with self.assertRaises(ValueError):
            T.desktop.configure(conf, ['set', 'wpf-rendering', 'never'])
