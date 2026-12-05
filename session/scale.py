#!/usr/bin/env python3
"""Escala da sessao: quantos pixels de tela por pixel do TempleOS.

O original e 640x480. A escala e o maior multiplo inteiro dessa tela que cabe
na nossa, ate 4x: 1280x1024 e 1920x1080 dao 2x, 2560x1440 da 3x, 3840x2160
da 4x, 1024x768 da 1x. Inteiro porque a fonte e de pixels: com 1,5x cada pixel
do glifo sairia com um tamanho. A escala tambem pode ser escolhida ("escala"
no tema.json, ver fontes.py), ate o tamanho em que ainda cabe meia tela do
original (320x240): 3x numa 1280x1024. TEMPLEOS_ESCALA (1 a 4) fixa um valor
por cima de tudo (o testar.sh usa).

O que segue a escala: o texto e as janelas desenhadas pela sessao (texto.py),
a moldura das janelas e os menus do xfwm4 (um tema por escala, ver
xfwm4/gerar-tema.py), a fonte dos titulos, o cursor e o bloqueador. O terminal
e os apps ficam com o tamanho de letra deles.

Os processos que vivem a sessao inteira (fundo, atalhos, avisos) chamam
segue(): se a resolucao mudar e a escala junto, o processo se reinicia com
exec, com os mesmos argumentos e o mesmo ambiente.

Rodado como programa, imprime a escala da tela atual; com --sh, as variaveis
que o sessao.sh usa no login.
"""
import os, signal, subprocess, sys, warnings

MAXIMA = 4

