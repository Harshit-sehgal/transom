import json
import os
from pathlib import Path
import socket
import threading
import unittest
from unittest.mock import patch

import test_transom as base
from test_transom import T
import gtk_chooser
import lab


class ChooserDriver(unittest.TestCase):
    def test_retry_disappearing_window_only_during_search(self):
        gone = base.subprocess.CalledProcessError(1, 'xdotool', stderr='BadWindow')
        with (patch.object(base.subprocess, 'check_output', side_effect=[gone, '123\n', '', '']) as run,
              patch.object(gtk_chooser.time, 'monotonic', side_effect=[10, 12]),
              patch.object(gtk_chooser.time, 'sleep'), patch('sys.stderr')):
            gtk_chooser.drive(':99', 0, [])
        self.assertEqual([call.args[0][1] for call in run.call_args_list],
                         ['search', 'search', 'windowfocus', 'key'])
        self.assertEqual(run.call_args_list[1].kwargs['timeout'], 6)
        self.assertEqual(run.call_args_list[2].args[0][-1], '123')

    def test_chooser_errors_propagate(self):
        gone = base.subprocess.CalledProcessError(1, 'xdotool', stderr='BadWindow')
        other = base.subprocess.CalledProcessError(1, 'xdotool', stderr='BadAccess')
        for responses in ([other], [gone, gone], ['123\n', gone], ['123\n', '', gone]):
            with (self.subTest(responses=responses), patch('sys.stderr'), patch.object(gtk_chooser.time, 'sleep'),
                  patch.object(base.subprocess, 'check_output', side_effect=responses) as run,
                  self.assertRaises(base.subprocess.CalledProcessError)):
                gtk_chooser.drive(':99', 0, [])
            self.assertEqual(run.call_count, len(responses))


