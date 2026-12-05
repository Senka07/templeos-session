#!/usr/bin/env python3
"""A bridge from org.freedesktop.systemd1 to the session's own D-Bus.

The session runs in `dbus-run-session` (see session.sh) so that xfconfd reads
its settings. systemd --user, however, is only on the user's bus
($XDG_RUNTIME_DIR/bus). Whoever looks for it on the session's bus gets
"Process org.freedesktop.systemd1 exited with status 1": dbus-daemon finds
the name's .service, which is a fake /bin/false, and tries to activate it.
It happens with `systemd-run --user --wait` (and --pty, --pipe, --shell),
`flatpak run` creating each app's scope, and any program that talks to
systemd over D-Bus.

This bridge owns the name on the session's bus and passes along:
  calls    the whole message (body, file descriptors, flags) goes to the
           real systemd, and the reply comes back to the caller;
  signals  everything systemd emits (JobRemoved, PropertiesChanged...) is
           emitted again here, which is what systemd-run --wait waits to hear.

One more account: with AddRef=true in StartTransientUnit (systemd-run --wait
uses it) the unit stays tied to whoever asked, so no one loses its result.
Whoever asked, for systemd, is the bridge, which lives the whole session. So
when the real client leaves the session's bus, the bridge calls UnrefUnit.

TEMPLEOS_USER_BUS changes the user bus's address.
"""
import os, sys
from gi.repository import Gio, GLib

NAME = 'org.freedesktop.systemd1'
MANAGER = '/org/freedesktop/systemd1'
MANAGER_IFACE = 'org.freedesktop.systemd1.Manager'

def user_address():
    addr = os.environ.get('TEMPLEOS_USER_BUS')
    if addr is None:
        run = os.environ.get('XDG_RUNTIME_DIR', '/run/user/%d' % os.getuid())
        addr = 'unix:path=' + os.path.join(run, 'bus')
    return addr if addr not in ('', '0') else None

def asks_addref(msg):
    """The unit's name, if the message is a StartTransientUnit with AddRef=true."""
    if msg.get_interface() != MANAGER_IFACE or msg.get_member() != 'StartTransientUnit':
        return None
    body = msg.get_body()
    if body is None or body.get_type_string() != '(ssa(sv)a(sa(sv)))':
        return None
    props = body.get_child_value(2)
    for i in range(props.n_children()):
        name, value = props.get_child_value(i).unpack()
        if name == 'AddRef' and value is True:
            return body.get_child_value(0).get_string()
    return None

class Bridge:
    def __init__(self, session, user):
        self.session, self.user = session, user
        self.refs = {}   # client's unique name on the session -> units with AddRef
        user.signal_subscribe(NAME, None, None, None, None, Gio.DBusSignalFlags.NONE,
                              self.signal)
        session.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus',
                                 'NameOwnerChanged', '/org/freedesktop/DBus', None,
                                 Gio.DBusSignalFlags.NONE, self.owner_changed)
        # The filter runs in GDBus's thread, before any handling: calls to the
        # bridge never get to become "UnknownMethod".
        session.add_filter(self.filter)
        user.connect('closed', self.closed)
        session.connect('closed', self.closed)

    def closed(self, *_):
        print('systemd-bridge: a bus closed, leaving', file=sys.stderr)
        os._exit(0)

    def filter(self, _con, msg, incoming):
        if incoming and msg.get_message_type() == Gio.DBusMessageType.METHOD_CALL:
            GLib.idle_add(self.forward, msg)
            return None
        return msg

    def forward(self, msg):
        out = Gio.DBusMessage.new_method_call(NAME, msg.get_path(), msg.get_interface(),
                                              msg.get_member())
        out.set_flags(msg.get_flags())
        body = msg.get_body()
        if body is not None:
            out.set_body(body)
        fds = msg.get_unix_fd_list()
        if fds is not None:
            out.set_unix_fd_list(fds)
        unit = asks_addref(msg)
        try:
            # no time limit: systemd-run --wait only gets the reply at the end
            self.user.send_message_with_reply(
                out, Gio.DBusSendMessageFlags.NONE, GLib.MAXINT32, None,
                self.replied, (msg, unit))
        except GLib.Error as e:
            self.error(msg, 'org.freedesktop.DBus.Error.Failed', e.message)
        return False

    def replied(self, con, res, data):
        msg, unit = data
        try:
            back = con.send_message_with_reply_finish(res)
        except GLib.Error as e:
            self.error(msg, 'org.freedesktop.DBus.Error.NoReply', e.message)
            return
        if msg.get_flags() & Gio.DBusMessageFlags.NO_REPLY_EXPECTED:
            return
        if back.get_message_type() == Gio.DBusMessageType.ERROR:
            body = back.get_body()
            text = body.get_child_value(0).get_string() if (
                body is not None and body.get_type_string().startswith('(s')) else ''
            self.error(msg, back.get_error_name(), text)
            return
        r = Gio.DBusMessage.new_method_reply(msg)
        body = back.get_body()
        if body is not None:
            r.set_body(body)
        if back.get_unix_fd_list() is not None:
            r.set_unix_fd_list(back.get_unix_fd_list())
        if unit:
            self.refs.setdefault(msg.get_sender(), set()).add(unit)
        self.send(r)

    def error(self, msg, name, text):
        if not msg.get_flags() & Gio.DBusMessageFlags.NO_REPLY_EXPECTED:
            self.send(Gio.DBusMessage.new_method_error_literal(msg, name, text))

    def send(self, r):
        try:
            self.session.send_message(r, Gio.DBusSendMessageFlags.NONE)
        except GLib.Error as e:
            print('systemd-bridge:', e.message, file=sys.stderr)

    def signal(self, _con, _sender, path, interface, member, params):
        try:
            self.session.emit_signal(None, path, interface, member, params)
        except GLib.Error as e:
            print('systemd-bridge:', e.message, file=sys.stderr)

    def owner_changed(self, _con, _sender, _path, _iface, _signal, params):
        name, _old, new = params.unpack()
        if new or name not in self.refs:
            return
        for unit in self.refs.pop(name):
            self.user.call(NAME, MANAGER, MANAGER_IFACE, 'UnrefUnit',
                           GLib.Variant('(s)', (unit,)), None,
                           Gio.DBusCallFlags.NONE, -1, None, None)

def main():
    addr = user_address()
    if not addr:
        return
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    if session.get_unique_name() is None:
        return
    # The same bus (the session without dbus-run-session): systemd is already there.
    if os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(',')[0] == addr.split(',')[0]:
        return
    try:
        user = Gio.DBusConnection.new_for_address_sync(
            addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    except GLib.Error as e:
        print('systemd-bridge: user bus:', e.message, file=sys.stderr)
        return
    Bridge(session, user)
    loop = GLib.MainLoop()
    Gio.bus_own_name_on_connection(session, NAME, Gio.BusNameOwnerFlags.NONE, None,
                                   lambda *_: loop.quit())
    loop.run()

if __name__ == '__main__':
    main()
