"""Validate Win32, WinForms and WPF with generated GUI programs on a private display."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_transom import T, World
import lab_documents
import lab_native
from virtual_display import window_tree


FRAMEWORKS = {'win32': 'Transom Win32', 'winforms': 'Transom WinForms', 'wpf': 'Transom WPF'}


def compile_app(runtime, app, kind):
    output = app.home / (kind + '.exe')
    if kind == 'win32':
        subprocess.run(['x86_64-w64-mingw32-gcc', HERE / 'framework.c', '-o', output,
                        '-mwindows', '-lgdi32'], check=True, timeout=60)
        return
    # The compiler and GAC belong to the shipped Wine runtime. A native Linux
    # Mono installation or .NET SDK cannot accidentally supply a missing assembly.
    compiler = next(runtime.glob('share/wine/mono/*/lib/mono/4.5/mcs.exe'), None)
    if not compiler:
        raise FileNotFoundError('Wine Mono compiler unavailable')
    mono = compiler.parents[1]
    references = (['PresentationFramework', 'PresentationCore', 'WindowsBase', 'System.Xaml']
                  if kind == 'wpf' else ['System.Windows.Forms', 'System.Drawing'])
    options = ['-noconfig', '-platform:x64', '-target:winexe', '-out:' + output.name]
    if kind == 'wpf':
        options.append('-define:WPF')
    for name in ['System', 'System.Core', *references]:
        assembly = next(mono.glob('gac/' + name + '/*/' + name + '.dll'), None)
        if not assembly:
            raise FileNotFoundError('Missing assembly ' + name)
        options.append('-r:Z:' + str(assembly).replace('/', '\\'))
    shutil.copyfile(HERE / 'framework.cs', app.home / 'framework.cs')
    line = 'cd "$HOME" && ' + shlex.join(['timeout', '60', 'wine', str(compiler), *options, 'framework.cs'])
    if T.sandbox(app, line, work=False) or not output.is_file():
        raise RuntimeError('C# compilation failed')


def exercise(world, app, kind, backend, row):
    env = dict(os.environ, XDG_RUNTIME_DIR=str(world.run))
    native = backend == 'wayland'
    send = lab_native.send if native else lab_documents.keys
    title = FRAMEWORKS[kind]
    stage = lab_native.nested(world.run, env) if native else nullcontext()
    settings = {'display': backend}
    if kind == 'wpf':
        settings['wpf_rendering'] = row['wpf_rendering']
    app.save(dict(app.conf, desktop=settings, env={'WAYLAND_DEBUG': '1'} if native else {}))
    log = app.dir / 'last-run.log'
    log.unlink(missing_ok=True)
    with (stage as socket, patch.dict(os.environ, {'WAYLAND_DISPLAY': socket} if native else {}),
          ThreadPoolExecutor(1) as pool):
        task = pool.submit(T.sandbox, app, f'timeout 90 wine "$HOME/{kind}.exe"', work=False)

        def wait(predicate, step, timeout):
            until = time.monotonic() + timeout
            while time.monotonic() < until:
                if task.done():
                    raise RuntimeError('process exited before ' + step)
                if predicate():
                    row['passed'].append(step)
                    return
                time.sleep(.15)
            if step in ('paint', 'edit_repaint'):
                from PIL import ImageGrab
                image = ImageGrab.grab(xdisplay=env['DISPLAY']).convert('RGB')
                print(sorted(image.getcolors(image.width * image.height), reverse=True)[:10], file=sys.stderr)
            raise RuntimeError('timed out waiting for ' + step)

        def visible(expected=title):
            if not native:
                return expected in window_tree(env)
            trace = T.read_log(app) if log.is_file() else ''
            return ('.set_app_id("transom-demo.demo")' in trace and '.attach(wl_buffer' in trace
                    and lab_native.title_matches(trace, expected) and title not in window_tree(env))

        try:
            wait(visible, 'window', 45)
            wait(lambda: lab_documents.rendered(env, (25, 165, 143)), 'paint', 12)
            if kind == 'wpf':
                # Both input helpers focus the private display target. Wait for
                # the actual WPF edit control to acknowledge keyboard focus.
                send(env, title, 'getwindowfocus')
                wait(lambda: visible(title + ' ready'), 'keyboard_focus', 12)
            send(env, title, 'type', '--delay', '75', 'transom42')
            wait(lambda: lab_documents.rendered(env, (191, 70, 64)), 'edit_repaint', 12)
            send(env, title, 'key', 'Escape')
            rc = task.result(timeout=25)
            if rc != 0:
                raise RuntimeError(f'unclean exit ({rc})')
            row['passed'].append('close')
        finally:
            if not task.done():
                T.send_line(app, 'wineserver -k')


def probe(runtime, kinds, backends, wpf_rendering):
    result = {'build': T.runtimes.identity(runtime), 'results': []}
    owner = unittest.TestCase()
    world = World(owner)
    app = world.app(network=False)
    (app.prefix / 'system.reg').unlink()
    try:
        with patch.object(T, 'RUNTIME', runtime):
            for kind in kinds:
                app.save(dict(app.conf, desktop={'display': 'x11'}, env={}))
                error = None
                try:
                    compile_app(runtime, app, kind)
                except (OSError, RuntimeError, subprocess.SubprocessError, SystemExit) as exc:
                    error = exc
                for backend in backends:
                    row = dict(framework=kind, backend=backend, passed=[])
                    if kind == 'wpf':
                        row['wpf_rendering'] = wpf_rendering or ('software' if backend == 'x11' else 'system')
                    result['results'].append(row)
                    try:
                        if error:
                            raise error
                        row['passed'].append('compile')
                        exercise(world, app, kind, backend, row)
                        row['status'] = 'passed'
                    except (RuntimeError, OSError, ImportError, subprocess.SubprocessError, SystemExit) as exc:
                        row['status'] = 'blocked' if isinstance(exc, (FileNotFoundError, ImportError)) else 'failed'
                        row['error'] = str(exc) or type(exc).__name__
                        if (app.dir / 'last-run.log').is_file():
                            print(T.read_log(app)[-1600:], file=sys.stderr)
                    print(json.dumps(row), flush=True)
    finally:
        owner.doCleanups()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('--framework', action='append', choices=FRAMEWORKS)
    parser.add_argument('--display', action='append', choices=('x11', 'wayland'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--wpf-rendering', choices=('system', 'software'),
                        help='defaults to software on X11 and system on native Wayland')
    args = parser.parse_args()
    if not shutil.which('Xvfb'):
        parser.error('a private Xvfb display is required')
    result = probe(args.runtime.resolve(), args.framework or FRAMEWORKS,
                   args.display or ['x11', 'wayland'], args.wpf_rendering)
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + '\n')
    return int(any(row['status'] != 'passed' for row in result['results']))


if __name__ == '__main__':
    sys.exit(main())
