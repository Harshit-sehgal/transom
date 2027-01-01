"""Exercise real Wayland clients with input sent only to the lab's nested compositor."""
from contextlib import contextmanager
import os
import re
import subprocess

import lab_documents
import lab_expanded
from lab_documents import wait_for
from virtual_display import compositor, window_tree


def host(env):
    result = {**os.environ, **env}
    for key in ('XAUTHORITY', 'WAYLAND_DISPLAY', 'WAYLAND_SOCKET', 'DBUS_SESSION_BUS_ADDRESS'):
        result.pop(key, None)
    return result


@contextmanager
def nested(run, env, backend='weston'):
    """Xvfb hosts only the compositor. The application receives its native socket and no X display."""
    if backend != 'weston':
        with compositor(run, backend, screen=env['DISPLAY']) as name:
            yield name
        return
    run.chmod(0o700)
    socket = 'transom-native'
    proc = subprocess.Popen(['weston', '--backend=x11-backend.so', '--shell=kiosk-shell.so',
                             '--use-pixman', '--width=1280', '--height=800', '--idle-time=0',
                             '--no-config', '--socket=' + socket], env=host(env))
    try:
        def ready():
            if proc.poll() is not None:
                raise RuntimeError('nested Weston exited')
            return (run / socket).is_socket()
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


def send(env, title, *commands):
    # Focus XTEST on the nested compositor only. Never target an existing desktop.
    private = host(env)
    tree = window_tree(private)
    targets = re.findall(r'^\s*(0x[0-9a-f]+) "(?:Weston Compositor|KDE Wayland Compositor|mutter)', tree, re.M)
    if len(targets) != 1:
        raise RuntimeError('expected exactly one nested compositor')
    subprocess.run(['xdotool', 'windowfocus', targets[0], *commands], env=private, timeout=10, check=True)


def title_matches(trace, title):
    # A cancelled modal must stop matching. Object numbers are connection-local
    # and Wine can reuse them after a destroy, including in helper processes.
    visible = {}
    # A title can contain control characters (BowPad's save prompt even
    # contains embedded line breaks). Match the event and its title prefix
    # without requiring the closing delimiter on the same physical line.
    for line in trace.split('\n'):
        if 'xdg_toplevel' not in line:
            continue
        event = re.search(r'xdg_toplevel[#@](\d+)\.(set_title|destroy)\((.*)', line)
        if not event:
            continue
        pid = re.search(r'\{([^}]+)\}', line)
        key = (pid[1] if pid else '', event[1])
        visible.pop(key, None)
        if event[2] == 'set_title':
            visible[key] = event[3].removesuffix(')').strip('"')
    return bool(visible) and title in next(reversed(visible.values()))


def focused_dialog(trace, title):
    """Resolve the keyboard's wl_surface back to the titled xdg_toplevel."""
    surfaces, windows, titles = {}, {}, {}
    focused = None
    for line in trace.split('\n'):
        if 'xdg_' not in line and 'wl_keyboard' not in line:
            continue
        owner = re.search(r'\{([^}]+)\}', line)
        client = owner[1] if owner else ''
        if m := re.search(r'get_xdg_surface\(new id xdg_surface[#@](\d+), wl_surface[#@](\d+)', line):
            surfaces[client, m[1]] = client, m[2]
        elif m := re.search(r'xdg_surface[#@](\d+)\.get_toplevel\(new id xdg_toplevel[#@](\d+)', line):
            key = client, m[2]
            windows[key] = surfaces.get((client, m[1]))
            titles.pop(key, None)
        elif m := re.search(r'xdg_toplevel[#@](\d+)\.set_title\("(.*)', line):
            titles[client, m[1]] = m[2]
        elif m := re.search(r'xdg_toplevel[#@](\d+)\.destroy\(', line):
            titles.pop((client, m[1]), None)
        elif m := re.search(r'wl_keyboard[#@]\d+\.(enter|leave)\(\d+, wl_surface[#@](\d+)', line):
            surface = client, m[2]
            if m[1] == 'enter':
                focused = surface
            elif focused == surface:
                focused = None
    return focused is not None and any(title in text and windows.get(key) == focused for key, text in titles.items())