class Desktop(base.Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()

    def cli(self, *args):
        r = self.w.cli(*args)
        self.assertEqual(0, r.returncode, r.stderr)
        return r.stdout

    def test_controls(self):
        info = json.loads(self.cli('doctor', '--desktop', '--json'))
        self.assertFalse(info['wayland'])
        self.assertIn('portals', info)
        self.cli('desktop', 'set', 'demo', 'theme', 'dark')
        self.assertEqual('dark', T.theme_word(self.app.conf, 2))
        self.cli('desktop', 'set', 'demo', 'scaling', '150')
        self.assertIn('/d 144 ', T.desktop.prepare(self.app, dict(self.app.conf, _backend='x11'), 'launch'))
        self.cli('desktop', 'reset', 'demo')
        self.assertEqual('system', json.loads(self.cli('desktop', 'show', 'demo'))['scaling'])
        self.assertNotEqual(self.w.cli('desktop', 'set', 'demo', 'scaling', '100; echo').returncode, 0)

    def test_feature_negotiation(self):
        for version in ('0', '1', '3'):
            self.assertFalse(any(T.desktop.features({'desktop_api': version, 'native_picker': '1'}).values()))
        self.assertFalse(any(T.desktop.features({'desktop_api': '2'}).values()))
        self.cli('desktop', 'set', 'demo', 'file-picker', 'native')
        effective = json.loads(self.cli('desktop', 'show', 'demo'))['effective']
        self.assertIsNone(effective['file_picker'])
        self.assertTrue(effective['reasons'])

    def test_menu(self):
        (T.RUNTIME / 'BUILD-INFO').write_text('desktop_api=2\nwindow_identity=1\n')
        self.cli('desktop', 'set', 'demo', 'window-identity', 'on')
        self.cli('desktop', 'associate', 'demo', 'text/plain', 'application/pdf')
        file = self.w.menu / 'transom-demo.demo.desktop'
        self.assertEqual('transom-demo.demo', self.desktop(file)['StartupWMClass'])
        self.assertIn('text/plain;', self.desktop(file)['MimeType'])
        info = json.loads(self.cli('desktop', 'show', 'demo'))
        self.assertEqual(info['mime'], ['application/pdf', 'text/plain'])
        self.assertEqual(info['supported_mime'], sorted(T.desktop.MIME))
        self.assertFalse(info['autostart'])
        self.assertFalse((self.w.home / '.config/mimeapps.list').exists())
        self.assertNotEqual(self.w.cli('desktop', 'associate', 'demo', 'x-scheme-handler/http').returncode, 0)
        self.cli('desktop', 'dissociate', 'demo', 'text/plain')
        self.assertNotIn('text/plain', file.read_text())

    def test_startup(self):
        self.cli('autostart', 'enable', 'demo')
        self.assertEqual('demo', self.cli('autostart', 'list').strip())
        self.assertTrue(json.loads(self.cli('desktop', 'show', 'demo'))['autostart'])
        path = T.desktop.startup_dir() / 'transom-demo.desktop'
        self.assertIn('run', self.desktop(path)['Exec'])
        self.cli('autostart', 'disable', 'demo')
        self.assertFalse(path.exists())
        self.cli('autostart', 'enable', 'demo')
        self.cli('remove', 'demo', '--yes')
        self.assertFalse(path.exists())

    def test_permissions(self):
        self.assertNotEqual(self.w.cli('permissions', 'grant', 'demo', str(self.w.home)).returncode, 0)
        folder = self.w.home / 'Documents'
        folder.mkdir()
        self.cli('permissions', 'deny', 'demo', 'network')
        self.cli('permissions', 'allow', 'demo', 'printers')
        self.cli('permissions', 'read-only', 'demo', 'downloads')
        self.cli('permissions', 'grant', 'demo', str(folder))
        self.w.tool('xdg-user-dir', 'echo "$HOME/Documents"')
        cmd = T.bwrap(self.app, self.app.conf, self.app.inside)
        self.assertIn('--unshare-net', cmd)
        self.assertIn('/run/cups/cups.sock', cmd)
        self.assertIn(str(self.app.home / 'Documents'), cmd)
        self.assertEqual('ro', json.loads(self.cli('permissions', 'show', 'demo'))['downloads'])
        self.cli('permissions', 'revoke', 'demo', str(folder))
        self.assertEqual([], self.app.conf['share'])
        self.cli('permissions', 'reset', 'demo')
        self.assertEqual(T.desktop.permissions({}), T.desktop.permissions(self.app.conf))

    def test_native_display(self):
        lib = T.RUNTIME / 'lib/wine/x86_64-unix'
        lib.mkdir(parents=True)
        (lib / 'winewayland.so').touch()
        (T.RUNTIME / 'BUILD-INFO').write_text('desktop_api=2\nwayland=1\n')
        path = self.w.run / 'test'
        with socket.socket(socket.AF_UNIX) as sock, patch.dict(os.environ, WAYLAND_DISPLAY='test'):
            sock.bind(str(path))
            self.assertEqual('x11', T.graphics({}))
            self.assertEqual('wayland', T.graphics({}, 'wayland'))
            with self.assertRaises(ValueError):
                T.desktop.backend({'x11': 'isolated'}, T.RUNTIME, T.RUN, 'wayland')
            conf = dict(self.app.conf, _backend='wayland', _desktop_id='transom-demo.demo')
            cmd = T.bwrap(self.app, conf, self.app.inside)
            self.assertNotIn('DISPLAY', cmd)
            self.assertNotIn(base.XSOCKET, cmd)
            self.assertIn(str(path), cmd)
            self.assertIn('WAYLAND_DISPLAY', cmd)
            self.assertIn('TRANSOM_MONITOR_DPI', cmd)
            conf['desktop'] = {'scaling': '125'}
            self.assertNotIn('TRANSOM_MONITOR_DPI', T.bwrap(self.app, conf, self.app.inside))
            del os.environ['DISPLAY']
            self.assertEqual('x11', T.graphics({}))
            os.environ['WAYLAND_DISPLAY'] = '../test'
            self.assertIsNone(T.desktop.wayland_socket(T.RUN))

    def test_picker_required(self):
        self.cli('desktop', 'set', 'demo', 'file-picker', 'native')
        r = self.w.cli('run', 'demo')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('native file picker requires', r.stderr)

    def test_median(self):
        def report(samples):
            return dict(schema=2, apps={'example': dict(ok=True, sha256='a', passed=[], samples_ms=samples)})
        self.assertNotIn('warning', lab.compare(report([5]), report([10]))['example'])
        change = lab.compare(report([100] * 5), report([120] * 4 + [20]))['example']
        self.assertIn('warning', change)
        self.assertFalse(change['regression'])

    @unittest.skipUnless(base.find_spec('gi'), 'no PyGObject')
    def test_portal_grants(self):
        view = T.documents.Documents.__new__(T.documents.Documents)
        view.app, view.unsafe, view.readonly = self.app, T.unsafe_share, self.w.home / 'Downloads'
        view.stop, view.lock = threading.Event(), threading.Lock()
        view.identity = 'org.transom.session.test'
        view.listeners, view.ids = [], {}
        calls = []

        def call(method, params, fd=None):
            calls.append((method, params.unpack()))
            if fd is not None:
                os.fstat(fd)
            return (['id1'], {}) if method == 'AddFull' else ('id2', {})

        view.call = call
        path = self.w.home / 'some file'
        path.touch()
        self.assertEqual('/run/transom-documents/id1/some file', view.grant(path))
        view.grant(path)
        view.grant(self.w.home / 'new', save=True)
        self.assertEqual(['AddFull', 'AddNamedFull'], [k for k, _ in calls])
        self.assertEqual(0, calls[0][1][1])
        self.assertEqual(['read', 'write'], calls[0][1][-1])
        link = self.w.home / 'link'
        link.symlink_to(path)
        for bad in (self.w.home / '.bashrc', link, view.readonly / 'new'):
            with self.assertRaises(ValueError):
                view.grant(bad, save=True)
        view.close()
        self.assertEqual(['Delete', 'Delete'], [k for k, _ in calls[2:]])

    def test_document_command(self):
        self.app.document_args = ('wine x', ['--flag', 'old'], {1: Path('test')})
        line = T.document_line(self.app, lambda p: "/run/transom-documents/abc/d'Artagnan & x")
        self.assertEqual(T.shlex.split(line), ['wine', 'x', '--flag', "Z:\\run\\transom-documents\\abc\\d'Artagnan & x"])

    @unittest.skipUnless(base.find_spec('gi'), 'no PyGObject')
    def test_notification_filter(self):
        from status import Status
        from unittest.mock import Mock
        bus = Mock()
        notice = self.app.data / 'notice'
        notice.write_bytes('Header'.ljust(64, '\0').encode('utf-16le') +
                           '<b>example</b>'.ljust(256, '\0').encode('utf-16le'))
        item = Status(self.app, bus, 'transom-demo.demo', 'demo', T.read_under, None)
        item.poll()
        item.poll()
        bus.call.assert_called_once()
        self.assertEqual(bus.call.call_args.args[4].unpack()[4], '&lt;b&gt;example&lt;/b&gt;')
        self.app.save(dict(self.app.conf, notifications=False))
        item = Status(self.app, bus, 'transom-demo.demo', 'demo', T.read_under, None)
        item.poll()
        bus.call.assert_called_once()

    @unittest.skipUnless(base.find_spec('gi'), 'no PyGObject')
    def test_notice_arrives_during_tray_update(self):
        from status import Status
        from unittest.mock import Mock
        bus = Mock()
        item = Status(self.app, bus, 'transom-demo.demo', 'demo', T.read_under, None)
        tray = self.app.data / 'tray'
        tray.touch()  # Wine has truncated the file for its new snapshot.
        (self.app.data / 'notice').write_bytes(bytes(128) + 'Saved'.ljust(256, '\0').encode('utf-16le'))
        with patch.object(item.Gio, 'bus_watch_name_on_connection'):
            item.poll()
            tray.write_bytes(b'\1\0' + bytes(256))
            item.poll()
        bus.call.assert_called_once()
        self.assertEqual(bus.call.call_args.args[4].unpack()[5], ['default', 'Open'])

    @unittest.skipUnless(base.shutil.which('dbus-run-session') and base.find_spec('gi'), 'needs a session bus and PyGObject')
    def test_chooser_protocol(self):
        code = base.textwrap.dedent('''
            from gi.repository import Gio, GLib
            import threading, sys
            sys.path.insert(0, sys.argv[1])
            import documents as d
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            loop = GLib.MainLoop()
            xml = """<node><interface name="org.freedesktop.portal.FileChooser">
            <method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
            <arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method></interface></node>"""
            def choose(conn, sender, path, interface, method, params, invocation):
                assert params.unpack()[0] == 'wayland:test-window'
                opts = params.unpack()[2]
                assert bytes(opts['current_folder']) == b'/tmp' + bytes(1)
                assert opts['multiple'] and opts['filters'][0][1] == [(0, '*.txt')]
                handle = d.ROOT+'/request/'+sender[1:].replace('.', '_')+'/'+opts['handle_token']
                invocation.return_value(GLib.Variant('(o)', (handle,)))
                bus.emit_signal(sender, handle, d.REQUEST, 'Response', GLib.Variant('(ua{sv})',
                                (0, {'uris': GLib.Variant('as', ['file:///tmp/one%20two.txt'])})))
            bus.register_object(d.ROOT, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], choose, None, None)
            def test():
                try:
                    request = threading.Event()
                    request.parent = 'wayland:test-window'
                    request.folder_hint = d.Path('/tmp')
                    print(d.choose(bus, 'demo', 2, '', '*.txt', request)[0])
                finally:
                    loop.quit()
            Gio.bus_own_name_on_connection(bus, d.SERVICE, 0, lambda *args: threading.Thread(target=test).start(), None)
            loop.run()
        ''')
        r = base.subprocess.run(['dbus-run-session', base.sys.executable, '-I', '-c', code, str(base.ROOT / 'lib')],
                                capture_output=True, text=True, timeout=12)
        self.assertEqual(r.stdout.strip(), '/tmp/one two.txt', r.stderr)

    def test_preserve_unmanaged_login_item(self):
        path = T.desktop.startup_dir() / 'transom-demo.desktop'
        path.parent.mkdir()
        path.write_text('[Desktop Entry]\nName=User\n')
        self.assertNotEqual(0, self.w.cli('autostart', 'enable', 'demo').returncode)
        self.cli('autostart', 'disable', 'demo')
        self.assertIn('Name=User', path.read_text())

    def test_scale_cache(self):
        conf = dict(_backend='x11', desktop={'scaling': '150'})
        self.assertIn('LogPixels', T.desktop.prepare(self.app, conf, 'wine run'))
        for marker, value in conf['_applied'].items():
            marker.write_text(value)
        self.assertEqual('wine run', T.desktop.prepare(self.app, conf, 'wine run'))
        conf.pop('desktop')
        self.assertIn('/d 96 ', T.desktop.prepare(self.app, conf, 'wine run'))

    @unittest.skipUnless(base.find_spec('gi'), 'no PyGObject')
    def test_host_socket_is_private(self):
        view = T.documents.Documents.__new__(T.documents.Documents)
        view.app, view.mount = self.app, self.w.root / 'view'
        view.stop, view.lock = threading.Event(), threading.Lock()
        view.listeners, view.ids = [], {}
        view.grant = lambda path: '/run/transom-documents/abc/' + path.name
        self.app.inside.mkdir(parents=True)
        view.listen('documents', False)
        self.addCleanup(view.close)
        conf = dict(self.app.conf, _documents=view)
        cmd = T.bwrap(self.app, conf, self.app.inside)
        self.assertNotIn(str(self.app.inside / 'documents'), cmd)
        self.assertNotIn(str(self.app.inside), cmd)
        self.assertIn(str(view.mount), cmd)
        self.assertEqual(T.documents.forward(self.app.inside, Path('/tmp/a.txt')),
                         Path('/run/transom-documents/abc/a.txt'))

    def test_local_file_uris(self):
        uri = 'file://localhost/tmp/a%20%23%25%20%C3%A9.txt'
        self.assertEqual(T.documents.local_path(uri), Path('/tmp/a #% é.txt'))
        for bad in ('file://remote/tmp/a', 'file:relative', 'file:///tmp/a%00b', 'file:///tmp/%ff',
                    'file:////server/name', 'file:///tmp/a?query', 'file:///tmp/a#fragment', 'https://example.org'):
            with self.subTest(uri=bad), self.assertRaises(ValueError):
                T.documents.local_path(bad)

    def test_picker_without_any_mount(self):
        view = T.documents.Documents.__new__(T.documents.Documents)
        view.mount = None
        conf = dict(self.app.conf, _documents=view, downloads=False)
        self.app.inside.mkdir(parents=True)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
            sock.bind(str(self.app.inside / 'picker'))
            self.assertNotIn('TRANSOM_PICKER', T.bwrap(self.app, conf, self.app.inside))
            conf['desktop'] = {'file_picker': 'native'}
            with self.assertRaisesRegex(SystemExit, 'shared folder'):
                T.bwrap(self.app, conf, self.app.inside)

    def test_shared_picker_paths(self):
        downloads = self.w.home / 'Downloads'
        source = downloads / 'example.txt'
        source.write_bytes(b'original')
        shared = self.w.home / 'Work files'
        shared.mkdir()
        view = T.documents.Documents.__new__(T.documents.Documents)
        view.mount, view.readonly, view.unsafe = None, downloads, T.unsafe_share
        conf = dict(self.app.conf, _documents=view, downloads='ro', share=[str(shared)])
        cmd = T.bwrap(self.app, conf, self.app.inside)
        self.assertNotIn('/run/transom-documents', cmd)
        self.assertEqual(view.selection(source, False, False), str(self.app.home / 'Downloads/example.txt'))
        self.assertEqual(view.selection(shared / 'café.txt', True, False), str(shared / 'café.txt'))
        self.assertEqual(view.selection(shared, False, True), str(shared))
        outside = self.w.home / 'unshared.txt'
        outside.write_text('private')
        link = shared / 'escape'
        link.symlink_to(outside)
        for path in (source, downloads / 'new', link, outside, self.w.home / '.bashrc'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                view.selection(path, True, False)
        view.mount = self.w.root / 'portal'
        with patch.object(view, 'grant', return_value='/run/transom-documents/id/unshared.txt') as grant:
            view.selection(source, False, False)
            grant.assert_not_called()
            view.selection(outside, False, False)
            grant.assert_called_once_with(outside, False, False)

    @unittest.skipUnless(base.shutil.which('dbus-run-session') and base.find_spec('gi'), 'needs a session bus and PyGObject')
    def test_documents_wire_protocol(self):
        base.subprocess.run(['dbus-run-session', base.sys.executable, '-I',
                             Path(__file__).with_name('document_bus.py'), self.w.root], check=True, timeout=20)
