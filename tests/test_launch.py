"""Desktop auto choices must be reversible and scoped to the tested build and app."""
import os
import socket
import struct
import subprocess
import threading
from unittest.mock import Mock, patch

from test_transom import Base, T


class Launch(Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()
        self.conf = self.app.conf
        self.root = T.RUNTIME
        folder = self.root / 'lib/wine/x86_64-unix'
        folder.mkdir(parents=True)
        (folder / 'winewayland.so').touch()
        (self.root / 'BUILD-INFO').write_text('desktop_api=2\nwayland=1\ngraphics=1\nwindow_identity=1\n')
        sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(sock.close)
        sock.bind(str(self.w.run / 'desktop'))
        env = patch.dict(os.environ, WAYLAND_DISPLAY='desktop')
        protocols = patch.object(T.desktop, 'wayland_protocols',
                                 return_value={'wl_compositor': 4, 'wl_shm': 1, 'xdg_wm_base': 5})
        self.protocols = protocols.start()
        self.addCleanup(protocols.stop)
        env.start()
        self.addCleanup(env.stop)

    def select(self, override=None):
        return T.launch.select(self.app, self.conf, self.root, T.RUN, override)[0]

    def test_history(self):
        self.assertEqual(self.select(), 'x11')
        key = T.launch.history_key(self.app, self.conf, self.root)
        T.launch.finished(self.app, key, 'wayland', 0)
        self.assertEqual(self.select(), 'wayland')
        T.launch.finished(self.app, 'f' * 64, 'x11', 0)
        self.assertEqual(self.select(), 'wayland')
        self.assertEqual(self.select('x11'), 'x11')
        self.assertEqual(T.desktop_report(self.app, self.conf)['effective']['display'], 'wayland')
        with patch.dict(os.environ, XDG_CURRENT_DESKTOP='other'):
            self.assertEqual(self.select(), 'x11')
        with patch.object(T.runtimes, 'identity', return_value='new build'):
            self.assertEqual(self.select(), 'x11')
        with patch.object(T.desktop, 'wayland_missing', return_value=['libxkbregistry.so.0']):
            self.assertEqual(self.select(), 'x11')
        self.protocols.return_value = {'wl_compositor': 4}
        self.assertEqual(self.select(), 'x11')
        self.conf['x11'] = 'isolated'
        self.assertEqual(self.select(), 'x11')
        with self.assertRaises(ValueError):
            self.select('wayland')

    def test_verified_display_and_failure(self):
        with patch.object(T.app_profiles, 'defaults', return_value={'display': 'wayland'}):
            self.assertEqual(self.select(), 'wayland')
            self.conf['desktop'] = {'display': 'x11'}
            self.assertEqual(self.select(), 'x11')
            self.assertEqual(self.select('wayland'), 'wayland')
            self.conf.pop('desktop')
            key = T.launch.history_key(self.app, self.conf, self.root)
            T.launch.finished(self.app, key, 'wayland', 1)
            self.assertEqual(self.select(), 'x11')
            T.launch.finished(self.app, key, 'x11', 0)
            self.assertEqual(self.select(), 'x11')
            T.launch.finished(self.app, key, 'wayland', 0)
            self.assertEqual(self.select(), 'wayland')
            with patch.dict(os.environ, WAYLAND_DISPLAY='gone'):
                self.assertEqual(self.select(), 'x11')

    def test_activation(self):
        token = "a'$(false);b"
        with patch.dict(os.environ, XDG_ACTIVATION_TOKEN=token, DESKTOP_STARTUP_ID='x11-only'):
            line = T.launch.activation('wayland', {'activation': True, 'window_identity': True}, 'transom-test.a', {})
            env = subprocess.check_output(['bash', '-c', line + 'env'], env={}, text=True)
            self.assertIn('XDG_ACTIVATION_TOKEN=' + token, env)
            self.assertIn('TRANSOM_APP_ID=transom-test.a', env)
            self.assertNotIn('DESKTOP_STARTUP_ID', env)
            self.assertEqual(T.launch.activation('wayland', {}, '', {}), '')
            self.assertEqual(T.launch.activation('x11', {}, '', {}), 'export DESKTOP_STARTUP_ID=x11-only; ')
        for bad in ('x\ny', 'x' * 1025, 'abc\t'):
            with patch.dict(os.environ, XDG_ACTIVATION_TOKEN=bad):
                self.assertEqual(T.launch.activation('wayland', {'activation': True}, '', {}), '')

    def test_picker_packet(self):
        def packet(flag, text):
            return struct.pack('<I', flag) + text.encode('utf-16le')
        decode = T.documents.picker_packet
        self.assertEqual(decode(packet(1, 'file\0*.txt'), None), (1, 'file', '*.txt', ''))
        for mode, value in [('x11', 'x11:a123'), ('wayland', 'wayland:a b!')]:
            self.assertEqual(decode(packet(9, 'file\0*\0' + value), mode), (1, 'file', '*', value))
        for bad in ['x11:a123', 'wayland:', 'wayland:token\n', 'wayland:' + 'x'*233, 'wayland:x\0foo']:
            with self.assertRaises(ValueError):
                decode(packet(8, '\0*\0' + bad), 'wayland')

    def test_automatic_picker(self):
        features = {'native_picker': True, 'picker_parent': True, 'picker_multi': True}
        with patch.object(T.app_profiles, 'defaults', return_value={'file_picker': 'native'}), \
                patch.object(T.desktop, 'gio_available', return_value=True):
            self.assertTrue(T.launch.picker({}, features))
            self.assertFalse(T.launch.picker({}, {'native_picker': True}))
            self.assertFalse(T.launch.picker({'desktop': {'file_picker': 'wine'}}, features))

    def test_classic_selection_rolls_back_disjoint_grants(self):
        view = object.__new__(T.documents.Documents)
        view.lock, view.stop = threading.RLock(), threading.Event()
        view.ids = {'old': 'prior'}
        view._shared_path = Mock(return_value=None)
        view._revoke = Mock()

        def grant(path, save, folder):
            view.ids[path] = path
            return f'/doc/{path}/file'

        view.grant = grant
        conn = Mock()
        with self.assertRaisesRegex(ValueError, 'one shared folder'):
            view.deliver_picker(conn, 18, ['a', 'b'], Mock())
        self.assertEqual(view.ids, {'old': 'prior'})
        self.assertCountEqual([c.args[0] for c in view._revoke.call_args_list], ['a', 'b'])
        conn.sendall.assert_not_called()


class Registry(Base):
    def test_protocol_probe(self):
        # A split registry event is usable only after the matching sync callback.
        event = struct.pack('=4I8sI', 2, 28 << 16, 1, 7, b'wl_shm\0', 1)
        done = struct.pack('=3I', 3, 12 << 16, 1)
        for chunks, expected in [([event[:4], event[4:] + done], {'wl_shm': 1}),
                                 ([event, b''], {}), ([bytes(8)], {}), ([socket.timeout()], {})]:
            with patch.object(T.desktop, 'wayland_socket', return_value='/test'), \
                    patch.object(socket, 'socket') as sock:
                conn = sock.return_value.__enter__.return_value
                conn.recv.side_effect = chunks
                self.assertEqual(T.desktop.wayland_protocols(T.RUN), expected)
                conn.sendall.assert_called_once_with(struct.pack('=6I', 1, 786433, 2, 1, 786432, 3))
