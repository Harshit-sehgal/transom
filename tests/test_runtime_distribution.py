"""Offline, synthetic release. The fake gh checks every identity and tag argument."""
import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import unittest
from unittest.mock import patch

from test_transom import Base, ROOT, T
import runtime_distribution as release
import runtimes


GH = """#!/usr/bin/python3 -I
import hashlib
import os
from pathlib import Path
import shutil
import sys
root = Path(os.environ['FAKE_RELEASE'])
args = sys.argv[1:]
repo = 'Harshit-sehgal/transom'
ref = 'refs/tags/v1.2.3'
assert os.environ['GH_HOST'] == 'github.com'
assert os.environ['GH_PROMPT_DISABLED'] == '1'
with (root / 'calls').open('a') as log:
    print(*args, file=log)
if args[:2] == ['release', 'download']:
    assert args[2:6] == ['v1.2.3', '--repo', repo, '--pattern']
    assert args[7] == '--dir' and len(args) == 9
    name, folder = args[6], Path(args[8])
    assert folder.stat().st_mode & 0o777 == 0o700
    assert folder.parent == Path(os.environ['TRANSOM_HOME']) / 'runtimes'
    if name != 'SHA256SUMS':
        assert (folder / 'verified').exists()
    if name == os.environ.get('FAIL_ASSET'):
        sys.exit(1)
    shutil.copyfile(root / name, folder / name)
elif args[:2] == ['attestation', 'verify']:
    manifest = Path(args[2])
    assert manifest.name == 'SHA256SUMS'
    assert args[3:10] == ['--repo', repo, '--cert-identity',
                         'https://github.com/' + repo + '/.github/workflows/release.yml@' + ref,
                         '--source-ref', ref, '--deny-self-hosted-runners']
    if args[10:]:
        assert len(args) == 12 and args[10] == '--bundle'
        bundle = Path(args[11])
        assert bundle.parent == manifest.parent
        if bundle.read_bytes() != os.environ['SIGNED'].encode():
            sys.exit(1)
    elif os.environ.get('REQUIRE_BUNDLE'):
        sys.exit(1)
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != os.environ['SIGNED']:
        sys.exit(1)
    (manifest.parent / 'verified').touch()
else:
    sys.exit(9)
"""


