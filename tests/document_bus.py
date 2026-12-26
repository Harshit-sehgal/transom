"""A private D-Bus service for checking the Documents wire format without a FUSE mount."""
import os
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import documents

root = Path(sys.argv[1])
source = root / 'example.txt'
source.write_bytes(b'original')
destination = root / 'new é.txt'
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
loop = GLib.MainLoop()
requests = []
errors = []
xml = '''<node><interface name="org.freedesktop.portal.Documents">
<method name="GetMountPoint"><arg type="ay" direction="out"/></method>
<method name="AddFull">
<arg type="ah" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="as" direction="in"/><arg type="as" direction="out"/><arg type="a{sv}" direction="out"/>
</method>
<method name="AddNamedFull">
<arg type="h" direction="in"/><arg type="ay" direction="in"/><arg type="u" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="s" direction="out"/><arg type="a{sv}" direction="out"/>
</method>
<method name="Delete"><arg type="s" direction="in"/></method>
</interface></node>'''


def request(conn, sender, path, interface, method, params, invocation):
    try:
        args = params.unpack()
        if method == 'GetMountPoint':
            reply = GLib.Variant('(ay)', (os.fsencode(root) + b'\0',))
        elif method == 'Delete':
            requests.append((method, args[0]))
            reply = None
        else:
            handles = invocation.get_message().get_unix_fd_list()
            assert handles.get_length() == 1
            fd = handles.get(0)
            try:
                assert os.path.samefile(fd, source if method == 'AddFull' else root)
            finally:
                os.close(fd)
            flags, identity, rights = args[-3:]
            assert flags == 0 and rights == ['read', 'write']
            requests.append((method, identity))
            if method == 'AddFull':
                assert args[0] == [0]
                reply = GLib.Variant('(asa{sv})', (['first'], {}))
            else:
                assert args[0] == 0 and bytes(args[1]) == os.fsencode(destination.name) + b'\0'
                reply = GLib.Variant('(sa{sv})', ('second', {}))
        invocation.return_value(reply)
    except Exception as exc:
        errors.append(exc)
        invocation.return_dbus_error('org.transom.Error', 'unexpected request')


def client():
    try:
        view = documents.Documents(SimpleNamespace(conf={}), lambda path: False, None)
        assert view.identity.startswith('org.transom.session.')
        try:
            assert view.grant(source) == '/run/transom-documents/first/example.txt'
            assert view.grant(destination, save=True) == '/run/transom-documents/second/new é.txt'
        finally:
            view.close()
        assert requests == [('AddFull', view.identity), ('AddNamedFull', view.identity),
                            ('Delete', 'first'), ('Delete', 'second')]
    except Exception as exc:
        errors.append(exc)
    finally:
        loop.quit()


bus.register_object('/org/freedesktop/portal/documents', Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0],
                    request, None, None)
Gio.bus_own_name_on_connection(bus, documents.DOCS, 0, lambda *args: threading.Thread(target=client).start(), None)
loop.run()
if errors:
    raise errors[0]
