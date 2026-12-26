"""Host session discovery and per-app desktop policy. No desktop libraries needed at import time."""
import os
from pathlib import Path
import shutil
import subprocess

OPTIONS = {}
DEFAULTS = dict(network=True, downloads='rw', notifications=True, camera=False, microphone=False, printers=False)
FOLDERS = dict(DESKTOP='Desktop', DOCUMENTS='Documents', PICTURES='Pictures', MUSIC='Music', VIDEOS='Videos')
# Only a user can opt an entry into these associations. Never make it the default.
MIME = {'text/plain', 'text/markdown', 'text/x-python', 'application/json', 'application/pdf',
        'application/zip', 'application/x-7z-compressed', 'application/x-tar', 'application/gzip',
        'application/x-krita', 'image/png', 'image/jpeg', 'image/webp', 'image/gif',
        'audio/mpeg', 'audio/ogg', 'video/mp4', 'video/webm', 'video/x-matroska'}


def configure(conf, args):
    if args == ['reset']:
        conf.pop('desktop', None)
    elif args[0] in ('associate', 'dissociate') and len(args) >= 2:
        if not set(args[1:]) <= MIME:
            raise ValueError('unsupported MIME type. Available: ' + ', '.join(sorted(MIME)))
        settings = conf.setdefault('desktop', {})
        types = set(settings.get('mime', []))
        settings['mime'] = sorted(types.union(args[1:]) if args[0] == 'associate' else types.difference(args[1:]))
    else:
        raise ValueError('desktop show APP | reset APP | associate APP MIME... | dissociate APP MIME...')


def permissions(conf):
    return {**{k: conf.get(k, v) for k, v in DEFAULTS.items()}, 'share': conf.get('share', [])}


def permit(conf, args, unsafe):
    if args == ['reset']:
        for k in DEFAULTS:
            conf.pop(k, None)
        conf['share'] = []
    elif len(args) == 2 and args[0] in ('allow', 'deny', 'read-only') and args[1] in DEFAULTS:
        action, key = args
        if key == 'downloads':
            conf[key] = {'allow': 'rw', 'read-only': 'ro', 'deny': False}[action]
        elif action != 'read-only':
            conf[key] = action == 'allow'
        else:
            raise ValueError('read-only applies to downloads')
    elif len(args) == 2 and args[0] in ('grant', 'revoke'):
        path = Path(args[1]).expanduser().resolve()
        folders = [d for d in conf.get('share', []) if Path(d).expanduser().resolve() != path]
        if args[0] == 'grant':
            if not path.is_dir() or any(ord(c) < 32 for c in str(path)):
                raise ValueError('choose an existing directory')
            if why := unsafe(path):
                raise ValueError(why)
            folders.append(str(path))
        conf['share'] = folders
    else:
        raise ValueError('permissions show APP | allow/deny APP RESOURCE | read-only APP downloads | grant/revoke APP DIR | reset APP')


def known_folders(conf, unsafe):
    shared = {Path(d).expanduser().resolve() for d in conf.get('share', [])}
    if not shared:
        return
    for key, folder in FOLDERS.items():
        path = Path.home() / folder
        if shutil.which('xdg-user-dir'):
            value = subprocess.run(['xdg-user-dir', key], capture_output=True, text=True).stdout.strip()
            if value:
                path = Path(value)
        path = path.resolve()
        if path in shared and path.is_dir() and not unsafe(path):
            yield folder, path


def startup_dir():
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'autostart'


def managed(path):
    return (not path.is_symlink() and path.is_file() and path.stat().st_size < 16384 and
            'X-Transom-Managed=true' in path.read_text(errors='replace').splitlines())


def startup(app, entry, command, enable):
    path = startup_dir() / f'transom-{app.name}.desktop'
    if (path.exists() or path.is_symlink()) and not managed(path):
        if enable:
            raise ValueError(f'unmanaged startup file already exists: {path}')
        return
    if not enable:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    with temp.open('x') as f:
        f.write(f'[Desktop Entry]\nType=Application\nName={entry}\nX-Transom-Managed=true\nExec={command}\nTerminal=false\n')
    temp.replace(path)
