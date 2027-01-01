from copy import deepcopy
import unittest

import benchmark_report
import lab


def report(samples, *, stop=None, rss=None):
    spec = lab.APPS['putty']
    checks = dict.fromkeys(lab.workflow_steps(spec), 'passed')
    checks['wayland'] = 'untested'
    row = dict(id=spec['id'], version=spec['version'], sha256=spec['sha256'], ok=True, checks=checks,
               passed=[key for key in checks if key != 'wayland'], samples_ms=samples,
               reopen_stop_samples_ms=[] if stop is None else stop,
               reopen_rss_samples_kib=[] if rss is None else rss)
    return dict(schema=3, desktop=['xvfb'], build='a' * 64, machine='x86_64', kernel='6.12',
                boot='this boot', suite='this suite', timestamp=1, apps={'putty': row})


class BenchmarkReport(unittest.TestCase):
    def test_observed_median_p95_and_drift(self):
        result = benchmark_report.render(report(list(range(1, 21)), stop=[50] * 10, rss=[4096] * 5))
        self.assertIn('| putty | Reopen (ms) | 20 | 10.5 | 19 | 3 | 18 | +500.0% |', result)
        self.assertIn('| putty | Shutdown (ms) | 10 | 50 | — | 50 | 50 | +0.0% |', result)
        self.assertIn('| putty | Reopen process-tree RSS (KiB) | 5 | 4096 | — | — | — | — |', result)

    def test_p95_and_drift_require_enough_samples(self):
        result = benchmark_report.render(report([10] * 19, stop=[1] * 9, rss=[0] * 5 + [1] * 5))
        self.assertIn('| putty | Reopen (ms) | 19 | 10 | — | 10 | 10 | +0.0% |', result)
        self.assertIn('| putty | Shutdown (ms) | 9 | 1 | — | — | — | — |', result)
        self.assertIn('| putty | Reopen process-tree RSS (KiB) | 10 | 0.5 | — | 0 | 1 | — |', result)

    def test_matched_warnings_use_the_lab_threshold_and_minimum(self):
        baseline = report([20] * 5, stop=[20] * 5, rss=[100] * 4)
        candidate = report([24] * 5, stop=[23] * 5, rss=[200] * 5)
        result = benchmark_report.render(candidate, baseline)
        self.assertIn('median reopen time increased by more than 15%', result)
        self.assertNotIn('median stop time increased', result)
        self.assertNotIn('median reopen RSS increased', result)
        self.assertIn('| putty | Reopen (ms) | 5 | 5 | +20.0% |', result)
        self.assertIn('| putty | Shutdown (ms) | 5 | 5 | +15.0% |', result)
        self.assertIn('| putty | Reopen process-tree RSS (KiB) | 4 | 5 | — |', result)

    def test_requires_matching_context_and_passing_runs(self):
        baseline = report([50] * 5)
        for field, changed in [('desktop', ['xvfb', 'weston']), ('machine', 'arm64'), ('kernel', '6.14'),
                               ('suite', 'other'), ('boot', None), ('boot', 'other boot')]:
            candidate = report([500] * 5)
            candidate[field] = changed
            if field == 'desktop':
                row = candidate['apps']['putty']
                row['checks']['wayland'] = 'passed'
                row['passed'].append('wayland')
            with self.subTest(field=field, changed=changed):
                result = benchmark_report.render(candidate, baseline)
                self.assertIn('differs for ' + field, result)
                self.assertNotIn('Median change', result)
                self.assertNotIn('median reopen time increased', result)

        candidate = report([500] * 5)
        row = candidate['apps']['putty']
        row['ok'] = False
        row['checks']['remove'] = 'failed'
        row['passed'].remove('remove')
        result = benchmark_report.render(candidate, baseline)
        self.assertIn('Failed or blocked workflows were excluded (putty).', result)
        self.assertNotIn('Median change', result)
        self.assertNotIn('500', result)

    def test_invalid_schema_and_measurements(self):
        candidate = report([1])
        for samples in ([False], [-1], [float('nan')], [float('inf')], [0] * 101, '42'):
            invalid = deepcopy(candidate)
            invalid['apps']['putty']['samples_ms'] = samples
            with self.subTest(samples=samples), self.assertRaisesRegex(ValueError, 'invalid samples'):
                benchmark_report.render(invalid)
        with self.assertRaisesRegex(ValueError, 'schema 3'):
            benchmark_report.render(dict(candidate, schema=2))
