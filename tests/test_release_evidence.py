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
                if app == 'putty':
                    build, switch_build = report['build'], report['switch_build']
                    report['apps'][app]['migration'] = dict(
                        before=dict(runtime_selection='default', build=build, runtime_previous=None,
                                    previous_build=None, prefix_sha256='c' * 64),
                        switched=dict(runtime_selection='candidate', build=switch_build, runtime_previous='default',
                                      previous_build=build, snapshot_sha256='c' * 64),
                        restored=dict(runtime_selection='default', build=build, runtime_previous='candidate',
                                      previous_build=switch_build, prefix_sha256='c' * 64),
                    )
            self.data[name] = report
        self.data['framework'] = dict(build='b' * 64, results=[
            dict(framework=app, backend=backend, status='passed',
                 passed=['compile', 'window', 'paint'] + (['keyboard_focus'] if app == 'wpf' else []) +
                        ['edit_repaint', 'close'])
            for app in ('win32', 'winforms', 'wpf') for backend in ('x11', 'wayland')])

        self.data['input'] = dict(build='b' * 64, results=[])
        for backend in ('x11', 'wayland'):
            for layout, a, b in [('us', 'y[', 'Y'), ('de', 'zü', 'Z')]:
                observed = dict(focus_first=dict(focus='A', first='', second=''),
                                layout_text=dict(focus='A', first=a, second=''),
                                focus_second=dict(focus='B', first=a, second=''),
                                shifted_text=dict(focus='B', first=a, second=b),
                                focus_return=dict(focus='A', first=a, second=b),
                                resumed_text=dict(focus='A', first=a + 'a', second=b),
                                composed_text=dict(focus='A', first='y[aé' if layout == 'us' else 'züa@€é', second=b))
                if (backend, layout) == ('x11', 'de'):
                    observed['queued_text'] = dict(focus='A', first='züa@€é@e€', second=b)
                self.data['input']['results'].append(dict(backend=backend, layout=layout, status='passed',
                    observed=observed, passed=['compile', 'windows', *observed, 'close']))
                if backend == 'wayland':
                    codes = (['15c+', '15c-', '028+', '028-'] if layout == 'us' else ['00d+', '00d-']) + ['012+', '012-']
                    self.data['input']['results'][-1]['compose_scans'] = dict(key=codes, raw=codes)

    def test_input_requires_layout_and_resumed_typing(self):
        cases = self.data['input']['results']
        with patch.dict(cases[-1]['compose_scans'], raw=[]), self.assertRaisesRegex(ValueError, 'Compose'):
            self.check()
        with patch.dict(cases[-1], layout='us'), self.assertRaisesRegex(ValueError, 'repeated input'):
            self.check()
        with patch.dict(cases[1]['observed']['queued_text'], first='züa@€é@€€'), self.assertRaisesRegex(ValueError, 'keyboard'):
            self.check()
        for stage, field, value in [('layout_text', 'first', 'yß'), ('resumed_text', 'focus', 'B'),
                                    ('composed_text', 'first', 'züa@€e')]:
            with patch.dict(cases[-1]['observed'][stage], {field: value}), self.assertRaisesRegex(ValueError, 'keyboard'):
                self.check()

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

    def test_requires_observed_migration_and_rollback(self):
        row = self.data['stable']['apps']['putty']
        migration = row['migration']
        with patch.dict(row, migration=None), self.assertRaisesRegex(ValueError, 'missing PuTTY migration'):
            self.check()
        for phase, change in [('before', {'build': 'b' * 64}),
                              ('before', {'prefix_sha256': ''}),
                              ('switched', {'runtime_selection': 'default'}),
                              ('switched', {'build': 'a' * 64}),
                              ('switched', {'runtime_previous': 'candidate'}),
                              ('switched', {'snapshot_sha256': 'd' * 64}),
                              ('restored', {'runtime_selection': 'candidate'}),
                              ('restored', {'previous_build': 'a' * 64}),
                              ('restored', {'prefix_sha256': 'd' * 64})]:
            with self.subTest(phase=phase, change=change), patch.dict(migration[phase], change):
                with self.assertRaisesRegex(ValueError, 'PuTTY'):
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
