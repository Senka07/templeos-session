#!/usr/bin/env python3
"""Teste de fumaca: a sessao inteira no Xephyr do testar.sh, com trocas de resolucao.

Sobe a sessao com HOME falso, espera o fundo pintar e a tela de boot sair, e
depois troca o tamanho da tela algumas vezes (redimensionando a janela do
Xephyr, que vira uma troca de RandR la dentro). Em cada passo confere:

  - os processos da sessao estao vivos (xfwm4, xsettingsd e os .py de sempre);
  - o fundo cobre a tela inteira e a linha de status tem a largura dela;
  - a coluna da direita da tela nao esta preta (preto = pedaco sem fundo,
    como quando o fundo ficava em 1920x1080 numa tela 1280x1024);
  - o primeiro terminal cabe na tela (o arranjo do boot segue a resolucao);
  - nenhum Traceback novo no sessao.log.

Guarda uma captura por passo e uma folha com todas. Sai com 0 se tudo passou.
O teste nao toca a sessao real; a unica coisa que aparece na tela de verdade
e a janela do Xephyr.

  python3 sessao/fumaca.py [--manter] [--saida PASTA]

--manter deixa o teste no ar no fim (sh sessao/parar-teste.sh encerra).
"""
import argparse, os, re, subprocess, sys, time

AQUI = os.path.dirname(os.path.abspath(__file__))
TESTE = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/tmp', 'templeos-teste')
HOME_FALSO = os.path.join(TESTE, 'home')
LOG = os.path.join(TESTE, 'sessao.log')
TELA = ':9'
HOST = os.environ.get('DISPLAY', ':0')

# O ponte-systemd.py fica de fora: o testar.sh o desliga
# (TEMPLEOS_BARRAMENTO_USUARIO=0), para o teste nao falar com o barramento real.
PROCESSOS = ['xfwm4', 'xsettingsd', 'fundo.py', 'atalhos.py', 'avisos.py',
             'protetor.py', 'autocomplete.py']
# Tamanhos pedidos ao Xephyr, depois de o primeiro passo medir o inicial.
# Ficam abaixo do monitor: o Xephyr nao passa do tamanho da tela de fora.
TAMANHOS = [(1024, 768), (800, 600), (1152, 864)]

