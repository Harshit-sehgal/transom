"""Check the extracted package's core evidence before retaining a preview."""
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'duplicate JSON key')
    return obj


def check_migration(report):
    build, switch_build = report['build'], report['switch_build']
    migration = report['apps']['putty'].get('migration')
    require(isinstance(migration, dict), 'missing PuTTY migration evidence')
    states = (
        ('before', 'default', build, None, None, 'prefix_sha256'),
        ('switched', 'candidate', switch_build, 'default', build, 'snapshot_sha256'),
        ('restored', 'default', build, 'candidate', switch_build, 'prefix_sha256'),
    )
    digests = []
    for phase, selected, current, previous, prior, digest_key in states:
        state = migration.get(phase)
        require(isinstance(state, dict) and
                state == dict(runtime_selection=selected, build=current, runtime_previous=previous,
                              previous_build=prior, **{digest_key: state.get(digest_key)}),
                f'wrong PuTTY migration runtime evidence for {phase}')
        digest = state.get(digest_key)
        require(isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest),
                f'invalid PuTTY prefix digest for {phase}')
        digests.append(digest)
    require(len(set(digests)) == 1, 'PuTTY rollback evidence does not match the original prefix')


def check(folder, runtime):
    def read(name):
        return json.loads((folder / (name + '.json')).read_text(), object_pairs_hook=unique)

    build = lab.runtimes.validate(runtime)
    suite = lab.suite_id()
    core = set(lab.profiles())
    expected = {
        'compatibility': (['xvfb'], core),
        'weston': (['xvfb', 'weston'], core),
        'native': (['xvfb', 'weston-interactive'], {'notepadpp', 'sumatrapdf'}),
        'automatic': (['xvfb', 'weston-desktop'], {'notepadpp', 'notepad4', 'sumatrapdf'}),
    }
    counts = {}
    for name, (desktop, required) in expected.items():
        report = read(name)
        require(report.get('schema') == 3 and report.get('desktop') == desktop and
                report.get('suite') == suite and report.get('build') == report.get('switch_build') == build,
                name + ': wrong suite, runtime or desktop')
        rows = list(lab.rows(report))
        require(required <= report['apps'].keys() and all(row[5] for row in rows), name + ': missing or failed app')
        if 'putty' in report['apps']:
            check_migration(report)
        counts[name] = len(rows)
        if name == 'compatibility':
            old = read('stable')
            list(lab.rows(old))
            require(old.get('schema') == 3 and old.get('suite') == suite and old.get('desktop') == desktop
                    and old.get('switch_build') == build and old['build'] == report.get('baseline') != build
                    and core <= old['apps'].keys() and all(row['ok'] for row in old['apps'].values()),
                    'missing stable migration or rollback')
            check_migration(old)
            comparison = lab.compare(old, report)
            require(not any(d['regression'] or d.get('timing') for d in comparison.values()),
                    'regression or unmatched timing context')

    keyboard = read('input')
    layouts = {'us': ('y[', 'Y'), 'de': ('zü', 'Z')}
    required = {(display, layout) for display in ('x11', 'wayland') for layout in layouts}
    require(keyboard['build'] == build and len(keyboard['results']) == len(required), 'wrong input suite')
    for case in keyboard['results']:
        key = case['backend'], case['layout']
        require(key in required and case['status'] == 'passed', 'missing or repeated input case')
        required.remove(key)
        first, second = layouts[key[1]]
        expected = {
            'focus_first': ('A', '', ''),
            'layout_text': ('A', first, ''),
            'focus_second': ('B', first, ''),
            'shifted_text': ('B', first, second),
            'focus_return': ('A', first, second),
            'resumed_text': ('A', first + 'a', second),
            'composed_text': ('A', first + ('aé' if key[1] == 'us' else 'a@€é'), second),
        }
        if key == ('x11', 'de'):
            expected['queued_text'] = ('A', first + 'a@€é@e€', second)
        require(case['passed'] == ['compile', 'windows', *expected, 'close'] and
                case.get('observed') == {step: dict(focus=w, first=a, second=b)
                                         for step, (w, a, b) in expected.items()}, 'incorrect keyboard or focus evidence')
        if key[0] == 'wayland':
            codes = ['15c+', '15c-', '028+', '028-'] if key[1] == 'us' else ['00d+', '00d-']
            codes.extend(['012+', '012-'])
            require(case.get('compose_scans') == dict(key=codes, raw=codes), 'incorrect Compose scancodes')

    frameworks = read('framework')
    required = {(app, display) for app in ('win32', 'winforms', 'wpf') for display in ('x11', 'wayland')}
    require(frameworks['build'] == build and len(frameworks['results']) == len(required), 'wrong framework suite')
    for result in frameworks['results']:
        key = result['framework'], result['backend']
        steps = ['compile', 'window', 'paint']
        if key[0] == 'wpf':
            steps.append('keyboard_focus')
        require(key in required and result['status'] == 'passed' and
                result['passed'] == steps + ['edit_repaint', 'close'], 'incomplete framework check')
        required.remove(key)
    return dict(build=build, suite=suite, passed=counts, framework_cases=len(frameworks['results']),
                keyboard_cases=len(keyboard['results']), physical_desktop='untested')


if __name__ == '__main__':
    print(json.dumps(check(Path(sys.argv[1]), Path(sys.argv[2]).resolve()), indent=2))
