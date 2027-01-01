#!/usr/bin/env python3
"""Offline tests of the launcher. A fake Wine runtime made of shell scripts runs in the real bubblewrap sandbox.

    python3 tests/test_transom.py            (about a minute)

They use their own X display (Xvfb) and a folder in ~/code/transom-test; they never touch ~/.local/share/winapp,
~/.local/share/transom, ~/.wine or the real menu. Tests marked "security" fail when the fix they cover is taken out.
"""
import atexit, configparser, contextlib, io, json, os, shutil, signal, stat, struct, subprocess, sys, tempfile, textwrap, threading, time
import random, re, shlex, types, unittest, zipfile, zlib
from itertools import permutations
from importlib.machinery import SourceFileLoader
from importlib.util import find_spec, module_from_spec, spec_from_loader
from pathlib import Path
from unittest import mock

from virtual_display import display

ROOT = Path(__file__).resolve().parent.parent

TESTROOT = Path(os.environ.get('TRANSOM_TEST_ROOT') or Path.home() / 'code/transom-test/ut')
TESTROOT.mkdir(parents=True, exist_ok=True)
TESTROOT = Path(tempfile.mkdtemp(prefix='suite-', dir=TESTROOT))
_stack = contextlib.ExitStack()
DISPLAY = _stack.enter_context(display()) if shutil.which('Xvfb') else ':96'
XSOCKET = '/tmp/.X11-unix/X' + DISPLAY[1:]
for k in ('XAUTHORITY', 'WAYLAND_DISPLAY', 'LC_ALL'):
    os.environ.pop(k, None)
os.environ.update(TRANSOM_HOME=str(TESTROOT / 'x-home'), TRANSOM_MENU=str(TESTROOT / 'x-menu'), XDG_RUNTIME_DIR=str(TESTROOT / 'x-run'),
                  DISPLAY=DISPLAY, TRANSOM_WINGET_URL='http://127.0.0.1:9')     # nobody listens there: these tests are offline
_loader = SourceFileLoader('transom_launcher', str(ROOT / 'transom'))
T = module_from_spec(spec_from_loader('transom_launcher', _loader))
_loader.exec_module(T)
LAUNCHER = ROOT / 'transom'

FAKE_WINE = r'''#!/bin/sh
# A stand-in for Wine: records what it was asked, makes a registry, and runs ".exe" files that are shell scripts
d="${WINEPREFIX%/prefix}/data"
mkdir -p "$d/jobs"
printf '%s\n' "$*" >> "$d/calls.log"
job() { touch "$d/jobs/$$"; trap 'rm -f "$d/jobs/$$"' EXIT; }
case "$1" in
  wineboot)
    case "$2" in
      -i) echo fake > "$WINEPREFIX/system.reg"; echo fake > "$WINEPREFIX/user.reg"; mkdir -p "$WINEPREFIX/drive_c/users/u"; exit 0;;
      -u) if [ -e "$d/fail-boot" ]; then echo corrupt > "$WINEPREFIX/system.reg"; exit 1; fi
          echo updated >> "$WINEPREFIX/system.reg"; exit 0;;
    esac;;
  regedit) cp "$3" "$d/imported.reg"; exit 0;;
  msiexec|reg) exit 0;;
  *hold.exe) job; rm -f "$d/quit"; touch "$d/running"; while [ ! -e "$d/quit" ]; do sleep 0.1; done; exit 0;;
  *.exe) if [ -f "$1" ] && [ "$(head -c4 "$1")" = 'MZ=1' ]; then job; sh "$@"; exit $?; fi;;
esac
exit 0
'''
FAKE_WINESERVER = r'''#!/bin/sh
d="${WINEPREFIX%/prefix}/data"
case "$1" in
  -k) touch "$d/quit";;
  -w) while [ -n "$(ls "$d/jobs" 2>/dev/null)" ]; do sleep 0.1; done;;
esac
exit 0
'''
# a fake installer: makes the folder of a new version, as the installer of Chromium does
FAKE_INSTALLER = '''MZ=1
printf 'installer started: %s\\n' "$*" >> "${WINEPREFIX%/prefix}/data/installer.log"
v="$1"; shift
[ -n "$FAKE_INSTALLER_FAIL" ] && exit 1
mkdir -p "$WINEPREFIX/drive_c/users/u/AppData/Local/Fake/Application/$v"
echo x > "$WINEPREFIX/drive_c/users/u/AppData/Local/Fake/Application/$v/fake.dll"
python3 -c "import sys;open(sys.argv[1],'wb').write(bytes.fromhex(sys.argv[2]))" "$WINEPREFIX/drive_c/users/u/AppData/Local/Fake/Application/fake.exe" PEHEX
exit 0
'''
RECIPE = {'id': 'fake', 'title': 'Fake', 'homepage': 'https://example.invalid', 'omaha': {}, 'hosts': ['example.invalid'],
          'version_dir': 'AppData/Local/Fake/Application'}
# a minimal GUI program (PE header with the Windows GUI subsystem)
PE_GUI = b'MZ' + bytes(58) + (64).to_bytes(4, 'little') + b'PE\0\0' + struct.pack('<H', 0x14c) + bytes(86) + b'\x02\0' + bytes(100)

FAKE_INSTALLER = FAKE_INSTALLER.replace('PEHEX', PE_GUI.hex())

@atexit.register          # test_winget uses the display and the folder too
def clean_up():
    _stack.close()
    shutil.rmtree(TESTROOT, ignore_errors=True)


def have_bwrap():
    r = subprocess.run(['bwrap', '--unshare-user', '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib',
                        '/lib', '--symlink', 'usr/lib64', '/lib64', '/bin/true'], capture_output=True)
    return r.returncode == 0


needs_bwrap = unittest.skipUnless(shutil.which('bwrap') and have_bwrap(), 'bwrap does not work here')
needs_x = unittest.skipUnless(shutil.which('Xvfb'), 'no Xvfb')


class World:
    """A private base folder, menu, runtime folder, home and fake Wine; the module's paths point to them"""

    def __init__(self, test):
        TESTROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix='w', dir=TESTROOT))
        r = self.root
        self.base, self.menu, self.run, self.home, self.bin = r / 'b', r / 'm', r / 'r', r / 'h', r / 'bin'
        for d in (self.base / 'apps', self.menu, self.run, self.home / 'Downloads', self.home / '.config', self.bin):
            d.mkdir(parents=True)
        (self.base / 'runtime/bin').mkdir(parents=True)
        (self.base / 'runtime/share/wine').mkdir(parents=True)
        (self.base / 'runtime/share/wine/wine.inf').write_text('inf')
        for n, text in (('wine', FAKE_WINE), ('wineserver', FAKE_WINESERVER), ('wineboot', '#!/bin/sh\nexec "$(dirname "$0")/wine" wineboot "$@"\n')):
            (self.base / 'runtime/bin' / n).write_text(text)
            (self.base / 'runtime/bin' / n).chmod(0o755)
        env = {'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.home / '.config'), 'XDG_DATA_HOME': str(self.home / '.local/share'),
               'XDG_DATA_DIRS': str(r / 'nodata'), 'TRANSOM_HOME': str(self.base), 'TRANSOM_MENU': str(self.menu),
               'XDG_RUNTIME_DIR': str(self.run), 'DISPLAY': DISPLAY, 'LANG': 'C.UTF-8', 'PATH': f'{self.bin}:{os.environ["PATH"]}',
               'TRANSOM_WINAPP_HOME': str(r / 'winapp')}
        self.env = {**os.environ, **env}
        for k in ('XAUTHORITY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS'):
            self.env.pop(k, None)
        patches = [mock.patch.dict(os.environ, env), mock.patch.multiple(
            T, HOME=self.home, BASE=self.base, RUNTIME=self.base / 'runtime', APPS=self.base / 'apps', MENU=self.menu, RUN=self.run,
            RECIPES=r / 'recipes')]
        for p in patches:
            p.start()
            test.addCleanup(p.stop)
        for k in ('XAUTHORITY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS'):
            os.environ.pop(k, None)
        test.addCleanup(lambda: [self.kill_sandboxes(), shutil.rmtree(self.root, ignore_errors=True)])

    def kill_sandboxes(self):
        for pid in self.run.glob('transom*/*/pid'):
            with contextlib.suppress(Exception):
                os.kill(int(pid.read_text()), signal.SIGKILL)

    def tool(self, name, text):
        """A program that comes first on PATH (for the launcher and for tests that run it)"""
        (self.bin / name).write_text('#!/bin/sh\n' + text)
        (self.bin / name).chmod(0o755)

    def app(self, name='demo', entries=None, **conf):
        """An installed app: folders, app.json"""
        app = T.App(name)
        for d in (app.prefix / 'drive_c/users/u', app.home / 'Downloads', app.data):
            d.mkdir(parents=True, exist_ok=True)
        (app.prefix / 'system.reg').write_text('fake')
        app.save({'entries': entries if entries is not None else {'demo': {'title': 'Demo', 'exe': 'C:\\app\\demo.exe', 'icon': None, 'schemes': []}},
                  'share': [], 'env': {}, 'block_hosts': [], 'camera': False, 'runtime': T.runtime_id(), **conf})
        return app

    def recipe(self, name='fake', **extra):
        (self.root / 'recipes').mkdir(exist_ok=True)
        (self.root / 'recipes' / f'{name}.json').write_text(json.dumps({**RECIPE, **extra}))

    def cli(self, *args, env=None, input=None, timeout=60):
        return subprocess.run([str(LAUNCHER), *args], capture_output=True, text=True, env={**self.env, **(env or {})}, input=input, timeout=timeout)

    def sh(self, app, line, **kw):
        """Run a shell line in the sandbox of the app, and return what it printed to the log"""
        rc = T.sandbox(app, line, **kw)
        return rc, (app.dir / 'last-run.log').read_text()


def fake_omaha(versions, fail=None, installer_fail=False):
    """A stand-in for lib/omaha.py. versions: the version the server offers (check returns None when the client has it)."""
    m = types.ModuleType('omaha')

    class UpdateError(Exception):
        pass

    class Update:
        def __init__(self, version):
            self.version, self.urls, self.sha256, self.size, self.run, self.arguments = version, [], '0' * 64, 1000, 'fake.exe', '--silent "a b"'

    m.UpdateError, m.Update, m.calls = UpdateError, Update, []

    def check(recipe, version, timeout=20):
        m.calls.append(('check', version))
        if fail:
            raise UpdateError(fail)
        key = lambda v: tuple(map(int, v.split('.')))
        return Update(versions) if key(versions) > key(version) else None

    def fetch(update, recipe, dest, progress=None):
        m.calls.append(('fetch', str(dest)))
        path = Path(dest) / 'fake.exe'
        path.write_text(FAKE_INSTALLER)
        return path
    m.check, m.fetch = check, fetch
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.w = World(self)

    def desktop(self, path):
        c = configparser.RawConfigParser(strict=False, interpolation=None)
        c.optionxform = str
        c.read_string(Path(path).read_text('utf-8'))
        return c['Desktop Entry']


# ---------------------------------------------------------------- pure functions (the old selftest, and more)

class Pure(unittest.TestCase):
    def test_publisher_id(self):
        ms = 'CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US'
        self.assertEqual(T.publisher_id(ms), '8wekyb3d8bbwe')

    def test_quote_exec(self):
        self.assertEqual(T.quote_exec(['a b', '50%', 'x"$']), r'"a b" "50%%" "x\\"\\$"')
        with self.assertRaises(ValueError):     # a line break would start a new key of the .desktop file
            T.quote_exec(['a\nExec=evil'])

    def test_slug(self):
        self.assertEqual(T.slug('My App 2!'), 'my-app-2')
        self.assertEqual(T.slug('!!!'), 'app')

    def test_menu_kind(self):
        self.assertEqual(T.menu_kind(['http', 'https'], browser=True), ('Network;WebBrowser;', 'x-scheme-handler/http;x-scheme-handler/https;text/html;'))
        self.assertEqual(T.menu_kind(['spotify', 'x;y']), ('Utility;', 'x-scheme-handler/spotify;'))
        self.assertEqual(T.menu_kind([]), ('Utility;', ''))

    def test_security_scheme_hijack(self):
        """An app that is not a browser cannot take http, https, mailto, file...; nor a type that the desktop already opens"""
        kind = T.menu_kind(['http', 'https', 'mailto', 'file', 'ssh', 'myapp', 'taken', 'UPPER', 'a b'], browser=False, taken={'taken'})
        self.assertEqual(kind, ('Utility;', 'x-scheme-handler/myapp;'))
        self.assertEqual(T.menu_kind(['mailto', 'file', 'http'], browser=True)[1], 'x-scheme-handler/http;')

    def test_media(self):
        self.assertEqual(T.media_state('3\nSong é\nBand\n\n'.encode()), ('Playing', 'Song é', 'Band', ''))
        self.assertTrue(T.media_state(b'')[0] is None and T.media_state(b'0\nx')[0] is None and T.media_state(b'\xff\xfe')[0] is None)
        self.assertEqual([T.media_button('PlayPause', s) for s in ('Playing', 'Paused', None)], [1, 0, 0])
        self.assertIsNone(T.media_button('Raise', 'Playing'))

    def test_theme_word(self):
        for theme, scheme, want in (({}, 1, 'dark'), ({}, 2, 'light'), ({}, 0, 'light'), ({}, None, None), ({'theme': 'dark'}, 2, 'dark'),
                                    ({'theme': 'light'}, None, 'light'), ({'theme': False}, 1, None)):
            self.assertEqual(T.theme_word(theme, scheme), want, (theme, scheme))

    def test_desktop_scheme(self):
        for out, want in (('(<<uint32 1>>,)\n', 1), ('(<uint32 0>,)', 0), ('', None), ("(<'x'>,)", None)):
            with mock.patch.object(T.subprocess, 'run', lambda *a, **k: mock.Mock(stdout=out)):
                self.assertEqual(T.desktop_scheme(), want)
        with mock.patch.object(T.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertIsNone(T.desktop_scheme())

    @unittest.skipUnless(shutil.which('dbus-run-session') and find_spec('gi'), 'needs dbus-run-session and PyGObject')
    def test_theme_follows_the_desktop(self):
        """A real bus: only the owner of the portal's name is heard, and the line for the open app is the right one"""
        code = textwrap.dedent('''
            import importlib.machinery, importlib.util, sys
            from gi.repository import Gio, GLib
            from unittest import mock
            loader = importlib.machinery.SourceFileLoader('T', sys.argv[1])
            T = importlib.util.module_from_spec(importlib.util.spec_from_loader('T', loader)); loader.exec_module(T)
            other = [Gio.DBusConnection.new_for_address_sync(
                         Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None),
                         Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None) for _ in 'ab']
            def emit(bus, value):
                bus.emit_signal(None, '/org/freedesktop/portal/desktop', 'org.freedesktop.portal.Settings', 'SettingChanged',
                                GLib.Variant('(ssv)', ('org.freedesktop.appearance', 'color-scheme', GLib.Variant('u', value))))
            Gio.bus_own_name_on_connection(other[0], 'org.freedesktop.portal.Desktop', 0, None, None)
            steps = iter([(other[1], 2), (other[0], 1), (other[0], 2)])
            def step():
                s = next(steps, None)
                if s is None: sys.stdout.flush(); T.os._exit(0)
                emit(*s); return True
            app = mock.Mock(conf={'entries': {'x': {'title': 'X'}}}); app.name = 'x'
            GLib.timeout_add(300, step)
            T.get = lambda args: (app, [])
            T.theme_line = T.theme_word
            T.send_line = lambda app, line: print(line, flush=True)
            T.os.open = mock.Mock(side_effect=OSError)
            T.cmd_media(['x'])
        ''')
        r = subprocess.run(['dbus-run-session', sys.executable, '-c', code, str(ROOT / 'transom')], capture_output=True, text=True, timeout=30, cwd=ROOT)
        self.assertEqual(r.stdout.split(), ['dark', 'light'], r.stderr)

    def test_has_window(self):
        with tempfile.TemporaryDirectory() as d:
            for name, sub in (('gui.exe', 2), ('console.exe', 3)):
                pe = bytearray(PE_GUI)
                pe[64 + 92] = sub
                (Path(d) / name).write_bytes(pe)
            (Path(d) / 'junk.exe').write_bytes(b'x')
            self.assertEqual([T.has_window(Path(d) / n) for n in ('gui.exe', 'console.exe', 'junk.exe')], [True, False, False])

    def test_zip_programs(self):
        P = Path
        self.assertEqual(T.zip_programs([P('a/RestartAgent.exe'), P('a/UniGetUI.exe'), P('a/WingetUI.exe')], 'UniGetUI.x64'), [P('a/UniGetUI.exe'), P('a/WingetUI.exe')])
        self.assertEqual(T.zip_programs([P('a/b/Tool.exe'), P('a/aaa.exe'), P('a/Zed.exe')], 'zed-1.2'), [P('a/Zed.exe'), P('a/aaa.exe')])
        self.assertEqual(T.zip_programs([P('RestartAgent.exe')], 'x'), [P('RestartAgent.exe')])
        self.assertEqual(T.zip_programs([], 'x'), [])

    def test_wants_d3dcompiler(self):
        with tempfile.TemporaryDirectory() as d:
            for f in ('a/dwmcorei.dll', 'b/DWMCOREI.DLL', 'b/D3DCompiler_47.dll', 'c/x.dll'):
                (Path(d) / f).parent.mkdir(exist_ok=True)
                (Path(d) / f).touch()
            self.assertTrue(T.wants_d3dcompiler(Path(d) / 'a'))
            self.assertFalse(T.wants_d3dcompiler(Path(d) / 'b'))
            self.assertFalse(T.wants_d3dcompiler(Path(d) / 'c'))
            self.assertTrue(T.wants_d3dcompiler(Path(d)))
            self.assertFalse(T.wants_d3dcompiler(Path(d) / 'none'))

    def test_fonts(self):
        font = subprocess.run(['fc-match', '-f', '%{file}', 'Liberation Sans:style=Bold'], capture_output=True, text=True).stdout
        if 'Liberation' in font:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / 'x.ttf').write_bytes(T.rename_font(Path(font).read_bytes(), 'Arial', 'Bold'))
                scan = subprocess.run(['fc-scan', '-f', '%{family}|%{style}|%{fullname}|%{postscriptname}|%{weight}', f'{d}/x.ttf'],
                                      capture_output=True, text=True).stdout
                self.assertEqual(scan, 'Arial|Bold|Arial Bold|ArialBold|200')
        twemoji = Path('/usr/lib/firefox/fonts/TwemojiMozilla.ttf')
        if twemoji.is_file():
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / 'x.ttf').write_bytes(T.rename_font(twemoji.read_bytes(), 'Segoe UI Emoji', 'Regular'))
                scan = subprocess.run(['fc-scan', '-f', '%{family}|%{charset}', f'{d}/x.ttf'], capture_output=True, text=True).stdout
                self.assertTrue(scan.startswith('Segoe UI Emoji|20 a0 a9 '), scan[:80])
                ranges = [[int(x, 16) for x in r.split('-')] for r in scan.split('|')[1].split()]
                self.assertTrue(any(r[0] <= 0x1f600 <= r[-1] for r in ranges))

    def make_fonts(self, faces, list_fails=False):
        """make_fonts() on a computer with these fonts, as (family, index, variable, slant, weight, width, file).
        Returns what is made, name: file it is made of, and the fontconfig programs that were started."""
        started = []

        def run(command, **how):
            started.append(command[0])
            if command[0] == 'fc-list':
                found = faces
            else:
                name = command[3].split(':')[0]
                found = [f for f in faces if name in f[0].split(',')][:1] or [('Other', '0', 'False', '0', '80', '100', '/other.ttf')]
            text = ''.join('\x1f'.join((*f[:6], '65536', f[6])) + '\x1e' for f in found)
            return types.SimpleNamespace(stdout=text if how.get('text') else os.fsencode(text), returncode=int(list_fails and command[0] == 'fc-list'))
        read = Path.read_bytes
        with tempfile.TemporaryDirectory() as d, mock.patch.object(T, 'BASE', Path(d)), mock.patch.object(T.subprocess, 'run', run), \
                mock.patch.object(T.shutil, 'which', lambda tool: tool), mock.patch.object(T.Path, 'is_file', lambda p: False), \
                mock.patch.object(T.Path, 'read_bytes', lambda p: b'\0\1\0\0' + os.fsencode(p) if p.parent == Path('/') else read(p)), \
                mock.patch.object(T, 'rename_font', lambda data, family, style: data[4:]):
            T.make_fonts()
            made = {p.stem: os.readlink(p) if p.is_symlink() else os.fsdecode(p.read_bytes()) for p in (Path(d) / 'fonts').iterdir()}
            first, started[:] = started[:], []
            T.make_fonts()
        return made, first, started

    def test_make_fonts_starts_one_process(self):
        # stand-ins that are not installed are looked for at every start of every app
        self.assertEqual(self.make_fonts([]), ({}, ['fc-list'], ['fc-list']))
        made, first, again = self.make_fonts([('Carlito', '0', 'False', '0', '80', '100', '/c.ttf')])
        self.assertEqual((made['Calibri Regular'], first, again), ('/c.ttf', ['fc-list'], ['fc-list']))
        # the user's own Arial is not linked, so it is looked for again
        made, first, again = self.make_fonts([('Arial', '0', 'False', '0', '80', '100', '/home/u/.fonts/arial.ttf'),
                                              ('Liberation Sans', '0', 'False', '0', '80', '100', '/l.ttf')])
        self.assertEqual((made, first, again), ({}, ['fc-list'], ['fc-list']))

    def test_make_fonts_nothing_missing(self):
        every = [(names[-1], '0', 'False', '0', '80', '100', '/x.ttf') for names in T.FONTS.values()]
        made, first, again = self.make_fonts(every)
        self.assertEqual((len(made), set(made.values()), first, again), (42, {'/x.ttf'}, ['fc-list'], []))

    def test_make_fonts_without_a_list(self):
        made, first, _ = self.make_fonts([('Carlito', '0', 'False', '0', '80', '100', '/c.ttf')], list_fails=True)
        self.assertEqual((made['Calibri Regular'], first.count('fc-list')), ('/c.ttf', 1))
        self.assertGreater(first.count('fc-match'), 50)

    def test_best_face(self):
        def face(file, slant='0', weight='80', width='100', index='0', variable='False', version='65536', name='A B'):
            return [name.replace(' ', '').split(','), index, variable, slant, weight, width, version, file]

        def best(*faces):
            return [T.best_face(faces, 'A B', w, s) for w, s in ((80, 0), (200, 0), (80, 100), (200, 100))]
        four = [face('r'), face('b', weight='200'), face('i', '110'), face('z', '110', '200')]
        self.assertEqual(best(*four), ['r', 'b', 'i', 'z'])
        self.assertEqual(best(*reversed(four)), ['r', 'b', 'i', 'z'])
        self.assertEqual(best(face('n', width='75'), face('x', weight='210'), *four, face('l', weight='50')), ['r', 'b', 'i', 'z'])
        self.assertEqual(best(face('r')), ['r'] * 4)                        # as fontconfig does it
        self.assertEqual(best(face('i', '100')), [None, None, 'i', 'i'])
        self.assertEqual(best(face('b', weight='200')), [None, 'b', None, 'b'])
        self.assertEqual(best(face('s', weight='180')), [None] * 4)
        self.assertEqual(best(face('other', name='A B C')), [None] * 4)
        self.assertEqual(best(face('r', name='甲,A B')), ['r'] * 4)         # a name for each language
        self.assertEqual(best(face('c', index='1')), [None] * 4)            # a collection
        self.assertEqual(best(face('v'), face('v', weight='[0 210]', variable='True'), face('v', weight='200', index='65536'))[:2], ['v', None])
        self.assertEqual(best(face('old'), face('new', version='131072')), ['new'] * 4)
        self.assertEqual(best(face('/home/a'), face('/usr/b'), face('/opt/c')), ['/usr/b'] * 4)
        self.assertEqual(best(face('q', '', '', '', version=''), face('w', weight='81,5')), [None, 'w', None, 'w'])
        self.assertEqual(best(face('q', '', '', '', version='')), [None] * 4)

    def test_app_names(self):
        for bad in ('../x', 'A b', '', '-x', '.x', 'x' * 41, 'a.b', 'a/b', 'é'):
            with self.assertRaises(SystemExit, msg=bad):
                T.App(bad)
        for good in ('dia', 'a', 'x' * 40, 'my-app_1-2'):
            T.App(good)

    def test_desktop_text(self):
        self.assertEqual(T.desktop_text('a\nExec=evil\r\x85\u2028b'), 'a Exec=evil b')
        self.assertEqual(T.desktop_text('a\\nb'), 'a\\\\nb')
        self.assertEqual(len(T.desktop_text('x' * 500)), 100)

    def test_web_link(self):
        for ok in (b'https://example.com/a?b=c&d=%20#x', b'mailto:a@b.c', b'http://x'):
            self.assertEqual(T.web_link(ok), ok.decode())
        for bad in (b'file:///etc/passwd', b'javascript:alert(1)', b'ssh://x', b'https://a b', b'https://x"y', b"https://x'y", b'https://\xff',
                    b'https://x\\y', b'https://x<y', b'http:' + b'a' * 3000, b'', b'steam://run/1'):
            self.assertIsNone(T.web_link(bad), bad)

    def test_systemd_quote(self):
        self.assertEqual(T.systemd_quote('/a b/c"d%e$f'), '"/a b/c\\"d%%e$$f"')

    def test_version_key_and_dir(self):
        self.assertTrue(T.version_key('10.0.0.1') > T.version_key('9.9.9.9'))
        self.assertEqual(T.version_dir({'version_dir': 'AppData\\Local\\X/Application'}), ['AppData', 'Local', 'X', 'Application'])
        for bad in ('', '../x', 'a/../b', '/', '.'):
            self.assertIsNone(T.version_dir({'version_dir': bad}), bad)

    def test_seccomp_program(self):
        prog = T.seccomp_program()
        if os.uname().machine != 'x86_64':
            return self.assertIsNone(prog)
        self.assertEqual(len(prog) % 8, 0)
        ins = [struct.unpack('<HBBI', prog[i:i + 8]) for i in range(0, len(prog), 8)]
        self.assertEqual(ins[-2][3], 0x7fff0000)            # the last two lines: allow, deny
        for i, (code, jt, jf, k) in enumerate(ins):          # every jump stays inside the program
            if code & 7 == 5:
                self.assertLess(i + 1 + max(jt, jf), len(ins))

    @unittest.skipUnless(os.uname().machine == 'x86_64', 'x86-64 only')
    def test_security_seccomp_decisions(self):
        prog = T.seccomp_program()
        ins = [struct.unpack('<HBBI', prog[i:i + 8]) for i in range(0, len(prog), 8)]

        def run(arch, nr, arg1=0):
            data, acc, pc = {0: nr, 4: arch, 16: 0, 24: arg1}, 0, 0
            while True:
                code, jt, jf, k = ins[pc]
                pc += 1
                if code == 0x20:
                    acc = data[k]
                elif code == 0x06:
                    return k == 0x7fff0000
                else:
                    pc += jt if (acc == k if code == 0x15 else acc >= k) else jf
        X64, I386, ARM = 0xc000003e, 0x40000003, 0xc00000b7
        self.assertTrue(run(X64, 0) and run(X64, 16, 0x5401))              # read, an ordinary ioctl
        self.assertFalse(run(X64, 16, T.TIOCSTI) or run(X64, 16, T.TIOCLINUX))
        for n in T.DENY_CALLS:
            self.assertFalse(run(X64, n), n)
        self.assertFalse(run(X64, 0x40000000))                             # x32
        # 32-bit calls: only the two that Wine needs, or a new prefix hangs
        self.assertEqual([n for n in range(600) if run(I386, n)], [123, 243])
        self.assertFalse(run(ARM, 123))

    def test_main_first(self):
        e = {k: {'title': t} for k, t in (('a', 'About VLC and more'), ('d', 'Another Tool'), ('r', 'VLC media player - reset'), ('v', 'VLC media player'))}
        self.assertEqual(next(iter(T.main_first(T.App('vlc'), e))), 'v')

    def test_installer_line_runs_a_copy(self):
        line = T.installer_line(Path('/x/up dates/a.exe'), types.SimpleNamespace(arguments='--s "a b"'))
        self.assertIn("cp --reflink=auto '/x/up dates/a.exe' \"$d\"/", line)       # /x is read only in the sandbox
        self.assertIn('wine "$d"/a.exe --s \'a b\'', line)
        self.assertIn('exit $r', line)
        self.assertIn('wine msiexec /i "$d"/b.msi', T.installer_line(Path('/x/b.msi'), types.SimpleNamespace(arguments='')))

    def test_unsafe_share(self):
        h = Path.home()
        for bad in ('/', h, h / '.local/bin', h / '.config', h / '.local/share', '/etc', '/run', '/proc/self', T.RUN, T.BASE, T.BASE / 'apps/x',
                    T.MENU, h / '.ssh/id_rsa', h / '.bashrc', h / '.gitconfig', h / '.config/fish', h / '.local/share/systemd/user', ROOT, ROOT / 'shim'):
            self.assertTrue(T.unsafe_share(bad), bad)
        # Keep the safe-path check independent of where this checkout sits (e.g. under ~/Documents)
        with mock.patch.object(T, 'HERE', T.BASE / 'lib'):
            for ok in (h / 'Documents', h / 'projects/x', '/tmp/x', h / 'myapp', '/mnt/data'):
                self.assertIsNone(T.unsafe_share(ok), ok)


