"""Offline tests for lib/omaha.py (fake network, self-made CRX3 files).
Optional: the real package if present, and a live check with TRANSOM_LIVE=1."""
import hashlib
import io
import json
import os
from unittest import mock
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import omaha  # noqa: E402
from omaha import UpdateError, Update  # noqa: E402

REAL = Path(os.environ.get("TRANSOM_TEST_CRX3") or "/nonexistent")      # a real update of Aside, to check its signature
REAL_KEY = "3396f02f204d2ded92cafc8ae6744abca3f7ef3ebf36d2ff1bbf962b5698c327"
OMAHA = "https://omaha.example.test/update"
DL = "https://dl.example.test/pkg.crx3"
APPID = "{11111111-2222-3333-4444-555555555555}"
RECIPE = {"id": "x", "omaha": {"url": OMAHA, "appid": APPID}, "hosts": ["dl.example.test"]}
KEYS = {}


def sh(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, **k).stdout


def setUpModule():
    d = Path(tempfile.mkdtemp(prefix="omaha-keys-"))
    KEYS["dir"] = d
    for name, args in (("rsa", ["RSA", "-pkeyopt", "rsa_keygen_bits:2048"]),
                       ("ec", ["EC", "-pkeyopt", "ec_paramgen_curve:P-256"]),
                       ("other", ["RSA", "-pkeyopt", "rsa_keygen_bits:2048"])):
        pem = d / (name + ".pem")
        sh("openssl", "genpkey", "-algorithm", *args, "-out", str(pem))
        KEYS[name] = (pem, sh("openssl", "pkey", "-in", str(pem), "-pubout", "-outform", "DER"))


def tearDownModule():
    import shutil
    shutil.rmtree(KEYS["dir"], ignore_errors=True)


# ---- CRX3 builder ----
def varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def ld(field, data):
    return varint(field << 3 | 2) + varint(len(data)) + data


def sign(name, data):
    p = KEYS["dir"] / "data"
    p.write_bytes(data)
    return sh("openssl", "dgst", "-sha256", "-sign", str(KEYS[name][0]), str(p))


def make_zip(files=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in (files or {"setup.exe": b"MZ" + os.urandom(3000), "other.bin": b"zzz"}).items():
            z.writestr(n, d)
    return b.getvalue()


def make_crx(zbytes, proofs=("rsa",), id_key="rsa", corrupt=None):
    signed = ld(1, hashlib.sha256(KEYS[id_key][1]).digest()[:16])
    msg = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed)) + signed + zbytes
    hdr = b""
    for n in proofs:
        sig = sign(n, msg)
        if n == corrupt:
            sig = sig[:-1] + bytes([sig[-1] ^ 1])
        hdr += ld(2 if n != "ec" else 3, ld(1, KEYS[n][1]) + ld(2, sig))
    hdr += ld(10000, signed)
    return b"Cr24" + struct.pack("<II", 3, len(hdr)) + hdr + zbytes


# ---- fake network ----
class Resp:
    def __init__(self, body, status=200, url="", headers=None):
        self.io, self.status, self.url = io.BytesIO(body), status, url
        self.headers = {"Content-Length": str(len(body))} if headers is None else headers

    def read(self, n=-1):
        return self.io.read(n)

    def geturl(self):
        return self.url

    def close(self):
        pass


class Net:
    """url -> body or callable(req) -> Resp. Honours Range for plain bodies."""
    def __init__(self, routes):
        self.routes, self.seen = routes, []

    def __call__(self, req, timeout):
        self.seen.append(req)
        r = self.routes[req.full_url]
        if callable(r):
            return r(req)
        rng = req.get_header("Range")
        if rng:
            n = int(rng.split("=")[1].rstrip("-"))
            return Resp(r[n:], 206, req.full_url,
                        {"Content-Length": str(len(r) - n),
                         "Content-Range": f"bytes {n}-{len(r) - 1}/{len(r)}"})
        return Resp(r, 200, req.full_url)


