"""Offline checks for generated inputs, timing comparisons and compositor metadata."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import lab
import lab_expanded
import compatibility


class Expanded(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / 'Downloads'
        self.folder.mkdir()

    def test_selection_and_compositor(self):
        self.assertEqual(set(lab.profiles()), {'putty', '7zip'})
        self.assertEqual(set(lab.profiles(extended=True)), {'putty', '7zip', 'notepadpp', 'sumatrapdf'})
        all_apps = lab.profiles(expanded=True)
        self.assertTrue({'winmerge', 'vlc', 'notepadpp', 'sumatrapdf'}.issubset(all_apps))
        profile = all_apps['winmerge']
        steps = compatibility.workflow_steps(profile)
        row = dict(profile, checks=dict.fromkeys(steps, 'passed'), ok=True, passed=steps, compare_ms=16)
        report = dict(schema=3, build='a' * 64, timestamp=1, apps={'winmerge': row})
        for name in ('weston', 'mutter', 'kwin'):
            result, = compatibility.rows(dict(report, desktop=['xvfb', name]))
            self.assertIn('xvfb+' + name, result)
        for name in ('unknown', 'xvfb'):
            with self.assertRaises(ValueError):
                list(compatibility.rows(dict(report, desktop=['xvfb', name])))

    def test_changed_row_and_unmodified_files(self):
        lab_expanded.inputs('winmerge', self.home, self.home, 2)
        output = self.folder / 'diff-2.html'
        fragment = '<a id="d1_1"></a><code><span>left</span> 2</code><code>right 2</code></tr></html>'
        output.write_text(fragment)
        self.assertGreaterEqual(lab_expanded.diff(self.home, 2, time.monotonic()), 0)
        output.write_text(fragment.replace('right 2', 'wrong'))
        with self.assertRaisesRegex(RuntimeError, 'unexpected changed lines'):
            lab_expanded.diff(self.home, 2, time.monotonic())
        output.write_text(fragment)
        (self.folder / 'right-2.txt').write_text('changed')
        with self.assertRaisesRegex(RuntimeError, 'changed an input'):
            lab_expanded.diff(self.home, 2, time.monotonic())

    def test_clip_has_two_distinct_colours_and_no_external_inputs(self):
        command = lab_expanded.inputs('vlc', self.home, self.home, 1)
        path = self.folder / 'clip-1.y4m'
        self.assertIn(path.as_uri(), command)
        header, *frames = path.read_bytes().split(b'FRAME\n')
        self.assertTrue(header.startswith(b'YUV4MPEG2 '))
        self.assertEqual(len(frames), 12)
        self.assertEqual(len(set(frames)), 2)
        self.assertNotEqual(frames[0], frames[-1])
        self.assertEqual(len(frames[0]), 480 * 320 * 3 // 2)

    def test_writer_reuses_the_edited_document(self):
        path = self.folder / 'letter.odt'
        for attempt in (0, 1):
            command = lab_expanded.inputs('libreoffice', self.home, self.home, attempt)
            self.assertEqual(command[-1], path.as_uri())
            with ZipFile(path) as archive:
                xml = archive.read('content.xml')
                self.assertIn(b'Letter' + b'test' * attempt + b'</text:p>', xml)
            with ZipFile(path, 'w') as archive:
                archive.writestr('content.xml', xml.replace(b'</text:p>', b'test</text:p>'))

    def test_writer_dismisses_welcome_before_saving(self):
        path = self.folder / 'letter.odt'
        lab_expanded.document(path)
        focus = 'Welcome to LibreOffice!'
        sent = []

        def send(env, title, *args):
            nonlocal focus
            self.assertEqual(title, focus)
            sent.append(args[-1])
            if args[-1] == 'Escape':
                focus = 'letter.odt'
                return
            with ZipFile(path) as archive:
                xml = archive.read('content.xml')
            with ZipFile(path, 'w') as archive:
                archive.writestr('content.xml', xml.replace(b'</text:p>', b'test</text:p>'))

        with patch.object(lab_expanded.time, 'sleep'):
            lab_expanded.writer({}, self.home, 0, time.monotonic(), lambda title: title == focus, send)
        self.assertEqual(sent, ['Escape', 'ctrl+s'])

    def test_expanded_timing_warnings(self):
        for key in ('frame', 'compare', 'database', 'writer'):
            with self.subTest(metric=key):
                def run(sample):
                    row = dict(ok=True, passed=[], sha256='a')
                    row[key + '_samples_ms'] = [sample] * 5
                    return dict(schema=3, apps={'app': row}, boot='boot', machine='arch',
                                desktop=['xvfb'], kernel='linux', suite='same')

                change = lab.compare(run(100), run(116))['app']
                self.assertIn('warning', change)
                self.assertFalse(change['regression'])
