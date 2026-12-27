"""Check the extracted package's core evidence before retaining a preview."""
import json
from pathlib import Path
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
        counts[name] = len(rows)
        if name == 'compatibility':
            old = read('stable')
            list(lab.rows(old))
            require(old.get('schema') == 3 and old.get('suite') == suite and old.get('desktop') == desktop
                    and old.get('switch_build') == build and old['build'] == report.get('baseline') != build
                    and core <= old['apps'].keys() and all(row['ok'] for row in old['apps'].values()),
                    'missing stable migration or rollback')
            comparison = lab.compare(old, report)
            require(not any(d['regression'] or d.get('timing') for d in comparison.values()),
                    'regression or unmatched timing context')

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
                physical_desktop='untested')


if __name__ == '__main__':
    print(json.dumps(check(Path(sys.argv[1]), Path(sys.argv[2]).resolve()), indent=2))
