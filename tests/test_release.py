"""Offline installer contract. A fixture stands in for gh, never a live signing key."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

INSTALL = Path(__file__).resolve().parents[1] / 'install.sh'


@unittest.skipUnless(shutil.which('zstd'), 'install.sh requires zstd')
class ReleaseTest(unittest.TestCase):
    def setUp(self):
        wd = tempfile.TemporaryDirectory()
        self.addCleanup(wd.cleanup)
        root = Path(wd.name)
        self.base = root / 'base'
        self.dist = root / 'dist'
        self.dist.mkdir()
        self.env = dict(HOME=str(root), PATH=f"{root}:{os.environ['PATH']}",
                        TRANSOM_HOME=str(self.base), TRANSOM_BIN=str(root / 'bin'),
                        TRANSOM_REPO='owner/transom')
        for program in ('bwrap', 'xdg-dbus-proxy', 'cabextract'):
            (root / program).symlink_to('/bin/true')
        gh = root / 'gh'
        gh.write_text("""#!/bin/sh
set -eu
test "$GH_HOST" = github.com
test "$1 $2" = "attestation verify"
test "$(basename "$3")" = SHA256SUMS
test "$(sha256sum < "$3" | cut -d' ' -f1)" = "$SIGNED"
shift 3
test "$*" = "--repo owner/transom --cert-identity https://github.com/owner/transom/.github/workflows/release.yml@refs/tags/v1.2.3 --source-ref refs/tags/v1.2.3 --deny-self-hosted-runners"
touch "$HOME/verified"
""")
        gh.chmod(0o755)
        (root / 'lib').mkdir()
        (root / 'rt/bin').mkdir(parents=True)
        for program in ('lib/transom', 'rt/bin/wine'):
            (root / program).write_text('#!/bin/sh\nexit 0\n')
            (root / program).chmod(0o755)
        self.launcher = self.dist / 'transom-1.2.3.tar.gz'
        self.runtime = self.dist / 'transom-runtime-1.2.3-x86_64.tar.zst'
        subprocess.run(['tar', '-czf', self.launcher, 'lib'], cwd=root, check=True)
        subprocess.run(['tar', '--zstd', '-cf', self.runtime, '-C', 'rt', '.'], cwd=root, check=True)
        (self.dist / 'BUILD-INFO').write_text('glibc_min=2.1\n')
        self.manifest = self.dist / 'SHA256SUMS'
        self.fixture(''.join(f'{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n'
                             for f in self.dist.iterdir()))

    def fixture(self, text):
        self.manifest.write_text(text)
        self.env['SIGNED'] = hashlib.sha256(self.manifest.read_bytes()).hexdigest()

    def install(self, *args, error=None):
        result = subprocess.run(['bash', INSTALL, '--local', self.dist, *args], env=self.env,
                                capture_output=True, text=True, timeout=90)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertFalse(self.base.exists())
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.base / 'lib/VERSION').read_text().strip(), '1.2.3')

    def test_verified_install(self):
        self.install('--verify', '--version', '1.2.3')
        self.assertTrue((self.base.parent / 'verified').exists())

    def test_default_local_install_needs_no_gh(self):
        (self.base.parent / 'gh').unlink()
        self.install()
        self.assertFalse((self.base.parent / 'verified').exists())

    def test_require_version_and_identity(self):
        self.install('--verify', error='requires --version')
        self.install('--verify', '--version', '1.0', error='provenance verification failed')
        self.env['TRANSOM_REPO'] = 'someone/else'
        self.install('--verify', '--version', '1.2.3', error='provenance verification failed')

    def test_tampered_manifest_or_asset(self):
        signed = self.manifest.read_bytes()
        self.manifest.write_bytes(signed + b'\n')
        self.install('--verify', '--version', '1.2.3', error='provenance verification failed')
        self.manifest.write_bytes(signed)
        for asset in (self.launcher, self.runtime, self.dist / 'BUILD-INFO'):
            original = asset.read_bytes()
            asset.write_bytes(b'changed')
            self.install('--verify', '--version', '1.2.3', error='checksum mismatch')
            asset.write_bytes(original)

    def test_invalid_even_if_attested(self):
        manifest = self.manifest.read_text()
        for text in (manifest + manifest, manifest.replace('runtime-1.2', 'runtime-0.2'),
                     manifest.replace('transom-1.2', 'transom-0.2'),
                     manifest.replace('BUILD-INFO', '../BUILD-INFO')):
            self.fixture(text)
            self.install('--verify', '--version', '1.2.3', error='invalid release manifest')

    def test_preserve_unrelated_command(self):
        command = self.base.parent / 'bin/transom'
        command.parent.mkdir()
        command.write_text('other program')
        self.install(error='belongs to another installation')
        self.assertEqual(command.read_text(), 'other program')
        command.unlink()
        command.symlink_to('missing')
        self.install(error='belongs to another installation')
        self.assertEqual(os.readlink(command), 'missing')

    def test_rollback_keeps_pair_when_launcher_is_blocked(self):
        for name in ('runtime', 'runtime.prev', 'lib', 'lib.prev', 'lib.tmp'):
            folder = self.base / name
            folder.mkdir(parents=True)
            (folder / 'marker').write_text(name)

        def rollback():
            return subprocess.run(['bash', INSTALL, '--rollback'], env=self.env, capture_output=True, text=True)

        self.assertIn('blocked by existing lib.tmp', rollback().stderr)
        for folder in self.base.iterdir():
            self.assertEqual((folder / 'marker').read_text(), folder.name)
        shutil.rmtree(self.base / 'lib.tmp')
        self.assertEqual(rollback().returncode, 0)
        for name in ('runtime', 'lib'):
            self.assertEqual((self.base / name / 'marker').read_text(), name + '.prev')
            self.assertEqual((self.base / (name + '.prev') / 'marker').read_text(), name)

    def test_active_runtime_and_launcher_block_removal(self):
        base = self.base.parent / 'path with spaces'
        self.env['TRANSOM_HOME'] = str(base)
        exe = base / 'runtimes/test/bin/wine'
        exe.parent.mkdir(parents=True)
        shutil.copy('/bin/sleep', exe)
        for args in ([exe, '60'], ['python3', '-c', 'import time; time.sleep(60)', base / 'lib/transom']):
            with subprocess.Popen(args) as process:
                try:
                    result = subprocess.run(['bash', INSTALL, '--uninstall'], env=self.env,
                                            capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f'still running (process {process.pid})', result.stderr)
                finally:
                    process.terminate()

    def test_manager_menu_ownership(self):
        root = self.base.parent
        manager = root / 'lib/tools/transom-manager'
        manager.parent.mkdir()
        manager.write_text('#!/bin/sh\nexit 0\n')
        manager.chmod(0o755)
        subprocess.run(['tar', '-czf', self.launcher, 'lib'], cwd=root, check=True)
        self.fixture(''.join(f'{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n'
                             for f in self.dist.iterdir() if f != self.manifest))
        menu = root / 'menu/org.transom.Manager.desktop'
        self.env['TRANSOM_MENU'] = str(menu.parent)
        self.install('--manager')
        self.assertIn(f'Exec="{self.base}/lib/tools/transom-manager"', menu.read_text())
        handler = menu.with_name('org.transom.Installer.desktop')
        self.assertFalse(handler.exists())
        subprocess.run([sys.executable, '-I', '-c',
                        'import sys; sys.path.insert(0, sys.argv[1]); import installer; '
                        'installer.handler(installer.Path(sys.argv[2]), True)',
                        INSTALL.parent / 'lib', self.base / 'lib/tools/transom-manager'], env=self.env, check=True)
        self.assertIn('--open-installer %f', handler.read_text())
        subprocess.run(['bash', INSTALL, '--uninstall'], env=self.env, check=True, capture_output=True)
        self.assertFalse(menu.exists())
        self.assertFalse(handler.exists())
        menu.write_text('owned by another app')
        handler.write_text('edited by user')
        self.install('--manager')
        subprocess.run(['bash', INSTALL, '--uninstall'], env=self.env, check=True, capture_output=True)
        self.assertEqual(menu.read_text(), 'owned by another app')
        self.assertEqual(handler.read_text(), 'edited by user')

    def test_the_background_work_does_not_block_an_installation(self):
        """_prepare that has only just started does not hear "_prepare stop" yet: the installation waits for its end"""
        launcher = self.base / 'lib/transom'
        launcher.parent.mkdir(parents=True)
        launcher.write_text('#!/bin/sh\necho "$*" >> "$TRANSOM_HOME/calls"\n[ "$*" != _prepare ] || sleep 2\n')
        launcher.chmod(0o755)
        with subprocess.Popen([launcher, '_prepare'], env=self.env) as work:
            self.install()
            self.assertIsNotNone(work.poll())
        self.assertIn('_prepare stop\n', (self.base / 'calls').read_text())

    def test_rollback_stops_background_work_and_restarts_it(self):
        for name in ('runtime/bin', 'runtime.prev/bin', 'lib', 'lib.prev'):
            (self.base / name).mkdir(parents=True)
        shutil.copy('/bin/sleep', self.base / 'runtime/bin/wine')
        shutil.copy('/bin/sleep', self.base / 'runtime.prev/bin/wine')
        current = self.base / 'lib/transom'
        current.write_text('#!/bin/sh\necho "cur:$*" >> "$TRANSOM_HOME/calls"\n'
                           'if [ "$*" = _prepare ]; then "$TRANSOM_HOME/runtime/bin/wine" 1 & wait; fi\n')
        current.chmod(0o755)
        previous = self.base / 'lib.prev/transom'
        previous.write_text('#!/bin/sh\necho "prev:$*" >> "$TRANSOM_HOME/calls"\n')
        previous.chmod(0o755)
        with subprocess.Popen([current, '_prepare'], env=self.env) as work:
            result = subprocess.run(['bash', INSTALL, '--rollback'], env=self.env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIsNotNone(work.poll())
        calls = self.base / 'calls'
        deadline = time.monotonic() + 5
        while 'prev:_prepare\n' not in calls.read_text() and time.monotonic() < deadline:
            time.sleep(0.05)
        log = calls.read_text()
        self.assertIn('cur:_prepare stop\n', log)
        self.assertIn('prev:_prepare\n', log)
