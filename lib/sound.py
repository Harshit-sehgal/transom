"""The sound server as a sandboxed app may see it.

The socket of PulseAudio (or of PipeWire in its place) gives any program that can reach it far more than sound: it can
load modules, which make the sound server create files and open network ports outside the sandbox, and it can listen to
the microphone. So the app gets this filter's socket. It passes on the commands that playing sound needs, and those for
recording when the app may use the microphone. Everything else is answered with "access denied".

The protocol: frames of five big-endian 32-bit numbers (length, channel, offset high, offset low, flags) and `length`
bytes. Channel 0xffffffff carries commands: 'L' command, 'L' tag, then arguments. Numbers are from PulseAudio's
native-common.h. Shared memory between the app and the server is switched off in the first command.
"""
import asyncio, os, struct

COMMAND, SHM = 0xffffffff, 0xff000000
MAX_APP, MAX_SERVER = 1 << 20, 16 << 20        # the longest frame: the app's are kept short, as 64 clients could fill the memory
ERROR, REPLY, AUTH, SUBSCRIBE, ACCESS, NO_ENTITY = 0, 2, 8, 35, 1, 5
EVENTS = 0x81            # news of the outputs and the server, not of other programs and their streams
# create, delete, drain, latency, cork, flush, trigger, name, prebuffer, buffer sizes, rate and properties of a playback
# stream; who is there (server, sinks, sources); statistics; notice of changes; the client's own name and properties
PLAY = {3, 4, 8, 9, 10, 11, 12, 13, 14, 20, 21, 22, 23, 24, 35, 41, 42, 43, 46, 60, 72, 74, 81, 82, 84, 85}
RECORD = {5, 6, 47, 57, 58, 59, 73, 75, 80, 83}
SOURCES = {11: NO_ENTITY, 23: NO_ENTITY, 24: None}      # without the microphone: there is none


def answer(tag, error):
    body = struct.pack('>cIcI', b'L', REPLY if error is None else ERROR, b'L', tag)
    body += b'' if error is None else struct.pack('>cI', b'L', error)
    return struct.pack('>5I', len(body), COMMAND, 0, 0, 0) + body


def check(channel, flags, body, microphone):
    """What to do with a frame of the app: (bytes for the server, bytes for the app). Raises ValueError for a broken one."""
    if flags & SHM:
        raise ValueError('shared memory')
    if channel != COMMAND:
        return body, b''
    if len(body) < 10 or body[0:1] != b'L' or body[5:6] != b'L':
        raise ValueError('not a command')
    command, tag = struct.unpack('>I', body[1:5])[0], struct.unpack('>I', body[6:10])[0]
    if not microphone and command in SOURCES:
        return b'', answer(tag, SOURCES[command])
    if command not in PLAY and not (microphone and command in RECORD):
        return b'', answer(tag, ACCESS)
    if command == AUTH:     # the protocol version; its high bits offer shared memory
        if len(body) < 15 or body[10:11] != b'L':
            raise ValueError('bad first command')
        body = body[:11] + struct.pack('>I', struct.unpack('>I', body[11:15])[0] & 0xffff) + body[15:]
    if command == SUBSCRIBE:
        if len(body) < 15 or body[10:11] != b'L':
            raise ValueError('bad subscribe command')
        mask = struct.unpack('>I', body[11:15])[0] & (EVENTS | (2 if microphone else 0))
        body = body[:11] + struct.pack('>I', mask) + body[15:]
    return body, b''


async def frame(reader, limit):
    head = struct.unpack('>5I', await reader.readexactly(20))
    if head[0] > limit:
        raise ValueError('frame too long')
    return head, await reader.readexactly(head[0])


async def serve(path, server, microphone, ready=None):
    count = 0

    async def client(app_r, app_w):
        nonlocal count
        writers = [app_w]
        count += 1
        try:
            if count > 64:
                return
            srv_r, srv_w = await asyncio.open_unix_connection(server)
            writers.append(srv_w)

            async def out():
                while True:
                    head, body = await frame(app_r, MAX_APP)
                    body, reply = check(head[1], head[4], body, microphone)
                    if reply:
                        app_w.write(reply)      # one write is one whole frame: the two directions cannot mix
                        await app_w.drain()
                    else:
                        srv_w.write(struct.pack('>5I', len(body), *head[1:]) + body)
                        await srv_w.drain()

            async def back():
                while True:
                    head, body = await frame(srv_r, MAX_SERVER)
                    app_w.write(struct.pack('>5I', *head) + body)
                    await app_w.drain()

            tasks = [asyncio.create_task(out()), asyncio.create_task(back())]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        except OSError:
            pass
        finally:
            count -= 1
            for w in writers:
                w.close()

    old = os.umask(0o177)
    try:
        listener = await asyncio.start_unix_server(client, path)
    finally:
        os.umask(old)
    if ready:
        ready()
    async with listener:
        await listener.serve_forever()
