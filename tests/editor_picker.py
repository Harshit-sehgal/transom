#!/usr/bin/env python3
"""Probe a real Windows app's Open dialog through the packaged Wayland runtime.

    python3 -IB tests/editor_picker.py RUNTIME CACHE [--app notepad3 --force-native]

Only the FileChooser response is scripted. Wine, the application, Transom,
the D-Bus protocol and keyboard input on a private display are real.
"""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import select
import subprocess
import sys
import time
import unittest
from xml.sax.saxutils import escape

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import LAUNCHER, T, World
import lab
import lab_native
import lab_documents

REVIEWED = ('notepad3', 'textadept', 'sumatrapdf', 'notepadpp', 'notepad4')

XML = """<node><interface name="org.freedesktop.portal.FileChooser">
<method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method></interface></node>"""


@contextmanager
def chooser(run, second, requests):
    # A private bus without service activation. No contact with host portals.
    address = 'unix:path=' + str(run / 'chooser')
    config = run / 'bus.conf'
    config.write_text(f"""<busconfig><type>session</type><listen>{escape(address)}</listen>
<auth>EXTERNAL</auth><policy context="default"><allow user="{os.getuid()}"/>
<allow own="*"/><allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>""")
    daemon = subprocess.Popen(['dbus-daemon', '--nofork', '--nopidfile', '--print-address=1',
                               '--config-file=' + str(config)], stdout=subprocess.PIPE, text=True)
    try:
        if not select.select([daemon.stdout], [], [], 5)[0] or not daemon.stdout.readline().startswith(address + ','):
            raise RuntimeError('private session bus startup failed')
        flags = Gio.DBusConnectionFlags
        bus = Gio.DBusConnection.new_for_address_sync(address, flags.AUTHENTICATION_CLIENT |
                                                       flags.MESSAGE_BUS_CONNECTION, None, None)

        def choose(conn, sender, path, interface, method, params, invocation):
            parent, title, options = params.unpack()
            requests.append((parent, title, options))
            handle = T.documents.ROOT + '/request/' + sender[1:].replace('.', '_') + '/' + options['handle_token']
            invocation.return_value(GLib.Variant('(o)', (handle,)))
            response = (1, {}) if len(requests) != 2 else (0, {'uris': GLib.Variant('as', [second.as_uri()])})
            conn.emit_signal(sender, handle, T.documents.REQUEST, 'Response', GLib.Variant('(ua{sv})', response))

        registration = bus.register_object(T.documents.ROOT, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], choose)
        bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'RequestName',
                      GLib.Variant('(su)', (T.documents.SERVICE, 4)), None, Gio.DBusCallFlags.NONE, 3000, None)
        try:
            yield address
        finally:
            bus.unregister_object(registration)
            bus.close_sync(None)
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)
        daemon.stdout.close()


class Picker(unittest.TestCase):
    def runTest(self):
        name = self.name
        world = World(self)
        T.RUNTIME.rename(world.root / 'fake')
        T.RUNTIME.symlink_to(args.runtime)
        desktop = {'display': 'wayland', 'file_picker': 'native'} if args.force_native else {}
        app = world.app(name=name, desktop=desktop, env={'WAYLAND_DEBUG': '1'})
        (app.prefix / 'system.reg').unlink()
        entries = T.install_zip(app, lab.fixture(args.cache, lab.APPS[name]))
        app.save(dict(app.conf, entries=entries))
        suffix = '.pdf' if name == 'sumatrapdf' else '.txt'
        first = world.home / 'Downloads' / ('first' + suffix)
        second = first.with_name('selected file #2' + suffix)
        if name == 'sumatrapdf':
            first.write_bytes(lab_documents.pdf())
            second.write_bytes(lab_documents.pdf().replace(b'1 0 0 rg', b'0 1 0 rg'))
        else:
            first.write_bytes(b'first\n')
            second.write_bytes(b'other\n')
        before = first.read_bytes(), second.read_bytes()
        requests = []
        log = app.dir / 'last-run.log'

        def visible(title):
            return log.is_file() and lab_native.title_matches(T.read_log(app), title)

        def wait(predicate, failure, timeout=12):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                while GLib.MainContext.default().iteration(False):
                    pass
                if predicate():
                    return
                if proc.poll() is not None:
                    self.fail(f'app exited with {proc.returncode} waiting for {failure}')
                time.sleep(.05)
            self.fail(failure)

        def keys(*cmd):
            lab_native.send(world.env, '', 'key', '--delay', '90', *cmd)

        with (lab_native.nested(world.run, world.env, args.compositor) as sock,
              chooser(world.run, second, requests) as address):
            env = dict(world.env, WAYLAND_DISPLAY=sock, DBUS_SESSION_BUS_ADDRESS=address)
            proc = subprocess.Popen([LAUNCHER, 'run', name, '--', first.as_uri()], env=env)
            try:
                wait(lambda: visible(first.name) and '.attach(wl_buffer' in T.read_log(app), 'initial document', 90)
                time.sleep(1)
                for count in (1, 2):
                    keys('ctrl+o')
                    wait(lambda: len(requests) == count, f'OpenFile request {count}')
                    time.sleep(.8)
                    wait(lambda: visible(first.name if count == 1 else second.name), 'document after OpenFile')
                    self.assertEqual((first.read_bytes(), second.read_bytes()), before)
                    if name == 'sumatrapdf':
                        colour = (255, 0, 0) if count == 1 else (0, 255, 0)
                        wait(lambda: lab_documents.rendered(env, colour), 'render selected document')
                if first.suffix == '.txt':
                    keys('ctrl+Home', 'End', 't', 'e', 's', 't', 'ctrl+s')
                    wait(lambda: second.exists() and second.read_bytes() == b'othertest\n', 'save selected document')
                self.assertEqual(first.read_bytes(), before[0])
                self.assertEqual(len(requests), 2)
                self.assertTrue(all(opts['modal'] for _, _, opts in requests))
                keys('alt+F4')
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            except Exception:
                if log.is_file():
                    print([line for line in T.read_log(app).splitlines() if 'set_title' in line][-8:], file=sys.stderr)
                print('Requests:', len(requests), file=sys.stderr)
                raise
            finally:
                if proc.poll() is None:
                    world.cli('stop', name, env=env, timeout=25).check_returncode()
                proc.wait(timeout=10)

    def __str__(self):
        return f'{self.name} ({args.compositor}, {"native" if args.force_native else "automatic"})'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('cache', type=Path)
    parser.add_argument('--app', action='append', choices=REVIEWED)
    parser.add_argument('--force-native', action='store_true')
    parser.add_argument('--compositor', choices=('weston', 'kwin', 'mutter'), default='weston')
    args = parser.parse_args()
    args.runtime = args.runtime.resolve(strict=True)
    suite = unittest.TestSuite()
    for app_name in args.app or REVIEWED:
        case = Picker()
        case.name = app_name
        suite.addTest(case)
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
