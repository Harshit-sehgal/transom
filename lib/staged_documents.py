"""Private, recoverable edit copies for editors which replace files without Documents FUSE.

The original is never mounted by this feature. The guest can modify only the work
subdirectory of a single, random session. Recovery never writes over any host file.
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tempfile

import remember

ID = re.compile('[a-f0-9]{24}')
GUEST = Path('/run/transom-staged')
USAGE = 'transom documents stage APP PATH | pending | recover ID NEW_PATH [--file NAME] | discard ID --yes'


@contextmanager
def _lock(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('working copy is in use. Close the app first.') from None
        yield
    finally:
        os.close(fd)


def _regular(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _copy(path, output):
    # A paused editor can leave links, sockets, FIFOs or a file in mid-write.
    pin = os.open(path, os.O_PATH | os.O_NOFOLLOW)
    try:
        before = os.fstat(pin)
        if not _regular(before):
            raise ValueError('choose an original regular file without links')
        with open(f'/proc/self/fd/{pin}', 'rb') as source:
            left = before.st_size
            while left:
                data = source.read(min(1024 * 1024, left))
                if not data:
                    raise ValueError('source file changed while copying')
                output.write(data)
                left -= len(data)
        after = path.lstat()
        if not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns:
            raise ValueError('source file changed while copying')
        output.flush()
        os.fsync(output.fileno())
    finally:
        os.close(pin)


def _sync(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _stage(T, root, app, path):
    conf = app.conf
    if (conf.get('installing') or 'runtime_pending' in conf or not conf.get('entries')
            or T.app_profiles.session_busy(app)):
        raise ValueError('close the app and finish installation or recovery first')
    remember.check_folders([path], conf, T.downloads(conf))
    if path in remember._load(app):
        raise ValueError('revoke the remembered file before editing a private copy')
    identity = remember._inspect(path, T.unsafe_share)
    T.need_space(root, path.stat().st_size, 'a working copy')
    token = secrets.token_hex(12)
    folder = root / token
    draft = Path(tempfile.mkdtemp(prefix='.preparing-', dir=root))
    with _lock(draft):
        try:
            work = draft / 'work'
            work.mkdir(mode=0o700)
            with (work / path.name).open('xb') as output:
                _copy(path, output)
            if remember._inspect(path, T.unsafe_share) != identity:
                raise ValueError('file changed while preparing the working copy')
            with (draft / 'origin.json').open('x') as info:
                json.dump(dict(app=app.name, path=str(path), identity=identity), info)
                info.flush()
                os.fsync(info.fileno())
            _sync(work)
            _sync(draft)
            draft.rename(folder)
            _sync(root)
        except BaseException:
            if draft.exists():
                shutil.rmtree(draft)
            raise
        guest = GUEST / token
        app.staged_document = folder / 'work', guest
        print(f'Editing a copy only. After closing the app, use transom documents recover {token} NEW_PATH',
              flush=True)
        return T._cmd_run(app, ['--', 'Z:' + str(guest / path.name).replace('/', '\\')])


def _origin(folder):
    try:
        info = json.loads((folder / 'origin.json').read_bytes())
        path = Path(info['path'])
        if not path.is_absolute() or not isinstance(info['app'], str) or not isinstance(info['identity'], list):
            raise ValueError
        return info, path
    except (KeyError, OSError, RecursionError, TypeError, ValueError):
        raise ValueError('damaged working copy metadata') from None


def _pending(T, folder):
    record = dict(id=folder.name)
    try:
        info, path = _origin(folder)
        record.update(app=info['app'], original=str(path),
                      source=remember._status(path, info, T.unsafe_share))
        with _lock(folder):
            work = folder / 'work'
            record['files'] = sorted(f.name for f in work.iterdir() if _regular(f.lstat()))
            record['status'] = 'ready' if path.name in record['files'] else 'missing'
    except (OSError, ValueError) as error:
        record.update(status='unavailable', reason=str(error))
    return record


def _recover(T, folder, destination, member):
    info, original = _origin(folder)
    if not member:
        member = original.name
    if Path(member).name != member or member in ('.', '..') or not member:
        raise ValueError('choose a single file name from the working copy')
    if (destination == original or destination != destination.resolve() or T.unsafe_share(destination)
            or any(ord(c) < 32 for c in str(destination))):
        raise ValueError('choose a new file outside protected folders. The original is never replaced.')
    directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        root = Path(f'/proc/self/fd/{directory}')
        if root.resolve() != destination.parent:
            raise ValueError('destination folder changed')
        with tempfile.NamedTemporaryFile(dir=root, prefix='.transom-recovery-') as output:
            _copy(folder / 'work' / member, output)
            if root.resolve() != destination.parent:
                raise ValueError('destination folder changed')
            try:
                # linkat() publishes the open file in the pinned directory. Even if
                # another writer creates the destination meanwhile, never replace it.
                os.link(f'/proc/self/fd/{output.fileno()}', destination.name, dst_dir_fd=directory)
            except FileExistsError:
                raise ValueError('destination already exists. Choose a new file.') from None
        os.fsync(directory)
    finally:
        os.close(directory)
    print(json.dumps(dict(recovered=str(destination), id=folder.name,
                          source=remember._status(original, info, T.unsafe_share))))


def command(T, args):
    action, *options = args
    root = T.BASE / 'working-documents'
    if action == 'stage' and len(options) == 2:
        app, _ = T.get([options[0]])
        root.mkdir(mode=0o700, exist_ok=True)
        with T.runtime_lock(app.dir, exclusive=True):
            return _stage(T, root, app, Path(options[1]).expanduser().absolute())
    if action == 'pending' and not options:
        print(json.dumps([_pending(T, p) for p in sorted(root.glob('*')) if ID.fullmatch(p.name)]))
        return
    if not options or not ID.fullmatch(options[0]):
        raise ValueError(USAGE)
    folder = root / options[0]
    with _lock(folder):
        if action == 'recover' and (len(options) == 2 or len(options) == 4 and options[2] == '--file'):
            _recover(T, folder, Path(options[1]).expanduser().absolute(), options[3] if len(options) == 4 else None)
        elif action == 'discard' and options[1:] == ['--yes']:
            shutil.rmtree(folder)
        else:
            raise ValueError(USAGE)
