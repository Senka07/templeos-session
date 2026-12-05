"""Bandeja do sistema na linha de status do topo (desenhada pelo fundo.py).

O TempleOS nao tem bandeja: e um programa por vez, sem nada rodando escondido.
Mas aqui rodam Steam, Discord, OBS, applet de rede, e sem bandeja eles ficam
sem icone, ou somem de vez ao fechar a janela. Dois protocolos convivem:

StatusNotifierItem (SNI), o atual. A sessao e o org.kde.StatusNotifierWatcher
do D-Bus (o "cartorio" onde os apps registram o icone) e tambem o host que os
mostra. O app manda o icone como dados (IconPixmap) ou nome (IconName), e por
isso da para desenha-lo como o resto da sessao: 16x16 pixels, cada um levado a
cor mais proxima das 16 da paleta, sem meio-tom; o que for mais transparente
que opaco vira o azul da linha de status. O menu (com.canonical.dbusmenu) vira
um documento DolDoc: um item por linha, submenu abre no lugar com "<<" para
voltar. Botao esquerdo chama Activate (ou o menu, se o app so tem menu), o do
meio SecondaryActivate, o direito o menu; a roda manda Scroll. Item em
NeedsAttention pisca como o Blink() do original; Passive some.

XEMBED (_NET_SYSTEM_TRAY_S0), o antigo, de Wine e GtkStatusIcon: o app manda
uma janela X que a bandeja adota (Gtk.Socket). Quem desenha e o proprio app,
entao esses ficam com as cores dele.

Atende no D-Bus da sessao e no do usuario (os apps abertos de fora da sessao
falam neste), como o avisos.py. TEMPLEOS_BANDEJA=0 desliga tudo;
TEMPLEOS_BANDEJA_CORES=0 deixa os icones SNI com as cores originais.
"""
import ctypes, os, sys, time
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib
import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11
from texto import C, PALETA, BLUE, LTBLUE, LTGRAY, RED, WHITE, rgb, escreve, para_glifos

LIGADA = os.environ.get('TEMPLEOS_BANDEJA', '1') != '0'
QUANTIZA = os.environ.get('TEMPLEOS_BANDEJA_CORES', '1') != '0'
LADO = C   # um icone por celula da linha de status (16 px)

WATCHER = 'org.kde.StatusNotifierWatcher'
WATCHER_CAMINHO = '/StatusNotifierWatcher'
ITEM = 'org.kde.StatusNotifierItem'
WATCHER_XML = '''<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
  <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
  <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
  <property name="ProtocolVersion" type="i" access="read"/>
  <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
  <signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
  <signal name="StatusNotifierHostRegistered"/>
  <signal name="StatusNotifierHostUnregistered"/>
</interface></node>'''

# ---------------------------------------------------------------- icones
_CORES = [tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) for h in PALETA]

def _mais_proxima(r, g, b):
    # O azul do fundo fica de fora: um pixel azul sumiria na linha de status.
    melhor, dist = 0, None
    for i, (cr, cg, cb) in enumerate(_CORES):
        if i == BLUE:
            continue
        # pesos aproximados da sensibilidade do olho (o verde pesa mais)
        d = 3 * (r - cr) ** 2 + 4 * (g - cg) ** 2 + 2 * (b - cb) ** 2
        if dist is None or d < dist:
            melhor, dist = i, d
    return _CORES[melhor]

def superficie(pb):
    """Pixbuf qualquer -> superficie cairo LADOxLADO, na paleta se QUANTIZA."""
    if pb.get_width() != LADO or pb.get_height() != LADO:
        pb = pb.scale_simple(LADO, LADO, GdkPixbuf.InterpType.HYPER)
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    px, passo = pb.get_pixels(), pb.get_rowstride()
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, LADO, LADO)
    buf, stride = s.get_data(), s.get_stride()
    for y in range(LADO):
        for x in range(LADO):
            o = y * passo + x * 4
            r, g, b, a = px[o:o + 4]
            d = y * stride + x * 4
            if QUANTIZA:
                if a < 128:
                    continue  # fica transparente: aparece o azul da linha
                r, g, b = _mais_proxima(r, g, b)
                a = 255
            else:  # ARGB32 do cairo e pre-multiplicado
                r, g, b = r * a // 255, g * a // 255, b * a // 255
            buf[d:d + 4] = bytes((b, g, r, a))
    s.mark_dirty()
    return s

