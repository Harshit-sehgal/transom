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
            proc = subprocess.Popen(['Xvfb', '-displayfd', str(write), '-screen', '0', '1280x800x24',
                                     '-nolisten', 'tcp'], pass_fds=(write,))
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
