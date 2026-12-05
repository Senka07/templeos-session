"""Man pages e arquivos do Linux como documentos DolDoc, para o leitor.

O original nao tem man: a ajuda e o proprio codigo, em DolDoc. Aqui a man page
sai do `man` ja formatada (MAN_KEEP_FORMATTING: negrito e sublinhado como
SGR, links como OSC 8) e vira DolDoc com as cores da ajuda do original:
titulo centralizado em roxo ($FG,5$$TX+CX$, como em Doc/KeyAlloc.DD),
secoes em roxo, negrito (opcoes, comandos) em verde como as teclas do
KeyAlloc, sublinhado (argumentos) sublinhado. Referencias como dircolors(1)
viram links MP:, que o leitor segue.

Tipos de link novos, que o original nao tem (ver leitor.py, segue()):
  MP:nome ou MP:nome(secao)   man page
  LF:/caminho                 arquivo de texto do Linux
"""
import os, re, subprocess

import doldoc
from texto import para_glifos

ROXO, VERDE = 5, 2
MAX_LINHAS = 20000

# O que a fonte nao tem e para_glifos jogaria fora
TROCAS = {'\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '--',
          '\u2212': '-', '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"',
          '\u2022': '*', '\u00b7': '*', '\u2026': '...', '\u00a0': ' ', '\u2032': "'",
          '\u27e8': '<', '\u27e9': '>', '\u2190': '<-', '\u2192': '->', '\u00a9': '(C)',
          '\u00ae': '(R)', '\u2122': '(TM)'}

_TOKEN = re.compile(r'\x1b\[([0-9;]*)m|\x1b\]8;[^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[^a-zA-Z]*[a-zA-Z]|(.)\x08(.)|(.)',
                    re.S)
REF = re.compile(r'(?<![\w./-])([A-Za-z_][\w.:+-]*)\(([0-9][a-z]*)\)')

def glifos(s):
    """Texto Unicode em glifos da fonte, com cifrao escapado para o DolDoc."""
    s = ''.join(TROCAS.get(c, c) for c in s)
    return para_glifos(s).replace('$', '$$')

def _celulas(linha):
    """[(caractere, negrito, sublinhado)] de uma linha com SGR ou com sobreimpressao."""
    r, neg, sub = [], False, False
    for m in _TOKEN.finditer(linha):
        if m.group(1) is not None:
            for p in (m.group(1) or '0').split(';'):
                p = int(p or 0)
                if p == 0:
                    neg = sub = False
                elif p == 1:
                    neg = True
                elif p in (3, 4):        # italico tambem vira sublinhado, como no terminal
                    sub = True
                elif p == 22:
                    neg = False
                elif p in (23, 24):
                    sub = False
        elif m.group(2) is not None:     # X\bX negrito, _\bX sublinhado (nroff antigo)
            a, b = m.group(2), m.group(3)
            if a == '_' and b != '_':
                r.append((b, neg, True))
            else:
                r.append((b, True, sub))
        elif m.group(4) is not None:
            r.append((m.group(4), neg, sub))
    return r

def _linha_dd(cels, titulo_secao, com_links=True):
    texto = ''.join(c for c, _, _ in cels)
    links = {m.start(): m for m in REF.finditer(texto)} if com_links else {}
    out, i, estado = [], 0, (False, False)

    def muda(novo):
        nonlocal estado
        if novo == estado:
            return
        neg, sub = novo
        if neg != estado[0]:
            out.append('$FG,%d$' % (ROXO if titulo_secao else VERDE) if neg else '$FG$')
        if sub != estado[1]:
            out.append('$UL,1$' if sub else '$UL,0$')
        estado = novo

    while i < len(cels):
        if i in links:
            m = links[i]
            muda((False, False))
            out.append('$LK,"%s",A="MP:%s(%s)"$' % (glifos(m[0]).replace('"', ''), m[1], m[2]))
            i = m.end()
            continue
        c, neg, sub = cels[i]
        muda((neg, sub if c != ' ' else estado[1]))
        out.append(glifos(c))
        i += 1
    muda((False, False))
    return ''.join(out)