def de_pixmap(lista):
    """IconPixmap a(iiay), ARGB32 em ordem de rede: o menor que tenha >= LADO."""
    lista = [(w, h, bytes(d)) for w, h, d in lista if w > 0 and h > 0 and len(d) >= w * h * 4]
    if not lista:
        return None
    lista.sort(key=lambda t: (t[0] < LADO, abs(t[0] - LADO)))
    w, h, d = lista[0]
    rgba = bytearray(w * h * 4)
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = d[1::4], d[2::4], d[3::4], d[0::4]
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgba)),
                                           GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4)

_caminhos_tema = set()
def de_nome(nome, caminho_tema=''):
    if not nome:
        return None
    try:
        if os.path.isabs(nome):
            return GdkPixbuf.Pixbuf.new_from_file_at_size(nome, LADO, LADO)
        tema = Gtk.IconTheme.get_default()
        if caminho_tema and caminho_tema not in _caminhos_tema:
            _caminhos_tema.add(caminho_tema)
            tema.append_search_path(caminho_tema)
        return tema.load_icon(nome, LADO, Gtk.IconLookupFlags.FORCE_SIZE)
    except GLib.Error:
        return None

def sem_mnemonico(s):
    # "_Quit" -> "Quit", "__" -> "_"
    return s.replace('__', '\0').replace('_', '').replace('\0', '_')

# ---------------------------------------------------------------- item SNI
class Item:
    def __init__(self, bandeja, con, servico, caminho):
        self.bandeja, self.con, self.servico, self.caminho = bandeja, con, servico, caminho
        self.chave = servico + caminho
        self.props, self.icone, self.atencao = {}, None, None
        self.recarga = None
        self.assinatura = con.signal_subscribe(servico, ITEM, None, caminho, None,
                                               Gio.DBusSignalFlags.NONE, self.sinal)
        self.vigia = Gio.bus_watch_name_on_connection(
            con, servico, Gio.BusNameWatcherFlags.NONE, None,
            lambda *_: bandeja.remove(self))
        self.carrega()

    def solta(self):
        self.con.signal_unsubscribe(self.assinatura)
        Gio.bus_unwatch_name(self.vigia)

    def sinal(self, *_):
        # NewIcon, NewStatus...: relê tudo, uma vez por rajada
        if not self.recarga:
            self.recarga = GLib.timeout_add(100, self.carrega)

    def carrega(self):
        self.recarga = None
        self.con.call(self.servico, self.caminho, 'org.freedesktop.DBus.Properties', 'GetAll',
                      GLib.Variant('(s)', (ITEM,)), GLib.VariantType('(a{sv})'),
                      Gio.DBusCallFlags.NONE, 2000, None, self.carregou)
        return False

    def carregou(self, con, res):
        try:
            self.props = con.call_finish(res).unpack()[0]
        except GLib.Error as e:
            print('bandeja: %s: %s' % (self.chave, e.message), file=sys.stderr)
            return
        p = self.props
        tema = p.get('IconThemePath', '')
        self.icone = self._icone(p.get('IconPixmap'), p.get('IconName'), tema)
        self.atencao = self._icone(p.get('AttentionIconPixmap'), p.get('AttentionIconName'), tema)
        self.bandeja.mudou()

    def _icone(self, pixmap, nome, tema):
        pb = (pixmap and de_pixmap(pixmap)) or de_nome(nome, tema)
        return superficie(pb) if pb else None

    def visivel(self):
        return self.props.get('Status', 'Active') != 'Passive' and (self.icone or self.atencao)

    def desenho(self):
        if self.props.get('Status') == 'NeedsAttention':
            # Blink() de Kernel/KMisc.HC: alterna a 2,5 Hz
            if int(time.monotonic() * 5) & 1:
                return self.atencao or None
            return self.icone or self.atencao
        return self.icone

    def titulo(self):
        dica = self.props.get('ToolTip')
        if dica and len(dica) >= 3 and dica[2]:
            return dica[2]
        return self.props.get('Title') or self.props.get('Id') or ''

    def chama(self, metodo, params, ao_falhar=None):
        def fim(con, res):
            try:
                con.call_finish(res)
            except GLib.Error as e:
                if ao_falhar:
                    ao_falhar()
                else:
                    print('bandeja: %s %s: %s' % (self.chave, metodo, e.message), file=sys.stderr)
        self.con.call(self.servico, self.caminho, ITEM, metodo, params, None,
                      Gio.DBusCallFlags.NONE, 2000, None, fim)

    def clique(self, botao, x, y):
        tem_menu = bool(self.props.get('Menu'))
        if botao == 1:
            if self.props.get('ItemIsMenu') and tem_menu:
                self.menu(x, y)
            else:  # quem nao implementa Activate (ayatana, por exemplo) mostra o menu
                self.chama('Activate', GLib.Variant('(ii)', (x, y)),
                           (lambda: self.menu(x, y)) if tem_menu else None)
        elif botao == 2:
            self.chama('SecondaryActivate', GLib.Variant('(ii)', (x, y)))
        elif botao == 3:
            if tem_menu:
                self.menu(x, y)
            else:
                self.chama('ContextMenu', GLib.Variant('(ii)', (x, y)))

    def rola(self, delta, orientacao='vertical'):
        self.chama('Scroll', GLib.Variant('(is)', (delta, orientacao)))

    def menu(self, x, y):
        Menu(self.con, self.servico, self.props['Menu'], x, y)

