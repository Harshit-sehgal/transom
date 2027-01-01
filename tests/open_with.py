"""Run with python3 -I tests/open_with.py RUNTIME. Needs MinGW, Xvfb, xwininfo and gio."""
from contextlib import contextmanager, suppress
from pathlib import Path
import json
import re
import subprocess
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))


def notepad_trace(log):
    # A worker may have loaded only DLLs. Match the thread field, never the PID.
    threads = {int(t, 16) for t in re.findall(r'wine: Unhandled[^\n]*\(thread ([0-9a-f]+)\)', log, re.I)}
    lines = []
    for line in log.splitlines():
        if ':trace:loaddll:' in line and '.exe"' not in line.lower():
            match = re.search(r'\b[0-9a-f]+:([0-9a-f]+):trace:loaddll:', line, re.I)
            if not match or int(match[1], 16) not in threads:
                continue
        lines.append(line)
    return '\n'.join(lines)


@contextmanager
def notepad_session(read_log):
    snapshot = ''

    def wait_for(check, timeout=60):
        nonlocal snapshot
        deadline = time.monotonic() + timeout
        while True:
            done = check()
            snapshot = read_log()
            if 'wine: Unhandled' in snapshot:
                raise AssertionError('Unhandled Wine exception')
            if 'Failed to start RpcSs service' in snapshot or 'service L"RpcSs" failed to start' in snapshot:
                raise AssertionError('RpcSs failed to start')
            if not done and time.monotonic() > deadline:
                raise AssertionError('Timed out waiting for Notepad')
            snapshot = ''
            if done:
                return
            time.sleep(.2)

    try:
        yield wait_for
    except Exception as error:
        # Keep the failing poll. A launch or window query may also fail between polls.
        with suppress(OSError):
            snapshot = snapshot or read_log()
        if 'wine: Unhandled' in snapshot:
            # Wine logs the fault before WineDbg attaches. Give it time to print
            # the stack and module list. Never replace a fault with a new session.
            deadline = time.monotonic() + 3
            with suppress(OSError):
                while 'System information:' not in snapshot and time.monotonic() < deadline:
                    time.sleep(.1)
                    current = read_log()
                    if not current.startswith(snapshot):
                        break
                    snapshot = current
        if snapshot:
            error.add_note(notepad_trace(snapshot))
        raise


class NotepadDiagnostics(unittest.TestCase):
    def test_fault_on_worker_at_shutdown(self):
        exe = '0170:0172:trace:loaddll:build_module Loaded L"helper.exe" at 00007FF72A7F0000: builtin'
        worker = '0170:0174:trace:loaddll:build_module Loaded L"worker.dll" at 00007FF700000000: builtin'
        other = '0174:0178:trace:loaddll:build_module Loaded L"other.dll" at 00007FF710000000: builtin'
        fault = 'wine: Unhandled page fault on execute access to 00007FF72A7F3BC0 (thread 0174), starting debugger...'
        error = '018c:err:ole:start_rpcss Failed to start RpcSs service'
        # A new session can truncate last-run.log after the failing poll.
        logs = iter(['\n'.join([exe, other, worker, fault, error]), ''])
        with self.assertRaisesRegex(AssertionError, 'Unhandled Wine exception') as caught:
            with notepad_session(lambda: next(logs)) as wait_for:
                wait_for(lambda: True)
        self.assertEqual(caught.exception.__notes__, ['\n'.join([exe, worker, fault, error])])

    def test_late_debugger_output(self):
        fault = 'wine: Unhandled page fault (thread 0174), starting debugger...'
        partial = fault + '\nWineDbg attached to pid 0170'
        full = partial + '\nBacktrace:\n  1 in helper\nModules:\nThreads:\nSystem information:'
        read = mock.Mock(side_effect=[fault, partial, full])
        with mock.patch.object(time, 'sleep'), self.assertRaisesRegex(AssertionError, 'Unhandled Wine exception') as caught:
            with notepad_session(read) as wait_for:
                wait_for(lambda: True)
        self.assertEqual(caught.exception.__notes__, [full])

    def test_log_disappears_after_exception(self):
        fault = 'wine: Unhandled exception (thread 0174), starting debugger...'
        read = mock.Mock(side_effect=[fault, FileNotFoundError()])
        with mock.patch.object(time, 'sleep'), self.assertRaisesRegex(AssertionError, 'Unhandled Wine exception') as caught:
            with notepad_session(read) as wait_for:
                wait_for(lambda: False)
        self.assertEqual(caught.exception.__notes__, [fault])

    def test_rpcss_start_and_open(self):
        for line in ('018c:err:ole:start_rpcss Failed to start RpcSs service',
                     '011c:err:service:process_send_start_message service L"RpcSs" failed to start'):
            with self.subTest(line=line), self.assertRaisesRegex(AssertionError, 'RpcSs failed to start'):
                with notepad_session(lambda: line) as wait_for:
                    wait_for(lambda: True)
        with notepad_session(lambda: '018c:err:ole:start_rpcss Failed to open RpcSs service') as wait_for:
            wait_for(lambda: True)

    def test_early_error_keeps_trace(self):
        failure = OSError('launch failed')
        fault = 'wine: Unhandled page fault (thread 0174), starting debugger...'
        # No debugger output arrives before the deadline.
        with mock.patch.object(time, 'monotonic', side_effect=[0, 4]), self.assertRaises(OSError) as caught:
            with notepad_session(lambda: fault):
                raise failure
        self.assertIs(caught.exception, failure)
        self.assertEqual(failure.__notes__, [fault])


