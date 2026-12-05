#!/usr/bin/env python3
"""Paleta da sessao: que RGB tem cada uma das 16 cores.

No original os programas pedem as cores pelo nome (BLACK, BLUE ... WHITE),
nunca pelo RGB, e a paleta diz qual RGB cada nome tem. Ela pode mudar com o
sistema rodando: GrPaletteSet e GrPaletteColorSet (Adam/Gr/GrPalette.HC), que
o Demo/Graphics/Palette.HC usa para deixar a tela em tons de cinza
(gr_palette_gray). Aqui e igual: fundo, molduras, textos, terminal e Thunar
pedem BLUE, e a paleta escolhida diz que azul e esse.

A escolha fica em ~/.config/templeos/tema.json:
  {"paleta": "ambar"}                              uma de dados/paletas.json
  {"paleta": ["#000000", "#0000AA", ... 16 cores]} uma sua, na ordem de NOMES
  {"paleta": "vga", "cores": {"BLUE": "#202060"}}  trocas por nome, por cima

A aplicada fica em ~/.config/templeos/paleta.txt (16 linhas RRGGBB), e e dela
que os programas leem: assim editar o tema.json nao deixa metade da sessao com
uma paleta e metade com outra. O tema.json tambem tem as fontes e a escala
(fontes.py), e `paleta.py aplica` aplica as duas coisas. `paleta.py aplica` gera de novo os temas
(xfwm4, Thunar, icones, terminal), grava o paleta.txt e avisa quem esta
rodando: o xfwm4 recarrega o tema, o kitty a config (SIGUSR1), o Thunar
reinicia se nao tiver janela aberta, e fundo, atalhos, avisos e AutoComplete
veem o paleta.txt mudar e se reiniciam (segue()). O menu da janela e o Alt+Tab
do xfwm4 sao GTK e so leem o CSS ao subir: mudam no proximo login.

Uso:
  paleta.py                 lista as paletas (a aplicada com *)
  paleta.py usa NOME        escolhe e aplica
  paleta.py aplica          aplica o que estiver no tema.json
  paleta.py confere [NOME]  contraste dos pares de cores que a sessao usa
  paleta.py instala HOME    (instalar.sh) gera tudo num HOME, sem avisar ninguem
"""
import json, os, re, signal, subprocess, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)   # fontes.py; o instalar.sh roda com python3 -I
NOMES = ('BLACK', 'BLUE', 'GREEN', 'CYAN', 'RED', 'PURPLE', 'BROWN', 'LTGRAY',
         'DKGRAY', 'LTBLUE', 'LTGREEN', 'LTCYAN', 'LTRED', 'LTPURPLE', 'YELLOW', 'WHITE')
# gr_palette_std, Adam/Gr/GrPalette.HC
VGA = ['000000', '0000AA', '00AA00', '00AAAA', 'AA0000', 'AA00AA', 'AA5500', 'AAAAAA',
       '555555', '5555FF', '55FF55', '55FFFF', 'FF5555', 'FF55FF', 'FFFF55', 'FFFFFF']
HEX = re.compile(r'#?([0-9A-Fa-f]{6})$')

def pasta_config():
    return os.environ.get('TEMPLEOS_CFG') or os.path.expanduser('~/.config/templeos')

def arq_tema():
    return os.path.join(pasta_config(), 'tema.json')

def arq_aplicada():
    return os.path.join(pasta_config(), 'paleta.txt')

def embutidas():
    return json.load(open(os.path.join(RAIZ, 'dados', 'paletas.json')))

def _cor(v, onde):
    m = HEX.match(str(v).strip())
    if not m:
        raise ValueError('%s: "%s" nao e uma cor #RRGGBB' % (onde, v))
    return m.group(1).upper()

def le_tema():
    try:
        return json.load(open(arq_tema()))
    except FileNotFoundError:
        return {}

