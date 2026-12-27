"""Drag a shared file and text from a Win32 OLE source into an isolated GTK window."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch


def receiver(folder):
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk, Gdk, GLib
    import signal

    def receive(widget, context, x, y, selection, info, timestamp):
        (folder / str(info)).write_bytes(selection.get_data())
        Gtk.drag_finish(context, True, False, timestamp)
        if info == 1:
            # Reject a third drop and exercise compositor cancellation.
            widget.drag_dest_unset()

    window = Gtk.Window()
    window.set_title('Transom receiver')
    window.maximize()
    formats = [Gtk.TargetEntry.new(name, 0, i)
               for i, name in enumerate(('text/uri-list', 'text/plain;charset=utf-8'))]
    window.drag_dest_set(Gtk.DestDefaults.MOTION | Gtk.DestDefaults.DROP, formats, Gdk.DragAction.COPY)
    window.connect('drag-data-received', receive)
    window.show_all()

    def close():
        window.destroy()
        Gdk.Display.get_default().flush()
        Gtk.main_quit()
        return False

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, close)
    Gtk.main()


if __name__ == '__main__' and sys.argv[1:2] == ['--receiver']:
    receiver(Path(sys.argv[2]))
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class Drop(unittest.TestCase):
    def prepare(self, mixed=False, scaling="system"):
        world = World(self)
        world.run.chmod(0o700)
        app = world.app(desktop={'display': 'wayland', 'scaling': scaling}, env={'WAYLAND_DEBUG': '1'})
        (app.prefix / 'system.reg').unlink()
        downloads = world.home / 'Downloads'
        shared = downloads / 'Mélanie #1.txt'
        shared.touch()
        (app.home / 'private.txt').touch()
        (downloads / 'escape.txt').symlink_to('../private.txt')
        subprocess.run(['x86_64-w64-mingw32-gcc', Path(__file__).with_suffix('.c'), '-o',
                        app.home / 'drop.exe', '-lole32', '-lgdi32', '-lshcore'], check=True)

        def start(args, **env):
            proc = subprocess.Popen(args, env=dict(os.environ, XDG_RUNTIME_DIR=str(world.run), **env))
            self.addCleanup(proc.wait, 5)
            self.addCleanup(proc.terminate)
            return proc

        socket = 'transom-drop'
        ini = world.root / 'weston.ini'
        # Avoid leaving fading views in Weston 13's shell at shutdown.
        config = '[shell]\nanimation=none\nclose-animation=none\nstartup-animation=none\n'
        options = ['--width=1024', '--height=600']
        if mixed:
            config += ('[output]\nname=screen0\nmode=640x480\nscale=1\n'
                       '[output]\nname=screen1\nmode=640x480\nscale=2\n')
            options = ['--output-count=2']
        ini.write_text(config)
        weston = start(['weston', '--backend=x11-backend.so', '--use-pixman', '--socket=' + socket,
                        '--idle-time=0', '--config=' + str(ini), *options])
        for _ in range(100):
            if (world.run / socket).is_socket():
                break
            self.assertIsNone(weston.poll())
            time.sleep(.05)
        self.assertTrue((world.run / socket).is_socket())
        return world, app, downloads, socket, shared, start

    def test_monitor_dpi(self):
        world, app, downloads, socket, _, _ = self.prepare(mixed=True)
        with patch.dict(os.environ, WAYLAND_DISPLAY=socket), patch.object(T, 'RUNTIME', runtime):
            result = T.sandbox(app, 'timeout 60 wine "$HOME/drop.exe" --dpi', work=False)
            self.assertEqual(result, 0, T.read_log(app)[-1000:])
            self.assertEqual(sorted((downloads / 'dpi').read_text().splitlines()), ['192 192', '96 96'])

    def test_fixed_dpi(self):
        world, app, downloads, socket, _, _ = self.prepare(mixed=True, scaling='125')
        with patch.dict(os.environ, WAYLAND_DISPLAY=socket), patch.object(T, 'RUNTIME', runtime):
            result = T.sandbox(app, 'timeout 60 wine "$HOME/drop.exe" --dpi', work=False)
            self.assertEqual(result, 0, T.read_log(app)[-1000:])
            self.assertEqual((downloads / 'dpi').read_text().splitlines(), ['120 120', '120 120'])

    def test_roundtrip(self):
        from PIL import ImageGrab
        world, app, downloads, socket, shared, start = self.prepare()
        gtk = start([sys.executable, '-I', __file__, '--receiver', world.root],
                    WAYLAND_DISPLAY=socket, GDK_BACKEND='wayland', NO_AT_BRIDGE='1', XDG_DATA_DIRS='/usr/local/share:/usr/share')
        with (patch.dict(os.environ, WAYLAND_DISPLAY=socket), patch.object(T, 'RUNTIME', runtime),
              ThreadPoolExecutor(1) as executor):
            task = executor.submit(T.sandbox, app, 'timeout 80 wine "$HOME/drop.exe"', work=False)
            try:
                for _ in range(300):
                    self.assertIsNone(gtk.poll())
                    self.assertFalse(task.done())
                    image = ImageGrab.grab(xdisplay=os.environ['DISPLAY'])
                    red = [(x, y) for x in range(0, image.width, 10) for y in range(0, image.height, 10)
                           if image.getpixel((x, y))[:3] == (247, 23, 83)]
                    if len(red) > 100:
                        break
                    time.sleep(.15)
                self.assertGreater(len(red), 100)
                x, y = (sum(v) // len(red) for v in zip(*red))
                dest = 80 if x > 500 else 920
                for i in range(5):
                    subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'sleep', '.2', 'mousedown', '1',
                                    'sleep', '.2', 'mousemove', str((x + dest) // 2), str(y), 'sleep', '.5',
                                    'mousemove', str(dest), str(y), 'sleep', '.6', 'mouseup', '1'], check=True)
                    # Wait for OLE to complete before starting the next grab.
                    status = downloads / 'result'
                    for _ in range(100):
                        if (status.exists() and len(status.read_text().splitlines()) > i) or task.done():
                            break
                        time.sleep(.05)
                    self.assertTrue(status.exists() and len(status.read_text().splitlines()) > i)
                    if i >= 2:
                        continue
                    result = world.root / str(i)
                    self.assertTrue(result.exists())
                    if not i:
                        self.assertEqual([T.documents.local_path(uri) for uri in result.read_text().splitlines()], [shared])
                    else:
                        self.assertEqual(result.read_text(), 'Transom ★')
                self.assertEqual(task.result(timeout=30), 0)
                self.assertEqual(len((downloads / 'result').read_text().splitlines()), 5)
                trace = T.read_log(app)
                self.assertIn('.set_app_id("transom-demo.demo")', trace)
                self.assertEqual(trace.count('.start_drag('), 3)
                self.assertEqual(trace.count('.dnd_finished()'), 2)
            finally:
                if task.done() and task.result():
                    print(T.read_log(app)[-1000:], file=sys.stderr)


if __name__ == '__main__':
    runtime = Path(sys.argv.pop(1)).resolve()
    unittest.main()
