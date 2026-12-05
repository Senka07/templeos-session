#!/usr/bin/env python3
"""Papel de parede: uma imagem sua atras do monitor de tarefas.

O original nao tem isto: o WallPaper() de Adam/WallPaper.HC e azul liso. Mas
a imagem e desenhada do jeito dele: convertida na resolucao do TempleOS (a
tela dividida pela escala, 640x512 numa 1280x1024) e ampliada sem suavizar,
como o resto da sessao, com as cores da paleta (paleta.py). O monitor de
tarefas continua por cima, cada letra na sua celula azul.

No tema.json:
  "fundo": {"imagem": "~/Imagens/x.png", "filtro": "traco",
            "ajuste": "caber", "posicao": "direita", "area": "livre"},
  "monitor": "compacto"

filtro (cada imagem com o seu):
  traco   so o desenho: as linhas em "tinta" (BLUE), as partes escuras em
          "sombra" (LTBLUE; null tira), o resto em "papel" (WHITE). Num desenho
          as linhas sao as dele; numa foto, as bordas viram traco (XDoG).
  cores   as 16 cores da paleta, com pontilhado (Floyd-Steinberg), como a
          VGA mostraria uma foto.
  livre   a imagem como ela e, no tamanho da tela, sem pixel grande.
area:     livre (entre a linha de status e o monitor de tarefas, sem nada por
          cima) ou tela (a tela toda, com o monitor escrito por cima)
ajuste:   caber (inteira, azul em volta) ou cobrir (enche a area, corta o resto)
posicao:  centro, esquerda ou direita: para onde vai a imagem que nao enche a tela
tinta, papel, sombra: nomes de cor da paleta (BLUE, LTBLUE, WHITE...)

O monitor de tarefas (fundo.py) tem tres tamanhos, por CPU:
  completo  as 2 tarefas que mais usaram a CPU, cada uma com a linha amarela
            de onde o kernel parou as threads dela (o WallPaper() do original)
  compacto  1 tarefa, sem a linha amarela (o padrao)
  minimo    so a carga e as trocas de contexto
A faixa dele tem altura fixa (a do tamanho escolhido), para a imagem acima nao
mudar de tamanho a cada segundo, e nunca passa de 40% da tela: se nao couber
(tela pequena, muitas CPUs), o monitor desce para o tamanho seguinte.

A parte transparente de um PNG mostra o azul do fundo. O resultado fica em
~/.cache/templeos/: converter so de novo quando imagem, opcoes, paleta ou
tamanho da tela mudarem.

Uso:
  papel.py                          mostra o atual
  papel.py IMAGEM [FILTRO] [--ajuste A] [--posicao P] [--area R]   escolhe
  papel.py nenhum                   volta ao azul liso
  papel.py monitor [MODO]           mostra ou troca o tamanho do monitor
  papel.py previa IMAGEM FILTRO SAIDA.png [LxA] [E]     so gera, para ver
"""
import hashlib, json, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import paleta

# a ajuda do comando Fundo do zsh (Fundo --help); cabe em 52 colunas, a
# largura do terminal no arranjo do boot
AJUDA = """Fundo: papel de parede da sessao TempleOS.
Muda na hora, sem reiniciar nada: o fundo olha o
tema.json a cada 2 s.

Uso:
  Fundo                  mostra o que esta aplicado
  Fundo IMAGEM [FILTRO] [OPCOES]
                         poe a imagem no fundo
  Fundo nenhum           volta ao azul liso
  Fundo monitor [MODO]   tamanho do monitor de
                         tarefas: completo, compacto
                         ou minimo
  Fundo previa IMAGEM FILTRO SAIDA.png
                         so gera a imagem, para ver
  Fundo --help           esta ajuda

FILTRO e OPCOES que nao forem ditos ficam como
estavam.

FILTRO:
  traco    so o desenho, em azul e branco
  cores    as 16 cores da paleta, pontilhadas
  livre    a imagem como ela e

OPCOES:
  --ajuste caber     a imagem inteira, azul em volta
           cobrir    enche a area, corta o que sobra
  --posicao centro|esquerda|direita
                     caber: para onde vai a imagem
                     cobrir: que lado fica
  --area livre       entre a linha de status e o
                     monitor de tarefas
         tela        a tela toda, monitor por cima

Exemplos:
  Fundo ~/Imagens/x.png
  Fundo ~/Imagens/x.png cores --ajuste cobrir
  Fundo ~/Imagens/x.png --area tela
  Fundo monitor minimo

Fica gravado na secao "fundo" de
  %s
que tambem pode ser editado a mao. As cores do
traco (tinta, papel, sombra) so por la: o inicio
de sessao/papel.py explica."""

