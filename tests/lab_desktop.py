"""Run installed desktop entries through GIO without forcing a backend."""
import json
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

import app_profiles
import desktop
import lab_native
from compatibility import NATIVE_WORKFLOWS, PROFILES, DESKTOP_WORKFLOWS


def reviewed():
    """The default set tracks reviewed package hashes, independently of local reports."""
    return [name for name in DESKTOP_WORKFLOWS
            if app_profiles.defaults({'portable_source': PROFILES[name]}).get('display') == 'wayland']


def wait_for_desktop(run, socket):
    # A fresh KWin can have a listening socket before it serves registry
    # requests. Measure the application launch only once the desktop is up.
    with patch.dict('os.environ', WAYLAND_DISPLAY=socket):
        lab_native.wait_for(lambda: {'wl_compositor', 'wl_shm', 'xdg_wm_base'} <= desktop.wayland_protocols(run).keys(),
                            'nested compositor did not advertise the required globals')


def activation(menu, name, conf, inputs):
    """Select the intended entry, including editors bundled with other launchers."""
    if conf.get('desktop', {}).get('display', 'auto') != 'auto':
        raise RuntimeError('unexpected explicit display in desktop test')
    entries = conf['entries']
    ident = inputs[0] if inputs and inputs[0] in entries else next(iter(entries))
    matches = [p for p in menu.glob(f'transom-{name}.*.desktop')
               if any(line.startswith('Exec=') and f'"{name}" "{ident}" "--" %U' in line
                      for line in p.read_text().splitlines())]
    if len(matches) != 1:
        raise RuntimeError('missing or ambiguous desktop launcher')
    # Use normal application settings rather than CLI switches such as
    # Writer's --nologo or gVim's --noplugin. Send only the public file URI.
    documents = [value for value in inputs if value.startswith('file:///')]
    if len(documents) != int(bool(inputs)):
        raise RuntimeError('expected a single local document or an application launch')
    return matches[0], documents


def run(name, app, env, socket, inputs, attempt, window, cli, result):
    result['current'] = 'desktop_launch'
    conf = json.loads((app / 'app.json').read_bytes())
    entry, documents = activation(Path(env['TRANSOM_MENU']), name, conf, inputs)
    # Leave the private X server available to catch an unexpected XWayland fallback.
    session = dict(env, WAYLAND_DISPLAY=socket, XDG_SESSION_TYPE='wayland')

    def launch(*uris):
        # GIO returns after dispatch. Require a matching surface and a completed workflow.
        subprocess.run(['gio', 'launch', entry, *uris], env=session, check=True, timeout=15,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)

    log = app / 'last-run.log'

    def title(text):
        return lab_native.title_matches(log.read_text(errors='replace'), text)

    def active():
        return json.loads(cli('desktop', 'show', name))['effective']['active_display']

    start = time.monotonic()
    try:
        launch(*documents)
        expected = 'Downloads' if name == '7zip' else PROFILES[name]['window']
        while True:
            if window():
                raise RuntimeError('desktop entry opened the X11 application instead of native Wayland')
            trace = log.read_text(errors='replace') if log.exists() else ''
            if (f'.set_app_id("{entry.stem}")' in trace and '.ack_configure(' in trace
                    and '.attach(wl_buffer' in trace and expected in trace):
                break
            if time.monotonic() - start > 60:
                raise RuntimeError('desktop entry did not create a matching Wayland window')
            time.sleep(.1)
        result['desktop_launch_ms'] = round(1000 * (time.monotonic() - start))
        if active() != 'wayland':
            raise RuntimeError('active backend did not match the Wayland surface')
        result['passed'].extend(['desktop_launch', 'wayland'])
        result['current'] = NATIVE_WORKFLOWS[name]
        time.sleep(1)
        lab_native.exercise(name, Path(env['HOME']), attempt, start, env, title, launch, app=app)
        if name in ('autohotkey', 'bowpad', 'qalculate-qt'):
            lab_native.wait_for(lambda: active() is None, 'desktop app did not exit')
        elif active() != 'wayland':
            raise RuntimeError('desktop app exited during the workflow')
        result['passed'].append(result['current'])
    finally:
        cli('stop', name, check=False)