# ---------------------------------------------------------------- menu DolDoc
H, V, SE, SD, IE, ID = '\x02', '\x04', '\x06', '\x08', '\x0a', '\x0c'
MAX_TEXTO = 40   # colunas; a Steam poe o nome dos jogos recentes no menu

def no_de(v):
    """(id, props, filhos) do GetLayout, com os filhos ja desempacotados."""
    ident, props, filhos = v
    return ident, props, [no_de(f) for f in filhos]

class Menu(Gtk.Window):
    """Menu de um item da bandeja: documento com moldura, um item por linha."""
    aberto = None

    def __init__(self, con, servico, caminho, x, y):
        super().__init__(type=Gtk.WindowType.POPUP)
        if Menu.aberto:
            Menu.aberto.destroy()
        Menu.aberto = self
        self.con, self.servico, self.caminho = con, servico, caminho
        self.ancora = (x, y)
        self.pilha, self.linhas, self.sobre = [], [], -1
        self.set_type_hint(Gdk.WindowTypeHint.POPUP_MENU)
        self.set_app_paintable(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw', self.desenha)
        self.connect('button-press-event', self.clique)
        self.connect('motion-notify-event', self.move_ponteiro)
        self.connect('leave-notify-event', lambda *_: self.marca(-1))
        self.connect('key-press-event', self.tecla)
        self.connect('map-event', self.prende)
        self.connect('destroy', self.fechou)
        self.abre(0)

    def chama(self, metodo, params, tipo=None):
        return self.con.call_sync(self.servico, self.caminho, 'com.canonical.dbusmenu', metodo,
                                  params, tipo, Gio.DBusCallFlags.NONE, 1000, None)

    def abre(self, pai):
        """Mostra os filhos do no `pai` (0 e a raiz)."""
        try:
            # Electron e outros so montam o menu ao ouvir AboutToShow
            self.chama('AboutToShow', GLib.Variant('(i)', (pai,)))
        except GLib.Error:
            pass
        try:
            _, layout = self.chama('GetLayout', GLib.Variant('(iias)', (pai, 1, [])),
                                   GLib.VariantType('(u(ia{sv}av))')).unpack()
        except GLib.Error as e:
            print('bandeja: menu: %s' % e.message, file=sys.stderr)
            self.destroy()
            return
        _, _, filhos = no_de(layout)
        self.no_atual = pai
        linhas = []
        if self.pilha:
            linhas.append(dict(t='<<', id=None, ativo=True, volta=True))
        for ident, p, _ in filhos:
            if not p.get('visible', True):
                continue
            if p.get('type') == 'separator':
                linhas.append(dict(t=None))
                continue
            t = para_glifos(sem_mnemonico(p.get('label', '')))
            if len(t) > MAX_TEXTO:
                t = t[:MAX_TEXTO - 3] + '...'
            marca = p.get('toggle-type', '')
            ligado = p.get('toggle-state', 0) == 1
            if marca == 'checkmark':
                t = ('[X] ' if ligado else '[ ] ') + t
            elif marca == 'radio':
                t = ('(*) ' if ligado else '( ) ') + t
            sub = p.get('children-display') == 'submenu'
            linhas.append(dict(t=t + (' >>' if sub else ''), id=ident,
                               ativo=p.get('enabled', True), sub=sub))
        if not linhas:
            linhas.append(dict(t='(empty)', id=None, ativo=False))
        self.linhas, self.sobre = linhas, -1
        self.cols = max(len(l['t'] or '') for l in linhas) + 4
        self.cols = max(self.cols, 12)
        self.posiciona()
        self.queue_draw()

    def posiciona(self):
        w, h = self.cols * C, (len(self.linhas) + 2) * C
        tela = self.get_screen()
        x = min(self.ancora[0], tela.get_width() - w)
        y = self.ancora[1]
        if y + h > tela.get_height():
            y = max(0, tela.get_height() - h)
        self.set_size_request(w, h)
        self.resize(w, h)
        self.move(max(0, x), y)
        self.show()

    def prende(self, *_):
        # Grab do ponteiro e do teclado: clique fora fecha, as setas andam.
        # owner_events falso: todo evento vem para o menu, mesmo o clique em
        # outra janela deste processo (o fundo), que senao iria para ela.
        seat = Gdk.Display.get_default().get_default_seat()
        seat.grab(self.get_window(), Gdk.SeatCapabilities.ALL, False, None, None, None)

    def fechou(self, *_):
        Gdk.Display.get_default().get_default_seat().ungrab()
        if Menu.aberto is self:
            Menu.aberto = None

    def desenha(self, _w, cr):
        cr.set_source_rgb(*rgb(WHITE)); cr.paint()
        n = len(self.linhas)
        escreve(cr, 0, 0, SE + H * (self.cols - 2) + SD, LTBLUE, WHITE)
        for i, l in enumerate(self.linhas):
            lin = i + 1
            escreve(cr, 0, lin, V, LTBLUE, WHITE)
            escreve(cr, self.cols - 1, lin, V, LTBLUE, WHITE)
            if l['t'] is None:
                escreve(cr, 1, lin, H * (self.cols - 2), LTBLUE, WHITE)
                continue
            t = (' ' + l['t']).ljust(self.cols - 2)
            if i == self.sobre and l['ativo']:
                escreve(cr, 1, lin, t, WHITE, BLUE)
            else:
                cor = (RED if l.get('volta') else BLUE) if l['ativo'] else LTGRAY
                escreve(cr, 1, lin, t, cor, WHITE)
        escreve(cr, 0, n + 1, IE + H * (self.cols - 2) + ID, LTBLUE, WHITE)
        return True

    def linha_em(self, ev):
        lin = int(ev.y // C) - 1
        if 0 <= ev.x < self.cols * C and 0 <= lin < len(self.linhas):
            return lin
        return -1

    def marca(self, i):
        if i != self.sobre:
            self.sobre = i
            self.queue_draw()

    def move_ponteiro(self, _w, ev):
        self.marca(self.linha_em(ev))

    def clique(self, _w, ev):
        i = self.linha_em(ev)
        if i < 0:   # fora do menu (o grab manda para ca)
            self.destroy()
        else:
            self.escolhe(i, ev.time)
        return True

    def escolhe(self, i, tempo=0):
        l = self.linhas[i]
        if l['t'] is None or not l['ativo']:
            return
        if l.get('volta'):
            self.abre(self.pilha.pop())
        elif l.get('sub'):
            self.pilha.append(self.no_atual)
            self.abre(l['id'])
        else:
            try:
                self.chama('Event', GLib.Variant('(isvu)', (l['id'], 'clicked',
                                                           GLib.Variant('i', 0), tempo)))
            except GLib.Error as e:
                print('bandeja: menu: %s' % e.message, file=sys.stderr)
            self.destroy()

    def tecla(self, _w, ev):
        k = ev.keyval
        validas = [i for i, l in enumerate(self.linhas) if l['t'] is not None and l['ativo']]
        if k == Gdk.KEY_Escape:
            if self.pilha:
                self.abre(self.pilha.pop())
            else:
                self.destroy()
        elif k in (Gdk.KEY_Down, Gdk.KEY_Up) and validas:
            if self.sobre not in validas:
                self.marca(validas[0] if k == Gdk.KEY_Down else validas[-1])
            else:
                j = validas.index(self.sobre) + (1 if k == Gdk.KEY_Down else -1)
                self.marca(validas[j % len(validas)])
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space) and self.sobre >= 0:
            self.escolhe(self.sobre, ev.time)
        return True

# ---------------------------------------------------------------- watcher
class Bandeja:
    def __init__(self, ao_mudar, recipiente):
        """ao_mudar(): redesenhar a linha; recipiente: Gtk.Fixed dos icones XEMBED."""
        self.ao_mudar, self.recipiente = ao_mudar, recipiente
        self.itens, self.xembed = [], []   # Item; (xid, Gtk.Socket)
        self.conexoes = []
        self.no = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML).interfaces[0]
        if not LIGADA:
            return
        try:
            self.liga(Gio.bus_get_sync(Gio.BusType.SESSION))
        except GLib.Error as e:
            print('bandeja: sem D-Bus da sessao:', e.message, file=sys.stderr)
        end = self.endereco_usuario()
        if end:
            Gio.DBusConnection.new_for_address(
                end, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None, self.ligou_usuario)
        self.liga_xembed()

    @staticmethod
    def endereco_usuario():
        """Como no avisos.py: TEMPLEOS_BARRAMENTO_USUARIO troca o endereco, 0 desliga."""
        end = os.environ.get('TEMPLEOS_BARRAMENTO_USUARIO')
        if end is None:
            run = os.environ.get('XDG_RUNTIME_DIR')
            if not run or not os.path.exists(os.path.join(run, 'bus')):
                return None
            end = 'unix:path=' + os.path.join(run, 'bus')
        if end in ('', '0'):
            return None
        if os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(',')[0] == end.split(',')[0]:
            return None
        return end

    def ligou_usuario(self, _fonte, res):
        try:
            self.liga(Gio.DBusConnection.new_for_address_finish(res))
        except GLib.Error as e:
            print('bandeja: sem D-Bus do usuario:', e.message, file=sys.stderr)

    def liga(self, con):
        self.conexoes.append(con)
        con.register_object(WATCHER_CAMINHO, self.no, self.chamada, self.propriedade, None)
        Gio.bus_own_name_on_connection(con, WATCHER, Gio.BusNameOwnerFlags.NONE,
                                       lambda c, n: self.emite(c, 'StatusNotifierHostRegistered', None),
                                       lambda c, n: print('bandeja: %s ja tem dono' % WATCHER,
                                                          file=sys.stderr))
        Gio.bus_own_name_on_connection(con, 'org.kde.StatusNotifierHost-%d' % os.getpid(),
                                       Gio.BusNameOwnerFlags.NONE, None, None)

    def emite(self, con, sinal, valor):
        if con and not con.is_closed():
            con.emit_signal(None, WATCHER_CAMINHO, WATCHER, sinal, valor)

    def chamada(self, con, remetente, _cam, _int, metodo, params, inv):
        if metodo == 'RegisterStatusNotifierItem':
            arg = params.unpack()[0]
            # Uns mandam o nome no barramento (caminho padrao), outros so o
            # caminho do objeto (ayatana, Electron): ai o servico e quem chamou.
            if arg.startswith('/'):
                servico, caminho = remetente, arg
            else:
                servico, caminho = arg, '/StatusNotifierItem'
            if not any(i.con is con and i.chave == servico + caminho for i in self.itens):
                item = Item(self, con, servico, caminho)
                self.itens.append(item)
                self.emite(con, 'StatusNotifierItemRegistered', GLib.Variant('(s)', (item.chave,)))
            inv.return_value(None)
        elif metodo == 'RegisterStatusNotifierHost':
            inv.return_value(None)
        else:
            inv.return_dbus_error('org.freedesktop.DBus.Error.UnknownMethod', metodo)

    def propriedade(self, con, _rem, _cam, _int, nome):
        if nome == 'RegisteredStatusNotifierItems':
            return GLib.Variant('as', [i.chave for i in self.itens if i.con is con])
        if nome == 'IsStatusNotifierHostRegistered':
            return GLib.Variant('b', True)
        if nome == 'ProtocolVersion':
            return GLib.Variant('i', 0)
        return None

    def remove(self, item):
        if item in self.itens:
            self.itens.remove(item)
            item.solta()
            self.emite(item.con, 'StatusNotifierItemUnregistered', GLib.Variant('(s)', (item.chave,)))
            self.mudou()

    def mudou(self):
        self.ao_mudar()

    # ------------------------------------------------------------ XEMBED
    def liga_xembed(self):
        """Gerente da bandeja antiga: dono da selecao _NET_SYSTEM_TRAY_S0."""
        dpy = x11.DPY
        self.gerente = x11.x11.XCreateSimpleWindow(dpy, x11.RAIZ, -1, -1, 1, 1, 0, 0, 0)
        x11.define_cardinais(self.gerente, '_NET_SYSTEM_TRAY_ORIENTATION', [0])
        sel = x11.atomo('_NET_SYSTEM_TRAY_S0')
        x11.x11.XSetSelectionOwner(dpy, sel, self.gerente, 0)
        if x11.x11.XGetSelectionOwner(dpy, sel) != self.gerente:
            print('bandeja: outra bandeja XEMBED ja esta rodando', file=sys.stderr)
            return
        # MANAGER na raiz: quem esperava uma bandeja se encaixa agora
        ev = x11.XEvent()
        ev.xclient.type = x11.CLIENTMESSAGE
        ev.xclient.send_event = 1
        ev.xclient.window = x11.RAIZ
        ev.xclient.message_type = x11.atomo('MANAGER')
        ev.xclient.format = 32
        ev.xclient.data[0], ev.xclient.data[1], ev.xclient.data[2] = 0, sel, self.gerente
        x11.x11.XSendEvent(dpy, x11.RAIZ, False, 1 << 17, ctypes.byref(ev))  # StructureNotify
        x11.x11.XFlush(dpy)
        GLib.io_add_watch(x11.x11.XConnectionNumber(dpy), GLib.IO_IN, self.eventos_x)

    def eventos_x(self, *_):
        """Le a fila do X. Chamado pelo fd e tambem a cada quadro do topo: a Xlib
        pode ter puxado eventos para a fila no meio de outra chamada."""
        ev = x11.XEvent()
        while x11.x11.XPending(x11.DPY):
            x11.x11.XNextEvent(x11.DPY, ctypes.byref(ev))
            c = ev.xclient
            if (ev.type == x11.CLIENTMESSAGE and c.window == getattr(self, 'gerente', 0)
                    and c.message_type == x11.atomo('_NET_SYSTEM_TRAY_OPCODE')
                    and c.data[1] == 0):   # SYSTEM_TRAY_REQUEST_DOCK
                self.adota(c.data[2] & 0xFFFFFFFF)
        return True

    def adota(self, xid):
        if any(x == xid for x, _ in self.xembed):
            return
        s = Gtk.Socket()
        s.set_size_request(LADO, LADO)
        s.connect('realize', lambda w: w.get_window().set_background_rgba(Gdk.RGBA(*rgb(BLUE), 1)))
        s.connect('plug-removed', self.saiu)
        self.recipiente.put(s, 0, 0)
        s.show()
        s.add_id(xid)
        self.xembed.append((xid, s))
        self.mudou()

    def saiu(self, s):
        self.xembed = [(x, o) for x, o in self.xembed if o is not s]
        self.mudou()
        return False   # o Gtk.Socket se destroi

    # ------------------------------------------------------------ para o topo
    def visiveis(self):
        """Itens na ordem da linha: SNI visiveis, depois os XEMBED."""
        return [i for i in self.itens if i.visivel()] + [s for _, s in self.xembed]