def calcula(tema):
    """tema.json (ja lido) -> 16 cores RRGGBB. ValueError se algo estiver errado."""
    p = tema.get('paleta', 'vga')
    if isinstance(p, str):
        todas = embutidas()
        if p not in todas:
            raise ValueError('paleta "%s" nao existe (ha: %s)' % (p, ', '.join(todas)))
        cores = [_cor(c, p) for c in todas[p]['cores']]
    elif isinstance(p, list) and len(p) == 16:
        cores = [_cor(c, 'paleta[%d]' % i) for i, c in enumerate(p)]
    else:
        raise ValueError('"paleta" e um nome ou uma lista de 16 cores')
    for nome, v in (tema.get('cores') or {}).items():
        i = int(nome) if str(nome).isdigit() else (NOMES.index(nome.upper())
                                                  if nome.upper() in NOMES else -1)
        if not 0 <= i < 16:
            raise ValueError('cor "%s" nao existe (os nomes sao %s)' % (nome, ' '.join(NOMES)))
        cores[i] = _cor(v, nome)
    return cores

def escolhida():
    """A paleta que o tema.json pede; a VGA se ele estiver errado (com aviso)."""
    try:
        return calcula(le_tema())
    except (ValueError, json.JSONDecodeError) as e:
        print('paleta: %s: %s; fica a vga' % (arq_tema(), e), file=sys.stderr)
        return list(VGA)

def _le_aplicada():
    try:
        linhas = open(arq_aplicada()).read().split()
        return [_cor(l, 'paleta.txt') for l in linhas] if len(linhas) == 16 else None
    except (OSError, ValueError):
        return None

def atual():
    """A paleta aplicada, que os programas usam. Sem paleta.txt, a do tema.json."""
    return _le_aplicada() or escolhida()

def para_gerar():
    """Para os geradores de tema: a que o aplica() passa, ou a escolhida."""
    v = os.environ.get('TEMPLEOS_PALETA', '')
    if v:
        return [_cor(c, 'TEMPLEOS_PALETA') for c in v.split(',')]
    return escolhida()