def ajuda(saida=sys.stdout):
    arq = paleta.arq_tema().replace(os.path.expanduser('~'), '~', 1)
    print(AJUDA % arq, file=saida)

VERSAO = 3   # sobe quando a conversao mudar, para o cache velho nao valer
FILTROS = ('traco', 'cores', 'livre')
AJUSTES = ('caber', 'cobrir')
POSICOES = ('centro', 'esquerda', 'direita')
AREAS = ('livre', 'tela')
PADRAO = {'filtro': 'traco', 'ajuste': 'caber', 'posicao': 'centro', 'area': 'livre',
          'tinta': 'BLUE', 'papel': 'WHITE', 'sombra': 'LTBLUE'}
MONITORES = ('completo', 'compacto', 'minimo')   # do maior para o menor
FAIXA_MAX = 0.4   # parte da altura da tela que o monitor pode ocupar

def monitor(tema=None):
    tema = paleta.le_tema() if tema is None else tema
    m = tema.get('monitor', 'compacto')
    if m not in MONITORES:
        raise ValueError('monitor "%s" nao existe (ha: %s)' % (m, ', '.join(MONITORES)))
    return m

def linhas_monitor(modo, ncpu):
    """Linhas de texto do monitor (ver Estado.amostra_tarefas no fundo.py)."""
    # 3 de totais (memoria/disco, titulo deles, ProgressBars) e, por CPU, a
    # linha dela mais as das tarefas; o cabecalho das tarefas so se houver tarefa
    por_cpu = {'completo': 1 + 2 * 2, 'compacto': 1 + 1, 'minimo': 1}[modo]
    return 3 + ncpu * por_cpu + (modo != 'minimo')

def faixa(pedido, ncpu, linhas_tela):
    """(modo que cabe, linhas da faixa): o pedido, ou o menor seguinte que caiba."""
    limite = max(4, int(linhas_tela * FAIXA_MAX))
    for modo in MONITORES[MONITORES.index(pedido):]:
        if linhas_monitor(modo, ncpu) <= limite:
            return modo, linhas_monitor(modo, ncpu)
    return 'minimo', limite   # nem o minimo cabe: corta as CPUs de cima

