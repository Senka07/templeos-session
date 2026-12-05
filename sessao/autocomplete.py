#!/usr/bin/env python3
"""AutoComplete do TempleOS para o terminal da sessao (Adam/AutoComplete/).

No original uma tarefa olha a palavra sob o cursor do documento em foco e
mostra, numa janela no canto (ACDocRst(51,13): coluna 51, linha 13), a
"Word:", ate 10 palavras conhecidas que comecam com ela (F01..F10, as mais
usadas primeiro) e 10 palavras do dicionario a partir dela, em ordem
alfabetica (0..9). Ctrl+F1..F10 e Ctrl+0..9 trocam a palavra pela escolhida;
Ctrl+Shift+0..9 mostram a definicao. Ctrl+Shift+F1..F10, que no original
pulam para o codigo-fonte da palavra, abrem aqui o arquivo, o script ou a man
page dela no leitor.

Aqui quem sabe a palavra e o zsh (sessao/autocomplete.zsh): a cada tecla ele
pergunta a este processo por um socket Unix, e o processo responde a lista e
mostra a janela, so enquanto aquele terminal esta em foco. As palavras
"conhecidas" sao as do historico do zsh (quantas vezes aparecem) e os nomes da
pasta atual. O dicionario e o do original (ACWords.DATA e ACDefs.DATA, o
Webster de 1913), lido do iso-extraida/; sem ele, /usr/share/dict/words, sem
definicoes.

Protocolo, uma linha por pedido, campos separados por TAB:
  Q janela pasta historico palavra  ->  F1..F10 (sep. 0x1F) 0x1E dic0..dic9
  D palavra                         ->  abre a definicao; responde "ok"
  E janela                          ->  esconde a janela (linha aceita)
  L alvo                            ->  abre o leitor em MP:nome ou LF:/arquivo
                                        (Ctrl+Shift+F1..F10, ver autocomplete.zsh)
"""
import bisect, collections, heapq, os, re, socket, struct, subprocess, sys
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, Gio, GLib

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import x11
from doc import Doc, trecho
from texto import C, RAIZ, BLUE, GREEN, PURPLE, RED, LTGRAY, WHITE, LTBLUE, rgb, escreve, para_glifos

N = 10                       # AC_FILLINS_NUM e ACD_FILLINS_NUM
LARGURA = 29                 # colunas: da 51 a 79 do original
DIC = os.path.join(RAIZ, 'iso-extraida', 'Adam', 'AutoComplete')
BLOCO = 0x4000               # ACD_BLK_SIZE
PALAVRA, DEF, PRON, CLASSE, EXTRA = 1, 2, 3, 4, 5   # ACD_*_CHAR
H, V, SE, SD, IE, ID = '\x02', '\x04', '\x06', '\x08', '\x0a', '\x0c'

def endereco():
    pasta = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
    tela = ''.join(c for c in os.environ.get('DISPLAY', '') if c.isalnum()) or 'x'
    return os.path.join(pasta, 'templeos-ac-%d-%s.sock' % (os.getuid(), tela))

# ---------------------------------------------------------------- dicionario
class Dicionario:
    def __init__(self):
        self.palavras, self.chaves, self.blocos = [], [], []
        arq = os.path.join(DIC, 'ACWords.DATA')
        if os.path.exists(arq):
            self.le_original(open(arq, 'rb').read())
        elif os.path.exists('/usr/share/dict/words'):
            ps = sorted({l.strip() for l in open('/usr/share/dict/words', errors='replace')
                         if l.strip()}, key=str.upper)
            self.palavras, self.blocos = ps, [None] * len(ps)
        self.chaves = [p.upper() for p in self.palavras]
        self.defs = os.path.join(DIC, 'ACDefs.DATA')

    def le_original(self, d):
        # ACDWordsLoad(): [0x01] palavra NUL bloco(U16), em ordem de StrICmp
        i, n = 0, len(d)
        while i < n:
            if d[i] == PALAVRA:
                i += 1
            fim = d.find(b'\0', i)
            if fim < 0:
                break
            if fim > i:
                self.palavras.append(d[i:fim].decode('latin1'))
                self.blocos.append(struct.unpack_from('<H', d, fim + 1)[0])
                i = fim + 3
            else:
                i += 3

    def a_partir(self, palavra):
        """ACDWordPtAt(): as N palavras a partir de onde `palavra` entraria."""
        if not palavra or not self.palavras:
            return []
        i = bisect.bisect_left(self.chaves, palavra.upper())
        return self.palavras[i:i + N]

    def definicao(self, palavra):
        """ACDDefsGet(): pronuncia, classe e definicoes, como linhas (cor, texto)."""
        try:
            i = self.palavras.index(palavra)
        except ValueError:
            return None
        bloco = self.blocos[i]
        if bloco is None or not os.path.exists(self.defs):
            return None
        with open(self.defs, 'rb') as f:
            f.seek(bloco * BLOCO)
            buf = f.read(2 * BLOCO)
        alvo = palavra.upper().encode('latin1', 'replace')
        # Todos os verbetes da palavra (o Webster tem um por sentido), em ordem
        linhas, n, p = [], 0, 0
        while True:
            p = buf.find(bytes([PALAVRA]), p)
            if p < 0:
                break
            fim = buf.find(b'\0', p + 1)
            if fim < 0:
                break
            prox = buf.find(bytes([PALAVRA]), fim)
            if buf[p + 1:fim].upper() == alvo:
                tipo = None
                if linhas:
                    linhas.append((BLUE, ''))
                for parte in re.split(rb'([\x02-\x05])', buf[fim + 1:prox if prox > 0 else len(buf)]):
                    if len(parte) == 1 and 2 <= parte[0] <= 5:
                        tipo = parte[0]
                        continue
                    t = parte.split(b'\0')[0].decode('latin1').strip()
                    if not t:
                        continue
                    if tipo == PRON:
                        linhas.append((PURPLE, t))
                    elif tipo == CLASSE:
                        linhas.append((GREEN, t))
                    elif tipo == DEF:
                        n += 1
                        linhas.append((BLUE, '%d. %s' % (n, t)))
                    else:
                        linhas.append((BLUE, t))
            elif linhas:
                break   # ja passou dos verbetes dela
            if prox < 0:
                break
            p = prox
        return linhas or None

