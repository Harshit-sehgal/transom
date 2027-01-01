"""Drive the chooser on the test's own Xvfb, separate from the Wine display."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import time

from virtual_display import display


def start(stack, root, libexec, bus, running, wait_service):
    directory = root / 'portals'
    directory.mkdir()
    (directory / 'portals.conf').write_text('[preferred]\ndefault=gtk\n')
    (directory / 'gtk.portal').write_text('[portal]\nDBusName=org.freedesktop.impl.portal.desktop.gtk\n'
                                          'Interfaces=org.freedesktop.impl.portal.FileChooser;\nUseIn=gnome\n')
    screen = stack.enter_context(display())
    env = dict(os.environ, DISPLAY=screen, XDG_DESKTOP_PORTAL_DIR=str(directory),
               XDG_CURRENT_DESKTOP='GNOME', XDG_DATA_DIRS='/usr/share', GSETTINGS_BACKEND='memory',
               GDK_BACKEND='x11', NO_AT_BRIDGE='1')
    for exe, service in [('xdg-desktop-portal-gtk', 'org.freedesktop.impl.portal.desktop.gtk'),
                         ('xdg-desktop-portal', 'org.freedesktop.portal.Desktop')]:
        process = stack.enter_context(running(libexec / exe, env=env))
        wait_service(bus, process, service)
    return screen


def drive(screen, flags, targets):
    def x(*args, timeout=8, stderr=None):
        return subprocess.check_output(['xdotool', *args], env=dict(os.environ, DISPLAY=screen),
                                       timeout=timeout, stderr=stderr, text=True).strip()
    pattern = '^Save ' if flags & 1 else '^Open '
    # A transient X window can disappear during enumeration. Retry only the
    # lookup, before focusing or typing, within the original search timeout.
    search = ('search', '--sync', '--onlyvisible', '--name', pattern)
    deadline = time.monotonic() + 8
    try:
        matches = x(*search, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as error:
        print(error.stderr, file=sys.stderr, end='')
        remaining = deadline - time.monotonic()
        if error.returncode != 1 or 'BadWindow' not in error.stderr or remaining <= 0:
            raise
        matches = x(*search, timeout=remaining)
    window = matches.splitlines()[-1]
    x('windowfocus', '--sync', window)
    time.sleep(.35)
    if not targets:
        x('key', 'alt+c')
        return
    path = str(targets[0])
    if flags & 2:
        path = str(targets[0].parent) + '/'
    x('key', 'ctrl+l')
    time.sleep(.15)
    x('key', 'ctrl+a')
    # Keep Unicode and punctuation independent of the virtual keyboard layout.
    env = dict(os.environ, DISPLAY=screen)
    command = ['xclip', '-selection', 'clipboard']
    with subprocess.Popen([*command, '-quiet'], env=env, stdin=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as owner:
        try:
            owner.stdin.write(path.encode())
            owner.stdin.close()
            for _ in range(50):
                data = subprocess.run([*command, '-o'], env=env, capture_output=True, timeout=3)
                if data.returncode == 0 and data.stdout == path.encode():
                    break
                time.sleep(.05)
            else:
                raise RuntimeError('test clipboard did not receive the requested path')
            x('key', 'ctrl+v')
            time.sleep(.25)
        finally:
            owner.terminate()
    time.sleep(.35)
    x('key', 'Return')
    if flags & 2:
        time.sleep(.7)
        x('key', 'ctrl+a', 'Return')


def select(choose, screen, targets, bus, name, flags, suggestion, patterns, stopped):
    with ThreadPoolExecutor(1) as executor:
        keys = executor.submit(drive, screen, flags, targets)
        print("GTK FileChooser", "Cancel" if not targets else {0: "Open", 1: "Save As", 2: "Open multiple"}[flags], flush=True)
        actual = choose(bus, name, flags, suggestion, patterns, stopped)
        keys.result()
    if sorted(actual) != sorted(targets):
        print("Chooser selection differed", actual, targets, flush=True)
        raise ValueError(f'GTK returned unexpected selection: {actual}')
    return actual
