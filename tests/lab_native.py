"""Exercise real Wayland clients with input sent only to the lab's nested compositor."""
from contextlib import contextmanager
import os
import re
import subprocess

import lab_documents
import lab_expanded
from lab_documents import wait_for
from virtual_display import compositor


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
    tree = subprocess.check_output(['xwininfo', '-root', '-tree'], env=private, timeout=5, text=True)
    targets = re.findall(r'^\s*(0x[0-9a-f]+) "(?:Weston Compositor|KDE Wayland Compositor|mutter)', tree, re.M)
    if len(targets) != 1:
        raise RuntimeError('expected exactly one nested compositor')
    subprocess.run(['xdotool', 'windowfocus', targets[0], *commands], env=private, timeout=10, check=True)


def title_matches(trace, title):
    titles = re.findall(r'xdg_toplevel[#@]\d+\.set_title\("([^\n]*)', trace)
    return bool(titles) and title in titles[-1]


SPRITE = ((52, 86, 120), (196, 63, 77))


def prepare(name, home, attempt):
    if name == 'libresprite':
        from PIL import Image
        image = Image.new('RGB', (640, 480), SPRITE[0])
        image.paste(SPRITE[1], (320, 0, 640, 480))
        image.save(home / 'Downloads' / f'sprite {attempt}.png')

    if name == 'autohotkey':
        script = home / 'Downloads' / f'example {attempt}.ahk'
        with script.open('a') as f:
            f.write('FileAppend "dismissed", A_ScriptDir "\\ack.txt"\n')


def exercise(name, home, attempt, start, env, window, launch):
    folder = home / 'Downloads'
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
    elif name == 'autohotkey':
        wait_for(lambda: window(f'Transom dialog {attempt}'), 'dialog did not open')
        send(env, '', 'key', 'Return')
        ack = folder / 'ack.txt'
        wait_for(lambda: ack.exists() and ack.read_bytes() == b'dismissed', 'dialog acknowledgement missing')
    elif name == 'libresprite':
        path = folder / f'sprite {attempt}.png'
        wait_for(lambda: window(path.name), 'sprite document not selected')
        from PIL import ImageGrab

        def rendered():
            image = ImageGrab.grab(xdisplay=env['DISPLAY']).convert('RGB')
            counts = {colour: n for n, colour in image.getcolors(image.width * image.height)}
            return all(counts.get(colour, 0) > 4096 for colour in SPRITE)

        wait_for(rendered, 'sprite pixels were not displayed')
    elif name in ('notepad4', 'litexl', 'bowpad', 'gvim'):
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
