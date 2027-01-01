"""Local installer review and opt-in desktop registration for the GTK manager."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

import app_profiles


TYPES = ('.exe', '.msi', '.zip', '.msix', '.appx', '.msixbundle', '.appxbundle')
MIME = ('application/vnd.microsoft.portable-executable;application/x-dosexec;application/x-msi;'
        'application/msix;application/msixbundle;application/appx;application/appxbundle;application/zip;')


@dataclass(frozen=True)
class Review:
    path: Path
    digest: str
    size: int
    architecture: str
    profile: str

    def details(self):
        amount = f'{self.size / (1 << 20):.1f} MiB' if self.size >= 1 << 20 else f'{self.size:,} bytes'
        kind = self.path.suffix[1:].upper()
        return (f'{kind} · {self.architecture} · {amount}\n'
                f'{self.profile or "No exact reviewed package match."}\n'
                f'SHA-256 · {self.digest}\n'
                'Publisher signature not verified. Install only software you trust.\n\n'
                'Setup and the app can access Downloads, the network, display and sound. '
                'Camera and microphone start off. Allow at least 2 GiB for the Windows '
                'environment and space for a temporary copy of this file.')


@contextmanager
def _source(path):
    # An Open With invocation does not imply consent to run anything. Reject links,
    # FIFOs, devices and directories before reading any package data.
    if not path.is_absolute() or not str(path).isprintable() or path.suffix.lower() not in TYPES:
        raise RuntimeError('Choose a local Windows package with a printable path.')
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise RuntimeError('Select the original, regular installer file.')
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise RuntimeError('Select a regular installer file.')
            yield f
    except OSError as exc:
        raise RuntimeError(f'Could not read the installer. {exc.strerror}') from exc


def inspect(path):
    """Run in the manager worker. No Wine, installer execution or network requests."""
    path = Path(path)
    kind = path.suffix.lower()
    arch = 'Architecture unknown'
    with _source(path) as f:
        size = os.fstat(f.fileno()).st_size
        header = f.read(64)
        if kind == '.exe':
            if len(header) != 64 or not header.startswith(b'MZ'):
                raise RuntimeError('This file is missing a Windows executable header.')
            f.seek(int.from_bytes(header[60:64], 'little'))
            pe = f.read(6)
            if len(pe) != 6 or not pe.startswith(b'PE\0\0'):
                raise RuntimeError('This file is missing a Windows PE header.')
            arch = {0x14c: 'x86', 0x8664: 'x86-64', 0xaa64: 'ARM64', 0x1c4: 'ARM'}.get(
                int.from_bytes(pe[4:], 'little'), arch)
        elif kind == '.msi':
            if not header.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
                raise RuntimeError('This file is missing a Windows Installer header.')
        elif not zipfile.is_zipfile(f):
            raise RuntimeError('This package is incomplete or damaged.')
        f.seek(0)
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    match = app_profiles.reviewed_digest(digest)
    profile = f'Reviewed package · {match["id"]} {match["version"]}' if match else ''
    return Review(path, digest, size, arch, profile)


@contextmanager
def staged(review):
    """Install the reviewed bytes. Never reopen the original path in the CLI after confirmation."""
    try:
        with tempfile.TemporaryDirectory(prefix='transom-install-') as folder:
            target = Path(folder) / review.path.name
            if shutil.disk_usage(folder).free < review.size:
                raise RuntimeError('Insufficient temporary space for the installer copy.')
            digest = hashlib.sha256()
            with _source(review.path) as src, target.open('xb') as out:
                remaining = review.size
                while block := src.read(min(remaining + 1, 1 << 20)):
                    remaining -= len(block)
                    if remaining < 0:
                        break
                    out.write(block)
                    digest.update(block)
                if remaining or digest.hexdigest() != review.digest:
                    raise RuntimeError('Installer changed. Select it again to review the new file.')
            yield str(target)
    except OSError as exc:
        raise RuntimeError(f'Could not prepare installer. {exc.strerror}') from exc


def handler(tool, enable=None):
    """Only modify this installation's exact entry. Leave mimeapps.list untouched."""
    menu = Path(os.getenv('TRANSOM_MENU') or Path.home() / '.local/share/applications')
    entry = menu / 'org.transom.Installer.desktop'
    if not tool.is_absolute() or not str(tool).isprintable():
        raise RuntimeError('Invalid manager path.')
    command = re.sub(r'(["`$\\])', r'\\\1', str(tool)).replace('%', '%%').replace('\\', '\\\\')
    content = ('[Desktop Entry]\nType=Application\nName=Install with Transom\n'
               f'Exec="{command}" --open-installer %f\nIcon=system-software-install\n'
               f'Terminal=false\nNoDisplay=true\nMimeType={MIME}\n').encode()
    try:
        existing = os.path.lexists(entry)
        if existing and (entry.is_symlink() or not entry.is_file() or entry.stat().st_size != len(content)
                         or entry.read_bytes() != content):
            raise RuntimeError('The installer entry was edited or belongs to another installation.')
        if enable is None or enable == existing:
            return existing
        if enable:
            menu.mkdir(parents=True, exist_ok=True)
            with entry.open('xb') as f:
                f.write(content)
        else:
            entry.unlink()
        if shutil.which('update-desktop-database'):
            subprocess.run(['update-desktop-database', str(menu)], capture_output=True, timeout=10)
        return enable
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f'Could not refresh file manager integration. {exc}') from exc
