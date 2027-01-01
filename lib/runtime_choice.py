"""Rank installed, locally tested builds for a user-requested runtime switch."""
from contextlib import closing
import os
import sqlite3

import app_profiles
import desktop
import runtimes


def environment(conf, run):
    mode = conf.get('desktop', {}).get('display', 'auto')
    if conf.get('x11') == 'isolated' or mode == 'x11':
        return 'xvfb'
    if mode != 'wayland' and not desktop.wayland_socket(run):
        return 'xvfb'
    names = os.environ.get('XDG_CURRENT_DESKTOP', '').lower().split(':')
    if 'gnome' in names:
        return 'mutter'
    if 'kde' in names:
        return 'kwin'
    if 'weston' in names:
        return 'weston'
    return 'unknown'


def recommend(base, default, conf, run):
    current = conf.get('runtime_selection', 'default')
    target = environment(conf, run)
    result = dict(current=current, desktop=target, recommended=None)
    if 'runtime_pending' in conf or conf.get('installing') or not conf.get('entries'):
        return dict(result, reason='finish installation or runtime recovery first')
    key = app_profiles._match(conf)
    if not key or conf.get('profile', 'auto') != 'auto':
        return dict(result, reason='no enabled reviewed installer match')
    if target == 'unknown':
        return dict(result, reason='no matching desktop test environment')
    db = base / 'compatibility.db'
    if not db.is_file():
        return dict(result, reason='no local compatibility reports')
    modes = ['xvfb'] if target == 'xvfb' else ['xvfb+' + target + kind for kind in ('-desktop', '-interactive')]
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=.2)) as conn:
            rows = conn.execute("""SELECT build, desktop, tested, ok FROM results_v3
                WHERE id=? AND version=? AND installer=? AND checks!='{}'
                ORDER BY tested DESC, ok ASC, desktop ASC""", key)
            latest = {}
            for build, mode, tested, ok in rows:
                if mode in modes:
                    # A newer failure on either workflow supersedes an older success.
                    latest.setdefault(build, (ok, tested, mode))
    except (OSError, sqlite3.Error):
        return dict(result, reason='compatibility reports unavailable')
    if not latest:
        return dict(result, reason='no matching workflow results')
    candidates = []
    for name in ['default', *sorted(p.name for p in (base / 'runtimes').glob('*') if p.name != 'default')]:
        try:
            root = runtimes.resolve(base, default, {'runtime_selection': name})
            stamp = runtimes.metadata(root).get('build_id')
            if stamp and stamp not in latest:
                continue
            build = runtimes.validate(root)
        except (OSError, ValueError, IndexError):
            continue
        if build not in latest:
            continue
        ok, tested, mode = latest[build]
        if ok != 1 or type(tested) is not int:
            continue
        candidates.append((name != current, modes.index(mode), -tested, name, build))
    if not candidates:
        return dict(result, reason='no passing result for an installed build on this desktop')
    changed, rank, date, name, build = min(candidates)
    return dict(result, recommended=name, build=build, workflow=modes[rank], tested=-date,
                reason='matching local workflow passed' if changed else 'current build already passed')
