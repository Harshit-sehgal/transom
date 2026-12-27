"""Fetch an explicitly requested official runtime into a new local slot.

Use the same signed manifest, tag identity and GitHub-hosted runner policy as
install.sh --verify. This command never runs or selects the downloaded code.
"""
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile

import runtimes

REPO = 'Harshit-sehgal/transom'
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z]+(?:[.+-][0-9A-Za-z]+)*)?')
MAX_BUNDLE = 4 << 20
MAX_ARCHIVE = 2 << 30
MAX_RUNTIME = 8 << 30


def _gh(args, failure):
    env = dict(os.environ, GH_HOST='github.com', GH_PROMPT_DISABLED='1')
    try:
        subprocess.run(['gh', *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       check=True, timeout=900)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
        raise ValueError(failure) from error


def _download(folder, tag, name, limit, digest=None):
    _gh(['release', 'download', tag, '--repo', REPO, '--pattern', name, '--dir', folder],
        f'could not download {name} from {REPO} {tag}. Check gh authentication and the release tag.')
    path = folder / name
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f'invalid release asset: {name}')
    if digest is not None:
        with path.open('rb') as asset:
            if hashlib.file_digest(asset, 'sha256').hexdigest() != digest:
                raise ValueError(f'checksum mismatch: {name}')
    return path


def _copy_bundle(bundle, folder):
    # Open nonblocking so an accidental FIFO cannot stall the install.
    try:
        with os.fdopen(os.open(bundle, os.O_RDONLY | os.O_NONBLOCK), 'rb') as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError('attestation bundle must be a regular file')
            data = source.read(MAX_BUNDLE + 1)
    except OSError as error:
        raise ValueError(f'could not read attestation bundle: {error.strerror}') from error
    if not 0 < len(data) <= MAX_BUNDLE:
        raise ValueError('attestation bundle must be nonempty and at most 4 MiB')
    path = folder / 'SHA256SUMS.jsonl'
    path.write_bytes(data)
    return path


def _manifest(folder, version, runtime, bundle):
    tag = 'v' + version
    ref = 'refs/tags/' + tag
    manifest = _download(folder, tag, 'SHA256SUMS', 1 << 20)
    bundle_args = ['--bundle', bundle] if bundle is not None else []
    _gh(['attestation', 'verify', manifest, '--repo', REPO,
         '--cert-identity', f'https://github.com/{REPO}/.github/workflows/release.yml@{ref}',
         '--source-ref', ref, '--deny-self-hosted-runners', *bundle_args],
        f'GitHub provenance verification failed for {REPO} {ref}')
    checksums = {}
    for line in manifest.read_text(encoding='utf-8').splitlines():
        item = re.fullmatch(r'([0-9a-f]{64}) [ *]([^/\\\s]+)', line)
        if not item or item[2] in checksums:
            raise ValueError('invalid or duplicate entry in SHA256SUMS')
        checksums[item[2]] = item[1]
    launchers = [name for name in checksums if re.fullmatch(r'transom-[0-9][0-9A-Za-z.+-]*\.tar\.gz', name)]
    archives = [name for name in checksums if name.startswith('transom-runtime-')]
    if launchers != [f'transom-{version}.tar.gz'] or archives != [runtime] or 'BUILD-INFO' not in checksums:
        raise ValueError('missing or mismatched release assets in SHA256SUMS')
    return checksums


def _info(path):
    fields = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        key, sep, value = line.partition('=')
        if not sep or not key or not value or key in fields:
            raise ValueError('invalid or duplicate field in BUILD-INFO')
        fields[key] = value
    if ('test_only' in fields or not re.fullmatch('[0-9a-f]{64}', fields.get('build_id', ''))
            or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,2}', fields.get('glibc_min', ''))):
        raise ValueError('expected a release runtime with a content stamp and glibc version')
    if fields.get('arch') != 'x86_64' or os.uname().machine != fields['arch']:
        raise ValueError('incompatible runtime architecture')
    host = os.confstr('CS_GNU_LIBC_VERSION')
    if not host or tuple(map(int, host.split()[-1].split('.'))) < tuple(map(int, fields['glibc_min'].split('.'))):
        raise ValueError('this runtime needs glibc ' + fields['glibc_min'])