def x(*args, timeout=10):
    env = dict(os.environ, DISPLAY=TELA)
    try:
        return subprocess.run(args, capture_output=True, text=True, env=env,
                              timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''

def tamanho_tela():
    s = x('xwininfo', '-root')
    w, h = re.search(r'Width: (\d+)', s), re.search(r'Height: (\d+)', s)
    return (int(w[1]), int(h[1])) if w and h else None

def geometria(janela):
    s = x('xwininfo', '-id', janela)
    v = [re.search(p + r':\s+(-?\d+)', s) for p in
         ('Absolute upper-left X', 'Absolute upper-left Y', 'Width', 'Height')]
    return tuple(int(m[1]) for m in v) if all(v) else None

def clientes():
    s = x('xprop', '-root', '_NET_CLIENT_LIST')
    return re.findall(r'0x[0-9a-f]+', s.split('#', 1)[-1])

def do_tipo(tipo):
    return [j for j in clientes()
            if '_NET_WM_WINDOW_TYPE_' + tipo in x('xprop', '-id', j, '_NET_WM_WINDOW_TYPE')]

def processos_do_teste():
    """Nomes dos processos com o HOME falso (os .py pelo nome do script)."""
    nomes = set()
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            env = open('/proc/%s/environ' % p, 'rb').read().split(b'\0')
            if ('HOME=' + HOME_FALSO).encode() not in env:
                continue
            cmd = open('/proc/%s/cmdline' % p, 'rb').read().split(b'\0')
            estado = open('/proc/%s/stat' % p).read().rsplit(')', 1)[1].split()[0]
        except OSError:
            continue
        if estado == 'Z' or not cmd or not cmd[0]:
            continue
        nome = os.path.basename(cmd[0].decode(errors='replace'))
        if nome.startswith('python') and len(cmd) > 1:
            nome = os.path.basename(cmd[1].decode(errors='replace'))
        nomes.add(nome)
    return nomes

def espera(condicao, limite, passo=0.2):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        r = condicao()
        if r:
            return r
        time.sleep(passo)
    return condicao()

def tracebacks():
    try:
        return open(LOG, errors='replace').read().count('Traceback')
    except OSError:
        return 0

def trecho_do_erro(n):
    """As linhas do n-esimo Traceback em diante, para o relatorio."""
    t = open(LOG, errors='replace').read()
    i = -1
    for _ in range(n):
        i = t.find('Traceback', i + 1)
    return '\n'.join(t[i:].splitlines()[:15])

def captura(caminho):
    x('import', '-window', 'root', caminho, timeout=20)
    return os.path.exists(caminho)

def preto(caminho, pontos):
    try:
        from PIL import Image
    except ImportError:
        return []   # sem Pillow, so as outras conferencias
    img = Image.open(caminho).convert('RGB')
    return [p for p in pontos if img.getpixel(p) == (0, 0, 0)]

class Teste:
    def __init__(self, saida):
        self.saida, self.falhas, self.passos, self.erros_vistos = saida, [], [], 0

    def falha(self, passo, msg):
        self.falhas.append('%s: %s' % (passo, msg))
        print('  FALHOU', msg)

    def confere(self, passo, com_terminal=True):
        print('[%s]' % passo)
        t = tamanho_tela()
        if not t:
            self.falha(passo, 'o Xephyr nao responde')
            return
        w, h = t
        print('  tela %dx%d' % t)
        vivos = processos_do_teste()
        for p in PROCESSOS:
            if p not in vivos:
                self.falha(passo, 'processo morto: ' + p)
        fundos = do_tipo('DESKTOP')
        if len(fundos) != 1:
            self.falha(passo, '%d janelas de fundo (devia ser 1)' % len(fundos))
        for f in fundos[:1]:
            g = espera(lambda: geometria(f) == (0, 0, w, h) and geometria(f), 8)
            if not g:
                self.falha(passo, 'fundo em %s, tela %dx%d' % (geometria(f), w, h))
        topos = do_tipo('DOCK')
        if not topos:
            self.falha(passo, 'sem a linha de status')
        for d in topos[:1]:
            g = espera(lambda: (lambda g: g and g[0] == 0 and g[1] == 0 and g[2] == w and g)(geometria(d)), 8)
            if not g:
                self.falha(passo, 'linha de status em %s, largura da tela %d' % (geometria(d), w))
        if com_terminal:
            terms = [j for j in x('xdotool', 'search', '--class', 'kitty').split()]
            if not terms:
                self.falha(passo, 'o primeiro terminal nao abriu')
            for j in terms[:1]:
                g = geometria(j)
                if not g or g[0] + g[2] > w or g[1] + g[3] > h:
                    self.falha(passo, 'terminal fora da tela: %s em %dx%d' % (g, w, h))
        n = tracebacks()
        if n > self.erros_vistos:
            for k in range(self.erros_vistos + 1, n + 1):
                self.falha(passo, 'Traceback no sessao.log:\n' + trecho_do_erro(k))
            self.erros_vistos = n
        img = os.path.join(self.saida, '%02d-%s.png' % (len(self.passos) + 1, passo))
        if captura(img):
            self.passos.append(img)
            # coluna da direita: so o fundo passa ali (o terminal para antes)
            pts = [(w - 2, h // 3), (w - 2, h // 2), (w - 2, h - 2)]
            for p in preto(img, pts):
                self.falha(passo, 'tela sem fundo em %s (preto)' % (p,))
        else:
            self.falha(passo, 'captura de tela falhou')

def janela_do_xephyr():
    env = dict(os.environ, DISPLAY=HOST)
    s = subprocess.run(['xdotool', 'search', '--name', 'Xephyr on %s' % TELA],
                       capture_output=True, text=True, env=env).stdout.split()
    return s[0] if s else None

def redimensiona(janela, w, h):
    env = dict(os.environ, DISPLAY=HOST)
    subprocess.run(['xdotool', 'windowsize', janela, str(w), str(h)], env=env)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manter', action='store_true')
    ap.add_argument('--saida', default=os.path.join(TESTE + '-fumaca'))
    a = ap.parse_args()
    os.makedirs(a.saida, exist_ok=True)
    for f in os.listdir(a.saida):
        if f.endswith('.png'):
            os.remove(os.path.join(a.saida, f))

    if tamanho_tela():
        print('ja ha algo em %s: rode sh sessao/parar-teste.sh antes' % TELA)
        return 2
    subprocess.run(['sh', os.path.join(AQUI, 'testar.sh')], stdout=subprocess.DEVNULL)
    t = Teste(a.saida)
    try:
        if not espera(lambda: '=' in x('xprop', '-root', '_TEMPLEOS_FUNDO_PINTADO'), 90, 0.5):
            t.falha('login', 'o fundo nao pintou em 90 s')
        # a tela de boot sai sozinha; o arranjo abre o primeiro terminal
        if not espera(lambda: 'boot.py' not in processos_do_teste(), 20):
            t.falha('login', 'a tela de boot nao saiu')
        espera(lambda: x('xdotool', 'search', '--class', 'kitty').split(), 20)
        time.sleep(2)
        t.confere('login')

        janela = janela_do_xephyr()
        inicial = tamanho_tela()
        if not janela:
            t.falha('resolucao', 'janela do Xephyr nao encontrada em ' + HOST)
        else:
            for w, h in TAMANHOS + [inicial]:
                redimensiona(janela, w, h)
                if not espera(lambda: tamanho_tela() == (w, h), 6):
                    print('  (pedi %dx%d, o Xephyr ficou em %s)' % (w, h, tamanho_tela()))
                time.sleep(1.5)   # o fundo e os atalhos esperam 300 ms a troca assentar
                t.confere('%dx%d' % tamanho_tela())
    finally:
        if t.passos and subprocess.run(['sh', '-c', 'command -v montage'],
                                       capture_output=True).returncode == 0:
            folha = os.path.join(a.saida, 'folha.png')
            subprocess.run(['montage', *t.passos, '-tile', '%dx' % min(3, len(t.passos)),
                            '-geometry', '420x+6+6', '-label', '%t', folha],
                           capture_output=True)
            print('capturas em', a.saida)
        if not a.manter:
            subprocess.run(['sh', os.path.join(AQUI, 'parar-teste.sh')])

    if t.falhas:
        print('\n%d problema(s):' % len(t.falhas))
        for f in t.falhas:
            print(' -', f)
        return 1
    print('\ntudo certo em %d passos' % len(t.passos))
    return 0

if __name__ == '__main__':
    sys.exit(main())
