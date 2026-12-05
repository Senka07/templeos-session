"""Teclas de volume e de midia da sessao TempleOS.

Numa sessao XFCE quem atende essas teclas e o plugin de volume do painel (e o
xfce4-volumed). Aqui nao tem painel, entao o atalhos.py pega as teclas e chama
isto. O original nao tem nada parecido: o som dele e o alto-falante do PC, com
Ctrl+Alt+M para calar. O aviso de volume e uma notificacao comum, desenhada
pelo avisos.py, com o hint "value" virando uma barra de blocos.

Volume pelo wpctl (PipeWire), no dispositivo padrao, ate 100%. Tocar, pausar e
pular falam MPRIS (org.mpris.MediaPlayer2.*) com o player que esta tocando, ou
com o primeiro que achar. Os players podem estar no D-Bus proprio da sessao ou
no do usuario, conforme quem os abriu, e por isso a busca olha os dois.
"""
import os, subprocess, sys
import gi
from gi.repository import Gio, GLib

PASSO = 5          # % por aperto; com Shift, 1
SAIDA, ENTRADA = '@DEFAULT_AUDIO_SINK@', '@DEFAULT_AUDIO_SOURCE@'
AVISO_MS = 1500
_aviso = {'id': 0}

def wpctl(*args):
    try:
        return subprocess.run(['wpctl', *args], capture_output=True, text=True,
                              timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        print('midia: wpctl', e, file=sys.stderr)
        return ''

def le_volume(alvo):
    """'Volume: 0.45 [MUTED]' -> (45, True). None se o wpctl nao respondeu."""
    partes = wpctl('get-volume', alvo).split()
    if len(partes) < 2:
        return None
    try:
        return round(float(partes[1]) * 100), '[MUTED]' in partes
    except ValueError:
        return None

def avisa(titulo, valor=None):
    hints = {'transient': GLib.Variant('b', True)}
    if valor is not None:
        hints['value'] = GLib.Variant('i', valor)
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        r = bus.call_sync('org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                          'org.freedesktop.Notifications', 'Notify',
                          GLib.Variant('(susssasa{sv}i)', ('Volume', _aviso['id'], '', titulo,
                                                           '', [], hints, AVISO_MS)),
                          GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 1000)
        _aviso['id'] = r.unpack()[0]
    except GLib.Error as e:
        print('midia: aviso', e.message, file=sys.stderr)

def mostra_saida():
    v = le_volume(SAIDA)
    if v:
        pct, mudo = v
        avisa('Volume %d%%%s' % (pct, ' (muted)' if mudo else ''), pct)

def volume(sinal, fino=False):
    passo = 1 if fino else PASSO
    wpctl('set-mute', SAIDA, '0')  # mexer no volume tira do mudo, como no XFCE
    wpctl('set-volume', '-l', '1.0', SAIDA, '%d%%%s' % (passo, '+' if sinal > 0 else '-'))
    mostra_saida()

def mudo():
    wpctl('set-mute', SAIDA, 'toggle')
    mostra_saida()

def mudo_microfone():
    wpctl('set-mute', ENTRADA, 'toggle')
    v = le_volume(ENTRADA)
    if v:
        avisa('Microphone muted' if v[1] else 'Microphone on %d%%' % v[0])

# ---------------------------------------------------------------- MPRIS
def barramentos():
    vistos = []
    try:
        vistos.append(Gio.bus_get_sync(Gio.BusType.SESSION))
    except GLib.Error:
        pass
    run = os.environ.get('XDG_RUNTIME_DIR')
    sessao = os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(',')[0]
    if run and os.path.exists(os.path.join(run, 'bus')):
        end = 'unix:path=' + os.path.join(run, 'bus')
        if end != sessao:
            try:
                vistos.append(Gio.DBusConnection.new_for_address_sync(
                    end, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                    Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None))
            except GLib.Error:
                pass
    return vistos

def _chama(bus, nome, metodo, params=None, tipo=None, interface='org.mpris.MediaPlayer2.Player'):
    return bus.call_sync(nome, '/org/mpris/MediaPlayer2', interface, metodo, params,
                         tipo, Gio.DBusCallFlags.NONE, 500)

def player():
    """(barramento, nome) do player tocando; senao do pausado; senao o primeiro."""
    achados = []
    for bus in barramentos():
        try:
            nomes = bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
                                  'org.freedesktop.DBus', 'ListNames', None,
                                  GLib.VariantType('(as)'), Gio.DBusCallFlags.NONE,
                                  500).unpack()[0]
        except GLib.Error:
            continue
        for nome in sorted(n for n in nomes if n.startswith('org.mpris.MediaPlayer2.')):
            try:
                st = _chama(bus, nome, 'Get',
                            GLib.Variant('(ss)', ('org.mpris.MediaPlayer2.Player',
                                                  'PlaybackStatus')),
                            GLib.VariantType('(v)'),
                            'org.freedesktop.DBus.Properties').unpack()[0]
            except GLib.Error:
                continue
            achados.append(({'Playing': 0, 'Paused': 1}.get(st, 2), bus, nome))
    if not achados:
        return None
    achados.sort(key=lambda a: a[0])
    return achados[0][1:]

def mpris(metodo):
    p = player()
    if p:
        try:
            _chama(*p, metodo)
        except GLib.Error as e:
            print('midia: %s %s' % (metodo, e.message), file=sys.stderr)
