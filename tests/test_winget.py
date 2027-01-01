#!/usr/bin/env python3
"""Offline tests of lib/winget.py and of installing and updating apps from the winget catalogue. A small web server on this
computer stands in for Microsoft's, with a catalogue made here; the installers are shell scripts for the fake Wine."""
import contextlib, errno, hashlib, http.server, io, os, re, sqlite3, struct, sys, threading, time, unittest, zipfile, zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_transom as base
from test_transom import PE_GUI, T, needs_bwrap, needs_x

sys.path.insert(0, str(base.ROOT / 'lib'))
import winget as W


def mszip(data, block=32768):
    out, before = b'', b''
    for i in range(0, len(data), block):
        c = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=before) if before else zlib.compressobj(9, zlib.DEFLATED, -15)
        z = b'CK' + c.compress(data[i:i + block]) + c.flush()
        out += struct.pack('<I', len(z)) + z
        before = data[:i + block][-32768:]
    return b'\x0a\x51\xe5\xc0' + struct.pack('<HBBQQ', 24, 0, 2, len(data), min(len(data), block)) + out


def yaml(value, depth=0):
    """Enough YAML for a manifest, in the style of the real ones"""
    pad, out = ' ' * depth, ''
    if isinstance(value, dict):
        for k, v in value.items():
            out += f'{pad}{k}:' + (f'\n{yaml(v, depth + (0 if isinstance(v, list) else 2))}' if isinstance(v, (dict, list)) else f' {v}\n')
        return out
    return ''.join(f'{pad}- ' + (yaml(v, depth + 2).lstrip() if isinstance(v, dict) else f'{v}\n') for v in value)


