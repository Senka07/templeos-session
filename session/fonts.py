#!/usr/bin/env python3
"""Fontes e tamanhos da sessao: a escala, a letra do terminal e a do Thunar.

O original tem uma fonte so, de 8x8, e uma tela so, de 640x480. Aqui a
sessao desenha com essa fonte (texto.py) numa grade de 640x480 ampliada E
vezes, e o E vem da tela (escala.py). Isso continua, mas agora da para
escolher, em ~/.config/templeos/tema.json:

  "escala": "auto"          ou 1, 2, 3, 4: o tamanho de tudo que a sessao
                            desenha (molduras, titulos, menus, status, avisos,
                            monitor de tarefas, cursor, bloqueio)
  "terminal": {"fonte": "Temple Std", "tamanho": 12}    o kitty da sessao
  "thunar":   {"fonte": "Temple Std", "tamanho": 8}     o tema do Thunar

Os tamanhos sao em pixels (a sessao fixa 96 DPI, entao 12 px = 9 pt). A
Temple Std e de pixels: so sai com todos os tracos iguais em 8, 16, 24...
(no terminal 12 ficou o meio-termo). Qualquer fonte instalada serve; as
"Ac437 ..." sao fontes de placas de video antigas, do mesmo tempo da VGA.

Como a paleta, a escolha so vale depois de aplicada: a aplicada fica em
fontes.json, ao lado do tema.json, e e dela que os programas leem. Aplicar
gera de novo o kitty.conf e o tema do Thunar (paleta.aplica faz tudo junto) e
avisa a sessao: o kitty rele a config (SIGUSR1), o Thunar reinicia se nao
tiver janela aberta, e fundo, atalhos, avisos e AutoComplete veem a escala
mudar e se reiniciam nela (escala.segue).

Uso:
  fontes.py                       o que esta aplicado
  fontes.py terminal [FONTE] PX   ex.: fontes.py terminal "Ac437 IBM VGA 8x16" 16
  fontes.py thunar [FONTE] PX
  fontes.py escala auto|1|2|3|4
  fontes.py padrao [terminal|thunar|escala]   volta ao de fabrica (sem nome: tudo)
  fontes.py lista [TRECHO]        fontes monoespacadas instaladas
"""
import json, math, os, subprocess, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
PADRAO = {'escala': 'auto',
          'terminal': {'fonte': 'Temple Std', 'tamanho': 12},
          'thunar': {'fonte': 'Temple Std', 'tamanho': 8}}
LETRAS = ('terminal', 'thunar')
MIN_PX, MAX_PX = 6, 64
MAX_ESCALA = 4

def pasta_config():
    return os.environ.get('TEMPLEOS_CFG') or os.path.expanduser('~/.config/templeos')

def arq_aplicada():
    return os.path.join(pasta_config(), 'fontes.json')

# --- fontes instaladas ---------------------------------------------------------

