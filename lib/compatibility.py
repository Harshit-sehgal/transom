"""Local evidence for an exact application, installer and runtime. Reports never change launch settings."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import time


PROFILES = json.loads(Path(__file__).with_name('profiles.json').read_text())


# Keep the interactive checks distinct from the headless Wayland startup probe.
NATIVE_WORKFLOWS = {
    'notepadpp': 'native_edit_reopen',
    'sumatrapdf': 'native_pdf_render',
    'winmerge': 'native_compare',
    'vlc': 'native_playback',
    'libreoffice': 'native_writer',
    'notepad4': 'native_edit',
    'bowpad': 'native_edit',
    'litexl': 'native_edit',
    'gvim': 'native_edit',
    'autohotkey': 'native_dialog',
    'libresprite': 'native_image',
    'nomacs': 'native_image',
    'windirstat': 'native_scan',
    'sqlitebrowser': 'native_database',
    'qalculate-qt': 'native_calculation',
    'peazip': 'native_dialog',
    'grepwin': 'native_dialog',
    'keepassxc': 'native_dialog',
    'notepad3': 'native_edit',
    'textadept': 'native_edit',
    'keepass': 'native_database',
    'putty': 'native_dialog',
    'caesium': 'native_dialog',
    'melonds': 'native_dialog',
    '7zip': 'native_folder',
    'doublecmd': 'native_folder',
}


# Three fixtures require special CLI arguments for playback, report generation
# or unlocking the sample database. GIO dispatches files and blank launches.
DESKTOP_WORKFLOWS = tuple(name for name in NATIVE_WORKFLOWS if name not in ('vlc', 'winmerge', 'keepass'))


def workflow_steps(profile, native_app=None, *, automatic=False):
    if automatic and native_app not in DESKTOP_WORKFLOWS:
        raise ValueError('unsupported automatic desktop workflow')
    if native_app is not None and (native_app not in NATIVE_WORKFLOWS or PROFILES[native_app] != profile):
        raise ValueError('unsupported Wayland workflow')
    if 'tool' in profile:
        return ['setup', 'doctor', 'install', 'command', 'remove']
    native_steps = [NATIVE_WORKFLOWS[native_app]] if native_app else []
    if automatic:
        native_steps.insert(0, 'desktop_launch')
    return ['setup', 'doctor', 'install', 'first', 'reopen', 'stop', 'wayland', *native_steps, *profile['steps'], 'remove']


def evidence(name, row, profile, desktop):
    automatic = desktop[-1].endswith('-desktop')
    interactive = automatic or desktop[-1].endswith('-interactive')
    expected = workflow_steps(profile, name if interactive else None, automatic=automatic)
    checks = row.get('checks')
    if (not isinstance(checks, dict) or set(checks) != set(expected) or
            any(s not in ('passed', 'failed', 'blocked', 'untested') for s in checks.values()) or
            sorted(row['passed']) != sorted(k for k, v in checks.items() if v == 'passed')):
        raise ValueError('invalid workflow checks')
    required = checks.copy()
    if 'wayland' in required and desktop == ['xvfb'] and required.pop('wayland') != 'untested':
        raise ValueError('unexpected Wayland result')
    if (row['ok'] != all(v == 'passed' for v in required.values()) or
            not row['ok'] and not any(v in ('failed', 'blocked') for v in required.values())):
        raise ValueError('inconsistent test outcome')
    metrics = {}
    for key in ('first_ms', 'reopen_ms', 'join_ms', 'page_ready_ms', 'compare_ms', 'frame_ms',
                'database_ms', 'writer_ms', 'wayland_ms', 'desktop_launch_ms', 'command_ms', 'first_command_ms',
                'install_ms', 'reopen_stop_ms', 'reopen_rss_kib', 'first_stop_ms', 'first_rss_kib'):
        if key in row:
            value = row[key]
            if type(value) not in (int, float) or not 0 <= value < 10**10:
                raise ValueError('invalid timing')
            metrics[key] = value
    return checks, metrics


def rows(report):
    if (not isinstance(report, dict) or type(report.get('schema')) is not int or report['schema'] not in (1, 2, 3) or
            not isinstance(report.get('build'), str) or not re.fullmatch('[0-9a-f]{64}', report['build']) or
            type(report.get('timestamp')) is not int or not 0 < report['timestamp'] < 10**10 or
            not isinstance(report.get('apps'), dict) or not report['apps']):
        raise ValueError('invalid compatibility report')
    desktop = ['unknown']
    if report['schema'] == 3 or report['schema'] == 2 and 'desktop' in report:
        desktop = report.get('desktop')
        if desktop not in (['xvfb'], ['xvfb', 'weston'], ['xvfb', 'weston-interactive'],
                            ['xvfb', 'weston-desktop'], ['xvfb', 'mutter-desktop'], ['xvfb', 'kwin-desktop'],
                            ['xvfb', 'kwin-interactive'], ['xvfb', 'mutter-interactive'], ['xvfb', 'mutter'], ['xvfb', 'kwin']):
            raise ValueError('invalid lab desktop')
    if desktop[-1].endswith(('-interactive', '-desktop')) and report['schema'] != 3:
        raise ValueError('interactive Wayland results require workflow checks')
    for name, row in report['apps'].items():
        profile = PROFILES.get(name)
        if (not profile or not isinstance(row, dict) or
                any(row.get(k) != profile[k] for k in ('id', 'version', 'sha256')) or
                type(row.get('ok')) is not bool or not isinstance(row.get('passed'), list) or
                not all(isinstance(s, str) and re.fullmatch('[a-z_]+', s) for s in row['passed'])):
            raise ValueError('unknown profile or malformed test result')
        checks, metrics = evidence(name, row, profile, desktop) if report['schema'] == 3 else ({}, {})
        yield (profile['id'], profile['version'], profile['sha256'], report['build'], report['timestamp'],
               row['ok'], ', '.join(row['passed']), '+'.join(desktop), json.dumps(checks), json.dumps(metrics))


def describe(result):
    app, version, build, ts, ok, steps, desktop, checks, metrics = result
    checks = json.loads(checks)
    detail = [f'{k}={v}' for k, v in checks.items() if v != 'passed']
    detail.extend(f'{k}={v}' for k, v in json.loads(metrics).items())
    status = 'passed' if ok else 'blocked' if 'blocked' in checks.values() else 'failed'
    return (f'{app} {version}  {time.strftime("%Y-%m-%d", time.gmtime(ts))}  {build}  '
            f'{desktop}  {status}  [{steps}] ' + ' '.join(detail)).rstrip()


def command(base, args):
    if len(args) == 2 and args[0] == 'import':
        values = list(rows(json.loads(Path(args[1]).read_text())))
    elif len(args) == 1:
        values = []
    else:
        raise ValueError('compatibility APP | compatibility import REPORT.json')
    base.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(base / 'compatibility.db')) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS results_v3 (
            id TEXT, version TEXT, installer TEXT, build TEXT, tested INTEGER, ok INTEGER, steps TEXT,
            desktop TEXT, checks TEXT, metrics TEXT,
            PRIMARY KEY (id, version, installer, build, tested, desktop))''')
        # Keep legacy data readable by earlier launchers as well.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='results'").fetchone():
            db.execute("""INSERT OR IGNORE INTO results_v3
                          SELECT id,version,installer,build,tested,ok,steps,'unknown','{}','{}' FROM results""")
        if values:
            db.executemany('INSERT OR REPLACE INTO results_v3 VALUES (?,?,?,?,?,?,?,?,?,?)', values)
            return [f'Imported {len(values)} result(s)']
        query = args[0].lower()
        ident = PROFILES.get(query, {}).get('id', query)
        found = db.execute('SELECT id,version,build,tested,ok,steps,desktop,checks,metrics FROM results_v3 '
                           'WHERE id=? COLLATE NOCASE ORDER BY tested DESC', (ident,))
        return [describe(row) for row in found] or ['No local test results']
