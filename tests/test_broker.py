"""Document chooser transactions, isolated from the desktop and the real portal."""
from importlib.util import find_spec
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import documents


class Preview(unittest.TestCase):
    def test_broker_requires_explicit_native_setting(self):
        with patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent'), \
                patch.object(documents, 'Documents') as init:
            for settings in ({}, {'file_picker': 'auto'}, {'file_picker': 'wine'}):
                app = SimpleNamespace(conf={'desktop': settings})
                self.assertIsNone(documents.start(app, None, None))
            init.assert_not_called()


@unittest.skipUnless(find_spec('gi'), 'requires PyGObject')
class Broker(unittest.TestCase):
    def setUp(self):
        from gi.repository import Gio
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.one, self.two, self.three = (self.root / f'{name}.txt' for name in ('one', 'two', 'three'))
        for path in (self.one, self.two, self.three):
            path.touch()
        app = SimpleNamespace(name='editor', inside=self.root, conf={'desktop': {'file_picker': 'native'}})
        self.deleted = []
        self.added = []
        self.unavailable = set()
        with patch.object(Gio, 'bus_get_sync', return_value=None), \
                patch.object(documents.Documents, 'call', side_effect=OSError):
            self.view = documents.Documents(app, lambda p: p in self.unavailable, None)
        self.view.call = self.portal
        self.view.mount = self.root
        self.view.report = Mock()
        self.addCleanup(self.view.close)
        self.server, self.client = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.client.settimeout(2)
        self.addCleanup(self.server.close)
        self.addCleanup(self.client.close)
        self.request = documents.PickerRequest(self.view.stop, self.server)

    def portal(self, method, params, fd=None):
        if method == 'Delete':
            self.deleted.append(params.unpack()[0])
            return ()
        self.assertEqual(method, 'AddFull')
        self.added.append(Path(os.readlink(f'/proc/self/fd/{fd}')))
        return ([f'id{len(self.added)}'], {})

    def send(self, *paths):
        self.view.deliver_picker(self.server, 2, paths, self.request)

    def test_open_with_commits_all_files_together(self):
        self.view.listen('documents', False)
        with documents.forward_batch(self.root, [self.one, self.two, self.one]) as targets:
            self.assertEqual(list(targets), [self.one, self.two])
            self.assertEqual(targets[self.two], Path('/run/transom-documents/id2/two.txt'))
        with self.view.lock:
            self.assertEqual(self.added, [self.one, self.two])
            self.assertEqual(self.deleted, [])

    def test_open_with_failed_fifo_revokes_only_new_grants(self):
        self.view.grant(self.one)
        self.view.listen('documents', False)
        with self.assertRaisesRegex(ValueError, 'queue failed'):
            with documents.forward_batch(self.root, [self.one, self.two]):
                raise ValueError('queue failed')
        with self.view.lock:
            self.assertEqual(self.view.ids, {self.one: 'id1'})
            self.assertEqual(self.deleted, ['id2'])

    def test_open_with_preflights_the_entire_batch(self):
        self.unavailable.add(self.two)
        self.view.listen('documents', False)
        with self.assertRaises(ValueError):
            with documents.forward_batch(self.root, [self.one, self.two]):
                self.fail('should not queue an invalid selection')
        self.assertEqual(self.added, [])

    def test_preflight_before_any_grant(self):
        self.unavailable.add(self.two)
        with self.assertRaisesRegex(ValueError, 'protected'):
            self.send(self.one, self.two)
        self.assertEqual(self.added, [])
        self.assertFalse(self.view.ids)

    def test_failure_partway_preserves_prior_grant(self):
        self.view.grant(self.one)

        def fail_third(method, params, fd=None):
            if method == 'AddFull' and Path(os.readlink(f'/proc/self/fd/{fd}')) == self.three:
                raise OSError('portal unavailable')
            return self.portal(method, params, fd)

        self.view.call = fail_third
        with self.assertRaisesRegex(OSError, 'portal unavailable'):
            self.send(self.one, self.two, self.two, self.three)
        self.assertEqual(self.deleted, ['id2'])
        self.assertEqual(self.view.ids, {self.one: 'id1'})
        self.send(self.two)
        self.assertIn('id3', self.client.recv(256).decode('utf-16le'))
        self.assertEqual(self.view.ids, {self.one: 'id1', self.two: 'id3'})

    def test_oversize_preserves_existing_grants(self):
        self.view.grant(self.one)
        with patch.object(documents, 'REPLY_LIMIT', 96), self.assertRaisesRegex(ValueError, 'too many'):
            self.send(self.one, self.two)
        self.assertEqual(self.deleted, ['id2'])
        self.assertEqual(self.view.ids, {self.one: 'id1'})

    def test_disconnect_after_portal_call_rolls_back(self):
        def disconnect(method, *args):
            result = self.portal(method, *args)
            if method == 'AddFull':
                self.client.close()
            return result

        self.view.call = disconnect
        with self.assertRaises(ConnectionError):
            self.send(self.one)
        self.assertFalse(self.view.ids)
        self.assertEqual(self.deleted, ['id1'])

    def test_failed_send_retries_cleanup_on_close(self):
        def unavailable(method, *args):
            if method == 'Delete':
                raise OSError('service offline')
            return self.portal(method, *args)

        self.view.call = unavailable
        conn = Mock()
        conn.sendall.side_effect = BrokenPipeError()
        with self.assertRaises(BrokenPipeError):
            self.view.deliver_picker(conn, 0, [self.one], self.request)
        self.assertFalse(self.view.ids)
        self.view.call = self.portal
        self.view.close()
        self.assertEqual(self.deleted, ['id1'])

    def test_chooser_cancellation_and_errors_have_distinct_replies(self):
        self.view.listen('picker', True)

        def exchange():
            with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as conn:
                conn.settimeout(3)
                conn.connect(str(self.root / 'picker'))
                conn.sendall(struct.pack('<I', 0) + '\0*.txt'.encode('utf-16le'))
                return conn.recv(512)

        with patch.object(documents, 'choose', side_effect=[[], TimeoutError('timed out'), [self.one]]):
            self.assertEqual(exchange(), b'\0' * 4)
            self.view.report.assert_not_called()
            self.assertEqual(exchange(), b'!')
            self.assertEqual(exchange().decode('utf-16le'), 'Z:\\run\\transom-documents\\id1\\one.txt\0\0')
            self.view.report.assert_called_once_with('timed out')

    def test_portal_response_and_timeout(self):
        from gi.repository import GLib
        bus = Mock()
        bus.get_unique_name.return_value = ':1.5'

        def respond(*args):
            if code is not None:
                signal = bus.signal_subscribe.call_args.args[-1]
                signal(None, None, None, None, None, GLib.Variant('(ua{sv})', (code, {})))
            return False

        def call(*args):
            ctx = GLib.MainContext.get_thread_default()
            idle = GLib.idle_source_new()
            idle.set_callback(respond)
            idle.attach(ctx)
            return GLib.Variant('(o)', (bus.signal_subscribe.call_args.args[3],))

        bus.call_sync.side_effect = call

        def choose():
            return documents.choose(bus, 'editor', 0, '', '', threading.Event())

        code = 1
        self.assertEqual(choose(), [])
        code = 2
        with self.assertRaisesRegex(ValueError, 'chooser failed'):
            choose()
        code = None
        with patch.object(documents, 'PICKER_TIMEOUT', 0), self.assertRaises(TimeoutError):
            choose()
        self.assertEqual(bus.call.call_args.args[3], 'Close')
        self.assertEqual(bus.signal_unsubscribe.call_count, 3)
