#!/usr/bin/python3 -I
"""Exercise the real Documents broker and FUSE in a disposable session. No graphical desktop."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import documents, remember


# Keep the same sandbox and bind mount for the entire lifetime of the grants.
GUEST = r"""
import json, sys, time
from pathlib import Path

def denied(path):
    try:
        path.read_bytes()
    except (FileNotFoundError, PermissionError):
        return True
    return False

secret = Path(sys.argv[1])
assert denied(secret)
print('ready', flush=True)
opened, created = map(Path, json.loads(input()))
assert opened.read_bytes() == b'original'
assert not created.exists()
for target in (opened, created):
    assert denied(target.parent / secret.name)
    assert denied(target.parent.parent / secret.name)
opened.write_bytes(b'edited')
with created.open('xb') as f:
    f.write(b'saved')
assert opened.read_bytes() == b'edited' and created.read_bytes() == b'saved'
print('written', flush=True)
assert input() == 'replace'
temp = opened.with_name('.editor-save.tmp')
with temp.open('xb') as f:
    f.write(b'replaced')
temp.replace(opened)
assert not temp.exists() and opened.read_bytes() == b'replaced'
print('replaced', flush=True)
assert input() == 'revoked'
deadline = time.monotonic() + 4
while not (denied(opened) and denied(created)):
    if time.monotonic() > deadline:
        raise RuntimeError('file still accessible after revocation')
    time.sleep(.05)
assert denied(secret)
print('closed', flush=True)
"""


@contextlib.contextmanager
def running(*args, **kwargs):
    with subprocess.Popen(args, **kwargs) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=4)


def expect(process, message):
    if not select.select([process.stdout], [], [], 12)[0] or process.stdout.readline().strip() != message:
        raise RuntimeError(f'expected {message!r} from {process.args[0]}')


def wait_service(bus, process, name):
    from gi.repository import Gio, GLib
    deadline = time.monotonic() + 10
    while process.poll() is None and time.monotonic() < deadline:
        reply = bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                              'NameHasOwner', GLib.Variant('(s)', (name,)), None, Gio.DBusCallFlags.NONE, 1000, None)
        if reply.unpack()[0]:
            return
        time.sleep(.05)
    raise RuntimeError(f'{name} did not start (exit status {process.poll()})')


def exercise(root, mount):
    home = root / 'home'
    source, output, secret = (home / f'{name}.txt' for name in ('input ü', 'new file', 'private'))
    source.write_bytes(b'original')
    secret.write_bytes(b'unshared')
    app = SimpleNamespace(name='editor', inside=root, conf={'desktop': {'file_picker': 'native'}})
    view = documents.start(app, lambda path: not path.is_relative_to(home), None)
    if view is None or view.mount != mount / 'by-app' / view.identity:
        raise RuntimeError('broker could not open the app-specific private Documents mount')
    guest = ['setpriv', '--ambient-caps=-all', '--inh-caps=-all', 'bwrap', '--unshare-all', '--die-with-parent', '--clearenv', '--setenv', 'LANG', 'C.UTF-8',
             '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
             '--symlink', 'usr/lib64', '/lib64', '--dev', '/dev', '--proc', '/proc',
             '--bind', view.mount, '/run/transom-documents', '/usr/bin/python3', '-IBc', GUEST, secret]
    try:
        with running(*guest, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
            expect(child, 'ready')
            reviewed = {p: remember._inspect(p, view.unsafe) for p in (source, secret)}
            changed = home / 'replacement.txt'
            changed.write_bytes(secret.read_bytes())
            changed.replace(secret)
            try:
                with documents.forward_batch(app.inside, [source, secret], reviewed=reviewed):
                    raise AssertionError('stale file approved')
            except ValueError:
                pass
            assert not view.ids, 'stale batch should roll back the first grant'
            with documents.forward_batch(app.inside, [source], reviewed={source: reviewed[source]}) as paths:
                opened = paths[source]
            with documents.forward_batch(app.inside, [source]) as paths:
                assert paths[source] == opened
            created = view.selection(output, save=True, folder=False)
            print(json.dumps([str(opened), created]), file=child.stdin, flush=True)
            expect(child, 'written')
            assert source.read_bytes() == b'edited' and output.read_bytes() == b'saved'
            print('replace', file=child.stdin, flush=True)
            expect(child, 'replaced')
            assert source.read_bytes() == b'replaced'
            assert secret.read_bytes() == b'unshared'
            view.close()
            assert not view.pending_delete and not (root / 'documents').exists()
            print('revoked', file=child.stdin, flush=True)
            expect(child, 'closed')
            if child.wait(timeout=3):
                raise RuntimeError('sandbox failed')
    finally:
        if not view.stop.is_set():
            view.close()


def remembered_files(root, mount):
    """Keep just one document accessible across two independent portal sessions."""
    home = root / 'home'
    source = home / 'persistent.txt'
    source.write_text('original')
    app = SimpleNamespace(name='editor', inside=root, dir=root, conf={})
    unsafe = lambda path: not path.is_relative_to(home)
    remember._store(app, {source: dict(access='rw', id='a' * 24, identity=remember._inspect(source, unsafe))})
    target = remember.GUEST / ('a' * 24) / source.name
    for attempt in (0, 1):
        view = documents.start(app, unsafe, None, require_documents=True)
        assert view and view.mount == mount / 'by-app' / view.identity
        grants = remember.Session(app, unsafe, print)
        try:
            grants.prepare(view)
            assert not grants.fds and grants.portal == {source}
            assert view.selection(source, True, False) == str(target)
            assert len(view.ids) == 1
            code = """
