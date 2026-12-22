"""Omaha (Chromium updater) client: ask the vendor server for the newest
version, download the CRX3 package, verify it, hand back the installer.
Standard library plus the `openssl` command line tool."""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid
import zlib
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

MAX_REPLY = 1 << 20          # server reply cap
MAX_SIZE = 2 << 30           # package / installer cap (2 GB)
MAX_HEADER = 256 << 10       # CRX3 header cap (as Chromium)
MAX_PROOFS = 8
MARGIN = 64 << 20            # free space kept on top of what we write
CHUNK = 1 << 20
ARGS_RE = re.compile(r"--[a-z0-9-]+(=[A-Za-z0-9._-]+)?")
RUN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SHA_RE = re.compile(r"[0-9a-f]{64}")
PART = "package.crx3.part"


class UpdateError(Exception):
    pass


class _Interrupted(UpdateError):
    """Transfer ended early; the partial file is kept for resuming."""


@dataclass
class Update:
    version: str
    urls: list
    sha256: str
    size: int
    run: str
    arguments: str


def version_key(v):
    """'1.2.3.4' -> (1, 2, 3, 4); anything not dotted digits is an error."""
    if not isinstance(v, str) or not re.fullmatch(r"\d{1,9}(\.\d{1,9}){0,5}", v):
        raise UpdateError(f"bad version {v!r}")
    return tuple(int(p) for p in v.split("."))


# ---------- network ----------

def _host_ok(url, hosts):
    """True for a plain https URL (no userinfo, port 443) on one of hosts."""
    try:
        u = urlsplit(url)
        return (u.scheme == "https" and u.hostname in hosts
                and u.username is None and u.port in (None, 443))
    except ValueError:
        return False


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _host_ok(newurl, self.hosts):
            raise UpdateError(f"redirect to refused address {newurl!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_opener(hosts):
    op = urllib.request.build_opener(_Redirects(hosts))
    return lambda req, timeout: op.open(req, timeout=timeout)


def _open(req, hosts, timeout, opener):
    """Open req; https + allowed host before and after redirects."""
    if not _host_ok(req.full_url, hosts):
        raise UpdateError(f"refused address {req.full_url!r}")
    try:
        resp = (opener or _default_opener(hosts))(req, timeout)
    except UpdateError:
        raise
    except (OSError, ValueError, urllib.error.URLError) as e:
        raise _Interrupted(f"network error: {e}") from e
    if not _host_ok(resp.geturl(), hosts):
        resp.close()
        raise UpdateError(f"answered from refused address {resp.geturl()!r}")
    return resp


# ---------- check ----------

def _rid():
    return "{%s}" % uuid.uuid4()


def _request_body(appid, version):
    return json.dumps({"request": {
        "@os": "win", "@updater": "updater", "acceptformat": "download,crx3",
        "apps": [{"appid": appid, "enabled": True, "version": version,
                  "updatecheck": {}}],
        "arch": "x64", "dedup": "cr", "ismachine": False, "nacl_arch": "x86-64",
        "os": {"arch": "x86_64", "platform": "Windows", "version": "10.0.22631.0"},
        "prodversion": "159.0.0.0", "protocol": "4.0",
        "requestid": _rid(), "sessionid": _rid(), "updaterversion": "159.0.0.0",
    }}).encode()


def _validate(u, recipe):
    """Refuse anything a hostile server or caller could smuggle in."""
    hosts = recipe.get("hosts") or []
    version_key(u.version)
    if not u.urls or not all(isinstance(x, str) and _host_ok(x, hosts) for x in u.urls):
        raise UpdateError("download url is not https on an allowed host")
    if not isinstance(u.sha256, str) or not SHA_RE.fullmatch(u.sha256):
        raise UpdateError("bad sha256")
    if not isinstance(u.size, int) or isinstance(u.size, bool) or not 0 < u.size <= MAX_SIZE:
        raise UpdateError(f"bad size {u.size!r}")
    if not isinstance(u.run, str) or not RUN_RE.fullmatch(u.run) or u.run.endswith("."):
        raise UpdateError(f"bad file name {u.run!r}")
    if not isinstance(u.arguments, str) or (u.arguments and not ARGS_RE.fullmatch(u.arguments)):
        raise UpdateError(f"bad arguments {u.arguments!r}")


def check(recipe, version, timeout=20, *, opener=None):
    """Newest Update for recipe, or None when version is current/newer."""
    om = recipe["omaha"]
    host = urlsplit(om["url"]).hostname
    req = urllib.request.Request(
        om["url"], _request_body(om["appid"], version), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "transom-omaha/1"})
    resp = _open(req, [host], timeout, opener)
    try:
        raw = resp.read(MAX_REPLY + 1)
    except OSError as e:
        raise UpdateError(f"network error: {e}") from e
    finally:
        resp.close()
    if len(raw) > MAX_REPLY:
        raise UpdateError("server reply too large")
    try:
        text = raw.decode("utf-8")
        if text.startswith(")]}'"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
        app = json.loads(text)["response"]["apps"][0]
        if app.get("appid") != om["appid"]:
            raise UpdateError("reply is for another app")
        uc = app["updatecheck"]
        if uc["status"] == "noupdate":
            return None
        if uc["status"] != "ok":
            raise UpdateError(f"server status {uc['status']!r}")
        nv = uc["nextversion"]
        ops = uc["pipelines"][0]["operations"]
        dl = next(o for o in ops if o["type"] == "download")
        cx = next(o for o in ops if o["type"] == "crx3")
        if cx["in"]["sha256"] != dl["out"]["sha256"]:
            raise UpdateError("pipeline hashes disagree")
        u = Update(nv, [x["url"] for x in dl["urls"]], dl["out"]["sha256"],
                   dl["size"], cx["path"], cx.get("arguments", ""))
    except UpdateError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, StopIteration, AttributeError, RecursionError) as e:
        raise UpdateError(f"unreadable server reply: {e!r}") from e
    if version_key(nv) <= version_key(version):
        return None
    _validate(u, recipe)
    return u


