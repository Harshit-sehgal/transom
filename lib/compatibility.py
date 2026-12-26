"""Local evidence for an exact application, installer and runtime. Reports never change launch settings."""
import json
from pathlib import Path
import re
import sqlite3
import time


PROFILES = json.loads(Path(__file__).with_name('profiles.json').read_text())


def rows(report):
    if (not isinstance(report, dict) or report.get('schema') not in (1, 2) or
            not re.fullmatch('[0-9a-f]{64}', str(report.get('build'))) or
            type(report.get('timestamp')) is not int or not 0 < report['timestamp'] < 10**10 or
            not isinstance(report.get('apps'), dict) or not report['apps']):
        raise ValueError('invalid compatibility report')
    for name, row in report['apps'].items():
        profile = PROFILES.get(name)
        if (not profile or not isinstance(row, dict) or
                any(row.get(k) != profile[k] for k in ('id', 'version', 'sha256')) or
                type(row.get('ok')) is not bool or not isinstance(row.get('passed'), list) or
                not all(isinstance(s, str) and re.fullmatch('[a-z_]+', s) for s in row['passed'])):
            raise ValueError('unknown profile or malformed test result')
        yield (profile['id'], profile['version'], profile['sha256'], report['build'], report['timestamp'],
               row['ok'], ', '.join(row['passed']))


def command(base, args):
    if len(args) == 2 and args[0] == 'import':
        values = list(rows(json.loads(Path(args[1]).read_text())))
    elif len(args) == 1:
        values = []
    else:
        raise ValueError('compatibility APP | compatibility import REPORT.json')
    base.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(base / 'compatibility.db') as db:
        db.execute('''CREATE TABLE IF NOT EXISTS results (
            id TEXT, version TEXT, installer TEXT, build TEXT, tested INTEGER, ok INTEGER, steps TEXT,
            PRIMARY KEY (id, version, installer, build, tested))''')
        if values:
            db.executemany('INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?)', values)
            return [f'Imported {len(values)} result(s)']
        query = args[0].lower()
        ident = PROFILES.get(query, {}).get('id', query)
        found = db.execute('SELECT id,version,build,tested,ok,steps FROM results WHERE id=? COLLATE NOCASE '
                           'ORDER BY tested DESC', (ident,))
        return [f'{app} {version}  {time.strftime("%Y-%m-%d", time.gmtime(ts))}  {build}  '
                f'{"passed" if ok else "failed"}  [{steps}]'
                for app, version, build, ts, ok, steps in found] or ['No local test results']