def reply(**kw):
    ops = [{"type": "download", "urls": [{"url": kw.get("url", DL)}],
            "out": {"sha256": "ab" * 32}, "size": kw.get("size", 1000)},
           {"type": "crx3", "path": kw.get("run", "setup.exe"),
            "arguments": kw.get("args", "--do-not-launch-chrome"), "in": {"sha256": "ab" * 32}}]
    uc = {"status": "ok", "nextversion": kw.get("ver", "2.0.0.1"), "pipelines": [{"operations": ops}]}
    if "noupdate" in kw:
        uc = {"status": "noupdate"}
    r = {"response": {"protocol": "4.0", "apps": [{"appid": APPID, "status": "ok", "updatecheck": uc}]}}
    return b")]}'\n" + json.dumps(r).encode()


def do_check(body, version="1.0.0.0", url=OMAHA):
    return omaha.check(RECIPE, version, opener=Net({OMAHA: lambda r: Resp(body, 200, url)}))


class Check(unittest.TestCase):
    def test_good(self):
        u = do_check(reply())
        self.assertEqual((u.version, u.urls, u.sha256, u.size, u.run, u.arguments),
                         ("2.0.0.1", [DL], "ab" * 32, 1000, "setup.exe", "--do-not-launch-chrome"))

    def test_noupdate(self):
        self.assertIsNone(do_check(reply(noupdate=1)))

    def test_downgrade_and_same(self):
        self.assertIsNone(do_check(reply(ver="1.0.0.0")))
        self.assertIsNone(do_check(reply(ver="2.0.0.1"), version="10.0.0.0"))
        self.assertIsNotNone(do_check(reply(ver="10.0.0.0"), version="9.9.9.9"))

    def test_deep_nesting_is_an_update_error(self):
        with self.assertRaises(UpdateError):
            do_check(b"[" * 900000)

    def test_garbage(self):
        for body in (b"", b"<html>", b")]}'\nnot json", b")]}'\n[]", b")]}'\n{}", b"\xff\xfe"):
            with self.assertRaises(UpdateError, msg=body):
                do_check(body)

    def test_reply_too_large(self):
        with self.assertRaises(UpdateError):
            do_check(b")]}'\n" + b" " * (omaha.MAX_REPLY + 10))

    def test_urls(self):
        for url in ("http://dl.example.test/p", "https://evil.test/p", "https://dl.example.test@evil.test/p",
                    "https://dl.example.test:8443/p", "ftp://dl.example.test/p"):
            with self.assertRaises(UpdateError, msg=url):
                do_check(reply(url=url))

    def test_run_name(self):
        for run in ("../x.exe", "a/b.exe", "/etc/passwd", "", ".hidden", "a b.exe", "x\x00.exe", ".."):
            with self.assertRaises(UpdateError, msg=run):
                do_check(reply(run=run))

    def test_arguments(self):
        self.assertEqual(do_check(reply(args="--silent=1.2")).arguments, "--silent=1.2")
        self.assertEqual(do_check(reply(args="")).arguments, "")
        for a in ("--a --b", "-x", "--A", "--a;rm", "--a=$(x)", "--a=b c", "/S", "--a\n", "--a=", "--"):
            with self.assertRaises(UpdateError, msg=a):
                do_check(reply(args=a))

    def test_size(self):
        for s in (0, -5, 2 * 1024**3 + 1, "10", None, True):
            with self.assertRaises(UpdateError, msg=s):
                do_check(reply(size=s))

    def test_redirect_to_foreign_host(self):
        with self.assertRaises(UpdateError):
            do_check(reply(), url="https://evil.test/x")
        with self.assertRaises(UpdateError):
            do_check(reply(), url="http://omaha.example.test/update")

    def test_redirect_handler_refuses(self):
        h = omaha._Redirects(["a.test"])
        for bad in ("https://b.test/x", "http://a.test/x"):
            with self.assertRaises(UpdateError):
                h.redirect_request(None, None, 302, "", {}, bad)

    def test_network_error(self):
        def boom(req, timeout):
            raise OSError("down")
        with self.assertRaises(UpdateError):
            omaha.check(RECIPE, "1.0", opener=boom)

    @mock.patch.dict(os.environ, USER="unique-test-username")
    def test_request_has_no_identity(self):
        net = Net({OMAHA: lambda r: Resp(reply(), 200, OMAHA)})
        omaha.check(RECIPE, "1.0.0.0", opener=net)
        omaha.check(RECIPE, "1.0.0.0", opener=net)
        a, b = (json.loads(r.data)["request"] for r in net.seen)
        self.assertNotEqual(a["requestid"], b["requestid"])
        self.assertNotEqual(a["sessionid"], b["sessionid"])
        self.assertEqual(a["apps"][0]["appid"], APPID)
        self.assertEqual(a["apps"][0]["version"], "1.0.0.0")
        text = (net.seen[0].data + str(net.seen[0].headers).encode()).decode()
        for who in (os.environ.get("USER", "-x-"), os.uname().nodename):
            self.assertNotIn(who, text)
        self.assertEqual(net.seen[0].get_method(), "POST")

    def test_version_key(self):
        self.assertLess(omaha.version_key("2.0.99.1"), omaha.version_key("2.0.100.0"))
        self.assertLess(omaha.version_key("9.0"), omaha.version_key("10.0"))
        with self.assertRaises(UpdateError):
            omaha.version_key("2.x")


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name) / "dl"
        self.addCleanup(self.tmp.cleanup)
        self.zip = make_zip()
        self.setup_exe = zipfile.ZipFile(io.BytesIO(self.zip)).read("setup.exe")

    def recipe(self, key="rsa"):
        r = dict(RECIPE)
        r["omaha"] = dict(RECIPE["omaha"], publisher_keys=[hashlib.sha256(KEYS[key][1]).hexdigest()])
        return r

    def update(self, blob, **kw):
        d = dict(version="2.0.0.1", urls=[DL], sha256=hashlib.sha256(blob).hexdigest(),
                 size=len(blob), run="setup.exe", arguments="")
        d.update(kw)
        return Update(**d)

    def run_fetch(self, blob, upd=None, recipe=None, net=None, **kw):
        upd = upd or self.update(blob, **kw)
        net = net or Net({DL: blob})
        return omaha.fetch(upd, recipe or self.recipe(), self.dest, opener=net)

    def assertClean(self):
        self.assertEqual(list(self.dest.iterdir()) if self.dest.exists() else [], [])

    def test_good(self):
        seen = []
        blob = make_crx(self.zip, ("rsa", "ec"))
        out = omaha.fetch(self.update(blob), self.recipe(), self.dest, lambda a, b: seen.append((a, b)),
                          opener=Net({DL: blob}))
        self.assertEqual(out, self.dest / "setup.exe")
        self.assertEqual(out.read_bytes(), self.setup_exe)
        self.assertEqual([p.name for p in self.dest.iterdir()], ["setup.exe"])
        self.assertEqual(seen[-1], (len(blob), len(blob)))

    def test_tampered_zip(self):
        blob = bytearray(make_crx(self.zip))
        blob[-30] ^= 1
        with self.assertRaises(UpdateError):
            self.run_fetch(bytes(blob))
        self.assertClean()

    def test_tampered_header(self):
        blob = bytearray(make_crx(self.zip))
        i = blob.index(b"\x0a\x10") + 4          # inside crx_id
        blob[i] ^= 1
        with self.assertRaises(UpdateError):
            self.run_fetch(bytes(blob))
        self.assertClean()

    def test_tampered_signature(self):
        blob = bytearray(make_crx(self.zip))
        blob[12 + 4 + len(KEYS["rsa"][1]) + 20] ^= 1
        with self.assertRaises(UpdateError):
            self.run_fetch(bytes(blob))
        self.assertClean()

    def test_wrong_key(self):
        blob = make_crx(self.zip, ("other",), id_key="other")
        with self.assertRaises(UpdateError):
            self.run_fetch(blob)
        self.assertClean()

    def test_no_pinned_keys(self):
        r = self.recipe()
        r["omaha"]["publisher_keys"] = []
        with self.assertRaises(UpdateError):
            self.run_fetch(make_crx(self.zip), recipe=r)

    def test_missing_proof(self):
        blob = make_crx(self.zip, proofs=())
        with self.assertRaises(UpdateError):
            self.run_fetch(blob)
        self.assertClean()

    def test_one_bad_proof_among_good(self):
        p = Path(self.tmp.name) / "c.crx"
        key = [hashlib.sha256(KEYS["rsa"][1]).hexdigest()]
        p.write_bytes(make_crx(self.zip, ("rsa", "ec", "other")))
        omaha.verify_crx3(p, key)                        # all good: passes
        for bad in ("rsa", "ec", "other"):
            p.write_bytes(make_crx(self.zip, ("rsa", "ec", "other"), corrupt=bad))
            with self.assertRaises(UpdateError, msg=bad):
                omaha.verify_crx3(p, key)

    def test_crx_id_must_match_a_proof_key(self):
        blob = make_crx(self.zip, ("rsa",), id_key="other")
        with self.assertRaises(UpdateError):
            self.run_fetch(blob)

    def test_truncated_file(self):
        blob = make_crx(self.zip)
        p = Path(self.tmp.name) / "t.crx"
        key = [hashlib.sha256(KEYS["rsa"][1]).hexdigest()]
        for n in (0, 5, 11, 12, 40, 300, len(blob) - 1):
            p.write_bytes(blob[:n])
            with self.assertRaises(UpdateError, msg=n):
                omaha.verify_crx3(p, key)
        with self.assertRaises(UpdateError):
            omaha.verify_crx3(Path(self.tmp.name) / "nope", key)

    def test_header_bounds(self):
        p = Path(self.tmp.name) / "h.crx"
        key = ["00" * 32]
        for hs in (0, 1 << 30, 0xFFFFFFFF):
            p.write_bytes(b"Cr24" + struct.pack("<II", 3, hs) + b"x" * 100)
            with self.assertRaises(UpdateError):
                omaha.verify_crx3(p, key)
        p.write_bytes(b"Cr24" + struct.pack("<II", 2, 4) + b"x" * 100)       # wrong version
        with self.assertRaises(UpdateError):
            omaha.verify_crx3(p, key)
        p.write_bytes(b"Cr24" + struct.pack("<II", 3, 10) + b"\x12\xff\xff\xff\x0f" + b"x" * 100)  # length lies
        with self.assertRaises(UpdateError):
            omaha.verify_crx3(p, key)

    def part(self, blob):
        return self.dest / f"{hashlib.sha256(blob).hexdigest()[:16]}.{omaha.PART}"

    def test_part_of_another_version_is_deleted(self):
        blob = make_crx(self.zip)
        self.dest.mkdir()
        self.part(b"old").write_bytes(b"x")
        self.run_fetch(blob)
        self.assertEqual([p.name for p in self.dest.iterdir()], ["setup.exe"])

    def test_truncated_download_resumes(self):
        blob = make_crx(self.zip)
        cut = len(blob) // 2
        short = Net({DL: lambda r: Resp(blob[:cut], 200, DL, {})})
        with self.assertRaises(UpdateError):
            self.run_fetch(blob, net=short)
        self.assertEqual(self.part(blob).stat().st_size, cut)
        net = Net({DL: blob})
        out = self.run_fetch(blob, net=net)                 # resumes with a Range request
        self.assertEqual(net.seen[0].get_header("Range"), f"bytes={cut}-")
        self.assertEqual(out.read_bytes(), self.setup_exe)
        self.assertEqual([p.name for p in self.dest.iterdir()], ["setup.exe"])

    def test_server_ignores_range_restarts(self):
        blob = make_crx(self.zip)
        self.dest.mkdir()
        self.part(blob).write_bytes(blob[:100] + b"junk")
        out = self.run_fetch(blob, net=Net({DL: lambda r: Resp(blob, 200, DL)}))
        self.assertEqual(out.read_bytes(), self.setup_exe)

    def test_stale_part_too_big(self):
        blob = make_crx(self.zip)
        self.dest.mkdir()
        self.part(blob).write_bytes(blob + b"more")
        self.assertEqual(self.run_fetch(blob).read_bytes(), self.setup_exe)

    def test_wrong_size(self):
        blob = make_crx(self.zip)
        for size in (len(blob) - 10, len(blob) + 10):       # announced vs served
            with self.assertRaises(UpdateError, msg=size):
                self.run_fetch(blob, size=size)
            self.assertClean()
        # server streams more than announced, no Content-Length
        with self.assertRaises(UpdateError):
            self.run_fetch(blob, net=Net({DL: lambda r: Resp(blob + b"x" * 5, 200, DL, {})}))
        self.assertClean()

    def test_bad_sizes_refused(self):
        blob = make_crx(self.zip)
        for size in (0, -1, 2 * 1024**3 + 1):
            with self.assertRaises(UpdateError):
                self.run_fetch(blob, size=size)

    def test_wrong_sha(self):
        blob = make_crx(self.zip)
        with self.assertRaises(UpdateError):
            self.run_fetch(blob, sha256="0" * 64)
        self.assertClean()

    def test_http_and_foreign_urls(self):
        blob = make_crx(self.zip)
        for u in ("http://dl.example.test/pkg.crx3", "https://evil.test/pkg.crx3"):
            net = Net({u: blob})
            with self.assertRaises(UpdateError):
                self.run_fetch(blob, urls=[u], net=net)
            self.assertEqual(net.seen, [])
        self.assertClean()

    def test_redirect_to_foreign_host(self):
        blob = make_crx(self.zip)
        for final in ("https://evil.test/pkg.crx3", "http://dl.example.test/pkg.crx3"):
            with self.assertRaises(UpdateError):
                self.run_fetch(blob, net=Net({DL: lambda r: Resp(blob, 200, final)}))
            self.assertClean()

    def test_second_url_used_after_failure(self):
        blob = make_crx(self.zip)
        d2 = "https://dl.example.test/other"
        net = Net({DL: lambda r: (_ for _ in ()).throw(OSError("down")), d2: blob})
        self.assertEqual(self.run_fetch(blob, urls=[DL, d2], net=net).read_bytes(), self.setup_exe)

    def test_bad_run_names(self):
        blob = make_crx(self.zip)
        for run in ("../evil.exe", "sub/setup.exe", "/tmp/x", ".."):
            with self.assertRaises(UpdateError, msg=run):
                self.run_fetch(blob, run=run)
        self.assertFalse((Path(self.tmp.name) / "evil.exe").exists())

    def test_run_not_in_zip(self):
        blob = make_crx(self.zip)
        with self.assertRaises(UpdateError):
            self.run_fetch(blob, run="missing.exe")
        self.assertClean()

    def test_traversal_entry_in_zip_not_followed(self):
        z = make_zip({"../evil.exe": b"x", "setup.exe": b"ok"})
        out = self.run_fetch(make_crx(z))
        self.assertEqual(out.read_bytes(), b"ok")
        self.assertFalse((Path(self.tmp.name) / "evil.exe").exists())

    def test_bad_arguments(self):
        blob = make_crx(self.zip)
        for a in ("--a --b", "/S", "--x;y"):
            with self.assertRaises(UpdateError):
                self.run_fetch(blob, arguments=a)

    def test_not_a_zip(self):
        blob = make_crx(b"this is not a zip archive" * 20)
        with self.assertRaises(UpdateError):
            self.run_fetch(blob)
        self.assertClean()

    def test_no_space(self):
        blob = make_crx(self.zip)
        real = omaha.shutil.disk_usage
        omaha.shutil.disk_usage = lambda d: type("U", (), {"free": 1000})()
        try:
            with self.assertRaises(UpdateError):
                self.run_fetch(blob)
        finally:
            omaha.shutil.disk_usage = real
        self.assertClean()


