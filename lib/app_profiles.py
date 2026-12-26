"""Reviewed defaults for known installers. No downloaded rules or executable actions."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat


def _load(path):
    rows = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(rows, list):
        raise ValueError('expected a list of profiles')
    profiles = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'id', 'version', 'sha256', 'desktop'}:
            raise ValueError('invalid profile fields')
        key = row['id'], row['version'], row['sha256']
        if not (all(isinstance(v, str) and v.strip() for v in key) and re.fullmatch('[0-9a-f]{64}', key[2])):
            raise ValueError('invalid installer identity')
        # Extend this allowlist only together with evidence for the new setting.
        if row['desktop'] != {'file_picker': 'wine'} or key in profiles:
            raise ValueError('unreviewed profile setting or duplicate identity')
        profiles[key] = row['desktop']
    return profiles


try:
    _PROFILES = _load(Path(__file__).with_name('app_profiles.json'))
except (ValueError, OSError):
    _PROFILES = None  # A damaged optional catalogue must not prevent launching apps.


def _match(conf):
    src = conf.get('winget')
    if not isinstance(src, dict):
        return None
    key = tuple(src.get(k) for k in ('id', 'version', 'sha256'))
    if all(isinstance(v, str) for v in key) and _PROFILES and key in _PROFILES:
        return key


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


def _busy(path, directory=False):
    # Unlike lock_app this never signals the sandbox or creates a lock file.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_DIRECTORY if directory else 0))
    except FileNotFoundError:
        return directory
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def session_busy(app):
    return _busy(app.inside / 'lock')


def _prefix_ok(T, app):
    for name, flags in (('system.reg', os.O_RDONLY), ('drive_c', os.O_DIRECTORY)):
        try:
            fd = T.open_under(app.dir, app.prefix / name, flags)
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
    if not _prefix_ok(T, app):
        issues.append('prefix incomplete')
    paths = _menu_paths(T, app, conf)
    if not paths:
        issues.append('invalid launcher or missing program')
    missing = sum(p.is_symlink() or not p.is_file() for p in paths or ())
    return {'app': app.name, 'profile': _report(conf), 'issues': issues, 'missing_launchers': missing,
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
