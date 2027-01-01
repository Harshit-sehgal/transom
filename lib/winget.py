"""The public catalogue of Windows apps that Microsoft's "winget" uses (github.com/microsoft/winget-pkgs), read directly.

One small database lists every app with its newest version. Each step names the SHA-256 of the next one: the database that
of the version list, the version list that of the manifest, the manifest that of the installer. The database itself comes
over HTTPS from Microsoft. It is downloaded whole, so no server learns which apps are looked for or installed.
"""
import contextlib
import hashlib
import http.client
import io
import os
import re
import sqlite3
import ssl
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import weakref
import zipfile
import zlib
from email.utils import formatdate
from errno import EDQUOT, ENOSPC
from pathlib import Path

CDN = os.environ.get("TRANSOM_WINGET_URL") or "https://cdn.winget.microsoft.com/cache"
AGENT = {"User-Agent": "transom-winget/1"}
MAX_INDEX, MAX_TEXT, MAX_INSTALLER = 256 << 20, 16 << 20, 16 << 30
RETRY = 600         # seconds until a download of the catalogue that failed is tried again
FAILED = {}         # (server, file): (when, why) the last download of this process failed


class CatalogueError(Exception):
    pass


def _get(url, limit, headers=None, timeout=30, answered=None):
    """The file at url, or None if it did not change. The timeout is for each step, not for all of it. answered: an Event for its start"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={**AGENT, **(headers or {})}), timeout=timeout) as r:
            if answered:
                answered.set()
            data = r.read(limit + 1)
            if len(data) <= limit and r.length:
                raise OSError("the connection ended early")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None
        raise CatalogueError(f"the app catalogue answered with error {e.code}") from e
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise CatalogueError(f"network error: {e}") from e
    if len(data) > limit:
        raise CatalogueError("the app catalogue sent too much data")
    return data


def _get_soon(url, limit, headers, wait, whole):
    """_get for a person who waits: no more than wait seconds until the answer starts, or, if whole, until all of it is there.
    A thread does it, as looking up the server's name has no time limit, and each of its addresses is tried for the full timeout."""
    got, answered, end = [], threading.Event(), time.monotonic() + wait

    def work():
        try:
            got.append((_get(url, limit, headers, wait / 2, answered), None))
        except CatalogueError as e:
            got.append((None, e))
        finally:
            answered.set()
    t = threading.Thread(target=work, daemon=True)
    t.start()
    if answered.wait(wait):
        t.join(max(0, end - time.monotonic()) if whole else None)
    if not got:
        raise CatalogueError(f"network error: {'the download takes' if answered.is_set() else 'no answer for'} more than {wait} seconds")
    data, error = got[0]
    if error:
        raise error
    return data


def _checked(path, sha256, limit=MAX_TEXT):
    data = _get(f"{CDN}/{urllib.parse.quote(path)}", limit)
    if hashlib.sha256(data).hexdigest() != sha256.lower():
        raise CatalogueError(f"checksum mismatch: {path}")
    return data


# ---------- file formats ----------

def unpack_mszip(data):
    """The text in a compressed file of the Windows Compression API (MSZIP): blocks of deflate, each with the 32 KB before"""
    try:
        if data[:4] != b"\x0a\x51\xe5\xc0":
            raise ValueError("wrong start")
        pos, (total,) = struct.unpack("<H", data[4:6])[0], struct.unpack("<Q", data[8:16])
        if total > MAX_TEXT:
            raise ValueError("too big")
        out = b""
        while pos < len(data) and len(out) < total:
            size, = struct.unpack("<I", data[pos:pos + 4])
            block = data[pos + 4:pos + 4 + size]
            if block[:2] != b"CK":
                raise ValueError("bad block")
            d = zlib.decompressobj(-15, zdict=out[-32768:]) if out else zlib.decompressobj(-15)
            out += d.decompress(block[2:], total - len(out) + 1)
            pos += 4 + size
        if len(out) != total:
            raise ValueError("wrong length")
        return out
    except (ValueError, struct.error, zlib.error) as e:
        raise CatalogueError(f"damaged file in the app catalogue ({e})") from e


