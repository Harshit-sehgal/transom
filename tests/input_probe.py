"""Verify keymap translation and focus transfers between two Win32 EDIT controls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lab_native
from lab_documents import wait_for
from test_transom import T, World
from virtual_display import window_tree


TITLES = {'A': 'Transom Input A', 'B': 'Transom Input B'}
COLORS = {'A': (25, 165, 143), 'B': (191, 70, 64)}
LAYOUTS = {'us': ('y[', 'Y'), 'de': ('zü', 'Z')}

# X11 evdev keycodes for physical positions. Both layouts receive the same
# codes so the check cannot pass by asking XTEST for a particular character.
Y_POSITION = 29
LEFT_BRACKET_POSITION = 34
LEFT_SHIFT = 50
END = 115
A_POSITION = 38
ESCAPE = 9
RIGHT_WIN = 134
RIGHT_ALT = 108
APOSTROPHE = 48
DEAD_ACUTE_DE = 21
Q_POSITION = 24
E_POSITION = 26


@contextmanager
def keyboard(display):
    xlib = ctypes.CDLL('libX11.so.6')
    xtest = ctypes.CDLL('libXtst.so.6')
    display_ptr = ctypes.c_void_p
    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XOpenDisplay.restype = display_ptr
    xlib.XCloseDisplay.argtypes = [display_ptr]
    xlib.XSync.argtypes = [display_ptr, ctypes.c_int]
    xtest.XTestFakeKeyEvent.argtypes = [display_ptr, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    conn = xlib.XOpenDisplay(display.encode())
    if not conn:
        raise RuntimeError('cannot open the private XTEST display')
    try:
        def send(*chords):
            for chord in chords:
                for keys, pressed in ((chord, True), (reversed(chord), False)):
                    for key in keys:
                        if not xtest.XTestFakeKeyEvent(conn, key, pressed, 35):
                            raise RuntimeError(f'XTEST did not send keycode {key}')
            xlib.XSync(conn, False)
        yield send
    finally:
        xlib.XCloseDisplay(conn)


@contextmanager
def nested_desktop(world, env, layout):
    # The desktop shell can switch between two simultaneously mapped windows.
    # Use the private X server's keymap, with the same layout in Weston's config.
    world.run.chmod(0o700)
    config = world.root / 'weston.ini'
    config.write_text('[keyboard]\nrepeat-rate=0\nkeymap_model=pc105\nkeymap_options=compose:rwin\nkeymap_layout=' + layout +
                      '\n[shell]\nbinding-modifier=alt\nanimation=none\nclose-animation=none\nstartup-animation=none\n')
    socket = 'transom-input'
    proc = subprocess.Popen(['weston', '--backend=x11-backend.so', '--shell=desktop-shell.so',
                             '--use-pixman', '--width=1280', '--height=800', '--idle-time=0',
                             '--config=' + str(config), '--socket=' + socket], env=env)
    try:
        def ready():
            if proc.poll() is not None:
                raise RuntimeError('nested Weston exited before creating a display')
            return (world.run / socket).is_socket()
        wait_for(ready, 'nested Weston startup timed out')
        yield socket
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def exposed_point(display, color):
    """Find a solid patch of a window's client area in the nested desktop."""
    from PIL import ImageGrab
    image = ImageGrab.grab(xdisplay=display).convert('RGB')
    pixels = image.load()
    samples = ((0, 0), (-5, -5), (5, -5), (-5, 5), (5, 5))
    points = [(x, y) for y in range(8, image.height - 8, 8) for x in range(8, image.width - 8, 8)
              if all(pixels[x + dx, y + dy] == color for dx, dy in samples)]
    return points[len(points) // 2] if points else None


def exercise(world, app, send, env, backend, layout, row):
    native = backend == 'wayland'
    stage = nested_desktop(world, env, layout) if native else nullcontext()
    settings = {'WAYLAND_DEBUG': '1'} if native else {}
    app.save(dict(app.conf, desktop={'display': backend}, env=settings))
    log = app.dir / 'last-run.log'
    with (stage as socket, patch.dict(os.environ, {'WAYLAND_DISPLAY': socket} if native else {}),
          ThreadPoolExecutor(1) as pool):
        queue_altgr = backend == 'x11' and layout == 'de'
        command = 'timeout 125 wine "$HOME/input_probe.exe"' + (' --queue-altgr' if queue_altgr else '')
        task = pool.submit(T.sandbox, app, command, work=False)

        def trace():
            return T.read_log(app) if log.is_file() else ''

        def state():
            for line in reversed(trace().splitlines()):
                if line.startswith('input-probe\t'):
                    return line.split('\t')[1:]
            return None

        def wait(step, ready, timeout=15):
            until = time.monotonic() + timeout
            while time.monotonic() < until:
                if task.done():
                    raise RuntimeError(f'probe exited before {step} ({task.result()})')
                if ready():
                    row['passed'].append(step)
                    return
                time.sleep(.1)
            raise RuntimeError(f'{step} timed out; last Win32 state {state()}')

        def visible():
            if not state():
                return False
            tree = window_tree(env)
            if not native:
                return all(f'"{title}"' in tree for title in TITLES.values())
            protocol = trace()
            return ('.set_app_id("transom-demo.demo")' in protocol and '.attach(wl_buffer' in protocol
                    and all(f'.set_title("{title}")' in protocol and title not in tree for title in TITLES.values()))

        def focus(window):
            title = TITLES[window]
            if native:
                point = None

                def painted():
                    nonlocal point
                    point = exposed_point(env['DISPLAY'], COLORS[window])
                    return point

                wait_for(painted, f'{title} has no exposed client area')
                x, y = point
                lab_native.send(env, title, 'mousemove', str(x), str(y), 'sleep', '.1', 'click', '1')
            else:
                subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '^' + title + '$',
                                'mousemove', '--window', '%1', '100', '57', 'click', '1'],
                               env=env, check=True, timeout=10)

        def expect(step, window, first, second):
            wait(step, lambda: state() == [window, first, second]
                 and (not native or lab_native.focused_dialog(trace(), TITLES[window])))
            row['observed'][step] = dict(focus=window, first=first, second=second)

        try:
            wait('windows', visible, timeout=45)
            focus('A')
            expect('focus_first', 'A', '', '')
            first, second = LAYOUTS[layout]
            send((Y_POSITION,), (LEFT_BRACKET_POSITION,))
            expect('layout_text', 'A', first, '')
            focus('B')
            expect('focus_second', 'B', first, '')
            send((LEFT_SHIFT, Y_POSITION))
            expect('shifted_text', 'B', first, second)
            if native:
                # Weston consumes Tab. Wine must avoid treating the resulting
                # synthetic Alt release as a request for the system menu.
                lab_native.send(env, TITLES['A'], 'keydown', 'Alt_L', 'sleep', '.25', 'key', 'Tab',
                                'sleep', '.25', 'keyup', 'Alt_L')
            else:
                focus('A')
            expect('focus_return', 'A', first, second)
            send((END,), (A_POSITION,))
            expect('resumed_text', 'A', first + 'a', second)
            if layout == 'us':
                send((RIGHT_WIN,), (APOSTROPHE,), (E_POSITION,))
                expect('composed_text', 'A', first + 'aé', second)
            else:
                send((RIGHT_ALT, Q_POSITION), (RIGHT_ALT, E_POSITION), (DEAD_ACUTE_DE,), (E_POSITION,))
                expect('composed_text', 'A', first + 'a@€é', second)
                if queue_altgr:
                    # The last chord must not apply AltGr to an earlier plain E.
                    send((RIGHT_ALT, Q_POSITION), (E_POSITION,), (RIGHT_ALT, E_POSITION))
                    expect('queued_text', 'A', first + 'a@€é@e€', second)
            send((ESCAPE,))
            status = task.result(timeout=25)
            if status:
                raise RuntimeError(f'unclean exit ({status})')
            if queue_altgr and trace().splitlines().count('input-queued-altgr') != 4:
                raise RuntimeError('queued AltGr sequence was not exercised')
            if native:
                # The German AltGr+E also sends E. Check just the final sequence.
                keys = ('15c', '028', '012') if layout == 'us' else ('00d', '012')
                expected = [code + sign for code in keys for sign in '+-']
                lines = trace().splitlines()
                row['compose_scans'] = {}
                for route in ('key', 'raw'):
                    events = [line.split('\t')[1] for line in lines if line.startswith(f'input-{route}\t')]
                    row['compose_scans'][route] = events[-len(expected):]
                    if row['compose_scans'][route] != expected:
                        raise RuntimeError(f'Compose lost {route} events: {events}')
            row['passed'].append('close')
        finally:
            if not task.done():
                T.send_line(app, 'wineserver -k')