def _unpack(stream, stage):
    # scripts/make-release emits entries under ./, including relative Wine links.
    # Defer all links until extraction completes so member paths never follow one.
    links = []
    seen = set()
    size = 0
    with tarfile.open(fileobj=stream, mode='r|') as archive:
        for member in archive:
            rel = Path(member.name)
            size += member.size
            if len(seen) >= 100000 or member.size < 0 or size > MAX_RUNTIME:
                raise ValueError('runtime exceeds extraction limits')
            if rel.is_absolute() or '..' in rel.parts or rel in seen or not member.name:
                raise ValueError('invalid or duplicate runtime path')
            seen.add(rel)
            if rel == Path('.') and member.isdir():
                continue
            dest = stage / rel
            if not rel.parts or not dest.parent.is_dir():
                raise ValueError('missing directory in runtime')
            if member.isdir():
                dest.mkdir(mode=0o700)
            elif member.isreg() and not member.issparse():
                with archive.extractfile(member) as source, dest.open('xb') as target:
                    shutil.copyfileobj(source, target, 1 << 20)
                dest.chmod(0o600 | (member.mode & 0o100))
                os.utime(dest, (member.mtime, member.mtime))
            elif member.issym() and member.linkname and not os.path.isabs(member.linkname):
                target = Path(os.path.normpath(dest.parent / member.linkname))
                if not target.is_relative_to(stage):
                    raise ValueError('runtime link points outside the package')
                links.append((dest, member.linkname))
            else:
                raise ValueError('unsupported runtime member')
    for dest, target in links:
        dest.symlink_to(target)
    for dest, _ in links:
        try:
            if not dest.resolve(strict=True).is_relative_to(stage.resolve()):
                raise ValueError('runtime link points outside the package')
        except (OSError, RuntimeError):
            raise ValueError('broken runtime link') from None


def _extract(archive, stage):
    with subprocess.Popen(['zstd', '-qdc', '--long=27', '--', archive], stdout=subprocess.PIPE) as proc:
        try:
            _unpack(proc.stdout, stage)
            while proc.stdout.read(1 << 20):
                pass  # Require zstd to verify the entire stream before publication.
            if proc.wait():
                raise ValueError('invalid compressed runtime archive')
        except (tarfile.TarError, OverflowError, EOFError) as error:
            raise ValueError('invalid runtime archive') from error
        finally:
            if proc.poll() is None:
                proc.kill()


def _available(dest, apps):
    if dest.parent.is_symlink():
        raise ValueError('expected a local runtimes directory')
    if dest.exists() or dest.is_symlink():
        raise ValueError(f'runtime {dest.name} already exists')
    if apps_using := runtimes.users(apps()).get(dest.name):
        raise ValueError('runtime ID already referenced by ' + ', '.join(apps_using))


def install(base, name, version, apps, *, bundle=None):
    """Caller owns the base lock used by runtime add, use, remove and rollback."""
    dest = runtimes.local(base, name)
    if len(version) > 96 or not VERSION.fullmatch(version):
        raise ValueError('give an explicit release version X.Y.Z without the v prefix')
    _available(dest, apps)
    if not shutil.which('gh') or not shutil.which('zstd'):
        raise ValueError('runtime install requires zstd and a current GitHub CLI with gh attestation verify')
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.download-') as work:
        folder = Path(work)
        archive = f'transom-runtime-{version}-x86_64.tar.zst'
        cached = _copy_bundle(bundle, folder) if bundle is not None else None
        hashes = _manifest(folder, version, archive, cached)
        info = _download(folder, 'v' + version, 'BUILD-INFO', 64 << 10, hashes['BUILD-INFO'])
        _info(info)
        payload = _download(folder, 'v' + version, archive, MAX_ARCHIVE, hashes[archive])
        stage = folder / 'runtime'
        stage.mkdir(mode=0o700)
        _extract(payload, stage)
        stamp = stage / 'BUILD-INFO'
        if (stamp.is_symlink() or not stamp.is_file() or stamp.stat().st_size != info.stat().st_size
                or stamp.read_bytes() != info.read_bytes()):
            raise ValueError('runtime BUILD-INFO differs from the signed release')
        build = runtimes.validate(stage)
        _available(dest, apps)
        # Match backup restoration's Linux RENAME_NOREPLACE. Even an empty
        # destination concurrently created after the last check is protected.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.renameat2(-100, os.fsencode(stage), -100, os.fsencode(dest), 1):
            code = ctypes.get_errno()
            if code == errno.EEXIST:
                raise ValueError(f'runtime {name} already exists')
            raise OSError(code, os.strerror(code))
    return build
