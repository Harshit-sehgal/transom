"""Explicit per-file permissions. The host keeps the index outside the prefix and backups."""

import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import subprocess
import tempfile

INDEX = 'document-grants.json'
GUEST = Path('/run/transom-remembered')
USAGE = 'transom documents list APP | remember APP ro|rw PATH | revoke APP PATH | open APP PATH...'


def _load(app):
    index = app.dir / INDEX
    try:
        with index.open() as stream:
            rows = json.load(stream)
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        raise ValueError('invalid document permissions') from None
    ids = set()
    if not isinstance(rows, dict):
        raise ValueError('invalid document permissions')
    for name, row in rows.items():
        if (not Path(name).is_absolute() or str(Path(name)) != name or '..' in Path(name).parts
                or not isinstance(row, dict) or row.get('access') not in ('ro', 'rw')
                or not isinstance(row.get('id'), str) or not re.fullmatch('[0-9a-f]{24}', row['id'])
                or row['id'] in ids or not isinstance(row.get('identity'), list)
                or len(row['identity']) != 5 or not all(type(v) is int for v in row['identity'])):
            raise ValueError('invalid document permissions')
        ids.add(row['id'])
    return {Path(name): row for name, row in rows.items()}


def _store(app, rows):
    if not rows:
        (app.dir / INDEX).unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile('w', dir=app.dir, delete=False) as f:
        try:
            json.dump({str(k): v for k, v in rows.items()}, f)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, app.dir / INDEX)
        finally:
            Path(f.name).unlink(missing_ok=True)


def _identity(path, fd):
    parent = path.parent.stat()
    file = os.fstat(fd)
    if (not stat.S_ISREG(file.st_mode) or file.st_nlink != 1
            or os.readlink(f'/proc/self/fd/{fd}') != str(path)):
        raise ValueError('choose an original regular file without links')
    return [parent.st_dev, parent.st_ino, file.st_dev, file.st_ino, file.st_ctime_ns]


def _pin(path, unsafe):
    if (not path.is_absolute() or any(ord(c) < 32 or c == '\\' for c in str(path))
            or path != path.resolve() or unsafe(path)):
        raise ValueError('choose an original file outside protected folders')
    return os.open(path, os.O_PATH | os.O_NOFOLLOW)


def _inspect(path, unsafe):
    fd = _pin(path, unsafe)
    try:
        return _identity(path, fd)
    finally:
        os.close(fd)


def _status(path, row, unsafe):
    try:
        return 'active' if _inspect(path, unsafe) == row['identity'] else 'changed'
    except FileNotFoundError:
        return 'missing'
    except (ValueError, OSError, RuntimeError):
        return 'unavailable'


def available(app, unsafe):
    return any(_status(path, row, unsafe) == 'active' for path, row in _load(app).items())


def check_folders(rows, conf, downloads):
    """A second writable route would defeat a file grant's read-only or revoke controls."""
    roots = [Path(d).expanduser().resolve() for d in conf.get('share', ())]
    if downloads:
        roots.append(downloads.resolve())
    for path in rows:
        if any(path.is_relative_to(root) for root in roots):
            raise ValueError(f'{path} overlaps a shared folder or Downloads. Revoke one permission first.')


def review_launch(T, app, rest, *, force=False):
    """Only the host launcher can request persistent grants, never the guest picker."""
    if not rest or not (force or app.conf.get('ask_documents')):
        return True
    from document_prompt import review
    try:
        return review(T, app, rest)
    except (OSError, RuntimeError, ValueError) as error:
        T.die(str(error))


def verify_launch(T, app):
    """Check consent still matches the app and inputs after acquiring the launch lock."""
    if hasattr(app, 'document_review'):
        from document_prompt import verify
        try:
            verify(T, app)
        except (OSError, RuntimeError, ValueError) as error:
            T.die(str(error))


def command(T, args):
    if args and args[0] in ('stage', 'pending', 'recover', 'discard'):
        import staged_documents
        try:
            return staged_documents.command(T, args)
        except (ValueError, RuntimeError) as error:
            T.die(str(error))
    if len(args) < 2:
        T.die(USAGE)
    action, name, *options = args
    app, _ = T.get([name])
    if action == 'open' and options:
        try:
            paths = ['--', *(Path(p).expanduser().absolute().as_uri() for p in options)]
        except (RuntimeError, ValueError) as error:
            T.die(str(error))
        if review_launch(T, app, paths, force=True):
            with T.runtime_lock(app.dir):
                verify_launch(T, app)
                return T._cmd_run(app, paths)
        return
    try:
        with T.runtime_lock(app.dir, exclusive=action != 'list'):
            rows = _load(app)
            conf = app.conf
            if action != 'list' and (conf.get('installing') or 'runtime_pending' in conf):
                raise ValueError('finish installation or runtime recovery first')
            if action == 'remember' and len(options) == 2 and options[0] in ('ro', 'rw'):
                path = Path(os.path.abspath(Path(options[1]).expanduser()))
                check_folders([path], conf, T.downloads())
                identity = _inspect(path, T.unsafe_share)
                rows[path] = dict(access=options[0], identity=identity,
                                  id=rows[path]['id'] if path in rows else secrets.token_hex(12))
                _store(app, rows)
            elif action == 'revoke' and len(options) == 1:
                # A renamed, deleted or disconnected file must still be revocable.
                path = Path(os.path.abspath(Path(options[0]).expanduser()))
                if rows.pop(path, None) is None:
                    raise ValueError('file is not remembered')
                _store(app, rows)
            elif action != 'list' or options:
                raise ValueError(USAGE)
            print(json.dumps([dict(path=str(p), access=r['access'], status=_status(p, r, T.unsafe_share))
                              for p, r in rows.items()]))
    except (ValueError, RuntimeError) as error:
        T.die(str(error))


