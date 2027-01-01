"""Reviewed defaults for known installers. No downloaded rules or executable actions."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat


def _load(path, sizes=None):
    rows = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(rows, list):
        raise ValueError('expected a list of profiles')
    profiles = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) - {'size'} != {'id', 'version', 'sha256', 'desktop'}:
            raise ValueError('invalid profile fields')
        key = row['id'], row['version'], row['sha256']
        if not (all(isinstance(v, str) and v.strip() for v in key) and re.fullmatch('[0-9a-f]{64}', key[2])):
            raise ValueError('invalid installer identity')
        # Extend this allowlist only together with evidence for the new setting.
        if row['desktop'] not in ({'file_picker': 'wine'}, {'display': 'wayland'},
                                   {'display': 'wayland', 'file_picker': 'wine'},
                                   {'display': 'wayland', 'file_picker': 'native'}) or key in profiles:
            raise ValueError('unreviewed profile setting or duplicate identity')
        if 'size' in row:
            if type(row['size']) is not int or row['size'] <= 0:
                raise ValueError('invalid installer size')
            if sizes is not None:
                sizes.add(row['size'])
        profiles[key] = row['desktop']
    return profiles


_SIZES = set()
try:
    _PROFILES = _load(Path(__file__).with_name('app_profiles.json'), _SIZES)
except (ValueError, OSError):
    _PROFILES = None  # A damaged optional catalogue must not prevent launching apps.


def reviewed_archive(archive):
    # Recognize reviewed portable ZIPs without enrolling them in catalogue updates.
    if not _PROFILES:
        return None
    # Size is only a cheap exclusion test. A match always requires the exact digest.
    if archive.seek(0, os.SEEK_END) not in _SIZES:
        return None
    archive.seek(0)
    return reviewed_digest(hashlib.file_digest(archive, 'sha256').hexdigest())


def reviewed_file(path):
    try:
        if path.stat().st_size in _SIZES:
            with path.open('rb') as src:
                return reviewed_archive(src)
    except OSError:
        return None


def reviewed_digest(digest):
    for ident, version, sha in _PROFILES or ():
        if digest == sha:
            return dict(id=ident, version=version, sha256=sha)
    return None


def _match(conf):
    src = conf.get('winget', conf.get('portable_source'))
    if not isinstance(src, dict):
        return None
    key = tuple(src.get(k) for k in ('id', 'version', 'sha256'))
    if all(isinstance(v, str) for v in key) and _PROFILES and key in _PROFILES:
        return key


def link_catalogue(conf, source):
    """Carry a reviewed local hash through the first independent WinGet match."""
    key = _match(conf)
    if ('winget' not in conf and key and 'sha256' not in source and
            key[:2] == (source.get('id'), source.get('version'))):
        return dict(source, sha256=key[2])
    return source


def defaults(conf):
    """Re-evaluate on every launch. The launcher overlays explicit desktop preferences."""
    key = _match(conf)
    if key and conf.get('profile', 'auto') == 'auto':
        return _PROFILES[key].copy()
    return {}


def _report(conf):
    key = _match(conf)
    preferences = conf.get('desktop', {})
    return {
        'catalogue': 'available' if _PROFILES is not None else 'unavailable',
        'enabled': conf.get('profile', 'auto') == 'auto',
        'match': dict(zip(('id', 'version', 'sha256'), key)) if key else None,
        'defaults': _PROFILES[key] if key else {},
        'overridden': sorted(k for k in defaults(conf) if isinstance(preferences, dict) and k in preferences),
    }


def _busy(path, directory=False, *, probe=fcntl.LOCK_EX):
    # Unlike lock_app this never signals the sandbox or creates a lock file.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_DIRECTORY if directory else 0))
    except FileNotFoundError:
        return directory
    try:
        fcntl.flock(fd, probe | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def theme_watched(app):
    # The settings listener holds an exclusive lock. Two simultaneous
    # document launches must not mistake each other's probes for it.
    try:
        return _busy(app.inside / 'appearance', probe=fcntl.LOCK_SH)
    except OSError:
        return False


def session_busy(app):
    return _busy(app.inside / 'lock')


def prefix_ok(T, directory):
    for name, flags in (('system.reg', os.O_RDONLY), ('drive_c', os.O_DIRECTORY)):
        try:
            fd = T.open_under(directory, directory / 'prefix' / name, flags)
        except OSError:
            return False
        try:
            info = os.fstat(fd)
            if name == 'system.reg' and not (stat.S_ISREG(info.st_mode) and info.st_size):
                return False
        finally:
            os.close(fd)
    return True


def _entry_ok(T, app, entry):
    if entry.get('package_exe'):
        path = app.data / 'stage/app' / entry['package_exe']
    elif entry.get('exe'):
        path = app.unix(entry['exe'])
    else:
        link = re.search(r'[A-Za-z]:\\.*\.lnk', entry.get('line') or '', re.I)
        if not link:
            return False
        path = app.unix(link[0])
    fd = T.open_under(app.dir, path)
    try:
        return stat.S_ISREG(os.fstat(fd).st_mode)
    finally:
        os.close(fd)


def _menu_paths(T, app, conf):
    # Preflight every entry before write_menu removes the old launchers.
    entries = conf.get('entries')
    if not isinstance(entries, dict) or not entries:
        return None
    paths = set()
    for ident, entry in entries.items():
        if not isinstance(entry, dict) or not isinstance(entry.get('title'), str):
            return None
        if any(k in entry and not isinstance(entry[k], str) for k in ('package_exe', 'exe', 'line')):
            return None
        if any(entry.get(k) is not None and not isinstance(entry[k], str) for k in ('icon', 'window_class')):
            return None
        icon = app.dir / f'icon-{T.slug(ident)}.png'
        if icon.is_symlink() or (icon.exists() and not icon.is_file()):
            return None
        schemes = entry.get('schemes', [])
        if not isinstance(schemes, list) or not all(isinstance(s, str) for s in schemes):
            return None
        try:
            T.quote_exec([T.LAUNCHER, 'run', app.name, ident, '--'])
            if not _entry_ok(T, app, entry):
                return None
        except (OSError, ValueError):
            return None
        paths.add(T.MENU / f'transom-{app.name}.{T.slug(ident)}.desktop')
    return paths if len(paths) == len(entries) else None


def inspect_app(T, app, conf, locked):
    issues = []
    if (not locked and _busy(app.dir, directory=True)) or session_busy(app):
        issues.append('app busy, close it and wait for updates')
    if 'runtime_pending' in conf:
        issues.append(f'interrupted runtime change, run transom runtime recover {app.name}')
    if conf.get('installing'):
        issues.append('installation incomplete')
    if 'pending' in T.update_state(app):
        issues.append('app update pending')
    preferences = conf.get('desktop', {})
    mime = preferences.get('mime', []) if isinstance(preferences, dict) else None
    if not isinstance(mime, list) or not all(isinstance(s, str) for s in mime):
        issues.append('invalid desktop settings')
    try:
        root = T.runtimes.resolve(T.BASE, T.RUNTIME, conf)
        if not all((root / 'bin' / name).is_file() and os.access(root / 'bin' / name, os.X_OK)
                   for name in ('wine', 'wineserver', 'wineboot')):
            issues.append('runtime incomplete')
    except (OSError, ValueError):
        issues.append('runtime unavailable')
    if not prefix_ok(T, app.dir):
        issues.append('prefix incomplete')
    paths = _menu_paths(T, app, conf)
    if not paths:
        issues.append('invalid launcher or missing program')
    missing = sum(p.is_symlink() or not p.is_file() for p in paths or ())
    return {**T.diagnostics.result(app, conf, issues), 'app': app.name, 'profile': _report(conf), 'issues': issues, 'missing_launchers': missing,
            'hints': hints(T, app, conf), 'tested_runtimes': tested_runtimes(T, conf), 'compatibility': local_ratings(T, conf),
            'suggestion': f'transom repair {app.name}' if missing and not issues else None}


def command(T, action, args):
    if action == 'profile':
        if len(args) != 2 or args[0] not in ('show', 'apply', 'disable'):
            T.die('usage: transom profile show|apply|disable APP')
        action, args = args[0], args[1:]
    elif action not in ('diagnose', 'repair') or len(args) != 1:
        T.die(f'usage: transom {action} APP')
    app, _ = T.get(args)
    try:
        if action == 'show':
            result = _report(app.conf)
        elif action == 'diagnose':
            result = inspect_app(T, app, app.conf, locked=False)
        else:
            with T.runtime_lock(app.dir, exclusive=True):
                conf = app.conf
                report = inspect_app(T, app, conf, locked=True)
                if report['issues']:
                    T.die(', '.join(report['issues']))
                if action == 'repair':
                    T.write_menu(app, conf)
                    paths = _menu_paths(T, app, conf)
                    if not paths or not all(p.is_file() for p in paths):
                        T.die('could not restore every desktop entry')
                    result = {'app': app.name, 'restored_launchers': len(conf['entries'])}
                else:
                    if action == 'apply' and not _match(conf):
                        T.die('no reviewed profile matches this installer ID, version and SHA-256')
                    mode = 'auto' if action == 'apply' else 'off'
                    if conf.get('profile') != mode:
                        conf['profile'] = mode
                        app.save(conf)
                    result = _report(conf)
    except OSError as exc:
        T.die(f'{action} failed: {exc.strerror}')
    print(json.dumps(result, indent=2, sort_keys=True))


def tested_runtimes(T, conf):
    """Only suggest installed builds with matching local evidence. Never switch automatically."""
    import sqlite3
    from contextlib import closing

    src = conf.get('winget', conf.get('portable_source'))
    db = T.BASE / 'compatibility.db'
    if not isinstance(src, dict) or not db.is_file():
        return []
    identity = tuple(src.get(k) for k in ('id', 'version', 'sha256'))
    if not all(isinstance(v, str) and v for v in identity):
        return []
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=.2)) as conn:
            rows = conn.execute('''SELECT build, desktop, tested, ok FROM results_v3
                WHERE id=? AND version=? AND installer=? AND checks!='{}'
                ORDER BY tested DESC, ok ASC''', identity).fetchall()
    except (OSError, sqlite3.Error):
        return []
    if not rows:
        return []
    builds = {}
    for path in [T.RUNTIME, *sorted((T.BASE / 'runtimes').glob('*'))]:
        try:
            key = T.runtimes.identity(path)
        except (ValueError, OSError):
            continue
        if re.fullmatch('[a-f0-9]{64}', key) and not path.name.startswith('.'):
            builds.setdefault(key, 'default' if path == T.RUNTIME else path.name)
    seen, results = set(), []
    for build, desktop, tested, ok in rows:
        if (build, desktop) in seen:
            continue
        seen.add((build, desktop))
        if ok and build in builds:
            results.append(dict(id=builds[build], build=build, desktop=desktop, tested=tested))
    return results


def hints(T, app, conf):
    """Classify known symptoms locally. Do not pass app-supplied log content to the manager."""
    try:
        fd = T.open_under(app.dir, app.dir / 'last-run.log')
        with os.fdopen(fd, 'rb') as log:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return []
            log.seek(max(0, os.fstat(log.fileno()).st_size - 65536))
            tail = log.read(65536).lower()
    except OSError:
        return []
    rules = [
        (b'nodrv_createwindow', 'No window driver loaded. Check the display session and transom doctor --desktop.'),
        (b'err:module:import_dll', 'A Windows library could not load. Check transom logs for its name and use the publisher’s installer.'),
        (b'no space left on device', 'Free disk space before retrying.'),
        (b'err:virtual:virtual_setup_exception', 'Memory allocation failed. Check available memory and the app architecture.'),
        (b'unhandled exception', 'The last run reported a crash. Review logs and compare tested runtimes before switching.'),
    ]
    from dependency_hints import hints as dependency_hints
    specific = dependency_hints(tail)
    return specific + [message for pattern, message in rules
                       if pattern in tail and not (specific and pattern == b'err:module:import_dll')]


def categories(conf):
    """Freedesktop menu categories only for reviewed builds, independent of the file name."""
    match = _match(conf)
    if not match or conf.get('profile', 'auto') != 'auto':
        return 'Utility;'
    return {
        'PuTTY.PuTTY': 'Network;RemoteAccess;',
        '7zip.7zip': 'Utility;Archiving;',
        'VideoLAN.VLC': 'AudioVideo;Player;',
        'SumatraPDF.SumatraPDF': 'Office;Viewer;',
        'TheDocumentFoundation.LibreOffice': 'Office;',
        'WinMerge.WinMerge': 'Development;',
        'LibreSprite.LibreSprite': 'Graphics;RasterGraphics;',
        'AutoHotkey.AutoHotkey': 'Utility;',
    }.get(match[0], 'Utility;TextEditor;' if match[0] in {
        'Notepad++.Notepad++', 'zufuliu.notepad4', 'StefansTools.BowPad', 'lite-xl.lite-xl', 'vim.vim'
    } else 'Utility;')


def local_ratings(T, conf):
    """Latest evidence for this package and installed runtime, kept separate by tested desktop."""
    import sqlite3
    from contextlib import closing
    src = conf.get('winget', conf.get('portable_source'))
    db = T.BASE / 'compatibility.db'
    if not isinstance(src, dict) or not db.is_file():
        return []
    identity = tuple(src.get(k) for k in ('id', 'version', 'sha256'))
    if not all(isinstance(v, str) and v for v in identity):
        return []
    try:
        build = T.runtimes.identity(T.runtimes.resolve(T.BASE, T.RUNTIME, conf))
        if not re.fullmatch('[a-f0-9]{64}', build):
            return []
        with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=.2)) as conn:
            rows = conn.execute('''SELECT desktop, tested, ok, checks FROM results_v3
                WHERE id=? AND version=? AND installer=? AND build=? AND checks!='{}'
                ORDER BY tested DESC, ok ASC''', (*identity, build)).fetchall()
    except (ValueError, OSError, sqlite3.Error):
        return []
    seen, results = set(), []
    for desktop, tested, ok, raw in rows:
        if desktop in seen or type(tested) is not int or not 0 < tested < 10**10:
            continue
        seen.add(desktop)
        if not isinstance(desktop, str) or not re.fullmatch(r'xvfb(?:\+(?:weston|mutter|kwin)(?:-desktop|-interactive)?)?', desktop):
            continue
        try:
            checks = json.loads(raw)
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(checks, dict) or not checks or not all(
                re.fullmatch('[a-z_]+', k) and v in ('passed', 'failed', 'blocked', 'untested')
                for k, v in checks.items()):
            continue
        if not ok:
            rating = 'Blocked' if 'blocked' in checks.values() else ('Partial' if checks.get('first') == 'passed' else 'Failed')
        elif checks.get('desktop_launch') == 'passed' and checks.get('wayland') == 'passed' and any(
                k.startswith('native_') and v == 'passed' for k, v in checks.items()):
            rating = 'Desktop workflow passed'
        elif checks.get('wayland') == 'passed' and desktop.endswith('-interactive'):
            rating = 'Native workflow passed'
        else:
            rating = 'Compatible'
        results.append(dict(desktop=desktop, rating=rating, tested=tested, checks=checks))
    return results