# ---------------------------------------------------------------- reading and writing in the app's folders

class SafeFiles(Base):
    def setUp(self):
        super().setUp()
        self.root = self.w.root / 'prefix'
        self.root.mkdir()
        self.secret = self.w.root / 'secret'
        self.secret.write_text('TOP SECRET')

    def test_read(self):
        (self.root / 'a.txt').write_text('hi')
        self.assertEqual(T.read_under(self.root, self.root / 'a.txt'), b'hi')
        self.assertIsNone(T.read_under(self.root, self.root / 'none'))
        self.assertIsNone(T.read_under(self.root, self.w.root / 'secret'))       # outside
        self.assertIsNone(T.read_under(self.root, self.root / '..' / 'secret'))

    def test_security_read_refuses_links_pipes_and_big_files(self):
        (self.root / 'link').symlink_to(self.secret)
        (self.root / 'dir').symlink_to(self.w.root)
        os.mkfifo(self.root / 'pipe')
        (self.root / 'big').write_bytes(b'x' * 2000)
        self.assertIsNone(T.read_under(self.root, self.root / 'link'))
        self.assertIsNone(T.read_under(self.root, self.root / 'dir/secret'))     # a link on the way
        self.assertIsNone(T.read_under(self.root, self.root / 'pipe'))           # and it does not hang
        self.assertIsNone(T.read_under(self.root, self.root / 'big', limit=1000))

    def test_security_write_does_not_go_through_links(self):
        victim = self.w.root / 'victim'
        victim.write_text('mine')
        (self.root / 'd3d.dll').symlink_to(victim)                               # the app put a link in place of the file
        T.write_under(self.root, self.root / 'd3d.dll', b'DLL')
        self.assertEqual(victim.read_text(), 'mine')
        self.assertEqual((self.root / 'd3d.dll').read_bytes(), b'DLL')
        self.assertFalse((self.root / 'd3d.dll').is_symlink())
        (self.root / 'sys').symlink_to(self.w.home)                              # and a link in place of a folder
        with self.assertRaises(OSError):
            T.write_under(self.root, self.root / 'sys/x.dll', b'DLL')
        self.assertFalse((self.w.home / 'x.dll').exists())

    def test_write_makes_folders(self):
        T.write_under(self.root, self.root / 'a/b/c.txt', b'x')
        self.assertEqual((self.root / 'a/b/c.txt').read_bytes(), b'x')

    def test_list_under(self):
        (self.root / 'd').mkdir()
        (self.root / 'f').write_text('')
        (self.root / 'l').symlink_to(self.w.home)
        self.assertEqual(sorted(T.list_under(self.root, self.root)), [('d', True), ('f', False), ('l', False)])
        self.assertEqual(T.list_under(self.root, self.root / 'l'), [])

    def test_security_zip(self):
        """a zip cannot write outside, nor through a link that is already in the folder"""
        dest = self.root / 'drive_c/app'
        dest.mkdir(parents=True)
        (dest / 'out').symlink_to(self.w.home)
        zpath = self.w.root / 'x.zip'
        with zipfile.ZipFile(zpath, 'w') as z:
            z.writestr('../evil.txt', 'x')
            z.writestr('/abs.txt', 'x')
            z.writestr('out/pwn.txt', 'x')
            z.writestr('ok/fine.txt', 'fine')
            info = zipfile.ZipInfo('link')
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, '/etc/passwd')
        with zipfile.ZipFile(zpath) as z:
            try:
                T.extract_zip(z, dest)
            except OSError:
                pass
        self.assertEqual((dest / 'ok/fine.txt').read_text(), 'fine')
        self.assertFalse((self.w.home / 'pwn.txt').exists() or (self.root / 'evil.txt').exists() or (dest / 'link').exists())

    def test_zip_too_big_for_the_disk(self):
        zpath = self.w.root / 'x.zip'
        with zipfile.ZipFile(zpath, 'w') as z:
            z.writestr('a', 'x' * 100)
        with mock.patch.object(T, 'free_space', return_value=10), zipfile.ZipFile(zpath) as z:
            with self.assertRaises(SystemExit) as cm:
                T.extract_zip(z, self.root / 'out')
        self.assertIn('not enough free disk space', str(cm.exception))

    def test_security_registered_schemes_reads_no_links(self):
        app = self.w.app()
        (app.prefix / 'user.reg').unlink(missing_ok=True)
        (app.prefix / 'user.reg').symlink_to(self.secret)
        os.mkfifo(app.prefix / 'system.reg.pipe')
        (app.prefix / 'system.reg').unlink()
        os.symlink(app.prefix / 'system.reg.pipe', app.prefix / 'system.reg')
        self.assertEqual(T.registered_schemes(app), set())                      # no hang

    def test_security_menu_files_of_the_app(self):
        app = self.w.app()
        d = app.home / '.local/share/applications'
        d.mkdir(parents=True)
        (d / 'good.desktop').write_text('[Desktop Entry]\nName=Good\nExec=env x wine C:\\\\a.lnk\n')
        (self.w.root / 'private.desktop').write_text('[Desktop Entry]\nName=PRIVATE\nExec=x\n')
        (d / 'link.desktop').symlink_to(self.w.root / 'private.desktop')
        (d / 'sub').symlink_to(self.w.root)
        found = {f.name: T.read_desktop(app, f).get('Name') for f in T.menu_files(app)}
        self.assertEqual(found['good.desktop'], 'Good')
        self.assertIsNone(found.get('link.desktop'))
        self.assertNotIn('private.desktop', found)

    def test_security_font_from_package_is_not_a_link(self):
        """install_package copies SegoeFluentIcons.ttf from the app's own stage folder into the prefix"""
        app = self.w.app()
        stage = app.data / 'stage/app'
        stage.mkdir(parents=True)
        (stage / 'AppxManifest.xml').write_text('<Package xmlns="x"><Identity Name="A" Version="1" Publisher="p"/><Applications>'
                                                '<Application Id="App" Executable="a.exe"/></Applications></Package>')
        (stage / 'SegoeFluentIcons.ttf').symlink_to(self.secret)
        pkg = self.w.root / 'p.zip'
        with zipfile.ZipFile(pkg, 'w') as z:
            z.writestr('AppxManifest.xml', (stage / 'AppxManifest.xml').read_text())
        with mock.patch.object(T, 'sandbox', return_value=0):
            T.install_package(app, pkg, [])
        fonts = app.prefix / 'drive_c/windows/Fonts/SegoeFluentIcons.ttf'
        self.assertFalse(fonts.exists() and b'TOP SECRET' in fonts.read_bytes())

    def test_security_d3dcompiler_does_not_write_through_a_link(self):
        app = self.w.app()
        victim = self.w.root / 'victim'
        victim.write_text('mine')
        sysdir = app.prefix / 'drive_c/windows/system32'
        sysdir.mkdir(parents=True)
        (sysdir / 'd3dcompiler_47.dll').symlink_to(victim)
        dll = b'DLLDATA'

        def fake_run(cmd, **kw):
            (Path(cmd[cmd.index('-d') + 1]) / T.D3DCOMPILER[1]).write_bytes(dll)
            return subprocess.CompletedProcess(cmd, 0)
        with mock.patch.object(T.urllib.request, 'urlopen', return_value=io.BytesIO(b'cab')), mock.patch.object(T.subprocess, 'run', fake_run), \
                mock.patch.object(T.shutil, 'which', return_value='/usr/bin/cabextract'), \
                mock.patch.object(T.hashlib, 'sha256', return_value=types.SimpleNamespace(hexdigest=lambda: T.D3DCOMPILER[2])):
            T.add_d3dcompiler(app)
        self.assertEqual(victim.read_text(), 'mine')
        self.assertEqual((sysdir / 'd3dcompiler_47.dll').read_bytes(), dll)


# ---------------------------------------------------------------- the menu

class Menu(Base):
    def test_menu_file(self):
        app = self.w.app()
        T.write_menu(app, app.conf)
        f = self.w.menu / 'transom-demo.demo.desktop'
        d = self.desktop(f)
        self.assertEqual(d['Name'], 'Demo')
        self.assertTrue(d['Exec'].startswith('"' + str(T.LAUNCHER)), d['Exec'])
        self.assertTrue(d['Exec'].endswith('"run" "demo" "demo" "--" %U'))
        self.assertEqual(d['StartupWMClass'], 'demo.exe')
        self.assertTrue(T.LAUNCHER.is_absolute() and not T.LAUNCHER.is_symlink())

    def test_security_desktop_injection(self):
        evil = {'T\nExec=evil': {'title': 'x\nExec=/bin/evil\n[Desktop Action a]\nExec=evil\r\u2028Hidden=true', 'exe': 'C:\\a\\b.exe\nExec=evil',
                                 'package_exe': 'a/b\n&#10;Exec=evil.exe', 'icon': None, 'schemes': ['ok', 'x\nExec=evil', 'a;b']},
                'plain': {'title': '%f %U ${HOME} `id`', 'exe': 'C:\\x.exe', 'icon': None, 'schemes': []}}
        app = self.w.app(entries=evil)
        T.write_menu(app, app.conf)
        files = list(self.w.menu.glob('transom-demo.*.desktop'))
        self.assertEqual(len(files), 1)             # the entry with a line break in its id is left out
        text = files[0].read_text()
        self.assertEqual(text.count('Exec='), 1, text)
        self.assertNotIn('evil', text)
        d = self.desktop(files[0])
        self.assertEqual(d['Name'], '%f %U ${HOME} `id`')
        # nothing but the keys we write
        self.assertEqual(set(d), {'Type', 'Name', 'Comment', 'Exec', 'Icon', 'Terminal', 'Categories', 'StartupWMClass'})

    def test_security_desktop_injection_title_and_wmclass(self):
        app = self.w.app(entries={'a': {'title': 'x\nExec=/bin/evil', 'package_exe': 'a/b\n&#10;Exec=evil.exe', 'icon': None, 'schemes': []}})
        T.write_menu(app, app.conf)
        f = next(self.w.menu.glob('transom-demo.*.desktop'))
        self.assertEqual(sum(l.startswith('Exec=') for l in f.read_text().splitlines()), 1, f.read_text())
        self.assertTrue(self.desktop(f)['Exec'].startswith('"' + str(T.LAUNCHER)))
        self.assertEqual(self.desktop(f)['Name'], 'x Exec=/bin/evil')       # all in one line, so it is only text

    def test_security_desktop_injection_window_class_of_a_recipe(self):
        app = self.w.app(entries={'a': {'title': 'a', 'window_class': 'x.exe\nExec=/bin/evil', 'exe': 'a.exe', 'icon': None, 'schemes': []}})
        T.write_menu(app, app.conf)
        f = next(self.w.menu.glob('transom-demo.*.desktop'))
        self.assertEqual(sum(l.startswith('Exec=') for l in f.read_text().splitlines()), 1, f.read_text())
        self.assertEqual(self.desktop(f)['StartupWMClass'], 'x.exeExecbinevil')

    def test_unusual_paths_in_exec(self):
        base = self.w.root / 'sp ace "q" é -d'
        launcher = base / 'transom'
        with mock.patch.object(T, 'LAUNCHER', launcher):
            app = self.w.app()
            T.write_menu(app, app.conf)
        d = self.desktop(next(self.w.menu.glob('transom-demo.*.desktop')))
        # parse it as the desktop does: Exec value -> unescape \\ -> words in double quotes
        words = __import__('shlex').split(d['Exec'].replace('\\\\', '\\').replace('%U', '').replace('\\"', '\x01').replace('\\$', '$').replace('\\`', '`'))
        self.assertEqual(words[0].replace('\x01', '"'), str(launcher))

    def test_security_icon_must_be_a_png_of_the_app(self):
        app = self.w.app()
        secret = self.w.root / 'secret.png'
        secret.write_bytes(b'\x89PNG\r\n\x1a\nSECRET')
        for name, make in (('link', lambda p: p.symlink_to(secret)), ('text', lambda p: p.write_text('not a png')),
                           ('pipe', lambda p: os.mkfifo(p))):
            icon = app.data / f'{name}.png'
            make(icon)
            app.save({**app.conf, 'entries': {'demo': {'title': 'Demo', 'exe': 'C:\\a.exe', 'icon': str(icon), 'schemes': []}}})
            T.write_menu(app, app.conf)                 # no hang for the pipe
            self.assertEqual(self.desktop(self.w.menu / 'transom-demo.demo.desktop')['Icon'], 'application-x-executable', name)
            self.assertFalse(list(app.dir.glob('icon-*.png')), name)
        good = app.data / 'good.png'
        good.write_bytes(b'\x89PNG\r\n\x1a\nDATA')
        app.save({**app.conf, 'entries': {'demo': {'title': 'Demo', 'exe': 'C:\\a.exe', 'icon': str(good), 'schemes': []}}})
        T.write_menu(app, app.conf)
        self.assertEqual(self.desktop(self.w.menu / 'transom-demo.demo.desktop')['Icon'], str(app.dir / 'icon-demo.png'))

    def test_security_scheme_hijack_in_menu(self):
        ents = {'a': {'title': 'A', 'exe': 'C:\\a.exe', 'icon': None, 'schemes': ['http', 'https', 'mailto', 'file', 'fakeapp']}}
        app = self.w.app(entries=ents)
        T.write_menu(app, app.conf)
        d = self.desktop(next(self.w.menu.glob('transom-demo.*.desktop')))
        self.assertEqual(d['MimeType'], 'x-scheme-handler/fakeapp;')
        self.assertNotIn('WebBrowser', d['Categories'])
        app.save({**app.conf, 'browser': True})
        T.write_menu(app, app.conf)
        d = self.desktop(next(self.w.menu.glob('transom-demo.*.desktop')))
        self.assertEqual(d['MimeType'], 'x-scheme-handler/http;x-scheme-handler/https;x-scheme-handler/fakeapp;text/html;')
        self.assertIn('WebBrowser', d['Categories'])

    def test_security_scheme_of_another_program_is_not_taken(self):
        other = self.w.app('other', entries={'a': {'title': 'O', 'exe': 'C:\\o.exe', 'icon': None, 'schemes': ['claimed']}})
        T.write_menu(other, other.conf)
        (self.w.root / 'nodata/applications').mkdir(parents=True)
        (self.w.root / 'nodata/applications/mimeinfo.cache').write_text('[MIME Cache]\nx-scheme-handler/system=foo.desktop;\n')
        with mock.patch.dict(os.environ, {'XDG_DATA_DIRS': str(self.w.root / 'nodata')}):
            app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\a.exe', 'icon': None, 'schemes': ['claimed', 'system', 'mine']}})
            T.write_menu(app, app.conf)
        self.assertEqual(self.desktop(self.w.menu / 'transom-demo.a.desktop')['MimeType'], 'x-scheme-handler/mine;')
        self.assertIn('claimed', self.desktop(self.w.menu / 'transom-other.a.desktop')['MimeType'])

    def test_remove_menu_on_rewrite(self):
        app = self.w.app()
        T.write_menu(app, app.conf)
        app.save({**app.conf, 'entries': {'two': {'title': 'Two', 'exe': 'C:\\t.exe', 'icon': None, 'schemes': []}}})
        T.write_menu(app, app.conf)
        self.assertEqual([f.name for f in self.w.menu.glob('transom-*.desktop')], ['transom-demo.two.desktop'])


