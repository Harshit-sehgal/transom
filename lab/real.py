"""Real programs, timed by themselves (not the start and end of the sandbox)."""
import json, os, re, shutil, statistics, subprocess, sys, time
from pathlib import Path
T, HOMES, ROUNDS = sys.argv[1], json.loads(sys.argv[2]), int(sys.argv[3])      # {"variant": [home, module on?]}
TOGGLE = len(sys.argv) > 4
FF = r'C:\ffmpeg.exe -hide_banner -y -benchmark -f lavfi -i testsrc2=s=%s:r=30:d=%s -an'
Z = r'"C:\Program Files\7-Zip\7z.exe"'
JOBS = {
    'ffmpeg x264 ultrafast 640x360': FF % ('640x360', 100) + ' -c:v libx264 -preset ultrafast -threads 4 -f null -',
    'ffmpeg x265 ultrafast 640x360': FF % ('640x360', 30) + ' -c:v libx265 -preset ultrafast -f null -',
    'ffmpeg vp9 realtime 640x360': FF % ('640x360', 30) + ' -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -row-mt 1 -threads 4 -f null -',
    '7-Zip bzip2, 4 threads, 1 file': Z + r' a -bt -tbzip2 -mx=1 -mmt=4 C:\o.bz2 C:\big.bin',
    '7-Zip LZMA fast, 1 file': Z + r' a -bt -mx=1 -mmt=4 C:\o.7z C:\big.bin',
    '7-Zip zip, 4 threads, 4000 files': Z + r' a -bt -tzip -mx=1 -mmt=4 C:\o.zip C:\many',
}
def server_cpu():
    t = 0
    for p in Path('/proc').glob('[0-9]*/comm'):
        try:
            if p.read_text().strip() == 'wineserver': f = (p.parent / 'stat').read_text().rsplit(')', 1)[1].split(); t = max(t, (int(f[11]) + int(f[12])) / 100)
        except OSError: pass
    return t
res = {}
for n in range(ROUNDS):
    vs = list(HOMES.items()); vs = vs[n % len(vs):] + vs[:n % len(vs)]
    for v, (h, on) in vs:
        if TOGGLE: subprocess.run(['sudo', 'modprobe', *([] if on else ['-r']), 'ntsync']); assert os.path.exists('/dev/ntsync') == on
        c = Path(h) / 'apps/sevenzip/prefix/drive_c'
        if not (c / 'many').is_dir():
            (c / 'many').mkdir()
            for i in range(4000): (c / f'many/f{i}.txt').write_text(f'{i} hello world\n' * 60)
        if not (c / 'big.bin').exists(): (c / 'big.bin').write_bytes(b''.join(os.urandom(700) + b'transom ' * 100 for _ in range(40000)))
        if not (c / 'ffmpeg.exe').exists(): shutil.copy('ffmpeg.exe', c)
        for name, line in JOBS.items():
            for f in ('o.bz2', 'o.7z', 'o.zip', 'out.txt'): (c / f).unlink(missing_ok=True)
            (c / 'j.bat').write_text(f'@echo off\r\n{line} >C:\\out.txt 2>&1\r\necho rc %errorlevel% >>C:\\out.txt\r\n')
            p = subprocess.Popen([T, 'exec', 'sevenzip', 'cmd', '/c', r'C:\j.bat'], env={**os.environ, 'TRANSOM_HOME': h}, stdin=-3, stdout=-3, stderr=-3)
            cpu = 0
            while p.poll() is None: cpu = max(cpu, server_cpu()); time.sleep(.1)
            o = (c / 'out.txt').read_text(errors='replace') if (c / 'out.txt').exists() else ''
            m = re.search(r'rtime=([\d.]+)s', o) or re.search(r'Global\s+Time\s*=\s*([\d.]+)', o)
            if 'rc 0' not in o or not m: print('BAD', v, name, o[-300:], flush=True); continue
            res.setdefault(name, {}).setdefault(v, []).append((float(m[1]), cpu))
        print('round', n, v, flush=True)
print(f'{"seconds, median (CPU of the wineserver)":44}' + ''.join(f'{v:>22}' for v in HOMES))
for k, d in res.items():
    print(f'{k:44}' + ''.join(f'{statistics.median(x[0] for x in d[v]):>13.2f} ({statistics.median(x[1] for x in d[v]):.2f})' if v in d else '  -' for v in HOMES))
print(json.dumps(res))
