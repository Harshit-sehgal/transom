"""App-level StatusNotifierItem and balloon notifications for the host session."""
import html
import time

WATCHER = 'org.kde.StatusNotifierWatcher'
ITEM = 'org.kde.StatusNotifierItem'
PATH = '/StatusNotifierItem'
NOTIFY = 'org.freedesktop.Notifications'
XML = f'''<node><interface name="{ITEM}">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <signal name="NewStatus"><arg type="s"/></signal>
  <signal name="NewTitle"/>
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
</interface></node>'''


def label(raw):
    value = raw.decode('utf-16le', 'replace').split('\0', 1)[0]
    return ' '.join(c for c in value.split() if c.isprintable())


class Status:
    def __init__(self, app, bus, desktop_id, icon, read, send):
        from gi.repository import Gio, GLib
        self.app, self.bus, self.read, self.send = app, bus, read, send
        self.desktop_id, self.icon = desktop_id, icon
        self.registration = self.watcher = self.notice = None
        self.notice_waiting = False
        self.enabled = app.conf.get('notifications') is not False
        self.next_notice = self.next_action = 0
        self.title, self.state = app.name, 'Passive'
        self.V, self.Gio, self.GLib = GLib.Variant, Gio, GLib
        self.notification = 0
        self.serial = 0
        if self.enabled:
            for signal in ('ActionInvoked', 'NotificationClosed'):
                bus.signal_subscribe(NOTIFY, NOTIFY, signal, '/org/freedesktop/Notifications', None,
                                     Gio.DBusSignalFlags.NONE, self.notification_event)

    def notified(self, bus, result, serial):
        try:
            ident, = bus.call_finish(result).unpack()
        except self.GLib.Error:
            return
        if self.serial == serial:
            self.notification = ident

    def notification_event(self, bus, sender, path, iface, signal, params):
        if params.get_type_string() != ('(us)' if signal == 'ActionInvoked' else '(uu)'):
            return
        ident, action = params.unpack()
        if not self.enabled or not ident or self.notification != ident:
            return
        if signal == 'NotificationClosed':
            self.notification = 0
        elif action == 'default' and self.state == 'Active' and time.monotonic() >= self.next_action:
            self.notification = 0
            self.next_action = time.monotonic() + .3
            self.send(self.app, 'wine explorer.exe /transom-activate')

    def register(self, *args):
        self.bus.call(WATCHER, '/StatusNotifierWatcher', WATCHER, 'RegisterStatusNotifierItem',
                      self.V('(s)', (PATH,)), None, self.Gio.DBusCallFlags.NONE, 2000, None)

    def prop(self, conn, sender, path, iface, name):
        if name == 'ItemIsMenu':
            return self.V('b', False)
        if name == 'Menu':
            return self.V('o', '/NO_DBUSMENU')
        return self.V('s', dict(Category='ApplicationStatus', Id=self.desktop_id, Title=self.title,
                                IconName=self.icon, Status=self.state)[name])

    def action(self, conn, sender, path, iface, method, params, invocation):
        if time.monotonic() >= self.next_action:
            self.next_action = time.monotonic() + .3
            if method in ('Activate', 'ContextMenu'):
                command = 'activate' if method == 'Activate' else 'context'
                self.send(self.app, 'wine explorer.exe /transom-' + command)
        invocation.return_value(None)

    def poll(self):
        data = self.read(self.app.dir, self.app.data / 'tray', 258)
        if data and len(data) == 258 and data[:2] in (b'\x01\0', b'\0\0'):
            state = 'Active' if data[0] else 'Passive'
            title = label(data[2:]) or self.app.name
            if state == 'Active' and not self.registration:
                iface = self.Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
                self.registration = self.bus.register_object(PATH, iface, self.action, self.prop, None)
                self.watcher = self.Gio.bus_watch_name_on_connection(self.bus, WATCHER, 0, self.register, None)
            if self.registration and (title, state) != (self.title, self.state):
                self.title, self.state = title, state
                self.bus.emit_signal(None, PATH, ITEM, 'NewStatus', self.V('(s)', (state,)))
                self.bus.emit_signal(None, PATH, ITEM, 'NewTitle', None)
        if not self.enabled or time.monotonic() < self.next_notice:
            return
        raw = self.read(self.app.dir, self.app.data / 'notice', 640)
        if not raw or len(raw) != 640 or raw == self.notice:
            self.notice_waiting = False
            return
        # Wine can publish the balloon while rewriting the tray snapshot.
        # Give the icon one poll to appear before sending a passive notice.
        if self.state != 'Active' and not self.notice_waiting:
            self.notice_waiting = True
            return
        self.notice_waiting = False
        self.notice = raw
        self.next_notice = time.monotonic() + 2
        title, body = label(raw[:128]), label(raw[128:])
        if body:
            self.serial += 1
            actions = ['default', 'Open'] if self.state == 'Active' else []
            params = self.V('(susssasa{sv}i)', (self.app.name, self.notification, self.icon,
                            self.app.name + (' — ' + title if title else ''), html.escape(body), actions,
                            {'desktop-entry': self.V('s', self.desktop_id)}, -1))
            self.bus.call(NOTIFY, '/org/freedesktop/Notifications', NOTIFY, 'Notify', params,
                          self.GLib.VariantType.new('(u)'), self.Gio.DBusCallFlags.NONE, 3000, None,
                          self.notified, self.serial)
