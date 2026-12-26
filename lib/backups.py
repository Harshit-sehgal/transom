"""Private backups for one closed app. The source must be trusted like an installer."""
import ctypes
import errno
import gzip
import io
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import zlib

ROOTS = ('prefix', 'home', 'data')
HEADER = 'transom-backup.json'


def _check(conf, state):
    if (not isinstance(conf, dict) or not isinstance(conf.get('entries'), dict)
            or not conf['entries'] or conf.get('installing') or 'runtime_pending' in conf
            or not isinstance(state, dict) or 'pending' in state):
        raise ValueError('finish installation, updates or runtime recovery first')

    def strings(items):
        return isinstance(items, list) and all(isinstance(item, str) for item in items)

    desktop = conf.get('desktop', {})
    if not isinstance(desktop, dict) or not strings(desktop.get('mime', [])):
        raise ValueError('invalid desktop settings')
    for entry in conf['entries'].values():
        if (not isinstance(entry, dict) or not isinstance(entry.get('title'), str)
                or not strings(entry.get('schemes', []))
                or not any(entry.get(k) for k in ('exe', 'package_exe', 'line'))
                or any(k in entry and not isinstance(entry[k], str)
                       for k in ('exe', 'package_exe', 'line'))
                or any(entry.get(k) is not None and not isinstance(entry[k], str)
                       for k in ('icon', 'window_class'))):
            raise ValueError('invalid application launcher')


def _json(archive, name, obj):
    data = json.dumps(obj).encode()
    member = tarfile.TarInfo(name)
    member.size, member.mode = len(data), 0o600
    archive.addfile(member, io.BytesIO(data))


def _header(app):
    return dict(format=1, name=app.name, directory=str(app.dir.absolute()))


class _Archive(tarfile.TarFile):
    def gettarinfo(self, *args, **kwargs):
        self.inodes.clear()  # hard-linked regular files are separate members
        return super().gettarinfo(*args, **kwargs)


def _save(T, app, path):
    if path.exists() or path.is_symlink():
        raise ValueError('choose a new backup filename')
    if path.resolve().is_relative_to(T.APPS.resolve()):
        raise ValueError('save the backup outside the apps directory')
    if T.app_profiles.session_busy(app):
        raise ValueError('close the app before backing it up')
    conf = app.conf
    state = json.loads(T.state_file(app).read_text()) if T.state_file(app).exists() else {}
    _check(conf, state)
    if not T.app_profiles.prefix_ok(T, app.dir):
        raise ValueError('prefix incomplete')
    for key in ('runtime_previous', 'snapshot_revision', 'previous_build'):
        conf.pop(key, None)

    def keep(info):
        # Never open devices, sockets or pipes. Wine uses absolute symlinks for drives.
        if info.isfile() or info.isdir() or info.issym():
            return info
        raise ValueError(f'unsupported file in backup: {info.name}')

    with tempfile.NamedTemporaryFile(dir=path.parent) as out:
        with _Archive.open(fileobj=out, mode='w:gz', compresslevel=1) as archive:
            _json(archive, HEADER, _header(app))
            _json(archive, 'app.json', conf)
            _json(archive, 'update.json', state)
            for root in ROOTS:
                folder = app.dir / root
                if folder.is_symlink() or not folder.is_dir():
                    raise ValueError(f'invalid backup folder: {root}')
                # Store hard-linked files independently. Do not follow symlinks.
                archive.add(folder, arcname=root, filter=keep)
        out.flush()
        os.fsync(out.fileno())
        os.link(out.name, path)


def _extract(archive, stage, app):
    header = archive.next()
    if not header or header.name != HEADER or not header.isfile() or header.size > 16384:
        raise ValueError('invalid Transom backup')
    if json.load(archive.extractfile(header)) != _header(app):
        raise ValueError('restore using the original app name and Transom directory')
    links = []
    # Parents must already exist as real directories. Create links only after
    # writing every regular file, so a member cannot redirect another write.
    while (member := archive.next()) is not None:
        parts = member.name.split('/')
        if any(p in ('', '.', '..') for p in parts) or len(parts) > 512:
            raise ValueError('invalid backup path')
        if parts[0] not in ROOTS:
            if member.name not in ('app.json', 'update.json') or not member.isfile() or member.size > 16 << 20:
                raise ValueError('unexpected backup entry')
        elif len(parts) == 1 and not member.isdir():
            raise ValueError('expected backup directory')
        dest = stage / member.name
        if not dest.parent.is_dir():
            raise ValueError('missing directory in backup')
        if member.isdir():
            dest.mkdir(mode=0o700)
        elif member.isfile():
            with archive.extractfile(member) as src, dest.open('xb') as out:
                shutil.copyfileobj(src, out, 1 << 20)
            dest.chmod(0o600 | (member.mode & 0o100))
            os.utime(dest, (member.mtime, member.mtime))
        elif member.issym():
            links.append((dest, member.linkname))
        else:
            raise ValueError('unexpected backup file type')
    for dest, target in links:
        dest.symlink_to(target)


def _restore(T, app, path):
    if os.path.lexists(app.dir):
        raise ValueError('app already exists, restore will not overwrite it')
    if not path.is_file():
        raise ValueError('choose a backup file')
    T.APPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=T.APPS, prefix='.restore-') as tmp:
        stage = Path(tmp)
        with gzip.open(path, 'rb') as stream:
            with tarfile.open(fileobj=stream, mode='r:') as archive:
                _extract(archive, stage, app)
            while stream.read(1 << 20):  # verify the gzip trailer before publishing
                pass
        conf = json.loads((stage / 'app.json').read_bytes())
        _check(conf, json.loads((stage / 'update.json').read_bytes()))
        if any(not (stage / name).is_dir() for name in ROOTS):
            raise ValueError('incomplete backup')
        if not T.app_profiles.prefix_ok(T, stage):
            raise ValueError('prefix incomplete')
        T.runtime_root(conf)
        # Even an empty directory may belong to a concurrent installation.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.renameat2(-100, os.fsencode(stage), -100, os.fsencode(app.dir), 1):
            code = ctypes.get_errno()
            if code == errno.EEXIST:
                raise ValueError('app already exists')
            raise OSError(code, os.strerror(code))
    try:
        T.write_menu(app, conf)
    except OSError:
        T.warn(f'app restored, run transom repair {app.name} to rebuild launchers')


def command(T, action, args):
    if len(args) != 2:
        T.die(f'usage: transom {action} APP PATH')
    app, path = T.App(args[0]), Path(args[1]).expanduser()
    try:
        if action == 'backup':
            if not app.conf_file.is_file():
                T.die(f'{app.name} is not installed')
            with T.runtime_lock(app.dir, exclusive=True):
                _save(T, app, path)
        else:
            T.BASE.mkdir(parents=True, exist_ok=True)
            with T.runtime_lock(T.BASE, exclusive=True):
                _restore(T, app, path)
    except (ValueError, tarfile.TarError, EOFError, zlib.error, OverflowError, RecursionError) as exc:
        T.die(f'{action} failed: {exc or "invalid archive"}')
    print(json.dumps({'app': app.name, 'path': str(path), 'action': action}))
