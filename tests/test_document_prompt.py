"""Host-only consent and per-selection identity checks, including real GTK controls."""
import json
import os
import subprocess
import sys
from unittest.mock import patch

from test_transom import Base, T, ROOT, needs_bwrap, needs_x
import document_prompt as prompt
import remember


DATA = os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share')


class Review(Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app(ask_documents=True)
        self.folder = self.w.home / 'My files'
        self.folder.mkdir()
        self.doc = self.folder / "Mélanie's file #2.txt"
        self.doc.write_text('original')
        self.other = self.folder / 'other.txt'
        self.other.write_text('neighbor')

    def decide(self, mode, *paths):
        with patch.object(prompt, 'ask', return_value=mode) as ask:
            self.assertTrue(prompt.review(T, self.app, ['--', *(p.as_uri() for p in paths)]))
            ask.assert_called_once()
            prompt.verify(T, self.app)
            return ask.call_args.args

    def test_opt_in(self):
        for state, action in ((False, 'deny'), (True, 'allow')):
            result = self.w.cli('permissions', action, 'demo', 'ask_documents')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(self.w.cli('permissions', 'show', 'demo').stdout)['ask_documents'], state)
            with patch.object(prompt, 'ask', return_value='cancel') as ask:
                self.assertEqual(remember.review_launch(T, self.app, ['--', str(self.doc)]), not state)
                self.assertEqual(ask.called, state)
            self.assertFalse(remember._load(self.app))
        self.w.cli('permissions', 'reset', 'demo')
        self.assertNotIn('ask_documents', self.app.conf)

    def test_explicit_open_cancelled(self):
        with patch.object(prompt, 'ask', return_value='cancel') as ask, patch.object(T, '_cmd_run') as launch:
            remember.command(T, ['open', 'demo', str(self.doc)])
            ask.assert_called_once()
            launch.assert_not_called()
            self.assertFalse(remember._load(self.app))

    def test_explicit_open_missing(self):
        self.doc.unlink()
        with patch.object(prompt, 'ask') as ask, self.assertRaisesRegex(SystemExit, 'missing'):
            remember.command(T, ['open', 'demo', str(self.doc)])
        ask.assert_not_called()

    def test_uncertain_result_is_not_consent(self):
        with patch.object(prompt, 'ask', return_value='ok'):
            with self.assertRaisesRegex(ValueError, 'decision'):
                prompt.review(T, self.app, [str(self.doc)])
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('prompt', 300)):
            self.assertEqual(prompt.ask('demo', [self.doc], True, None), 'cancel')
        with patch.object(subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'prompt')):
            with self.assertRaisesRegex(ValueError, 'cannot confirm'):
                prompt.ask('demo', [self.doc], True, None)

    def test_skip_shared_and_named_launches(self):
        shared = self.w.home / 'Downloads' / 'in.txt'
        shared.write_text('shared')
        with patch.object(prompt, 'ask') as ask:
            for args in [['demo', '--', str(shared)], ['--display', 'auto', 'demo', '--', shared.as_uri()],
                         ['demo', '--', 'https://example.org/', '-a', 'x']]:
                self.assertTrue(prompt.review(T, self.app, args))
            ask.assert_not_called()

    def test_batch_preserves_read_only(self):
        _, selected, persist, folder = self.decide('ro', self.doc, self.doc, self.other)
        self.assertIsNone(folder)
        self.assertTrue(persist)
        self.assertEqual(list(selected), [self.doc, self.other])
        self.assertEqual([r['access'] for r in remember._load(self.app).values()], ['ro', 'ro'])
        with patch.object(prompt, 'ask', return_value='rw') as ask:
            self.assertTrue(prompt.review(T, self.app, [str(self.doc)]))
            ask.assert_not_called()
        self.assertEqual(remember._load(self.app)[self.doc]['access'], 'ro')

    def test_folder_confirmation(self):
        _, _, _, folder = self.decide('folder', self.doc)
        self.assertEqual(folder, self.folder)
        self.assertEqual(self.app.conf['share'], [str(self.folder)])
        self.assertFalse(remember._load(self.app))

    def test_no_implicit_folder_or_active_session_upgrade(self):
        self.decide('ro', self.other)
        with patch.object(prompt, 'ask', return_value='folder') as ask:
            with self.assertRaisesRegex(ValueError, 'decision'):
                prompt.review(T, self.app, [str(self.doc)])
            self.assertIsNone(ask.call_args.args[-1])
        with patch.object(T.app_profiles, 'session_busy', return_value=True):
            _, _, persist, folder = self.decide('once', self.doc)
            self.assertFalse(persist)
            self.assertIsNone(folder)
            with patch.object(prompt, 'ask', return_value='rw'):
                with self.assertRaisesRegex(ValueError, 'decision'):
                    prompt.review(T, self.app, [str(self.doc)])
        self.assertFalse(self.app.conf['share'])
        self.assertEqual(list(remember._load(self.app)), [self.other])

    def test_denies_unsafe_batch_before_prompt(self):
        link = self.folder / 'alias'
        link.symlink_to(self.other)
        bidi = self.folder / '\u202etxt.exe'
        bidi.touch()
        protected = self.w.home / '.profile'
        protected.touch()
        with patch.object(prompt, 'ask') as ask:
            for bad in (link, self.folder, bidi, protected, self.folder / 'missing'):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    prompt.review(T, self.app, [self.doc.as_uri(), bad.as_uri()])
            ask.assert_not_called()
        self.assertFalse(remember._load(self.app))

    def test_file_replaced_during_review(self):
        def replace(*_):
            self.other.replace(self.doc)
            return 'rw'
        with patch.object(prompt, 'ask', side_effect=replace):
            with self.assertRaisesRegex(ValueError, 'file changed'):
                prompt.review(T, self.app, [str(self.doc)])
        self.assertFalse(remember._load(self.app))

    def test_settings_changed_during_review(self):
        def change(*_):
            self.app.save(dict(self.app.conf, network=False))
            return 'rw'
        with patch.object(prompt, 'ask', side_effect=change):
            with self.assertRaisesRegex(ValueError, 'permissions changed'):
                prompt.review(T, self.app, [str(self.doc)])
        self.assertFalse(remember._load(self.app))

    def test_stale_and_mismatched_batch(self):
        self.decide('once', self.doc)
        with self.assertRaisesRegex(ValueError, 'selection changed'):
            with T.documents.forward_batch(self.app.inside, [self.other], reviewed=self.app.reviewed_files):
                self.fail('unexpected forwarding')
        self.other.replace(self.doc)
        with self.assertRaisesRegex(ValueError, 'file changed'):
            prompt.verify(T, self.app)
        grants = remember.Session(self.app, T.unsafe_share, lambda _: None)
        with self.assertRaisesRegex(ValueError, 'changed'):
            grants.prepare(None)
        self.assertEqual(grants.mounts, [])
        self.assertFalse(remember._load(self.app))

    @needs_x
    @needs_bwrap
    def test_one_time_pinned_bind_and_persistence_boundary(self):
        self.decide('rw', self.other)
        self.decide('once', self.doc)
        session = remember.Session(self.app, T.unsafe_share, T.warn)
        try:
            session.prepare(None)
            self.assertIn('/run/transom-remembered/', session.reviewed_target(self.doc))
            with self.assertRaises(ValueError):
                session.reviewed_target(self.other)
            self.other.write_text('edited')
            session.finish()
            self.assertEqual(list(remember._load(self.app)), [self.other])
        finally:
            session.close()
        with T.runtime_lock(self.app.dir), self.assertRaises(SystemExit) as result:
            T._cmd_run(self.app, ['--', self.doc.as_uri()])
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(list(remember._load(self.app)), [self.other])

    @needs_x
    def test_live_dialog(self):
        code = r"""
import sys
try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, GLib
except (ImportError, ValueError):
    sys.exit(77)
sys.path.insert(0,sys.argv[1])
from document_prompt import dialog
def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child:
        yield from walk(child)
        child = child.get_next_sibling()
def click(key):
    window = next(w for w in Gtk.Window.list_toplevels() if w.get_visible())
    widgets = {widget.get_name():widget for widget in walk(window)}
    assert window.get_default_widget() == widgets['cancel']
    if key == 'cancel':
        window.close()
        return False
    widgets[key].set_active(True)
    if key == 'folder':
        assert not widgets['accept'].get_sensitive()
        widgets['confirm-folder'].set_active(True)
        assert widgets['accept'].get_sensitive()
    widgets['accept'].emit('clicked')
    return False
for mode in ('cancel', 'once', 'ro', 'rw', 'folder'):
    GLib.timeout_add(100, click, mode)
    assert dialog('editor', [sys.argv[2]], True, sys.argv[3]) == mode
"""
        result = subprocess.run([sys.executable, '-IBc', code, ROOT / 'lib', self.doc, self.folder],
                                env=dict(self.w.env, GDK_BACKEND='x11', GTK_A11Y='none', GSK_RENDERER='cairo',
                                         XDG_DATA_DIRS=DATA), capture_output=True, text=True, timeout=20)
        if result.returncode == 77:
            self.skipTest('requires GTK 4')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
