"""Offline contracts for the local compatibility reports and optional document workflows."""
from contextlib import closing, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import lab
import compatibility


class PrefixContents(unittest.TestCase):
    def test_fingerprint_covers_modes_links_and_file_contents(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'prefix'
            root.mkdir()
            outside = Path(folder) / 'outside'
            outside.write_text('external')
            (root / 'link').symlink_to(outside)
            (root / 'empty').mkdir()
            document = root / 'document'
            document.write_text('original')
            snapshot = Path(folder) / 'snapshot'
            shutil.copytree(root, snapshot, symlinks=True)

            original = lab.prefix_digest(root)
            os.utime(snapshot / 'document', (0, 0))
            outside.write_text('edited outside the prefix')
            self.assertEqual(lab.prefix_digest(snapshot), original)

            (snapshot / 'document').write_text('changed')
            self.assertNotEqual(lab.prefix_digest(snapshot), original)
            (snapshot / 'document').write_text('original')
            (snapshot / 'document').chmod(document.stat().st_mode ^ 0o100)
            self.assertNotEqual(lab.prefix_digest(snapshot), original)
            (snapshot / 'document').chmod(document.stat().st_mode)
            (snapshot / 'link').unlink()
            (snapshot / 'link').symlink_to(root / 'missing')
            self.assertNotEqual(lab.prefix_digest(snapshot), original)


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / 'report.json'
        spec = lab.APPS['notepadpp']
        self.row = {key: spec[key] for key in ('id', 'version', 'sha256')}
        checks = dict.fromkeys(compatibility.workflow_steps(spec), 'passed')
        checks['wayland'] = 'untested'
        self.row.update(checks=checks, passed=[k for k in checks if k != 'wayland'], ok=True,
                        join_ms=100, join_samples_ms=[100] * 5)
        self.report = dict(schema=3, build='a' * 64, timestamp=1, desktop=['xvfb'], boot='boot',
                           machine='arch', kernel='release', suite='launcher', apps={'notepadpp': self.row})

    def save(self):
        self.path.write_text(json.dumps(self.report))
        compatibility.command(self.base, ['import', str(self.path)])

    def test_legacy_and_desktop_specific_results_coexist(self):
        with closing(sqlite3.connect(self.base / 'compatibility.db')) as db, db:
            db.execute('CREATE TABLE results (id,version,installer,build,tested,ok,steps)')
            db.execute('INSERT INTO results VALUES (?,?,?,?,?,?,?)',
                       (self.row['id'], self.row['version'], self.row['sha256'], self.report['build'], 1, 0, 'install'))
        self.save()
        self.save()
        self.report['desktop'].append('weston')
        self.row['checks']['wayland'] = 'blocked'
        self.row['ok'] = False
        self.save()
        results = compatibility.command(self.base, ['notepadpp'])
        self.assertEqual(len(results), 3)
        self.assertIn('unknown  failed', str(results))
        self.assertIn('wayland=untested join_ms=100', str(results))
        self.assertIn('xvfb+weston  blocked', str(results))

    def test_schema_two_keeps_display_and_steps(self):
        self.report['schema'] = 2
        self.row.pop('checks')
        self.save()
        result, = compatibility.command(self.base, ['notepadpp'])
        self.assertIn('xvfb  passed', result)
        self.assertIn('edit_reopen', result)

    def test_reject_inconsistent_or_unrecognized_evidence(self):
        for changes in [dict(ok=False), dict(passed=[]), dict(join_ms=float('nan')),
                        dict(checks={}), dict(checks=dict(self.row['checks'], wayland='skipped')),
                        dict(sha256='f' * 64)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                list(compatibility.rows(dict(self.report, apps={'notepadpp': dict(self.row, **changes)})))

    def test_timing_requires_matched_environment_and_samples(self):
        after = deepcopy(self.report)
        row = after['apps']['notepadpp']
        def change():
            return lab.compare(self.report, after)['notepadpp']
        for samples in [[115] * 5, [200] * 4]:
            row['join_samples_ms'] = samples
            self.assertNotIn('warning', change())
        row['join_samples_ms'] = [116] * 5
        self.assertIn('second document', change()['warning'])
        self.assertFalse(change()['regression'])
        for key in ('boot', 'suite', 'desktop', 'machine', 'kernel'):
            after[key] = 'different'
            self.assertNotIn('warning', change())
            self.assertEqual(change()['delta'], {})
            after[key] = self.report[key]
        after['suite'] = 'other'
        row['passed'].remove('edit_reopen')
        self.assertTrue(change()['regression'])

    def test_extended_is_optional_and_setup_failures_block(self):
        self.assertEqual(set(lab.profiles(False)), {'putty', '7zip'})
        self.assertEqual(set(lab.profiles(True)), {'putty', '7zip', 'sumatrapdf', 'notepadpp'})
        with (patch.object(lab.runtimes, 'validate', return_value='b' * 64),
              patch.object(lab.runtimes, 'metadata', return_value={}),
              patch.object(lab, 'dependencies', side_effect=RuntimeError('missing test tool')),
              patch.object(lab, 'fixture') as fixture, redirect_stdout(StringIO())):
            report = lab.measure(self.base, self.base)
        fixture.assert_not_called()
        self.assertEqual(len(list(compatibility.rows(report))), 2)
        for row in report['apps'].values():
            self.assertFalse(row['ok'])
            self.assertEqual(row['checks']['setup'], 'blocked')
            self.assertEqual(row['checks']['install'], 'untested')
