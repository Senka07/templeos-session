#!/usr/bin/env python3
"""The Network window: opened by clicking NET on the status line.

Says whether there is internet, and for each network device (cable, Wi-Fi...)
the connection, the address and, on Wi-Fi, the network and the signal. The
links open NetworkManager's own tools to change anything: the connection
editor, if installed, or nmtui in the session's terminal; with a Wi-Fi card
there is also a link to turn the radio on and off. Esc closes.

Everything comes from nmcli, read again every 2 s while the window is open.
"""
import os, re, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import popup
from popup import text, ref, cut
from text import BLUE, RED, GREEN, BROWN, PURPLE, LTBLUE

KINDS = {'ethernet': 'Cable', 'wifi': 'Wi-Fi', 'gsm': 'Mobile', 'bt': 'Bluetooth',
         'wireguard': 'WireGuard', 'vpn': 'VPN', 'tun': 'Tunnel', 'bridge': 'Bridge'}

def nmcli(*args):
    try:
        return subprocess.run(['nmcli', '-t', *args], capture_output=True, text=True,
                              timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''

def fields(line):
    """nmcli -t separates with ':' and writes a ':' inside a value as '\\:'."""
    return [f.replace('\\:', ':') for f in re.split(r'(?<!\\):', line)]

class Network(popup.Popup):
    TITLE, COLS, REFRESH_S = 'Network', 46, 2

    def lines(self):
        if not shutil.which('nmcli'):
            return [[], [text(' nmcli was not found (NetworkManager).', RED)]]
        general = fields(nmcli('-f', 'STATE,CONNECTIVITY', 'general').strip())
        state, conn = (general + ['', ''])[:2]
        if conn == 'full':
            head = text(' Connected, the internet works.', GREEN)
        elif state.startswith('connected') or conn in ('limited', 'portal'):
            head = text(' Connected, but no internet.' if conn != 'portal'
                        else ' Connected: the network wants a login page.', BROWN)
        elif state == 'connecting':
            head = text(' Connecting...', BROWN)
        else:
            head = text(' No connection.', RED)
        out = [[], [head]]
        wifi_card = False
        for line in nmcli('-f', 'DEVICE,TYPE,STATE,CONNECTION', 'device').splitlines():
            dev, kind, st, name = (fields(line) + [''] * 4)[:4]
            if kind in ('loopback', 'wifi-p2p') or st.startswith('unmanaged'):
                continue
            wifi_card |= kind == 'wifi'
            label = KINDS.get(kind, kind)
            out.append([])
            if st.startswith('connected'):
                extra = ''
                if kind == 'wifi':
                    for w in nmcli('-f', 'IN-USE,SSID,SIGNAL', 'device', 'wifi', 'list',
                                   'ifname', dev, '--rescan', 'no').splitlines():
                        f = fields(w)
                        if f[0] == '*' and len(f) >= 3:
                            name, extra = f[1] or name, '  %s%%' % f[2]
                out.append([text(' %s: ' % label, PURPLE),
                            text(cut(name, self.cols - len(label) - 5 - len(extra))), text(extra)])
                info = {}
                for l in nmcli('-f', 'IP4.ADDRESS,IP4.GATEWAY', 'device', 'show', dev).splitlines():
                    k, _, v = l.partition(':')
                    info.setdefault(k.split('[')[0], v)
                out.append([text('   %s  %s' % (dev, info.get('IP4.ADDRESS', 'no IPv4')), LTBLUE)])
                if info.get('IP4.GATEWAY'):
                    out.append([text('   gateway %s' % info['IP4.GATEWAY'], LTBLUE)])
            else:
                out.append([text(' %s: ' % label, PURPLE), text(st, LTBLUE)])
                out.append([text('   ' + dev, LTBLUE)])
        out.append([])
        links = [text(' ')]
        if shutil.which('nm-connection-editor'):
            links += [ref('Edit connections', lambda: self.start(['nm-connection-editor'])),
                      text('  ')]
        if shutil.which('nmtui'):
            links += [ref('nmtui', self.nmtui), text('  ')]
        if wifi_card:
            on = nmcli('radio', 'wifi').strip() == 'enabled'
            links.append(ref('Wi-Fi off' if on else 'Wi-Fi on',
                             lambda: (self.start(['nmcli', 'radio', 'wifi', 'off' if on else 'on']),
                                      self.soon())))
        if len(links) > 1:
            out.append(links)
        return out

    def start(self, cmd):
        subprocess.Popen(cmd, start_new_session=True, stderr=subprocess.DEVNULL)

    def nmtui(self):
        term = os.environ.get('TEMPLEOS_TERM') or 'kitty'
        subprocess.Popen(term + ' nmtui', shell=True, start_new_session=True)
        self.destroy()

if __name__ == '__main__':
    popup.run('org.templeos.Network', Network)
