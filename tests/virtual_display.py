"""Each test process owns its X server. Never reuse a desktop or kill another test's display."""
import contextlib
import os
import select
import subprocess
import time


def window_tree(env):
    """A transient window can vanish between XQueryTree and XGetGeometry."""
    for attempt in range(4):
        try:
            return subprocess.check_output(['xwininfo', '-root', '-tree'], env=env, timeout=5,
                                           stderr=subprocess.PIPE, text=True, errors='replace')
        except subprocess.CalledProcessError as error:
            if attempt == 3 or not any(reason in (error.stderr or '') for reason in ('Bad Drawable', 'Bad Window')):
                raise
            time.sleep(.05)


@contextlib.contextmanager
def display():
    read, write = os.pipe()
    with os.fdopen(read, 'rb') as ready:
        try:
            # xwininfo may be the last X client between launches. A reset then
            # can interrupt Wine connecting to the display.
            proc = subprocess.Popen(['Xvfb', '-displayfd', str(write), '-screen', '0', '1280x800x24',
                                     '-noreset', '-nolisten', 'tcp'], pass_fds=(write,))
        finally:
            os.close(write)
        try:
            if not select.select([ready], [], [], 10)[0]:
                raise RuntimeError('Xvfb startup timeout')
            number = ready.readline().strip()
            if not number.isdigit():
                raise RuntimeError('Xvfb did not allocate a display')
            yield ':' + number.decode()
        finally:
            proc.terminate()
            proc.wait()


@contextlib.contextmanager
def weston(run, *, desktop=False):
    """Start a private compositor. Tests never talk to an existing Wayland desktop."""
    run.chmod(0o700)
    name = 'transom-test'
    shell, config = 'kiosk-shell.so', '--no-config'
    if desktop:
        path = run / 'weston-desktop.ini'
        path.write_text('[shell]\nanimation=none\nclose-animation=none\nstartup-animation=none\n')
        shell, config = 'desktop-shell.so', '--config=' + str(path)
    proc = subprocess.Popen(['weston', '--backend=headless-backend.so', '--shell=' + shell,
                             '--socket=' + name, config, '--idle-time=0'],
                            env={**os.environ, 'XDG_RUNTIME_DIR': str(run)})
    try:
        for _ in range(100):
            if (run / name).is_socket():
                yield name
                return
            if proc.poll() is not None:
                break
            time.sleep(.1)
        raise RuntimeError('headless Weston did not start')
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)


@contextlib.contextmanager
def compositor(run, name='weston', *, screen=None):
    """A disposable compositor with a private session bus and settings."""
    import tempfile
    if name == 'weston':
        with weston(run) as socket:
            yield socket
        return
    socket = 'transom-' + name
    if name == 'kwin':
        mode = ['--x11-display', screen, '--width', '1280', '--height', '800'] if screen else ['--virtual']
        command = ['kwin_wayland', *mode, '--no-lockscreen', '--socket', socket]
    elif name == 'mutter':
        mode = ['--nested'] if screen else ['--headless', '--virtual-monitor', '1280x800']
        command = ['mutter', *mode, '--wayland', '--no-x11', '--wayland-display', socket]
        if plugin := os.getenv('TRANSOM_TEST_MUTTER_PLUGIN'):
            command += ['--mutter-plugin', plugin]
    else:
        raise ValueError('unknown compositor')
    run.chmod(0o700)
    if (run / socket).exists():
        raise RuntimeError('test compositor socket is already in use')
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home, XDG_RUNTIME_DIR=str(run), LIBGL_ALWAYS_SOFTWARE='1')
        for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'WAYLAND_SOCKET', 'DBUS_SESSION_BUS_ADDRESS',
                    'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME'):
            env.pop(key, None)
        if screen:
            env['DISPLAY'] = screen
            env.pop('XAUTHORITY', None)
        # Own both child processes so the test can reap them even without
        # a system init in the container. The bus lives outside the app mounts.
        bus = subprocess.Popen(['dbus-daemon', '--session', '--nofork', '--print-address=1'],
                               env=env, stdout=subprocess.PIPE)
        proc = None
        try:
            with bus.stdout:
                if not select.select([bus.stdout], [], [], 5)[0]:
                    raise RuntimeError('private bus startup timed out')
                env['DBUS_SESSION_BUS_ADDRESS'] = bus.stdout.readline().decode().strip()
            if not env['DBUS_SESSION_BUS_ADDRESS']:
                raise RuntimeError('private session bus failed')
            os.mkdir(os.path.join(home, '.config'))
            proc = subprocess.Popen(command, env=env)
            for _ in range(150):
                if proc.poll() is not None:
                    break
                if (run / socket).is_socket():
                    yield socket
                    return
                time.sleep(.1)
            raise RuntimeError(f'{name} did not create a Wayland socket')
        finally:
            for child in (proc, bus):
                if child is not None and child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