def de_man(saida):
    """Texto do `man` (com SGR) em DolDoc."""
    linhas = saida.split('\n')
    while linhas and not linhas[-1].strip():
        linhas.pop()
    dd = ['$WW,0$']
    for n, linha in enumerate(linhas[:MAX_LINHAS]):
        cels = _celulas(linha)
        texto = ''.join(c for c, _, _ in cels)
        if n == 0:
            # "LS(1)    User Commands    LS(1)": centralizado, como os titulos da ajuda
            partes = texto.split()
            meio = ' '.join(partes[1:-1]) if len(partes) > 2 else ''
            titulo = partes[0] + ('  ' + meio if meio else '') if partes else ''
            dd.append('$FG,%d$$TX+CX,"%s"$$FG$' % (ROXO, glifos(titulo).replace('"', '')))
            continue
        # cabecalho de secao: comeca na coluna 0 e e todo negrito
        secao = bool(cels) and cels[0][0] != ' ' and all(neg for c, neg, _ in cels if c != ' ')
        # a ultima linha repete o nome da pagina: nao e referencia
        dd.append(_linha_dd(cels, secao, n != len(linhas) - 1))
    return '\n'.join(dd) + '\n'

def _nome_secao(alvo):
    m = re.match(r'\s*([^\s()]+)\s*(?:\(([0-9][a-z]*)\))?\s*$', alvo)
    if not m or m[1].startswith('-'):
        raise doldoc.Erro('Bad manual page name: ' + alvo)
    return m[1], m[2]

_cache = {}

def man(alvo, largura=80):
    """Documento da man page 'nome' ou 'nome(secao)', formatada na largura do leitor."""
    nome, secao = _nome_secao(alvo)
    largura = max(40, min(int(largura), 200))
    chave = (nome, secao, largura)
    if chave in _cache:
        return _cache[chave]
    env = dict(os.environ, MANWIDTH=str(largura), MAN_KEEP_FORMATTING='1',
               MANPAGER='cat', PAGER='cat')
    env.pop('GROFF_NO_SGR', None)
    # sem '--': o man-db procuraria uma pagina chamada '--' na secao
    cmd = ['man', '-P', 'cat'] + ([secao] if secao else []) + [nome]
    try:
        r = subprocess.run(cmd, capture_output=True, env=env, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise doldoc.Erro('man: %s' % e)
    if r.returncode != 0 or not r.stdout.strip():
        raise doldoc.Erro('No manual entry for ' + (nome + ('(%s)' % secao if secao else '')))
    doc = doldoc.Documento('Man: %s%s' % (nome, '(%s)' % secao if secao else ''),
                           de_man(r.stdout.decode('utf-8', 'replace')))
    _cache[chave] = doc
    return doc

def arquivo(caminho):
    """Arquivo de texto do Linux. Codigo HolyC (.HC, .HH) sai com o realce do original."""
    caminho = os.path.abspath(os.path.expanduser(caminho))
    try:
        with open(caminho, 'rb') as f:
            d = f.read(4 << 20)
    except OSError as e:
        raise doldoc.Erro('%s: %s' % (caminho, e.strerror))
    if b'\0' in d[:8192]:
        raise doldoc.Erro('Not a text file: ' + caminho)
    texto = d.decode('utf-8', 'replace')
    linhas = texto.split('\n')
    if len(linhas) > MAX_LINHAS:
        linhas = linhas[:MAX_LINHAS] + ['', '[...]']
    # linha a linha: para_glifos tira os caracteres de controle, inclusive o tab
    texto = '\n'.join(para_glifos(''.join(TROCAS.get(c, c) for c in l.expandtabs(8)))
                      for l in linhas)
    fonte = os.path.splitext(caminho)[1].upper() in doldoc.FONTE_EXT
    return doldoc.Documento(caminho, texto, plano=True, fonte=fonte)