@unittest.skipUnless(REAL.exists(), "real aside.crx3 not present")
class RealPackage(unittest.TestCase):
    def test_real_crx3_verifies(self):
        omaha.verify_crx3(REAL, [REAL_KEY])
        with self.assertRaises(UpdateError):
            omaha.verify_crx3(REAL, ["0" * 64])

    def test_recipe_pins_that_key(self):
        r = json.loads((Path(__file__).resolve().parent.parent / "recipes/aside.json").read_text())
        self.assertEqual(r["omaha"]["publisher_keys"], [REAL_KEY])
        omaha.verify_crx3(REAL, r["omaha"]["publisher_keys"])


@unittest.skipUnless(os.environ.get("TRANSOM_LIVE") == "1", "set TRANSOM_LIVE=1 for the live check")
class Live(unittest.TestCase):
    def test_live_check(self):
        r = json.loads((Path(__file__).resolve().parent.parent / "recipes/aside.json").read_text())
        u = omaha.check(r, "0.0.0.0")
        self.assertIsNotNone(u)
        self.assertEqual(u.run, "mini_installer.exe")
        self.assertTrue(all(x.startswith("https://releases.aside.com/") for x in u.urls))
        self.assertGreater(omaha.version_key(u.version), (2, 0))
        self.assertIsNone(omaha.check(r, u.version))
        self.assertIsNone(omaha.check(r, "99.0.0.0"))


if __name__ == "__main__":
    unittest.main()
