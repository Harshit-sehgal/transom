import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab
import release_evidence as evidence


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.data = {}
        suite = lab.suite_id()
        for name, desktop, apps in [('stable', 'xvfb', lab.profiles()), ('compatibility', 'xvfb', lab.profiles()),
                                    ('weston', 'weston', lab.profiles()),
                                    ('automatic', 'weston-desktop', ['notepadpp', 'notepad4', 'sumatrapdf']),
                                    ('native', 'weston-interactive', ['notepadpp', 'sumatrapdf'])]:
            report = dict(schema=3, timestamp=1234, desktop=['xvfb'] if desktop == 'xvfb' else ['xvfb', desktop],
                          suite=suite, build='a' * 64 if name == 'stable' else 'b' * 64, switch_build='b' * 64,
                          baseline='a' * 64, machine='x86_64', boot='boot', kernel='linux', apps={})
            for app in apps:
                spec = lab.APPS[app]
                steps = lab.workflow_steps(spec, app if '-' in desktop else None, automatic=name == 'automatic')
                checks = dict.fromkeys(steps, 'passed')
                if desktop == 'xvfb':
                    checks['wayland'] = 'untested'
                report['apps'][app] = dict(id=spec['id'], version=spec['version'], sha256=spec['sha256'],
                                           ok=True, checks=checks, passed=[k for k in checks if checks[k] == 'passed'])
            self.data[name] = report
        self.data['framework'] = dict(build='b' * 64, results=[
            dict(framework=app, backend=backend, status='passed',
                 passed=['compile', 'window', 'paint'] + (['keyboard_focus'] if app == 'wpf' else []) +
                        ['edit_repaint', 'close'])
            for app in ('win32', 'winforms', 'wpf') for backend in ('x11', 'wayland')])

    def check(self):
        for name, data in self.data.items():
            (self.folder / (name + '.json')).write_text(json.dumps(data))
        with patch.object(lab.runtimes, 'validate', return_value='b' * 64):
            return evidence.check(self.folder, self.folder)

    def test_complete(self):
        self.assertEqual(self.check()['physical_desktop'], 'untested')

    def test_wpf_requires_focus(self):
        self.data['framework']['results'][-1]['passed'].remove('keyboard_focus')
        with self.assertRaises(ValueError):
            self.check()

    def test_no_partial_or_mixed_runs(self):
        for name, change in [('automatic', {'apps': {}}), ('native', {'suite': 'other'}),
                             ('weston', {'build': 'c' * 64}), ('stable', {'switch_build': 'a' * 64}),
                             ('compatibility', {'boot': 'other'})]:
            with self.subTest(name=name), patch.dict(self.data[name], change), self.assertRaises(ValueError):
                self.check()
        results = self.data['framework']['results']
        results[-1] = results[0]
        with self.assertRaises(ValueError):
            self.check()
        with self.assertRaises(ValueError):
            json.loads('{"a":1,"a":2}', object_pairs_hook=evidence.unique)
