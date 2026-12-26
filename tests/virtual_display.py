"""Each test process owns its X server. Never reuse a desktop or kill another test's display."""
import contextlib
import os
import select
import subprocess


@contextlib.contextmanager
def display():
    read, write = os.pipe()
    with os.fdopen(read, 'rb') as ready:
        try:
            # xwininfo may be the last X client between launches. A reset then
            # replaces the socket while the sandbox is mounting it.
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
def weston(run):
    """Start a private compositor. Tests never talk to an existing Wayland desktop."""
    import time
    run.chmod(0o700)
    name = 'transom-test'
    proc = subprocess.Popen(['weston', '--backend=headless-backend.so', '--shell=kiosk-shell.so',
                             '--socket=' + name, '--no-config', '--idle-time=0'],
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