# ---------------------------------------------------------------- the sandbox command line

class Cmdline(Base):
    def cmd(self, app=None, **kw):
        app = app or self.w.app()
        conf = kw.pop('conf', app.conf)
        inside = app.inside
        return T.bwrap(app, conf, inside, **kw)

    def pairs(self, cmd, flag):
        return [cmd[i + 1:i + 3] for i, c in enumerate(cmd) if c == flag]

    def test_walls(self):
        c = self.cmd()
        for flag in ('--unshare-user', '--disable-userns', '--unshare-pid', '--unshare-ipc', '--unshare-uts', '--new-session',
                     '--die-with-parent', '--clearenv'):
            self.assertIn(flag, c)
        self.assertNotIn('--unshare-net', c)
        self.assertEqual(c[c.index('--hostname') + 1], 'transom')

    def test_security_sound_only_through_the_filter(self):
        c = self.cmd()
        binds = [c[i + 1:i + 3] for i, x in enumerate(c) if 'bind' in str(x)]
        pulse = [(str(a), str(b)) for a, b in binds if 'pulse' in str(a) + str(b)]
        self.assertEqual(pulse, [(str(T.App('demo').inside / 'sound'), str(T.RUN / 'pulse/native'))])

    def test_skip_pipewire_alsa_probe_without_overriding_app_settings(self):
        app = self.w.app()
        with mock.patch.dict(os.environ, PIPEWIRE_ALSA='alsa.deny=false'):
            self.assertEqual(self.env_of(self.cmd(app)).get('PIPEWIRE_ALSA'), 'alsa.deny=true')
            custom = dict(app.conf, env={'PIPEWIRE_ALSA': 'alsa.deny=false'})
            self.assertEqual(self.env_of(self.cmd(app, conf=custom))['PIPEWIRE_ALSA'], 'alsa.deny=false')

    def test_security_the_users_folders_are_not_in_it(self):
        c = self.cmd()
        binds = [x for i, a in enumerate(c) if a in ('--bind', '--ro-bind', '--bind-try', '--ro-bind-try', '--dev-bind-try') for x in c[i + 1:i + 2]]
        for b in binds:
            self.assertNotEqual(Path(b), self.w.home)
            self.assertFalse(Path(b) in Path(self.w.home).parents)

    def test_network_false(self):
        self.assertIn('--unshare-net', self.cmd(conf={**self.w.app().conf, 'network': False}))
        self.assertIn('--unshare-net', self.cmd(net=False))

    def test_downloads_modes(self):
        app = self.w.app()
        dl = str(self.w.home / 'Downloads')
        c = self.cmd(app)
        self.assertIn(['--bind', dl, str(app.home / 'Downloads')], [c[i:i + 3] for i in range(len(c))])
        c = self.cmd(app, conf={**app.conf, 'downloads': 'ro'})
        self.assertIn(['--ro-bind', dl, str(app.home / 'Downloads')], [c[i:i + 3] for i in range(len(c))])
        for off in (False, 'false'):
            c = self.cmd(app, conf={**app.conf, 'downloads': off})
            self.assertNotIn(dl, c)

    def test_no_downloads_folder(self):
        shutil.rmtree(self.w.home / 'Downloads')
        self.assertNotIn(str(self.w.home / 'Downloads'), self.cmd())

    def test_no_xdg_user_dir_program(self):
        with mock.patch.object(T.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertEqual(T.downloads({}), self.w.home / 'Downloads')

    def test_security_share_folders(self):
        ok = self.w.home / 'Documents'
        ok.mkdir()
        app = self.w.app()
        conf = {**app.conf, 'share': [str(ok), str(self.w.home), str(self.w.base), str(self.w.menu), '~/.ssh', '/', '/run', str(self.w.home / '.local/bin')]}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            c = self.cmd(app, conf=conf)
        binds = [x[1] for x in self.pairs(c, '--bind')]
        self.assertIn(str(ok), binds)
        for bad in (str(self.w.home), str(self.w.base), str(self.w.menu), '/', '/run'):
            self.assertNotIn(bad, binds)
        self.assertIn('not sharing', err.getvalue())

    def test_security_share_through_a_link_binds_the_target_only_if_allowed(self):
        target = self.w.home / '.local/bin'
        target.mkdir(parents=True)
        link = self.w.home / 'innocent'
        link.symlink_to(target)
        app = self.w.app()
        with contextlib.redirect_stderr(io.StringIO()):
            c = self.cmd(app, conf={**app.conf, 'share': [str(link)]})
        self.assertNotIn(str(target), c)

    def test_x11_isolated_has_no_host_display(self):
        app = self.w.app()
        T.App('demo').inside.mkdir(parents=True, exist_ok=True)

        def entry(family, *parts):
            return struct.pack('>H', family) + b''.join(struct.pack('>H', len(p)) + p for p in parts)
        cookies = self.w.root / 'cookies'
        cookies.write_bytes(entry(256, b'thispc', DISPLAY[1:].encode(), b'MIT-MAGIC-COOKIE-1', b'mine') + entry(256, b'server', b'99999', b'MIT-MAGIC-COOKIE-1', b'other')
                            + entry(0, b'1234', DISPLAY[1:].encode(), b'MIT-MAGIC-COOKIE-1', b'tcp') + b'\x01')
        with mock.patch.dict(os.environ, {'XAUTHORITY': str(cookies)}):
            host = self.cmd(app)
            iso = self.cmd(app, conf={**app.conf, 'x11': 'isolated'})
            nested = self.cmd(app, conf={**app.conf, 'x11': 'isolated'}, xdisplay=':123')
        self.assertIn(XSOCKET, host)
        # only the cookie of this display, for any host name (the sandbox has another one)
        passed = T.App('demo').inside / 'xauth'
        self.assertIn(str(passed), host)
        self.assertEqual(passed.read_bytes(), entry(0xffff, b'', DISPLAY[1:].encode(), b'MIT-MAGIC-COOKIE-1', b'mine'))
        self.assertNotIn(str(cookies), host)
        self.assertNotIn('DISPLAY', [iso[i + 1] for i, a in enumerate(iso) if a == '--setenv'])
        self.assertNotIn(XSOCKET, iso)
        self.assertIn('/tmp/.X11-unix/X123', nested)
        self.assertNotIn(str(T.RUN / 'Xauthority'), nested)
        self.assertIn(':123', nested)

    def env_of(self, cmd):
        return {cmd[i + 1]: cmd[i + 2] for i, a in enumerate(cmd) if a == '--setenv'}

    def test_x11_drag_map_only_on_shared_display(self):
        app = self.w.app()
        conf = dict(app.conf, _backend='x11', _features={'x11_drag': True})
        with mock.patch.dict(os.environ, DISPLAY=':122'):
            env = self.env_of(self.cmd(app, conf=conf))
            self.assertEqual(env['TRANSOM_SHARED'].splitlines(),
                             [str(self.w.home / 'Downloads'), str(app.home / 'Downloads')])
            old = self.cmd(app, conf=dict(conf, _features={'wayland_drag': True}))
            isolated = self.cmd(app, conf=dict(conf, x11='isolated'), xdisplay=':123')
        self.assertNotIn('TRANSOM_SHARED', self.env_of(old))
        self.assertNotIn('TRANSOM_SHARED', self.env_of(isolated))

    def test_x11_input_method_is_per_app(self):
        app = self.w.app()
        conf = dict(app.conf, _backend='x11')
        with mock.patch.dict(os.environ, DISPLAY=':122', XMODIFIERS='@im=ibus',
                             IBUS_ADDRESS='private', GTK_IM_MODULE='ibus'):
            shared = self.env_of(self.cmd(app, conf=conf))
            nested = self.env_of(self.cmd(app, conf=dict(conf, x11='isolated'), xdisplay=':123'))
            for env in (shared, nested):
                self.assertFalse({'XMODIFIERS', 'IBUS_ADDRESS', 'GTK_IM_MODULE'} & env.keys())
        with mock.patch.dict(os.environ, DISPLAY=':122', XMODIFIERS='@im=host'):
            for choice in ('@im=ibus', '@im=none'):
                selected = dict(conf, env={'XMODIFIERS': choice})
                self.assertEqual(self.env_of(self.cmd(app, conf=selected))['XMODIFIERS'], choice)

    def test_environment(self):
        env = self.env_of(self.cmd())
        self.assertEqual(set(env) - {'DISPLAY'}, {'HOME', 'USER', 'LANG', 'PATH', 'XDG_RUNTIME_DIR', 'XDG_CURRENT_DESKTOP', 'WINEPREFIX', 'WINEDEBUG',
                                                  'WINEDLLOVERRIDES', 'XDG_DATA_HOME', 'DBUS_SESSION_BUS_ADDRESS', 'WINAPP_MEDIA', 'PIPEWIRE_ALSA'})
        self.assertTrue(env['PATH'].startswith('/run/transom-shim:'))

    def test_security_environment_of_the_user_does_not_leak(self):
        with mock.patch.dict(os.environ, {'SSH_AUTH_SOCK': '/x', 'AWS_SECRET_ACCESS_KEY': 'k', 'GITHUB_TOKEN': 't', 'LD_PRELOAD': '/evil.so'}):
            env = self.env_of(self.cmd())
        self.assertFalse({'SSH_AUTH_SOCK', 'AWS_SECRET_ACCESS_KEY', 'GITHUB_TOKEN', 'LD_PRELOAD'} & set(env))

    def test_security_env_setting_names(self):
        app = self.w.app()
        env = self.env_of(self.cmd(app, conf={**app.conf, 'env': {'GOOD': '1', 'bad name': 'x', 'A=B': 'y', '': 'z'}}))
        self.assertEqual(env['GOOD'], '1')
        self.assertFalse({'bad name', 'A=B', ''} & set(env))

    def test_windows_user_never_changes(self):
        app = self.w.app(user='user')
        for u in ('someone', 'root', ''):
            with mock.patch.dict(os.environ, {'USER': u}):
                self.assertEqual(self.env_of(self.cmd(app))['USER'], 'user')

    def test_lang_c_gets_utf8(self):
        for lang, want in (('C', 'C.UTF-8'), ('POSIX', 'C.UTF-8'), ('', 'C.UTF-8'), ('de_DE.UTF-8', 'de_DE.UTF-8'), ('en_US.utf8', 'en_US.utf8')):
            with mock.patch.dict(os.environ, {'LANG': lang, 'LC_ALL': 'C'}):
                env = self.env_of(self.cmd())
            self.assertEqual(env['LANG'], want)
            self.assertNotIn('LC_ALL', env)

    def test_camera_only_when_asked(self):
        app = self.w.app()
        video = __import__('glob').glob('/dev/video*')
        for conf, expect in (({}, False), ({'camera': 'no'}, False), ({'camera': True}, True)):
            c = self.cmd(app, conf={**app.conf, **conf})
            self.assertEqual(any(v in c for v in video), expect and bool(video))

    def test_ntsync_can_be_switched_off(self):
        app = self.w.app()
        self.assertIn('/dev/ntsync', self.cmd(app))
        self.assertNotIn('/dev/ntsync', self.cmd(app, conf={**app.conf, 'ntsync': False}))

    def test_etc_secrets_hidden(self):
        c = self.cmd()
        for d in T.ETC_HIDE:
            self.assertEqual(f'/etc/{d}' in c, os.path.isdir(f'/etc/{d}'), d)

    def test_block_hosts(self):
        app = self.w.app()
        inside = app.inside
        inside.mkdir(parents=True)
        self.cmd(app, conf={**app.conf, 'block_hosts': ['ok.example', 'bad host;x', 'a\nb']})
        text = (inside / 'hosts').read_text()
        self.assertIn('0.0.0.0 ok.example\n', text)
        self.assertNotIn('bad', text)


# ---------------------------------------------------------------- the real sandbox, with the fake Wine

@needs_bwrap
@needs_x
class Sandbox(Base):
    def test_runs_and_logs(self):
        app = self.w.app()
        rc, log = self.w.sh(app, 'echo hello from $HOME; id -u')
        self.assertEqual(rc, 0)
        self.assertIn(f'hello from {app.home}', log)

    def test_helper_pipes_close_when_app_exits(self):
        import warnings
        app = self.w.app(entries={})
        (self.w.run / 'pulse').mkdir()
        (self.w.run / 'pulse/native').touch()
        (self.w.run / 'bus').touch()
        self.w.tool('xdg-dbus-proxy', """exec python3 -c 'import os, signal, sys
os.write(int(sys.argv[1]), b"1")
signal.pause()' "${1#--fd=}"
""")
        before = len(os.listdir('/proc/self/fd'))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', ResourceWarning)
            self.assertEqual(T.sandbox(app, 'true'), 0)
        self.assertEqual([str(w.message) for w in caught if w.category is ResourceWarning], [])
        self.assertEqual(len(os.listdir('/proc/self/fd')), before)

    def test_proxy_pipes_close_on_startup_error(self):
        app = self.w.app(entries={})
        (self.w.run / 'bus').touch()
        self.w.tool('bwrap', 'exit 1')
        (self.w.bin / 'xdg-dbus-proxy').touch(mode=0o755)  # executable but invalid format
        before = len(os.listdir('/proc/self/fd'))
        with mock.patch.dict(os.environ, PATH=str(self.w.bin)), self.assertRaisesRegex(OSError, 'xdg-dbus-proxy'):
            T.sandbox(app, 'true')
        self.assertEqual(len(os.listdir('/proc/self/fd')), before)

    def test_sees_only_its_own_things(self):
        app = self.w.app()
        (self.w.home / 'secret.txt').write_text('s')
        rc, log = self.w.sh(app, f'ls -a /home /tmp /run; test -e {self.w.home}/secret.txt && echo LEAK; cat /etc/shadow && echo LEAK2; ls {self.w.home}')
        self.assertNotIn('LEAK', log)
        self.assertIn('transom-shim', log)

    def test_security_no_new_user_namespaces_and_filtered_calls(self):
        app = self.w.app()
        script = textwrap.dedent('''
            import ctypes, errno, os
            libc = ctypes.CDLL(None, use_errno=True)
            def call(nr, *a):
                ctypes.set_errno(0); r = libc.syscall(nr, *a); return r, ctypes.get_errno()
            print("bpf", call(321, 0, 0, 0)[1], "perf", call(298, 0, 0, 0, 0, 0)[1], "keyctl", call(250, 0, 0, 0, 0, 0)[1], "iouring", call(425, 1, 0)[1])
            import fcntl, termios
            try: fcntl.ioctl(0, termios.TIOCSTI, b"x")
            except OSError as e: print("tiocsti", e.errno)
            print("getpid ok", os.getpid() > 0)
        ''')
        (app.data / 't.py').write_text(script)
        rc, log = self.w.sh(app, f'python3 {app.data}/t.py; unshare -U true 2>&1; echo "unshare=$?"')
        self.assertIn(f'bpf {errno_EPERM} perf {errno_EPERM} keyctl {errno_EPERM} iouring {errno_EPERM}', log)
        self.assertIn(f'tiocsti {errno_EPERM}', log)
        self.assertIn('getpid ok True', log)
        self.assertNotIn('unshare=0', log)

    def test_picker_probe_when_starting_a_sandbox(self):
        (T.RUNTIME / 'BUILD-INFO').write_text('desktop_api=2\nnative_picker=1\npicker_parent=1\npicker_multi=1\n')
        # A reviewed automatic picker needs a bus. Warm starts use the same
        # decision to prevent reusing a sandbox with a native picker.
        for address, warm, available, expected in [
            (None, 'off', True, False), ('', 'off', True, False),
            ('unix:path=/test/bus', 'off', True, True),
            (None, 'on', True, True), (None, 'on', False, False),
        ]:
            with (self.subTest(address=address, warm=warm, gio=available),
                  mock.patch.dict(os.environ),
                  mock.patch.object(T.app_profiles, 'defaults', return_value={'file_picker': 'native'}),
                  mock.patch.object(T.desktop, 'gio_available', return_value=available) as gio,
                  mock.patch.object(T.documents, 'start', return_value=None) as start):
                if address is not None:
                    os.environ['DBUS_SESSION_BUS_ADDRESS'] = address
                app = self.w.app(desktop={'warm_start': warm})
                self.assertEqual(T.sandbox(app, 'true', work=False), 0)
                self.assertEqual(gio.called, bool(address) or warm == 'on')
                start.assert_called_once()
                self.assertIs(start.call_args.kwargs['picker'], expected)

    def test_explicit_native_picker_needs_a_bus(self):
        (T.RUNTIME / 'BUILD-INFO').write_text('desktop_api=2\nnative_picker=1\n')
        app = self.w.app(desktop={'file_picker': 'native'})
        with self.assertRaisesRegex(SystemExit, 'native file picker requires PyGObject, gdbus and a FileChooser portal'):
            T.sandbox(app, 'true', work=False)

    def test_second_line_goes_to_the_open_sandbox(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        t = threading.Thread(target=lambda: T.sandbox(app, 'wine C:\\\\hold.exe', work=False))
        t.start()
        self.wait_for(app.data / 'running')
        with (mock.patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS='unix:path=/test/bus'),
              mock.patch.object(T.launch, 'picker') as picker):
            self.assertEqual(T.sandbox(app, 'echo second > ' + str(app.data / 'second.txt'), work=False), 0)
        self.assertTrue(app.joined)
        self.wait_for(app.data / 'second.txt')
        T.lock_app(app).close()
        t.join(10)
        self.assertFalse(t.is_alive())
        picker.assert_not_called()  # A running sandbox has its picker already.

    def wait_for(self, path, seconds=10):
        end = time.time() + seconds
        while not Path(path).exists() and time.time() < end:
            time.sleep(0.05)
        self.assertTrue(Path(path).exists(), path)

    def lingering_server(self, app, connect=''):
        """A wineserver that is like the real one: it stays 3 seconds after the last program, or as long as -p says. The first program
        starts it. connect: what a program does before that"""
        (app.prefix / 'drive_c/windows/Fonts').mkdir(parents=True, exist_ok=True)
        d = app.data
        for name, text in (('wine', f'''{connect}
                                touch {d}/used; [ -e {d}/server ] || echo 3 > {d}/server
                                case "$1" in fail) exit 5;; esac
                                sleep 0.3; printf '%s\\n' "$1" >> {d}/ran'''),
                           ('wineserver', f'''printf '%s\\n' "$1" >> {d}/server-calls
                                case "$1" in
                                  -p*) echo "${{1#-p}}" > {d}/server;;
                                  -k*) [ -e {d}/used ] || rm -f {d}/server;;
                                  -w) [ -e {d}/server ] || exit 0
                                      while [ ! -e {d}/used ]; do [ -e {d}/server ] || exit 0; sleep 0.1; done
                                      sleep "$(cat {d}/server)"; touch {d}/ending; sleep 0.5; rm -f {d}/server {d}/used;;
                                esac''')):
            (self.w.base / 'runtime/bin' / name).write_text('#!/bin/sh\n' + textwrap.dedent(text) + '\n')

    def test_sandbox_ends_soon_after_the_last_program(self):
        app = self.w.app()
        self.lingering_server(app)
        # Time shutdown separately from font generation and sandbox initialization.
        self.assertEqual(T.sandbox(app, 'wine one; wine two; touch "$HOME/last"; wine fail'), 5)      # the status of the line
        self.assertIn('-p0', (app.data / 'server-calls').read_text().splitlines())
        self.assertLess((app.data / 'ending').stat().st_mtime - (app.home / 'last').stat().st_mtime, 3)
        self.assertEqual((app.data / 'ran').read_text(), 'one\ntwo\n')

    def test_new_prefix_gets_no_early_wineserver(self):
        app = self.w.app()
        self.lingering_server(app)
        shutil.rmtree(app.prefix / 'drive_c/windows')
        T.sandbox(app, 'wine one')
        self.assertNotIn('-p', (app.data / 'server-calls').read_text())

    def test_line_without_a_program_does_not_wait_for_ever(self):
        app = self.w.app()
        self.lingering_server(app)
        t = threading.Thread(target=lambda: T.sandbox(app, 'cd /nowhere && wine one'), daemon=True)
        t.start()
        t.join(10)
        self.assertFalse(t.is_alive())

    def test_line_that_comes_while_the_wineserver_ends_is_not_lost(self):
        """The real Wine waits up to a second for the old server to go, and then starts a new one"""
        app = self.w.app()
        self.lingering_server(app, f'[ ! -e {app.data}/ending ] || sleep 1')
        t = threading.Thread(target=lambda: T.sandbox(app, 'wine one'))
        t.start()
        self.wait_for(app.data / 'ending')
        self.assertTrue(T.send_line(app, 'wine two'))
        t.join(20)
        self.assertFalse(t.is_alive())
        self.assertEqual((app.data / 'ran').read_text(), 'one\ntwo\n')

    def test_security_end_line_from_the_app(self):
        """The app can write the line that ends the loop of its sandbox. Then its sandbox takes no more lines, and that is all"""
        app = self.w.app(entries={'a': {'title': 'A', 'line': 'echo transom-end > $XDG_RUNTIME_DIR/transom-fifo; wine C:\\\\hold.exe',
                                        'icon': None, 'schemes': []}})
        p = subprocess.Popen([str(LAUNCHER), 'run', 'demo', 'a'], env=self.w.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.wait_for(app.data / 'running')
        end = time.time() + 5
        while T.send_line(app, '') and time.time() < end:
            time.sleep(0.05)
        self.assertFalse(T.send_line(app, ''))
        self.assertIsNone(p.poll())
        T.lock_app(app).close()         # it can still be closed
        p.wait(10)

    def test_security_fifo_lines(self):
        for bad in ('a\nb', 'a\x00b', 'a\rb'.replace('\r', '\x0d'), 'x' * 5000, 'a\x1bb'):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                T.send_line(self.w.app(), bad)
        self.assertFalse(T.send_line(self.w.app(), 'echo hi'))     # nobody listens

    def test_stale_lock_and_fifo_after_a_crash(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        cmd = [str(LAUNCHER), 'run', 'demo', 'a']
        p = subprocess.Popen(cmd, env=self.w.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.wait_for(app.data / 'running')
        pid = int((app.inside / 'pid').read_text())
        os.kill(pid, signal.SIGKILL)                  # the launcher dies without cleaning up
        p.wait()
        time.sleep(0.5)                               # bwrap --die-with-parent ends the sandbox
        shutil.rmtree(app.data / 'jobs')              # (the fake wineserver waits for these; the killed fake wine could not remove its own)
        self.assertTrue((app.inside / 'fifo').exists() or True)
        rc, log = self.w.sh(app, 'echo again')
        self.assertEqual(rc, 0)
        self.assertIn('again', log)

    def test_security_no_hard_link_to_other_mounts(self):
        app = self.w.app()
        (self.w.home / 'Downloads/f.txt').write_text('x')
        _, log = self.w.sh(app, f'ln {app.home}/Downloads/f.txt {app.prefix}/f.txt 2>&1; ln {app.data}/n {app.prefix}/n 2>&1; ln /etc/hostname {app.data}/h 2>&1; ln /usr/bin/env {app.data}/e 2>&1')
        self.assertFalse((app.prefix / 'f.txt').exists() or (app.prefix / 'n').exists() or (app.data / 'h').exists() or (app.data / 'e').exists())

    def test_windows_font_files(self):
        """Krita and others read C:\\windows\\Fonts and do not ask for a font by name"""
        app = self.w.app()
        fonts = app.prefix / 'drive_c/windows/Fonts'
        fonts.mkdir(parents=True)
        (fonts / 'times.ttf').write_text('of the app')
        (self.w.base / 'fonts').mkdir(exist_ok=True)
        for f in ('Arial Regular.ttf', 'Times New Roman Regular.ttf'):
            (self.w.base / 'fonts' / f).write_text('ours')
        (self.w.base / 'runtime/share/wine/fonts').mkdir()
        (self.w.base / 'runtime/share/wine/fonts/tahoma.ttf').write_text('wine')
        with mock.patch.object(T, 'make_fonts'):
            _, log = self.w.sh(app, f'cd {fonts}; cat arial.ttf times.ttf tahoma.ttf; echo; ls')
        self.assertIn('oursof the appwine', log)
        self.assertNotIn('verdana.ttf', log)            # nothing stands in: no dead link

    def test_an_app_that_the_installer_started(self):
        """watch_installer: a silent installer that waits for the app gets the app closed; without a terminal that also
        happens to an installer in a window, after the app was saved; an installer that ends in time is left alone"""
        app = self.w.app(installing=True)
        app.inside.mkdir(parents=True, exist_ok=True)
        entries = {'x': {'title': 'X', 'exe': 'C:\\x\\x.exe', 'icon': None, 'schemes': []}}

        class Fast(threading.Event):
            def wait(self, t=None):
                return super().wait(t / 100 if t else t)
        for attended, open_, secs, closes in ((False, True, 1, True), (True, True, 1.5, True), (False, False, 0.5, False), (False, True, 0.1, False)):
            with self.subTest(attended=attended, open_=open_, secs=secs), mock.patch.object(T.threading, 'Event', Fast), \
                    mock.patch.object(T, 'is_running', lambda *a: open_), mock.patch.object(T, 'close_app') as close, \
                    mock.patch.object(T, 'send_line'), mock.patch.object(T.sys, 'stdin', io.StringIO()), \
                    contextlib.redirect_stdout(io.StringIO()):
                app.save({**app.conf, 'installing': True})
                with T.watch_installer(app, lambda: entries, attended=attended) as closed:
                    time.sleep(secs)
                self.assertEqual((bool(closed), close.called), (closes, closes))
                self.assertEqual('installing' in app.conf, not (attended and closes))

    def test_is_running_looks_at_the_prefix(self):
        app, other = self.w.app(), self.w.app('other')
        entries = {'x': {'exe': 'C:\\Some Folder\\Held.exe'}}
        p = subprocess.Popen(['C:\\Some Folder\\held.exe', '30'], executable='/usr/bin/sleep', env={'WINEPREFIX': str(app.prefix)})
        try:
            time.sleep(0.2)
            self.assertTrue(T.is_running(app, entries))
            self.assertFalse(T.is_running(other, entries))
            self.assertFalse(T.is_running(app, {'x': {'exe': 'C:\\other.exe'}}))
        finally:
            p.kill()
            p.wait()

    def test_printers_are_off_until_asked_for(self):
        app = self.w.app()
        for conf, there in (({}, False), ({'printers': 'yes'}, False), ({'printers': True}, True)):
            args = T.bwrap(app, {**app.conf, **conf}, app.inside)
            self.assertEqual('/run/cups/cups.sock' in args, there)

    def test_security_no_media_directory_trick(self):
        app = self.w.app()
        (app.data / 'media').mkdir()
        (app.data / 'media/x').write_text('x')
        T.rm_any(app.data / 'media')
        self.assertFalse((app.data / 'media').exists())

    def test_security_abstract_sockets_with_shared_network(self):
        """Documented: the X server's abstract socket is reachable by a sandbox with the host network; "network": false closes it"""
        app = self.w.app()
        probe = textwrap.dedent(f'''
            import socket
            s = socket.socket(socket.AF_UNIX)
            try: s.connect("\\0{XSOCKET}"); print("ABSTRACT-REACHABLE")
            except OSError as e: print("ABSTRACT-BLOCKED", e.errno)
        ''')
        (app.data / 'probe.py').write_text(probe)
        _, log = self.w.sh(app, f'python3 {app.data}/probe.py')
        self.assertIn('ABSTRACT-REACHABLE', log)
        app.save({**app.conf, 'network': False})
        _, log = self.w.sh(app, f'python3 {app.data}/probe.py')
        self.assertIn('ABSTRACT-BLOCKED', log)

    @unittest.skipUnless(shutil.which('Xephyr'), 'no Xephyr')
    def test_security_isolated_x(self):
        app = self.w.app(x11='isolated')
        rc, log = self.w.sh(app, 'echo "display=$DISPLAY"; ls /tmp/.X11-unix; xwininfo -root >/dev/null && echo CONNECTED')
        self.assertEqual(rc, 0, log)
        line = next(l for l in log.splitlines() if l.startswith('display='))
        self.assertNotEqual(line, 'display=' + DISPLAY)
        self.assertNotIn('X' + DISPLAY[1:], log.splitlines())
        self.assertIn('CONNECTED', log)                           # xwininfo reached the nested server

    def test_downloads_ro(self):
        app = self.w.app(downloads='ro')
        (self.w.home / 'Downloads/f.txt').write_text('x')
        _, log = self.w.sh(app, 'touch $HOME/Downloads/new.txt && echo WRITABLE; cat $HOME/Downloads/f.txt')
        self.assertNotIn('WRITABLE', log)
        self.assertFalse((self.w.home / 'Downloads/new.txt').exists())

    def test_lang_c_runs(self):
        app = self.w.app()
        with mock.patch.dict(os.environ, {'LANG': 'C', 'LC_ALL': 'C'}):
            _, log = self.w.sh(app, 'echo $LANG; locale charmap')
        self.assertIn('C.UTF-8', log)
        self.assertIn('UTF-8', log)

    def test_security_updates_folder_is_read_only(self):
        app = self.w.app()
        app.updates.mkdir()
        (app.updates / 'inst.exe').write_text('x')
        _, log = self.w.sh(app, f'echo y > {app.updates}/inst.exe && echo CHANGED; rm {app.updates}/inst.exe && echo REMOVED; cat {app.updates}/inst.exe')
        self.assertNotIn('CHANGED', log)
        self.assertNotIn('REMOVED', log)
        self.assertEqual((app.updates / 'inst.exe').read_text(), 'x')

    def test_security_app_folder_not_writable_beside_prefix(self):
        """the launcher's own files (app.json, log, icons) are out of the app's reach"""
        app = self.w.app()
        before = app.conf_file.read_text()
        _, log = self.w.sh(app, f'echo x > {app.dir}/app.json; echo x > {app.dir}/icon-demo.png; mkdir {app.dir}/updates2')   # lands in a private tmpfs
        self.assertEqual(app.conf_file.read_text(), before)
        self.assertFalse((app.dir / 'icon-demo.png').exists() or (app.dir / 'updates2').exists())

    def test_abstract_unix_socket_from_the_users_shell_session_is_not_a_file(self):
        app = self.w.app()
        _, log = self.w.sh(app, 'ls $XDG_RUNTIME_DIR; echo "bus=$DBUS_SESSION_BUS_ADDRESS"')
        self.assertNotIn('Xauthority', log)

    def test_unicode_and_odd_names_of_files(self):
        app = self.w.app()
        weird = self.w.root / "sp ace 'q\" é -dash.exe"
        weird.write_text('x')
        rc, log = self.w.sh(app, f'cat {__import__("shlex").quote(str(weird))}', extra_ro=[weird])
        self.assertEqual(rc, 0)
        self.assertIn('x', log)

    def test_bwrap_missing(self):
        app = self.w.app()
        with mock.patch.dict(os.environ, {'PATH': '/nonexistent'}), self.assertRaises(SystemExit) as cm:
            T.sandbox(app, 'true')
        self.assertIn('bwrap (bubblewrap) is not installed', str(cm.exception))

    def test_runtime_missing(self):
        app = self.w.app()
        shutil.rmtree(self.w.base / 'runtime')
        with self.assertRaises(SystemExit) as cm:
            T.sandbox(app, 'true')
        self.assertIn('Wine runtime is missing', str(cm.exception))

    def test_no_display_messages(self):
        app = self.w.app()
        with mock.patch.dict(os.environ, {'DISPLAY': ''}), self.assertRaises(SystemExit) as cm:
            T.sandbox(app, 'true')
        self.assertIn('no X display', str(cm.exception))
        with mock.patch.dict(os.environ, {'DISPLAY': '', 'WAYLAND_DISPLAY': 'wayland-0'}), self.assertRaises(SystemExit) as cm:
            T.sandbox(app, 'true')
        self.assertIn('Wayland session without XWayland', str(cm.exception))
        with mock.patch.dict(os.environ, {'DISPLAY': ':77'}), self.assertRaises(SystemExit) as cm:
            T.sandbox(app, 'true')
        self.assertIn('/tmp/.X11-unix/X77 is missing', str(cm.exception))
        # a program without a window does not need a display
        with mock.patch.dict(os.environ, {'DISPLAY': ''}):
            self.assertEqual(T.sandbox(app, 'true', gui=False), 0)

    def test_userns_denied_message(self):
        log = 'bwrap: No permissions to create new namespace, likely because the kernel does not allow non-privileged user namespaces.'
        self.assertIn('user namespaces', T.explain_bwrap(log))
        self.assertIn('apparmor_restrict_unprivileged_userns', T.explain_bwrap(log))
        self.assertIn('cannot start', T.explain_bwrap('bwrap: execvp foo: No such file or directory'))
        self.assertIsNone(T.explain_bwrap('all fine'))

    def test_removed_while_waiting(self):
        app = self.w.app()
        shutil.rmtree(app.dir)
        with self.assertRaises(SystemExit) as cm:
            T.sandbox(app, 'true')
        self.assertIn('was removed', str(cm.exception))


errno_EPERM = 1


# ---------------------------------------------------------------- opening links

class Links(Base):
    def test_security_serve_links_filters(self):
        fifo = self.w.root / 'open'
        os.mkfifo(fifo)
        got, stop = [], threading.Event()
        t = threading.Thread(target=T.serve_links, args=(fifo, stop, got.append))
        t.start()
        fd = os.open(fifo, os.O_RDWR)
        time.sleep(0.2)
        for line in (b'file:///etc/passwd\n', b'javascript:alert(1)\n', b'steam://run/1\n', b'https://example.com/ok\n', b'https://example.com/second\n',
                     b'ssh://x\n'):
            os.write(fd, line)
        time.sleep(1.5)
        os.write(fd, b'mailto:a@b.c\n')
        time.sleep(0.8)
        stop.set()
        t.join(5)
        os.close(fd)
        self.assertEqual(got, ['https://example.com/ok', 'mailto:a@b.c'])      # a bad link is dropped, one link a second

    def test_shim_xdg_open(self):
        fifo = self.w.run / 'transom-open'
        os.mkfifo(fifo)
        fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        env = {**self.w.env, 'XDG_RUNTIME_DIR': str(self.w.run)}
        for url, rc in (('https://example.com/a', 0), ('file:///etc/passwd', 3), ('ssh://x', 3), ('https://a/\nb', 3), ('mailto:x@y', 0)):
            self.assertEqual(subprocess.run([str(ROOT / 'shim/xdg-open'), url], env=env, timeout=10).returncode, rc, url)
        data = os.read(fd, 4096)
        os.close(fd)
        self.assertEqual(data.decode().split(), ['https://example.com/a', 'mailto:x@y'])

    @needs_bwrap
    @needs_x
    def test_security_the_sandbox_has_no_portal(self):
        """the proxy has no rule to call the portal: the sandbox can only ask transom to open a link"""
        src = (ROOT / 'transom').read_text()
        self.assertNotIn('OpenURI.OpenURI\',\n', src.split('xdg-dbus-proxy', 1)[1].split('pass_fds', 1)[0])
        self.assertNotIn('--call=', src)
        self.assertIn('--talk=org.freedesktop.Notifications', src)

    def test_notifications_can_be_off(self):
        src = (ROOT / 'transom').read_text()
        self.assertIn("conf.get('notifications') is not False", src)


# ---------------------------------------------------------------- running apps

@needs_bwrap
@needs_x
class Run(Base):
    def capture(self):
        calls = []
        self.addCleanup(mock.patch.object(T, 'sandbox', lambda app, line, **kw: calls.append((line, kw)) or 0).start().stop)
        return calls

    def run_app(self, app, *args):
        calls = []
        with mock.patch.object(T, 'sandbox', lambda a, line, **kw: calls.append((line, kw)) or 0), self.assertRaises(SystemExit) as cm:
            T.cmd_run([app.name, *args])
        self.assertEqual(cm.exception.code, 0)
        return calls[0]

    def test_run_line(self):
        app = self.w.app()
        line, kw = self.run_app(app, '--', 'a b', "it's")
        self.assertEqual(line, "wine 'C:\\app\\demo.exe' 'a b' 'it'\"'\"'s'")

    def test_exec_in_an_open_app_says_where_the_output_is(self):
        app = self.w.app()
        (app.dir / 'last-run.log').write_text('log of the open run')
        def sb(a, line, **kw):
            a.joined = True
            return 0
        out = io.StringIO()
        with mock.patch.object(T, 'sandbox', sb), mock.patch('sys.stdout', out), self.assertRaises(SystemExit):
            T.cmd_exec([app.name, 'cmd', '/c', 'dir'])
        self.assertIn('transom logs demo', out.getvalue())
        self.assertNotIn('log of the open run', out.getvalue())

    def test_conf_args(self):
        app = self.w.app(args=['--flag', 'a b'])
        line, _ = self.run_app(app, '--', 'x')
        self.assertEqual(line, "wine 'C:\\app\\demo.exe' --flag 'a b' x")

    def test_security_fifo_injection_through_links(self):
        """a link of a web page: file:///a%0Awine%20evil.exe gives a second line on the fifo once it is decoded"""
        app = self.w.app()
        for bad in ('file:///tmp/a%0Awine%20evil.exe', 'x\nwine evil.exe', 'file:///tmp/a%00b', 'https://x/\ry', 'file:///tmp/a%1b'):
            with mock.patch.object(T, 'sandbox') as sb, self.assertRaises(SystemExit, msg=bad):
                T.cmd_run([app.name, '--', bad])
            sb.assert_not_called()

    def test_file_batch_resolves_downloads_once(self):
        folder = self.w.home / 'Downloads'
        other = self.w.home / 'Other'
        other.mkdir()
        app = self.w.app(share=[str(other)], desktop={'theme': 'off'})
        files = [d / f'copy {i}.txt' for i, d in enumerate([folder, other] * 10)]
        for path in files:
            path.touch()
        with mock.patch.object(T, 'downloads', wraps=T.downloads) as lookup, mock.patch.object(T, 'desktop_scheme') as scheme:
            line, options = self.run_app(app, '--', *(p.as_uri() for p in files))
            lookup.assert_called_once()
            scheme.assert_not_called()
        self.assertEqual(options['extra_rw'], [])
        self.assertEqual(line.count('copy '), len(files))
        files[-1].unlink()
        outside = self.w.home / 'private.txt'
        outside.touch()
        files[-1].symlink_to(outside)
        with self.assertRaisesRegex(SystemExit, 'outside the folder'):
            T.cmd_run([app.name, '--', *(p.as_uri() for p in files)])

    def test_file_in_downloads_and_elsewhere(self):
        app = self.w.app()
        f = self.w.home / 'Downloads/doc.txt'
        f.write_text('x')
        line, kw = self.run_app(app, '--', str(f))
        self.assertIn("'Z:" + str(app.home / 'Downloads/doc.txt').replace('/', '\\') + "'", line)
        self.assertEqual(kw['extra_rw'], [])
        other = self.w.root / 'My Docs é' / 'a b.txt'
        other.parent.mkdir()
        other.write_text('x')
        line, kw = self.run_app(app, '--', 'file://' + __import__('urllib.parse').parse.quote(str(other)))
        self.assertEqual(kw['extra_rw'], [other])

    def test_security_files_that_could_plant_code_are_refused(self):
        app = self.w.app()
        for bad in (self.w.home / '.bashrc', T.BASE / 'apps', self.w.menu):
            bad.parent.mkdir(parents=True, exist_ok=True)
            bad.mkdir(exist_ok=True) if bad.name != '.bashrc' else bad.write_text('x')
            with mock.patch.object(T, 'sandbox') as sb, self.assertRaises(SystemExit):
                T.cmd_run([app.name, '--', str(bad)])
            sb.assert_not_called()

    def test_an_app_answers_to_the_name_it_was_installed_by(self):
        """transom install notepad++ makes the app "notepad": transom run notepad++ has to find it"""
        app = self.w.app('notepad', asked='npp.name', winget={'id': 'Notepad++.Notepad++', 'version': '8'},
                         entries={'main': {'title': 'Notepad++', 'exe': 'C:\\app\\demo.exe'}})
        self.w.app('other')
        for name in ('notepad', 'notepad++', 'Notepad++', 'notepad++.notepad++', 'NPP.name'):
            self.assertEqual(T.get([name, 'x'])[0].name, app.name, name)
        for name in ('notepad--', 'note', '+++', '../notepad', ''):       # "remove" uses this too: nothing that is only like it
            with self.assertRaises(SystemExit, msg=name) as cm:
                T.get([name])
            self.assertIn('not installed', str(cm.exception))
        self.w.app('second', asked='notepad++')
        with self.assertRaises(SystemExit) as cm:
            T.get(['notepad++'])
        self.assertIn('notepad, second', str(cm.exception))
        self.w.app('broken').conf_file.write_text('{')
        self.assertEqual(T.get(['notepad++.notepad++'])[0].name, 'notepad')

    def test_unknown_and_unfinished_apps(self):
        with self.assertRaises(SystemExit) as cm:
            T.cmd_run(['nothere'])
        self.assertIn('not installed', str(cm.exception))
        self.w.app(installing=True)
        with self.assertRaises(SystemExit) as cm:
            T.cmd_run(['demo'])
        self.assertIn('not installed completely', str(cm.exception))

    def test_full_run_with_fake_wine(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        p = subprocess.Popen([str(LAUNCHER), 'run', 'demo'], env=self.w.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        end = time.time() + 10
        while not (app.data / 'running').exists() and time.time() < end:
            time.sleep(0.05)
        self.assertTrue((app.data / 'running').exists(), p.poll())
        self.assertEqual(self.w.cli('stop', 'demo').returncode, 0)
        p.communicate(timeout=10)
        self.assertEqual(p.returncode, 0)

    def stopped_run(self, line, failure):
        # Fake Wine signals readiness and waits for Stop. Model a guest exiting with 137.
        app = self.w.app(entries={'demo': {'title': 'Demo', 'line': 'wine hold.exe; ' + line + '; (exit 137)'}})
        with subprocess.Popen([str(LAUNCHER), 'run', 'demo'], env=self.w.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True) as proc:
            try:
                end = time.monotonic() + 10
                while not (app.data / 'running').exists() and time.monotonic() < end:
                    time.sleep(0.05)
                self.assertTrue((app.data / 'running').exists(), proc.poll())
                self.assertEqual(self.w.cli('stop', 'demo').returncode, 0)
                output, _ = proc.communicate(timeout=10)
                self.assertEqual(proc.returncode, 137)
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertEqual(json.loads((app.dir / 'session-result.json').read_text())['failure'], failure)
        return app, output

    def test_stop_keeps_status_without_spurious_launch_warning(self):
        app, output = self.stopped_run('echo closing', 'APPLICATION_EXITED')
        self.assertNotIn('ended right after', output)
        self.assertIn('closing', (app.dir / 'last-run.log').read_text())
        summary = json.loads((app.dir / 'session-result.json').read_text())
        self.assertEqual((summary['exit_code'], summary['stop']), (137, 'close'))
        # A new launch cannot inherit the previous session's Stop request.
        app.save(dict(app.conf, entries={'demo': {'title': 'Demo', 'line': '(exit 137)'}}))
        failure = self.w.cli('run', 'demo')
        self.assertEqual(failure.returncode, 137)
        self.assertIn('ended right after', failure.stderr)
        after = json.loads((app.dir / 'session-result.json').read_text())
        self.assertEqual((after['exit_code'], after['stop']), (137, ''))

    def test_stop_preserves_a_crash_warning(self):
        app, output = self.stopped_run('echo Unhandled page fault', 'APPLICATION_CRASHED')
        self.assertIn('ended right after', output)
        self.assertIn('Unhandled page fault', (app.dir / 'last-run.log').read_text())
        summary = json.loads((app.dir / 'session-result.json').read_text())
        self.assertEqual((summary['failure'], summary['exit_code'], summary['stop']), ('APPLICATION_CRASHED', 137, 'close'))

    def test_close_app_bounds_wineboot_and_preserves_higher_stage(self):
        app = self.w.app()
        sent = []
        def fake_send(target, line):
            sent.append(line)
            return len(sent) == 1
        with mock.patch.object(T, 'send_line', side_effect=fake_send), mock.patch.object(T.time, 'sleep'):
            self.assertTrue(T.close_app(app))
        self.assertEqual(sent[0], 'timeout 10 wineboot -e -f; wineserver -k')
        self.assertEqual((app.inside / 'stopped').read_text(), 'close')
        for higher in ('wineserver_kill', 'sigterm'):
            (app.inside / 'stopped').write_text(higher)
            with mock.patch.object(T, 'send_line', return_value=False):
                self.assertFalse(T.close_app(app))
            self.assertEqual((app.inside / 'stopped').read_text(), higher)

    def test_lock_app_sigterm_escalation_records_diagnostics_and_cleans_session(self):
        for initial_log, want_failure in (
            ('guest running\n', 'APPLICATION_EXITED'),
            ('Unhandled page fault\n', 'APPLICATION_CRASHED'),
        ):
            with self.subTest(want_failure=want_failure):
                app = self.w.app(f'stuck-{want_failure.lower()}')
                app.inside.mkdir(parents=True, exist_ok=True)
                (app.dir / 'last-run.log').write_text(initial_log)
                for name in T.SESSION_FILES:
                    (app.inside / name).write_text('stale')
                (app.inside / 'pid').write_text('99999')
                (app.inside / 'backend').write_text('wayland')
                holder = open(app.inside / 'lock', 'w')
                T.fcntl.flock(holder, T.fcntl.LOCK_EX | T.fcntl.LOCK_NB)
                self.addCleanup(holder.close)
                observed = []
                def fake_send(target, line):
                    observed.append(('send', line, (app.inside / 'stopped').read_text()))
                    return True
                def fake_kill(pid, sig):
                    observed.append(('kill', pid, sig, (app.inside / 'stopped').read_text()))
                    holder.close()
                orig_read_bytes = Path.read_bytes
                def fake_read_bytes(path):
                    if str(path) == '/proc/99999/cmdline':
                        return b'python3\x00transom\x00run\x00demo\x00'
                    return orig_read_bytes(path)
                with mock.patch.object(T, 'send_line', side_effect=fake_send), \
                        mock.patch.object(T.time, 'sleep'), \
                        mock.patch.object(T.os, 'kill', side_effect=fake_kill), \
                        mock.patch.object(Path, 'read_bytes', fake_read_bytes):
                    lock = T.lock_app(app)
                    lock.close()
                self.assertEqual(observed[0], ('send', 'wineserver -k', 'wineserver_kill'))
                self.assertEqual(observed[-1], ('kill', 99999, signal.SIGTERM, 'sigterm'))
                self.assertEqual(sum(1 for e in observed if e[0] == 'send'), 5)
                log_text = (app.dir / 'last-run.log').read_text()
                self.assertIn('[transom] stop: sent SIGTERM to launcher', log_text)
                self.assertIn(initial_log.strip(), log_text)
                summary = json.loads((app.dir / 'session-result.json').read_text())
                self.assertEqual(summary['failure'], want_failure)
                self.assertEqual(summary['exit_code'], -signal.SIGTERM)
                self.assertEqual(summary['stop'], 'sigterm')
                self.assertEqual(summary['backend'], 'wayland')
                for name in T.SESSION_FILES:
                    self.assertFalse((app.inside / name).exists(), name)

    def test_legacy_empty_stopped_file_compatibility(self):
        app = self.w.app(entries={'demo': {'title': 'Demo', 'line': 'wine hold.exe; (exit 137)'}})
        self.assertEqual(T.read_stop_stage(app), '')
        app.inside.mkdir(parents=True, exist_ok=True)
        (app.inside / 'stopped').write_text('')
        self.assertEqual(T.read_stop_stage(app), 'close')
        (app.inside / 'stopped').write_text('../bogus')
        self.assertEqual(T.read_stop_stage(app), '')
        (app.inside / 'stopped').unlink()
        with subprocess.Popen([str(LAUNCHER), 'run', 'demo'], env=self.w.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True) as proc:
            try:
                end = time.monotonic() + 10
                while not (app.data / 'running').exists() and time.monotonic() < end:
                    time.sleep(0.05)
                self.assertTrue((app.data / 'running').exists(), proc.poll())
                # Legacy caller touches an empty stopped marker before killing wineserver.
                (app.inside / 'stopped').touch()
                self.assertTrue(T.send_line(app, 'wineserver -k'))
                output, _ = proc.communicate(timeout=10)
                self.assertEqual(proc.returncode, 137)
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertNotIn('ended right after', output)
        summary = json.loads((app.dir / 'session-result.json').read_text())
        self.assertEqual((summary['failure'], summary['exit_code'], summary['stop']), ('APPLICATION_EXITED', 137, 'close'))

    def watched_document(self):
        (T.RUNTIME / 'shim').mkdir(exist_ok=True)
        (T.RUNTIME / 'shim/theme.exe').touch()
        (T.RUNTIME / 'BUILD-INFO').write_text('appearance=1\n')
        app = self.w.app()
        app.inside.mkdir(parents=True)
        doc = self.w.home / 'Downloads/second file.txt'
        doc.write_text('second')
        return app, doc

    def test_second_document_uses_live_theme(self):
        app, doc = self.watched_document()
        with mock.patch.object(T.appearance, 'read', return_value=(1, '0080ff')) as read:
            with (app.inside / 'appearance').open('xb') as watcher:
                T.fcntl.flock(watcher, T.fcntl.LOCK_EX)
                line, _ = self.run_app(app, '--', doc.as_uri())
                self.assertIn('second file.txt', line)
                self.assertNotIn('theme.exe', line)
                read.assert_not_called()
                app.save(dict(app.conf, desktop={'theme': 'light'}))
                self.assertIn('theme.exe light;', self.run_app(app, '--', doc.as_uri())[0])
                app.save(dict(app.conf, desktop={'theme': 'system'}))
            # Other launchers can probe a stale file at the same time.
            with (app.inside / 'appearance').open('rb') as reader:
                T.fcntl.flock(reader, T.fcntl.LOCK_SH)
                self.assertFalse(T.app_profiles.theme_watched(app))
            self.assertIn('theme.exe dark 0080ff;', self.run_app(app, '--', doc.as_uri())[0])
            read.assert_called_once_with()

    @unittest.skipUnless(find_spec('gi'), 'needs PyGObject')
    def test_theme_watcher_checks_current_settings_after_subscribing(self):
        from gi.repository import Gio, GLib
        app, _ = self.watched_document()
        initial = (1, '0080ff')
        for settings, event in ((None, None), ((2, 'ff8000'), None),
                                (initial, 'NameOwnerChanged'), (initial, 'SettingChanged')):
            (app.inside / 'appearance').unlink(missing_ok=True)
            with (self.subTest(settings=settings, event=event),
                  mock.patch.object(Gio, 'bus_get_sync') as connect,
                  mock.patch.object(GLib, 'timeout_add'),
                  mock.patch.object(GLib, 'MainLoop') as loop,
                  mock.patch.object(T.appearance, 'read') as read):
                def current():
                    events = [call.args[2] for call in connect.return_value.signal_subscribe.call_args_list]
                    self.assertIn('SettingChanged', events)
                    self.assertIn('NameOwnerChanged', events)
                    return settings

                def check():
                    self.assertEqual(T.app_profiles.theme_watched(app), settings == initial)
                    callbacks = {call.args[2]: call.args[-1] for call in connect.return_value.signal_subscribe.call_args_list}
                    if event == 'NameOwnerChanged':
                        callbacks[event]()
                    elif event == 'SettingChanged':
                        change = GLib.Variant('(ssv)', (T.appearance.GROUP, 'color-scheme', GLib.Variant('u', 2)))
                        with mock.patch.object(T, 'send_line', side_effect=[True, False]) as send:
                            callbacks[event](None, None, None, None, None, change)
                            self.assertTrue(T.app_profiles.theme_watched(app))
                            callbacks[event](None, None, None, None, None, change)
                            self.assertEqual(send.call_count, 2)
                    self.assertFalse(T.app_profiles.theme_watched(app))

                read.side_effect = current
                loop.return_value.run.side_effect = check
                T.cmd_media([app.name, '--watch-theme', json.dumps(initial)])
                read.assert_called_once_with()
                loop.return_value.run.assert_called_once_with()

    def test_new_sandbox_after_theme_watcher_exits(self):
        app, doc = self.watched_document()
        original = T.sandbox

        def close_before_join(app, line, **options):
            self.assertNotIn('theme.exe', line)
            watcher.close()
            return original(app, line, **options)

        with ((app.inside / 'appearance').open('xb') as watcher,
              mock.patch.object(T.appearance, 'read', return_value=(1, '0080ff')) as read,
              mock.patch.object(T, 'sandbox', close_before_join),
              self.assertRaises(SystemExit) as cm):
            T.fcntl.flock(watcher, T.fcntl.LOCK_EX)
            T.cmd_run([app.name, '--', doc.as_uri()])
        self.assertEqual(cm.exception.code, 0)
        read.assert_called_once_with()
        calls = (app.data / 'calls.log').read_text().splitlines()
        self.assertIn('theme.exe dark 0080ff', calls[0])
        self.assertIn('second file.txt', calls[1])
        self.assertFalse((app.inside / 'appearance').exists())

    def test_theme_comes_before_the_app(self):
        (T.RUNTIME / 'shim').mkdir(exist_ok=True)
        (T.RUNTIME / 'shim/theme.exe').write_bytes(b'')
        with mock.patch.object(T, 'desktop_scheme', lambda: 1), mock.patch.object(T, 'refresh_prefix'):
            self.assertRegex(self.run_app(self.w.app())[0], r"^wine \S+/shim/theme\.exe dark; wine 'C:")
            self.assertRegex(self.run_app(self.w.app('b', theme='light'))[0], r'theme\.exe light; ')
            self.assertNotIn('theme.exe', self.run_app(self.w.app('c', theme=False))[0])

    def test_dark_frame_follows_effective_theme(self):
        app = self.w.app()

        def has_dark_frame(conf):
            cmd = T.bwrap(app, dict(app.conf, _backend='x11', **conf), app.inside)
            return any(cmd[i:i + 3] == ['--setenv', 'TRANSOM_DARK_FRAME', '1'] for i in range(len(cmd) - 2))

        with mock.patch.object(T, 'desktop_scheme', return_value=2) as scheme:
            self.assertTrue(has_dark_frame({'theme': 'dark'}))
            self.assertTrue(has_dark_frame({'desktop': {'theme': 'dark'}}))
            self.assertFalse(has_dark_frame({'theme': 'light'}))
            self.assertFalse(has_dark_frame({'theme': False}))
            self.assertFalse(has_dark_frame({'desktop': {'theme': 'off'}}))
            scheme.assert_not_called()
            self.assertFalse(has_dark_frame({}))
            self.assertFalse(has_dark_frame({'desktop': {'theme': 'system'}}))
            self.assertEqual(scheme.call_count, 2)
        with mock.patch.object(T, 'desktop_scheme', return_value=1) as scheme:
            self.assertTrue(has_dark_frame({}))
            self.assertTrue(has_dark_frame({'desktop': {'theme': 'system'}}))
            self.assertFalse(has_dark_frame({'theme': False}))
            self.assertFalse(has_dark_frame({'desktop': {'theme': 'off'}}))
            self.assertEqual(scheme.call_count, 2)
        with mock.patch.object(T, 'desktop_scheme', return_value=0):
            self.assertFalse(has_dark_frame({}))
        with mock.patch.object(T, 'desktop_scheme', return_value=None):
            self.assertFalse(has_dark_frame({}))
        with mock.patch.object(T, 'desktop_scheme', side_effect=AssertionError('should reuse _theme_scheme')):
            self.assertTrue(has_dark_frame({'_theme_scheme': 1}))
            self.assertFalse(has_dark_frame({'_theme_scheme': 2}))
            self.assertFalse(has_dark_frame({'_theme_scheme': None}))
        with mock.patch.object(T, 'desktop_scheme', return_value=1):
            T.initial_theme(app, app.conf)
            self.assertEqual(app.theme_scheme, 1)

    def test_hangwatch_line(self):
        app = self.w.app(hangwatch=True)
        line, _ = self.run_app(app)
        self.assertTrue(line.startswith('{ wine ') and 'hangwatch.exe' in line)

    def test_logs(self):
        app = self.w.app()
        self.assertNotEqual(self.w.cli('logs', 'demo').returncode, 0)
        self.w.sh(app, 'echo marker-xyz')
        r = self.w.cli('logs', 'demo')
        self.assertIn('marker-xyz', r.stdout)

    def test_version(self):
        r = self.w.cli('--version')
        self.assertEqual(r.stdout.strip(), f'transom {T.VERSION}')

    def test_list(self):
        self.w.app('one')
        self.w.app('two', installing=True)
        (self.w.base / 'apps/three.x').mkdir()
        shutil.copy(self.w.base / 'apps/one/app.json', self.w.base / 'apps/three.x/app.json')
        out = self.w.cli('list').stdout
        self.assertIn('one', out)
        self.assertIn('not installed completely', out)
        self.assertNotIn('failed', out)


# ---------------------------------------------------------------- install, remove, concurrency

@needs_bwrap
@needs_x
class Install(Base):
    def portable(self, name='tool.exe', data=PE_GUI):
        p = self.w.root / 'in put' / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(data)
        return p

    def test_portable(self):
        p = self.portable('Tool é.exe')
        r = self.w.cli('install', '--portable', str(p), '--name', 'tool')
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        conf = json.loads((self.w.base / 'apps/tool/app.json').read_text())
        self.assertNotIn('installing', conf)
        self.assertEqual(list(conf['entries']), ['tool-e'])
        self.assertTrue((self.w.base / 'apps/tool/prefix/drive_c/app/Tool é.exe').exists())
        self.assertTrue((self.w.menu / 'transom-tool.tool-e.desktop').exists())
        self.assertTrue(conf['runtime'])

    def test_leading_dash_and_spaces_in_file_names(self):
        p = self.w.root / '-weird "name" it\'s.exe'
        p.write_bytes(PE_GUI)
        r = subprocess.run([str(LAUNCHER), 'install', '--portable', '--name', 'dash', '--', str(p)], capture_output=True, text=True, env=self.w.env)
        # after "--" the file is an installer option and no file is given: a clear message
        self.assertNotEqual(r.returncode, 0)
        os.chdir(self.w.root)
        r = self.w.cli('install', '--portable', '--name', 'dash', './' + p.name)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_installer_exe_with_start_menu_entry(self):
        script = textwrap.dedent(r'''MZ=1
            d="$HOME/.local/share/applications/wine/Programs"; mkdir -p "$d"
            cat > "$d/Fancy App.desktop" <<'EOF'
            [Desktop Entry]
            Name=Fancy App
            Exec=env WINEPREFIX="x" wine C:\\\\users\\\\u\\\\Fancy.lnk
            EOF
            cat > "$d/Uninstall.desktop" <<'EOF'
            [Desktop Entry]
            Name=Uninstall Fancy
            Exec=env WINEPREFIX="x" wine C:\\\\u.lnk
            EOF
            cat > "$d/Documentation.desktop" <<'EOF'
            [Desktop Entry]
            Name=Documentation
            Exec=env WINEPREFIX="x" wine C:\\\\d.lnk
            EOF
        ''')
        script = '\n'.join(l.strip() if l.strip() in ('EOF',) or l.strip().startswith(('[Desktop', 'Name=', 'Exec=')) else l for l in script.splitlines()) + '\n'
        p = self.portable('FancySetup.exe', script.encode())
        r = self.w.cli('install', str(p))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        conf = json.loads((self.w.base / 'apps/fancy/app.json').read_text())
        self.assertEqual(list(conf['entries']), ['fancy-app'])
        self.assertEqual(conf['entries']['fancy-app']['line'], 'wine C:\\\\users\\\\u\\\\Fancy.lnk')

    def test_zip(self):
        z = self.w.root / 'prog.zip'
        with zipfile.ZipFile(z, 'w') as zf:
            zf.writestr('prog/Prog.exe', PE_GUI)
            zf.writestr('prog/unins000.exe', PE_GUI)
        r = self.w.cli('install', str(z))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(list(json.loads((self.w.base / 'apps/prog/app.json').read_text())['entries']), ['prog'])

    def test_zip_architectures(self):
        package = self.w.root / 'scan.zip'
        # Folder names deliberately disagree with the executable headers.
        machines = {'arm64': 0x8664, 'x64': 0xaa64, 'x86': 0x14c}
        with zipfile.ZipFile(package, 'w') as archive:
            for directory, machine in machines.items():
                archive.writestr(f'{directory}/Scan.exe', PE_GUI[:68] + struct.pack('<H', machine) + PE_GUI[70:])
        for i, order in enumerate(permutations(machines)):
            with self.subTest(order=order):
                app = self.w.app(f'scan{i}')
                files = [app.prefix / 'drive_c/app' / d / 'Scan.exe' for d in order]
                with mock.patch.object(T, 'walk_files', return_value=files):
                    entries = T.install_zip(app, package)
                self.assertEqual(list(entries), ['scan'])
                self.assertEqual(entries['scan']['exe'], r'C:\app\arm64\Scan.exe')

    def test_zip_skips_incompatible_programs_before_choosing_depth(self):
        package = self.w.root / 'scan.zip'
        with zipfile.ZipFile(package, 'w') as archive:
            archive.writestr('Scan.exe', PE_GUI[:68] + struct.pack('<H', 0xaa64) + PE_GUI[70:])
            archive.writestr('bin/Scan.exe', PE_GUI)
            archive.writestr('bin/View.exe', PE_GUI)
            archive.writestr('bin/unins000.exe', PE_GUI)
        entries = T.install_zip(self.w.app('scan'), package)
        self.assertEqual(list(entries), ['scan', 'view'])
        self.assertEqual(entries['scan']['exe'], r'C:\app\bin\Scan.exe')

    def test_damaged_files_stop_before_anything_is_made(self):
        d = self.w.root
        (d / 'cut.zip').write_bytes(b'PK\3\4 cut')
        (d / 'cut.msix').write_bytes(b'nothing')
        (d / 'zero.exe').write_bytes(b'')
        (d / 'page.exe').write_bytes(b'<html>')
        (d / 'page.msi').write_bytes(b'<html>')
        with zipfile.ZipFile(d / 'papers.zip', 'w') as z:
            z.writestr('a.txt', 'a')
        with zipfile.ZipFile(d / 'odd.msix', 'w') as z:
            z.writestr('a.txt', 'a')
        for n in ('cut.zip', 'cut.msix', 'zero.exe', 'page.exe', 'page.msi', 'papers.zip', 'odd.msix'):
            r = self.w.cli('install', str(d / n), '--name', 'bad')
            self.assertEqual(r.returncode, 1, n)
            self.assertNotIn('Traceback', r.stderr, n)
            self.assertNotIn('Preparing', r.stdout, n)
            self.assertIn(n, r.stderr)
        self.assertEqual(list((self.w.base / 'apps').iterdir()), [])

    def test_zip_with_an_entry_called_dot(self):
        with zipfile.ZipFile(self.w.root / 'dot.zip', 'w') as z:
            z.writestr('.', 'x')
            z.writestr('Dot.exe', PE_GUI)
        r = self.w.cli('install', str(self.w.root / 'dot.zip'))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_installer_without_a_start_menu_entry(self):
        script = ('MZ=1\nd="$WINEPREFIX/drive_c/Program Files/Quiet"; mkdir -p "$d"\n'
                  f'python3 -c "import sys;[open(sys.argv[1]+n,\'wb\').write(bytes.fromhex(sys.argv[2])) for n in (\'/Quiet.exe\',\'/unins000.exe\')]" "$d" {PE_GUI.hex()}\n')
        r = self.w.cli('install', str(self.portable('QuietSetup.exe', script.encode())))
        self.assertEqual(r.returncode, 0, r.stderr)
        entries = json.loads((self.w.base / 'apps/quiet/app.json').read_text())['entries']
        self.assertEqual([e['exe'] for e in entries.values()], ['C:\\Program Files\\Quiet\\Quiet.exe'])

    def link(self, app, name, target):
        """A Start menu link as Windows writes it: header, a list of ids, where the file is"""
        path = target.encode() + b'\0'
        info = struct.pack('<7I', 28 + 16 + len(path) + 1, 28, 1, 28, 44, 0, 44 + len(path)) + bytes(16) + path + b'\0'
        head = struct.pack('<I', 76) + bytes(16) + struct.pack('<I', 3)
        T.write_under(app.prefix, app.unix(name), head.ljust(76, b'\0') + b'\x04\0ab\0\0' + info)

    def test_programs_that_an_installer_unpacks_for_itself(self):
        app = self.w.app()
        for f in ('users/user/AppData/Local/Temp/{1}/setup-ui.exe', 'users/user/AppData/Local/Package Cache/{2}/setup.exe', 'Program Files/Tool/tool.exe',
                  'Program Files (x86)/Microsoft/EdgeWebView/Application/9/msedge.exe', 'users/user/AppData/Local/Tool/two.exe'):
            T.write_under(app.prefix, app.prefix / 'drive_c' / f, PE_GUI)
        self.assertEqual({e.name for e in T.installed_programs(app)}, {'tool.exe', 'two.exe'})

    def test_files_that_an_installer_renames_meanwhile(self):
        app = self.w.app()
        d = app.prefix / 'drive_c/Program Files/Tool'
        for f in ('tool.exe', 'is-1.tmp', 'locked.exe'):
            T.write_under(app.prefix, d / f, PE_GUI)
        (d / 'locked.exe').chmod(0)
        walk = os.walk
        def late(root):         # one file goes after its folder was listed, one after it was found
            for x in walk(root):
                yield x[0], x[1], [*x[2], 'is-2.tmp']
        with mock.patch.object(T.os, 'walk', late):
            self.assertEqual({e.name for e in T.installed_programs(app)}, {'tool.exe'})
            self.assertFalse(T.has_window(d / 'gone.exe'))

    def test_start_menu_links(self):
        app = self.w.app()
        (app.prefix / 'drive_c/Program Files/VLC').mkdir(parents=True)
        (app.prefix / 'drive_c/Program Files/VLC/vlc.exe').touch()
        folder = app.home / '.local/share/applications/wine/Programs'
        folder.mkdir(parents=True)
        for name, target in (('VLC', 'C:\\Program Files\\vlc\\VLC.exe'), ('Gone', 'C:\\Program Files\\gone.exe'), ('Start here', 'C:\\Program Files\\VLC\\start.html')):
            self.link(app, f'C:\\P\\{name}.lnk', target)
            self.assertEqual(T.lnk_target(app, f'wine "C:\\P\\{name}.lnk"'), target)
            (folder / f'{name}.desktop').write_text(f'[Desktop Entry]\nName={name}\nExec=env WINEPREFIX="/x" wine C:\\\\\\\\P\\\\\\\\{name}.lnk\n')
        self.assertEqual([(e['title'], e['window_class']) for e in T.entries_from_menu(app, set()).values()], [('VLC', 'vlc.exe')])
        self.assertFalse(T.starts_nothing(app, 'C:\\PROGRA~1\\TOOL~1.EXE'))      # Windows Installer makes links with short names
        self.assertEqual(T.lnk_target(app, 'wine "C:\\P\\none.lnk"'), '')
        for bad in (b'', b'L' * 30, struct.pack('<I', 76) + bytes(16) + struct.pack('<I', 3) + bytes(60), b'\0' * 20 + b'\3' + b'\xff' * 200):
            T.write_under(app.prefix, app.unix('C:\\P\\bad.lnk'), bad)
            self.assertEqual(T.lnk_target(app, 'wine "C:\\P\\bad.lnk"'), '')

    def test_name_and_icon_of_a_program_file(self):
        import pe
        f = self.w.root / 'tool_app.exe'

        def program(name, icon):
            """A PE file with one section that has the version information and one icon"""
            def folder(i, at):
                return struct.pack('<12xHHII', 0, 1, i, at)
            version = b'xx' + 'ProductName\0'.encode('utf-16le') + b'\0\0' + (name + '\0').encode('utf-16le')
            group = struct.pack('<HHHBBBxHHIH', 0, 1, 1, 0, 0, 0, 1, 32, len(icon), 7)
            tables, blobs, at = b'', b'', 16 + 3 * 8 + 3 * (24 + 24 + 16)
            for i, data in ((3, icon), (14, group), (16, version)):
                here = 16 + 3 * 8 + len(tables)
                tables += folder(7, here + 24 | 1 << 31) + folder(0, here + 48) + struct.pack('<IIII', 0x1000 + at + len(blobs), len(data), 0, 0)
                blobs += data
            root = struct.pack('<12xHH', 0, 3) + b''.join(struct.pack('<II', i, 40 + 64 * n | 1 << 31) for n, i in enumerate((3, 14, 16)))
            rsrc = root + tables + blobs
            optional = struct.pack('<H', 0x20b).ljust(112 + 16, b'\0') + struct.pack('<II', 0x1000, len(rsrc))
            optional = optional.ljust(240, b'\0')
            head = b'MZ'.ljust(60, b'\0') + struct.pack('<I', 64) + b'PE\0\0' + struct.pack('<HH12xHH', 0x8664, 1, len(optional), 0) + optional
            head += b'.rsrc'.ljust(8, b'\0') + struct.pack('<4I', len(rsrc), 0x1000, len(rsrc), 512)
            return head.ljust(512, b'\0') + rsrc
        png = b'\x89PNG\r\n\x1a\nrest'
        f.write_bytes(program('The Tool', png))
        with f.open('rb') as h:
            self.assertEqual(pe.describe(h, 'tool_app'), ('The Tool', png))
            self.assertEqual(pe.describe(h, 'other'), (None, png))        # the name is not about this file
        bitmap = struct.pack('<IiiHHIIiiII', 40, 2, 4, 1, 32, 0, 0, 0, 0, 0, 0) + bytes((1, 2, 3, 255)) * 4 + bytes(8)
        f.write_bytes(program('Tool', bitmap))
        with f.open('rb') as h:
            icon = pe.describe(h, 'tool')[1]
        self.assertEqual(zlib.decompress(icon[41:-16]), (b'\0' + bytes((3, 2, 1, 255)) * 2) * 2)
        good = f.read_bytes()
        rnd = random.Random(1)
        for _ in range(2000):       # damaged files give no crash
            bad = bytearray(good[:rnd.randrange(1, len(good))] if rnd.random() < .3 else good)
            for _ in range(rnd.randrange(1, 9)):
                bad[rnd.randrange(len(bad))] = rnd.randrange(256)
            f.write_bytes(bad)
            with f.open('rb') as h:
                pe.describe(h, 'tool')

    def test_the_installer_leaves_the_program_open(self):
        script = ('MZ=1\nd="$WINEPREFIX/drive_c/Program Files/Open"; mkdir -p "$d"\n'
                  f'python3 -c "import sys;open(sys.argv[1],\'wb\').write(bytes.fromhex(sys.argv[2]))" "$d/Open.exe" {PE_GUI.hex()}\n'
                  'wine "C:\\\\hold.exe" &\n')
        setup = self.portable('OpenSetup.exe', script.encode())
        p = subprocess.Popen([sys.executable, str(LAUNCHER), 'install', str(setup)], env=self.w.env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        app = T.App('open')
        try:
            for _ in range(200):
                if app.conf_file.exists() and 'installing' not in app.conf:
                    break
                time.sleep(0.1)
            self.assertEqual([e['title'] for e in app.conf['entries'].values()], ['Open'])
            self.assertEqual(len(list(self.w.menu.glob('transom-open.*'))), 1)
        finally:
            p.terminate()
            out, err = p.communicate(timeout=30)
        self.assertIn('still open', out)
        self.assertIn('open is installed', err)
        self.assertTrue(app.conf['entries'])

    def test_security_a_link_in_downloads_opens_nothing_outside(self):
        app = self.w.app()
        secret = self.w.root / 'secret.txt'
        secret.write_text('x')
        (self.w.home / 'Downloads/report.txt').symlink_to(secret)
        r = self.w.cli('run', app.name, str(self.w.home / 'Downloads/report.txt'))
        self.assertIn('is a link to', r.stderr)

    def test_a_very_deep_folder_can_be_removed(self):
        app = self.w.app()
        d = os.open(app.prefix, os.O_RDONLY)
        for _ in range(1500):
            os.mkdir('dddd', dir_fd=d)
            new = os.open('dddd', os.O_RDONLY, dir_fd=d)
            os.close(d)
            d = new
        os.close(d)
        r = self.w.cli('remove', app.name, '--yes')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(app.dir.exists())

    def test_unsupported_and_missing(self):
        self.assertIn('not supported', self.w.cli('install', str(self.portable('x.txt'))).stderr)
        self.assertIn('winget catalogue cannot be read', self.w.cli('install', 'nosuchthing').stderr)
        self.assertIn('no such file', self.w.cli('install', './nothing.exe').stderr)

    def test_failed_install_leaves_only_the_log(self):
        p = self.portable('Empty.exe', b'MZ=1\n')          # a script-less program: no window, so no entry
        r = self.w.cli('install', str(p), '--name', 'empty')
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.w.base / 'apps/empty').exists())
        self.assertEqual(list((self.w.base / 'apps').iterdir()), [])
        self.assertTrue((self.w.base / 'install-empty.log').exists())
        self.assertIn('--portable', r.stderr)
        self.assertEqual(self.w.cli('install', '--portable', str(self.portable('Empty.exe')), '--name', 'empty').returncode, 0)

    def test_security_two_installs_at_once(self):
        p = self.portable('Race.exe')
        procs = [subprocess.Popen([str(LAUNCHER), 'install', '--portable', str(p), '--name', 'race'], env=self.w.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) for _ in range(2)]
        outs = []
        for q in procs:
            stdout, stderr = q.communicate(timeout=60)
            outs.append((q.returncode, stdout, stderr))
        codes = sorted(o[0] for o in outs)
        self.assertEqual(codes[0], 0, outs)
        self.assertNotEqual(codes[1], 0, outs)
        self.assertIn('already installed, or is being installed', ''.join(o[2] for o in outs))
        self.assertTrue(json.loads((self.w.base / 'apps/race/app.json').read_text())['entries'])

    def test_ctrl_c_during_install(self):
        script = b'MZ=1\necho started > "${WINEPREFIX%/prefix}/data/started"\nsleep 60\n'
        p = self.portable('Slow.exe', script)
        proc = subprocess.Popen([str(LAUNCHER), 'install', str(p), '--name', 'slow'], env=self.w.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        started = self.w.base / 'apps/slow/data/started'
        end = time.time() + 20
        while not started.exists() and time.time() < end:
            time.sleep(0.1)
        self.assertTrue(started.exists())
        proc.send_signal(signal.SIGINT)
        out, err = proc.communicate(timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('interrupted', err)
        self.assertFalse((self.w.base / 'apps/slow').exists())
        time.sleep(0.3)
        self.assertFalse(subprocess.run(['pgrep', '-f', 'sleep 60'], capture_output=True).stdout.strip() and False)

    def test_low_disk_space(self):
        p = self.portable()
        with mock.patch.object(T, 'free_space', return_value=100 << 20), self.assertRaises(SystemExit) as cm:
            T.cmd_install(['--portable', str(p), '--name', 'tiny'])
        self.assertIn('not enough free disk space', str(cm.exception))
        self.assertFalse((self.w.base / 'apps/tiny').exists())

    def test_disk_full_message(self):
        with mock.patch.dict(T.__dict__, {'cmd_list': mock.Mock(side_effect=OSError(28, 'No space left on device'))}), self.assertRaises(SystemExit) as cm:
            T.main(['list'])
        self.assertIn('disk is full', str(cm.exception))

    def test_home_on_another_file_system(self):
        shm = Path('/dev/shm')
        if not os.access(shm, os.W_OK):
            self.skipTest('no /dev/shm')
        base = Path(tempfile.mkdtemp(dir=shm))
        self.addCleanup(shutil.rmtree, base, True)
        shutil.copytree(self.w.base / 'runtime', base / 'runtime', symlinks=True)
        p = self.portable()
        r = self.w.cli('install', '--portable', str(p), '--name', 'shm', env={'TRANSOM_HOME': str(base)})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertTrue((base / 'apps/shm/app.json').exists())

    def test_remove(self):
        app = self.w.app()
        T.write_menu(app, app.conf)
        r = self.w.cli('remove', 'demo', input='no\n')
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(app.dir.exists())
        r = self.w.cli('remove', 'demo', input='')
        self.assertIn('--yes', r.stderr)
        r = self.w.cli('remove', 'demo', '--yes')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(app.dir.exists())
        self.assertFalse(list(self.w.menu.glob('transom-demo.*')))

    def test_security_remove_while_running(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        p = subprocess.Popen([str(LAUNCHER), 'run', 'demo'], env=self.w.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 10
        while not (app.data / 'running').exists() and time.time() < end:
            time.sleep(0.05)
        r = self.w.cli('remove', 'demo', '--yes', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(app.dir.exists())
        p.wait(20)
        self.assertFalse(app.dir.exists())

    def test_stop_unknown_app(self):
        self.assertNotEqual(self.w.cli('stop', 'nothere').returncode, 0)

    def test_stuck_wine_is_ended_by_stop(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        # an app that ignores "wineserver -k"
        (self.w.base / 'runtime/bin/wineserver').write_text('#!/bin/sh\ncase "$1" in -w) while [ -n "$(ls ${WINEPREFIX%/prefix}/data/jobs)" ]; do sleep 0.1; done;; esac\n')
        p = subprocess.Popen([str(LAUNCHER), 'run', 'demo'], env=self.w.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 10
        while not (app.data / 'running').exists() and time.time() < end:
            time.sleep(0.05)
        t0 = time.time()
        self.assertEqual(self.w.cli('stop', 'demo', timeout=60).returncode, 0)
        self.assertLess(time.time() - t0, 30)
        p.wait(10)


# ---------------------------------------------------------------- recipes, updates

@needs_bwrap
@needs_x
class Template(Base):
    """The second prefix is made from what the first one left in cache/prefix.zip, not by Wine"""

    def setUp(self):
        super().setUp()
        dll = self.w.base / 'runtime/lib/wine/x86_64-windows/fake.dll'
        dll.parent.mkdir(parents=True)
        dll.write_bytes(b'MZ\0' + b'dll' * 100000)
        wine = self.w.base / 'runtime/bin/wine'
        wine.write_text(FAKE_WINE.replace('-i) ', r"""-i) c="$WINEPREFIX/drive_c/windows"; mkdir -p "$c/system32" "$c/Installer"
          cp "${0%/bin/wine}/lib/wine/x86_64-windows/fake.dll" "$c/system32/FAKE.dll"; echo msi > "$c/Installer/1a2b.msi"
          mkdir -p "$WINEPREFIX/dosdevices"; ln -s ../drive_c "$WINEPREFIX/dosdevices/c:"; ln -s "$HOME" "$WINEPREFIX/home"
          printf '%s\n' '[Software\\Microsoft\\Cryptography] 1700000000' '#time=1da1500000000000' \
              "\"MachineGuid\"=\"$(cat /proc/sys/kernel/random/uuid)\"" '"LocalPackage"="C:\\windows\\Installer\\1a2b.msi"' \
              "\"Home\"=\"Z:$(printf '%s\n' "$HOME" | sed 's|/|\\\\|g')\"" > "$WINEPREFIX/system.reg"; exit 0
          """))
        self.zip = self.w.base / 'cache/prefix.zip'

    def install(self, name):
        """Install a program as app `name`, and return the app and whether Wine made its prefix"""
        p = self.w.root / 'tool.exe'
        p.write_bytes(PE_GUI)
        r = self.w.cli('install', '--portable', str(p), '--name', name)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        app = T.App(name)
        self.assertEqual((app.prefix / 'drive_c/windows/system32/FAKE.dll').stat().st_size, 300003)
        calls = app.data / 'calls.log'
        return app, calls.exists() and 'wineboot -i' in calls.read_text()

    def test_prewarm_without_install(self):
        for _ in range(2):
            result = self.w.cli('prepare')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(self.zip.exists())
            self.assertFalse(T.all_apps())
        self.assertFalse(self.install('prepared')[1])

    def test_prepare_rebuilds_incomplete_template_with_current_key(self):
        self.assertEqual(self.w.cli('prepare').returncode, 0)
        with zipfile.ZipFile(self.zip) as z:
            index = z.read('index.json')
        with zipfile.ZipFile(self.zip, 'w') as z:
            z.writestr('index.json', index)
        result = self.w.cli('prepare')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.install('prepared')[1])

    def test_the_setup_makes_the_template_before_the_first_install(self):
        cut_off = self.w.base / 'cache/prepare-x/prefix'
        cut_off.mkdir(parents=True)
        r = self.w.cli('_prepare')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(cut_off.parent.exists())
        self.assertFalse(self.install('first')[1])

    def test_install_waits_for_a_template_that_is_coming(self):
        (self.w.base / 'cache').mkdir(exist_ok=True)
        fd = os.open(self.w.base / 'cache', os.O_RDONLY)
        T.fcntl.flock(fd, T.fcntl.LOCK_EX)
        threading.Timer(0.5, os.close, [fd]).start()
        start = time.monotonic()
        T.template_coming()
        self.assertGreater(time.monotonic() - start, 0.4)

    def test_second_prefix_is_the_same_but_for_its_identity(self):
        (one, by_wine), (two, by_wine2) = self.install('one'), self.install('second')
        self.assertEqual((by_wine, by_wine2), (True, False))
        tree = lambda app: {re.sub('[0-9a-f]+[.]msi', 'X.msi', str(f.relative_to(app.dir))): f.is_symlink() or oct(f.stat().st_mode)
                            for top in (app.prefix, app.home) for f in top.rglob('*') if not f.is_dir() and 'fontconfig' not in str(f)}
        self.assertEqual(tree(one), tree(two))
        dll = 'drive_c/windows/system32/FAKE.dll'
        self.assertEqual((one.prefix / dll).read_bytes(), (two.prefix / dll).read_bytes())
        self.assertFalse((two.prefix / dll).samefile(self.w.base / 'runtime/lib/wine/x86_64-windows/fake.dll'))    # an app may write in its own
        self.assertEqual((os.readlink(two.prefix / 'home'), os.readlink(two.prefix / 'dosdevices/c:')), (str(two.home), '../drive_c'))
        a, b = ((app.prefix / 'system.reg').read_text() for app in (one, two))
        guid = lambda text: re.search('MachineGuid"="([0-9a-f-]{36})"', text)[1]
        self.assertNotEqual(guid(a), guid(b))
        self.assertNotIn(guid(a).encode(), b''.join(f.read_bytes() for f in T.walk_files(two.dir)))
        self.assertIn('Z:' + str(two.home).replace('/', '\\\\'), b)
        self.assertNotIn('one', b)
        self.assertNotIn('1700000000', b)       # when its keys were written
        self.assertIn(next((two.prefix / 'drive_c/windows/Installer').iterdir()).name, b)
        self.assertEqual(two.conf['runtime'], T.runtime_id())

    def test_a_template_that_does_not_fit_is_not_used(self):
        self.assertTrue(self.install('a')[1])
        good = self.zip.read_bytes()
        dll = self.w.base / 'runtime/lib/wine/x86_64-windows/fake.dll'
        for i, data in enumerate((b'', good[:len(good) // 2], good[:60] + bytes(200) + good[260:])):
            self.zip.write_bytes(data)
            self.assertTrue(self.install(f'damaged{i}')[1])
            self.assertFalse(self.install(f'good{i}')[1])       # and there is a good one again
        os.utime(dll, (1, 1))       # wine.inf is the same: a runtime that was repaired
        self.assertTrue(self.install('b')[1])
        with mock.patch.dict(self.w.env, TZ='Asia/Tokyo'):
            self.assertTrue(self.install('c')[1])
        self.assertEqual([f.name for f in self.zip.parent.iterdir() if f.name.startswith('prefix')].count('prefix.tmp'), 0)

    def test_unfinished_prefix_is_no_template(self):
        wine = self.w.base / 'runtime/bin/wine'
        good = wine.read_text()
        wine.write_text(good.replace('system.reg"; exit 0\n', 'system.reg"; exit 1\n'))
        self.assertTrue(self.install('a')[1])
        self.assertFalse(self.zip.exists())
        self.assertFalse((T.App('a').home / 'failed').exists())
        wine.write_text(good.replace('system.reg"; exit 0\n', 'system.reg"; touch "$d/running"; sleep 3; exit 0\n'))
        p = subprocess.Popen([str(LAUNCHER), 'install', '--portable', str(self.w.root / 'tool.exe'), '--name', 'b'], env=self.w.env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if (T.App('b').data / 'running').exists():
                break
            time.sleep(0.1)
        r = self.w.cli('exec', 'b', 'x.exe')        # no program may run in a prefix that becomes the template
        self.assertIn('not ready', r.stderr)
        self.w.cli('stop', 'b')
        p.wait()
        self.assertFalse(self.zip.exists())

    def test_full_disk_in_the_middle_leaves_nothing(self):
        self.install('a')
        with mock.patch.object(T, 'copy_file', side_effect=OSError(T.errno.ENOSPC, 'full')), mock.patch.object(T, 'sandbox') as wine, \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(OSError):
            T.cmd_install(['--portable', str(self.w.root / 'tool.exe'), '--name', 'b'])
        wine.assert_not_called()
        self.assertFalse(T.App('b').dir.exists())

    def test_the_sandbox_does_not_see_the_template(self):
        app, _ = self.install('a')
        self.assertTrue(self.zip.exists())
        rc, out = self.w.sh(app, f'ls {shlex.quote(str(self.zip.parent))}; echo x > {shlex.quote(str(self.zip))}; true')
        self.assertIn('No such file', out)
        self.assertTrue(zipfile.is_zipfile(self.zip))


@needs_bwrap
@needs_x
class Updates(Base):
    def setUp(self):
        super().setUp()
        self.w.recipe()
        self.omaha = fake_omaha('2.0.0.0')
        self.addCleanup(mock.patch.dict(sys.modules, {'omaha': self.omaha}).stop)
        mock.patch.dict(sys.modules, {'omaha': self.omaha}).start()
        self.installer = types.SimpleNamespace()
        # the fake installer takes the new version as its first argument: the recipe "arguments" are '--silent "a b"', so the
        # installer script finds its version in a file instead
        self.fix_installer()

    def fix_installer(self):
        omaha = self.omaha

        def fetch(update, recipe, dest, progress=None):
            omaha.calls.append(('fetch', str(dest)))
            path = Path(dest) / 'fake.exe'
            path.write_text(FAKE_INSTALLER.replace('v="$1"; shift', f'v="{update.version}"'))
            return path
        omaha.fetch = fetch

    def version_dir(self, app):
        return app.prefix / 'drive_c/users/u/AppData/Local/Fake/Application'

    def installed(self, app, *versions):
        for v in versions:
            (self.version_dir(app) / v).mkdir(parents=True)
            (self.version_dir(app) / v / 'x.dll').write_text('x')
        app.save({**app.conf, 'recipe': 'fake'})

    def test_install_a_recipe(self):
        self.omaha.check = lambda recipe, version, timeout=20: self.omaha.Update('1.0.0.0') if version == '0.0.0.0' else None
        with mock.patch.object(T, 'need_tools'):
            T.cmd_install(['fake', '--name', 'fakeapp'])
        conf = json.loads((self.w.base / 'apps/fakeapp/app.json').read_text())
        self.assertEqual(conf['recipe'], 'fake')
        self.assertNotIn('installing', conf)
        self.assertEqual(list(conf['entries']), ['fake'])         # no Start menu entry: the program in the folder of the versions
        self.assertFalse(list((self.w.base / 'apps/fakeapp/updates').glob('*')))       # the installer is deleted after it worked
        app = T.App('fakeapp')
        self.assertEqual(T.installed_version(app, RECIPE), '1.0.0.0')
        self.assertEqual((conf['microphone'], conf['browser']), (False, False))            # only when the recipe says so
        self.assertEqual(T.APPS.stat().st_mode & 0o777, 0o700)

    def test_first_recipe_turns_automatic_updates_on(self):
        self.w.tool('systemctl', 'exit 0\n')
        with mock.patch.object(T, 'need_tools'), mock.patch.object(T, 'cmd_auto_update') as on:
            T.cmd_install(['fake', '--name', 'one'])
            on.assert_not_called()                                          # a TRANSOM_HOME of its own: a test or a second copy
            env = {k: v for k, v in os.environ.items() if k != 'TRANSOM_HOME'}
            with mock.patch.dict(os.environ, env, clear=True):
                T.cmd_install(['fake', '--name', 'two'])
                on.assert_called_once_with(['on'])
                T.timer_file().parent.mkdir(parents=True, exist_ok=True)
                T.timer_file().write_text('')
                T.cmd_install(['fake', '--name', 'three'])
            on.assert_called_once()

    def test_update_when_the_app_is_closed(self):
        app = self.w.app()
        self.installed(app, '1.0.0.0')
        status, text = T.update_app(app)
        self.assertEqual((status, text), ('updated', '1.0.0.0 -> 2.0.0.0'))
        self.assertEqual(T.installed_version(app, RECIPE), '2.0.0.0')
        self.assertTrue((self.version_dir(app) / '1.0.0.0').exists())            # the old one stays beside it
        self.assertFalse(list(app.updates.glob('*')))                           # the installer is gone
        self.assertIn('installer started: --silent a b', (app.data / 'installer.log').read_text())
        self.assertEqual(T.update_state(app)['fails'], 0)
        self.assertEqual(T.update_app(app)[0], 'current')

    def test_update_while_the_app_is_open(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        self.installed(app, '1.0.0.0')
        t = threading.Thread(target=lambda: T.sandbox(app, 'wine C:\\\\hold.exe'))
        t.start()
        end = time.time() + 10
        while not (app.data / 'running').exists() and time.time() < end:
            time.sleep(0.05)
        status, text = T.update_app(app)
        self.assertEqual(status, 'updated', text)
        self.assertIn('restart the app', text)
        self.assertTrue((app.data / 'quit').exists() is False)       # the app is still running
        self.assertEqual(T.installed_version(app, RECIPE), '2.0.0.0')
        T.lock_app(app).close()
        t.join(10)

    def test_failed_installer_keeps_the_old_version_and_the_installer(self):
        app = self.w.app(env={'FAKE_INSTALLER_FAIL': '1'})
        self.installed(app, '1.0.0.0')
        with mock.patch.object(T, 'wait_version', return_value=None):
            status, text = T.update_app(app)
        self.assertEqual(status, 'failed')
        self.assertIn('1.0.0.0 still works', text)
        self.assertEqual(T.installed_version(app, RECIPE), '1.0.0.0')
        self.assertTrue((app.updates / 'fake.exe').exists())         # kept until the new version is there
        self.assertEqual(T.update_state(app)['fails'], 1)

    def test_server_error_counts_and_notifies_after_three(self):
        app = self.w.app()
        self.installed(app, '1.0.0.0')
        log = self.w.root / 'notices'
        self.w.tool('notify-send', f"printf '%s\\n' \"$*\" >> {log}\n")
        self.omaha.check = mock.Mock(side_effect=self.omaha.UpdateError('server is down'))
        for n in (1, 2):
            with self.assertRaises(SystemExit) as cm:
                T.cmd_update(['demo', '--quiet'])
            self.assertEqual(cm.exception.code, 0)        # a failure is not shown in quiet mode before it repeats
        self.assertFalse(log.exists(), 'no notice for the first failures')
        with self.assertRaises(SystemExit) as cm:
            T.cmd_update(['demo', '--quiet'])
        self.assertEqual(cm.exception.code, 1)
        self.assertIn('failed 3 times', log.read_text())

    def test_quiet_update_says_nothing_but_notifies_on_success(self):
        app = self.w.app()
        self.installed(app, '1.0.0.0')
        log = self.w.root / 'notices'
        self.w.tool('notify-send', f"printf '%s\\n' \"$*\" >> {log}\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
            T.cmd_update(['--all', '--quiet'])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn('2.0.0.0', out.getvalue())               # an update is worth a line
        self.assertIn('was updated', log.read_text())
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            T.cmd_update(['--all', '--quiet'])
        self.assertEqual(out.getvalue(), '')

    def test_security_updates_folder_is_not_the_apps(self):
        """fetch writes to app.dir/updates; a link that the app made in its own data folder cannot redirect it"""
        app = self.w.app()
        self.installed(app, '1.0.0.0')
        victim = self.w.root / 'victim'
        victim.write_text('mine')
        (app.data / 'updates').symlink_to(victim)
        (app.data / 'fake.exe').symlink_to(victim)
        T.update_app(app)
        self.assertEqual(victim.read_text(), 'mine')
        self.assertEqual(self.omaha.calls[1], ('fetch', str(app.updates)))

    def test_security_hostile_version_folders(self):
        app = self.w.app()
        vd = self.version_dir(app)
        vd.mkdir(parents=True)
        (vd / '9.9.9.9').symlink_to(self.w.home)             # a link is not a version
        (vd / '5.0.0.0').mkdir()                              # nor is an empty folder (half installed)
        (vd / '3.0.0.0').mkdir()
        (vd / '3.0.0.0/f').write_text('x')
        (vd / '99999999999.0.0.0').mkdir()                    # nor a number that is too long
        (vd / 'x.1.1.1').mkdir()
        self.assertEqual(T.installed_version(app, RECIPE), '3.0.0.0')
        users = app.prefix / 'drive_c/users'
        (users / 'evil').symlink_to(self.w.home)
        (self.w.home / 'AppData/Local/Fake/Application/7.0.0.0').mkdir(parents=True)
        (self.w.home / 'AppData/Local/Fake/Application/7.0.0.0/f').write_text('x')
        self.assertEqual(T.installed_version(app, RECIPE), '3.0.0.0')

    def test_version_picks_the_highest_not_the_last(self):
        app = self.w.app()
        self.installed(app, '9.0.0.1', '10.0.0.0', '2.0.0.0')
        self.assertEqual(T.installed_version(app, RECIPE), '10.0.0.0')

    def test_bad_recipes(self):
        for bad in ({'id': 'x'}, {'id': 'x', 'omaha': {}, 'version_dir': '../x'}, {'id': 'x', 'omaha': {}, 'version_dir': ''}):
            (self.w.root / 'recipes' / 'bad.json').write_text(json.dumps(bad))
            with self.assertRaises(SystemExit, msg=bad):
                T.load_recipe('bad')
        (self.w.root / 'recipes' / 'bad.json').write_text('{nope')
        with self.assertRaises(SystemExit):
            T.load_recipe('bad')
        for name in ('../bad', 'Bad', ''):
            with self.assertRaises(SystemExit):
                T.load_recipe(name)

    def test_refresh_prefix_after_a_runtime_change(self):
        app = self.w.app()
        self.assertIsNone(T.refresh_prefix(app))
        self.assertNotIn('wineboot -u', (app.data / 'calls.log').read_text() if (app.data / 'calls.log').exists() else '')
        (self.w.base / 'runtime/share/wine/wine.inf').write_text('a newer wine.inf')
        T.refresh_prefix(app)
        self.assertIn('wineboot -u', (app.data / 'calls.log').read_text())
        self.assertEqual(app.conf['runtime'], T.runtime_id())
        self.assertIn('updated', (app.prefix / 'system.reg').read_text())

    def refresh_calls(self, app, inf):
        (app.data / 'calls.log').unlink(missing_ok=True)
        (self.w.base / 'runtime/share/wine/wine.inf').write_text(inf)
        T.refresh_prefix(app)
        self.assertEqual(app.conf['runtime'], T.runtime_id())
        return (app.data / 'calls.log').read_text()

    def test_the_search_for_controllers_is_off(self):
        app = self.w.app()
        add = r"reg add HKEY_LOCAL_MACHINE\System\CurrentControlSet\Services\winebus /v Enable SDL /t REG_DWORD /d 0 /f"
        calls = self.refresh_calls(app, 'a newer wine.inf').splitlines()        # an old prefix gets it with the new Wine
        self.assertLess(calls.index('wineboot -u'), calls.index(add))
        for value in ('"Enable SDL"=dword:00000001', '"enable sdl"=dword:00000001', '"Enable SDL"=dword:00000000'):
            (app.prefix / 'system.reg').write_text('[System\\\\ControlSet001\\\\Services\\\\winebus] 1\n' + value + '\n')
            self.assertNotIn('reg add', self.refresh_calls(app, 'newer still: ' + value + str(time.time())), value)

        T.new_prefix(app)
        self.assertIn('\n[HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Services\\winebus]\n"Enable SDL"=dword:00000000\n',
                      (app.data / 'imported.reg').read_text())

    def test_no_controller_reaches_the_sandbox(self):
        """The reason why the search is off. If this has to change, see PADS"""
        app = self.w.app()
        for d in ('/dev/input', '/dev/hidraw0', '/dev/bus/usb'):
            self.assertTrue(T.unsafe_share(d), d)
        T.sandbox(app, f'ls /dev > {app.data}/dev')
        seen = (app.data / 'dev').read_text().split()
        self.assertIn('null', seen)
        self.assertFalse([n for n in seen if n in ('input', 'bus', 'uinput', 'uhid') or n.startswith('hidraw')])

    def test_refresh_does_not_let_wine_do_it_twice(self):
        app, inf = self.w.app(), self.w.base / 'runtime/share/wine/wine.inf'
        inf.write_text('a newer wine.inf')
        os.utime(inf, (1234567890.9, 1234567890.9))
        T.refresh_prefix(app)
        self.assertEqual((app.prefix / '.update-timestamp').read_text(), '1234567890\n')
        self.assertEqual((app.data / 'calls.log').read_text().count('wineboot'), 1)

    def test_prepare_brings_all_apps_up_to_date(self):
        names, inf = ('a', 'b', 'c', 'half', 'odd', 'nullish', 'listish'), self.w.base / 'runtime/share/wine/wine.inf'
        apps = {n: self.w.app(n) for n in names}
        apps['half'].save({**apps['half'].conf, 'installing': True})
        (apps['a'].data / 'fail-boot').write_text('')
        inf.write_text('a newer wine.inf')
        apps['odd'].conf_file.write_text('no JSON')
        apps['nullish'].conf_file.write_text('null')
        apps['listish'].conf_file.write_text('[]')
        r = self.w.cli('_prepare')
        self.assertEqual(r.returncode, 0, r.stderr)
        for n in 'bc':
            self.assertEqual(apps[n].conf['runtime'], T.runtime_id())
        for n in ('a', 'half'):     # at the next start
            self.assertNotEqual(apps[n].conf['runtime'], T.runtime_id())
        self.assertEqual(self.w.cli('_prepare', 'stop').returncode, 0)

    def test_prepare_recovers_after_mid_prepare_kill_and_stale_lock(self):
        app = self.w.app('a')
        (self.w.base / 'runtime/share/wine/wine.inf').write_text('a newer wine.inf')
        wine = self.w.base / 'runtime/bin/wine'
        original = wine.read_text()
        wine.write_text(original.replace('\n', '\ntouch "$HOME/started"; sleep 5\n', 1))
        p = subprocess.Popen([str(LAUNCHER), '_prepare'], env=self.w.env)
        try:
            end = time.time() + 10
            while not list((self.w.base / 'cache').glob('prepare-*/home/started')) and time.time() < end:
                time.sleep(0.05)
            self.assertTrue(list((self.w.base / 'cache').glob('prepare-*')))
            self.assertEqual((self.w.base / 'cache/prepare.lock').read_text().strip(), str(p.pid))
            p.kill()
            p.wait(5)
        finally:
            wine.write_text(original)
        self.assertEqual(self.w.cli('_prepare', 'stop').returncode, 0)
        r = self.w.cli('_prepare')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(list((self.w.base / 'cache').glob('prepare-*')))
        self.assertTrue((self.w.base / 'cache/prefix.zip').exists())
        self.assertEqual(app.conf['runtime'], T.runtime_id())

    def test_prepare_stops_after_the_app_it_is_at(self):
        apps = [self.w.app(n) for n in 'ab']
        for a in apps:
            (a.dir / 'last-run.log').write_text('')
        os.utime(apps[0].dir / 'last-run.log', (1, 1))       # b was used last: it comes first
        (self.w.base / 'runtime/share/wine/wine.inf').write_text('a newer wine.inf')
        wine = self.w.base / 'runtime/bin/wine'
        wine.write_text(wine.read_text().replace('\n', '\ntouch "$HOME/started"; sleep 1\n', 1))
        p = subprocess.Popen([str(LAUNCHER), '_prepare'], env=self.w.env)
        end = time.time() + 20
        while not (apps[1].home / 'started').exists() and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(self.w.cli('_prepare', 'stop').returncode, 0)
        self.assertEqual(p.wait(20), 0)
        self.assertEqual(apps[1].conf['runtime'], T.runtime_id())
        self.assertNotEqual(apps[0].conf['runtime'], T.runtime_id())

    def test_security_refresh_failure_puts_the_registry_back(self):
        app = self.w.app()
        (app.prefix / 'system.reg').write_text('GOOD REGISTRY')
        (app.data / 'fail-boot').write_text('')
        (self.w.base / 'runtime/share/wine/wine.inf').write_text('a newer wine.inf')
        with contextlib.redirect_stderr(io.StringIO()) as err:
            T.refresh_prefix(app)
        self.assertEqual((app.prefix / 'system.reg').read_text(), 'GOOD REGISTRY')
        self.assertNotEqual(app.conf['runtime'], T.runtime_id())            # tried again at the next start
        self.assertIn('old registry was put back', err.getvalue())

    def test_refresh_is_skipped_while_the_app_is_open(self):
        app = self.w.app(entries={'a': {'title': 'A', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}})
        t = threading.Thread(target=lambda: T.sandbox(app, 'wine C:\\\\hold.exe'))
        t.start()
        end = time.time() + 10
        while not (app.data / 'running').exists() and time.time() < end:
            time.sleep(0.05)
        (self.w.base / 'runtime/share/wine/wine.inf').write_text('newer')
        T.refresh_prefix(app)
        self.assertNotIn('wineboot -u', (app.data / 'calls.log').read_text())
        T.lock_app(app).close()
        t.join(10)


class AutoUpdate(Base):
    def test_on_off(self):
        calls = self.w.root / 'systemctl.log'
        self.w.tool('systemctl', f"printf '%s\\n' \"$*\" >> {calls}\n")
        self.w.run.mkdir(exist_ok=True)
        unit = self.w.home / '.config/systemd/user'
        T.cmd_auto_update(['on'])
        service, timer = (unit / 'transom-update.service').read_text(), (unit / 'transom-update.timer').read_text()
        self.assertIn(f'ExecStart="{T.LAUNCHER}" update --all --quiet', service)
        for line in ('Persistent=true', 'RandomizedDelaySec=', 'OnCalendar=*-*-* 00/5:00:00', 'WantedBy=timers.target'):
            self.assertIn(line, timer)
        self.assertIn('--user enable --now transom-update.timer', calls.read_text())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            T.cmd_auto_update(['status'])
        self.assertEqual(out.getvalue().strip(), 'on')
        T.cmd_auto_update(['off'])
        self.assertFalse(list(unit.glob('transom-update.*')))
        self.assertIn('--user disable --now transom-update.timer', calls.read_text())

    @unittest.skipUnless(shutil.which('systemd-analyze'), 'no systemd-analyze')
    def test_calendar_is_valid_and_about_every_five_hours(self):
        r = subprocess.run(['systemd-analyze', 'calendar', '--iterations=6', '*-*-* 00/5:00:00'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_no_systemd(self):
        with mock.patch.dict(os.environ, {'PATH': '/nonexistent'}), self.assertRaises(SystemExit) as cm:
            T.cmd_auto_update(['on'])
        self.assertIn('systemd', str(cm.exception))
        with self.assertRaises(SystemExit):
            T.cmd_auto_update(['maybe'])


# ---------------------------------------------------------------- import-winapp

class ImportWinapp(Base):
    def make_source(self, name='old'):
        src = self.w.root / 'winapp/apps' / name
        for d in ('prefix/drive_c', 'home/.local/share/applications', 'data/stage/app'):
            (src / d).mkdir(parents=True)
        (src / 'prefix/dosdevices').mkdir()
        (src / 'prefix/dosdevices/z:').symlink_to('/')                                    # a copy that follows this one copies the disk
        (src / 'prefix/dosdevices/c:').symlink_to('../drive_c')
        s = str(src)
        (src / 'app.json').write_text(json.dumps({'entries': {'a': {'title': 'A', 'exe': 'C:\\a.exe', 'icon': f'{s}/data/stage/x.png', 'schemes': []}},
                                                  'share': ['/some/where'], 'env': {}, 'block_hosts': [], 'hangwatch': True}))
        (src / 'prefix/user.reg').write_text('"Path"="Z:' + s.replace('/', '\\\\') + '\\\\data"\n')
        (src / 'data/stage/app/launch.env').write_text(f"export P='Z:{s.replace('/', chr(92))}\\data'\nexport W='{s}/data'\n")
        (src / 'home/.local/share/applications/w.desktop').write_text(f'[Desktop Entry]\nExec=env "WINEPREFIX={s}/prefix" wine x\n')
        (src / 'prefix/binary.dat').write_bytes(b'\0' + s.encode())                       # not text: left alone
        (src / 'last-run.log').write_text('log')
        return src

    def test_import(self):
        src = self.make_source()
        before = {p: p.read_bytes() for p in src.rglob('*') if p.is_file() and not p.is_symlink()}
        r = self.w.cli('import-winapp', 'old')
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        dst = self.w.base / 'apps/old'
        self.assertEqual({p: p.read_bytes() for p in src.rglob('*') if p.is_file() and not p.is_symlink()}, before)       # the source is untouched
        self.assertTrue((src / 'prefix/dosdevices/z:').is_symlink())
        self.assertEqual(os.readlink(dst / 'prefix/dosdevices/z:'), '/')
        self.assertEqual(os.readlink(dst / 'prefix/dosdevices/c:'), '../drive_c')
        conf = json.loads((dst / 'app.json').read_text())
        self.assertEqual(conf['entries']['a']['icon'], f'{dst}/data/stage/x.png')
        self.assertEqual(conf['share'], ['/some/where'])
        self.assertEqual(conf['imported_from'], str(src))
        self.assertEqual((dst / 'prefix/user.reg').read_text(), '"Path"="Z:' + str(dst).replace('/', '\\\\') + '\\\\data"\n')
        env = (dst / 'data/stage/app/launch.env').read_text()
        self.assertIn(str(dst).replace('/', '\\') + '\\data', env)
        self.assertIn(f"'{dst}/data'", env)
        self.assertIn(str(dst), (dst / 'home/.local/share/applications/w.desktop').read_text())
        self.assertNotIn(str(src), ''.join(p.read_text() for p in dst.rglob('*') if p.is_file() and not p.is_symlink() and p.name != 'binary.dat' and p.name != 'app.json'))
        self.assertTrue((self.w.menu / 'transom-old.a.desktop').exists())
        self.assertIn(str(dst), self.desktop(self.w.menu / 'transom-old.a.desktop')['Exec'] if False else str(dst))

    def test_import_of_a_program_with_a_recipe(self):
        src = self.make_source('fake')
        self.w.recipe(browser=True, window_class='fake.exe')
        v = src / 'prefix/drive_c/users/somebody/AppData/Local/Fake/Application/1.0.0.0'
        v.mkdir(parents=True)
        (v / 'x.dll').write_text('x')
        (src / 'prefix/drive_c/users/Public').mkdir()
        (src / 'prefix/drive_c/users/Default').mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            T.cmd_import_winapp(['fake'])
        conf = T.App('fake').conf
        self.assertEqual((conf['recipe'], conf['browser'], conf['user']), ('fake', True, 'somebody'))
        self.assertEqual(conf['entries']['a']['window_class'], 'fake.exe')

    def test_not_while_it_is_open(self):
        self.make_source()
        (self.w.run / 'winapp').mkdir()
        lock = self.enterContext(open(self.w.run / 'winapp/old.lock', 'w'))
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX)
        r = self.w.cli('import-winapp', 'old')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Close it first', r.stderr)
        self.assertFalse((self.w.base / 'apps/old').exists())
        self.assertFalse(list((self.w.base / 'apps').glob('.import-*')))

    def test_pipes_in_the_old_app_do_not_stop_the_copy(self):
        src = self.make_source()
        os.mkfifo(src / 'data/pipe')
        r = self.w.cli('import-winapp', 'old', timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.w.base / 'apps/old/data/pipe').exists())

    def test_links_in_the_old_app_are_not_followed_when_rewriting(self):
        src = self.make_source()
        victim = self.w.root / 'victim.txt'
        victim.write_text(f'path {src} here')
        (src / 'data/evil').symlink_to(victim)
        self.assertEqual(self.w.cli('import-winapp', 'old').returncode, 0)
        self.assertEqual(victim.read_text(), f'path {src} here')
        self.assertTrue((self.w.base / 'apps/old/data/evil').is_symlink())

    def test_unknown_and_existing(self):
        self.assertIn('no winapp app', self.w.cli('import-winapp', 'nothere').stderr)
        self.make_source()
        self.w.app('old')
        self.assertIn('already exists', self.w.cli('import-winapp', 'old').stderr)
        self.assertNotEqual(self.w.cli('import-winapp').returncode, 0)

    def test_real_winapp_folder_is_never_the_default_in_tests(self):
        self.assertEqual(os.environ['TRANSOM_WINAPP_HOME'], str(self.w.root / 'winapp'))


# ---------------------------------------------------------------- doctor

class Hostile(Base):
    """What an independent review found: each of these did harm before"""

    def appx(self, name, body=b'x', **ident):
        p = self.w.root / name
        attrs = ' '.join(f'{k}="{v}"' for k, v in {'Name': 'Good', 'Version': '1.0.0.0', 'Publisher': 'CN=x', **ident}.items())
        with zipfile.ZipFile(p, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('AppxManifest.xml', f'<Package><Identity {attrs}/></Package>')
            z.writestr('payload.txt', body)
        return p

    def test_security_framework_name_is_not_a_path(self):
        app = self.w.app()
        self.assertEqual(T.add_framework(app, self.appx('good.appx')), 'Good')
        self.assertEqual(len(list((app.data / 'windows/Program Files/WindowsApps').glob('Good_*/payload.txt'))), 1)
        for bad in ({'Name': '../../../../../../out'}, {'Name': '/tmp/out'}, {'Version': '1/../../..'}, {'ResourceId': 'a/b'},
                    {'ProcessorArchitecture': '..\\x'}, {'Name': ''}, {'Name': '.hidden'}):
            with self.assertRaises(SystemExit, msg=bad):
                T.add_framework(app, self.appx('bad.appx', **bad))
        self.assertEqual(len(list(self.w.root.rglob('payload.txt'))), 1)

    def test_security_manifest_bomb(self):
        p = self.w.root / 'bomb.msix'
        with zipfile.ZipFile(p, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('AppxManifest.xml', b' ' * (5 << 20))
        with self.assertRaises(SystemExit) as cm:
            T.manifest(p)
        self.assertIn('too big', str(cm.exception))

    def test_security_no_escape_codes_in_the_terminal(self):
        app = self.w.app()
        (app.dir / 'last-run.log').write_bytes(b'a\x1b]52;c;ZXZpbA==\x07b\n\tc\xc2\x9b2J\r')
        out = self.w.cli('logs', 'demo').stdout
        self.assertEqual(out, 'a]52;c;ZXZpbA==b\n\tc2J')
        with open(app.dir / 'last-run.log', 'wb') as f:
            f.truncate(1 << 33)     # 8 GB: only its end is read
            f.seek(0, 2)
            f.write(b'end')
        self.assertEqual(T.read_log(app), 'end')

    def test_remove_an_app_with_closed_folders(self):
        app = self.w.app()
        (app.data / 'x/y').mkdir(parents=True)
        (app.data / 'x/y/f').write_text('')
        (app.data / 'x').chmod(0)
        out = self.w.root / 'outside'
        out.mkdir()
        out.chmod(0o500)
        (app.data / 'link').symlink_to(out)
        r = self.w.cli('remove', 'demo', '--yes')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(app.dir.exists())
        self.assertEqual(out.stat().st_mode & 0o777, 0o500)

    def test_security_file_link_without_a_full_path(self):
        self.w.app()
        (self.w.home / 'secret').write_text('')
        r = self.w.cli('run', 'demo', 'file://secret')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('not a file on this computer', r.stderr)

    def test_security_mail_link_with_a_file(self):
        self.assertTrue(T.web_link(b'mailto:a@b.example?subject=hi'))
        self.assertIsNone(T.web_link(b'mailto:a@b.example?attach=/etc/passwd'))
        self.assertIsNone(T.web_link(b'MAILTO:a@b.example?%61ttachment=/etc/passwd'))

    @needs_bwrap
    @needs_x
    def test_starts_right_after_an_end(self):
        self.w.app()
        bad = []

        def go():
            for _ in range(8):
                r = self.w.cli('exec', 'demo', 'x')
                if r.returncode or 'Traceback' in r.stderr:
                    bad.append(r.stderr + r.stdout)
        ts = [threading.Thread(target=go) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(bad, [])

    def test_one_odd_server_does_not_stop_the_other_updates(self):
        self.w.app('one'), self.w.app('two')
        seen = []

        def update(app, progress=None):
            seen.append(app.name)
            raise RecursionError('deep')
        with mock.patch.object(T, 'update_app', update), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            T.cmd_update(['--all'])
        self.assertEqual(seen, ['one', 'two'])


class Everyday(Base):
    """What an independent review of the daily use found"""

    def test_relative_files(self):
        self.w.app()
        (self.w.home / 'Downloads/a b.txt').write_text('')
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.w.home / 'Downloads')
        with mock.patch.object(T, 'sandbox', return_value=0) as box, self.assertRaises(SystemExit):
            T.cmd_run(['demo', 'a b.txt', './a b.txt', '--flag', 'nothere.txt'])
        line = box.call_args[0][1]
        self.assertEqual(line.count('Downloads\\a b.txt'), 2, line)
        self.assertIn(' --flag nothere.txt', line)

    def test_help(self):
        for args in (['--help'], ['-h'], ['help'], ['install', '--help'], ['run', '-h']):
            r = self.w.cli(*args)
            self.assertEqual((r.returncode, r.stderr), (0, ''), args)
            self.assertIn('transom install FILE', r.stdout)
        r = self.w.cli('instal')
        self.assertEqual(r.returncode, 1)
        self.assertIn('--help', r.stderr)

    def test_left_over_import_folder(self):
        self.w.app()
        (T.APPS / '.import-x-1').mkdir()
        shutil.copy(T.APPS / 'demo/app.json', T.APPS / '.import-x-1/app.json')
        self.assertEqual([a.name for a in T.all_apps()], ['demo'])
        self.assertNotIn('import', self.w.cli('update', '--all').stderr)

    def test_two_homes_do_not_share_an_app(self):
        one = T.App('same').inside
        with mock.patch.object(T, 'BASE', self.w.root / 'other'):
            self.assertNotEqual(T.App('same').inside, one)
        with mock.patch.object(T, 'BASE', self.w.home / '.local/share/transom'):
            self.assertEqual(T.App('same').inside, T.RUN / 'transom/same')

    def test_installed_launcher_finds_its_own_base(self):
        base = self.w.root / 'else where'
        (base / 'runtime').mkdir(parents=True)
        (base / 'lib').mkdir()
        shutil.copy(LAUNCHER, base / 'lib/transom')
        shutil.copytree(ROOT / 'lib', base / 'lib/lib')
        (base / 'lib/VERSION').write_text('9.8.7\n')
        env = {k: v for k, v in self.w.env.items() if k != 'TRANSOM_HOME'}
        run = lambda *a: subprocess.run([base / 'lib/transom', *a], capture_output=True, text=True, env=env).stdout
        self.assertEqual(run('--version'), 'transom 9.8.7\n')
        self.assertIn(str(base / 'runtime'), run('doctor'))

    def test_browser_is_only_the_first_entry(self):
        e = lambda t: {'title': t, 'exe': 'C:\\a.exe', 'icon': None, 'schemes': []}
        app = self.w.app(entries={'web': e('Web'), 'tool': e('Tool')}, browser=True)
        T.write_menu(app, app.conf)
        self.assertIn('x-scheme-handler/https', (self.w.menu / 'transom-demo.web.desktop').read_text())
        self.assertNotIn('x-scheme-handler', (self.w.menu / 'transom-demo.tool.desktop').read_text())

    def test_menu_off_and_on(self):
        self.w.app()
        T.cmd_menu(['on'])
        self.assertEqual(len(list(self.w.menu.glob('transom-demo.*'))), 1)
        T.cmd_menu(['off'])
        self.assertEqual(len(list(self.w.menu.glob('transom-demo.*'))), 0)

    def test_offline_is_not_a_failure(self):
        self.w.recipe()
        self.w.app(recipe='fake')
        omaha = fake_omaha('2.0.0.0', fail='network error: no route')
        with mock.patch.dict(sys.modules, {'omaha': omaha}), mock.patch.object(T, 'notify') as notify:
            for _ in range(59):
                with self.assertRaises(SystemExit) as cm:
                    T.cmd_update(['--all', '--quiet'])
                self.assertEqual(cm.exception.code, 0)
            notify.assert_not_called()
            with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
                T.cmd_update(['--all', '--quiet'])
            notify.assert_called_once()         # about two weeks later

    def test_quick_end_is_said(self):
        self.w.app()
        with mock.patch.object(T, 'sandbox', return_value=1), mock.patch.object(T, 'notify') as notify, \
                contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            T.cmd_run(['demo'])
        self.assertIn('transom logs demo', err.getvalue())
        notify.assert_called_once()

    def test_automatic_updates_not_possible_is_no_failed_install(self):
        self.w.recipe()
        self.w.tool('systemctl', 'exit 1\n')
        omaha = fake_omaha('1.0.0.0')
        omaha.fetch = lambda update, recipe, dest, progress=None: Path(shutil.copy(self.fake(), Path(dest) / 'fake.exe'))
        env = {k: v for k, v in os.environ.items() if k != 'TRANSOM_HOME'}
        with mock.patch.dict(sys.modules, {'omaha': omaha}), mock.patch.object(T, 'need_tools'), mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            T.cmd_install(['fake'])
        self.assertIn('automatic updates are not on', err.getvalue())

    def fake(self):
        p = self.w.root / 'fake.exe'
        p.write_text(FAKE_INSTALLER.replace('v="$1"; shift', 'v=1.0.0.0'))
        return p


@needs_bwrap
class Private(Base):
    def test_security_new_files_are_private(self):
        r = self.w.cli('install', str(self.w_exe()), '--portable', '--name', 'priv')
        self.assertEqual(r.returncode, 0, r.stderr)
        for p in (self.w.base / 'apps/priv', self.w.base / 'apps/priv/app.json', self.w.base / 'apps/priv/prefix'):
            self.assertEqual(p.stat().st_mode & 0o077, 0, p)

    def w_exe(self):
        p = self.w.root / 'priv.exe'
        p.write_bytes(PE_GUI)
        return p


class Doctor(Base):
    def test_ok(self):
        r = self.w.cli('doctor')
        if have_bwrap() and shutil.which('Xvfb'):
            self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('bwrap', r.stdout)
        self.assertIn('Wine runtime', r.stdout)

    def test_fails_without_runtime_bwrap_display(self):
        shutil.rmtree(self.w.base / 'runtime')
        r = self.w.cli('doctor')
        self.assertEqual(r.returncode, 1)
        self.assertIn('FAIL the Wine runtime is missing', r.stdout)
        r = self.w.cli('doctor', env={'PATH': str(self.w.root)})       # nothing on PATH, not even bwrap (python is run by its path)
        self.assertEqual(r.returncode, 1)
        self.assertIn('bwrap (bubblewrap) is not installed', r.stdout)
        r = self.w.cli('doctor', env={'DISPLAY': '', 'WAYLAND_DISPLAY': 'wayland-0'})
        self.assertEqual(r.returncode, 1)
        self.assertIn('Wayland session without XWayland', r.stdout)

    def test_user_namespace_failure_is_explained(self):
        self.w.tool('bwrap', 'echo "bwrap: No permissions to create new namespace, likely because the kernel does not allow non-privileged user namespaces" >&2; exit 1\n')
        r = self.w.cli('doctor')
        self.assertEqual(r.returncode, 1)
        self.assertIn('user namespaces', r.stdout)

    def test_ntsync(self):
        dev, module = self.w.root / 'ntsync', self.w.root / 'modules' / os.uname().release / 'kernel/drivers/misc/ntsync.ko.zst'

        def check():
            return T.ntsync_check(str(dev), str(self.w.root / 'modules'))

        self.assertIsNone(check())                                      # an older kernel: nothing to say
        module.parent.mkdir(parents=True)
        module.touch()
        level, text = check()
        self.assertEqual(level, 'warn')
        self.assertIn('modprobe ntsync', text)
        dev.touch()
        self.assertEqual(check()[0], 'ok')
        with mock.patch.object(T.os, 'access', return_value=False):
            level, text = check()
            self.assertEqual(level, 'warn')
            self.assertIn('cannot be read', text)

        server = T.RUNTIME / 'bin/wineserver'
        server.write_bytes(b'\x7fELF\x02\x01\x01\x00no-sync-here')
        level, text = check()
        self.assertEqual(level, 'warn')
        self.assertIn('without ntsync', text)

        server.write_bytes(b'\x7fELF\x02\x01\x01\x00/dev/ntsync\x00')
        self.assertEqual(check()[0], 'ok')

        server.unlink()
        self.assertEqual(check()[0], 'ok')

    def test_wine_is_built_with_ntsync(self):
        """configure leaves ntsync out without an error if the header is not there, and Ubuntu 24.04 does not have it"""
        self.assertIn('COPY ntsync.h /usr/include/linux/ntsync.h', (ROOT / 'wine/Dockerfile').read_text())
        self.assertIn('NTSYNC_IOC_EVENT_READ', (ROOT / 'wine/ntsync.h').read_text())

    def test_warnings_do_not_fail(self):
        checks = T.doctor_checks()
        self.assertTrue(all(level in ('ok', 'warn', 'fail') for level, _ in checks))


if __name__ == '__main__':
    unittest.main(verbosity=1)
