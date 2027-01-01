"""Host session discovery and per-app desktop policy. No desktop libraries needed at import time."""
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import time
import subprocess

OPTIONS = {
    'tray': ('off', 'on'),
    'window_identity': ('off', 'on'),
    'display': ('auto', 'wayland', 'x11'),
    'file_picker': ('auto', 'native', 'wine'),
    'theme': ('system', 'light', 'dark', 'off'),
    'warm_start': ('off', 'on'),
    'wpf_rendering': ('system', 'software'),
    'scaling': ('system', '100', '125', '150', '175', '200'),
}
DEFAULTS = dict(network=True, downloads='rw', notifications=True, camera=False, microphone=False, printers=False, ask_documents=False)
FOLDERS = dict(DESKTOP='Desktop', DOCUMENTS='Documents', PICTURES='Pictures', MUSIC='Music', VIDEOS='Videos')
# Only a user can opt an entry into these associations. Never make it the default.
MIME = {'text/plain', 'text/markdown', 'text/x-python', 'application/json', 'application/pdf',
        'application/zip', 'application/x-7z-compressed', 'application/x-tar', 'application/gzip',
        'application/x-krita', 'image/png', 'image/jpeg', 'image/webp', 'image/gif',
        'audio/mpeg', 'audio/ogg', 'video/mp4', 'video/webm', 'video/x-matroska'}


def features(metadata):
    return {key: metadata.get('desktop_api') == '2' and metadata.get(key) == '1'
            for key in ('graphics', 'wayland', 'wayland_drag', 'x11_drag', 'monitor_dpi', 'window_identity', 'native_picker', 'picker_parent', 'picker_multi', 'custom_frame', 'appearance', 'activation', 'bitmap_clipboard', 'clipboard', 'desktop_tray')}


def wayland_socket(run):
    name = os.getenv('WAYLAND_DISPLAY')
    if not name:
        return None
    path = Path(name)
    if not path.is_absolute() and (path.name != name or name in ('.', '..')):
        return None
    path = run / path
    try:
        if path.is_socket() and path.stat().st_uid == os.getuid():
            return path
    except OSError:
        pass
    return None


def wayland_protocols(run):
    """Read registry globals on a private connection, without binding any device.

    Send wl_display.get_registry(new_id=2) and sync(new_id=3). Wayland headers
    are native-endian object id and (byte count << 16 | opcode). Bound both
    time and bytes so a stalled compositor cannot block an automatic launch.
    """
    path = wayland_socket(run)
    if not path:
        return {}
    names = {}
    deadline = time.monotonic() + 0.5
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(0.5)
            conn.connect(str(path))
            conn.sendall(struct.pack('=6I', 1, 12 << 16 | 1, 2, 1, 12 << 16, 3))
            data = b''
            total = 0
            while total < 256 * 1024 and time.monotonic() < deadline:
                conn.settimeout(max(0.001, deadline - time.monotonic()))
                chunk = conn.recv(8192)
                if not chunk:
                    break
                total += len(chunk)
                data += chunk
                while len(data) >= 8:
                    obj, word = struct.unpack_from('=II', data)
                    size, opcode = word >> 16, word & 0xffff
                    if size < 8 or size % 4:
                        return {}
                    if size > len(data):
                        break
                    msg, data = data[:size], data[size:]
                    if obj == 3 and opcode == 0 and size == 12:
                        return names
                    if obj == 2 and opcode == 0 and size >= 24:
                        length, = struct.unpack_from('=I', msg, 12)
                        if not 2 <= length <= size - 20 or msg[15 + length]:
                            return {}
                        name = msg[16:15 + length].decode('ascii')
                        version, = struct.unpack_from('=I', msg, size - 4)
                        names[name] = max(names.get(name, 0), version)
    except (OSError, ValueError):
        pass
    return {}


def drivers(root):
    return [d for d in ('x11', 'wayland') if (root / 'lib/wine/x86_64-unix' / ('wine' + d + '.so')).is_file()]


