"""Same machine: the released runtime, and the new one with and without ntsync loaded. Writes lab lines to stdout."""
import json, os, re, shutil, statistics, subprocess, sys, time
from pathlib import Path
R = Path('/home/runner/lab'); T = str(Path(__file__).resolve().parent.parent / 'transom')
ENV = {**os.environ, 'DISPLAY': ':96', 'TRANSOM_MENU': str(R / 'menu'), 'XDG_RUNTIME_DIR': str(R / 'run')}
for k in ('WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS', 'XAUTHORITY'): ENV.pop(k, None)
for d in ('menu', 'run'): (R / d).mkdir(parents=True, exist_ok=True)
(R / 'run').chmod(0o700)
VARIANTS = (('released', 'old', True), ('new, module off', 'new', False), ('new, module on', 'new', True))
def cli(rt, *a, t=600, **k):
    return subprocess.run([T, *a], env={**ENV, 'TRANSOM_HOME': str(R / rt)}, stdin=-3, capture_output=True, text=True, timeout=t, **k)
def module(on):
    subprocess.run(['sudo', 'modprobe', 'ntsync'] if on else ['sudo', 'rmmod', 'ntsync'], capture_output=True)
    assert os.path.exists('/dev/ntsync') == on, 'module state'
def windows(pattern):
    x = subprocess.run(['xwininfo', '-display', ':96', '-root', '-tree'], capture_output=True, text=True).stdout
    return re.search(pattern, x)
res = {}
def put(v, k, x): res.setdefault(k, {}).setdefault(v, []).append(x)
for rt in ('old', 'new'):
    (R / rt).mkdir(exist_ok=True)
    if not (R / rt / 'runtime').exists(): (R / rt / 'runtime').symlink_to(R / f'rt-{rt}')
    module(rt == 'new')
    for n, a in (('sevenzip', ['--name', 'sevenzip', str(R / 'dl/7z.msi'), '--', '/qn']), ('pwsh', ['--name', 'pwsh', str(R / 'dl/pwsh.msi'), '--', '/qn'])):
        r = cli(rt, 'install', *a); print(rt, 'install', n, r.returncode, r.stderr[-300:] if r.returncode else '', flush=True)
    for n in ('sevenzip', 'pwsh'):
        c = R / rt / 'apps' / n / 'prefix/drive_c'
        for f in ('sync64.exe', 'sync32.exe'): shutil.copy(R / f, c)
        d = c / 'many'; d.mkdir(exist_ok=True)
        for i in range(3000): (d / f'f{i}.txt').write_text(f'{i} hello world\n' * 40)
ROUNDS = int(sys.argv[1])
for n in range(ROUNDS):
    for v, rt, on in VARIANTS[n % 3:] + VARIANTS[:n % 3]:
        module(on); c = R / rt / 'apps/sevenzip/prefix/drive_c'
        for b in ('64', '32'):
            (c / 's.txt').unlink(missing_ok=True)
            try: cli(rt, 'exec', 'sevenzip', f'C:\\sync{b}.exe', t=180)
            except subprocess.TimeoutExpired: print('TIMEOUT', v, b); cli(rt, 'stop', 'sevenzip')
            s = (c / 's.txt').read_text() if (c / 's.txt').exists() else 'NOTHING'
            put(v, f'correct{b}', 'CORRECT' in s)
            for m in re.finditer(r'^(\w+) ([\d.]+)$', s, re.M): put(v, f'{m[1]} ({b}-bit) us', float(m[2]))
        z = next(c.rglob('7z.exe'))
        w = 'C:' + str(z.relative_to(c)).join(('\\', '')).replace('/', '\\')
        def timed(k, app, *a):
            t = time.time(); r = cli(rt, 'exec', app, *a); put(v, k + ' s', time.time() - t); put(v, k + ' ok', r.returncode == 0)
            return r
        timed('sandbox start + cmd', 'sevenzip', 'cmd', '/c', 'exit')
        (c / 'o.7z').unlink(missing_ok=True)
        timed('7-Zip: pack 3000 small files, 4 threads', 'sevenzip', w, 'a', '-mmt=4', '-mx=1', 'C:\\o.7z', 'C:\\many')
        r = timed('7-Zip: benchmark', 'sevenzip', w, 'b', '3', '-mmt=4', '-md=20')
        m = re.search(r'^Tot:\s+\d+\s+\d+\s+(\d+)', r.stdout, re.M)
        if m: put(v, '7-Zip: MIPS', int(m[1]))
        pc = R / rt / 'apps/pwsh/prefix/drive_c'; p = next(pc.rglob('pwsh.exe')); p = 'C:\\' + str(p.relative_to(pc)).replace('/', '\\')
        timed('PowerShell: start and exit', 'pwsh', p, '-NoProfile', '-Command', 'exit 0')
        timed('PowerShell: 300 parallel jobs', 'pwsh', p, '-NoProfile', '-Command', '$r = 1..300 | ForEach-Object -Parallel { $_ } -ThrottleLimit 8; if ($r.Count -ne 300) { exit 1 }; exit 0')
        q = subprocess.Popen([T, 'run', 'sevenzip'], env={**ENV, 'TRANSOM_HOME': str(R / rt)}, stdin=-3, stdout=-3, stderr=-3)
        t = time.time()
        while time.time() - t < 60 and not windows('"7-Zip'): time.sleep(.02)
        put(v, 'app window s', time.time() - t); cli(rt, 'stop', 'sevenzip'); q.wait()
        print('round', n, v, flush=True)
print(f'{"":52}' + ''.join(f'{v[0]:>18}' for v in VARIANTS))
for k, d in res.items():
    f = lambda x: (f'{sum(x)}/{len(x)}' if isinstance(x[0], bool) else f'{statistics.median(x):.2f}') if x else '-'
    print(f'{k:52}' + ''.join(f'{f(d.get(v[0], [])):>18}' for v in VARIANTS))
print(json.dumps(res))