def _fc(*args):
    try:
        return subprocess.run(['fc-list' if args[0] == 'list' else 'fc-match'] + list(args[1:]),
                              capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None

def familias(mono=False):
    """{nome em minusculas: nome} de toda familia instalada (com os apelidos)."""
    saida = _fc('list', ':spacing=mono' if mono else ':', 'family')
    if saida is None:
        return None
    todas = {}
    for linha in saida.splitlines():
        for nome in linha.replace('\\-', '-').split(','):
            nome = nome.strip()
            if nome:
                todas.setdefault(nome.lower(), nome)
    return todas

def nome_certo(fonte):
    """O nome como o fontconfig escreve, ou ValueError se nao estiver instalada."""
    todas = familias()
    if todas is None:     # sem fc-list nao da para conferir: confia
        return fonte
    if fonte.lower() not in todas:
        perto = sorted(n for k, n in todas.items() if fonte.lower() in k)[:6]
        raise ValueError('a fonte "%s" nao esta instalada%s' % (
            fonte, ' (parecidas: %s)' % ', '.join(perto) if perto else ''))
    return todas[fonte.lower()]

def arquivo(fonte, px):
    f = (_fc('match', '-f', '%{file}', '%s:pixelsize=%d' % (fonte, px)) or '').strip()
    return f or None

def celula(letra):
    """(largura, altura) em px de uma celula do kitty com esta fonte e tamanho.

    O kitty faz assim (freetype): largura = o maior avanco dos caracteres
    ASCII, altura = ascendente + descendente. Com a Temple Std a 12 px da
    12x13. Sem conseguir medir (fonte so de bitmap, por exemplo), estima.
    """
    px = letra['tamanho']
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(arquivo(letra['fonte'], px), px)
        sobe, desce = f.getmetrics()
        larg = max(f.getlength(chr(c)) for c in range(33, 127))
        return max(1, math.ceil(larg)), max(1, sobe + desce)
    except Exception:
        return max(1, math.ceil(px * 0.6)), max(1, math.ceil(px * 1.2))

# --- escolha e aplicada -----------------------------------------------------------

def _letra(v, onde, base):
    if not isinstance(v, dict):
        raise ValueError('"%s" e {"fonte": NOME, "tamanho": PX}' % onde)
    fonte = v.get('fonte', base['fonte'])
    px = v.get('tamanho', base['tamanho'])
    if not isinstance(fonte, str) or not fonte.strip():
        raise ValueError('%s: "fonte" e o nome de uma fonte instalada' % onde)
    if isinstance(px, bool) or not isinstance(px, (int, float)) or px != int(px) \
            or not MIN_PX <= px <= MAX_PX:
        raise ValueError('%s: "tamanho" e um numero inteiro de pixels, de %d a %d'
                         % (onde, MIN_PX, MAX_PX))
    return {'fonte': nome_certo(fonte.strip()), 'tamanho': int(px)}

def _escala(v):
    if v in (None, 'auto'):
        return 'auto'
    if isinstance(v, str) and v.isdigit():
        v = int(v)
    if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= MAX_ESCALA:
        return v
    raise ValueError('"escala" e "auto" ou um numero de 1 a %d' % MAX_ESCALA)

def calcula(tema):
    """tema.json (ja lido) -> fontes e escala. ValueError se algo estiver errado."""
    f = {'escala': _escala(tema.get('escala'))}
    for k in LETRAS:
        f[k] = _letra(tema.get(k, PADRAO[k]), k, PADRAO[k])
    return f

def aplicada():
    """O que esta aplicado (fontes.json); o padrao se nao houver."""
    try:
        f = json.load(open(arq_aplicada()))
        return {'escala': _escala(f.get('escala')),
                **{k: {'fonte': str(f[k]['fonte']), 'tamanho': int(f[k]['tamanho'])}
                   for k in LETRAS}}
    except (OSError, ValueError, KeyError, TypeError):
        return json.loads(json.dumps(PADRAO))

def escala_pedida():
    """A escala aplicada: None para auto. Le so o fontes.json, sem o fontconfig
    (o escala.py chama isto em todo processo da sessao)."""
    try:
        v = _escala(json.load(open(arq_aplicada())).get('escala'))
    except (OSError, ValueError, AttributeError):
        return None
    return None if v == 'auto' else v

def grava_aplicada(f):
    import paleta
    paleta._grava(arq_aplicada(), json.dumps(f, indent=2, ensure_ascii=False) + '\n')

def para_gerar():
    """Para os geradores de tema: a que o paleta.aplica passa, ou a aplicada."""
    v = os.environ.get('TEMPLEOS_FONTES', '')
    return json.loads(v) if v else aplicada()

def no_kitty(conf, letra):
    """Troca font_family e font_size do kitty.conf do repositorio."""
    linhas = []
    for l in conf.splitlines(True):
        if l.startswith('font_family '):
            l = 'font_family      %s\n' % letra['fonte']
        elif l.startswith('font_size '):
            l = 'font_size        %g\n' % (letra['tamanho'] * 0.75)   # pt a 96 DPI
        linhas.append(l)
    return ''.join(linhas)

def no_css(letra):
    return 'font: %dpx "%s";' % (letra['tamanho'], letra['fonte'].replace('"', '\\"'))

# --- linha de comando ---------------------------------------------------------------

def _texto_escala(f):
    import escala
    fixa = os.environ.get('TEMPLEOS_ESCALA', '').strip()
    t = escala.tamanho_tela()
    if f['escala'] != 'auto':
        s = '%dx' % f['escala']
    else:
        s = 'auto (%dx nesta tela)' % escala.calcula(*t) if t else 'auto'
    if t and f['escala'] != 'auto' and escala.calcula(*t) != f['escala'] and not fixa:
        s += ' (nesta tela cabe ate %dx: fica %dx)' % (escala.maxima(*t), escala.calcula(*t))
    if fixa:
        s += ' (TEMPLEOS_ESCALA=%s no ambiente manda mais)' % fixa
    return s

def mostra():
    f = aplicada()
    print('escala    %s' % _texto_escala(f))
    for k in LETRAS:
        print('%-9s %s, %d px' % (k, f[k]['fonte'], f[k]['tamanho']), end='')
        if k == 'terminal':
            print('  (celula %dx%d)' % celula(f[k]), end='')
        print()
    if f['terminal']['fonte'] == 'Temple Std' and f['terminal']['tamanho'] % 8:
        print('  a Temple Std e de pixels: so sai com todos os tracos iguais em 8, 16, 24...')

def lista(trecho=''):
    todas = familias(mono=True) or {}
    nomes = sorted(n for k, n in todas.items() if trecho.lower() in k)
    print('\n'.join(nomes) if nomes else 'nenhuma fonte monoespacada com "%s"' % trecho)

def escolhe(alvo, valor):
    """Grava no tema.json e aplica. valor None = volta ao padrao."""
    import paleta
    tema = paleta.le_tema()
    for k in ([alvo] if alvo else ['escala', *LETRAS]):
        if valor is None:
            tema.pop(k, None)
        else:
            tema[k] = valor
    try:
        certo = calcula(tema)
    except ValueError as e:
        print('fontes: %s' % e, file=sys.stderr)
        return False
    if alvo in LETRAS and valor is not None:
        tema[alvo] = certo[alvo]     # o nome como o fontconfig escreve
    os.makedirs(pasta_config(), exist_ok=True)
    paleta._grava(paleta.arq_tema(), json.dumps(tema, indent=2, ensure_ascii=False) + '\n')
    if not paleta.aplica():
        return False
    mostra()
    return True

# a ajuda do comando Fonte do zsh; cabe em 52 colunas
AJUDA = """Fonte: fontes, tamanhos e escala da sessao.
Muda na hora; o Thunar so se nao tiver janela
aberta.

Uso:
  Fonte                     o que esta aplicado
  Fonte terminal [FONTE] PX fonte do terminal
  Fonte thunar [FONTE] PX   fonte do Thunar
  Fonte escala auto|1|2|3|4 tamanho do pixel do
                            TempleOS (molduras,
                            menu, fundo)
  Fonte padrao [terminal|thunar|escala]
                            volta ao de fabrica
                            (sem nome: tudo)
  Fonte lista [TRECHO]      fontes monoespacadas
                            instaladas
  Fonte --help              esta ajuda

Sem FONTE, so o tamanho muda. Temple Std sai com
todos os tracos iguais em 8, 16, 24 px.

Exemplos:
  Fonte terminal 16
  Fonte terminal "Ac437 IBM VGA 8x16" 16
  Fonte lista vga
  Fonte escala auto

Fica gravado em
  %s"""

def main(a):
    if a and a[0] in ('-h', '--help', 'ajuda'):
        import paleta
        print(AJUDA % paleta.arq_tema().replace(os.path.expanduser('~'), '~', 1))
        return True
    if not a:
        mostra()
    elif a[0] == 'lista' and len(a) <= 2:
        lista(a[1] if len(a) > 1 else '')
    elif a[0] in LETRAS and len(a) in (2, 3) and a[-1].isdigit():
        atual = aplicada()[a[0]]
        fonte = a[1] if len(a) == 3 else atual['fonte']
        return escolhe(a[0], {'fonte': fonte, 'tamanho': int(a[-1])})
    elif a[0] == 'escala' and len(a) == 2:
        v = a[1] if a[1] == 'auto' else int(a[1]) if a[1].isdigit() else a[1]
        return escolhe('escala', v)
    elif a[0] == 'padrao' and len(a) <= 2 and (len(a) == 1 or a[1] in ('escala',) + LETRAS):
        return escolhe(a[1] if len(a) > 1 else None, None)
    else:
        print(__doc__.split('Uso:')[1].rstrip())
        return False
    return True

if __name__ == '__main__':
    sys.path.insert(0, AQUI)
    sys.exit(0 if main(sys.argv[1:]) else 1)
