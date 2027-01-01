"""Functional, timing and evidence contracts for the optional matrix."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

import lab
import lab_matrix
import compatibility


class Matrix(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)
        (self.home / 'Downloads').mkdir()

    def test_suite_scope(self):
        self.assertEqual(len(lab.profiles(expanded=True)), 8)
        self.assertEqual(lab.profiles(matrix=True), lab.APPS)
        self.assertGreaterEqual(len(lab.APPS), 60)
        self.assertEqual(list(lab.profiles(apps=['jq', '7zip', 'jq'])), ['jq', '7zip'])
        for name, profile in lab.APPS.items():
            with self.subTest(profile=name):
                self.assertTrue(profile['url'].startswith('https://'))
                self.assertRegex(profile['sha256'], r'^[0-9a-f]{64}$')
                self.assertTrue(profile['id'] and profile['version'])
                self.assertTrue(bool(profile.get('window')) ^ bool(profile.get('tool')))

    def test_extract_selected_member_only(self):
        fixture = self.home / 'program.zip'
        with ZipFile(fixture, 'w') as archive:
            archive.writestr('dir/name.exe', b'program')
            archive.writestr('../unwanted.exe', b'helper')
            archive.writestr('extra.exe', b'other')
        output = self.home / 'Downloads'
        installed = lab_matrix.standalone(dict(tool='dir/name.exe', mode='zip'), fixture, output)
        self.assertEqual(installed, output / 'name.exe')
        self.assertEqual(installed.read_bytes(), b'program')
        self.assertFalse((self.home / 'unwanted.exe').exists())
        self.assertFalse((output / 'extra.exe').exists())

    def test_output_must_match_current_attempt(self):
        lab_matrix.command('jq', self.home, self.home, lambda *a: 'input-0\n', 0)
        with self.assertRaisesRegex(RuntimeError, 'unexpected results'):
            lab_matrix.command('jq', self.home, self.home, lambda *a: 'input-0\n', 1)

    def test_command_rejects_unverified_output(self):
        for attempt, name in enumerate(('coreutils', 'ruff', 'hyperfine')):
            with self.subTest(app=name):
                def stale(*args):
                    (self.home / f'Downloads/run {attempt}/timing.json').write_text('{"results":[]}')
                    return '0' * 64 + '  sample.txt'
                with self.assertRaisesRegex(RuntimeError, 'unexpected results'):
                    lab_matrix.command(name, self.home, self.home, stale, attempt)

    def test_command_does_not_claim_window_checks(self):
        profile = lab.APPS['jq']
        steps = compatibility.workflow_steps(profile)
        self.assertEqual(steps, ['setup', 'doctor', 'install', 'command', 'remove'])
        row = dict(profile, passed=steps, checks=dict.fromkeys(steps, 'passed'), ok=True, command_ms=55)
        report = dict(schema=3, desktop=['xvfb'], build='a' * 64, timestamp=1, apps={'jq': row})
        evidence, = compatibility.rows(report)
        self.assertIn('command_ms', evidence[-1])
        row['checks']['wayland'] = 'passed'
        with self.assertRaises(ValueError):
            list(compatibility.rows(report))

    def test_gate_requires_reproducible_evidence(self):
        for name, key in [('jq', 'command_samples_ms'), ('putty', 'reopen_rss_samples_kib'),
                          ('putty', 'reopen_stop_samples_ms')]:
            with self.subTest(metric=key):
                row = dict(passed=[], ok=True)
                if name == 'putty':
                    row.update(samples_ms=[100] * 5, reopen_stop_samples_ms=[100] * 5,
                               reopen_rss_samples_kib=[100] * 5)
                row[key] = [100] * 5
                old = dict(schema=3, machine='cpu', desktop=['xvfb'], boot='session', kernel='kernel',
                           suite='suite', apps={name: row})
                new = deepcopy(old)

                def failures():
                    new['comparison'] = lab.compare(old, new)
                    return lab.performance_failures(old, new)

                self.assertFalse(failures())
                for samples in ([115] * 5, [116] * 4, [116] * 5):
                    new['apps'][name][key] = samples
                    self.assertEqual(bool(failures()), samples[0] != 115)
                new['apps'][name][key] = [float('nan')] * 5
                with self.assertRaises(ValueError):
                    failures()
                new['apps'][name][key] = [100] * 5
                new['boot'] = 'other'
                self.assertIn('matched', failures()[name])
