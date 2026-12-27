"""Per-entry desktop selection and one-shot activation for interactive app launches."""
import hashlib
import json
import os
import re
import shlex
import tempfile
from pathlib import Path

import app_profiles
import desktop
import runtimes


def history_key(app, conf, root):
    # Session sockets change on every login. Keep the desktop family, not its
    # session address or any user-supplied file names or activation tokens.
    try:
        prefix = app.prefix.stat()
        entry = getattr(app, 'entry', None) or next(iter(conf['entries']))
        data = [prefix.st_dev, prefix.st_ino, runtimes.identity(root), conf.get('winget', conf.get('portable_source')),
                entry, conf['entries'][entry], os.getenv('XDG_CURRENT_DESKTOP', ''),
                os.getenv('XDG_SESSION_TYPE', '')]
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    except (OSError, StopIteration, KeyError, TypeError):
        return None


def _history(app):
    try:
        with (app.dir / 'display-history.json').open('rb') as src:
            records = json.loads(src.read(8192))
        if isinstance(records, dict):
            return {k: v for k, v in records.items() if re.fullmatch('[0-9a-f]{64}', k)
                    and v in ('x11', 'wayland', 'failed')}
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def previous(app, key):
    return _history(app).get(key) if key else None


def finished(app, key, display, rc):
    if not key:
        return
    # Never replay the launch. Quarantine a failed Wayland choice for the
    # next automatic start until the user tries Wayland successfully again.
    records = _history(app)
    if display != 'wayland' and (rc or records.get(key) == 'failed'):
        return
    try:
        with tempfile.NamedTemporaryFile(dir=app.dir, delete=False) as out:
            records.pop(key, None)
            records[key] = 'failed' if rc else display
            out.write(json.dumps(dict(list(records.items())[-32:])).encode())
        Path(out.name).replace(app.dir / 'display-history.json')
    except OSError:
        pass  # a cache write cannot turn a successful run into a failure


def select(app, conf, root, run, override=None, caps=None):
    mode = override or conf.get('desktop', {}).get('display', 'auto')
    if mode != 'auto' or conf.get('x11') == 'isolated':
        return desktop.backend(conf, root, run, mode), 'explicit'
    reviewed = app_profiles.defaults(conf).get('display')
    last = previous(app, history_key(app, conf, root))
    if last == 'failed':
        return 'x11', 'previous Wayland launch failed'
    if reviewed != 'wayland' and last != 'wayland':
        return 'x11', 'previous session' if last == 'x11' else 'compatibility default'
    features = desktop.features(runtimes.metadata(root))
    if not (features['wayland'] and features['graphics'] and features['window_identity']):
        return 'x11', 'incomplete Wayland runtime'
    if not desktop.wayland_socket(run) or 'wayland' not in desktop.drivers(root):
        return 'x11', 'Wayland compositor or driver unavailable'
    missing = desktop.wayland_missing(root) if caps is None else caps.get('wayland_missing')
    if missing:
        return 'x11', 'missing Wayland libraries'
    protocols = desktop.wayland_protocols(run) if caps is None else caps.get('wayland_protocols', {})
    if not {'wl_compositor', 'wl_shm', 'xdg_wm_base'} <= protocols.keys():
        return 'x11', 'Wayland desktop protocols unavailable'
    return 'wayland', 'reviewed profile' if reviewed == 'wayland' else 'previous session'


def picker(conf, features):
    mode = conf.get('desktop', {}).get('file_picker', 'auto')
    if mode == 'native':
        return True
    return (mode == 'auto' and app_profiles.defaults(conf).get('file_picker') == 'native'
            and features.get('native_picker') and features.get('picker_parent')
            and features.get('picker_multi') and desktop.gio_available())


def activation(backend, features, ident, settings):
    """Export inside one launch command, never into the long-lived FIFO listener."""
    values = {}
    if features.get('window_identity') and (backend == 'wayland' or settings.get('window_identity') == 'on'):
        values['TRANSOM_APP_ID'] = ident
    name = 'XDG_ACTIVATION_TOKEN' if backend == 'wayland' else 'DESKTOP_STARTUP_ID'
    token = os.environ.get(name, '')
    if (backend == 'x11' or features.get('activation')) and re.fullmatch(r'[!-~]{1,1024}', token):
        values[name] = token
    return ('export ' + ' '.join(f'{key}={shlex.quote(value)}' for key, value in values.items()) + '; ') if values else ''
