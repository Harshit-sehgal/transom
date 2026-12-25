"""Ends and starts that overlap, on a GitHub runner. A command counts only if its own output file is there."""
import os, random, subprocess, sys, threading, time
from pathlib import Path
T, H, N = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
random.seed(7); C = H / 'apps/putty/prefix/drive_c/hop'; C.mkdir(exist_ok=True)
def bat(n, *l): (C / f'{n}.bat').write_text('@echo off\r\n' + '\r\n'.join(l) + '\r\n')
def ex(n, t=120):
    try: return subprocess.run([T, 'exec', 'putty', 'cmd', '/c', f'C:\\hop\\{n}.bat'], stdin=-3, capture_output=True, timeout=t).returncode
    except subprocess.TimeoutExpired: print('TIMEOUT', n, flush=True); return -1
def clean(): [f.unlink() for f in C.glob('out-*')]
for k in 'abc': bat(k, f'echo x>C:\\hop\\out-{k}.txt')
# an updater: starts its successor detached and ends at once; the successor waits, then does the same
for i in range(1, 5): bat(f'u{i}', f'ping -n {1 + i % 3} 127.0.0.1 >nul', f'echo x>C:\\hop\\out-u{i}.txt', *([f'start "" /min cmd /c C:\\hop\\u{i+1}.bat'] if i < 4 else []))
def test(name, n, fn, want):
    good, t0 = 0, time.time()
    for i in range(n):
        clean(); fn(); got = {f.stem[4:] for f in C.glob('out-*')}
        good += got == want
        if got != want: print(name, i, 'got', got, flush=True)
    print(f'{name}: {good} of {n} right, {(time.time()-t0)/n:.2f} s each', flush=True); return good == n
def overlap(top):
    def f():
        th = [threading.Thread(target=lambda k=k: (time.sleep(0 if k == 'a' else random.random() * top), ex(k))) for k in 'abc']
        [x.start() for x in th]; [x.join() for x in th]
    return f
ok = test('one after another', N, lambda: [ex(k) for k in 'abc'], set('abc'))
ok &= test('three, 0 to 2.5 s apart', N, overlap(2.5), set('abc'))
ok &= test('three, 0 to 6 s apart', N, overlap(6), set('abc'))
ok &= test('updater chain', N // 4, lambda: ex('u1'), {'u1', 'u2', 'u3', 'u4'})
left = subprocess.run('pgrep -a "bwrap|wineserver"', shell=True, capture_output=True, text=True).stdout
print('left over processes:', left or 'none'); sys.exit(0 if ok and not left else 1)
