"""Host-side diagnostic snapshots. Never persist user paths, guest log text or launch arguments."""
import hashlib
import json
import os
import platform
import re
import tempfile
from pathlib import Path


def instance(app):
    # A directory inode may be reused. Include the current configuration revision,
    # so a stale confirmation cannot target an installation with changed settings.
    folder = app.dir.stat()
    conf = app.conf_file.stat()
    return hashlib.sha256(str((folder.st_dev, folder.st_ino, conf.st_ino,
                               conf.st_ctime_ns)).encode()).hexdigest()


def lifecycle(T, app, conf):
    source = conf.get('winget') or conf.get('portable_source') or {}
    entry = next(iter(conf.get('entries', {}).values()), {})
    return dict(identity=instance(app), title=T.plain(entry.get('title') or app.name),
                updates=bool(conf.get('recipe') or conf.get('winget')) and conf.get('updates') is not False,
                version=str(source.get('version') or conf.get('version') or ''))


def classify(tail):
    """Guest log hints are advisory. Never authorize a change of backend, grants or runtime."""
    tail = tail.lower()
    for category, patterns in [
        ('DISK_FULL', ('no space left on device',)),
        ('DEPENDENCY_MISSING', ('err:module:import_dll', 'status_dll_not_found')),
        ('APPLICATION_CRASHED', ('unhandled exception', 'unhandled page fault', 'unhandled division by zero')),
        ('DISPLAY_UNAVAILABLE', ('nodrv_createwindow', 'failed to connect to wayland display')),
        ('GRAPHICS_INITIALIZATION_FAILED', ('failed to initialize vulkan', 'failed to create opengl context')),
        ('SANDBOX_FAILED', ('bwrap:',)),
    ]:
        if any(pattern in tail for pattern in patterns):
            return category
    return 'APPLICATION_EXITED'


ADVICE = {
    'DISK_FULL': 'Free disk space and check the document before trying again.',
    'DEPENDENCY_MISSING': 'Check the application requirements and its original installer.',
    'APPLICATION_CRASHED': 'Review the application log and compare tested runtimes.',
    'DISPLAY_UNAVAILABLE': 'Check the display session with transom doctor --desktop. Try an explicit display after closing the app.',
    'GRAPHICS_INITIALIZATION_FAILED': 'Check graphics drivers and compare the available display backends.',
    'SANDBOX_FAILED': 'Run transom doctor to check sandbox support.',
    'APPLICATION_EXITED': 'Review the last run log before trying again.',
    'RUNTIME_MISSING': 'Check installed builds using transom runtime list.',
    'RUNTIME_PENDING': 'Use runtime recovery to finish the interrupted change.',
    'INSTALLATION_INCOMPLETE': 'Check the installation log and back up existing data before reinstalling.',
}


STOP_STAGES = ('', 'close', 'wineserver_kill', 'sigterm')


def record(app, rc, backend, log, timings, *, stop=''):
    # The session lock is held until this atomic replacement is complete.
    try:
        data = dict(failure=classify(log) if rc else '', backend=backend, timings_ms=timings,
                    exit_code=int(rc), stop=stop if isinstance(stop, str) and stop in STOP_STAGES else '')
        with tempfile.NamedTemporaryFile('w', dir=app.dir, delete=False) as out:
            json.dump(data, out)
        os.replace(out.name, app.dir / 'session-result.json')
    except OSError:
        pass


def result(app, conf, issues):
    data = {}
    try:
        with (app.dir / 'session-result.json').open('rb') as f:
            data = json.loads(f.read(2048))
        if not isinstance(data, dict):
            data = {}
    except (ValueError, OSError, RecursionError):
        pass
    failure = data.get('failure')
    if 'runtime_pending' in conf:
        failure = 'RUNTIME_PENDING'
    elif conf.get('installing'):
        failure = 'INSTALLATION_INCOMPLETE'
    elif any(x in issues for x in ('runtime incomplete', 'runtime unavailable')):
        failure = 'RUNTIME_MISSING'
    elif not isinstance(failure, str) or failure not in ADVICE:
        failure = ''
    timings = data.get('timings_ms')
    exit_code = data.get('exit_code')
    stop = data.get('stop')
    return dict(failure=failure, advice=ADVICE.get(failure, ''),
                exit_code=exit_code if type(exit_code) is int else None,
                stop=stop if isinstance(stop, str) and stop in STOP_STAGES else '',
                timings_ms={k: v for k, v in timings.items() if k in ('configuration', 'preparation', 'sandbox_setup')
                            and type(v) is int and v >= 0} if isinstance(timings, dict) else {})