@unittest.skipUnless(shutil.which('zstd'), 'requires zstd')
class InstallRuntime(Base):
    def setUp(self):
        super().setUp()
        self.dist = self.w.root / 'assets'
        self.dist.mkdir()
        self.gh = self.w.bin / 'gh'
        self.gh.write_text(GH)
        self.gh.chmod(0o700)
        self.w.env.update(FAKE_RELEASE=str(self.dist), GH_HOST='unrelated.invalid',
                          TRANSOM_REPO='another/repo', TRANSOM_DOWNLOAD_URL='http://untrusted.invalid')
        self.source = self.w.root / 'fixture'
        (self.source / 'bin').mkdir(parents=True)
        for cmd in ('wine', 'wineserver'):
            binary = self.source / 'bin' / cmd
            binary.write_text('#!/bin/sh\ntouch "$HOME/should-never-run"\n')
            binary.chmod(0o700)
        (self.source / 'bin/wineboot').symlink_to('wine')
        self.info = self.dist / 'BUILD-INFO'
        stamp = self.source / 'BUILD-INFO'
        stamp.write_text('wine_version=11.22\nglibc_min=2.31\narch=x86_64\n')
        self.build = runtimes.digest(self.source)
        stamp.write_text(stamp.read_text() + 'build_id=' + self.build + '\n')
        self.info.write_bytes(stamp.read_bytes())
        self.archive = self.dist / 'transom-runtime-1.2.3-x86_64.tar.zst'
        self.manifest = self.dist / 'SHA256SUMS'
        self.calls = self.dist / 'calls'
        self.dest = self.w.base / 'runtimes/new'
        self.pack()

    def pack(self, extra=None):
        data = io.BytesIO()
        with tarfile.open(mode='w', fileobj=data, format=tarfile.GNU_FORMAT) as tar:
            tar.add(self.source, arcname='.')
            if extra:
                tar.addfile(extra)
        self.archive.write_bytes(subprocess.check_output(['zstd', '-qc'], input=data.getvalue()))
        self.sign()

    def sign(self, text=None):
        if text is None:
            text = ''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n'
                           for p in (self.info, self.archive))
            text += '1' * 64 + '  transom-1.2.3.tar.gz\n'
        self.manifest.write_text(text)
        self.w.env['SIGNED'] = hashlib.sha256(self.manifest.read_bytes()).hexdigest()

    def install(self, name='new', version='1.2.3', error=None, *, bundle=None):
        options = ('--bundle', str(bundle)) if bundle is not None else ()
        result = self.w.cli('runtime', 'install', name, version, *options)
        self.assertFalse((self.w.home / 'should-never-run').exists())
        self.assertFalse(list(self.dest.parent.glob('.download-*')))
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(error, result.stderr)
            self.assertNotIn('Traceback', result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), 'new ' + self.build)
            self.assertEqual(runtimes.validate(self.dest), self.build)
        return result

    def test_verified_install_is_additive(self):
        app = self.w.app(runtime_selection='keep')
        old = self.w.base / 'runtimes/keep'
        old.mkdir(parents=True)
        sentinel = old / 'ownership'
        sentinel.write_text('keep')
        previous = app.conf_file.read_bytes()
        default = runtimes.digest(T.RUNTIME)
        self.install()
        self.assertEqual(previous, app.conf_file.read_bytes())
        self.assertEqual(default, runtimes.digest(T.RUNTIME))
        self.assertEqual(sentinel.read_text(), 'keep')
        self.assertEqual(os.readlink(self.dest / 'bin/wineboot'), 'wine')
        self.assertEqual((self.dest / 'BUILD-INFO').read_bytes(), self.info.read_bytes())
        self.assertEqual(len(self.calls.read_text().splitlines()), 4)
        self.install(error='already exists')
        self.assertEqual(len(self.calls.read_text().splitlines()), 4)
        self.assertEqual(runtimes.validate(self.dest), self.build)

    def test_actual_packager_with_synthetic_runtime(self):
        with patch.dict(os.environ, {'SOURCE_DATE_EPOCH': '1', 'GITHUB_REPOSITORY': release.REPO}):
            subprocess.run([ROOT / 'scripts/make-release', '1.2.3', '--runtime', self.source, '--out', self.dist],
                           check=True, capture_output=True, timeout=60)
        self.w.env['SIGNED'] = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        self.install()

    def test_wrong_tag_and_slot(self):
        for version in ('latest', 'v1.2.3', '1.2.3/..', '--help', '1.2.3\n', '1.2'):
            with self.subTest(version=version):
                self.install(version=version, error='explicit release version')
        for name in ('default', '../new', '.hidden', 'bad name'):
            with self.subTest(name=name):
                self.install(name=name, error='local runtime ID')
        self.assertFalse(self.calls.exists())

    def test_missing_pinned_rollback_pending_slots(self):
        self.w.app(runtime_selection='new', runtime_previous='prior', runtime_pending={'target': 'next'})
        for name in ('new', 'prior', 'next'):
            self.install(name=name, error='already referenced')
        self.assertFalse(self.calls.exists())

    def test_untrusted_destination(self):
        self.dest.parent.mkdir()
        self.dest.symlink_to('absent')
        self.install(error='already exists')
        self.dest.unlink()
        self.dest.parent.rmdir()
        self.dest.parent.symlink_to(self.w.root)
        self.install(error='local runtimes directory')
        self.assertFalse(self.calls.exists())

    def test_provenance_cannot_be_skipped(self):
        self.manifest.write_text(self.manifest.read_text() + '\n')
        self.install(error='provenance verification failed')
        self.assertEqual(len(self.calls.read_text().splitlines()), 2)
        self.assertFalse(self.dest.exists())
        with patch.object(release.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(ValueError, 'attestation verify'):
                release.install(self.w.base, 'new', '1.2.3', lambda: ())

    def test_install_with_cached_attestation(self):
        self.w.env['REQUIRE_BUNDLE'] = '1'
        bundle = self.w.root / 'cached attestation.jsonl'
        bundle.write_text(self.w.env['SIGNED'])
        self.install(bundle=bundle)
        calls = self.calls.read_text().splitlines()
        self.assertEqual(len(calls), 4)
        self.assertIn(' --bundle ', calls[1])
        self.assertEqual(bundle.read_text(), self.w.env['SIGNED'])

    def test_invalid_bundle_stops_without_fallback(self):
        bundle = self.w.root / 'bundle.jsonl'
        bundle.write_text('wrong manifest')
        self.install(bundle=bundle, error='provenance verification failed')
        calls = self.calls.read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn(' --bundle ', calls[1])
        self.assertFalse(self.dest.exists())

    def test_unusable_bundle_stops_before_download(self):
        bundle = self.w.root / 'bundle.jsonl'
        self.install(bundle=bundle, error='could not read attestation bundle')
        os.mkfifo(bundle)
        self.install(bundle=bundle, error='attestation bundle must be a regular file')
        bundle.unlink()
        bundle.touch()
        self.install(bundle=bundle, error='attestation bundle must be nonempty')
        with bundle.open('wb') as file:
            file.truncate(release.MAX_BUNDLE + 1)
        self.install(bundle=bundle, error='at most 4 MiB')
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.dest.exists())

    def test_partial_download_stops_and_cleans_up(self):
        for asset in (self.manifest, self.info, self.archive):
            with self.subTest(asset=asset.name):
                self.w.env['FAIL_ASSET'] = asset.name
                self.install(error='could not download')
                self.assertFalse(self.dest.exists())

    def test_tamper_checks(self):
        for asset in (self.info, self.archive):
            with self.subTest(asset=asset.name):
                original = asset.read_bytes()
                asset.write_bytes(b'tampered')
                self.install(error='checksum mismatch')
                self.assertFalse(self.dest.exists())
                asset.write_bytes(original)

    def test_malformed_manifest(self):
        text = self.manifest.read_text()
        for invalid in (text + text, text.replace('1.2.3', '1.2.4'),
                        text.replace('BUILD-INFO', '../BUILD-INFO'), text.replace('BUILD-INFO', 'other'),
                        text.replace('transom-1.2.3.tar.gz', 'transom-1.2.4.tar.gz')):
            with self.subTest(invalid=invalid):
                self.sign(invalid)
                self.install(error='SHA256SUMS')
                self.assertFalse(self.dest.exists())

    def test_build_info_contract(self):
        clean = self.info.read_text()
        for meta, reason in ((clean.replace('2.31', '99.99'), 'needs glibc'),
                             (clean.replace('x86_64', 'arm64'), 'architecture'),
                             (clean + 'arch=x86_64\n', 'duplicate'),
                             (clean + 'test_only=true\n', 'release runtime'),
                             (clean.replace('build_id=', 'old='), 'content stamp'),
                             (clean.replace('11.22', '11.23'), 'differs from the signed release')):
            with self.subTest(reason=reason):
                self.info.write_text(meta)
                self.sign()
                self.install(error=reason)
                self.assertFalse(self.dest.exists())

    def test_torn_archive(self):
        self.archive.write_bytes(self.archive.read_bytes()[:10])
        self.sign()
        self.install(error='runtime archive')
        self.assertFalse(self.dest.exists())

    def test_unstamped_payload_and_mode(self):
        wine = self.source / 'bin/wine'
        wine.chmod(0o600)
        self.pack()
        self.install(error='missing executable')
        wine.chmod(0o700)
        wine.write_text('another build')
        self.pack()
        self.install(error='contents differ')
        self.assertFalse(self.dest.exists())

    def test_invalid_archive_members(self):
        link = tarfile.TarInfo('bin/escape')
        link.type = tarfile.SYMTYPE
        link.linkname = '../../BUILD-INFO'
        device = tarfile.TarInfo('blocking')
        device.type = tarfile.FIFOTYPE
        for extra, reason in [(tarfile.TarInfo('../escape'), 'runtime path'),
                              (tarfile.TarInfo('/root.txt'), 'runtime path'),
                              (tarfile.TarInfo('./bin/wine'), 'duplicate'),
                              (link, 'runtime link'), (device, 'runtime member')]:
            with self.subTest(reason=reason):
                self.pack(extra)
                self.install(error=reason)
                self.assertFalse(self.dest.exists())

    def test_race_during_publication_never_replaces_directory(self):
        class Concurrent:
            def renameat2(_, *args):
                self.dest.mkdir()
                inode.append(self.dest.stat().st_ino)
                return rename(*args)
        inode = []
        rename = release.ctypes.CDLL(None, use_errno=True).renameat2
        with patch.dict(os.environ, self.w.env, clear=True), patch.object(release.ctypes, 'CDLL', return_value=Concurrent()):
            with self.assertRaisesRegex(ValueError, 'already exists'):
                release.install(self.w.base, 'new', '1.2.3', lambda: ())
        self.assertEqual([self.dest.stat().st_ino], inode)
        self.assertEqual(list(self.dest.iterdir()), [])
