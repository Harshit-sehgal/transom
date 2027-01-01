"""One document view per launch. The guest socket accepts picker requests only.
The second socket is host-only and accepts explicit paths from transom run.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import stat
import struct
import threading
import time
import urllib.parse

SERVICE = 'org.freedesktop.portal.Desktop'
ROOT = '/org/freedesktop/portal/desktop'
DOCS = 'org.freedesktop.portal.Documents'
REQUEST = 'org.freedesktop.portal.Request'
PICKER_TIMEOUT = 120
REPLY_LIMIT = 65536
CANCEL = b'\0' * 4
# A short packet also fails closed with the original Wine bridge.
ERROR = b'!'


def local_path(uri):
    """Decode desktop file URIs once. Reject ambiguous or nonlocal targets."""
    if any(ord(c) < 32 for c in uri):
        raise ValueError('control character in file URI')
    u = urllib.parse.urlsplit(uri)
    if (u.scheme != 'file' or u.netloc.lower() not in ('', 'localhost') or
            not u.path.startswith('/') or u.path.startswith('//') or u.query or u.fragment):
        raise ValueError('only local files are supported')
    path = urllib.parse.unquote(u.path, errors='strict')
    if any(ord(c) < 32 or c == '\\' for c in path):
        raise ValueError('invalid file name')
    return Path(path)


def picker_packet(data, backend):
    """Decode both the original two-field request and the optional owner handle."""
    flags, = struct.unpack('<I', data[:4])
    parts = data[4:].decode('utf-16le').split('\0')
    parent = ''
    if flags & 8:
        flags &= ~8
        if len(parts) != 3:
            raise ValueError('missing picker parent')
        parent = parts.pop()
        if not ((backend == 'x11' and re.fullmatch(r'x11:[1-9a-f][0-9a-f]{0,7}', parent)) or
                (backend == 'wayland' and re.fullmatch(r'wayland:[ -~]{1,232}', parent))):
            raise ValueError('invalid picker parent')
    if flags not in (0, 1, 2, 4, 6, 18) or len(parts) != 2:
        raise ValueError('invalid picker request')
    return flags, *parts, parent


def choose(bus, name, flags, suggestion, patterns, stopped):
    from gi.repository import Gio, GLib
    token = 't' + secrets.token_hex(12)
    handle = ROOT + '/request/' + bus.get_unique_name()[1:].replace('.', '_') + '/' + token
    options = dict(handle_token=GLib.Variant('s', token), modal=GLib.Variant('b', True))
    save, multi, folder = flags & 1, flags & 2, flags & 4
    if folder_hint := getattr(stopped, 'folder_hint', None):
        if folder_hint.is_dir():
            options['current_folder'] = GLib.Variant('ay', os.fsencode(folder_hint) + b'\0')
    if save:
        if suggestion:
            options['current_name'] = GLib.Variant('s', re.split(r'[/\\]', suggestion)[-1])
    else:
        options.update(multiple=GLib.Variant('b', bool(multi)), directory=GLib.Variant('b', bool(folder)))
    globs = [(0, '*' if p == '*.*' else p) for p in patterns.split(';') if p and '/' not in p]
    if globs and not folder:
        options['filters'] = GLib.Variant('a(sa(us))', [('Files', globs), ('All files', [(0, '*')])])
    ctx = GLib.MainContext.new()
    ctx.push_thread_default()
    result = None
    loop = GLib.MainLoop.new(ctx, False)

    def response(_bus, sender, path, interface, signal, params):
        nonlocal result
        result = params.unpack()
        loop.quit()

    sub = bus.signal_subscribe(SERVICE, REQUEST, 'Response', handle, None, Gio.DBusSignalFlags.NONE, response)
    timer = GLib.timeout_source_new(250)
    deadline = time.monotonic() + PICKER_TIMEOUT

    def tick(*args):
        if stopped.is_set() or time.monotonic() >= deadline:
            with contextlib.suppress(GLib.Error):
                bus.call(SERVICE, handle, REQUEST, 'Close', None, None, Gio.DBusCallFlags.NONE, 2000, None)
            loop.quit()
            return False
        return True

    timer.set_callback(tick)
    timer.attach(ctx)
    try:
        title = ('Save' if save else 'Open') + ' — ' + name
        answer = bus.call_sync(SERVICE, ROOT, 'org.freedesktop.portal.FileChooser',
                               'SaveFile' if save else 'OpenFile', GLib.Variant('(ssa{sv})', (getattr(stopped, 'parent', ''), title, options)),
                               None, Gio.DBusCallFlags.NONE, 5000, None)
        if answer.unpack()[0] != handle:
            raise ValueError('unexpected portal request')
        loop.run()
    finally:
        timer.destroy()
        bus.signal_unsubscribe(sub)
        ctx.pop_thread_default()
    if result is None:
        if stopped.is_set():
            raise ConnectionAbortedError('picker closed')
        raise TimeoutError('file chooser timed out')
    code, values = result
    if code == 1:
        return []
    if code != 0 or not values.get('uris'):
        raise ValueError('file chooser failed to return a selection')
    return [local_path(uri) for uri in values['uris']]


class PickerRequest:
    """Cancel a portal request if its guest goes away or the session ends."""
    def __init__(self, stop, conn):
        self.stop = stop
        self.poll = select.poll()
        self.poll.register(conn, select.POLLHUP | select.POLLERR)
        self.deadline = time.monotonic() + PICKER_TIMEOUT

    def is_set(self):
        return self.stop.is_set() or bool(self.poll.poll(0))

    def check(self):
        if self.is_set():
            raise ConnectionAbortedError('picker closed')
        if time.monotonic() >= self.deadline:
            raise TimeoutError('picker timed out')


class Documents:
    def __init__(self, app, unsafe, downloads):
        from gi.repository import Gio
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.identity = 'org.transom.session.s' + secrets.token_hex(12)
        self.app, self.unsafe = app, unsafe
        self.readonly = downloads if app.conf.get('downloads') == 'ro' else None
        self.ids = {}
        self.stop = threading.Event()
        self.listeners = []
        self.lock = threading.RLock()
        self.pending_delete = set()
        self.mount = None
        self.shares = []
        self.report = None
        # FileChooser can still select files in existing mounts without FUSE.
        try:
            path = self.call('GetMountPoint')[0]
            root = Path(os.fsdecode(bytes(path).rstrip(b'\0')))
            mount = root / 'by-app' / self.identity
            if root.is_absolute() and mount.is_dir():
                self.mount = mount
        except OSError:
            pass

    def set_shares(self, pairs):
        # Use precisely the paths validated and bound by the launcher.
        self.shares = [(Path(host), Path(guest)) for host, guest in pairs]

    def validate(self, path, save, folder):
        if not path.is_absolute() or path != path.resolve():
            raise ValueError('select the original file instead of a link')
        if self.unsafe(path) or any(ord(c) < 32 or c == '\\' for c in str(path)):
            raise ValueError('protected path')
        if folder:
            valid = path.is_dir()
        else:
            valid = path.is_file() or (save and not path.exists() and path.parent.is_dir())
        if not valid:
            raise ValueError('unsupported file type')

    def _shared_path(self, path, save, folder):
        self.validate(path, save, folder)
        if remembered := getattr(self, 'remembered', None):
            if target := remembered.route(path, save, folder):
                return target
        for host, guest in self.shares:
            if path.is_relative_to(host):
                if save and self.readonly and path.is_relative_to(self.readonly.resolve()):
                    raise ValueError('Downloads is read-only')
                return str(guest / path.relative_to(host))
        if self.mount is None:
            raise ValueError('Documents portal unavailable. Choose a shared folder or grant access and reopen the app.')
        if self.readonly and path.is_relative_to(self.readonly.resolve()):
            raise ValueError('read-only Downloads')
        return None

    def selection(self, path, save, folder):
        return self._shared_path(path, save, folder) or self.grant(path, save, folder)

    def call(self, method, params=None, fd=None):
        from gi.repository import Gio, GLib
        files = Gio.UnixFDList.new()
        if fd is not None:
            files.append(fd)
        try:
            value, _ = self.bus.call_with_unix_fd_list_sync(
                DOCS, '/org/freedesktop/portal/documents', DOCS, method, params, None,
                Gio.DBusCallFlags.NONE, 4000, files, None)
        except GLib.Error as error:
            raise OSError('document portal failed: ' + method) from error
        return value.unpack()

    def grant(self, path, save=False, folder=False, *, expected_fd=None, reviewed=None):
        from gi.repository import GLib
        self.validate(path, save, folder)
        if remembered := getattr(self, 'remembered', None):
            if target := remembered.route(path, save, folder):
                return target
        if self.readonly and path.is_relative_to(self.readonly.resolve()):
            raise ValueError('read-only Downloads')
        with self.lock:
            if self.stop.is_set():
                raise ValueError('session closed')
            if reviewed is not None:
                import remember
                if remember._inspect(path, self.unsafe) != reviewed:
                    raise ValueError('file changed after review')
            if path not in self.ids:
                permissions = ['read', 'write']
                new = save and not path.exists()
                target = path.parent if new else path
                # The portal rejects O_PATH descriptors carrying O_NOFOLLOW.
                # Pin the object first, reject links and special files, then
                # reopen that exact object through procfs for the portal.
                pin = os.open(target, os.O_PATH | os.O_NOFOLLOW)
                try:
                    fdpath = f'/proc/self/fd/{pin}'
                    valid = stat.S_ISDIR if new or folder else stat.S_ISREG
                    if not valid(os.fstat(pin).st_mode) or os.path.realpath(fdpath) != str(target):
                        raise ValueError('path changed')
                    if expected_fd is not None and not os.path.samestat(os.fstat(pin), os.fstat(expected_fd)):
                        raise ValueError('remembered file changed')
                    if reviewed is not None and remember._identity(path, pin) != reviewed:
                        raise ValueError('file changed after review')
                    fd = os.open(fdpath, os.O_PATH)
                finally:
                    os.close(pin)
                try:
                    if new:
                        params = GLib.Variant('(hayusas)', (0, os.fsencode(path.name) + b'\0', 0, self.identity, permissions))
                        ident = self.call('AddNamedFull', params, fd)[0]
                    else:
                        params = GLib.Variant('(ahusas)', ([0], 8 if folder else 0, self.identity, permissions))
                        ident = self.call('AddFull', params, fd)[0][0]
                finally:
                    os.close(fd)
                if not re.fullmatch('[a-zA-Z0-9_-]+', ident):
                    raise ValueError('invalid document ID')
                self.ids[path] = ident
            return '/run/transom-documents/' + self.ids[path] + '/' + path.name

    def _revoke(self, ident):
        from gi.repository import GLib
        try:
            self.call('Delete', GLib.Variant('(s)', (ident,)))
        except (GLib.Error, OSError):
            # Retry on exit without putting the failed grant back into the path cache.
            self.pending_delete.add(ident)

    @contextlib.contextmanager
    def delivery(self):
        # Serialize both listeners through sendall. A failed request must never
        # revoke a grant in use by an earlier picker or a concurrent Open With.
        with self.lock:
            if self.stop.is_set():
                raise ConnectionAbortedError('session closed')
            before = self.ids.copy()
            try:
                yield
            except Exception:
                created = set(self.ids.values()).difference(before.values())
                self.ids = before
                for ident in created:
                    self._revoke(ident)
                raise

    def deliver_picker(self, conn, flags, paths, request):
        request.check()
        if not paths:
            conn.sendall(CANCEL)
            return
        if len(paths) > 1 and not flags & 2:
            raise ValueError('expected a single selection')
        save, folder = bool(flags & 1), bool(flags & 4)
        # Validate every selection before granting the first one.
        targets = []
        for path in paths:
            request.check()
            targets.append(self._shared_path(path, save, folder))
        with self.delivery():
            reply = bytearray()
            parent = None
            for path, target in zip(paths, targets):
                request.check()
                guest = target or self.grant(path, save, folder)
                if flags & 16:
                    # OPENFILENAME stores one directory for the whole batch.
                    if parent is not None and Path(guest).parent != parent:
                        raise ValueError('select files in one shared folder')
                    parent = Path(guest).parent
                reply.extend(('Z:' + guest.replace('/', '\\') + '\0').encode('utf-16le'))
                if len(reply) + 2 > REPLY_LIMIT:
                    raise ValueError('too many files selected')
            request.check()
            conn.sendall(reply + b'\0\0')

    def deliver_open(self, conn, data):
        """Grant a host-side Open With selection until the launcher queues it."""
        reviewed = {}
        if data.startswith(b'\0\0'):
            # A second NUL cannot begin a legacy absolute path. Older brokers reject this packet.
            rows = json.loads(data[2:])
            if not isinstance(rows, dict) or not rows or not all(isinstance(v, list) for v in rows.values()):
                raise ValueError('invalid review')
            reviewed = {Path(k): v for k, v in rows.items()}
            paths = list(reviewed)
        else:
            paths = [Path(os.fsdecode(raw)) for raw in data[1:].split(b'\0')]
        for path in paths:
            self.validate(path, False, False)
        with self.delivery():
            targets = []
            for path in paths:
                if self.stop.is_set():
                    raise ConnectionAbortedError('session closed')
                guest = self.grant(path, reviewed=reviewed[path]) if reviewed else self.grant(path)
                targets.append(os.fsencode(guest))
            reply = b'\0'.join(targets)
            if len(reply) > REPLY_LIMIT:
                raise ValueError('too many files')
            conn.sendall(reply)
            if conn.recv(2) != b'+':
                raise ConnectionAbortedError('launcher did not queue the files')

    def listen(self, name, picker):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        path = self.app.inside / name
        sock.bind(str(path))
        sock.listen(4)
        sock.settimeout(.25)
        thread = threading.Thread(target=self.serve, args=(sock, picker), daemon=True)
        self.listeners.append((sock, path, thread))
        thread.start()

    def serve(self, sock, picker):
        from gi.repository import GLib
        while not self.stop.is_set():
            try:
                conn, _ = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(2)
                requested = False
                try:
                    data = conn.recv(8193)
                    if not data or len(data) > 8192:
                        raise ValueError('invalid request length')
                    if picker:
                        flags, suggestion, patterns, parent = picker_packet(data, getattr(self, 'backend', None))
                        title = self.app.name if self.mount else self.app.name + ' (shared files and folders only)'
                        requested = True
                        request = PickerRequest(self.stop, conn)
                        request.parent = parent
                        request.folder_hint = getattr(self, 'last_folder', None)
                        paths = choose(self.bus, title, flags, suggestion, patterns, request)
                        self.deliver_picker(conn, flags, paths, request)
                        if paths:
                            self.last_folder = paths[0] if flags & 4 else paths[0].parent
                    elif data.startswith(b'\0'):
                        self.deliver_open(conn, data)
                    else:
                        # Earlier host launchers sent a single absolute path.
                        with self.delivery():
                            conn.sendall(os.fsencode(self.grant(Path(os.fsdecode(data)))))
                except (ValueError, OSError, GLib.Error, struct.error, RuntimeError) as error:
                    # Never retry a cancelled/failed picker with another dialog.
                    with contextlib.suppress(OSError):
                        conn.sendall(ERROR)
                    if requested and self.report and not isinstance(error, ConnectionError):
                        reason = str(error) if isinstance(error, (ValueError, TimeoutError)) else 'Desktop file access failed.'
                        with contextlib.suppress(OSError):
                            self.report(reason)

    def close(self):
        self.stop.set()
        for sock, path, thread in self.listeners:
            sock.close()
            path.unlink(missing_ok=True)
            thread.join(1)
        with self.lock:
            pending = getattr(self, 'pending_delete', set())
            for ident in dict.fromkeys([*self.ids.values(), *pending]):
                pending.discard(ident)
                self._revoke(ident)
            self.ids.clear()


def start(app, unsafe, downloads, *, picker=None, require_documents=False, backend=None):
    if picker is None:
        picker = app.conf.get('desktop', {}).get('file_picker') == 'native'
    if not (picker or require_documents) or not os.getenv('DBUS_SESSION_BUS_ADDRESS'):
        return None
    try:
        from gi.repository import GLib
    except ImportError:
        return None
    view = None
    try:
        view = Documents(app, unsafe, downloads)
        view.backend = backend
        if view.mount:
            view.listen('documents', False)
        from desktop import introspect
        if picker and 'org.freedesktop.portal.FileChooser' in introspect(SERVICE, ROOT):
            view.listen('picker', True)
        return view if view.listeners else None
    except (OSError, GLib.Error, ValueError):
        if view:
            view.close()
        return None


def forward(inside, path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as conn:
        conn.settimeout(6)
        conn.connect(str(inside / 'documents'))
        conn.sendall(os.fsencode(path))
        reply = os.fsdecode(conn.recv(8192))
        if not reply.startswith('/run/transom-documents/'):
            raise ValueError('document access unavailable')
        return Path(reply)


@contextlib.contextmanager
def forward_batch(inside, paths, *, reviewed=None):
    """Only commit new grants after the caller writes the complete FIFO command."""
    paths = list(dict.fromkeys(paths))
    if reviewed is not None:
        if set(paths) != set(reviewed):
            raise ValueError('file selection changed after review')
        request = b'\0\0' + json.dumps({str(p): reviewed[p] for p in paths}).encode()
    else:
        request = b'\0' + b'\0'.join(os.fsencode(path) for path in paths)
    if not paths or len(request) > 8192:
        raise ValueError('invalid document selection size')
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as conn:
        conn.settimeout(12)
        conn.connect(str(inside / 'documents'))
        conn.sendall(request)
        reply = conn.recv(REPLY_LIMIT + 1)
        targets = [Path(os.fsdecode(item)) for item in reply.split(b'\0')]
        if len(reply) > REPLY_LIMIT or len(targets) != len(paths) or any(
                target.parent.parent != Path('/run/transom-documents') or target.name != path.name
                for path, target in zip(paths, targets)):
            raise ValueError('document access unavailable')
        yield dict(zip(paths, targets))
        conn.sendall(b'+')