def probe(runtime, backends, layouts):
    result = {'build': T.runtimes.validate(runtime), 'results': []}
    for backend in backends:
        for layout in layouts:
            row = dict(backend=backend, layout=layout, passed=[], observed={})
            result['results'].append(row)
            owner = unittest.TestCase()
            world = World(owner)
            app = world.app(network=False)
            (app.prefix / 'system.reg').unlink()
            env = lab_native.host(world.env)
            try:
                subprocess.run(['x86_64-w64-mingw32-gcc', HERE / 'input_probe.c', '-o', app.home / 'input_probe.exe',
                                '-mwindows', '-Wall', '-Wextra', '-lgdi32'], check=True, timeout=60)
                row['passed'].append('compile')
                subprocess.run(['setxkbmap', '-rules', 'evdev', '-model', 'pc105',
                                '-layout', layout, '-variant', '', '-option', '', '-option', 'compose:rwin'],
                               env=env, check=True, timeout=10)
                with patch.object(T, 'RUNTIME', runtime), keyboard(env['DISPLAY']) as send:
                    exercise(world, app, send, env, backend, layout, row)
                row['status'] = 'passed'
            except (ImportError, OSError, RuntimeError, subprocess.SubprocessError, SystemExit) as error:
                row.update(status='blocked' if isinstance(error, (FileNotFoundError, ImportError)) else 'failed',
                           error=str(error) or type(error).__name__)
                if (app.dir / 'last-run.log').is_file():
                    print(T.read_log(app)[-2000:], file=sys.stderr)
            finally:
                owner.doCleanups()
            print(json.dumps(row, ensure_ascii=False), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('--display', action='append', choices=('x11', 'wayland'))
    parser.add_argument('--layout', action='append', choices=LAYOUTS)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not shutil.which('Xvfb'):
        parser.error('a private Xvfb display is required')
    result = probe(args.runtime.resolve(), args.display or ('x11', 'wayland'), args.layout or LAYOUTS)
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return int(any(row['status'] != 'passed' for row in result['results']))


if __name__ == '__main__':
    sys.exit(main())
