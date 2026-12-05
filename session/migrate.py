#!/usr/bin/env python3
"""One-time migration of an install made before the project switched to English.

Until December 2026 the code, the config files and their keys had Portuguese
names (tema.json, sessao.conf, "paleta", TEMPLEOS_ESCALA...). This converts
what an older install left in ~/.config/templeos and ~/.cache/templeos to the
current names, once: after it nothing old is left and this does nothing.
Before touching anything it copies the whole folder to
~/.config/templeos.backup-<date>.

install.sh calls it before the rest; by hand:  python3 session/migrate.py [HOME]
"""
import json, os, re, shutil, sys, time

PALETTES = {'cinza': 'gray', 'ambar': 'amber', 'fosforo': 'green', 'noite': 'night'}
FILTERS = {'traco': 'lineart', 'cores': 'colors', 'livre': 'original'}
FITS = {'caber': 'contain', 'cobrir': 'cover'}
POSITIONS = {'centro': 'center', 'esquerda': 'left', 'direita': 'right'}
AREAS = {'livre': 'free', 'tela': 'screen'}
MONITORS = {'completo': 'full', 'compacto': 'compact', 'minimo': 'minimal'}
WALLPAPER_KEYS = {'imagem': 'image', 'filtro': 'filter', 'ajuste': 'fit', 'posicao': 'position',
                  'tinta': 'ink', 'papel': 'paper', 'sombra': 'shadow'}
ACTIONS = {'hino': 'godsong', 'passagem': 'passage', 'biblia': 'bible', 'sair': 'logout',
           'ajuda': 'help'}
MENU_KEYS = {'cabecalho': 'header', 'icones': 'icons', 'rotulo': 'label', 'acao': 'action'}
# Longest first: TEMPLEOS_ESCALA must not eat TEMPLEOS_ESCALA_ANTERIOR
VARIABLES = sorted({
    'SESSAO': 'SESSION', 'ESCALA_ANTERIOR': 'PREVIOUS_SCALE', 'ESCALA': 'SCALE',
    'TEMA_GTK': 'GTK_THEME', 'ICONES_GTK': 'GTK_ICONS', 'TEMA': 'THEME',
    'BLOQUEIO_MIN': 'LOCK_MIN', 'RESERVA_BLOQUEIO': 'FALLBACK_LOCK', 'TRAVA': 'LOCKER',
    'BARRAMENTO_USUARIO': 'USER_BUS', 'ESCONDE': 'HIDE', 'RESOLUCAO': 'RESOLUTION',
    'BIPE': 'BEEP', 'BANDEJA_CORES': 'TRAY_COLORS', 'BANDEJA': 'TRAY', 'TECLA': 'LAST_KEY',
    'FUNDO_TESTE': 'WALLPAPER_TEST', 'TELA_ACESA': 'SCREEN_ON', 'TELA': 'SCREEN',
    'RAIZ': 'ROOT', 'PALETA_TESTE': 'PALETTE_TEST', 'PALETA': 'PALETTE',
    'MENU_INICIAL': 'START_MENU', 'BOAS_VINDAS': 'WELCOME', 'FONTES': 'FONTS',
}.items(), key=lambda kv: -len(kv[0]))
# Made again by install.sh; the old copies just go
REBUILT = ('paleta.txt', 'fontes.json', 'tema-app.so', 'trava', 'trava.log', 'fonte8x8.h')

def rename_variables(text):
    for old, new in VARIABLES:
        text = re.sub(r'\bTEMPLEOS_%s\b' % old, 'TEMPLEOS_' + new, text)
    return text

def font_spec(v):
    if not isinstance(v, dict):
        return v
    return {{'fonte': 'font', 'tamanho': 'size'}.get(k, k): x for k, x in v.items()}

