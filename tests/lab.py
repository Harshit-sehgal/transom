"""Run pinned desktop workflows in disposable homes, compare reports and keep evidence locally."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import statistics
import subprocess
import sys
import tempfile
import time
from urllib.parse import unquote
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / 'lib')]
import lab_desktop
import lab_documents
import lab_expanded
import lab_matrix
import lab_native
import runtimes
from virtual_display import compositor, display, window_tree
from compatibility import PROFILES as APPS, rows, workflow_steps, NATIVE_WORKFLOWS, DESKTOP_WORKFLOWS


def fixture(cache, spec):
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (spec['sha256'] + Path(spec['url']).suffix)
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmpdir, (Path(tmpdir) / 'download').open('w+b') as tmp:
            timeout = '600' if spec['id'] == 'TheDocumentFoundation.LibreOffice' else '180'
            subprocess.run(['curl', '-fsSL', '--proto', '=https', '--max-time', timeout, spec['url']],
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
    for stat_path in Path('/proc').glob('[0-9]*/stat'):
        try:
            parent = stat_path.read_text(errors='replace').rsplit(')', 1)[1].split()[1]
            children.setdefault(parent, []).append(stat_path.parent.name)
        except (OSError, IndexError):
            continue
    pending = [str(pid)]
    seen = set()
    while pending:
        p = pending.pop()
        if p in seen:
            continue  # Processes can exit and their PIDs can be reused during sampling.
        seen.add(p)
        pending.extend(children.get(p, []))
        try:
            total += int(Path(f'/proc/{p}/statm').read_text().split()[1])
        except (OSError, IndexError, ValueError):
            continue
    return total * os.sysconf('SC_PAGE_SIZE') // 1024


def prefix_digest(root):
    """Hash prefix contents and modes without following links or including timestamps."""
    require(root.is_dir() and not root.is_symlink(), f'missing prefix directory: {root.name}')
    digest = hashlib.sha256()
    for path in [root, *sorted(root.rglob('*'))]:
        mode = path.lstat().st_mode
        digest.update(os.fsencode(path.relative_to(root)) + b'\0' + str(mode).encode() + b'\0')
        if stat.S_ISREG(mode):
            with path.open('rb') as file:
                digest.update(hashlib.file_digest(file, 'sha256').digest())
        elif stat.S_ISLNK(mode):
            digest.update(os.fsencode(os.readlink(path)) + b'\0')
    return digest.hexdigest()


def migrate_putty(base, app, name, cli, switch_runtime, build, switch_build):
    default = base / 'runtime'
    prefix, snapshot = app / 'prefix', app / 'prefix.previous'
    marker = 'transom-lab-migration.txt'
    original_data = b'before migration\n'
    candidate_data = b'after migration\n'

    def selection(expected, expected_build, previous=None, previous_build=None):
        conf = json.loads((app / 'app.json').read_bytes())
        require(isinstance(conf, dict) and 'runtime_pending' not in conf, 'runtime change did not finish')
        selected = conf.get('runtime_selection', 'default')
        require(selected == expected, f'expected runtime {expected}, found {selected}')
        observed_previous = conf.get('runtime_previous')
        observed_previous_build = conf.get('previous_build')
        require((observed_previous, observed_previous_build) == (previous, previous_build),
                f'wrong previous runtime or build after selecting {expected}')
        root = runtimes.resolve(base, default, conf)
        observed_build = runtimes.validate(root)
        require(observed_build == expected_build and conf.get('runtime') == runtimes.identity(root),
                f'wrong runtime build for {expected}')
        return dict(runtime_selection=selected, build=observed_build, runtime_previous=observed_previous,
                    previous_build=observed_previous_build)

    cli('runtime', 'add', 'candidate', str(switch_runtime))
    before = selection('default', build)
    with (prefix / marker).open('xb') as handle:
        handle.write(original_data)
    before['prefix_sha256'] = prefix_digest(prefix)

    cli('runtime', 'use', name, 'candidate')
    switched = selection('candidate', switch_build, 'default', build)
    switched['snapshot_sha256'] = prefix_digest(snapshot)
    require(switched['snapshot_sha256'] == before['prefix_sha256'], 'migration changed the original snapshot')
    require((prefix / marker).read_bytes() == original_data, 'migration lost prefix data')
    require('Directory of Z:' in cli('exec', name, 'cmd', '/c', 'dir Z:\\usr'), 'pinned Wine failed')
    (prefix / marker).unlink()
    with (prefix / marker).open('xb') as handle:
        handle.write(candidate_data)

    cli('runtime', 'rollback', name)
    restored = selection('default', build, 'candidate', switch_build)
    restored['prefix_sha256'] = prefix_digest(prefix)
    require(restored['prefix_sha256'] == before['prefix_sha256'], 'rollback did not restore the original prefix')
    require((snapshot / marker).read_bytes() == candidate_data, 'rollback lost the candidate prefix')
    require('Directory of Z:' in cli('exec', name, 'cmd', '/c', 'dir Z:\\usr'), 'restored Wine failed')
    return dict(before=before, switched=switched, restored=restored)


def workflow(runtime, root, screen, name, spec, installer, result, switch_runtime, repeat, wayland, backend,
             *, build, switch_build):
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
        r = subprocess.run([launcher, *args], env=env, text=True, capture_output=True,
                           timeout=420 if name == 'libreoffice' and args[0] == 'install' else 180)
        if check and r.returncode:
            raise RuntimeError(f'{args[0]} exited {r.returncode}: ' + (r.stderr + r.stdout)[-600:])
        return r.stdout

    def window(title=spec.get('window')):
        return title in window_tree(env)

    steps = result['passed']
    result['current'] = 'doctor'
    cli('doctor')
    steps.append('doctor')
    start = time.monotonic()
    result['current'] = 'install'
    options = {'portable': ['--portable'], 'msi': ['--', '/qn'], 'zip': []}
    mode = spec['mode']
    if 'tool' in spec:
        installer = lab_matrix.standalone(spec, installer, root)
        mode = 'portable'
    cli('install', str(installer), '--name', name, *options[mode])
    if name == 'gvim':
        # The portable archive needs its OLE type library in this disposable prefix.
        cli('exec', name, r'C:\app\vim\vim92\gvim.exe', '-silent', '-register')
    result['install_ms'] = round(1000 * (time.monotonic() - start))
    require(any(menu.glob(f'transom-{name}.*.desktop')), 'missing menu')
    require(any(line.startswith(name + ' ') for line in cli('list').splitlines()), 'missing list entry')
    steps.append('install')
    if 'tool' in spec:
        result['current'] = 'command'
        exe = 'C:\\app\\' + installer.name
        elapsed = []
        for i in range(1 + repeat):
            start = time.monotonic()
            lab_matrix.command(name, app, home, lambda *args: cli('exec', name, exe, *args), i)
            elapsed.append(round(1000 * (time.monotonic() - start)))
        result.update(first_command_ms=elapsed[0], command_ms=statistics.median(elapsed[1:]),
                      command_samples_ms=elapsed[1:])
        steps.append('command')
    else:
        desktop_workflow(name, spec, app, home, run, env, launcher, result, repeat, wayland, backend, cli, window)
    if spec['id'] == 'PuTTY.PuTTY':
        result['current'] = 'isolation'
        canary = home / 'private.txt'
        canary.write_text('private-canary')
        require('Directory of Z:' in cli('exec', name, 'cmd', '/c', 'dir Z:\\usr'), 'cmd control failed')
        path = 'Z:' + str(canary).replace('/', '\\')
        require('private-canary' not in cli('exec', name, 'cmd', '/c', 'type ' + path, check=False), 'canary visible')
        steps.append('isolation')
    if spec['id'] == '7zip.7zip':
        result['current'] = 'archive'
        source = home / 'Downloads/probe.txt'
        source.write_text('archive round trip')
        exe = r'C:\Program Files\7-Zip\7z.exe'
        folder = 'Z:' + str(app / 'home/Downloads').replace('/', '\\')
        cli('exec', name, exe, 'a', folder + r'\test.zip', folder + r'\probe.txt')
        cli('exec', name, exe, 'x', folder + r'\test.zip', '-o' + folder + r'\out')
        require((source.parent / 'out/probe.txt').read_bytes() == source.read_bytes(), 'round trip failed')
        steps.append('archive')
    if spec['id'] == 'PuTTY.PuTTY':
        result['current'] = 'migration'
        result['migration'] = migrate_putty(base, app, name, cli, switch_runtime, build, switch_build)
        steps.append('migration')
    result['current'] = 'remove'
    cli('logs', name)
    cli('remove', name, '--yes')
    require(not app.exists() and not any(menu.glob(f'transom-{name}.*.desktop')), 'removal incomplete')
    if spec['id'] == 'PuTTY.PuTTY':
        cli('runtime', 'remove', 'candidate')
    steps.append('remove')


def desktop_workflow(name, spec, app, home, run, env, launcher, result, repeat, wayland, backend, cli, window):
    steps = result['passed']
    samples, memory, timings = [], [], {}

    def launch_inputs(attempt):
        return (lab_matrix.inputs(name, home, attempt) or lab_expanded.inputs(name, home, app, attempt)
                or lab_documents.inputs(name, home, attempt))

    for i in range(1 + repeat):
        attempt = 'first' if not i else 'reopen'
        result['current'] = attempt
        require(not window(), 'stale window')
        inputs = launch_inputs(i)
        start = time.monotonic()
        proc = subprocess.Popen([launcher, 'run', name, *inputs], env=env)
        try:
            while not window():
                require(proc.poll() is None and time.monotonic() - start < 60, 'no window')
                time.sleep(.1)
            result[attempt + '_ms'] = round(1000 * (time.monotonic() - start))
            result[attempt + '_rss_kib'] = rss(proc.pid)
            # Time the workflow before the crash-detection grace period.
            probes = {
                'sumatrapdf': ('pdf_render', 'page_ready', lambda: lab_documents.render(env, home, i, start, window)),
                'winmerge': ('compare', 'compare', lambda: lab_expanded.diff(home, i, start)),
                'keepass': ('database', 'database', lambda: lab_expanded.database(env, home, app, i, start, window)),
                'libreoffice': ('writer', 'writer', lambda: lab_expanded.writer(env, home, i, start, window)),
                'vlc': ('playback', 'frame', lambda: lab_expanded.playback(env, home, i, start, window)),
            }
            if 'document' in spec['steps']:
                filename = unquote(inputs[-1].rsplit('/', 1)[-1])
                result['current'] = 'document'
                lab_documents.wait_for(lambda: window(filename), 'input filename missing from window title')
                if not i:
                    steps.append('document')
                result['current'] = attempt
            if name in probes:
                step, metric, probe = probes[name]
                result['current'] = step
                elapsed = probe()
                if i:
                    timings.setdefault(metric, []).append(elapsed)
                else:
                    steps.append(step)
                result['current'] = attempt
            time.sleep(1)
            require(proc.poll() is None and window(), 'window disappeared after startup')
            if i:
                samples.append(result['reopen_ms'])
                memory.append(result['reopen_rss_kib'])
            if i <= 1:
                steps.append(attempt)
            if name == 'notepadpp':
                result['current'] = 'edit_reopen'
                joined = lab_documents.edit(env, home, i, lambda uri: cli('run', name, '--', uri), window)
                if i:
                    timings.setdefault('join', []).append(joined)
                else:
                    steps.append('edit_reopen')
            result['current'] = 'stop'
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
        if i:
            timings.setdefault('reopen_stop', []).append(result['reopen_stop_ms'])
    result['samples_ms'] = samples
    result['reopen_ms'] = statistics.median(samples)
    result['reopen_rss_samples_kib'] = memory
    result['reopen_rss_kib'] = statistics.median(memory)
    for key, values in timings.items():
        result[key + '_samples_ms'] = values
        result[key + '_ms'] = statistics.median(values)
    steps.append('stop')
    if wayland:
        result['current'] = 'wayland'
        automatic = backend.endswith('-desktop')
        interactive = automatic or backend.endswith('-interactive')
        stage = lab_native.nested(run, env, backend.split('-', 1)[0]) if interactive else compositor(run, backend)
        with stage as socket:
            config = app / 'app.json'
            original = config.read_bytes()
            conf = json.loads(original)
            conf['env']['WAYLAND_DEBUG'] = '1'
            config.write_text(json.dumps(conf))
            log = app / 'last-run.log'
            log.unlink(missing_ok=True)
            native = dict(env, WAYLAND_DISPLAY=socket)
            del native['DISPLAY']
            proc = None
            try:
                native_inputs = launch_inputs(repeat + 1)
                if interactive:
                    lab_native.prepare(name, home, repeat + 1)
                    if name == '7zip':
                        native_inputs = ['--', (home / 'Downloads').as_uri()]
                if automatic:
                    lab_desktop.wait_for_desktop(run, socket)
                    return lab_desktop.run(name, app, env, socket, native_inputs, repeat + 1, window, cli, result)
                proc = subprocess.Popen([launcher, 'run', name, '--display', 'wayland', *native_inputs], env=native)
                start = time.monotonic()
                expected_title = 'Downloads' if interactive and name == '7zip' else spec['window']
                while True:
                    require(proc.poll() is None and time.monotonic() - start < 60, 'no Wayland window')
                    trace = log.read_text(errors='replace') if log.exists() else ''
                    if (f'.set_app_id("transom-{name}.' in trace and '.ack_configure(' in trace
                            and '.attach(wl_buffer' in trace and expected_title in trace):
                        break
                    time.sleep(.1)
                result['wayland_ms'] = round(1000 * (time.monotonic() - start))
                time.sleep(1)
                require(proc.poll() is None and not window(), 'Wayland launch failed or used X11')
                steps.append('wayland')
                if interactive:
                    step = NATIVE_WORKFLOWS[name]
                    result['current'] = step

                    def native_window(title):
                        return lab_native.title_matches(log.read_text(errors='replace'), title)

                    def launch(uri):
                        subprocess.run([launcher, 'run', name, '--display', 'wayland', '--', uri],
                                       env=native, check=True, timeout=30)

                    lab_native.exercise(name, home, repeat + 1, start, env, native_window, launch, app=app)
                    if name in ('autohotkey', 'bowpad', 'qalculate-qt'):
                        require(proc.wait(timeout=30) == 0, 'app did not exit cleanly')
                    else:
                        require(proc.poll() is None, 'app closed during native interaction')
                    steps.append(step)
            finally:
                try:
                    if proc is not None and proc.poll() is None:
                        cli('stop', name)
                        proc.wait(timeout=15)
                finally:
                    if proc is not None and proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    config.write_bytes(original)


def suite_id():
    digest = hashlib.sha256()
    for path in [ROOT / 'transom', *sorted((ROOT / 'lib').glob('*.py')),
                 HERE / 'lab.py', HERE / 'lab_desktop.py', HERE / 'lab_documents.py', HERE / 'lab_expanded.py',
                 HERE / 'lab_matrix.py', HERE / 'lab_native.py',
                 ROOT / 'lib/profiles.json', ROOT / 'lib/app_profiles.json', HERE / 'virtual_display.py']:
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def profiles(extended=False, expanded=False, matrix=False, apps=None):
    if apps:
        return {name: APPS[name] for name in apps}
    return {name: spec for name, spec in APPS.items()
            if (matrix or not spec.get('matrix'))
            and (matrix or expanded or not spec.get('expanded'))
            and (matrix or expanded or extended or not spec.get('extended'))}


def dependencies(name, *, interactive=False, automatic=False):
    required = ['Xvfb', 'xwininfo', 'bwrap']
    if automatic:
        required.append('gio')
    if interactive or name in ('sumatrapdf', 'notepadpp', 'keepass', 'libreoffice'):
        required.append('xdotool')
    for tool in required:
        require(shutil.which(tool), f'missing test tool: {tool}')
    if name in ('libresprite', 'nomacs'):
        from PIL import Image
    if name in ('sumatrapdf', 'vlc') or interactive and name in ('libresprite', 'nomacs'):
        from PIL import Image
        require(getattr(Image.core, 'HAVE_XCB', False), 'Pillow requires XCB for rendering checks')


def measure(runtime, cache, switch_runtime=None, repeat=1, wayland=False, extended=False, expanded=False,
            backend=None, matrix=False, apps=None):
    wayland = wayland or bool(backend)
    backend = backend or 'weston'
    switch_runtime = switch_runtime or runtime
    automatic = backend.endswith('-desktop')
    if automatic and not apps:
        apps = lab_desktop.reviewed()
        require(apps, 'no reviewed desktop launch profiles')
    if backend.endswith('-interactive') and not apps:
        apps = list(NATIVE_WORKFLOWS)
    build = runtimes.validate(runtime)
    switch_build = build if switch_runtime == runtime else runtimes.validate(switch_runtime)
    # A reboot invalidates timing comparisons. Avoid publishing a persistent host identifier.
    boot = Path('/proc/sys/kernel/random/boot_id')
    report = dict(schema=3, desktop=['xvfb', backend] if wayland else ['xvfb'], build=build,
                  metadata=runtimes.metadata(runtime), suite=suite_id(),
                  boot=hashlib.sha256(boot.read_bytes()).hexdigest() if boot.is_file() else None,
                  switch_build=switch_build,
                  kernel=platform.release(), machine=platform.machine(), timestamp=int(time.time()), apps={})
    for name, spec in profiles(extended, expanded, matrix, apps).items():
        interactive = automatic or backend.endswith('-interactive')
        expected = workflow_steps(spec, name if interactive else None, automatic=automatic)
        row = dict(id=spec['id'], version=spec['version'], sha256=spec['sha256'], passed=[],
                   checks=dict.fromkeys(expected, 'untested'), ok=False, current='setup')
        report['apps'][name] = row
        with tempfile.TemporaryDirectory(prefix='transom-lab-') as root:
            try:
                dependencies(name, interactive=interactive, automatic=automatic)
                installer = fixture(cache, spec)
                with display() as screen:
                    row['passed'].append('setup')
                    workflow(runtime, Path(root), screen, name, spec, installer, row, switch_runtime, repeat, wayland,
                             backend, build=build, switch_build=switch_build)
                row['ok'] = True
            except (RuntimeError, ValueError, OSError, ImportError, BadZipFile, subprocess.SubprocessError) as e:
                step = row['current']
                if step in row['passed']:
                    row['passed'].remove(step)
                row['checks'][step] = 'blocked' if step == 'setup' or isinstance(e, FileNotFoundError) and step == 'wayland' else 'failed'
                row['error'] = str(e)
                log = Path(root) / 'base/apps' / name / 'last-run.log'
                if log.exists():
                    print(log.read_bytes()[-1000:].decode(errors='replace'), file=sys.stderr)
            del row['current']
            row['checks'].update(dict.fromkeys(row['passed'], 'passed'))
        print(name, row, flush=True)
    return report


def compare(old, new):
    if old['schema'] not in (1, 2, 3) or new['schema'] not in (1, 2, 3) or not old['apps'].keys() <= new['apps'].keys():
        raise ValueError('different test suites')
    context = ('desktop', 'machine', 'kernel', 'boot', 'suite')
    comparable = all(old.get(key) == new.get(key) for key in context)
    if 3 in (old['schema'], new['schema']):
        comparable = comparable and all(old.get(key) for key in context)
    changes = {}
    for name, before in old['apps'].items():
        after = new['apps'][name]
        if any(before.get(k) != after.get(k) for k in ('id', 'version', 'sha256')):
            raise ValueError('different installer for ' + name)
        lost = sorted(set(before['passed']) - set(after['passed']))
        changes[name] = dict(lost=lost, regression=bool(lost or (before['ok'] and not after['ok'])),
                             delta={k: after[k] - v for k, v in before.items()
                                    if k.endswith(('_ms', '_kib')) and k in after and isinstance(v, (float, int))})
        if not comparable:
            changes[name].update(delta={}, timing='unmatched test environments')
            continue
        warnings = []
        for label, key in [('reopen', 'samples_ms'), ('second document', 'join_samples_ms'),
                           ('first page', 'page_ready_samples_ms'), ('comparison', 'compare_samples_ms'),
                           ('first frame', 'frame_samples_ms'), ('database', 'database_samples_ms'),
                           ('Writer save', 'writer_samples_ms'), ('command', 'command_samples_ms'),
                           ('stop', 'reopen_stop_samples_ms'), ('reopen RSS', 'reopen_rss_samples_kib')]:
            a, b = before.get(key, []), after.get(key, [])
            if not all(isinstance(items, list) and len(items) <= 100 and
                       all(type(x) in (int, float) and 0 <= x < 10**10 for x in items)
                       for items in (a, b)):
                raise ValueError('invalid samples for ' + name)
            if min(len(a), len(b)) >= 5 and statistics.median(b) * 100 > 115 * statistics.median(a):
                metric = label if key.endswith('_kib') else label + ' time'
                warnings.append(f'median {metric} increased by more than 15%')
        if warnings:
            changes[name]['warning'] = ', '.join(warnings)
    return changes


def performance_failures(old, new):
    """An opt-in gate must never silently succeed on unmatched runs or missing samples."""
    failures = {}
    for name, after in new['apps'].items():
        before = old['apps'].get(name)
        change = new['comparison'].get(name, {})
        if not before or not before['ok'] or not after['ok']:
            failures[name] = 'requires two passing runs'
        elif 'timing' in change or old['schema'] != 3:
            failures[name] = 'requires matched lab environments'
        elif 'warning' in change:
            failures[name] = change['warning']
        else:
            metrics = ({'command_samples_ms'} if 'tool' in APPS[name] else
                       {'samples_ms', 'reopen_stop_samples_ms', 'reopen_rss_samples_kib'})
            metrics.update(k for k in after.keys() if k.endswith(('_samples_ms', '_samples_kib')))
            for key in sorted(metrics):
                if min(len(before.get(key, [])), len(after.get(key, []))) < 5:
                    failures[name] = f'need at least five measurements for {key}'
                    break
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=os.getenv('TRANSOM_E2E_RUNTIME', '~/code/transom-build/runtime'))
    parser.add_argument('--cache', type=Path, default=os.getenv('TRANSOM_E2E_DL', '~/.cache/transom/lab'))
    parser.add_argument('--switch-runtime', type=Path, help='second local build for the PuTTY migration and rollback')
    parser.add_argument('--baseline', type=Path, help='previous JSON report or another runtime directory')
    parser.add_argument('--fail-on-slowdown', action='store_true',
                        help='require matched baseline and five samples, fail on median increases over 15%%')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/compatibility.json')
    parser.add_argument('--repeat', type=int, default=1, help='number of fresh sandbox restarts after the first launch')
    parser.add_argument('--desktop-launch', action='store_true',
                        help='open a Linux document using the installed desktop entry and automatic display selection')
    parser.add_argument('--native-workflows', action='store_true',
                        help='exercise workflows inside a private nested compositor (default Weston)')
    parser.add_argument('--wayland', action='store_true', help='also test native Wayland with headless Weston')
    parser.add_argument('--extended', action='store_true', help='include Notepad++ and SumatraPDF workflows on Xvfb')
    parser.add_argument('--expanded', action='store_true', help='include all extended and expanded Xvfb workflows')
    parser.add_argument('--matrix', action='store_true', help='include all pinned applications and command-line workflows')
    parser.add_argument('--app', action='append', choices=sorted(APPS), help='run only this application (repeatable)')
    parser.add_argument('--compositor', choices=('weston', 'mutter', 'kwin'), help='select compositor and enable --wayland')
    args = parser.parse_args()
    if not 1 <= args.repeat <= 100:
        parser.error('--repeat must be in 1..100')
    if args.fail_on_slowdown and (not args.baseline or args.repeat < 5):
        parser.error('--fail-on-slowdown requires --baseline and --repeat of at least 5')
    if args.app and (args.matrix or args.extended or args.expanded):
        parser.error('use --app alone to select individual applications')
    if args.desktop_launch:
        if args.matrix or args.extended or args.expanded or args.wayland or args.native_workflows:
            parser.error('--desktop-launch selects its own profiles, use --compositor or --app to customize')
        args.app = args.app or lab_desktop.reviewed()
        if not args.app:
            parser.error('no reviewed desktop launch profiles')
        if not set(args.app) <= set(DESKTOP_WORKFLOWS):
            parser.error('supported desktop launch workflows: ' + ', '.join(DESKTOP_WORKFLOWS))
        args.compositor = (args.compositor or 'weston') + '-desktop'
    if args.native_workflows:
        if args.matrix or args.extended or args.expanded or args.wayland:
            parser.error('--native-workflows selects its own profiles, use --compositor or --app to customize')
        args.app = args.app or list(NATIVE_WORKFLOWS)
        if not set(args.app) <= NATIVE_WORKFLOWS.keys():
            parser.error('supported native workflows: ' + ', '.join(NATIVE_WORKFLOWS))
        args.compositor = (args.compositor or 'weston') + '-interactive'
    cache = args.cache.expanduser().resolve()
    options = dict(repeat=args.repeat, wayland=args.wayland, extended=args.extended,
                   expanded=args.expanded, backend=args.compositor, matrix=args.matrix, apps=args.app)
    if args.baseline:
        old = (measure(args.baseline.resolve(), cache, **options) if args.baseline.is_dir()
               else json.loads(args.baseline.read_text()))
    report = measure(args.runtime.expanduser().resolve(), cache,
                     args.switch_runtime.resolve() if args.switch_runtime else None, **options)
    if args.baseline:
        report['comparison'] = compare(old, report)
        report['baseline'] = old['build']
        print(report['comparison'])
        if args.fail_on_slowdown:
            report['performance_failures'] = performance_failures(old, report)
            print('Performance failures', report['performance_failures'])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    # Every report, including a failed run, must survive the same validation
    # used by the launcher's local compatibility database.
    list(rows(report))
    return int(bool(report.get('performance_failures')) or any(not row['ok'] for row in report['apps'].values()) or
               any(row['regression'] for row in report.get('comparison', {}).values()))


if __name__ == '__main__':
    sys.exit(main())