def maxima(largura, altura):
    """A maior escala escolhida que esta tela aceita: meia tela do original."""
    return max(1, min(largura // 320, altura // 240, MAXIMA))

def calcula(largura, altura):
    fixa = os.environ.get('TEMPLEOS_ESCALA', '').strip()
    if fixa.isdigit() and int(fixa) >= 1:
        return min(int(fixa), MAXIMA)
    import fontes
    pedida = fontes.escala_pedida()
    if pedida:
        return min(pedida, maxima(largura, altura))
    return max(1, min(largura // 640, altura // 480, MAXIMA))

def tamanho_tela():
    """Tamanho do XScreen, que o RandR atualiza na hora (ver o fundo.py)."""
    try:
        import gi
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk
        tela = Gdk.Screen.get_default()
        if tela is None:
            # Sem Gtk importado ninguem abriu o display ainda
            ok = Gdk.init_check([])
            ok = ok[0] if isinstance(ok, tuple) else ok
            tela = Gdk.Screen.get_default() if ok else None
        if tela is None:
            return None
        with warnings.catch_warnings():  # obsoletos, mas sao o XScreen
            warnings.simplefilter('ignore')
            return tela.get_width(), tela.get_height()
    except (ImportError, ValueError):
        return None

def da_tela():
    t = tamanho_tela()
    return calcula(*t) if t else 2

E = da_tela()

def nome_tema(e=E):
    """Tema do xfwm4 e GTK desta escala. O de 2x guarda o nome antigo."""
    return 'TempleOS' if e == 2 else 'TempleOS-%dx' % e

def tamanho_cursor(e=E):
    return 11 * e   # a seta do original tem 9 pixels mais o contorno

def fonte_titulo(e=E):
    return 'Temple Std %d' % (6 * e)   # 8 px = 6 pt a 96 DPI

def conf_xsettingsd():
    """Copia do xsettingsd.conf com o tamanho do cursor da escala (o sessao.sh sobe
    o xsettingsd com ela; aplica_no_wm() reescreve e manda SIGHUP)."""
    pasta = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
    # um por display: uma sessao de teste no Xephyr nao mexe no da sessao real
    tela = ''.join(c for c in os.environ.get('DISPLAY', '') if c.isalnum()) or 'x'
    return os.path.join(pasta, 'templeos-xsettingsd-%d-%s.conf' % (os.getuid(), tela))

def escreve_xsettingsd(e=E):
    modelo = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config', 'xsettingsd.conf')
    linhas = []
    for l in open(modelo):
        if l.startswith('Gtk/CursorThemeSize'):
            l = 'Gtk/CursorThemeSize %d\n' % tamanho_cursor(e)
        linhas.append(l)
    destino = conf_xsettingsd()
    novo = ''.join(linhas)
    try:
        if open(destino).read() == novo:
            return False
    except OSError:
        pass
    open(destino, 'w').write(novo)
    return True

def _xfconf(prop, valor=None):
    cmd = ['xfconf-query', '-c', 'xfwm4', '-p', prop]
    try:
        if valor is None:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
        subprocess.run(cmd + ['-s', valor], timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        print('escala: xfconf-query:', e, file=sys.stderr)
    return None

def aplica_no_wm(e=E):
    """Tema e fonte de titulo do xfwm4, tamanho do cursor. So o que mudou."""
    tema = nome_tema(e)
    temas = [os.path.join(os.path.expanduser('~/.local/share/themes'), tema),
             os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          'build', 'themes', tema)]
    if not any(os.path.isdir(t) for t in temas):
        print('escala: falta o tema %s (rode o install.sh de novo); fica o de 2x' % tema,
              file=sys.stderr)
        tema = nome_tema(2)
    if _xfconf('/general/theme') != tema:
        _xfconf('/general/theme', tema)
    if _xfconf('/general/title_font') != fonte_titulo(e):
        _xfconf('/general/title_font', fonte_titulo(e))
    try:
        subprocess.run(['xrdb', '-merge'], input='Xcursor.size: %d\n' % tamanho_cursor(e),
                       text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if escreve_xsettingsd(e):
        for p in os.listdir('/proc'):
            if not p.isdigit():
                continue
            try:
                cmd = open('/proc/%s/cmdline' % p, 'rb').read().split(b'\0')
            except OSError:
                continue
            if cmd and os.path.basename(cmd[0]) == b'xsettingsd' and \
                    conf_xsettingsd().encode() in cmd:
                os.kill(int(p), signal.SIGHUP)

def reinicia(argumentos=None, antes=None, e=None):
    """exec no mesmo programa: escala nova (segue()) ou paleta nova (paleta.segue())."""
    if antes:
        antes()
    args = argumentos() if argumentos else sys.argv[1:]
    if e is not None:
        # o que os filhos herdam (apps abertos pelos atalhos, por exemplo)
        os.environ['XCURSOR_SIZE'] = str(tamanho_cursor(e))
        os.environ['GTK_THEME'] = nome_tema(e)
        # o atalhos.py desce as janelas que a moldura maior pos sob o status
        os.environ['TEMPLEOS_ESCALA_ANTERIOR'] = str(E)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, os.path.abspath(sys.argv[0])] + args)

def segue(argumentos=None, antes=None):
    """Reinicia o processo (exec) quando a escala da tela mudar.

    argumentos(): a lista de argumentos para o processo novo (padrao: os
    mesmos). antes(): o que fazer antes do exec. Os sockets do X e do D-Bus
    tem O_CLOEXEC e fecham sozinhos, e com eles os grabs de tecla e os nomes
    no barramento.
    """
    import gi
    gi.require_version('Gdk', '3.0')
    from gi.repository import Gdk, GLib
    tela = Gdk.Screen.get_default()
    pendente = []

    def confere():
        pendente.clear()
        nova = da_tela()
        if nova != E:
            print('escala %d -> %d: reiniciando %s' % (E, nova, sys.argv[0]), file=sys.stderr)
            reinicia(argumentos, antes, nova)
        return False

    def mudou(*_):
        if not pendente:  # espera os eventos da troca assentarem
            pendente.append(GLib.timeout_add(300, confere))
    tela.connect('size-changed', mudou)
    tela.connect('monitors-changed', mudou)

    # escala escolhida (fontes.py aplica grava o fontes.json)
    import fontes
    visto = []

    def arquivo():
        try:
            m = os.stat(fontes.arq_aplicada()).st_mtime_ns
        except OSError:
            m = None
        if visto and m != visto[0]:
            mudou()
        visto[:] = [m]
        return True
    arquivo()
    GLib.timeout_add_seconds(2, arquivo)

if __name__ == '__main__':
    if sys.argv[1:] == ['--sh']:
        # para o sessao.sh: eval "$(python3 escala.py --sh)"
        escreve_xsettingsd()
        print("TEMPLEOS_E=%d TEMPLEOS_TEMA='%s' XCURSOR_SIZE=%d TEMPLEOS_XSETTINGSD='%s'"
              % (E, nome_tema(), tamanho_cursor(), conf_xsettingsd()))
    else:
        print(E)