# ---------- CRX3 ----------

def _varint(b, i):
    x = s = 0
    while True:
        if i >= len(b) or s > 63:
            raise UpdateError("bad crx header")
        c = b[i]
        i += 1
        x |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return x, i


def _fields(b):
    """Protobuf message -> [(field, value)]; value is int or bytes."""
    i, out = 0, []
    while i < len(b):
        k, i = _varint(b, i)
        f, t = k >> 3, k & 7
        if t == 0:
            v, i = _varint(b, i)
        elif t == 2:
            n, i = _varint(b, i)
            if n > len(b) - i:
                raise UpdateError("bad crx header")
            v, i = b[i:i + n], i + n
        elif t in (1, 5):
            n = 8 if t == 1 else 4
            if n > len(b) - i:
                raise UpdateError("bad crx header")
            v, i = b[i:i + n], i + n
        else:
            raise UpdateError("bad crx header")
        out.append((f, v))
        if len(out) > 64:
            raise UpdateError("bad crx header")
    return out


def _parse_crx3(path):
    """-> (zip_offset, signed_header_data, [(key_der, sig)])."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if len(head) < 12 or head[:4] != b"Cr24":
                raise UpdateError("not a CRX3 file")
            ver, n = struct.unpack("<II", head[4:])
            if ver != 3:
                raise UpdateError(f"unsupported crx version {ver}")
            if not 0 < n <= MAX_HEADER or 12 + n >= os.fstat(f.fileno()).st_size:
                raise UpdateError("bad crx header size")
            hdr = f.read(n)
    except OSError as e:
        raise UpdateError(f"cannot read package: {e}") from e
    if len(hdr) != n:
        raise UpdateError("truncated crx header")
    proofs, signed = [], []
    for f, v in _fields(hdr):
        if f in (2, 3) and isinstance(v, bytes):
            p = dict(_fields(v))
            key, sig = p.get(1), p.get(2)
            if not isinstance(key, bytes) or not isinstance(sig, bytes) or not key or not sig:
                raise UpdateError("bad crx proof")
            proofs.append((key, sig))
        elif f == 10000 and isinstance(v, bytes):
            signed.append(v)
    if not proofs or len(proofs) > MAX_PROOFS:
        raise UpdateError("crx has no usable signature proof")
    if len(signed) != 1:
        raise UpdateError("crx has no signed header data")
    return 12 + n, signed[0], proofs


def _openssl_verify(key, sig, prefix, path, offset):
    """True if sig verifies over prefix + file[offset:] with DER public key."""
    with tempfile.TemporaryDirectory(prefix="omaha-") as d:
        kf, sf = os.path.join(d, "k"), os.path.join(d, "s")
        for name, data in ((kf, key), (sf, sig)):
            with open(name, "wb") as f:
                f.write(data)
        p = subprocess.Popen(
            ["openssl", "dgst", "-sha256", "-keyform", "DER", "-verify", kf, "-signature", sf],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert p.stdin
        try:
            p.stdin.write(prefix)
            with open(path, "rb") as f:
                f.seek(offset)
                while chunk := f.read(CHUNK):
                    p.stdin.write(chunk)
            p.stdin.close()
        except BrokenPipeError:
            pass
        except OSError as e:
            p.kill()
            p.wait()
            raise UpdateError(f"cannot read package: {e}") from e
        return p.wait() == 0


def verify_crx3(path, key_sha256):
    """Raise UpdateError unless every proof verifies, one proof key is pinned
    and the signed crx_id belongs to one of the proof keys."""
    off, signed, proofs = _parse_crx3(path)
    hashes = [hashlib.sha256(k).hexdigest() for k, _ in proofs]
    if not any(h in set(key_sha256) for h in hashes):
        raise UpdateError("package is not signed by a pinned key")
    ids = [v for f, v in _fields(signed) if f == 1 and isinstance(v, bytes)]
    if len(ids) != 1 or len(ids[0]) != 16:
        raise UpdateError("bad crx_id")
    if not any(bytes.fromhex(h)[:16] == ids[0] for h in hashes):
        raise UpdateError("crx_id does not match any signing key")
    prefix = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed)) + signed
    for key, sig in proofs:
        if not _openssl_verify(key, sig, prefix, path, off):
            raise UpdateError("signature does not verify")


# ---------- fetch ----------

def _free_check(d, need):
    if shutil.disk_usage(d).free < need + MARGIN:
        raise UpdateError("not enough free disk space")


def _download(url, hosts, part, size, have, progress, opener):
    """Append/restart into part until exactly size bytes. Returns the bytes
    now in part (short if the server ended early; kept for resuming)."""
    h = {"User-Agent": "transom-omaha/1"}
    if have:
        h["Range"] = f"bytes={have}-"
    resp = _open(urllib.request.Request(url, headers=h), hosts, 30, opener)
    try:
        if resp.status == 206:
            m = re.fullmatch(r"bytes (\d+)-\d+/(\d+)", resp.headers.get("Content-Range", ""))
            if not m or int(m[1]) != have or int(m[2]) != size:
                raise UpdateError("bad Content-Range")
        elif resp.status == 200:
            have = 0
        else:
            raise UpdateError(f"http status {resp.status}")
        cl = resp.headers.get("Content-Length")
        if cl is not None and cl != str(size - have):
            raise UpdateError("Content-Length differs from announced size")
        _free_check(part.parent, size - have)
        got = have
        with open(part, "ab" if have else "wb") as f:
            while got < size:
                try:
                    c = resp.read(min(CHUNK, size - got))
                except OSError as e:
                    raise _Interrupted(f"network error: {e}") from e
                if not c:
                    break
                f.write(c)
                got += len(c)
                if progress:
                    progress(got, size)
            f.flush()
            os.fsync(f.fileno())
            if got == size and resp.read(1):
                raise UpdateError("server sent more than announced")
        return got
    finally:
        resp.close()


def _extract(pkg, run, dest):
    try:
        zf = zipfile.ZipFile(pkg)
    except (zipfile.BadZipFile, OSError) as e:
        raise UpdateError(f"bad archive: {e}") from e
    with zf:
        try:
            zi = zf.getinfo(run)
        except KeyError:
            raise UpdateError(f"{run} not in package") from None
        if zi.is_dir() or not 0 < zi.file_size <= MAX_SIZE:
            raise UpdateError(f"bad archive entry {run}")
        _free_check(dest, zi.file_size)
        fd, tmp = tempfile.mkstemp(dir=dest, prefix=".extract-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as out, zf.open(zi) as src:
                shutil.copyfileobj(src, out, CHUNK)
                out.flush()
                os.fsync(out.fileno())
            os.chmod(tmp, 0o644)
            target = dest / run
            os.replace(tmp, target)
            return target
        except (zipfile.BadZipFile, OSError, EOFError, zlib.error) as e:
            raise UpdateError(f"extract failed: {e}") from e
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


def fetch(update, recipe, dest, progress=None, *, opener=None):
    """Download, verify (size, sha256, CRX3 signature, pinned key), extract
    update.run into dest and return its path. The package is removed."""
    _validate(update, recipe)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    hosts, size = recipe["hosts"], update.size
    part = dest / f"{update.sha256[:16]}.{PART}"      # named after the package: never the rest of another version
    for old in dest.glob(f"*{PART}"):
        if old != part:
            old.unlink()
    have = part.stat().st_size if part.exists() and not part.is_symlink() else 0
    if part.is_symlink() or have > size:
        part.unlink()
        have = 0
    err = None
    for url in update.urls:
        if have == size:
            break
        try:
            have = _download(url, hosts, part, size, have, progress, opener)
        except _Interrupted as e:
            err, have = e, part.stat().st_size if part.exists() else 0
        except UpdateError as e:
            err, have = e, 0
            part.unlink(missing_ok=True)
    if have != size:
        raise err or UpdateError("download incomplete")
    try:
        if part.stat().st_size != size:
            raise UpdateError("size mismatch")
        h = hashlib.sha256()
        with open(part, "rb") as f:
            while c := f.read(CHUNK):
                h.update(c)
        if h.hexdigest() != update.sha256:
            raise UpdateError("sha256 mismatch")
        verify_crx3(part, recipe["omaha"].get("publisher_keys") or [])
        return _extract(part, update.run, dest)
    finally:
        if part.exists():
            part.unlink()

