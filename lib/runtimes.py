"""Build identity and local runtime storage. Only trusted host builds belong here."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def metadata(root):
    path = root / 'BUILD-INFO'
    if not path.is_file():
        return {}
    return dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line)


def digest(root):
    """Independent of mtimes, packaging and the build_id line itself."""
    h = hashlib.sha256()
    info = metadata(root)
    info.pop('build_id', None)
    h.update(json.dumps(info, sort_keys=True).encode())
    for path in sorted(root.rglob('*')):
        if path == root / 'BUILD-INFO':
            continue
        if path.is_symlink():
            value = 'link:' + os.readlink(path)
        elif path.is_file():
            with path.open('rb') as f:
                value = hashlib.file_digest(f, 'sha256').hexdigest()
        elif path.is_dir():
            continue
        else:
            raise ValueError(f'unsupported runtime file: {path}')
        h.update(json.dumps([str(path.relative_to(root)), value]).encode())
    return h.hexdigest()


def identity(root):
    build = metadata(root).get('build_id', '')
    if re.fullmatch('[0-9a-f]{64}', build):
        return build
    # Existing releases and development trees have no content stamp.
    for name in ('share/wine/wine.inf', 'bin/wine'):
        try:
            s = (root / name).stat()
            return f'{s.st_size}-{s.st_mtime_ns}'
        except OSError:
            pass
    return ''


def validate(root):
    for name in ('wine', 'wineserver', 'wineboot'):
        path = root / 'bin' / name
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f'missing executable: {path}')
    info = metadata(root)
    if info.get('arch', os.uname().machine) != os.uname().machine:
        raise ValueError('incompatible runtime architecture')
    if 'glibc_min' in info:
        host = os.confstr('CS_GNU_LIBC_VERSION').split()[-1]
        if tuple(map(int, host.split('.'))) < tuple(map(int, info['glibc_min'].split('.'))):
            raise ValueError('this runtime needs glibc ' + info['glibc_min'])
    build = digest(root)
    if info.get('build_id', build) != build:
        raise ValueError('runtime contents differ from BUILD-INFO')
    return build


def local(base, name):
    if not isinstance(name, str) or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', name) or name == 'default':
        raise ValueError('give a local runtime ID (letters, digits, dots, dashes and underscores)')
    return base / 'runtimes' / name


def resolve(base, default, conf):
    name = conf.get('runtime_selection', 'default')
    if name == 'default':
        return default
    path = local(base, name)
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f'pinned runtime {name} is missing. Restore the missing build under that ID')
    return path


def add(base, name, source):
    dest = local(base, name)
    if dest.exists() or dest.is_symlink():
        raise ValueError(f'runtime {name} already exists')
    source = source.resolve()
    if dest.resolve().is_relative_to(source):
        raise ValueError('cannot copy a runtime into itself')
    build = validate(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / 'runtime'
        shutil.copytree(source, stage, symlinks=True)
        for p in stage.rglob('*'):
            if p.is_symlink() and (os.readlink(p).startswith('/') or not p.resolve().is_relative_to(stage)):
                raise ValueError(f'non-relocatable link: {p.relative_to(stage)}')
        if validate(stage) != build:
            raise ValueError('runtime changed while copying')
        with (stage / 'BUILD-INFO').open('a') as f:
            f.write(f'\nbuild_id={build}\n')
        stage.rename(dest)
    return build


def users(apps):
    used = {}
    for app in apps:
        conf = app.conf
        if 'runtime_pending' in conf:
            used.setdefault(conf['runtime_pending']['target'], []).append(app.name + ' (pending)')
        for key, label in [('runtime_selection', ''), ('runtime_previous', ' (rollback)')]:
            if key == 'runtime_selection' or key in conf:
                used.setdefault(conf.get(key, 'default'), []).append(app.name + label)
    return used


def app_revision(conf):
    # A prefix from before an installer update may no longer match its launch entries.
    fields = {k: conf.get(k) for k in ('entries', 'winget', 'recipe')}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def recover(app):
    """Finish a journaled swap after interruption. Both prefixes stay on the same filesystem."""
    conf = app.conf
    pending = conf.pop('runtime_pending', None)
    if not pending:
        return
    previous = app.dir / 'prefix.previous'
    moving = app.dir / 'prefix.moving'
    staged = app.dir / 'prefix.ready'
    if pending['staged'] and staged.exists():
        staged.rename(previous)
    if not moving.exists() and app.prefix.stat().st_ino == pending['original']:
        app.prefix.rename(moving)
    if not app.prefix.exists():
        previous.rename(app.prefix)
    if moving.exists():
        moving.rename(previous)
    conf.update(snapshot_revision=app_revision(conf), runtime_previous=conf.get('runtime_selection', 'default'),
                previous_build=pending['old_build'], runtime_selection=pending['target'],
                runtime=pending['new_build'])
    app.save(conf)


def switch(app, target, default, base, boot, rollback=False):
    """Stage a copy under the regular in-sandbox path. Never migrate the live prefix in place."""
    conf = app.conf
    if 'runtime_pending' in conf:
        raise ValueError(f'finish the interrupted change: transom runtime recover {app.name}')
    if conf.get('installing') or not conf.get('entries'):
        raise ValueError('installation incomplete')
    if rollback:
        if 'snapshot_revision' in conf and conf['snapshot_revision'] != app_revision(conf):
            raise ValueError('the installed application changed since the snapshot. Keep the current prefix and migrate it instead')
        target = conf.get('runtime_previous')
        if not target:
            raise ValueError('no previous runtime')
    elif target == conf.get('runtime_selection', 'default'):
        return
    root = resolve(base, default, {'runtime_selection': target})
    build = validate(root)
    old_root = resolve(base, default, conf)
    old_build = validate(old_root)
    if conf.get('runtime') != identity(old_root):
        raise ValueError('start the app with its current runtime first to refresh the prefix')
    previous = app.dir / 'prefix.previous'
    if rollback:
        if build != conf['previous_build'] or not previous.is_dir() or previous.is_symlink():
            raise ValueError('previous build or snapshot unavailable')
    else:
        if previous.exists() or 'runtime_previous' in conf:
            raise ValueError(f'rollback snapshot exists. Back up needed files, then run: transom runtime forget {app.name} --yes')
        with tempfile.TemporaryDirectory(dir=app.dir, prefix='.migration-') as tmp:
            stage = Path(tmp) / 'prefix'
            subprocess.run(['cp', '-a', '--reflink=auto', '--', app.prefix, stage], check=True)
            boot(stage, target)
            ready = app.dir / 'prefix.ready'
            if ready.exists():  # interrupted before saving the journal
                shutil.rmtree(ready)
            stage.rename(ready)
    conf['runtime_pending'] = dict(staged=not rollback, original=app.prefix.stat().st_ino, target=target,
                                   new_build=identity(root), old_build=old_build)
    app.save(conf)
    recover(app)


def forget(app):
    conf = app.conf
    if 'runtime_pending' in conf or 'runtime_previous' not in conf:
        raise ValueError('no completed rollback snapshot')
    previous = app.dir / 'prefix.previous'
    if previous.exists():
        shutil.rmtree(previous)
    conf.pop('snapshot_revision', None)
    del conf['runtime_previous'], conf['previous_build']
    app.save(conf)