# ---------------------------------------------------------------- palavras locais
PALAVRA_RE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.\-]*')

class Locais:
    """Palavras do historico do zsh (contadas) e da pasta atual."""
    def __init__(self):
        self.hist, self.hist_mtime, self.hist_arq = collections.Counter(), None, None
        self.pasta, self.pasta_mtime, self.nomes = None, None, []
        self.ordenadas = []

    def confere(self, historico, pasta):
        mudou = False
        try:
            m = os.stat(historico).st_mtime if historico else None
        except OSError:
            m = None
        if historico != self.hist_arq or m != self.hist_mtime:
            self.hist_arq, self.hist_mtime = historico, m
            self.hist = collections.Counter()
            if m is not None:
                with open(historico, 'rb') as f:
                    for l in f:
                        l = l.decode('utf-8', 'replace')
                        if l.startswith(': ') and ';' in l:  # EXTENDED_HISTORY
                            l = l.split(';', 1)[1]
                        self.hist.update(PALAVRA_RE.findall(l))
            mudou = True
        try:
            m = os.stat(pasta).st_mtime if pasta else None
        except OSError:
            m = None
        if pasta != self.pasta or m != self.pasta_mtime:
            self.pasta, self.pasta_mtime = pasta, m
            try:
                self.nomes = os.listdir(pasta) if m is not None else []
            except OSError:
                self.nomes = []
            mudou = True
        if mudou:
            conta = collections.Counter(self.hist)
            for n in self.nomes:
                conta[n] += 1
            self.conta = conta
            self.ordenadas = sorted(conta)

    def comecam(self, palavra):
        """As N mais usadas que comecam com `palavra` (MemCmp: maiusculas contam)."""
        if not palavra:
            return []
        i = bisect.bisect_left(self.ordenadas, palavra)
        j = bisect.bisect_left(self.ordenadas, palavra + '\U0010ffff')
        cands = [w for w in self.ordenadas[i:j] if w != palavra]
        return heapq.nlargest(N, cands, key=lambda w: self.conta[w])

# ---------------------------------------------------------------- janelas
class Janela(Doc):
    """A janela AutoComplete: cinza claro com texto azul (ACDocRst)."""
    def __init__(self):
        super().__init__('AutoComplete', LARGURA, 3, x=0, y=0)
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.set_decorated(False)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_resizable(False)
        self.linhas_txt = []

    def mostra(self, palavra, locais, dic):
        L = [[(PURPLE, 'Word:'), (BLUE, para_glifos(palavra))]]
        for i, w in enumerate(locais):
            L.append([(GREEN, 'F%02d ' % (i + 1)), (BLUE, para_glifos(w))])
        for i, w in enumerate(dic):
            L.append([(GREEN, '%d ' % i), (BLUE, para_glifos(w))])
        self.linhas_txt = L
        self.linhas = len(L) + 2
        w, h = self.colunas * C, self.linhas * C
        self.set_size_request(w, h)
        self.resize(w, h)
        tela = Gdk.Screen.get_default()
        self.move(tela.get_width() - w, 13 * C)
        self.queue_draw()
        if not self.get_visible():
            self.show_all()

    def desenha(self, _w, cr):
        cols = self.colunas
        cr.set_source_rgb(*rgb(LTGRAY)); cr.paint()
        titulo = ' AutoComplete '
        escreve(cr, 0, 0, SE + H + titulo + H * (cols - 3 - len(titulo)) + SD, BLUE, LTGRAY)
        for lin, partes in enumerate(self.linhas_txt, 1):
            escreve(cr, 0, lin, V, BLUE, LTGRAY)
            col = 1
            for cor, t in partes:
                t = t[:cols - 1 - col]
                escreve(cr, col, lin, t, cor, LTGRAY)
                col += len(t)
            escreve(cr, cols - 1, lin, V, BLUE, LTGRAY)
        escreve(cr, 0, self.linhas - 1, IE + H * (cols - 2) + ID, BLUE, LTGRAY)
        return True

