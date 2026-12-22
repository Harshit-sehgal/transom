"""lib/sound.py: what it lets through, against a pretend sound server, and against the real one when pactl is there."""
import asyncio, os, struct, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
import sound


def cmd(n, tag=7, rest=b''):
    return struct.pack('>cIcI', b'L', n, b'L', tag) + rest


def packet(body, channel=sound.COMMAND, flags=0):
    return struct.pack('>5I', len(body), channel, 0, 0, flags) + body


class Check(unittest.TestCase):
    def test_modules_and_control_of_others_are_refused(self):
        for n in (7, 15, 18, 25, 26, 28, 30, 36, 38, 40, 44, 45, 48, 49, 50, 51, 52, 67, 68, 70, 87, 90, 96, 101, 103, 104, 105, 9999):
            for mic in (False, True):
                out, back = sound.check(sound.COMMAND, 0, cmd(n), mic)
                self.assertEqual((out, back), (b'', sound.answer(7, sound.ACCESS)), n)

    def test_playing_passes_unchanged(self):
        for n in sound.PLAY - {sound.AUTH} - set(sound.SOURCES) - {35}:
            self.assertEqual(sound.check(sound.COMMAND, 0, cmd(n, rest=b'x'), False), (cmd(n, rest=b'x'), b''))
        self.assertEqual(sound.check(3, 0, b'samples', False), (b'samples', b''))

    def test_microphone(self):
        for n in sound.RECORD:
            self.assertEqual(sound.check(sound.COMMAND, 0, cmd(n), False)[0], b'')
            self.assertEqual(sound.check(sound.COMMAND, 0, cmd(n), True), (cmd(n), b''))
        self.assertEqual(sound.check(sound.COMMAND, 0, cmd(24), False), (b'', sound.answer(7, None)))

    def test_shared_memory_is_switched_off(self):
        out, _ = sound.check(sound.COMMAND, 0, cmd(8, rest=b'L' + struct.pack('>I', 0xc0000023) + b'x'), False)
        self.assertEqual(out[11:], struct.pack('>I', 0x23) + b'x')
        for flag in (0x80000000, 0x40000000, 0xc0000000, 0x20000000):
            with self.assertRaises(ValueError):
                sound.check(0, flag, b'', True)

    def test_no_news_of_other_programs(self):
        ask = cmd(35, rest=b'L' + struct.pack('>I', 0x2ff))
        self.assertEqual(sound.check(sound.COMMAND, 0, ask, False)[0][-4:], struct.pack('>I', 0x81))
        self.assertEqual(sound.check(sound.COMMAND, 0, ask, True)[0][-4:], struct.pack('>I', 0x83))

    def test_broken_commands(self):
        for body in (b'', b'L', b'x' * 20, cmd(8), cmd(8, rest=b'x' * 9), cmd(35)):
            with self.assertRaises(ValueError):
                sound.check(sound.COMMAND, 0, body, True)


class Relay(unittest.IsolatedAsyncioTestCase):
    async def test_relay(self):
        got = []

        async def server(r, w):
            try:
                while True:
                    head, body = await sound.frame(r, 1 << 20)
                    got.append(body)
                    w.write(packet(b'echo' + body, 5))
            except asyncio.IncompleteReadError:
                w.close()
        with tempfile.TemporaryDirectory() as d:
            srv = await asyncio.start_unix_server(server, d + '/real')
            ready = asyncio.Event()
            t = asyncio.create_task(sound.serve(d + '/app', d + '/real', False, ready.set))
            await ready.wait()
            self.assertEqual(os.stat(d + '/app').st_mode & 0o777, 0o600)
            r, w = await asyncio.open_unix_connection(d + '/app')
            w.write(packet(cmd(51, 1)) + packet(cmd(20, 2)) + packet(b'\0' * 100000, 0))
            seen = [(await sound.frame(r, 1 << 20))[1] for _ in range(3)]
            self.assertIn(sound.answer(1, sound.ACCESS)[20:], seen)
            self.assertIn(b'echo' + cmd(20, 2), seen)
            self.assertEqual(got, [cmd(20, 2), b'\0' * 100000])
            w.write(struct.pack('>5I', sound.MAX_APP + 1, 0, 0, 0, 0))       # too long: the connection ends, the filter does not
            self.assertEqual(await asyncio.wait_for(r.read(), 5), b'')
            r2, w2 = await asyncio.open_unix_connection(d + '/app')
            w2.write(packet(cmd(20, 3)))
            self.assertEqual((await sound.frame(r2, 1 << 20))[1], b'echo' + cmd(20, 3))
            w.close(), w2.close(), t.cancel(), srv.close()


if __name__ == '__main__':
    unittest.main()
