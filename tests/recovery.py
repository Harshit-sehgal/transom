"""Restore a real portable app into an empty slot, then launch it on a private X server."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import APPS, ROOT, fixture
from virtual_display import display


def run(runtime, cache):
    spec = APPS['putty']
    exe = fixture(cache, spec)
    with tempfile.TemporaryDirectory() as work, display() as screen:
        root = Path(work)
        home, base, menu, session = [root / path for path in ('home', 'base', 'menu', 'run')]
        for folder in (home / 'Downloads', base, menu, session):
            folder.mkdir(mode=0o700, parents=True)
        (base / 'runtime').symlink_to(runtime)
        env = dict(HOME=str(home), TRANSOM_HOME=str(base), TRANSOM_MENU=str(menu), XDG_RUNTIME_DIR=str(session),
                   TRANSOM_WINGET_URL='http://127.0.0.1:9', PATH=os.environ['PATH'], DISPLAY=screen,
                   USER='transom-test', LANG='C.UTF-8')
        launcher = ROOT / 'transom'

        def cli(*args):
            subprocess.run([launcher, *args], env=env, check=True, timeout=240)

        archive = home / 'PuTTY.transom.tar.gz'
        marker = base / 'apps/putty/data/Résumé.txt'
        cli('install', exe, '--portable', '--name', 'putty')
        marker.write_text('persisted')
        cli('backup', 'putty', archive)
        cli('remove', 'putty', '--yes')
        cli('restore', 'putty', archive)
        if marker.read_text() != 'persisted' or not list(menu.glob('transom-putty.*.desktop')):
            raise RuntimeError('data or launcher missing after restore')
        proc = subprocess.Popen([launcher, 'run', 'putty'], env=env)
        try:
            deadline = time.monotonic() + 60
            while spec['window'] not in subprocess.check_output(['xwininfo', '-root', '-tree'], env=env, text=True):
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('restored PuTTY did not show a window')
                time.sleep(.2)
        finally:
            cli('stop', 'putty')
            proc.wait(timeout=30)
        print('PASS: restored app data, menu and PuTTY window')


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