class Server:
    """http://127.0.0.1:PORT/ with the files in self.files; publish() makes the catalogue"""

    def __init__(self, test):
        self.files, self.hits, self.apps = {}, [], {}
        self.unchanged, self.cut, self.pause = False, False, 0       # how it answers for the catalogue: 304; only a half of it, until goes_on
        self.answers, self.goes_on = threading.Event(), threading.Event()
        self.answers.set()
        test.addCleanup(lambda: (self.answers.set(), self.goes_on.set()))
        me = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                me.hits.append(self.path)
                data = me.files.get(self.path)
                if data is not None and self.path == '/source2.msix':
                    if not me.answers.wait(30):
                        return
                    if me.unchanged and 'If-Modified-Since' in self.headers:
                        self.send_response(304)
                        return self.end_headers()
                self.send_response(200 if data is not None else 404)
                self.send_header('Content-Length', str(len(data or b'')))
                self.end_headers()
                if data is not None and self.path == '/source2.msix' and me.cut:
                    self.wfile.write(data[:len(data) // 2])
                    return me.goes_on.wait(30)
                while self.path == '/source2.msix' and me.pause and data:
                    self.wfile.write(data[:len(me.files[self.path]) // 10 + 1])
                    data = data[len(me.files[self.path]) // 10 + 1:]
                    time.sleep(me.pause)
                self.wfile.write(data or b'')

            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{s.server_port}'
        test.addCleanup(lambda: (s.shutdown(), s.server_close()))

    def add(self, ident, version, installer, name=None, moniker=None, code=None, kind='nullsoft', **more):
        path = f'/dl/{ident}-{version}.bin'
        self.files[path] = installer
        manifest = {'InstallerType': kind, 'Installers': [
            {'Architecture': 'arm64', 'InstallerSha256': '0' * 64, 'InstallerUrl': self.url + '/arm'},
            {'Architecture': 'x64', 'InstallerSha256': hashlib.sha256(installer).hexdigest().upper(), 'InstallerUrl': self.url + path, **more}],
            'PackageIdentifier': ident, 'PackageName': name or ident, 'PackageVersion': version}
        text = yaml(manifest).encode()
        self.files[f'/manifests/{ident}/{version}'] = text
        a = self.apps.setdefault(ident, {'versions': [], 'name': name or ident, 'moniker': moniker, 'code': code})
        a['versions'].insert(0, (version, hashlib.sha256(text).hexdigest()))
        self.publish()

    def publish(self):
        p = base.TESTROOT / f'index-{os.getpid()}.db'
        p.unlink(missing_ok=True)
        db = sqlite3.connect(p)
        db.executescript('create table packages(rowid integer primary key, id, name, moniker, latest_version, arp_min_version, arp_max_version, hash blob);'
                         'create table productcodes2(productcode, package); create table pfns2(pfn, package);')
        for n, (ident, a) in enumerate(self.apps.items(), 1):
            data = mszip(('sV: 1.0\nvD:\n' + ''.join(f'- v: {v}\n  rP: manifests/{ident}/{v}\n  s256H: {h}\n' for v, h in a['versions'])).encode())
            h = hashlib.sha256(data)
            self.files[f'/packages/{ident}/{h.hexdigest()[:8]}/versionData.mszyml'] = data
            db.execute('insert into packages values (?,?,?,?,?,null,null,?)', (n, ident, a['name'], a['moniker'], a['versions'][0][0], h.digest()))
            if a['code']:
                db.execute('insert into productcodes2 values (?,?)', (a['code'], n))
        db.commit()
        db.close()
        z = io.BytesIO()
        with zipfile.ZipFile(z, 'w') as f:
            f.writestr('Public/index.db', p.read_bytes())
        p.unlink()
        self.files['/source2.msix'] = z.getvalue()


def installer(version, exe='Tool.exe', code='tool_is1', status=0, extra=''):
    """A fake installer: puts a program into Program Files, registers it, and notes how it was called"""
    return f'''MZ=1
echo "{version}: $*" >> "${{WINEPREFIX%/prefix}}/data/installer.log"
d="$WINEPREFIX/drive_c/Program Files/Tool"; mkdir -p "$d"
python3 -c "import sys;open(sys.argv[1],'wb').write(bytes.fromhex(sys.argv[2]))" "$d/{exe}" {PE_GUI.hex()}
printf '[Software\\\\\\\\Microsoft\\\\\\\\Windows\\\\\\\\CurrentVersion\\\\\\\\Uninstall\\\\\\\\{code}] 1\\n"DisplayName"="Tool {version}"\\n"DisplayVersion"="{version}"\\n' > "$WINEPREFIX/system.reg"
{extra}
exit {status}
'''.encode()


class Formats(unittest.TestCase):
    def test_yaml(self):
        text = r'''# a comment
Author: A: B
Empty:
Quoted: "Copyright \xA9 \"x\" \u4E13 a long
  text\n\nnew  \
  \ joined"
Single: 'it''s # no comment'
Plain: a text that
  goes on

  after a break   # comment
Version: 1.10
List:
- one
- two: 2
  three:
    four: 4
-   - nested
Installers:
- Architecture: x64
  Switches:
    Silent: /S /D="C:\x y"
- Architecture: x86
Block: |-
  line 1
    line 2
Url: https://example.com/a?b=c#d
None: []
'''
        self.assertEqual(W.read_yaml(text), {
            'Author': 'A: B', 'Empty': None, 'Quoted': 'Copyright © "x" 专 a long text\n\nnew   joined', 'Single': "it's # no comment",
            'Plain': 'a text that goes on\nafter a break', 'Version': '1.10', 'List': ['one', {'two': '2', 'three': {'four': '4'}}, ['nested']],
            'Installers': [{'Architecture': 'x64', 'Switches': {'Silent': '/S /D="C:\\x y"'}}, {'Architecture': 'x86'}],
            'Block': 'line 1\n  line 2', 'Url': 'https://example.com/a?b=c#d', 'None': []})

    def test_damaged_yaml_is_an_error_not_a_crash(self):
        for bad in ('a: "no end', 'a: b\n   c d\n x: y\n  - z', '- a\n b', 'a:\n' + ''.join(' ' * i + '- \n' for i in range(400)), '\t\tx', '"'):
            with contextlib.suppress(W.CatalogueError):
                W.read_yaml(bad)

    def test_mszip(self):
        data = os.urandom(3000) * 40 + b'end'
        self.assertEqual(W.unpack_mszip(mszip(data)), data)
        good = mszip(b'text' * 100)
        for bad in (b'', good[:20], good[:-9], b'x' + good[1:], good[:8] + b'\xff' * 8 + good[16:]):
            with self.assertRaises(W.CatalogueError):
                W.unpack_mszip(bad)

    def test_versions(self):
        order = ['0.9', '1.0-beta', '1.0', '1.0.1', '1.2', '1.10', '2026.1', '2026.11.3']
        self.assertEqual(sorted(order[::-1], key=W.version_key), order)
        self.assertEqual(W.version_key('v1.2.0.0'), W.version_key('1.2'))

    def test_choose(self):
        def i(**k):
            return {'InstallerSha256': 'a' * 64, 'InstallerUrl': 'https://x/y', **k}
        m = {'InstallerType': 'exe', 'InstallerSwitches': {'Silent': '/q', 'Custom': '/all'}, 'Installers': [
            i(Architecture='arm64'), i(Architecture='x86', InstallerType='nullsoft'), i(Architecture='x64', Scope='machine'),
            i(Architecture='x64', Scope='user', InstallerSwitches={'Custom': '/me'}), i(Architecture='x64', InstallerType='pwa')]}
        x = W.choose(m)
        self.assertEqual((x['Architecture'], x['scope'], W.switches(x)), ('x64', 'user', ('/q /me', True)))
        quiet = i(Architecture='x64', InstallModes=['silent'], InstallerSwitches={})
        self.assertEqual(W.switches(W.choose({'InstallerType': 'exe', 'Installers': [quiet]})), ('', True))
        self.assertEqual(W.switches(W.choose({'InstallerType': 'exe', 'Installers': [{**quiet, 'InstallModes': None}]})), ('', False))
        self.assertEqual(W.choose(m, like={'scope': 'machine'})['scope'], 'machine')      # an update stays where the app is
        self.assertEqual(W.choose(m, like={'arch': 'x86', 'kind': 'nullsoft'})['Architecture'], 'x86')
        self.assertIsNone(W.choose({'InstallerType': 'exe', 'Installers': [i(Architecture='arm64')]}))
        bad = [i(Architecture='x64', InstallerUrl='file:///etc/passwd'), i(Architecture='x64', InstallerSha256='')]
        self.assertIsNone(W.choose({'InstallerType': 'exe', 'Installers': bad}))

    def test_dependencies(self):
        x = {'Dependencies': {'PackageDependencies': [{'PackageIdentifier': p} for p in ('Microsoft.VCRedist.2015+.x64', 'Microsoft.DotNet.DesktopRuntime.8')]}}
        self.assertEqual(W.dependencies(x), ['Microsoft.DotNet.DesktopRuntime.8'])


class Catalogue(base.Base):
    def setUp(self):
        super().setUp()
        self.s = Server(self)
        p = mock.patch.object(W, 'CDN', self.s.url)
        p.start()
        self.addCleanup(p.stop)
        self.w.env['TRANSOM_WINGET_URL'] = self.s.url
        self.s.add('Acme.Tool', '1.0', installer('1.0'), name='Tool', moniker='tool', code='tool_is1')

    def install(self, *args):
        r = self.w.cli('install', *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return T.App('tool')

    def update(self, app):
        """transom update, some hours later: the local copy of the catalogue is old by then"""
        os.utime(self.w.base / 'cache/winget.db', (1, 1))
        with contextlib.redirect_stdout(io.StringIO()):
            return T.update_app(app)

    def log(self, app):
        return (app.data / 'installer.log').read_text()

    def lossy(self, size, cuts, ranges=True):
        """An installer of size bytes whose server ends the connection at each of cuts. Returns (x, folder, bytes sent)"""
        data, sent, cuts = os.urandom(1 << 16) * (size >> 16), [], list(cuts)

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                at = int(re.search(r'\d+', self.headers.get('Range') or '0')[0]) if ranges else 0
                end = cuts.pop(0) if cuts else size
                self.send_response(206 if at else 200)
                self.send_header('Content-Length', str(size - at))
                self.end_headers()
                self.wfile.write(data[at:end])
                sent.append(max(0, end - at))

            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (s.shutdown(), s.server_close()))
        folder = self.w.root / 'dl'
        folder.mkdir(exist_ok=True)
        return {'InstallerSha256': hashlib.sha256(data).hexdigest(), 'InstallerUrl': f'http://127.0.0.1:{s.server_port}/x.exe', 'kind': 'exe'}, folder, sent

    def test_download_goes_on_after_each_cut(self):
        size = 8 << 20
        x, folder, sent = self.lossy(size, [size * i // 8 for i in range(1, 8)])
        with mock.patch.object(W.time, 'sleep'):
            self.assertEqual(W.download(x, folder).stat().st_size, size)
        self.assertEqual((len(sent), sum(sent)), (8, size))         # nothing twice

    def test_download_gives_up_and_the_next_install_goes_on(self):
        size = 8 << 20
        x, _, sent = self.lossy(size, [size * 3 // 4, *[0] * 5])
        app = self.w.app()
        app.updates.mkdir()
        with mock.patch.object(W, 'OUTAGE', 0.2), mock.patch.object(W.time, 'sleep', lambda s: threading.Event().wait(0.1)):
            with self.assertRaises(W.CatalogueError):
                W.download(x, app.updates)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            T.keep_part(app)
        self.assertIn('6 MB of the download are kept', err.getvalue())
        T.delete_app(app)
        app = self.w.app()
        app.updates.mkdir()
        T.take_part(app, x['InstallerSha256'].upper())
        sent.clear()
        with mock.patch.object(W.time, 'sleep'):
            W.download(x, app.updates)
        self.assertEqual(sum(sent), size // 4)
        self.assertEqual(list((self.w.base / 'cache/parts').iterdir()), [])

    def test_download_that_can_not_go_on(self):
        size = 4 << 20
        x, folder, _ = self.lossy(size, [size // 2] * 99, ranges=False)     # it always starts again, and never gets further
        with mock.patch.object(W, 'OUTAGE', 0.2), mock.patch.object(W.time, 'sleep', lambda s: threading.Event().wait(0.1)):
            with self.assertRaises(W.CatalogueError):
                W.download(x, folder)
        # nor does it when each second try brings more than the one before it
        x, folder, sent = self.lossy(size, [size // 2, size // 4] * 50, ranges=False)
        with mock.patch.object(W, 'OUTAGE', 0.2), mock.patch.object(W.time, 'sleep', lambda s: threading.Event().wait(0.1)):
            with self.assertRaises(W.CatalogueError):
                W.download(x, folder)
        self.assertLess(len(sent), 20)
        with mock.patch.object(W.urllib.request, 'urlopen', side_effect=OSError(errno.ENOSPC, 'full')) as u:
            with self.assertRaises(W.CatalogueError):
                W.download(x, folder)
        self.assertEqual(u.call_count, 1)

    def test_old_parts_go_away(self):
        kept, app = self.w.base / 'cache/parts', self.w.app()
        kept.mkdir(parents=True)
        (kept / 'old.part').write_text('')
        os.utime(kept / 'old.part', (1, 1))
        (kept / 'new.part').write_text('')
        T.keep_part(app)
        self.assertEqual([f.name for f in kept.iterdir()], ['new.part'])

    def test_find_and_search(self):
        self.s.add('Acme.Tool.de', '1.0', b'x', name='Tool (de)', moniker='tool')
        self.s.add('Other.Thing', '2', b'x', name='Thing', moniker='same')
        self.s.add('Another.Thing', '2', b'x', name='Thing 2', moniker='same')
        c = W.Catalogue(self.w.base / 'cache')
        self.assertEqual([r['id'] for r in c.find('TOOL')], ['Acme.Tool'])      # not its variant
        self.assertEqual(len(c.find('same')), 2)
        self.assertEqual([r['id'] for r in c.search(['tool'])], ['Acme.Tool', 'Acme.Tool.de'])
        self.assertEqual(c.search(['%']), [])
        self.assertEqual(c.by_product_code('Tool_is1')['id'], 'Acme.Tool')

    def test_security_a_changed_file_is_refused(self):
        """Every step names the hash of the next: a manifest or installer that was changed on the way is not used"""
        c = W.Catalogue(self.w.base / 'cache')
        row, d = c.get('Acme.Tool'), self.w.root / 'd'
        d.mkdir()
        x = W.choose(c.manifest(row))
        self.assertEqual(W.download(x, d).read_bytes(), installer('1.0'))
        for f in d.iterdir():
            f.unlink()
        self.s.files['/dl/Acme.Tool-1.0.bin'] = b'evil'
        with self.assertRaisesRegex(W.CatalogueError, 'SHA-256'):
            W.download(x, d)
        self.assertEqual(list(d.iterdir()), [])
        self.s.files['/manifests/Acme.Tool/1.0'] += b'x: y\n'
        with self.assertRaisesRegex(W.CatalogueError, 'checksum'):
            c.manifest(row)

    def test_an_unknown_app_is_skipped(self):
        app = self.w.app()
        self.assertEqual(T.update_app(app)[0], 'skipped')
        r = self.w.cli('update', '--all')
        self.assertEqual((r.returncode, r.stdout), (0, ''), r.stderr)

    def test_no_network_uses_the_old_copy(self):
        W.Catalogue(self.w.base / 'cache')
        with mock.patch.object(W, 'CDN', 'http://127.0.0.1:9'):
            c = W.Catalogue(self.w.base / 'cache', -1)
            self.assertIn('network error', c.stale)
            self.assertEqual(len(c.find('tool')), 1)
            with self.assertRaises(W.CatalogueError):
                W.Catalogue(self.w.base / 'other')

    def asked(self):
        n = self.s.hits.count('/source2.msix')
        self.s.hits.clear()
        return n

    def old_copy(self, hours):
        W.Catalogue(self.w.base / 'cache')
        t = time.time() - hours * 3600
        os.utime(self.w.base / 'cache/winget.db', (t, t))
        self.s.hits.clear()

    def apps(self, n=3):
        for i in range(n):
            self.w.app(f'app{i}', winget={'id': 'Acme.Tool', 'version': '1.0'})

    def test_a_failed_download_is_not_repeated_for_every_app(self):
        self.apps()
        self.old_copy(5)
        self.s.cut = True
        self.s.goes_on.set()
        r = self.w.cli('update', '--all')
        self.assertEqual(self.asked(), 1)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.count('network error: the connection ended early'), 3, r.stdout)     # and none is "up to date"
        self.assertNotIn('up to date', r.stdout)
        self.s.cut = False
        r = self.w.cli('update', '--all')
        self.assertEqual((r.returncode, r.stdout.count('up to date')), (0, 3), r.stderr)

    def test_an_unchanged_catalogue_is_not_asked_for_again(self):
        self.apps()
        self.old_copy(5)
        db = self.w.base / 'cache/winget.db'
        before, self.s.unchanged = db.stat().st_mtime, True
        for _ in range(2):
            r = self.w.cli('update', '--all')
            self.assertEqual((r.returncode, r.stdout.count('up to date')), (0, 3), r.stderr)
        self.assertEqual(self.asked(), 1)
        self.assertEqual(db.stat().st_mtime, before)      # the next question to the server is still "newer than this?"
        t = time.time() - 2 * 3600
        os.utime(db.with_name('winget.checked'), (t, t))
        self.assertEqual(self.w.cli('update', '--all').returncode, 0)
        self.assertEqual(self.asked(), 1)
        os.utime(db.with_name('winget.checked'), (time.time() + 9999,) * 2)      # a clock that was wrong
        self.assertEqual(self.w.cli('update', '--all').returncode, 0)
        self.assertEqual(self.asked(), 1)

    def test_search_does_not_wait_long_for_a_newer_copy(self):
        for how in ('no answer', 'slow'):
            with self.subTest(how):
                self.old_copy(5)
                self.s.answers.clear() if how == 'no answer' else None
                self.s.cut = how == 'slow'
                start = time.monotonic()
                r = self.w.cli('search', 'tool')
                self.assertLess(time.monotonic() - start, 8)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn('Acme.Tool', r.stdout)
                self.assertIn('is 5 hours old', r.stderr)
                self.assertIn('Acme.Tool', self.w.cli('search', 'tool').stdout)      # the next one does not try at all
                self.assertEqual(self.asked(), 1)
                (self.w.base / 'cache/winget.slow').unlink()
                self.s.answers.set()
                self.s.cut = False
                r = self.w.cli('search', 'tool')
                self.assertEqual((r.stderr, self.asked()), ('', 1))

    def test_a_slow_download_that_goes_on_is_waited_for(self):
        self.old_copy(5)
        self.s.pause = .25      # for each tenth of the file
        c = W.Catalogue(self.w.base / 'cache', wait=1)
        self.assertEqual((c.stale, c.age), (None, 0))
        self.old_copy(5)
        self.assertIn('takes more than 1 second', W.Catalogue(self.w.base / 'cache', wait=1, enough=86400).stale)
        W.FAILED.clear()
        self.s.answers.clear()
        start = time.monotonic()
        self.assertIn('network error', W.Catalogue(self.w.base / 'cache', wait=1).stale)
        self.assertLess(time.monotonic() - start, 1.4)

    @needs_bwrap
    @needs_x
    def test_install_and_update(self):
        r = self.w.cli('install', 'tool', input='')
        self.assertIn('Acme.Tool', r.stdout)            # a short name is not enough when nobody can confirm it
        self.assertNotEqual(r.returncode, 0)
        app = self.install('tool', '--yes')
        self.assertEqual(app.conf['winget'], {'id': 'Acme.Tool', 'version': '1.0', 'kind': 'nullsoft', 'scope': '', 'arch': 'x64',
                                              'key': 'tool_is1', 'shown': '1.0',
                                              'sha256': hashlib.sha256(installer('1.0')).hexdigest()})
        self.assertEqual([e['exe'] for e in app.conf['entries'].values()], ['C:\\Program Files\\Tool\\Tool.exe'])
        self.assertEqual(self.log(app), '1.0: /S\n')
        self.assertEqual(self.update(app)[0], 'current')
        self.s.add('Acme.Tool', '1.1', installer('1.1'))
        self.assertEqual(self.update(app), ('updated', '1.0 -> 1.1'))
        self.assertEqual(app.conf['winget']['sha256'], hashlib.sha256(installer('1.1')).hexdigest())
        self.assertEqual(self.log(app), '1.0: /S\n1.1: /S\n')
        self.assertEqual(list(app.updates.iterdir()), [])
        self.assertEqual(self.update(app)[0], 'current')

    @needs_bwrap
    @needs_x
    def test_a_failed_update_keeps_the_old_version(self):
        app = self.install('Acme.Tool')
        self.s.add('Acme.Tool', '1.1', installer('1.0', status=5))
        status, text = self.update(app)
        self.assertEqual(status, 'failed')
        self.assertIn('error 5', text)
        self.assertEqual(app.conf['winget']['version'], '1.0')
        self.assertEqual(T.update_state(app)['fails'], 1)

    @needs_bwrap
    @needs_x
    def test_an_app_that_updated_itself(self):
        app = self.install('Acme.Tool')
        self.s.add('Acme.Tool', '1.1', installer('1.1'))
        reg = app.prefix / 'system.reg'
        reg.write_text(reg.read_text().replace('1.0', '1.2'))
        self.assertEqual(self.update(app)[0], 'current')
        self.assertNotIn('sha256', app.conf['winget'])
        self.assertEqual(self.log(app), '1.0: /S\n')

    @needs_bwrap
    @needs_x
    def test_an_open_app_is_updated_when_it_closes(self):
        app = self.install('Acme.Tool')
        (app.prefix / 'drive_c/hold.exe').write_text('x')
        app.save({**app.conf, 'entries': {'tool': {'title': 'Tool', 'exe': 'C:\\hold.exe', 'icon': None, 'schemes': []}}})
        self.s.add('Acme.Tool', '1.1', installer('1.1'))
        os.utime(self.w.base / 'cache/winget.db', (1, 1))
        run = threading.Thread(target=self.w.cli, args=('run', 'tool'))
        run.start()
        for _ in range(100):
            if (app.data / 'running').exists():
                break
            time.sleep(0.1)
        r = self.w.cli('update', 'tool')
        self.assertIn('installed when you close', r.stdout)
        self.assertEqual(app.conf['winget']['version'], '1.0')
        (app.data / 'quit').touch()
        run.join(60)
        self.assertEqual(app.conf['winget']['version'], '1.1')
        self.assertNotIn('pending', T.update_state(app))

    @needs_bwrap
    @needs_x
    def test_an_app_installed_from_a_file_gets_updates(self):
        f = self.w.root / 'ToolSetup.exe'
        f.write_bytes(installer('1.0'))
        r = self.w.cli('install', str(f), '--name', 'tool')
        self.assertIn('Acme.Tool', r.stdout, r.stderr)
        app = T.App('tool')
        self.s.add('Acme.Tool', '1.1', installer('1.1'))
        self.assertEqual(self.update(app)[0], 'updated')
        app.save({**app.conf, 'updates': False})
        self.s.add('Acme.Tool', '1.2', installer('1.2'))
        self.assertEqual(self.update(app)[0], 'skipped')

    @needs_bwrap
    @needs_x
    def test_zip_portable_and_dependency(self):
        def package(v):
            b = io.BytesIO()
            with zipfile.ZipFile(b, 'w') as z:
                z.writestr(f'zt-{v}/zt.exe', PE_GUI)
            return b.getvalue()

        def add(v):
            self.s.add('Acme.Zip', v, package(v), name='Zip Tool', kind='zip', NestedInstallerType='portable',
                       NestedInstallerFiles=[{'RelativeFilePath': f'zt-{v}\\zt.exe'}],
                       Dependencies={'PackageDependencies': [{'PackageIdentifier': 'Acme.Tool'}]})
        add('1')
        r = self.w.cli('install', 'Acme.Zip', '--name', 'tool')
        self.assertEqual(r.returncode, 0, r.stderr)
        app = T.App('tool')
        self.assertEqual(self.log(app), '1.0: /S\n')           # what it needs came first
        self.assertEqual([(e['title'], e['exe']) for e in app.conf['entries'].values()], [('Zip Tool', 'C:\\app\\zt-1\\zt.exe')])
        add('2')
        self.assertEqual(self.update(app)[0], 'updated')
        self.assertEqual([e['exe'] for e in app.conf['entries'].values()], ['C:\\app\\zt-2\\zt.exe'])
        self.assertEqual(app.conf['parts'], {'Acme.Tool': '1.0'})
        self.s.add('Acme.Tool', '1.1', installer('1.1'))        # and it gets its own updates
        self.assertEqual(self.update(app)[0], 'current')
        self.assertEqual(self.log(app), '1.0: /S\n1.1: /S\n')
        self.assertEqual(app.conf['parts'], {'Acme.Tool': '1.1'})

    @needs_bwrap
    @needs_x
    def test_webview2_comes_with_an_app_that_uses_it(self):
        self.s.add('Microsoft.EdgeWebView2Runtime', '99', installer('99', exe='msedgewebview2.exe', code='wv'), kind='exe',
                   InstallerSwitches={'Silent': '/silent /install'})
        loader = 'touch "$d/WebView2Loader.dll"'
        self.s.add('Acme.Web', '1', installer('web', exe='Web.exe', code='web_is1', extra=loader), name='Web')
        self.install('Acme.Web', '--name', 'tool')
        app = T.App('tool')
        self.assertEqual(self.log(app), 'web: /S\n99: /silent /install\n')
        self.assertEqual(app.conf['parts'], {'Microsoft.EdgeWebView2Runtime': '99'})
        self.assertEqual([e['exe'] for e in app.conf['entries'].values()], ['C:\\Program Files\\Tool\\Web.exe'])
        self.assertFalse(T.wants_webview2(app, app.conf['entries']))
        self.assertEqual(list(app.updates.iterdir()), [])

    def test_framework_packages(self):
        def package(arch, framework):
            b = io.BytesIO()
            with zipfile.ZipFile(b, 'w') as z:
                z.writestr('AppxManifest.xml', f'<Package><Identity Name="F.{arch}" ProcessorArchitecture="{arch}" Publisher="CN=x" Version="1.0.0.0"/>'
                                               f'<Properties><Framework>{framework}</Framework></Properties></Package>')
            return b.getvalue()
        f = self.w.base / 'runtime.exe'
        f.write_bytes(b'MZ' * 500 + package('arm64', 'true') + package('x64', 'true') + package('x64', 'false') + b'PK\5\6' + package('x86', 'true') + b'end')
        names = [T.find(T.manifest(p), 'Identity')[0].get('Name') for p in T.framework_packages(f, self.w.base)]
        self.assertEqual(names, ['F.x64', 'F.x86'])

    @needs_bwrap
    @needs_x
    def test_security_an_archive_cannot_name_a_file_outside(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('a.exe', PE_GUI)
        self.s.add('Acme.Zip', '1', b.getvalue(), kind='zip', NestedInstallerType='exe', NestedInstallerFiles=[{'RelativeFilePath': '..\\..\\..\\a.exe'}])
        r = self.w.cli('install', 'Acme.Zip')
        self.assertIn('does not hold the installer', r.stderr)
        self.assertEqual(list((self.w.base / 'apps').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