def permissions_changed(app, options, conf, downloads):
    if options == ['reset']:
        _store(app, {})
    elif options[0] == 'grant':
        check_folders(_load(app), conf, downloads)


class Session:
    """Stable guest names, with fresh descriptors or temporary portal grants per launch."""
    def __init__(self, app, unsafe, warn):
        self.app, self.unsafe, self.warn = app, unsafe, warn
        self.rows = _load(app)
        self.temporary = getattr(app, 'reviewed_files', {})
        self.fds = []
        self.held = []
        self.check = ''
        self.mounts = []
        if staged := getattr(app, 'staged_document', None):
            self.mounts.extend(['--bind', *staged])
        self.active = set()
        self.portal = set()
        self.reviewed_portal = {}

    def __bool__(self):
        return bool(self.rows or self.temporary or self.mounts)

    def route(self, path, save=False, folder=False, *, launching=False):
        if folder and any(p.is_relative_to(path) for p in self.rows):
            raise ValueError('folder contains a remembered file. Revoke its permission first.')
        row = self.rows.get(path)
        if row is None:
            return None
        if not launching and path not in self.active:
            raise ValueError('file permission is stale. Remember the file again.')
        if save and row['access'] == 'ro':
            raise ValueError('remembered file is read-only')
        return str(GUEST / row['id'] / path.name)

    def reviewed_target(self, path):
        if path in self.reviewed_portal:
            return self.reviewed_portal[path]
        if path not in self.temporary or path not in self.active:
            raise ValueError('file changed after review')
        return self.route(path)

    def prepare(self, view):
        bind_fd = None
        for path, identity in self.temporary.items():
            if path in self.rows:
                raise ValueError('file permissions changed after review')
            if view and view.mount:
                self.reviewed_portal[path] = view.grant(path, reviewed=identity)
            else:
                self.rows[path] = dict(access='rw', identity=identity, id=secrets.token_hex(12))
        for path, row in self.rows.items():
            try:
                pin = _pin(path, self.unsafe)
                try:
                    if _identity(path, pin) != row['identity']:
                        raise ValueError('file changed')
                except BaseException:
                    os.close(pin)
                    raise
            except (OSError, ValueError, RuntimeError):
                self.warn(f'{path} is unavailable or changed. Remember the file again to restore access.')
                if path in self.temporary or path in getattr(self.app, 'requested_documents', ()):
                    raise ValueError('remembered file unavailable or changed')
                continue
            target = GUEST / row['id']
            if row['access'] == 'rw' and view and view.mount:
                # Only this file's private portal directory, so an editor may save
                # through a temporary rename without access to any neighboring file.
                try:
                    view.grant(path, expected_fd=pin)
                finally:
                    os.close(pin)
                self.mounts.extend(['--bind', view.mount / view.ids[path], target])
                self.portal.add(path)
            else:
                self.held.append(pin)
                if bind_fd is None:
                    bind_fd = b'--ro-bind-fd' in subprocess.check_output(['bwrap', '--help'])
                destination = target / path.name
                flag = '--ro-bind' if row['access'] == 'ro' else '--bind'
                if bind_fd:
                    self.fds.append(pin)
                    self.mounts.extend([flag + '-fd', str(pin), destination])
                else:
                    # Older bubblewrap resolves even a /proc/self/fd source back
                    # to its name. Keep the inode pinned on the host and check
                    # the actual mount before allowing Wine or its FIFO to run.
                    self.mounts.extend([flag, path, destination])
                    info = os.fstat(pin)
                    self.check += (f'[[ $(/usr/bin/stat -Lc %d:%i {shlex.quote(str(destination))}) '
                                   f'== {info.st_dev}:{info.st_ino} ]] || exit 125\n')
            self.active.add(path)
        if view:
            view.remembered = self

    def finish(self):
        # Only successful, authorized write sessions can advance an identity.
        # A changed file after a crash requires fresh confirmation.
        changed = False
        for path in self.active.difference(self.temporary):
            row = self.rows[path]
            if row['access'] == 'rw':
                try:
                    current = _inspect(path, self.unsafe)
                except (ValueError, OSError, RuntimeError):
                    continue
                count = 2 if path in self.portal else 4
                if current != row['identity'] and current[:count] == row['identity'][:count]:
                    row['identity'] = current
                    changed = True
        if changed:
            _store(self.app, {path: row for path, row in self.rows.items() if path not in self.temporary})

    def close(self):
        for fd in self.held:
            os.close(fd)
        self.held.clear()
        self.fds.clear()