class DialogTest(unittest.TestCase):
    def test_open_with_while_running(self):
        self.open_with(remember=False)

    def test_open_remembered_while_running(self):
        self.open_with(remember=True)

    def test_staged_replacement_without_portal(self):
        from test_transom import T, World

        w = World(self)
        T.RUNTIME.rename(w.root / 'fake')
        T.RUNTIME.symlink_to(runtime)
        app = w.app(entries={'editor': dict(title='Editor', exe=r'C:\stage.exe')}, downloads=False)
        (app.prefix / 'system.reg').unlink()
        subprocess.run(['x86_64-w64-mingw32-gcc', '-municode', Path(__file__).with_name('stage.c'),
                        '-o', app.prefix / 'drive_c/stage.exe'], check=True)
        project = w.home / 'Private'
        project.mkdir()
        source = project / "Résumé #2.txt"
        neighbor = project / 'neighbor.txt'
        source.write_bytes(b'original')
        neighbor.write_bytes(b'private')
        result = w.cli('documents', 'stage', app.name, source, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        row, = json.loads(w.cli('documents', 'pending').stdout)
        self.assertEqual(row['files'], [source.name])
        self.assertEqual(source.read_bytes(), b'original')
        self.assertEqual(neighbor.read_bytes(), b'private')
        output = project / 'recovered.txt'
        result = w.cli('documents', 'recover', row['id'], output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_bytes(), b'saved from Wine', T.read_log(app))

    def open_with(self, remember):
        from test_transom import T, World
        from virtual_display import window_tree

        w = World(self)
        T.RUNTIME.rename(w.root / 'fake')
        T.RUNTIME.symlink_to(runtime)
        # A helper can crash on exit while both Notepad windows appear to
        # work. Keep the executable, load address and thread ID for triage.
        app = w.app(entries={'notepad': dict(title='Notepad', exe=r'C:\windows\system32\notepad.exe')},
                    env={'WINEDEBUG': '-all,err+all,+pid,+tid,+loaddll'})
        (app.prefix / 'system.reg').unlink()
        # This fresh prefix skips Transom's usual setup.reg. Let WineDbg print
        # its backtrace instead of waiting for a click on the private display.
        with (app.prefix / 'user.reg').open('x') as registry:
            registry.write('WINE REGISTRY Version 2\n\n[Software\\\\Wine\\\\WineDbg]\n'
                           '"ShowCrashDialog"=dword:00000000\n')
        shared = w.home / 'Work files'
        shared.mkdir()
        first = w.home / 'Downloads/first.txt'
        second = shared / "Mélanie's file #2.txt"
        first.write_text('first document')
        second.write_text('second document')
        exe = app.home / 'test-notepad.exe'
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_name('notepad.c'), '-o', exe], check=True)

        def cli(*args):
            result = w.cli(*args, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)

        # Register a pre-existing default handler inside this disposable XDG home.
        menu = w.home / '.local/share/applications'
        menu.mkdir(parents=True)
        w.env.update(TRANSOM_MENU=str(menu), XDG_DATA_DIRS='/usr/share', LC_ALL='C.UTF-8')
        (menu / 'original.desktop').write_text('[Desktop Entry]\nName=Original\nType=Application\n'
                                               'Exec=/usr/bin/true %U\nMimeType=text/plain;\n')
        (w.home / '.config/mimeapps.list').write_text('[Default Applications]\ntext/plain=original.desktop\n')
        entry = menu / 'transom-demo.notepad.desktop'

        def handlers():
            return subprocess.check_output(['gio', 'mime', 'text/plain'], env=w.env, text=True)

        def launch(path):
            subprocess.run(['gio', 'launch', entry, path.as_uri()], env=w.env, check=True, timeout=10)

        def stop():
            if (app.inside / 'pid').exists():
                w.cli('stop', app.name)

        if remember:
            cli('documents', 'remember', app.name, 'rw', str(second))
        else:
            cli('permissions', 'grant', app.name, str(shared))
        cli('desktop', 'associate', app.name, 'text/plain')
        listing = handlers()
        self.assertIn('original.desktop', listing.splitlines()[0])
        self.assertIn(entry.name, listing)
        self.addCleanup(stop)
        log = app.dir / 'last-run.log'
        with notepad_session(lambda: T.read_log(app) if log.is_file() else '') as wait_for:
            launch(first)
            wait_for(lambda: 'first.txt' in window_tree(w.env))
            launch(second)
            cli('exec', app.name, str(exe))
            wait_for(lambda: not (app.inside / 'pid').exists())
            self.assertTrue(log.is_file())
            self.assertEqual(first.read_text(), 'first document')
            self.assertEqual(second.read_text(encoding='utf-8-sig'), 'saved from Notepad')
            # gio returns on activation. The session result is written before the PID is removed.
            self.assertEqual(json.loads((app.dir / 'session-result.json').read_text())['failure'], '')
        if remember:
            self.assertEqual(json.loads(w.cli('documents', 'list', app.name).stdout),
                             [dict(path=str(second), access='rw', status='active')])
            cli('documents', 'revoke', app.name, str(second))
            self.assertEqual(json.loads(w.cli('documents', 'list', app.name).stdout), [])
        cli('remove', app.name, '--yes')
        self.assertFalse(entry.exists())
        self.assertNotIn(entry.name, handlers())
        self.assertIn('original.desktop', handlers().splitlines()[0])


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
