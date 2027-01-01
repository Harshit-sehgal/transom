"""Runtime choice requires matching local evidence and explicit consent."""
import json
import os

import test_transom as base
from test_transom import T
import app_profiles
import compatibility
import runtimes


class RuntimeChoice(base.Base):
    def setUp(self):
        super().setUp()
        self.spec = compatibility.PROFILES['putty']
        self.src = {k: self.spec[k] for k in ('id', 'version', 'sha256')}
        self.app = self.w.app(winget=self.src)
        self.current = runtimes.validate(T.RUNTIME)
        runtimes.add(T.BASE, 'other', T.RUNTIME)
        other = T.BASE / 'runtimes/other'
        (other / 'extra').write_text('distinct')
        self.local = runtimes.digest(other)
        (other / 'BUILD-INFO').write_text('build_id=' + self.local + '\n')

    def record(self, build, timestamp, backend='xvfb', ok=True):
        interactive = backend != 'xvfb'
        steps = compatibility.workflow_steps(self.spec, 'putty' if interactive else None,
                                              automatic=backend.endswith('-desktop'))
        checks = dict.fromkeys(steps, 'passed')
        if not interactive:
            checks['wayland'] = 'untested'
        if not ok:
            checks['remove'] = 'failed'
        row = dict(self.src, checks=checks, ok=ok, passed=[k for k in checks if checks[k] == 'passed'])
        path = self.w.root / 'report.json'
        path.write_text(json.dumps(dict(schema=3, build=build, timestamp=timestamp, apps={'putty': row},
                                        desktop=['xvfb', backend] if interactive else ['xvfb'])))
        compatibility.command(T.BASE, ['import', str(path)])

    def choice(self, **env):
        res = self.w.cli('runtime', 'recommend', self.app.name, env={'WAYLAND_DISPLAY': '', **env})
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_opt_in_exact_identity_and_recent_failure(self):
        original = self.app.conf_file.read_bytes()
        self.assertIsNone(self.choice()['recommended'])
        self.record(self.local, 100)
        self.assertEqual(self.choice()['recommended'], 'other')
        self.assertEqual(self.app.conf_file.read_bytes(), original)
        self.record(self.local, 101, ok=False)
        self.assertIsNone(self.choice()['recommended'])
        self.assertNotEqual(self.w.cli('runtime', 'use', 'demo', '--recommended').returncode, 0)
        self.assertEqual(self.app.conf_file.read_bytes(), original)
        self.record(self.local, 102)
        for conf in (dict(profile='off'), dict(winget=dict(self.src, sha256='0' * 64))):
            self.app.save(dict(json.loads(original), **conf))
            self.assertIsNone(self.choice()['recommended'])

    def test_current_build_preferred_and_no_rollback_created(self):
        self.record(self.current, 100)
        self.record(self.local, 200)
        self.assertEqual(self.choice()['recommended'], 'default')
        self.assertEqual(self.w.cli('runtime', 'use', 'demo', '--recommended').returncode, 0)
        self.assertNotIn('runtime_previous', self.app.conf)

    def test_ignores_corrupt_build(self):
        self.record(self.local, 100)
        (T.BASE / 'runtimes/other/extra').write_text('different')
        self.assertIsNone(self.choice()['recommended'])

    def test_wayland_requires_matching_compositor(self):
        self.record(self.local, 100)
        self.record(self.local, 101, 'kwin-desktop')
        self.app.save(dict(self.app.conf, desktop={'display': 'wayland'}))
        self.assertIsNone(self.choice(XDG_CURRENT_DESKTOP='GNOME')['recommended'])
        self.assertIsNone(self.choice(XDG_CURRENT_DESKTOP='other')['recommended'])
        self.assertEqual(self.choice(XDG_CURRENT_DESKTOP='KDE')['recommended'], 'other')
        self.record(self.local, 102, 'kwin-interactive', ok=False)
        self.assertIsNone(self.choice(XDG_CURRENT_DESKTOP='KDE')['recommended'])

    def test_link_only_matching_local_file_once(self):
        conf = dict(portable_source=self.src)
        src = dict(id=self.src['id'], version=self.src['version'], key='reg')
        result = app_profiles.link_catalogue(conf, src)
        self.assertEqual(result, dict(src, sha256=self.src['sha256']))
        self.assertNotIn('sha256', src)
        for other in (dict(src, version='newer'), dict(src, id='unknown')):
            self.assertNotIn('sha256', app_profiles.link_catalogue(conf, other))
        self.assertNotIn('sha256', app_profiles.link_catalogue(dict(conf, winget=src), src))

    @base.needs_bwrap
    def test_apply_and_rollback(self):
        self.record(self.local, 100)
        res = self.w.cli('runtime', 'use', 'demo', '--recommended')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.app.conf['runtime_selection'], 'other')
        self.assertEqual(self.app.conf['runtime'], self.local)
        self.assertEqual(self.w.cli('runtime', 'rollback', 'demo').returncode, 0)
        self.assertEqual(self.app.conf['runtime_selection'], 'default')

    @base.needs_bwrap
    def test_prepare_refreshes_before_recommended_switch_and_preserves_rollback(self):
        os.utime(T.RUNTIME / 'share/wine/wine.inf', (1111111111, 1111111111))
        os.utime(T.BASE / 'runtimes/other/share/wine/wine.inf', (1234567890, 1234567890))
        self.record(self.local, 100)
        self.app.save(dict(self.app.conf, runtime='stale-default'))
        pending = self.w.app('pending')
        pending.save(dict(pending.conf, runtime='stale-default', runtime_pending={'staged': True, 'original': 1, 'target': 'other', 'new_build': self.local, 'old_build': self.current}))
        self.assertNotEqual(self.w.cli('runtime', 'use', 'demo', '--recommended', env={'WAYLAND_DISPLAY': ''}).returncode, 0)
        prep = self.w.cli('_prepare')
        self.assertEqual(prep.returncode, 0, prep.stderr)
        self.assertEqual(self.app.conf['runtime'], runtimes.identity(T.RUNTIME))
        self.assertEqual(pending.conf['runtime'], 'stale-default')
        self.assertIn('runtime_pending', pending.conf)
        res = self.w.cli('runtime', 'use', 'demo', '--recommended', env={'WAYLAND_DISPLAY': ''})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((self.app.prefix / '.update-timestamp').read_text(), '1234567890\n')
        self.assertEqual((self.app.dir / 'prefix.previous/.update-timestamp').read_text(), '1111111111\n')
        self.assertEqual(self.w.cli('runtime', 'rollback', 'demo').returncode, 0)
        self.assertEqual(self.app.conf['runtime_selection'], 'default')
        self.assertEqual((self.app.prefix / '.update-timestamp').read_text(), '1111111111\n')
