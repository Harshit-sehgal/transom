"""Copy shared files and text between Win32 OLE and GTK on an isolated desktop."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch


def gtk_peer(folder, sending, preview=False):
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk, Gdk, GLib
    import signal

    def receive(widget, context, x, y, selection, info, timestamp):
        if preview:
            # A hover read is an inspection. Only the final target may finish the drag.
            tmp = folder / 'preview.tmp'
            tmp.write_bytes(selection.get_data() or b'')
            Gdk.drag_status(context, Gdk.DragAction.COPY, timestamp)
            tmp.replace(folder / 'preview')
            return
        (folder / str(info)).write_bytes(selection.get_data())
        Gtk.drag_finish(context, True, False, timestamp)
        if info == 1:
            # Reject a third drop and exercise compositor cancellation.
            widget.drag_dest_unset()

    window = Gtk.Window()
    if sending:
        def provide(widget, context, selection, info, timestamp):
            if info == 0:
                (folder / 'move-requested').touch()
            if info == 1:
                (folder / 'empty-requested').touch()
                data = b''
            else:
                data = (folder / 'uris').read_bytes() if info == 3 else 'Transom\n★'.encode()
            selection.set(selection.get_target(), 8, data)

        def offer(info):
            mime = 'text/uri-list' if info == 3 else 'text/plain;charset=utf-8'
            action = Gdk.DragAction.COPY if info else Gdk.DragAction.MOVE
            window.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [Gtk.TargetEntry.new(mime, 0, info)], action)

        stage = 2 if os.environ['GDK_BACKEND'] == 'x11' else 0

        def ended(*args):
            nonlocal stage
            stage += 1
            offer(stage)
            (folder / f'ended-{stage}').touch()

        if os.environ['GDK_BACKEND'] == 'x11':
            window.move(700, 220)
        window.set_default_size(240, 180)
        window.set_decorated(False)
        style = Gtk.CssProvider()
        style.load_from_data(b'window { background: #0d99e5; }')
        window.get_style_context().add_provider(style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window.connect('drag-data-get', provide)
        window.connect('drag-end', ended)
        window.connect('drag-data-delete', lambda *_: (folder / 'delete-requested').touch())
        offer(stage)
    else:
        window.set_title('Transom receiver')
        if os.environ['GDK_BACKEND'] == 'x11':
            window.move(740, 20)
            window.set_default_size(310, 300)
        else:
            window.maximize()
        if preview:
            requested = False

            def motion(widget, context, x, y, timestamp):
                nonlocal requested
                if not requested:
                    target = widget.drag_dest_find_target(context, None)
                    if not target:
                        return False
                    requested = True
                    widget.drag_get_data(context, target, timestamp)
                elif (folder / 'preview').exists():
                    Gdk.drag_status(context, Gdk.DragAction.COPY, timestamp)
                return True

            formats = [Gtk.TargetEntry.new('text/plain;charset=utf-8', 0, 1)]
            window.drag_dest_set(Gtk.DestDefaults(0), formats, Gdk.DragAction.COPY)
            window.drag_dest_set_track_motion(True)
            window.connect('drag-motion', motion)
        else:
            formats = [Gtk.TargetEntry.new(name, 0, i)
                       for i, name in enumerate(('text/uri-list', 'text/plain'))]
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


if __name__ == '__main__' and sys.argv[1:2] in (['--receiver'], ['--sender'], ['--preview']):
    gtk_peer(Path(sys.argv[2]), sys.argv[1] == '--sender', sys.argv[1] == '--preview')
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_transom import T, World


class Drop(unittest.TestCase):
    def prepare(self, mixed=False, scaling="system", backend='wayland', arch='x86_64'):
        world = World(self)
        world.run.chmod(0o700)
        app = world.app(desktop={'display': backend, 'scaling': scaling}, env={'WAYLAND_DEBUG': '1'})
        (app.prefix / 'system.reg').unlink()
        downloads = world.home / 'Downloads'
        shared = downloads / 'Mélanie #1.txt'
        shared.touch()
        (app.home / 'private.txt').touch()
        (downloads / 'escape.txt').symlink_to('../private.txt')
        subprocess.run([arch + '-w64-mingw32-gcc', Path(__file__).with_suffix('.c'), '-o',
                        app.home / 'drop.exe', '-lole32', '-lgdi32', '-lshcore'], check=True)

        def start(args, **env):
            proc = subprocess.Popen(args, env=dict(os.environ, XDG_RUNTIME_DIR=str(world.run), **env))
            self.addCleanup(proc.wait, 5)
            self.addCleanup(proc.terminate)
            return proc

        if backend == 'x11':
            return world, app, downloads, '', shared, start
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

    def center(self, color, gtk, task=None):
        from PIL import ImageGrab
        for _ in range(300):
            self.assertIsNone(gtk.poll())
            if task:
                self.assertFalse(task.done())
            image = ImageGrab.grab(xdisplay=os.environ['DISPLAY'])
            pixels = [(x, y) for x in range(0, image.width, 10) for y in range(0, image.height, 10)
                      if image.getpixel((x, y))[:3] == color]
            if len(pixels) > 100:
                return tuple(sum(v) // len(pixels) for v in zip(*pixels))
            time.sleep(.15)
        self.fail(f'No window showing {color}')

    def release_offer(self, app, copies):
        # Wait for Wine to see the offer and for Weston to confirm COPY.
        # An early button release can cancel the drag before the target enters.
        event = '.action(1)' if copies else '.source_actions(2)'
        try:
            for _ in range(80):
                lines = T.read_log(app).splitlines()
                if sum('wl_data_offer' in line and event in line for line in lines) >= max(1, copies):
                    return
                time.sleep(.05)
            self.fail(f'Drag {copies} missing {event}\n' + T.read_log(app)[-1000:])
        finally:
            subprocess.run(['xdotool', 'mouseup', '1'], check=True, timeout=5)

    def test_incoming(self):
        self.incoming('wayland')

    def test_x11_utf8_mime(self):
        self.incoming('x11')

    def incoming(self, backend):
        world, app, downloads, socket, shared, start = self.prepare(backend=backend)
        private = world.home / 'private.txt'
        private.write_text('never shared')
        shared.write_text('keep')
        # A malformed URI must never be truncated to a second valid shared file.
        other = downloads / 'other.txt'
        other.touch()
        uris = [shared.as_uri(), private.as_uri(), (downloads / 'escape.txt').as_uri(), other.as_uri() + '%00x']
        (world.root / 'uris').write_text('\r\n'.join(uris) + '\r\n')
        gtk = start([sys.executable, '-I', __file__, '--sender', world.root],
                    WAYLAND_DISPLAY=socket, GDK_BACKEND=backend, NO_AT_BRIDGE='1', XDG_DATA_DIRS='/usr/local/share:/usr/share')

        def place(color, dest, task=None):
            # Place the two applications side by side using Weston's move binding.
            x, y = self.center(color, gtk, task)
            subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'keydown', 'Super_L', 'mousedown', '1',
                            'sleep', '.1', 'mousemove', str(dest), '310', 'sleep', '.2', 'mouseup', '1', 'keyup', 'Super_L'],
                           check=True, timeout=5)

        if backend == 'wayland':
            place((13, 153, 229), 820)
        else:
            self.center((13, 153, 229), gtk)
        with (patch.dict(os.environ, WAYLAND_DISPLAY=socket), patch.object(T, 'RUNTIME', runtime),
              ThreadPoolExecutor(1) as executor):
            task = executor.submit(T.sandbox, app, 'timeout 45 wine "$HOME/drop.exe" --receive', work=False)
            try:
                if backend == 'wayland':
                    place((247, 23, 83), 200, task)
                    x, y = 200, 310
                else:
                    x, y = self.center((247, 23, 83), gtk, task)
                # Both copy text and files. Wayland first rejects MOVE and drains an empty COPY.
                for attempt in range(0 if backend == 'wayland' else 2, 4):
                    subprocess.run(['xdotool', 'mousemove', '820', '310', 'mousedown', '1', 'sleep', '.2',
                                    'mousemove', '770', '310', 'sleep', '.2', 'mousemove', '520', '310', 'sleep', '.2',
                                    'mousemove', str(x + 50), str(y), 'sleep', '.2', 'mousemove', str(x), str(y)],
                                   check=True, timeout=5)
                    if backend == 'wayland':
                        self.release_offer(app, attempt)
                    else:
                        subprocess.run(['xdotool', 'sleep', '.3', 'mouseup', '1'], check=True, timeout=5)
                    markers = [world.root / f'ended-{attempt + 1}']
                    if attempt == 1:
                        markers.append(world.root / 'empty-requested')
                    if attempt == 2:
                        markers.append(downloads / 'text-ok')
                    for _ in range(80):
                        if all(p.exists() for p in markers):
                            break
                        time.sleep(.05)
                    self.assertEqual([p.name for p in markers if not p.exists()], [], T.read_log(app)[-1000:])
                    self.assertFalse((world.root / 'move-requested').exists())
                    self.assertFalse((world.root / 'delete-requested').exists())
                self.assertEqual(task.result(timeout=30), 0, T.read_log(app)[-1000:])
                if backend == 'wayland':
                    trace = T.read_log(app)
                    self.assertEqual(sum('wl_data_offer' in line and '.finish()' in line for line in trace.splitlines()), 3)
            finally:
                if not task.done():
                    T.send_line(app, 'wineserver -k')
            self.assertEqual(shared.read_text(), 'keep')
            self.assertEqual(private.read_text(), 'never shared')

    def test_roundtrip(self):
        self.roundtrip('wayland', 'x86_64')

    def test_return_to_source(self):
        self.roundtrip('wayland', 'x86_64', returning=True)

    def test_return_after_preview(self):
        self.roundtrip('wayland', 'x86_64', returning=True, preview=True)

    def test_x11_roundtrip(self):
        self.roundtrip('x11', 'x86_64')

    def test_x11_wow64_roundtrip(self):
        self.roundtrip('x11', 'i686')

    def roundtrip(self, backend, arch, returning=False, preview=False):
        world, app, downloads, socket, shared, start = self.prepare(backend=backend, arch=arch)
        shared.write_text('keep')
        gtk = start([sys.executable, '-I', __file__, '--preview' if preview else '--receiver', world.root],
                    WAYLAND_DISPLAY=socket, GDK_BACKEND=backend, NO_AT_BRIDGE='1', XDG_DATA_DIRS='/usr/local/share:/usr/share')
        with (patch.dict(os.environ, WAYLAND_DISPLAY=socket), patch.object(T, 'RUNTIME', runtime),
              ThreadPoolExecutor(1) as executor):
            command = 'timeout 80 wine "$HOME/drop.exe"' + (' --return' if returning else '')
            task = executor.submit(T.sandbox, app, command, work=False)
            try:
                x, y = self.center((247, 23, 83), gtk, task)
                dest = 80 if x > 500 else 920
                if returning:
                    # Leave OLE, cross the GTK surface, then re-enter the same Win32 thread.
                    subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'sleep', '.2', 'mousedown', '1',
                                    'sleep', '.2', 'mousemove', str((x + dest) // 2), str(y), 'sleep', '.5',
                                    'mousemove', str(dest), str(y), 'sleep', '.6'], check=True, timeout=5)
                    if preview:
                        # Wait for the complete GTK copy before re-entering Wine with the button held.
                        path = world.root / 'preview'
                        for _ in range(100):
                            if path.exists() or task.done() or gtk.poll() is not None:
                                break
                            time.sleep(.05)
                        data = path.read_bytes() if path.exists() else None
                    subprocess.run(['xdotool', 'mousemove', str(x), str(y)], check=True, timeout=5)
                    self.release_offer(app, 1)
                    if preview:
                        self.assertIsNotNone(data, 'GTK never received the hover preview')
                        self.assertEqual(data, bytes(ord('a') + i % 26 for i in range(90000)))
                    self.assertEqual(task.result(timeout=20), 0)
                    trace = T.read_log(app)
                    self.assertTrue((downloads / 'text-ok').exists())
                    self.assertEqual(trace.count('.start_drag('), 1)
                    sends = sum('wl_data_source' in line and '.send(' in line for line in trace.splitlines())
                    self.assertEqual(sends, 2 if preview else 1)
                    self.assertEqual(sum('wl_data_offer' in line and '.receive(' in line
                                         for line in trace.splitlines()), 1)
                    self.assertEqual(trace.count('.dnd_drop_performed()'), 1)
                    self.assertEqual(trace.count('.dnd_finished()'), 1)
                    self.assertEqual(trace.count('.finish()'), 1)
                    self.assertFalse((world.root / '1').exists())
                    return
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
                        self.assertEqual(result.read_bytes(), 'Transom\n★'.encode())
                self.assertEqual(task.result(timeout=30), 0)
                self.assertEqual(len((downloads / 'result').read_text().splitlines()), 5)
                self.assertEqual(shared.read_text(), 'keep')
                self.assertTrue((downloads / 'escape.txt').is_symlink())
                if backend == 'x11':
                    return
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
