"""Measure sequential launch reuse and check that the private server shuts down again."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class Warm(unittest.TestCase):
    def test_reopen(self):
        w = World(self)
        app = w.app(desktop={'warm_start': 'on'}, camera=False, microphone=False, downloads=False)
        (app.prefix / 'system.reg').unlink()
        src = app.home / 'pulse.c'
        src.write_text('''#include <stdio.h>
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    FILE *f = fopen(argv[1], "w");
    if (!f) return 2;
    return fclose(f);
}
''')
        subprocess.run(['x86_64-w64-mingw32-gcc', src, '-o', app.home / 'probe.exe'], check=True)
        with (patch.object(T, 'RUNTIME', runtime), patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=''),
              ThreadPoolExecutor(1) as executor):
            start = time.monotonic()
            task = executor.submit(T.sandbox, app, 'wine "$HOME/probe.exe" cold', work=False)
            for marker, timeout in (('cold', 60), ('reopen', 15)):
                if marker == 'reopen':
                    time.sleep(1)
                    start = time.monotonic()
                    self.assertTrue(T.send_line(app, 'wine "$HOME/probe.exe" reopen'))
                while not (app.home / marker).is_file():
                    if task.done() or time.monotonic() - start > timeout:
                        self.fail(f'{marker} failed: {T.read_log(app)[-500:]}')
                    time.sleep(.05)
                print(marker, round(1000 * (time.monotonic() - start)), 'ms')
            self.assertEqual(task.result(timeout=25), 0)
            self.assertFalse(T.send_line(app, ''))


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