def hardware(caps, build, drm=Path('/sys/class/drm')):
    """Collect coarse capabilities only. Enumeration is never a successful hardware test."""
    cards = []
    for node in sorted(drm.glob('card[0-9]*')):
        if not re.fullmatch('card[0-9]+', node.name):
            continue
        try:
            vendor = (node / 'device/vendor').read_text().strip().lower()
        except OSError:
            vendor = ''
        try:
            driver = (node / 'device/driver').resolve(strict=True).name
        except OSError:
            driver = 'unknown'
        cards.append(dict(vendor={'0x8086': 'Intel', '0x1002': 'AMD', '0x10de': 'NVIDIA',
                                  '0x1af4': 'Virtio'}.get(vendor, 'other'),
                          driver=driver if driver in ('i915','xe','amdgpu','radeon','nouveau','nvidia',
                                                      'virtio_gpu','vmwgfx') else 'other'))
    outputs = 0
    for status in drm.glob('card*-*/status'):
        try:
            outputs += status.read_text().strip() == 'connected'
        except OSError:
            continue
    try:
        distro = platform.freedesktop_os_release().get('ID', 'unknown')
    except OSError:
        distro = 'unknown'
    desktop = caps.get('desktop', '').lower().split(':')
    return dict(schema=1, kind='inventory', build=build, kernel=platform.release().split('-')[0],
                machine=platform.machine(), distribution=distro,
                desktop=next((d for d in desktop if d in ('gnome', 'kde', 'xfce', 'cinnamon', 'x-cinnamon', 'sway')), 'other'),
                session=caps.get('session') if caps.get('session') in ('x11','wayland','headless') else 'unknown',
                graphics=cards, render_nodes=len(caps.get('gpu', [])), connected_outputs=outputs,
                services={key: bool(caps.get(key)) for key in ('x11','wayland','documents','pipewire','cups','pulse')},
                protocols={k: v for k, v in caps.get('wayland_protocols', {}).items() if k in (
                    'xdg_wm_base','xdg_activation_v1','zxdg_exporter_v2','wp_fractional_scale_manager_v1',
                    'zwp_text_input_manager_v3','wl_data_device_manager','zwp_tablet_manager_v2')},
                physical_verification='untested')


# Distinguish human observations on a physical desktop from automated CI results.
OBSERVATIONS = {
    'identity': 'Launch from the menu, pin, close and reopen. Is there one correct dock icon?',
    'activation': 'Minimize, then open another document from the file manager. Does it reach the expected window?',
    'modal': 'Open and cancel a file chooser. Does focus return to the owner?',
    'desktops': 'Move to another workspace and use Alt+Tab. Are the window and its dialogs grouped correctly?',
    'scaling': 'Move the window between different display scales. Are the controls and pointer aligned?',
    'hotplug': 'Disconnect and reconnect a monitor. Does the window stay reachable?',
    'save': 'Edit a disposable Unicode-named file, save and reopen. Are all changes intact?',
    'clipboard': 'Round-trip formatted text and an image with a Linux app. Is the content intact?',
    'drop': 'Copy a shared file by dragging in both directions. Is the original intact?',
    'input': 'Try AltGr, compose and a local input method. Does the intended text appear?',
    'appearance': 'Change dark mode and the accent. Do supported controls follow the desktop?',
    'notification': 'Trigger and activate an app notification. Does the correct window respond?',
    'tray': 'Activate a tray icon and its menu. Are both actions handled by the right app?',
    'media': 'With a media player, do play and pause work through the desktop?',
    'sleep': 'After saving work, lock, suspend and resume. Does the app still respond?',
    'printing': 'Use Print to File with a test page. Does the resulting document match the preview?',
    'camera': 'On a test call, is camera access denied until enabled and usable afterward?',
    'microphone': 'On a test call, is the microphone denied until enabled and usable afterward?',
    'accessibility': 'Do keyboard navigation and screen-reader announcements work for the main controls?',
}


def observe(prompt=input, write=None):
    answers = {k: 'untested' for k in OBSERVATIONS}
    for key, question in OBSERVATIONS.items():
        while True:
            try:
                raw = prompt(question + ' [y/n/skip/quit] ').strip().lower()
            except EOFError:
                return answers
            if raw in ('quit', 'q'):
                return answers
            if raw in ('y', 'n', 'skip', ''):
                answers[key] = {'y': 'passed', 'n': 'failed'}.get(raw, 'untested')
                if write:
                    write(answers)
                break
    return answers


def report(T, args):
    import argparse
    import sys
    parser = argparse.ArgumentParser(prog='transom test desktop', allow_abbrev=False)
    parser.add_argument('app')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--guided', action='store_true')
    options = parser.parse_args(args)
    app, _ = T.get([options.app])
    conf = app.conf
    root = T.runtime_root(conf)
    build = T.runtimes.identity(root)
    host = hardware(T.desktop.capabilities(root, T.RUN), build)
    if options.guided and (not sys.stdin.isatty() or host['session'] == 'headless'):
        T.die('guided checks require an interactive terminal in the desktop session')
    profile = T.app_profiles._report(conf)['match']
    selection = T.desktop_report(app, conf)['effective']
    rows = {k: 'untested' for k in OBSERVATIONS}
    data = dict(schema=1, kind='desktop-review', host=host, package=profile,
                planned_display=selection['display'], active_display=selection['active_display'],
                file_picker=selection['file_picker'], observations=rows)
    if options.guided:
        print('Use disposable test files. Skip unsupported features. No applications will be started automatically.',
              file=sys.stderr)
        data['observations'] = observe(lambda q: input_stderr(q, sys))
        current = T.app_profiles._report(app.conf)['match']
        if current != profile or build != T.runtimes.identity(T.runtime_root(app.conf)):
            T.die('the app or runtime changed. Repeat the desktop check.')
    output = json.dumps(data, indent=2) + '\n'
    if options.output:
        with options.output.open('x', encoding='utf-8') as out:
            out.write(output)
    else:
        print(output, end='')
    if 'failed' in data['observations'].values():
        raise SystemExit(1)


def input_stderr(question, sys):
    print(question, file=sys.stderr, end='', flush=True)
    return input()
