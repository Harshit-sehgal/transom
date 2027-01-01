"""Translate typed XDG appearance preferences for the Wine theme helper."""
import os

GROUP = 'org.freedesktop.appearance'


def accent(value):
    # The settings portal uses negative values to indicate no accent preference.
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        return None
    if not all(type(c) in (int, float) and 0 <= c <= 1 for c in value):
        return None
    return ''.join(f'{int(c * 255 + .5):02x}' for c in value)


def read():
    if not os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        return None
    try:
        from gi.repository import Gio, GLib
    except (ImportError, ValueError):
        return None
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        result = bus.call_sync('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
                               'org.freedesktop.portal.Settings', 'ReadAll', GLib.Variant('(as)', ([GROUP],)),
                               GLib.VariantType.new('(a{sa{sv}})'), Gio.DBusCallFlags.NONE, 1500, None)
        values = result.unpack()[0].get(GROUP, {})
        scheme = values.get('color-scheme')
        return (scheme if type(scheme) is int and scheme in (0, 1, 2) else None,
                accent(values.get('accent-color')))
    except (GLib.Error, OSError):
        return None