def backend(conf, root, run, override=None):
    mode = override or conf.get('desktop', {}).get('display', 'auto')
    if mode not in OPTIONS['display']:
        raise ValueError('display must be auto, wayland or x11')
    if conf.get('x11') == 'isolated':
        if mode == 'wayland':
            raise ValueError('native Wayland conflicts with isolated X11')
        return 'x11'
    if mode in ('auto', 'x11'):
        return 'x11'
    if wayland_socket(run) and 'wayland' in drivers(root):
        return 'wayland'
    if mode == 'wayland':
        raise ValueError('native Wayland needs a local compositor socket and a Wayland-capable runtime')
    return 'x11'


def gio_available():
    try:
        from gi.repository import Gio
        return hasattr(Gio, 'UnixFDList')
    except (ImportError, ValueError):
        return False


def introspect(name, path):
    if not os.getenv('DBUS_SESSION_BUS_ADDRESS') or not shutil.which('gdbus'):
        return ''
    try:
        return subprocess.run(['gdbus', 'introspect', '--session', '--dest', name, '--object-path', path],
                              capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''


def capabilities(root, run):
    portal = introspect('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop')
    docs = introspect('org.freedesktop.portal.Documents', '/org/freedesktop/portal/documents')
    x = re.fullmatch(r':(\d+)(?:\.\d+)?', os.getenv('DISPLAY', ''))
    return dict(desktop=os.getenv('XDG_CURRENT_DESKTOP') or 'unknown',
                session=os.getenv('XDG_SESSION_TYPE') or ('wayland' if wayland_socket(run) else 'x11' if x else 'headless'),
                x11=bool(x and Path('/tmp/.X11-unix/X' + x[1]).is_socket()),
                wayland=bool(wayland_socket(run)), wayland_protocols=wayland_protocols(run),
                drivers=drivers(root), wayland_missing=wayland_missing(root),
                dbus=(run / 'bus').is_socket() or bool(portal),
                portals=[k for k in ('FileChooser', 'OpenURI', 'Settings', 'Notification', 'Print', 'ScreenCast', 'Screenshot')
                         if 'org.freedesktop.portal.' + k in portal],
                documents='AddFull' in docs, pipewire=(run / 'pipewire-0').is_socket(),
                pulse=(run / 'pulse/native').is_socket(), cups=Path('/run/cups/cups.sock').is_socket(),
                cursor=os.getenv('XCURSOR_THEME', 'system'), cursor_size=os.getenv('XCURSOR_SIZE', 'system'),
                mime=bool(shutil.which('xdg-mime')), gpu=sorted(p.name for p in Path('/dev/dri').glob('render*')))


def configure(conf, args):
    if args == ['reset']:
        conf.pop('desktop', None)
    elif len(args) == 3 and args[0] == 'set':
        key, value = args[1].replace('-', '_'), args[2]
        if value not in OPTIONS.get(key, ()):
            raise ValueError('valid settings: ' + ', '.join(k + '=' + '|'.join(v) for k, v in OPTIONS.items()))
        if key == 'display' and value == 'wayland' and conf.get('x11') == 'isolated':
            raise ValueError('isolated X11 is enabled')
        conf.setdefault('desktop', {})[key] = value
    elif args[0] in ('associate', 'dissociate') and len(args) >= 2:
        if not set(args[1:]) <= MIME:
            raise ValueError('unsupported MIME type. Available: ' + ', '.join(sorted(MIME)))
        settings = conf.setdefault('desktop', {})
        types = set(settings.get('mime', []))
        settings['mime'] = sorted(types.union(args[1:]) if args[0] == 'associate' else types.difference(args[1:]))
    else:
        raise ValueError('desktop show APP | set APP KEY VALUE | reset APP | associate APP MIME... | dissociate APP MIME...')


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


def prepare(app, conf, line):
    """Set registry-only preferences before the first program of an idle session."""
    commands = []
    # Cache only after a clean exit. A pending value forces reapplication
    # after a crash. Prefix swaps invalidate the cache via the inode.
    prefix = app.prefix.stat()
    key = f'{prefix.st_dev}:{prefix.st_ino}:'
    conf['_applied'] = {}
    marker = app.dir / 'desktop-active'
    backend = conf['_backend']
    scale = conf.get('desktop', {}).get('scaling', 'system')
    if scale not in OPTIONS['scaling']:
        raise ValueError('unsupported desktop scaling')
    if ((backend == 'wayland' and not conf.get('_features', {}).get('graphics')) or marker.exists()) and (
            not marker.exists() or marker.read_text() != key + backend):
        # Older runtimes have no process-local graphics override. A marker makes a
        # subsequent X11 launch restore the registry even after a killed session.
        marker.write_text('pending')
        conf['_applied'][marker] = key + backend
        commands.append(r"wine reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d " + backend + " /f")
    # This flag affects every WPF program sharing the prefix. Never change
    # an untouched prefix. Re-enable acceleration when an override is cleared.
    wpf = conf.get('desktop', {}).get('wpf_rendering', 'system')
    if wpf not in OPTIONS['wpf_rendering']:
        raise ValueError('unsupported WPF rendering mode')
    marker = app.dir / 'desktop-wpf'
    if (wpf == 'software' or marker.exists()) and (
            not marker.exists() or marker.read_text() != key + wpf):
        marker.write_text('pending')
        conf['_applied'][marker] = key + wpf
        flag = '1' if wpf == 'software' else '0'
        commands.append(r"wine reg add 'HKCU\Software\Microsoft\Avalon.Graphics' /v DisableHWAcceleration /t REG_DWORD /d " + flag + " /f")
    scale_marker = app.dir / 'desktop-scaled'
    if (scale != 'system' or scale_marker.exists()) and (
            not scale_marker.exists() or scale_marker.read_text() != key + scale):
        scale_marker.write_text('pending')
        conf['_applied'][scale_marker] = key + scale
        dpi = 96 if scale == 'system' else round(int(scale) * 96 / 100)
        commands.append(r"wine reg add 'HKCU\Control Panel\Desktop' /v LogPixels /t REG_DWORD /d " + str(dpi) + ' /f')
    if commands:
        commands.append('wineserver -w')
    if not commands:
        return line
    return ' && '.join(commands) + ' || exit $?; ' + line


# Only suggest packages for libraries the selected driver actually needs.
WAYLAND_LIBRARIES = {
    'libwayland-client.so.0': ('libwayland-client0', 'libwayland-client', 'wayland'),
    'libwayland-egl.so.1': ('libwayland-egl1', 'libwayland-egl', 'wayland'),
    'libxkbcommon.so.0': ('libxkbcommon0', 'libxkbcommon', 'libxkbcommon'),
    'libxkbregistry.so.0': ('libxkbregistry0', 'libxkbregistry', 'libxkbcommon'),
}


def wayland_hint(missing):
    if not missing:
        return None
    for i, (tool, command) in enumerate((('apt', 'sudo apt install'), ('dnf', 'sudo dnf install'),
                                         ('pacman', 'sudo pacman -S'))):
        if shutil.which(tool):
            packages = sorted({WAYLAND_LIBRARIES[name][i] for name in missing if name in WAYLAND_LIBRARIES})
            if packages:
                return ' '.join([command, *packages])
    return 'see docs/PACKAGES.md'


def wayland_missing(root):
    """Probe system libraries in a clean child, without loading the runtime driver."""
    folder = root / 'lib/wine/x86_64-unix'
    try:
        driver = (folder / 'winewayland.so').read_bytes()
    except OSError:
        return []
    needed = [name for name in WAYLAND_LIBRARIES if name.encode() + b'\0' in driver and not (folder / name).is_file()]
    if not needed:
        return []
    # The sandbox does not inherit the launcher's LD_LIBRARY_PATH.
    code = """import ctypes, sys
for name in sys.argv[1:]:
    try:
        ctypes.CDLL(name)
    except OSError:
        print(name)
"""
    try:
        result = subprocess.run(['/usr/bin/python3', '-I', '-S', '-c', code, *needed], env={'PATH': '/usr/bin'},
                                capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [name for name in needed if name in result.stdout.splitlines()]


def warm_allowed(conf, work, extra_ro, extra_rw):
    # A work process or a portal session can hold a transient file grant.
    # Never keep a device or a one-off file alive after the app closes.
    return (not work and conf.get('desktop', {}).get('warm_start') == 'on'
            and not (extra_ro or extra_rw or conf.get('_documents') or conf.get('_remembered')
                     or conf.get('_picker') or conf.get('camera') or conf.get('microphone')))
