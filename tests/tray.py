"""Act as a Linux tray watcher on a disposable bus and click a Windows icon."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World

WATCHER = 'org.kde.StatusNotifierWatcher'
ITEM = 'org.kde.StatusNotifierItem'
XML = f'''<node><interface name="{WATCHER}">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
</interface></node>'''


class Tray(unittest.TestCase):
    def test_actions(self):
        self.tray_actions(notifications=True)

    def test_actions_without_notifications(self):
        self.tray_actions(notifications=False)

    def tray_actions(self, notifications):
        world = World(self)
        world.run.chmod(0o700)
        app = world.app(desktop={'tray': 'on'}, notifications=notifications)
        (app.prefix / 'system.reg').unlink()
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_suffix('.c'), '-o',
                        app.home / 'tray.exe', '-lshell32'], check=True)
        daemon = subprocess.Popen(['dbus-daemon', '--session', '--nofork', '--print-address=1',
                                   f'--address=unix:path={world.run}/bus'], stdout=subprocess.PIPE, text=True)
        self.addCleanup(daemon.wait, 5)
        self.addCleanup(daemon.terminate)
        with daemon.stdout:
            address = daemon.stdout.readline().strip()
        self.assertTrue(address)
        flags = Gio.DBusConnectionFlags
        bus = Gio.DBusConnection.new_for_address_sync(address, flags.AUTHENTICATION_CLIENT |
                                                       flags.MESSAGE_BUS_CONNECTION, None, None)
        self.addCleanup(bus.close_sync, None)
        registered, notices = [], []
        notify = 'org.freedesktop.Notifications'
        notification_path = '/org/freedesktop/Notifications'
        fields = ''.join(f'<arg type="{kind}" direction="in"/>' for kind in ('s','u','s','s','s','as','a{sv}','i'))
        xml = (f'<node><interface name="{notify}"><method name="Notify">{fields}'
               '<arg type="u" direction="out"/></method></interface></node>')

        def receive(conn, sender, path, interface, method, args, invocation):
            notices.append(args.unpack())
            invocation.return_value(GLib.Variant('(u)', (91,)))

        bus.register_object(notification_path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], receive, None, None)
        bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                      'RequestName', GLib.Variant('(su)', (notify, 0)), None, 0, 3000, None)

        def register(conn, sender, path, interface, method, args, invocation):
            registered.append((sender, args.unpack()[0]))
            invocation.return_value(None)

        info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        bus.register_object('/StatusNotifierWatcher', info, register, None, None)
        bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                      'RequestName', GLib.Variant('(su)', (WATCHER, 0)), None, 0, 3000, None)
        with (patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address), patch.object(T, 'RUNTIME', runtime),
              ThreadPoolExecutor(1) as executor):
            task = executor.submit(T.sandbox, app, 'cd "$HOME" && timeout 50 wine tray.exe', work=False)

            def wait_for(check, stage):
                until = time.monotonic() + 40
                while not check():
                    if task.done() or time.monotonic() > until:
                        self.fail(f'{stage} failed: {T.read_log(app)[-1000:]}')
                    GLib.MainContext.default().iteration(False)
                    time.sleep(.05)

            wait_for(lambda: registered, 'registration')
            sender, path = registered[0]
            props = bus.call_sync(sender, path, 'org.freedesktop.DBus.Properties', 'GetAll',
                                  GLib.Variant('(s)', (ITEM,)), None, 0, 3000, None).unpack()[0]
            self.assertEqual(props['Title'], 'Transom ★')
            self.assertEqual(props['Status'], 'Active')
            if notifications:
                wait_for(lambda: notices, 'notification')
                self.assertEqual(notices[0][4], '&lt;document&gt; saved')
                self.assertEqual(notices[0][5], ['default', 'Open'])
                for ident in (99, 91):
                    bus.emit_signal(None, notification_path, notify, 'ActionInvoked', GLib.Variant('(us)', (ident, 'default')))
                    bus.flush_sync(None)
                    if ident == 99:
                        time.sleep(.4)
                        self.assertFalse((app.home / 'activated').exists())
                wait_for((app.home / 'activated').exists, 'notification activation')
                (app.home / 'activated').unlink()
                time.sleep(.4)
            for method, marker in [('Activate', 'activated'), ('ContextMenu', 'context')]:
                if method == 'ContextMenu':
                    time.sleep(.4)  # The bridge rate-limits clicks.
                bus.call_sync(sender, path, ITEM, method, GLib.Variant('(ii)', (0, 0)), None, 0, 3000, None)
                wait_for((app.home / marker).exists, method)
            self.assertEqual(task.result(timeout=30), 0)
            if not notifications:
                while GLib.MainContext.default().iteration(False):
                    pass
                self.assertEqual(notices, [])
                self.assertFalse((app.data / 'notice').exists())


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