def rgb255(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def troca_hex(texto, cores):
    """Cada #RRGGBB da VGA no texto (CSS, kitty.conf) vira a cor da paleta."""
    troca = dict(zip(VGA, cores))
    return re.sub(r'#([0-9A-Fa-f]{6})\b',
                  lambda m: '#' + troca.get(m.group(1).upper(), m.group(1)), texto)

def troca_vga(cores):
    """{(r, g, b) da VGA: (r, g, b) da paleta}, para recolorir imagens feitas na VGA."""
    return {rgb255(v): rgb255(c) for v, c in zip(VGA, cores)}

# --- contraste --------------------------------------------------------------

def luminancia(h):
    c = [v / 255 for v in rgb255(h)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def contraste(a, b):
    a, b = luminancia(a), luminancia(b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)

# (texto, fundo, minimo, onde aparece)
PARES = (('BLUE', 'WHITE', 4.5, 'texto das janelas e do status'),
         ('BLACK', 'WHITE', 4.5, 'texto do terminal'),
         ('LTBLUE', 'WHITE', 3, 'molduras'),
         ('WHITE', 'LTBLUE', 3, 'titulo das janelas'),
         ('YELLOW', 'BLUE', 3, 'ultima tecla, cursor do terminal'),
         ('BROWN', 'BLUE', 2, 'monitor de tarefas (na VGA: 2,5)'),
         ('RED', 'WHITE', 3, 'erros, Caps Lock no bloqueio'),
         ('PURPLE', 'WHITE', 3, 'cabecalhos do Thunar'),
         ('BLACK', 'LTGRAY', 4.5, 'AutoComplete'))

def confere(cores):
    ruins = 0
    for a, b, minimo, onde in PARES:
        c = contraste(cores[NOMES.index(a)], cores[NOMES.index(b)])
        ruins += c < minimo
        print('  %-7s sobre %-7s %5.1f%s  %s' % (a, b, c, '  BAIXO' if c < minimo else '      ', onde))
    return ruins

# --- gerar e aplicar ----------------------------------------------------------

def gera(cores, home, letras=None):
    """Temas, icones, terminal e logo do fastfetch com estas cores, num HOME.

    letras: as fontes (fontes.py) do terminal e do Thunar; padrao, as aplicadas.
    """
    import fontes
    letras = letras or fontes.aplicada()
    cfg = pasta_config()
    env = dict(os.environ, TEMPLEOS_PALETA=','.join(cores), TEMPLEOS_FONTES=json.dumps(letras))
    temas = os.path.join(home, '.local', 'share', 'themes')
    icones = os.path.join(home, '.local', 'share', 'icons')
    for script, destino in (('xfwm4/gerar-tema.py', temas), ('thunar/gerar-tema.py', temas),
                            ('thunar/gerar-icones.py', icones)):
        subprocess.run([sys.executable, '-I', os.path.join(RAIZ, script), destino],
                       env=env, check=True, stdout=subprocess.DEVNULL)
    os.makedirs(os.path.join(cfg, 'zsh'), exist_ok=True)
    # o kitty.conf do repositorio esta na VGA
    conf = troca_hex(open(os.path.join(AQUI, 'config', 'kitty.conf')).read(), cores)
    conf = fontes.no_kitty(conf, letras['terminal'])
    _grava(os.path.join(cfg, 'kitty.conf'),
           conf + '\nenv ZDOTDIR=%s\n' % os.path.join(cfg, 'zsh'))
    from PIL import Image
    mapa = troca_vga(cores)
    logo = Image.open(os.path.join(RAIZ, 'dados', 'logo-fastfetch.png')).convert('RGBA')
    px = logo.load()
    for y in range(logo.height):
        for x in range(logo.width):
            c = px[x, y]
            px[x, y] = mapa.get(c[:3], c[:3]) + (c[3],)
    logo.save(os.path.join(cfg, 'logo-fastfetch.png'))

def _grava(caminho, texto):
    """Troca o arquivo de uma vez: quem le no meio nunca ve metade."""
    tmp = caminho + '.novo'
    with open(tmp, 'w') as f:
        f.write(texto)
    os.replace(tmp, caminho)

def _processos():
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            cmd = open('/proc/%s/cmdline' % p, 'rb').read().split(b'\0')
            yield int(p), cmd
        except OSError:
            pass

def _environ(pid):
    try:
        partes = open('/proc/%d/environ' % pid, 'rb').read().split(b'\0')
    except OSError:
        return {}
    return dict(p.decode(errors='replace').split('=', 1) for p in partes if b'=' in p)

def ambiente_da_sessao():
    """O ambiente do xfwm4 da sessao TempleOS neste DISPLAY, ou None.

    O xfconf da sessao esta num barramento D-Bus proprio: um xfconf-query
    rodado de um terminal da sessao XFCE mudaria o tema do xfwm4 de la.
    """
    for pid, cmd in _processos():
        if cmd and os.path.basename(cmd[0]) == b'xfwm4':
            env = _environ(pid)
            if env.get('TEMPLEOS_SESSAO') == '1' and env.get('DISPLAY') == os.environ.get('DISPLAY'):
                return env
    return None

def _thunar_tem_janela():
    try:
        sys.path.insert(0, AQUI)
        import x11
    except Exception:
        return True   # na duvida, nao fecha nada
    for j in x11.propriedade(x11.RAIZ, '_NET_CLIENT_LIST'):
        try:
            classe = subprocess.run(['xprop', '-id', str(j), 'WM_CLASS'], capture_output=True,
                                    text=True, timeout=2).stdout
        except (OSError, subprocess.TimeoutExpired):
            return True
        if '"Thunar"' in classe:
            return True
    return False

def recarrega(env_sessao, molduras=True, kitty=True, thunar=True):
    """Avisa os programas da sessao que estao rodando (so os que mudaram)."""
    cfg = pasta_config()
    # xfwm4: so recarrega as molduras se o nome do tema mudar; vai e volta
    q = ['xfconf-query', '-c', 'xfwm4', '-p', '/general/theme']
    tema = molduras and subprocess.run(q, env=env_sessao, capture_output=True,
                                       text=True).stdout.strip()
    if tema:
        outro = 'TempleOS-1x' if tema != 'TempleOS-1x' else 'TempleOS'
        subprocess.run(q + ['-s', outro], env=env_sessao)
        subprocess.run(q + ['-s', tema], env=env_sessao)
    # kitty le a config de novo com SIGUSR1; so os da sessao (--config dela)
    conf = os.path.join(cfg, 'kitty.conf').encode()
    for pid, cmd in _processos():
        if kitty and cmd and os.path.basename(cmd[0]) == b'kitty' and conf in cmd:
            os.kill(pid, signal.SIGUSR1)
    # Thunar: o GTK so le o CSS ao subir. Sem janela aberta, reinicia o daemon.
    if thunar and any(cmd and os.path.basename(cmd[0]) == b'thunar' for _, cmd in _processos()):
        if _thunar_tem_janela():
            print('Thunar com janela aberta: fica com o tema antigo ate ser fechado e '
                  'aberto de novo (thunar -q).')
        else:
            env = {k: v for k, v in env_sessao.items() if k != 'GTK_THEME'}
            subprocess.run(['thunar', '-q'], env=env)
            subprocess.Popen(['sh', os.path.join(AQUI, 'thunar.sh'), '--daemon'], env=env,
                             start_new_session=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)

def aplica(login=False, home=None, forcar=False):
    """Aplica o tema.json: paleta e fontes (fontes.py). Gera o que mudou, grava
    paleta.txt e fontes.json e avisa a sessao.

    login=True (sessao.sh): so gera se algo mudou desde a ultima vez, e nao
    avisa ninguem (ainda nao ha nada rodando). Com erro no tema.json, o login
    segue com o padrao da parte errada; fora dele, nada muda.
    """
    import fontes
    try:
        tema = le_tema()
    except json.JSONDecodeError as e:
        print('tema: %s: %s' % (arq_tema(), e), file=sys.stderr)
        if not login:
            return False
        tema = {}
    try:
        cores = calcula(tema)
    except ValueError as e:
        print('paleta: %s: %s' % (arq_tema(), e), file=sys.stderr)
        if not login:
            return False
        cores = list(VGA)
    try:
        letras = fontes.calcula(tema)
    except ValueError as e:
        print('fontes: %s: %s' % (arq_tema(), e), file=sys.stderr)
        if not login:
            return False
        letras = fontes.aplicada() if os.path.exists(fontes.arq_aplicada()) else fontes.PADRAO
    antes = fontes.aplicada() if os.path.exists(fontes.arq_aplicada()) else None
    novas_cores = _le_aplicada() != cores
    novo = {k: antes is None or antes[k] != letras[k] for k in fontes.LETRAS}
    if forcar or novas_cores or any(novo.values()):
        gera(cores, home or os.path.expanduser('~'), letras)
    elif not login and antes == letras:
        print('(nada mudou)')
    if forcar or novas_cores:
        _grava(arq_aplicada(), '\n'.join(cores) + '\n')
    if forcar or antes != letras:
        fontes.grava_aplicada(letras)   # a escala vale daqui (escala.segue)
    if not login and (novas_cores or any(novo.values())):
        env = ambiente_da_sessao()
        if env:
            recarrega(env, molduras=novas_cores, kitty=novas_cores or novo['terminal'],
                      thunar=novas_cores or novo['thunar'])
        else:
            print('(a sessao TempleOS nao esta rodando neste DISPLAY: vale no proximo login)')
    return True

def usa(nome):
    tema = le_tema()
    if nome not in embutidas():
        print('paleta "%s" nao existe' % nome, file=sys.stderr)
        return False
    tema['paleta'] = nome
    if tema.get('cores'):
        print('as trocas de "cores" do tema.json continuam valendo por cima:',
              ', '.join(tema['cores']))
    os.makedirs(pasta_config(), exist_ok=True)
    _grava(arq_tema(), json.dumps(tema, indent=2, ensure_ascii=False) + '\n')
    return aplica()

def lista():
    ativa = _le_aplicada()
    cor = sys.stdout.isatty()
    for nome, p in embutidas().items():
        cores = [_cor(c, nome) for c in p['cores']]
        amostra = ''.join('\033[48;2;%d;%d;%dm  ' % rgb255(c) for c in cores) + '\033[0m' if cor else ''
        print('%s %-8s %s  %s' % ('*' if cores == ativa else ' ', nome, amostra, p['descricao']))
    if ativa and ativa not in [[_cor(c, n) for c in p['cores']] for n, p in embutidas().items()]:
        print('* a aplicada e uma sua (lista ou trocas de cor no tema.json)')

# --- seguir a paleta (processos que vivem a sessao inteira) -------------------

def segue(argumentos=None, antes=None, ao_mudar=None):
    """Quando o paleta.txt mudar: ao_mudar() se houver, senao reinicia (exec).

    ao_mudar e para janelas que nao querem perder o estado (o leitor, o
    JukeBox): o texto.recarrega() ja trocou as cores, so falta redesenhar.
    """
    from gi.repository import GLib
    import escala
    carregada = [atual()]
    visto = [None]

    def confere():
        try:
            m = os.stat(arq_aplicada()).st_mtime_ns
        except OSError:
            return True
        if m == visto[0]:
            return True
        visto[0] = m
        nova = _le_aplicada()
        if nova and nova != carregada[0]:
            carregada[0] = nova
            if ao_mudar:
                import texto
                texto.recarrega()
                ao_mudar()
            else:
                print('paleta mudou: reiniciando %s' % sys.argv[0], file=sys.stderr)
                escala.reinicia(argumentos, antes)
        return True
    confere()
    GLib.timeout_add_seconds(2, confere)

# a ajuda do comando Paleta do zsh; cabe em 52 colunas
AJUDA = """Paleta: as 16 cores da sessao TempleOS.
Muda na hora (o Thunar so se nao tiver janela
aberta). O menu da janela e o Alt+Tab so no
proximo login.

Uso:
  Paleta           lista as paletas (a aplicada
                   com *)
  Paleta NOME      troca para ela
  Paleta --help    esta ajuda

Exemplos:
  Paleta ambar
  Paleta vga       volta a original

Fica gravado em "paleta" de
  %s
La "cores" troca cores sozinhas por cima da
paleta: o inicio de sessao/paleta.py explica."""

if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] in ('-h', '--help', 'ajuda'):
        print(AJUDA % arq_tema().replace(os.path.expanduser('~'), '~', 1))
        sys.exit(0)
    if not a or a == ['lista']:
        lista()
    elif a[0] == 'usa' and len(a) == 2:
        sys.exit(0 if usa(a[1]) else 1)
    elif a[0] == 'aplica':
        sys.exit(0 if aplica(login='--login' in a) else 1)
    elif a[0] == 'instala' and len(a) == 2:
        # instalar.sh: gera tudo num HOME, sempre, sem avisar ninguem
        sys.exit(0 if aplica(login=True, home=a[1], forcar=True) else 1)
    elif a[0] == 'confere':
        if len(a) > 1:
            cores = [_cor(c, a[1]) for c in embutidas()[a[1]]['cores']]
        else:
            cores = atual()
        sys.exit(1 if confere(cores) else 0)
    else:
        print(__doc__.split('Uso:')[1].rstrip())
        sys.exit(2)