from pathlib import Path
import sys
doc = Path(sys.argv[1])
assert not (doc.parent / 'private.txt').exists()
if sys.argv[2] == '0':
    assert doc.read_text() == 'original'
    temporary = doc.with_name('.save.tmp')
    temporary.write_text('edited')
    temporary.replace(doc)
assert doc.read_text() == 'edited'
"""
            subprocess.run(['setpriv', '--ambient-caps=-all', '--inh-caps=-all',
                            'bwrap', '--unshare-all', '--die-with-parent', '--clearenv',
                            '--ro-bind', '/usr', '/usr', '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
                            '--dev', '/dev', '--proc', '/proc', *grants.mounts,
                            '/usr/bin/python3', '-IBc', code, target, str(attempt)], check=True, timeout=12)
            assert source.read_text() == 'edited'
            grants.finish()
            assert remember._load(app)[source]['identity'] == remember._inspect(source, unsafe)
        finally:
            grants.close()
            view.close()
        assert not view.pending_delete
    remember._store(app, {})
    assert not remember.Session(app, unsafe, print)

    # A prompt's single-use access gets a fresh portal grant and no stored permission.
    app.reviewed_files = {source: remember._inspect(source, unsafe)}
    view = documents.start(app, unsafe, None, require_documents=True)
    grants = remember.Session(app, unsafe, print)
    try:
        grants.prepare(view)
        guest = grants.reviewed_target(source)
        assert guest == view.selection(source, True, False)
        assert guest.startswith('/run/transom-documents/')
        assert not grants.mounts and len(view.ids) == 1
        sandboxed = view.mount / view.ids[source] / source.name
        temporary = sandboxed.with_name('replace-once.txt')
        temporary.write_text('one session')
        temporary.replace(sandboxed)
        assert source.read_text() == 'one session'
        assert not (sandboxed.parent / 'private.txt').exists()
        grants.finish()
        assert not remember._load(app)
    finally:
        grants.close()
        view.close()
    assert not view.pending_delete


def session(root, libexec, runtime=None, gtk=False):
    search = os.environ["PATH"]
    # No service directories, activation, systemd or inherited session addresses.
    address = 'unix:path=' + str(root / 'bus')
    config = root / 'bus.conf'
    config.write_text(f'''<busconfig><type>session</type><listen>{address}</listen>
<auth>EXTERNAL</auth><policy context="default"><allow user="{os.getuid()}"/>
<allow own="*"/><allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>''')
    env = dict(PATH='/usr/bin:/bin', LANG='C.UTF-8', HOME=str(root / 'home'), TMPDIR=str(root),
               XDG_RUNTIME_DIR=str(root), XDG_CONFIG_HOME=str(root / 'config'), XDG_CONFIG_DIRS=str(root / 'config'),
               XDG_DATA_HOME=str(root / 'data'), XDG_DATA_DIRS=str(root / 'data'), XDG_CACHE_HOME=str(root / 'cache'),
               DBUS_SESSION_BUS_ADDRESS=address, DBUS_SYSTEM_BUS_ADDRESS='unix:path=' + str(root / 'no-system-bus'))
    if 'LD_LIBRARY_PATH' in os.environ:
        env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH']
    os.environ.clear()
    os.environ.update(env)
    (root / 'home').mkdir()
    with contextlib.ExitStack() as stack:
        daemon = stack.enter_context(running('dbus-daemon', '--nofork', '--nopidfile', '--print-address=1',
                                             '--config-file=' + str(config), stdout=subprocess.PIPE, text=True))
        if not select.select([daemon.stdout], [], [], 5)[0] or not daemon.stdout.readline().startswith(address + ','):
            raise RuntimeError('private session bus startup failed')
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        for executable, service in [('xdg-permission-store', 'org.freedesktop.impl.portal.PermissionStore'),
                                    ('xdg-document-portal', documents.DOCS)]:
            process = stack.enter_context(running(libexec / executable))
            wait_service(bus, process, service)
        mount = root / 'doc'
        deadline = time.monotonic() + 8
        while not mount.is_mount() and time.monotonic() < deadline:
            time.sleep(.05)
        if not mount.is_mount():
            raise RuntimeError('private Documents FUSE mount unavailable')
        exercise(root, mount)
        remembered_files(root, mount)
        if runtime:
            if gtk:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import gtk_chooser
                os.environ['PATH'] = search
                env['TRANSOM_TEST_GTK_DISPLAY'] = gtk_chooser.start(stack, root, libexec, bus, running, wait_service)
            # The inherited bus points only to our private daemon. Drop namespace
            # capabilities before the launcher starts its normal sandbox.
            subprocess.run(['setpriv', '--ambient-caps=-all', '--inh-caps=-all',
                            sys.executable, '-IB', Path(__file__).with_name('picker.py'),
                            runtime, 'x86_64'], check=True, timeout=150,
                           env=dict(env, PATH=search, TRANSOM_TEST_ROOT=str(root), TRANSOM_TEST_PORTAL_ROOT=str(root)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--libexec', type=Path, default=Path('/usr/libexec'))
    parser.add_argument('--runtime', type=Path, help='also run Win32 file dialogs against the live Documents mount')
    parser.add_argument('--gtk', action='store_true', help='drive a real GTK FileChooser on a private Xvfb')
    args = parser.parse_args()
    if args.gtk and not args.runtime:
        parser.error('--gtk requires --runtime')
    if not __debug__ or not os.getuid():
        sys.exit('Run as an unprivileged user with Python assertions enabled.')
    root = Path(tempfile.mkdtemp(prefix='tr-portal-', dir='/tmp'))
    try:
        session(root, args.libexec.resolve(), args.runtime.resolve() if args.runtime else None, args.gtk)
    finally:
        mount = root / 'doc'
        if mount.is_mount():
            subprocess.run(['fusermount3', '-u', mount], check=True, timeout=5)
        if mount.is_mount():
            raise RuntimeError(f'private mount did not close: {mount}')
        shutil.rmtree(root)
    print('PASS: private Documents FUSE grant, edit, new file, replacement, unshared neighbor and revocation')


if __name__ == '__main__':
    main()
