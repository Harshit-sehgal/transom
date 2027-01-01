"""Interrupted edits remain recoverable without granting neighboring files."""
import json
import os
from unittest.mock import patch

from test_transom import Base, T, needs_bwrap, needs_x
import staged_documents as stage


class Staged(Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()
        self.original = self.w.home / 'Project' / 'Résumé #2.txt'
        self.original.parent.mkdir()
        self.original.write_bytes(b'original')
        self.output = self.original.with_name('recovered.txt')

    def cli(self, *args, fails=False):
        result = self.w.cli('documents', *args)
        self.assertNotIn('Traceback', result.stderr)
        if fails:
            self.assertNotEqual(result.returncode, 0)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def pending(self):
        return json.loads(self.cli('pending'))

    def stage(self):
        with patch.object(T, '_cmd_run', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            stage.command(T, ['stage', self.app.name, str(self.original)])
        row, = self.pending()
        self.assertEqual(row['status'], 'ready')
        token = row['id']
        folder = T.BASE / 'working-documents' / token
        return token, folder / 'work' / self.original.name

    def test_crash_and_conflicting_replacement(self):
        token, copy = self.stage()
        self.assertEqual(copy.read_bytes(), b'original')
        replacement = copy.with_name('replacement')
        replacement.write_text('unsaved work')
        replacement.replace(copy)
        self.original.write_text('changed outdoors')
        self.assertEqual(self.pending()[0]['source'], 'changed')
        self.cli('recover', token, self.original, fails=True)
        self.assertEqual(self.original.read_text(), 'changed outdoors')
        self.output.write_text('keep')
        self.cli('recover', token, self.output, fails=True)
        self.assertEqual(self.output.read_text(), 'keep')
        self.output.unlink()
        self.cli('recover', token, self.output)
        self.assertEqual(self.output.read_text(), 'unsaved work')
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
        self.cli('discard', token, fails=True)
        self.cli('discard', token, '--yes')
        self.assertFalse(copy.parent.exists())
        self.assertEqual(self.pending(), [])

    def test_survives_removal_without_reauthorizing_reused_name(self):
        token, copy = self.stage()
        copy.write_text('unsaved work')
        result = self.w.cli('remove', self.app.name, '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.original.unlink()
        self.assertEqual(self.pending()[0]['source'], 'missing')
        self.cli('recover', token, self.original, fails=True)
        self.cli('recover', token, self.output)
        self.assertEqual(self.output.read_text(), 'unsaved work')
        second = self.w.app()
        self.assertFalse(T.remember.Session(second, T.unsafe_share, T.warn))

    def test_recover_sidecar_after_interruption(self):
        token, copy = self.stage()
        sidecar = copy.with_name('.editor-save.tmp')
        copy.rename(sidecar)
        row, = self.pending()
        self.assertEqual(row['status'], 'missing')
        self.assertEqual(row['files'], [sidecar.name])
        self.cli('recover', token, self.output, fails=True)
        self.cli('recover', token, self.output, '--file', '../origin.json', fails=True)
        self.cli('recover', token, self.output, '--file', sidecar.name)
        self.assertEqual(self.output.read_bytes(), b'original')

    def test_refuses_aliases_and_special_files(self):
        token, copy = self.stage()
        copy.unlink()
        for make in (lambda: copy.symlink_to(self.original), lambda: os.mkfifo(copy),
                     lambda: os.link(self.original, copy), lambda: copy.mkdir()):
            make()
            self.cli('recover', token, self.output, fails=True)
            self.assertFalse(self.output.exists())
            if copy.is_dir():
                copy.rmdir()
            else:
                copy.unlink()
        copy.write_text('draft')
        self.cli('recover', token, self.w.home / '.profile', fails=True)
        self.cli('discard', '../apps', '--yes', fails=True)
        self.assertTrue(self.app.dir.is_dir())

    def test_changed_recovery_directory(self):
        token, _ = self.stage()
        folder = self.original.parent
        moved = self.w.home / 'moved'
        real_copy = stage._copy

        def replace_directory(*args):
            real_copy(*args)
            folder.rename(moved)
            folder.mkdir()

        with patch.object(stage, '_copy', side_effect=replace_directory):
            with self.assertRaisesRegex(ValueError, 'destination folder changed'):
                stage.command(T, ['recover', token, str(self.output)])
        self.assertFalse(self.output.exists())
        self.assertFalse((moved / self.output.name).exists())
        self.assertEqual(list(moved.glob('.transom-recovery-*')), [])

    def test_busy_draft(self):
        token, copy = self.stage()
        with stage._lock(copy.parent.parent):
            self.cli('discard', token, '--yes', fails=True)
            self.cli('recover', token, self.output, fails=True)
            self.assertEqual(self.pending()[0]['status'], 'unavailable')

    def test_overlap_refusal(self):
        self.assertEqual(self.pending(), [])
        self.assertEqual(self.w.cli('documents', 'remember', 'demo', 'ro', self.original).returncode, 0)
        self.cli('stage', 'demo', self.original, fails=True)
        self.assertEqual(self.w.cli('documents', 'revoke', 'demo', self.original).returncode, 0)
        self.assertEqual(self.w.cli('permissions', 'grant', 'demo', self.original.parent).returncode, 0)
        self.cli('stage', 'demo', self.original, fails=True)
        self.assertEqual(self.pending(), [])

    @needs_bwrap
    @needs_x
    def test_private_mount_and_replace(self):
        # Run a fake Windows editor in a real bubblewrap session with no portal.
        (self.original.parent / 'neighbor.txt').write_text('private')
        exe = T.RUNTIME / 'bin' / 'wine'
        exe.write_text(r"""#!/bin/sh
case "$1" in
  *.exe)
    doc=$(printf '%s' "${2#Z:}" | tr '\\' /)
    case "$doc" in /run/transom-staged/*) ;; *) exit 92;; esac
    dir=$(dirname "$doc")
    test ! -e "$dir/neighbor.txt" || exit 93
    test ! -e "$dir/../origin.json" || exit 94
    test "$(cat "$doc")" = original || exit 95
    printf edited > "$dir/.replacement" && mv "$dir/.replacement" "$doc" || exit 96
    ;;
esac
""")
        self.cli('stage', 'demo', self.original)
        row, = self.pending()
        self.assertEqual(self.original.read_bytes(), b'original')
        self.cli('recover', row['id'], self.output)
        self.assertEqual(self.output.read_bytes(), b'edited')
        self.assertFalse((self.output.parent / '.replacement').exists())
