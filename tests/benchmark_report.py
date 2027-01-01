"""Summarize repeated Transom lab measurements and compare an optional baseline."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab


METRICS = {
    'samples_ms': ('Reopen', 'ms'),
    'reopen_stop_samples_ms': ('Shutdown', 'ms'),
    'reopen_rss_samples_kib': ('Reopen process-tree RSS', 'KiB'),
    'join_samples_ms': ('Second document', 'ms'),
    'page_ready_samples_ms': ('First page', 'ms'),
    'compare_samples_ms': ('Comparison', 'ms'),
    'frame_samples_ms': ('First frame', 'ms'),
    'database_samples_ms': ('Database', 'ms'),
    'writer_samples_ms': ('Writer save', 'ms'),
    'command_samples_ms': ('Command', 'ms'),
}
DESKTOP_METRICS = ('samples_ms', 'reopen_stop_samples_ms', 'reopen_rss_samples_kib')
RUN_CONTEXT = ('desktop', 'machine', 'kernel', 'boot', 'suite')


def summarize(report):
    if not isinstance(report, dict) or report.get('schema') != 3:
        raise ValueError('expected a schema 3 lab report')
    list(lab.rows(report))
    summary = {}
    for name, row in sorted(report['apps'].items()):
        if not row['ok']:
            continue
        expected = ('command_samples_ms',) if 'tool' in lab.APPS[name] else DESKTOP_METRICS
        summary[name] = metrics = {}
        for key in METRICS:
            if key not in row and key not in expected:
                continue
            values = row.get(key, [])
            if not isinstance(values, list) or len(values) > 100 or any(
                    type(value) not in (int, float) or not 0 <= value < 10**10 for value in values):
                raise ValueError(f'{name}: invalid samples for {key}')
            metrics[key] = values
    return summary


def percent(before, after):
    return f'{(after - before) / before:+.1%}' if before else '—'


def describe(label, report, summary):
    lines = [
        f'## {label}',
        '',
        f"Build `{report['build']}` · {' + '.join(report['desktop'])}",
        '',
    ]
    failed = sorted(report['apps'].keys() - summary.keys())
    if failed:
        lines += ['Failed or blocked workflows were excluded (' + ', '.join(failed) + ').', '']
    if not summary:
        return lines
    lines += [
        '| App | Measurement | Samples | Median | p95 | First five median | Last five median | Change |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]
    for name, metrics in summary.items():
        for key, values in metrics.items():
            metric, unit = METRICS[key]
            count = len(values)
            center = f'{median(values):g}' if count else '—'
            tail = f'{sorted(values)[(95 * count + 99) // 100 - 1]:g}' if count >= 20 else '—'
            start = end = drift = '—'
            if count >= 10:
                first, last = median(values[:5]), median(values[-5:])
                start, end, drift = f'{first:g}', f'{last:g}', percent(first, last)
            lines.append(f'| {name} | {metric} ({unit}) | {count} | {center} | {tail} | {start} | {end} | {drift} |')
    return lines + ['']


def compare_runs(baseline, report, old, new):
    lines = ['## Matched-run comparison', '']
    mismatched = [key for key in RUN_CONTEXT if not baseline.get(key) or baseline.get(key) != report.get(key)]
    if mismatched:
        return lines + ['Timing comparison unavailable. Run context is missing or differs for '
                        + ', '.join(mismatched) + '.', '']
    shared = sorted(old.keys() & new.keys())
    if not shared:
        return lines + ['Timing comparison requires a passing measurement of the same app in both runs.', '']
    changes = lab.compare(dict(baseline, apps={name: baseline['apps'][name] for name in shared}),
                          dict(report, apps={name: report['apps'][name] for name in shared}))
    lines += ['Run context matches on desktop, architecture, kernel, boot and suite.', '']
    unavailable = sorted((baseline['apps'].keys() | report['apps'].keys()) - set(shared))
    if unavailable:
        lines += ['Two passing runs were unavailable for ' + ', '.join(unavailable) + '.', '']
    warnings = [f"- For {name}, {changes[name]['warning']}." for name in shared if 'warning' in changes[name]]
    if warnings:
        lines += warnings + ['']
    lines += [
        '| App | Measurement | Baseline samples | Candidate samples | Median change |',
        '| --- | --- | ---: | ---: | ---: |',
    ]
    for name in shared:
        for key in METRICS:
            if key not in old[name] and key not in new[name]:
                continue
            before, after = old[name].get(key, []), new[name].get(key, [])
            delta = percent(median(before), median(after)) if min(len(before), len(after)) >= 5 else '—'
            label, unit = METRICS[key]
            lines.append(f'| {name} | {label} ({unit}) | {len(before)} | {len(after)} | {delta} |')
    return lines + ['']


def render(report, baseline=None):
    current = summarize(report)
    lines = ['# Transom lab benchmark', '', *describe('Candidate' if baseline is not None else 'Run', report, current)]
    if baseline is not None:
        previous = summarize(baseline)
        lines += describe('Baseline', baseline, previous)
        lines += compare_runs(baseline, report, previous, current)
    lines += [
        'The table covers repeated launches or commands. Process-tree RSS can count shared pages more than once.',
        'Nearest-rank p95 needs at least 20 samples. Within-run change compares the first and last five',
        'medians when at least 10 samples are available. It describes the observed run.',
        'Matched-run median changes need at least five samples per run. The lab warns on increases greater',
        'than 15%. A dash indicates insufficient samples or a zero starting median for a percentage.',
        '',
    ]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--output', type=Path, help='write Markdown to this path (default: stdout)')
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text())
        baseline = json.loads(args.baseline.read_text()) if args.baseline else None
        if args.baseline and baseline is None:
            raise ValueError('expected a schema 3 lab baseline')
        markdown = render(report, baseline)
        if args.output:
            args.output.write_text(markdown)
        else:
            print(markdown, end='')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