def regiao(o, larg, alt, e, linhas_faixa):
    """(x, y, largura, altura) em pixels de tela onde a imagem pode ficar."""
    if o['area'] == 'tela':
        return 0, 0, larg, alt
    c = 8 * e   # uma celula de texto: a linha de status em cima, a faixa embaixo
    return 0, c, larg, max(c, (alt // c - linhas_faixa - 1) * c)

def opcoes(tema=None):
    """A secao "fundo" do tema.json com os padroes, ou None (azul liso)."""
    tema = paleta.le_tema() if tema is None else tema
    f = tema.get('fundo')
    if not isinstance(f, dict) or not f.get('imagem'):
        return None
    o = dict(PADRAO, **f)
    o['imagem'] = os.path.abspath(os.path.expanduser(o['imagem']))
    for chave, validos in (('filtro', FILTROS), ('ajuste', AJUSTES), ('posicao', POSICOES),
                           ('area', AREAS)):
        if o[chave] not in validos:
            raise ValueError('fundo: %s "%s" nao existe (ha: %s)' % (chave, o[chave], ', '.join(validos)))
    for chave in ('tinta', 'papel', 'sombra'):
        if o[chave] is not None and str(o[chave]).upper() not in paleta.NOMES:
            raise ValueError('fundo: %s "%s" nao e cor da paleta' % (chave, o[chave]))
    return o

# --- conversao ------------------------------------------------------------------

def _gauss(a, sigma):
    """Blur gaussiano separavel em numpy (o GaussianBlur do Pillow nao aceita float)."""
    import numpy as np
    r = max(1, int(3 * sigma + 0.5))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-x * x / (2 * sigma * sigma))
    k /= k.sum()
    for eixo in (0, 1):
        p = np.pad(a, [(r, r) if e == eixo else (0, 0) for e in (0, 1)], mode='edge')
        n = a.shape[eixo]
        a = sum(k[i] * (p[i:i + n] if eixo == 0 else p[:, i:i + n]) for i in range(2 * r + 1))
    return a

def _traco(img, cores, o):
    """XDoG (Winnemoller, 2012): diferenca de dois blurs, com limiar suave.

    Onde a imagem escurece de repente (uma linha, uma borda) a diferenca fica
    negativa e vira tinta. Nos desenhos ja de traco as linhas sao as deles; nas
    fotos sao as bordas. A sombra e so o escuro largo, por luminancia.
    """
    import numpy as np
    from PIL import Image
    rgba = np.asarray(img, dtype=np.float32) / 255
    cinza = rgba[..., :3] @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    # imagem lavada ou escura demais: estica para 2%..98%
    baixo, alto = np.percentile(cinza, (2, 98))
    cinza = np.clip((cinza - baixo) / max(alto - baixo, 1e-3), 0, 1)
    g1, g2 = _gauss(cinza, 0.7), _gauss(cinza, 0.7 * 1.6)
    d = g1 - 0.98 * g2
    tinta = d < -0.012
    idx = np.full(cinza.shape, paleta.NOMES.index(o['papel'].upper()), dtype=np.uint8)
    if o['sombra']:
        idx[_gauss(cinza, 1.0) < 0.28] = paleta.NOMES.index(o['sombra'].upper())
    idx[tinta] = paleta.NOMES.index(o['tinta'].upper())
    rgb = np.array([paleta.rgb255(c) for c in cores], dtype=np.uint8)[idx]
    alfa = (rgba[..., 3] >= 0.5).astype(np.uint8) * 255
    return Image.fromarray(np.dstack([rgb, alfa]), 'RGBA')

def _cores(img, cores):
    from PIL import Image
    pal = Image.new('P', (1, 1))
    lista = [v for c in cores for v in paleta.rgb255(c)]
    pal.putpalette(lista + lista[:3] * (256 - 16))   # o resto repete a 1a: nunca escolhida a mais
    alfa = img.getchannel('A').point(lambda v: 255 if v >= 128 else 0)
    q = img.convert('RGB').quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG).convert('RGBA')
    q.putalpha(alfa)
    return q