class Definicao(Doc):
    """Ctrl+Shift+digito: a definicao numa janela de documento (Esc fecha)."""
    def __init__(self, palavra, linhas):
        cols = 60
        conteudo = [[trecho(' ' + para_glifos(palavra), RED)], []]
        import textwrap
        for cor, t in linhas or [(BLUE, 'No definition.')]:
            for l in textwrap.wrap(para_glifos(t), cols - 2) or ['']:
                conteudo.append([trecho(' ' + l, cor)])
        super().__init__(palavra, cols, min(len(conteudo) + 1, 40), conteudo)
        self.show_all()
        self.present()

# ---------------------------------------------------------------- Ctrl+F1..F10
def solta_ctrl_f():
    """Tira Ctrl+F1..F10 do xfwm4 da sessao, onde trocam de area, para chegarem
    ao terminal. Remove a propriedade (-r): valor vazio o xfwm4 ignora e segue
    com o atalho. So os que ainda estao no padrao (workspace_N_key); Super+1..4
    e Ctrl+Alt+setas continuam trocando de area. Roda depois que o xfwm4 sobe,
    porque num xfconf novo a biblioteca de atalhos copia os padroes no inicio.
    TEMPLEOS_AC_CTRL_F=0 deixa os atalhos do xfwm4 como estao."""
    if os.environ.get('TEMPLEOS_AC_CTRL_F', '1') == '0':
        return False
    for n in range(1, 11):
        p = '/xfwm4/custom/<Primary>F%d' % n
        cmd = ['xfconf-query', '-c', 'xfce4-keyboard-shortcuts', '-p', p]
        try:
            v = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
            if re.fullmatch(r'workspace_\d+_key', v):
                subprocess.run(cmd + ['-r'], timeout=5)
        except (OSError, subprocess.TimeoutExpired) as e:
            print('autocomplete: xfconf-query:', e, file=sys.stderr)
            break
    return False

# ---------------------------------------------------------------- servico
class Servico:
    def __init__(self):
        self.dic = Dicionario()
        self.locais = Locais()
        self.janela = Janela()
        self.dono = None   # WINDOWID do terminal que pediu por ultimo
        caminho = endereco()
        try:
            os.unlink(caminho)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(caminho)
        os.chmod(caminho, 0o600)
        self.sock.listen(16)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self.aceita)
        GLib.timeout_add(250, self.confere_foco)
        GLib.timeout_add_seconds(3, solta_ctrl_f)
        GLib.timeout_add_seconds(20, solta_ctrl_f)

    def aceita(self, *_):
        try:
            con, _ = self.sock.accept()
        except BlockingIOError:
            return True
        con.setblocking(False)
        estado = {'buf': b''}
        GLib.io_add_watch(con.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          self.le, con, estado)
        return True

    def le(self, _fd, cond, con, estado):
        try:
            dados = con.recv(65536)
        except BlockingIOError:
            return True
        except OSError:
            dados = b''
        if not dados:
            con.close()
            return False
        estado['buf'] += dados
        while b'\n' in estado['buf']:
            linha, estado['buf'] = estado['buf'].split(b'\n', 1)
            try:
                resp = self.pedido(linha.decode('utf-8', 'replace').split('\t'))
            except Exception as e:  # um pedido torto nao derruba o servico
                print('autocomplete:', e, file=sys.stderr)
                resp = ''
            try:
                con.sendall(resp.encode('utf-8') + b'\n')
            except OSError:
                con.close()
                return False
        return True

    def pedido(self, c):
        if c[0] == 'Q' and len(c) >= 5:
            janela, pasta, historico, palavra = c[1], c[2], c[3], c[4]
            self.locais.confere(historico, pasta)
            locais = self.locais.comecam(palavra)
            dic = self.dic.a_partir(palavra)
            self.dono = int(janela) if janela.isdigit() else None
            if palavra and self.em_foco():
                self.janela.mostra(palavra, locais, dic)
            else:
                self.janela.hide()
            return '\x1f'.join(locais) + '\x1e' + '\x1f'.join(dic)
        if c[0] == 'D' and len(c) >= 2:
            Definicao(c[1], self.dic.definicao(c[1]))
            return 'ok'
        if c[0] == 'E':
            self.janela.hide()
            return 'ok'
        if c[0] == 'L' and len(c) >= 2 and c[1][:3] in ('MP:', 'LF:'):
            # Ctrl+Shift+F1..F10: o leitor num processo proprio, como o Help
            subprocess.Popen([sys.executable, os.path.join(AQUI, 'leitor.py'), c[1]],
                             start_new_session=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return 'ok'
        return ''

    def em_foco(self):
        return self.dono is not None and x11.janela_ativa() == self.dono

    def confere_foco(self):
        # o terminal perdeu o foco: a janela sai, como a do original com a tarefa
        if self.janela.get_visible() and not self.em_foco():
            self.janela.hide()
        return True

if __name__ == '__main__':
    import escala, paleta
    Servico()
    escala.segue()   # o zsh reconecta sozinho no proximo pedido
    paleta.segue()
    Gtk.main()
