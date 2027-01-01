"""Generated local fixtures for the optional Xvfb desktop workflows."""
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from lab_documents import keys, wait_for


def clip():
    """Six seconds of red then blue. Uncompressed 480x320 YUV 4:2:0, two frames/s."""
    data = b'YUV4MPEG2 W480 H320 F2:1 Ip A1:1 C420jpeg\n'
    for y, u, v in [(81, 90, 240), (41, 240, 110)]:
        frame = b'FRAME\n' + bytes([y]) * 153600 + bytes([u]) * 38400 + bytes([v]) * 38400
        data += frame * 6
    return data


def comparison(attempt):
    return [f'common\n{side} {attempt}\nend\n'.encode() for side in ('left', 'right')]


def inputs(name, home, app, attempt):
    folder = home / 'Downloads'
    if name == 'libreoffice':
        path = folder / 'letter.odt'
        if not attempt:
            document(path)
        return ['libreoffice-writer', '--', '--norestore', '--nofirststartwizard', '--nologo', path.as_uri()]
    if name == 'keepass':
        reopen = ['-pw:' + DEMO, (folder / 'demo.kdbx').as_uri()] if attempt else []
        return ['--', '-noauto', *reopen]
    if name == 'winmerge':
        paths = [folder / f'{side}-{attempt}.txt' for side in ('left', 'right')]
        for path, content in zip(paths, comparison(attempt)):
            path.write_bytes(content)
        report = app / 'home/Downloads' / f'diff-{attempt}.html'
        return ['--', *(path.as_uri() for path in paths), '/or', 'Z:' + str(report).replace('/', '\\')]
    if name == 'vlc':
        video = folder / f'clip-{attempt}.y4m'
        video.write_bytes(clip())
        return ['--', '--no-qt-privacy-ask', '--no-qt-updates-notif', '--no-metadata-network-access',
                '--no-audio', '--no-video-title-show', '--vout=wingdi', '--avcodec-hw=none', '--repeat',
                video.as_uri()]


def diff(home, attempt, start):
    folder = home / 'Downloads'
    report = folder / f'diff-{attempt}.html'
    wait_for(lambda: report.exists() and b'</html>' in report.read_bytes(), 'no complete comparison report')
    elapsed = round(1000 * (time.monotonic() - start))
    # WinMerge splits changed words across spans. Check the actual marked row, not the file headings.
    html = report.read_text(encoding='utf-8')
    rows = [row for row in html.split('</tr>') if '<a id="d1_1"' in row]
    cells = re.findall(r'<code>(.*?)</code>', rows[0]) if len(rows) == 1 else []
    if [re.sub('<[^>]+>', '', cell) for cell in cells] != [f'left {attempt}', f'right {attempt}']:
        raise RuntimeError('unexpected changed lines in comparison')
    for side, expected in zip(('left', 'right'), comparison(attempt)):
        if (folder / f'{side}-{attempt}.txt').read_bytes() != expected:
            raise RuntimeError('comparison changed an input')
    return elapsed


def playback(env, home, attempt, start, window):
    from PIL import ImageGrab

    def visible(channel):
        image = ImageGrab.grab(xdisplay=env['DISPLAY']).convert('RGB')
        area = image.width * image.height
        # Allow small YUV-to-RGB rounding differences. Require a large, solid area.
        return any(n > area // 10 and rgb[channel] > 240 and sum(rgb) - rgb[channel] < 20
                   for n, rgb in image.getcolors(area))

    video = home / 'Downloads' / f'clip-{attempt}.y4m'
    wait_for(lambda: window(video.name), 'VLC did not open the requested clip')
    wait_for(lambda: visible(0), 'red frames not displayed')
    elapsed = round(1000 * (time.monotonic() - start))
    wait_for(lambda: visible(2), 'playback did not advance to blue frames')
    if video.read_bytes() != clip():
        raise RuntimeError('player changed the video')
    return elapsed


# Only used inside a fresh disposable prefix to exercise a synthetic local database.
DEMO = 'lab-only-1943857-amber-clip'


def database(env, home, app, attempt, start, window):
    def active(*commands):
        # The active modal disappears on Return. Target XTEST at keyboard focus
        # so the release event never targets a destroyed X11 window.
        host = {**os.environ, **env}
        host.pop('XAUTHORITY', None)
        subprocess.run(['xdotool', *commands], env=host, timeout=10, check=True)

    file = home / 'Downloads/demo.kdbx'

    def dialog(title, *commands):
        wait_for(lambda: window(title), f'no {title} dialog')
        time.sleep(.3)
        active(*commands)

    if not attempt:
        # Decline the first-launch update prompt and create an empty test database.
        time.sleep(1)
        active('key', '--delay', '120', 'Tab', 'Return')
        time.sleep(.7)
        active('key', '--delay', '200', 'ctrl+n', 'Return')
        path = 'Z:' + str(app / 'home/Downloads/demo.kdbx').replace('/', '\\')
        dialog('Create New Database', 'key', 'ctrl+a', 'type', '--delay', '12', path)
        active('key', 'Return')
        dialog('Create Master Key', 'type', DEMO)
        active('key', '--delay', '100', 'Tab', 'Tab', 'type', DEMO)
        active('key', 'Return')
        dialog('Configure New Database', 'key', 'Return')
        wait_for(lambda: not window('Configure New Database'), 'configuration did not close')
        time.sleep(.6)
        active('key', '--delay', '120', 'Tab', 'Return')
        dialog('demo.kdbx', 'key', 'ctrl+s')
    wait_for(lambda: window('demo.kdbx - KeePass') and file.is_file() and file.stat().st_size > 0,
             'database did not open')
    return round(1000 * (time.monotonic() - start))


def document(path):
    with ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/vnd.oasis.opendocument.text')
        z.writestr('META-INF/manifest.xml', '''<?xml version="1.0" encoding="UTF-8"?>
    <manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
    <manifest:file-entry manifest:media-type="application/vnd.oasis.opendocument.text" manifest:full-path="/"/>
    <manifest:file-entry manifest:media-type="text/xml" manifest:full-path="content.xml"/>
    </manifest:manifest>''')
        z.writestr('content.xml', '''<?xml version="1.0" encoding="UTF-8"?>
    <office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">
    <office:body><office:text><text:p>Letter</text:p></office:text></office:body>
    </office:document-content>''')


def writer(env, home, attempt, start, window, send=keys):
    path = home / 'Downloads/letter.odt'
    # A desktop launch omits --nofirststartwizard. The welcome dialog can
    # take focus just after Writer sets the document title.
    welcome = 'Welcome to LibreOffice!'
    wait_for(lambda: window('letter.odt') or window(welcome), 'Writer did not open document')
    time.sleep(1)
    if window(welcome):
        send(env, welcome, 'key', 'Escape')
        wait_for(lambda: window('letter.odt'), 'Writer did not regain focus after welcome')
    send(env, 'letter.odt', 'key', '--delay', '100', 'ctrl+End', 't', 'e', 's', 't', 'ctrl+s')

    def saved():
        try:
            with ZipFile(path) as archive:
                root = ET.fromstring(archive.read('content.xml'))
        except (BadZipFile, FileNotFoundError, KeyError, ET.ParseError):
            return False
        paragraph = root.find('.//{urn:oasis:names:tc:opendocument:xmlns:text:1.0}p')
        return paragraph is not None and ''.join(paragraph.itertext()) == 'Letter' + 'test' * (1 + attempt)

    wait_for(saved, 'Writer edit missing from saved document')
    return round(1000 * (time.monotonic() - start))