def _encaixa(w0, h0, larg, alt, o):
    """(largura, altura, x, y) da imagem numa area larg x alt."""
    f = (min if o['ajuste'] == 'caber' else max)(larg / w0, alt / h0)
    w, h = max(1, round(w0 * f)), max(1, round(h0 * f))
    x = {'centro': (larg - w) // 2, 'esquerda': 0, 'direita': larg - w}[o['posicao']]
    return w, h, x, (alt - h) // 2

def converte(o, cores, larg, alt, e, reg=None):
    """A imagem pronta: RGBA larg x alt, transparente onde aparece o azul.

    reg: (x, y, largura, altura) da tela onde ela cabe (regiao()); padrao, a tela.
    """
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(o['imagem'])).convert('RGBA')
    livre = o['filtro'] == 'livre'
    rx, ry, rw, rh = reg or (0, 0, larg, alt)
    # o filtro roda na grade do TempleOS (tela / escala), depois amplia sem suavizar
    if livre:
        gl, ga = larg, alt
    else:
        gl, ga = -(-larg // e), -(-alt // e)
        rx, ry, rw, rh = rx // e, ry // e, (rx + rw) // e - rx // e, (ry + rh) // e - ry // e
    w, h, x, y = _encaixa(img.width, img.height, rw, rh, o)
    x, y = x + rx, y + ry
    img = img.resize((w, h), Image.Resampling.LANCZOS)
    if o['filtro'] == 'traco':
        img = _traco(img, cores, o)
    elif o['filtro'] == 'cores':
        img = _cores(img, cores)
    # no "cobrir" a imagem passa da regiao: corta nela, senao vaza para tras
    # do monitor de tarefas e da linha de status
    caixa = Image.new('RGBA', (rw, rh), (0, 0, 0, 0))
    caixa.paste(img, (x - rx, y - ry))
    tela = Image.new('RGBA', (gl, ga), (0, 0, 0, 0))
    tela.paste(caixa, (rx, ry))
    if not livre and e > 1:
        tela = tela.resize((gl * e, ga * e), Image.Resampling.NEAREST).crop((0, 0, larg, alt))
    return tela

def pasta_cache():
    base = os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
    return os.path.join(base, 'templeos')

def chave(o, cores, larg, alt, e, reg):
    st = os.stat(o['imagem'])
    dados = json.dumps([VERSAO, o, cores, larg, alt, e, reg, st.st_mtime_ns, st.st_size],
                       sort_keys=True)
    return hashlib.sha1(dados.encode()).hexdigest()[:16]

def pronto(o, cores, larg, alt, e, reg=None):
    """Caminho do PNG convertido; converte (e limpa os velhos) se ainda nao existe."""
    pasta = pasta_cache()
    reg = list(reg or (0, 0, larg, alt))
    caminho = os.path.join(pasta, 'fundo-%s.png' % chave(o, cores, larg, alt, e, reg))
    if not os.path.exists(caminho):
        os.makedirs(pasta, exist_ok=True)
        tmp = caminho + '.novo.png'
        converte(o, cores, larg, alt, e, reg).save(tmp)
        os.replace(tmp, caminho)
        for f in os.listdir(pasta):   # um por tela basta: os outros sao de antes
            if f.startswith('fundo-') and f != os.path.basename(caminho) and not f.endswith('.novo.png'):
                try:
                    os.remove(os.path.join(pasta, f))
                except OSError:
                    pass
    return caminho

# --- linha de comando -------------------------------------------------------------

def _grava_fundo(f):
    tema = paleta.le_tema()
    if f is None:
        tema.pop('fundo', None)
    else:
        tema['fundo'] = f
    os.makedirs(paleta.pasta_config(), exist_ok=True)
    paleta._grava(paleta.arq_tema(), json.dumps(tema, indent=2, ensure_ascii=False) + '\n')

def main(a):
    if a and a[0] in ('-h', '--help', 'ajuda'):
        ajuda()
        return 0
    if not a:
        try:
            o = opcoes()
        except ValueError as e:
            print(e)
            return 1
        print('azul liso' if o is None else '%(imagem)s\n  filtro %(filtro)s, ajuste %(ajuste)s, posicao %(posicao)s, area %(area)s' % o)
        return 0
    if a == ['nenhum']:
        _grava_fundo(None)
        return 0
    if a[0] == 'monitor':
        tema = paleta.le_tema()
        if len(a) == 1:
            print(monitor(tema))
            return 0
        if a[1] not in MONITORES:
            print('monitor: %s' % ' | '.join(MONITORES), file=sys.stderr)
            return 1
        tema['monitor'] = a[1]
        os.makedirs(paleta.pasta_config(), exist_ok=True)
        paleta._grava(paleta.arq_tema(), json.dumps(tema, indent=2, ensure_ascii=False) + '\n')
        return 0
    if a[0] == 'previa' and len(a) >= 4:
        larg, alt = (int(v) for v in (a[4] if len(a) > 4 else '1280x1024').split('x'))
        e = int(a[5]) if len(a) > 5 else 2
        o = dict(PADRAO, imagem=os.path.abspath(os.path.expanduser(a[1])), filtro=a[2])
        from PIL import Image
        _, n = faixa(monitor(), os.cpu_count() or 1, alt // (8 * e))
        img = converte(o, paleta.atual(), larg, alt, e, regiao(o, larg, alt, e, n))
        azul = Image.new('RGBA', img.size, paleta.rgb255(paleta.atual()[1]) + (255,))
        Image.alpha_composite(azul, img).convert('RGB').save(a[3])
        return 0
    imagem = os.path.expanduser(a[0])
    if not os.path.isfile(imagem):
        print('nao achei a imagem %s (Fundo --help mostra o uso)' % imagem, file=sys.stderr)
        return 1
    f = dict((paleta.le_tema().get('fundo') or {}))
    f['imagem'] = os.path.abspath(imagem)
    resto = a[1:]
    if resto and not resto[0].startswith('--'):
        f['filtro'] = resto.pop(0)
    while len(resto) >= 2 and resto[0] in ('--ajuste', '--posicao', '--area'):
        f[resto[0][2:]] = resto[1]
        resto = resto[2:]
    if resto:
        print('nao entendi: %s' % ' '.join(resto), file=sys.stderr)
        ajuda(sys.stderr)
        return 2
    try:
        opcoes({'fundo': f})
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    _grava_fundo(f)
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
