"""Run pinned desktop workflows in disposable homes, compare reports and keep evidence locally."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / 'lib')]
import runtimes
from virtual_display import display, weston
from compatibility import PROFILES as APPS


def fixture(cache, spec):
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (spec['sha256'] + Path(spec['url']).suffix)
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmpdir, (Path(tmpdir) / 'download').open('w+b') as tmp:
            subprocess.run(['curl', '-fsSL', '--proto', '=https', '--max-time', '180', spec['url']],
                           stdout=tmp, check=True)
            tmp.seek(0)
            if hashlib.file_digest(tmp, 'sha256').hexdigest() != spec['sha256']:
                raise ValueError('wrong download digest for ' + spec['id'])
            Path(tmp.name).replace(path)
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != spec['sha256']:
            raise ValueError(f'bad cached installer: {path}')
    return path


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def rss(pid):
    """Sample total RSS of the launcher tree. Shared pages can count more than once."""
    total = 0
    children = {}
    for stat in Path('/proc').glob('[0-9]*/stat'):
        try:
            parent = stat.read_text(errors='replace').rsplit(')', 1)[1].split()[1]
            children.setdefault(parent, []).append(stat.parent.name)
        except (OSError, IndexError):
            continue
    pending = [str(pid)]
    while pending:
        p = pending.pop()
        pending.extend(children.get(p, []))
        try:
            total += int(Path(f'/proc/{p}/statm').read_text().split()[1])
        except OSError:
            continue
    return total * os.sysconf('SC_PAGE_SIZE') // 1024


def workflow(runtime, root, screen, name, spec, installer, result, switch_runtime, repeat, wayland):
    home, base, menu, run = (root / d for d in ('home', 'base', 'menu', 'run'))
    for d in (home / 'Downloads', base, menu, run):
        d.mkdir(parents=True)
    (base / 'runtime').symlink_to(runtime)
    env = dict(HOME=str(home), TRANSOM_HOME=str(base), TRANSOM_MENU=str(menu), XDG_RUNTIME_DIR=str(run),
               TRANSOM_WINGET_URL='http://127.0.0.1:9', PATH=os.environ['PATH'], DISPLAY=screen,
               USER='transom-test', LANG='C.UTF-8')
    launcher = str(ROOT / 'transom')
    app = base / 'apps' / name

    def cli(*args, check=True):
        r = subprocess.run([launcher, *args], env=env, text=True, capture_output=True, timeout=180)
        if check and r.returncode:
            raise RuntimeError(f'{args[0]} exited {r.returncode}: ' + (r.stderr + r.stdout)[-600:])
        return r.stdout

    def window():
        return spec['window'] in subprocess.check_output(['xwininfo', '-root', '-tree'], env=env, timeout=5,
                                                          text=True, errors='replace')

    steps = result['passed']
    cli('doctor')
    steps.append('doctor')
    start = time.monotonic()
    cli('install', str(installer), '--name', name, *(['--portable'] if spec['portable'] else ['--', '/qn']))
    result['install_ms'] = round(1000 * (time.monotonic() - start))
    require(any(menu.glob(f'transom-{name}.*.desktop')), 'missing menu')
    require(any(line.startswith(name + ' ') for line in cli('list').splitlines()), 'missing list entry')
    steps.append('install')
    samples = []
    for i in range(1 + repeat):
        attempt = 'first' if not i else 'reopen'
        require(not window(), 'stale window')
        start = time.monotonic()
        proc = subprocess.Popen([launcher, 'run', name], env=env)
        try:
            while not window():
                require(proc.poll() is None and time.monotonic() - start < 60, 'no window')
                time.sleep(.1)
            result[attempt + '_ms'] = round(1000 * (time.monotonic() - start))
            result[attempt + '_rss_kib'] = rss(proc.pid)
            # Wait past the first paint to distinguish early crashes from an intentional stop.
            time.sleep(1)
            require(proc.poll() is None and window(), 'window disappeared after startup')
            if i:
                samples.append(result['reopen_ms'])
            if i <= 1:
                steps.append(attempt)
        finally:
            try:
                stop = time.monotonic()
                cli('stop', name)
                proc.wait(timeout=15)
                result[attempt + '_stop_ms'] = round(1000 * (time.monotonic() - stop))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        require(not window(), 'window still open')
    result['samples_ms'] = samples
    result['reopen_ms'] = statistics.median(samples)
    steps.append('stop')
    if wayland:
        with weston(run) as socket:
            config = app / 'app.json'
            original = config.read_bytes()
            conf = json.loads(original)
            conf['env']['WAYLAND_DEBUG'] = '1'
            config.write_text(json.dumps(conf))
            log = app / 'last-run.log'
            log.unlink(missing_ok=True)
            native = dict(env, WAYLAND_DISPLAY=socket)
            del native['DISPLAY']
            proc = subprocess.Popen([launcher, 'run', name, '--display', 'wayland'], env=native)
            try:
                start = time.monotonic()
                while True:
                    require(proc.poll() is None and time.monotonic() - start < 60, 'no Wayland window')
                    trace = log.read_text(errors='replace') if log.exists() else ''
                    if (f'.set_app_id("transom-{name}.' in trace and '.ack_configure(' in trace
                            and '.attach(wl_buffer' in trace and spec['window'] in trace):
                        break
                    time.sleep(.1)
                result['wayland_ms'] = round(1000 * (time.monotonic() - start))
                time.sleep(1)
                require(proc.poll() is None and not window(), 'Wayland launch failed or used X11')
                steps.append('wayland')
            finally:
                try:
                    cli('stop', name)
                    proc.wait(timeout=15)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    config.write_bytes(original)
    if spec['id'] == 'PuTTY.PuTTY':
        canary = home / 'private.txt'
        canary.write_text('private-canary')
        require('Directory of Z:' in cli('exec', name, 'cmd', '/c', 'dir Z:\\usr'), 'cmd control failed')
        path = 'Z:' + str(canary).replace('/', '\\')
        require('private-canary' not in cli('exec', name, 'cmd', '/c', 'type ' + path, check=False), 'canary visible')
        steps.append('isolation')
    if spec['id'] == '7zip.7zip':
        source = home / 'Downloads/probe.txt'
        source.write_text('archive round trip')
        exe = r'C:\Program Files\7-Zip\7z.exe'
        folder = 'Z:' + str(app / 'home/Downloads').replace('/', '\\')
        cli('exec', name, exe, 'a', folder + r'\test.zip', folder + r'\probe.txt')
        cli('exec', name, exe, 'x', folder + r'\test.zip', '-o' + folder + r'\out')
        require((source.parent / 'out/probe.txt').read_bytes() == source.read_bytes(), 'round trip failed')
        steps.append('archive')
    if spec['id'] == 'PuTTY.PuTTY':
        cli('runtime', 'add', 'candidate', str(switch_runtime))
        cli('runtime', 'use', name, 'candidate')
        require('Directory of Z:' in cli('exec', name, 'cmd', '/c', 'dir Z:\\usr'), 'pinned Wine failed')
        cli('runtime', 'rollback', name)
        require('Directory of Z:' in cli('exec', name, 'cmd', '/c', 'dir Z:\\usr'), 'restored Wine failed')
        steps.append('migration')
    cli('logs', name)
    cli('remove', name, '--yes')
    require(not app.exists() and not any(menu.glob(f'transom-{name}.*.desktop')), 'removal incomplete')
    if spec['id'] == 'PuTTY.PuTTY':
        cli('runtime', 'remove', 'candidate')
    steps.append('remove')


def measure(runtime, cache, switch_runtime=None, repeat=1, wayland=False):
    switch_runtime = switch_runtime or runtime
    report = dict(schema=2, desktop=['xvfb', 'weston'] if wayland else ['xvfb'], build=runtimes.validate(runtime), metadata=runtimes.metadata(runtime),
                  switch_build=runtimes.validate(switch_runtime),
                  kernel=platform.release(), machine=platform.machine(), timestamp=int(time.time()), apps={})
    for name, spec in APPS.items():
        row = dict(id=spec['id'], version=spec['version'], sha256=spec['sha256'], passed=[], ok=False)
        report['apps'][name] = row
        installer = fixture(cache, spec)
        with tempfile.TemporaryDirectory(prefix='transom-lab-') as root, display() as screen:
            try:
                workflow(runtime, Path(root), screen, name, spec, installer, row, switch_runtime, repeat, wayland)
                row['ok'] = True
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                row['error'] = str(e)
                log = Path(root) / 'base/apps' / name / 'last-run.log'
                if log.exists():
                    print(log.read_bytes()[-1000:].decode(errors='replace'), file=sys.stderr)
        print(name, row, flush=True)
    return report


def compare(old, new):
    if old['schema'] not in (1, 2) or new['schema'] not in (1, 2) or old['apps'].keys() != new['apps'].keys():
        raise ValueError('different test suites')
    changes = {}
    for name, before in old['apps'].items():
        after = new['apps'][name]
        if before['sha256'] != after['sha256']:
            raise ValueError('different installer for ' + name)
        lost = sorted(set(before['passed']) - set(after['passed']))
        changes[name] = dict(lost=lost, regression=bool(lost or (before['ok'] and not after['ok'])),
                             delta={k: after[k] - v for k, v in before.items()
                                    if k.endswith(('_ms', '_kib')) and k in after and isinstance(v, (float, int))})
        a, b = before.get('samples_ms', []), after.get('samples_ms', [])
        if min(len(a), len(b)) >= 5 and statistics.median(b) > 1.15 * statistics.median(a):
            changes[name]['warning'] = 'median reopen time increased by more than 15%'
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=os.getenv('TRANSOM_E2E_RUNTIME', '~/code/transom-build/runtime'))
    parser.add_argument('--cache', type=Path, default=os.getenv('TRANSOM_E2E_DL', '~/.cache/transom/lab'))
    parser.add_argument('--switch-runtime', type=Path, help='second local build for the PuTTY migration and rollback')
    parser.add_argument('--baseline', type=Path, help='previous JSON report or another runtime directory')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/compatibility.json')
    parser.add_argument('--repeat', type=int, default=1, help='number of warm launches per app')
    parser.add_argument('--wayland', action='store_true', help='also test native Wayland with headless Weston')
    args = parser.parse_args()
    if not 1 <= args.repeat <= 100:
        parser.error('--repeat must be in 1..100')
    cache = args.cache.expanduser().resolve()
    if args.baseline:
        old = (measure(args.baseline.resolve(), cache, repeat=args.repeat, wayland=args.wayland) if args.baseline.is_dir()
               else json.loads(args.baseline.read_text()))
    report = measure(args.runtime.expanduser().resolve(), cache, args.switch_runtime.resolve() if args.switch_runtime else None,
                     args.repeat, args.wayland)
    if args.baseline:
        report['comparison'] = compare(old, report)
        report['baseline'] = old['build']
        print(report['comparison'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    return int(any(not row['ok'] for row in report['apps'].values()) or
               any(row['regression'] for row in report.get('comparison', {}).values()))


if __name__ == '__main__':
    sys.exit(main())