SPRITE = ((52, 86, 120), (196, 63, 77))


def prepare(name, home, attempt):
    if name in ('libresprite', 'nomacs'):
        from PIL import Image
        image = Image.new('RGB', (640, 480), SPRITE[0])
        image.paste(SPRITE[1], (320, 0, 640, 480))
        image.save(home / 'Downloads' / f'sprite {attempt}.png')

    if name == 'autohotkey':
        script = home / 'Downloads' / f'example {attempt}.ahk'
        # Wine's standalone tray can take focus after the dialog maps on Mutter.
        # Only this generated dialog test opts out. tests/tray.py exercises the tray.
        script.write_text('#NoTrayIcon\n' + script.read_text() +
                          'FileAppend "dismissed", A_ScriptDir "\\ack.txt"\n')


def exercise(name, home, attempt, start, env, window, launch, *, app=None):
    folder = home / 'Downloads'

    def focused(title):
        return focused_dialog((app / 'last-run.log').read_text(errors='replace'), title)

    if name == 'notepadpp':
        lab_documents.edit(env, home, attempt, launch, window, send)
    elif name == 'sumatrapdf':
        lab_documents.render(env, home, attempt, start, window, send)
    elif name == 'winmerge':
        lab_expanded.diff(home, attempt, start)
    elif name == 'vlc':
        lab_expanded.playback(env, home, attempt, start, window)
    elif name == 'libreoffice':
        lab_expanded.writer(env, home, attempt, start, window, send)
    elif name == 'keepass':
        lab_expanded.database(env, home, None, attempt, start, window)
    elif name in ('doublecmd', '7zip'):
        send(env, '', 'key', 'F7')
        # On KWin the title can be published before the keyboard enters
        # the dialog. A premature Ctrl+A can leave the default name intact.
        wait_for(lambda: focused('Create'),
                 'new folder dialog did not receive keyboard focus')
        send(env, '', 'key', '--delay', '80', 'ctrl+a', 'd', 'e', 'm', 'o', 'Return')
        wait_for(lambda: (folder / 'demo').is_dir(), 'directory not created in shared folder')
    elif name == 'qalculate-qt':
        path = app / 'prefix/drive_c/app/qalculate/user/qalculate-qt.cfg'
        # This first-run prompt also contains "Qalculate!" in its title.
        # A forced stop during the X11 probe can leave it unanswered.
        prompt = 'Allow multiple instances?'
        if window(prompt):
            send(env, '', 'key', 'Return')
        wait_for(lambda: window('Qalculate!') and not window(prompt), 'calculator not ready')
        number = attempt + 10
        send(env, '', 'key', '--delay', '120', 'ctrl+a', *str(number), 'plus', '3', 'Return')
        # Computation is asynchronous. Allow it to complete before asking
        # the compositor to close the window and flush the on-disk history.
        send(env, '', 'sleep', '1', 'key', 'alt+F4')

        def history():
            if not path.is_file():
                return False
            lines = path.read_text(errors='replace').splitlines()
            return (f'history_expression={number}+3' in lines and
                    f'history_result={number+3}' in [re.sub('<[^>]+>', '', line) for line in lines])
        wait_for(history, 'calculation missing from saved history')
    elif name == 'sqlitebrowser':
        path = folder / f'items {attempt}.sqlite'
        original = path.read_bytes()
        # The pinned build may warn about an unavailable font on first use.
        if not window(path.name):
            send(env, '', 'key', 'Return')
        wait_for(lambda: window(path.name), 'SQLite database not selected')
        send(env, '', 'key', 'ctrl+o')
        wait_for(lambda: window('Choose a database file'), 'database picker missing')
        send(env, '', 'key', 'Escape')
        wait_for(lambda: window(path.name), 'database was not restored on cancel')
        if path.read_bytes() != original:
            raise RuntimeError('database changed on cancel')
    elif name == 'windirstat':
        # Decline the initial elevation suggestion. Wait past the 'Scanning'
        # title for the selected directory's final name.
        if not window('WinDirStat 2.'):
            send(env, '', 'key', 'Escape')
        wait_for(lambda: window('Downloads') and not window('Scanning'), 'disk scan did not finish')
        if (folder / f'sample {attempt}.txt').read_text() != 'sample':
            raise RuntimeError('scan modified the input')
    elif name in ('putty', 'caesium', 'melonds', 'grepwin', 'keepassxc', 'peazip'):
        if name == 'keepassxc' and window('Check for updates'):
            send(env, '', 'key', 'Escape')
        shortcut, dialog, parent = {
            'putty': ('alt+a', 'About PuTTY', 'PuTTY Configuration'),
            'caesium': ('ctrl+o', 'Import files', 'Caesium Image Compressor'),
            'melonds': ('ctrl+o', 'Open DS ROM', 'melonDS'),
            'grepwin': ('F1', 'grepWin help', 'grepWin :'),
            'keepassxc': ('ctrl+o', 'Open database', 'KeePassXC'),
            'peazip': ('ctrl+shift+n', 'Folder name', 'Downloads'),
        }[name]
        wait_for(lambda: focused(parent), 'main window missing')
        for _ in range(2):
            send(env, '', 'key', shortcut)
            wait_for(lambda: focused(dialog), 'dialog did not appear')
            send(env, '', 'key', 'alt+F4' if name == 'grepwin' else 'Escape')
            wait_for(lambda: focused(parent), 'dialog did not return to the owner')
    elif name == 'autohotkey':
        wait_for(lambda: focused(f'Transom dialog {attempt}'), 'dialog did not receive keyboard focus')
        send(env, '', 'key', 'Return')
        ack = folder / 'ack.txt'
        wait_for(lambda: ack.exists() and ack.read_bytes() == b'dismissed', 'dialog acknowledgement missing')
    elif name in ('libresprite', 'nomacs'):
        if name == 'nomacs' and window('Welcome'):
            send(env, '', 'key', 'Escape')
        path = folder / f'sprite {attempt}.png'
        wait_for(lambda: window(path.name), 'sprite document not selected')
        from PIL import ImageGrab

        def rendered():
            image = ImageGrab.grab(xdisplay=env['DISPLAY']).convert('RGB')
            counts = {colour: n for n, colour in image.getcolors(image.width * image.height)}
            return all(counts.get(colour, 0) > 4096 for colour in SPRITE)

        wait_for(rendered, 'sprite pixels were not displayed')
    elif name in ('notepad4', 'litexl', 'bowpad', 'gvim', 'notepad3', 'textadept'):
        path = folder / f'letter {attempt}.txt'
        wait_for(lambda: window(path.name), 'editor document not selected')
        if name == 'gvim':
            keys = ['Escape', 'g', 'g', 'A', 't', 'e', 's', 't', 'Escape', 'colon', 'w', 'Return']
        else:
            keys = ['ctrl+Home', 'End', 't', 'e', 's', 't', 'ctrl+s']
        if name == 'bowpad':
            # The portable build lacks its ribbon shortcuts under Wine. Exercise
            # the Save button in the close prompt and verify a clean exit.
            send(env, '', 'key', '--delay', '80', *keys[:-1], 'alt+F4')
            wait_for(lambda: window('BowPad') and not window(path.name), 'no BowPad save prompt')
            send(env, '', 'key', 'Return')
        else:
            send(env, '', 'key', '--delay', '80', *keys)
        expected = f'sample {attempt}test\n'.encode()
        wait_for(lambda: path.is_file() and path.read_bytes() == expected, 'editor did not save expected bytes')
    else:
        raise ValueError(f'no interactive Wayland workflow for {name}')
