"""Extended workflows, always on an isolated lab Xvfb with disposable files."""
import os
import subprocess
import time


def pdf():
    """Two full-page colour swatches. No fonts, embedded content or network resources."""
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Count 2 /Kids [3 0 R 5 0 R] >>']
    for colour in (b'1 0 0', b'0 0 1'):
        paint = colour + b' rg 0 0 480 640 re f\n'
        objects += [b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 480 640] /Resources << >> /Contents %d 0 R >>'
                    % (len(objects) + 2),
                    b'<< /Length %d >>\nstream\n' % len(paint) + paint + b'endstream']
    data = b'%PDF-1.4\n'
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b'%d 0 obj\n' % i + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    data += b''.join(b'%010d 00000 n \n' % offset for offset in offsets)
    return data + b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref)


def wait_for(predicate, failure):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.1)
    raise RuntimeError(failure)


def keys(env, title, *commands):
    # Use the caller's xdotool install, always pointed at the lab's private display.
    host = {**os.environ, **env}
    host.pop('XAUTHORITY', None)
    subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', title,
                    'windowfocus', '%1', *commands], env=host, check=True, timeout=10)


def rendered(env, colour):
    from PIL import ImageGrab
    image = ImageGrab.grab(xdisplay=env['DISPLAY']).convert('RGB')
    width, height = image.size
    return dict((rgb, count) for count, rgb in image.getcolors(width * height)).get(colour, 0) > width * height // 10


def inputs(name, home, attempt):
    downloads = home / 'Downloads'
    if name == 'notepadpp':
        path = downloads / f'first-{attempt}.txt'
        path.write_bytes(b'unchanged')
    elif name == 'sumatrapdf':
        path = downloads / f'colours-{attempt}.pdf'
        path.write_bytes(pdf())
    else:
        return []
    return ['--', path.as_uri()]


def edit(env, home, attempt, launch, window, send=keys):
    first = home / 'Downloads' / f'first-{attempt}.txt'
    second = home / 'Downloads' / f"Renée's file #{attempt} - second.txt"
    expected = 'café'.encode('utf-8')
    second.write_bytes(expected)
    wait_for(lambda: window(first.name), 'editor did not open first file')
    start = time.monotonic()
    for i in range(2):
        launch(second.as_uri())
        wait_for(lambda: window('second.txt'), 'editor did not show second file')
        if not i:
            elapsed = round(1000 * (time.monotonic() - start))
        # The visible title changes before the edit control takes keyboard focus.
        time.sleep(.3)
        send(env, 'second.txt', 'key', '--delay', '60', 'ctrl+End', 't', 'e', 's', 't', 'ctrl+s')
        expected += b'test'
        wait_for(lambda: second.read_bytes() == expected, 'edited bytes do not match')
        send(env, 'second.txt', 'key', 'ctrl+w')
        wait_for(lambda: window(first.name), 'editor did not return to first file')
    if first.read_bytes() != b'unchanged':
        raise RuntimeError('first file was changed')
    return elapsed


def render(env, home, attempt, start, window, send=keys):
    file = home / 'Downloads' / f'colours-{attempt}.pdf'
    # Sumatra may briefly display an older tab while restoring a session.
    wait_for(lambda: window(file.name), "viewer did not select requested document")
    wait_for(lambda: rendered(env, (255, 0, 0)), 'first page was not rendered')
    elapsed = round(1000 * (time.monotonic() - start))
    send(env, file.name, 'key', 'ctrl+End')
    wait_for(lambda: rendered(env, (0, 0, 255)), 'second page was not rendered')
    if file.read_bytes() != pdf():
        raise RuntimeError('viewer modified PDF')
    return elapsed