def theme(old):
    new = {}
    for k, v in old.items():
        if k == 'paleta':
            new['palette'] = PALETTES.get(v, v)
        elif k == 'cores':
            new['colors'] = v
        elif k == 'escala':
            new['scale'] = v
        elif k in ('terminal', 'thunar'):
            new[k] = font_spec(v)
        elif k == 'monitor':
            new['monitor'] = MONITORS.get(v, v)
        elif k == 'fundo' and isinstance(v, dict):
            w = {}
            for wk, wv in v.items():
                wk = WALLPAPER_KEYS.get(wk, wk)
                table = {'filter': FILTERS, 'fit': FITS, 'position': POSITIONS,
                         'area': AREAS}.get(wk)
                w[wk] = table.get(wv, wv) if table and isinstance(wv, str) else wv
            new['wallpaper'] = w
        else:
            new[k] = v
    return new

def menu(text, default_comment):
    """menu.json as text, so the person's layout (one icon per line) stays."""
    text = re.sub(r'"(%s)"(\s*:)' % '|'.join(MENU_KEYS),
                  lambda m: '"%s"%s' % (MENU_KEYS[m[1]], m[2]), text)
    text = re.sub(r'("action"\s*:\s*)"(%s)"' % '|'.join(ACTIONS),
                  lambda m: '%s"%s"' % (m[1], ACTIONS[m[2]]), text)
    text = rename_variables(text)
    if default_comment:
        text = re.sub(r'("_comment"\s*:\s*)"(?:\\.|[^"\\])*"',
                      lambda m: m[1] + json.dumps(default_comment, ensure_ascii=False), text, count=1)
    json.loads(text)   # still valid, or the migration stops here
    return text

def write_json(path, data):
    with open(path + '.tmp', 'w') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write('\n')
    os.replace(path + '.tmp', path)

def main(home):
    cfg = os.path.join(home, '.config', 'templeos')
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    old_names = ('tema.json', 'sessao.conf', 'programas.json', 'menu.json') + REBUILT
    old = [n for n in old_names if os.path.exists(os.path.join(cfg, n))]
    menu_path = os.path.join(cfg, 'menu.json')
    old_menu = False
    if os.path.exists(menu_path):
        try:
            old_menu = 'icones' in json.load(open(menu_path))
        except ValueError:
            pass
    if old == ['menu.json'] and not old_menu:
        old = []
    if old:
        backup = '%s.backup-%s' % (cfg, time.strftime('%Y%m%d-%H%M%S'))
        shutil.copytree(cfg, backup, symlinks=True)
        print('migrating %s to the English names (copy in %s)' % (cfg, backup))
        p = lambda n: os.path.join(cfg, n)
        if os.path.exists(p('tema.json')):
            if not os.path.exists(p('theme.json')):
                write_json(p('theme.json'), theme(json.load(open(p('tema.json')))))
            os.remove(p('tema.json'))
        if os.path.exists(p('sessao.conf')):
            if not os.path.exists(p('session.conf')):
                t = rename_variables(open(p('sessao.conf')).read())
                open(p('session.conf'), 'w').write(t.replace('sessao.conf', 'session.conf')
                                                    .replace('sessao.sh', 'session.sh'))
            os.remove(p('sessao.conf'))
        if os.path.exists(p('programas.json')):
            if not os.path.exists(p('programs.json')):
                open(p('programs.json'), 'w').write(rename_variables(open(p('programas.json')).read()))
            os.remove(p('programas.json'))
        if old_menu:
            try:
                comment = json.load(open(os.path.join(repo, 'session', 'config', 'menu.json')))['_comment']
            except (OSError, ValueError, KeyError):
                comment = None
            with open(menu_path + '.tmp', 'w') as f:
                f.write(menu(open(menu_path).read(), comment))
            os.replace(menu_path + '.tmp', menu_path)
        for n in REBUILT:
            if os.path.exists(p(n)):
                os.remove(p(n))
    cache = os.path.join(home, '.cache', 'templeos')
    if os.path.isdir(cache):
        for n in os.listdir(cache):
            if n.startswith('fundo-') and n.endswith('.png'):
                os.remove(os.path.join(cache, n))
    # The extracted ISO, in the repository's own folder
    if os.path.isdir(os.path.join(repo, 'iso-extraida')) and \
            not os.path.exists(os.path.join(repo, 'iso-extracted')):
        os.rename(os.path.join(repo, 'iso-extraida'), os.path.join(repo, 'iso-extracted'))

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~'))