_ESC = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b", " ": " ",
        '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": " ", "P": " "}
_KEY = re.compile(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s'"#\-][^#]*?|-[^\s#][^#]*?):(?:\s+(.*))?$""")


def _fold(lines):
    """Lines of a scalar joined as YAML does it: a line break is a space, an empty line is a line break"""
    out, gap = lines[0], 0
    for x in lines[1:]:
        if not x:
            gap += 1
        else:
            out += ("\n" * gap if gap else "" if out.endswith("\0\0") else " ") + x
            gap = 0
    return out + "\n" * gap


def read_yaml(text):
    """The part of YAML that the catalogue's manifests use: nested maps and lists, plain, quoted and block scalars.
    Every value stays text (a version is no number). Python has no YAML reader of its own."""
    lines = [x.rstrip("\r") for x in text.lstrip("﻿").split("\n")]
    pos = 0

    def skip():
        nonlocal pos
        while pos < len(lines) and (not lines[pos].strip() or lines[pos].lstrip().startswith("#") or
                                    re.match(r"(---|\.\.\.|%YAML)\b|---$|\.\.\.$", lines[pos])):
            pos += 1
        return pos < len(lines)

    def indent(s):
        return len(s) - len(s.lstrip(" "))

    def scalar(first, depth):
        """The value that starts with the text first on the line before pos; its further lines are deeper than depth"""
        nonlocal pos
        if first[0] in "|>":
            body = []
            while pos < len(lines) and (not lines[pos].strip() or indent(lines[pos]) > depth):
                body.append(lines[pos])
                pos += 1
            cut = int(m[0]) + max(depth, 0) if (m := re.search(r"\d", first)) else min((indent(x) for x in body if x.strip()), default=0)
            body = [x[cut:] for x in body]
            end = len(body)
            while end and not body[end - 1].strip():
                end -= 1
            text = ("\n".join(body[:end]) if first[0] == "|" else _fold(body[:end] or [""]))
            return text if "-" in first else text + "\n" * (len(body) - end + 1 if "+" in first else 1)
        q = first[0] if first[0] in "'\"" else ""
        done = re.compile({'"': r'"(?:[^"\\]|\\.)*"\s*(#.*)?$', "'": r"'(?:[^']|'')*'\s*(#.*)?$"}[q], re.S) if q else None
        parts = [first.strip()]
        while pos < len(lines):
            if q and done.match("\n".join(parts)):
                break
            if not q and lines[pos].strip() and indent(lines[pos]) <= depth:
                break
            if not q and lines[pos].lstrip().startswith("#"):
                break
            parts.append(lines[pos].strip())
            pos += 1
        if not q:
            while not parts[-1]:
                parts.pop()
            value = _fold([re.split(r"\s#", x)[0].rstrip() for x in parts])
            return {"[]": [], "{}": {}, "~": None, "null": None}.get(value, value)
        if not done.match("\n".join(parts)):
            raise ValueError("a quoted text has no end")
        if q == "'":
            body = _fold(parts)
            return body[1:body.rindex("'")].replace("''", "'")
        # a backslash at the end of a line joins it with the next without a space
        parts = [x[:-1] + "\0\0" if re.search(r"(?<!\\)(?:\\\\)*\\$", x) else x for x in parts]
        body = _fold(parts)
        body = body[1:body.rindex('"')].replace("\0\0", "")
        body = re.sub(r"\\(?:x([0-9A-Fa-f]{2})|u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|(.))",
                      lambda m: chr(int(m[1] or m[2] or m[3], 16)) if not m[4] else _ESC.get(m[4], m[4]), body, flags=re.S)
        return body.encode("utf-16", "surrogatepass").decode("utf-16", "replace")

    def block(depth):
        """The map or list whose lines are indented by exactly depth"""
        nonlocal pos
        if depth > 200:
            raise ValueError("nested too deep")
        out = None
        while skip():
            line = lines[pos]
            if indent(line) != depth:
                if indent(line) > depth:
                    raise ValueError(f"line {pos + 1}")
                break
            body = line[depth:]
            if body == "-" or body.startswith("- "):
                if out is None:
                    out = []
                if not isinstance(out, list):
                    break
                rest = body[1:].lstrip()
                if not rest:
                    pos += 1
                    out.append(block(indent(lines[pos])) if skip() and indent(lines[pos]) > depth else None)
                elif rest.startswith("- ") or _KEY.match(rest) and rest[0] not in "|>":
                    lines[pos] = " " * (len(line) - len(rest)) + rest
                    out.append(block(len(line) - len(rest)))
                else:
                    pos += 1
                    out.append(scalar(rest, depth))
                continue
            if isinstance(out, list):       # the list was as deep as its key: the next key ends it
                break
            m = _KEY.match(body)
            if not m:
                raise ValueError(f"line {pos + 1}")
            out = {} if out is None else out
            key, rest = m[1].strip("'\""), (m[2] or "").strip()
            pos += 1
            if rest and not rest.startswith("#"):
                out[key] = scalar(rest, depth)
            elif skip() and (indent(lines[pos]) > depth or indent(lines[pos]) == depth and re.match(r"-( |$)", lines[pos][depth:])):
                out[key] = block(indent(lines[pos]))
            else:
                out[key] = None
        return out

    try:
        return block(indent(lines[pos])) if skip() else None
    except (IndexError, ValueError, OverflowError) as e:
        raise CatalogueError(f"cannot read a manifest of the app catalogue ({e})") from e


def version_key(v):
    """The order of versions as winget has it: parts between dots, each a number and then text; 1.0-beta is before 1.0"""
    parts = []
    for p in str(v or "").strip().lstrip("vV").split("."):
        m = re.match(r"\s*(\d*)(.*)", p, re.S)
        parts.append((int(m[1][:18] or 0), not m[2].strip(), m[2].strip().lower()))
    while parts and parts[-1] == (0, True, ""):
        parts.pop()
    return parts + [(0, True, "")] * 8      # as if a missing part were 0: 1.0-beta is also before 1


# ---------- the catalogue ----------

def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _touch(path):
    with contextlib.suppress(OSError):      # without it the server is only asked again sooner
        path.touch()


class Catalogue:
    def __init__(self, folder, max_age=4 * 3600, wait=None, enough=0):
        """Open the local copy of the database, after getting a newer one if it is older than max_age seconds. wait: use the old
        copy if the server does not answer for so many seconds; if the copy is younger than enough seconds, also if the
        download is not over by then"""
        folder = Path(folder).absolute()
        path, slow = folder / "winget.db", folder / "winget.slow"
        folder.mkdir(parents=True, exist_ok=True)
        self.age = age = self._age(path)        # seconds since it was the newest
        self.stale = None       # why the local copy could not be made new
        if age is None or age > max_age or age < 0:
            hurry = bool(wait) and age is not None and 0 <= age < enough
            when, why = FAILED.get((CDN, path), (0, None))
            try:
                if why and time.monotonic() - when < RETRY:     # the next app of "update --all" does not wait for it again
                    raise CatalogueError(why)
                if hurry and 0 <= time.time() - _mtime(slow) < RETRY:
                    raise CatalogueError("network error: the download was too slow a few minutes ago")
                start = time.monotonic()
                try:
                    self._refresh(path, wait if age is not None else None, hurry)
                    self.age = 0
                except CatalogueError as e:
                    FAILED[CDN, path] = time.monotonic(), str(e)
                    if hurry and time.monotonic() - start > wait / 4:
                        _touch(slow)
                    raise
            except CatalogueError as e:
                if age is None:
                    raise
                self.stale = str(e)
        try:
            self.db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
            weakref.finalize(self, self.db.close)
            self.db.execute("select id, name, moniker, latest_version, arp_min_version, hash from packages limit 1").fetchone()
        except sqlite3.Error as e:
            path.unlink(missing_ok=True)
            raise CatalogueError(f"the app catalogue cannot be read ({e})") from e

    @staticmethod
    def _age(path):
        """winget.checked is as old as the last answer "nothing is newer". The time of the database itself stays that of its
        download: the next question to the server is what came after that."""
        if not path.is_file():
            return None
        now = time.time()
        age, checked = now - _mtime(path), now - _mtime(path.with_name("winget.checked"))
        return min(age, checked) if checked >= 0 else age

    @staticmethod
    def _refresh(path, wait=None, whole=False):
        url, made = f"{CDN}/source2.msix", _mtime(path)
        since = {"If-Modified-Since": formatdate(made, usegmt=True)} if 0 < made < time.time() else {}
        data = _get_soon(url, MAX_INDEX, since, wait, whole) if wait else _get(url, MAX_INDEX, since, timeout=60)
        if data is None:
            _touch(path.with_name("winget.checked"))
            return
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if z.getinfo("Public/index.db").file_size > MAX_INDEX:
                    raise ValueError("too big")
                db = z.read("Public/index.db")
        except (zipfile.BadZipFile, KeyError, ValueError, zlib.error, NotImplementedError, RuntimeError) as e:
            raise CatalogueError(f"the app catalogue is damaged ({e})") from e
        tmp = path.with_name(f".{path.name}.{os.getpid()}")
        try:
            tmp.write_bytes(db)
            os.replace(tmp, path)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            raise CatalogueError(f"cannot save the app catalogue ({e})") from e

    def _rows(self, where, args, limit=200):
        q = f"select id, name, moniker, latest_version, arp_min_version, hash from packages p where {where} limit {limit}"
        return [dict(zip(("id", "name", "moniker", "version", "arp_min", "hash"), r)) for r in self.db.execute(q, args)]

    def get(self, ident):
        return next(iter(self._rows("id = ? collate nocase", (ident,))), None)

    @staticmethod
    def _one(rows):
        """The app itself among its variants: Mozilla.Firefox, not Mozilla.Firefox.de"""
        ids = sorted((r["id"] for r in rows), key=len)
        return [r for r in rows if r["id"] == ids[0]] if ids and all(i.lower().startswith(ids[0].lower() + ".") for i in ids[1:]) else rows

    def find(self, name):
        """The apps that name means: its id, else its short name (moniker), else its title. More than one: ambiguous"""
        for where in ("id = ? collate nocase", "moniker = ? collate nocase", "name = ? collate nocase"):
            if rows := self._rows(where, (name,)):
                return self._one(rows)
        return []

    def search(self, words):
        """Apps with all the words in their id, name or short name; the best fit first"""
        where = " and ".join(["(id like ? escape '\\' or name like ? escape '\\' or moniker like ? escape '\\')"] * len(words))
        like = ["%" + re.sub(r"([%_\\])", r"\\\1", w) + "%" for w in words]
        rows = self._rows(where, [x for w in like for x in (w, w, w)], 2000)
        text = " ".join(words).lower()
        return sorted(rows, key=lambda r: ((r["moniker"] or "").lower() != text, r["name"].lower() != text,
                                           not r["name"].lower().startswith(text), len(r["id"]), r["id"].lower()))

    def by_product_code(self, code):
        """The app whose installer registers itself for uninstalling under this name, if only one does"""
        rows = self._one(self._rows("exists (select 1 from productcodes2 c where c.package = p.rowid and c.productcode = ?)",
                                    (code.lower(),)))
        return rows[0] if len(rows) == 1 else None

    def by_family(self, family):
        rows = self._one(self._rows("exists (select 1 from pfns2 c where c.package = p.rowid and c.pfn = ?)", (family.lower(),)))
        return rows[0] if len(rows) == 1 else None

    def manifest(self, row, version=None):
        """The manifest of the newest version (or the given one), its hash checked"""
        folder = bytes(row["hash"]).hex()
        listing = read_yaml(unpack_mszip(_checked(f"packages/{row['id']}/{folder[:8]}/versionData.mszyml", folder)).decode("utf-8", "replace"))
        want = version or row["version"]
        for v in (listing or {}).get("vD") or []:
            if v.get("v") == want and re.fullmatch(r"[0-9A-Fa-f]{64}", v.get("s256H") or "") and ".." not in v["rP"]:
                m = read_yaml(_checked(v["rP"], v["s256H"]).decode("utf-8", "replace"))
                if isinstance(m, dict) and isinstance(m.get("Installers"), list):
                    return m
        raise CatalogueError(f"the app catalogue has no version {want} of {row['id']}")


# ---------- choosing an installer ----------

SILENT = {"nullsoft": "/S", "inno": "/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART", "wix": "/qn /norestart", "msi": "/qn /norestart",
          "burn": "/quiet /norestart"}
KINDS = {"nullsoft": 0, "inno": 0, "wix": 0, "msi": 0, "burn": 0, "exe": 1, "zip": 2, "portable": 2, "msix": 3, "appx": 3}


def installers(manifest):
    """The installers of a manifest that can be used here, each with the values that the manifest gives for all of them"""
    out = []
    for i in manifest["Installers"]:
        if not isinstance(i, dict):
            continue
        x = {**{k: v for k, v in manifest.items() if k not in ("Installers", "Localization")}, **i}
        x["InstallerSwitches"] = {**(manifest.get("InstallerSwitches") or {}), **(i.get("InstallerSwitches") or {})}
        kind = str(x.get("InstallerType", "")).lower()
        inner = str(x.get("NestedInstallerType", "")).lower()
        if (kind in KINDS and (kind != "zip" or inner in KINDS and inner != "zip") and str(x.get("Architecture", "")).lower() in ("x64", "x86", "neutral")
                and re.fullmatch(r"[0-9A-Fa-f]{64}", str(x.get("InstallerSha256", "")))
                and re.match(r"https?://[^/\s]+/", str(x.get("InstallerUrl", "")))):
            x["kind"], x["inner"] = kind, inner if kind == "zip" else kind
            x["scope"] = str(x.get("Scope") or "").lower()
            out.append(x)
    return out


def choose(manifest, lang="en", like=None):
    """The best installer for this computer: 64-bit, the user's language, one that needs no questions. like = what the
    installed version came from: an update keeps its kind, its scope and its architecture."""
    like = like or {}

    def rank(x):
        loc = str(x.get("InstallerLocale") or "").lower()
        return (bool(like.get("scope")) and bool(x["scope"]) and x["scope"] != like["scope"],
                bool(like.get("kind")) and x["kind"] != like["kind"],
                bool(like.get("arch")) and str(x["Architecture"]).lower() != like["arch"],
                {"x64": 0, "neutral": 1, "x86": 2}[str(x["Architecture"]).lower()],
                0 if loc and loc.split("-")[0] == lang.lower()[:2] else 1 if not loc else 2 if loc.startswith("en") else 3,
                KINDS[x["kind"]], x["scope"] == "machine")
    return min(installers(manifest), key=rank, default=None)


def switches(x, update=False):
    """(arguments, is it silent) for an installer without questions"""
    s, kind = x["InstallerSwitches"], x["inner"]
    silent = s.get("Silent") or s.get("SilentWithProgress") or SILENT.get(kind) or ""
    words = [silent, s.get("Custom") or "", (s.get("Upgrade") or "") if update else ""]
    # an installer that has a silent mode, but no switch for it, never asks anything (Discord)
    return " ".join(str(w) for w in words if w), bool(silent) or kind == "exe" and "silent" in (x.get("InstallModes") or [])


def dependencies(x):
    """Other apps of the catalogue that must be there first. Wine has its own Visual C++ libraries and .NET Framework (Mono)."""
    deps = ((x.get("Dependencies") or {}).get("PackageDependencies")) or []
    ids = [str(d.get("PackageIdentifier", "")) for d in deps if isinstance(d, dict)]
    return [i for i in ids if i and not re.match(r"Microsoft\.(VCRedist|DotNet\.Framework)\b", i, re.I)]


OUTAGE = 75         # seconds without any progress until a download is given up


def download(x, folder, progress=None):
    """Get the installer into folder and return its path. Its SHA-256 must be the one in the manifest. A download that was cut
    off goes on where it stopped."""
    sha = x["InstallerSha256"].lower()
    ext = {"msi": ".msi", "wix": ".msi", "zip": ".zip", "msix": ".msix", "appx": ".appx"}.get(x["kind"], ".exe")
    tail = os.path.splitext(urllib.parse.urlsplit(x["InstallerUrl"]).path)[1].lower()
    if ext == ".msix" and tail in (".msixbundle", ".appxbundle", ".appx"):
        ext = tail
    folder = Path(folder)
    part, out = folder / f"{sha[:16]}.part", folder / f"{sha[:16]}{ext}"
    for f in folder.iterdir():
        if f not in (part, out) and (f.is_file() or f.is_symlink()):
            f.unlink()

    def digest(p):
        with open(p, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    if out.is_file() and digest(out) == sha:
        return out
    attempt, bad, pause, moved = 0, 0, 1, time.monotonic()
    best = part.stat().st_size if part.is_file() else 0     # a server that always starts again can send less than the last time
    while True:
        have = part.stat().st_size if part.is_file() else 0
        # some servers only answer a program that looks like a browser or like winget
        head = {"User-Agent": "winget-cli transom", **({"Range": f"bytes={have}-"} if have else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(x["InstallerUrl"], headers=head), timeout=30) as r:
                have = have if r.status == 206 else 0
                size = int(r.headers.get("Content-Length") or 0) + have
                if size > MAX_INSTALLER:
                    raise CatalogueError("the installer is too big")
                st = os.statvfs(folder)
                if size * 2 + (256 << 20) > st.f_bavail * st.f_frsize:
                    raise CatalogueError("not enough free disk space for the installer")
                with open(part, "ab" if have else "wb") as f:
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                        have += len(chunk)
                        if have > MAX_INSTALLER:
                            raise CatalogueError("the installer is too big")
                        if progress:
                            progress(have, size)
                    f.flush()
                    os.fsync(f.fileno())
                if size and have < size:
                    raise OSError("the connection ended early")
        except urllib.error.HTTPError as e:
            if e.code == 416:       # the part is as long as the file or longer
                part.unlink(missing_ok=True)
                best = 0
            attempt += 1
            if attempt == 3 or e.code in (401, 403, 404, 410):
                raise CatalogueError(f"{urllib.parse.urlsplit(x['InstallerUrl']).hostname} answered with error {e.code}") from e
            continue
        except ValueError as e:
            raise CatalogueError(f"network error: {e}") from e
        except (OSError, http.client.HTTPException) as e:
            # the connection dropped: as long as it gets further than ever before, or comes back soon, the download goes on
            if have > best:
                best, moved, pause = have, time.monotonic(), 1
            hopeless = isinstance(getattr(e, "reason", e), ssl.SSLCertVerificationError) or getattr(e, "errno", 0) in (ENOSPC, EDQUOT)
            if hopeless or time.monotonic() - moved > OUTAGE:
                raise CatalogueError(f"network error: {e}") from e
            time.sleep(pause)
            pause = min(pause * 2, 10)
            continue
        if digest(part) == sha:
            os.replace(part, out)
            return out
        part.unlink()
        best = 0
        bad += 1
        if bad == 2:
            raise CatalogueError("the downloaded installer is not the one that the catalogue describes (its SHA-256 is another one). "
                                 "The publisher may have replaced it a short time ago: try again tomorrow")
