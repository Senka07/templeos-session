#!/usr/bin/env python3
"""Makes the "TempleOS-Thunar" icon theme: single-color icons, in the text's blue.

Base: Adwaita's symbolic icons (folders, file types, places, actions), with
every color swapped for the blue (BLUE from the session's palette; #0000AA in
VGA). Each comes out with the normal name (what Thunar's file view asks for,
and which GTK draws as it is) and with the -symbolic name (what menus and the
toolbar ask for; GTK repaints those with the text color, so they're white on
the selected item).

GTK searches theme by theme, and inside each theme name by name: a .py file
asks for "text-x-python" and then "text-x-generic", and the "text-x-generic"
here wins over the inherited theme's colored "text-x-python". That way the
generic ones cover almost every type. Whatever isn't here (app icons in
"Open With") comes from Adwaita and hicolor, with the usual colors.

Usage: make-icons.py [icons-folder]   (default: build/icons)
"""
import glob, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'icons'),
                    'TempleOS-Thunar')
SOURCE = '/usr/share/icons/Adwaita/symbolic'
sys.path.insert(0, os.path.join(ROOT, 'session'))
import palette
BLUE = '#' + palette.for_generators()[1]   # BLUE from the session's palette (palette.py)

# fill/stroke in an attribute or in style; "none" and url(#...) stay as they are
COLOR = re.compile(r'((?:fill|stroke|stop-color|color)\s*[:=]\s*["\']?)(#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|[a-z]+(?=["\';\s]))')

def recolor(svg):
    def swap(m):
        value = m.group(2)
        if value in ('none', 'currentColor', 'transparent', 'inherit'):
            return m.group(0)
        return m.group(1) + BLUE
    svg = COLOR.sub(swap, svg)
    # a path without fill inherits SVG's default black: the blue goes on the root
    return re.sub(r'<svg\b(?![^>]*\sfill=)', '<svg fill="%s"' % BLUE, svg, count=1)

if os.path.islink(DEST):  # never write through a link (the test's fake HOME)
    os.unlink(DEST)
elif os.path.isdir(DEST):
    shutil.rmtree(DEST)
contexts = []
for folder in sorted(glob.glob(os.path.join(SOURCE, '*'))):
    ctx = os.path.basename(folder)
    if ctx == 'legacy':  # old duplicated names
        continue
    target = os.path.join(DEST, 'scalable', ctx)
    os.makedirs(target)
    for f in sorted(glob.glob(os.path.join(folder, '*-symbolic.svg'))):
        name = os.path.basename(f)[:-len('-symbolic.svg')]
        open(os.path.join(target, name + '.svg'), 'w').write(recolor(open(f).read()))
        os.symlink(name + '.svg', os.path.join(target, name + '-symbolic.svg'))
    contexts.append(ctx)

# File types. Thunar doesn't ask GTK for the list of names at once: it takes
# the first name that exists in any theme ("text-plain" before
# "text-x-generic"), and a colored icon some app put in hicolor would win.
# So each shared-mime-info type gets its name here, pointing to the group's
# blue generic one (the generic-icon from the MIME database itself).
MIME = '/usr/share/mime'
GROUP = {'text': 'text-x-generic', 'image': 'image-x-generic', 'audio': 'audio-x-generic',
         'video': 'video-x-generic', 'font': 'font-x-generic', 'inode': 'inode-directory',
         'model': 'image-x-generic', 'message': 'text-x-generic', 'multipart': 'package-x-generic'}
existing = {os.path.basename(f)[:-4]: f
            for f in glob.glob(os.path.join(DEST, 'scalable', '*', '*.svg'))
            if not f.endswith('-symbolic.svg')}
def read_map(name):
    try:
        return dict(l.strip().split(':', 1) for l in open(os.path.join(MIME, name)) if ':' in l)
    except OSError:
        return {}
generic, own = read_map('generic-icons'), read_map('icons')
try:
    types = [l.strip() for l in open(os.path.join(MIME, 'types')) if '/' in l]
except OSError:
    types = []
# aliases (application/x-shellscript = text/x-shellscript etc.) follow the canonical one
try:
    for l in open(os.path.join(MIME, 'aliases')):
        parts = l.split()
        if len(parts) == 2:
            types.append(parts[0])
            generic.setdefault(parts[0], generic.get(parts[1], parts[1].split('/')[0] + '-x-generic'))
except OSError:
    pass
mime_dir = os.path.join(DEST, 'scalable', 'mimetypes')
aliases = 0
for t in types:
    group = t.split('/')[0]
    g = generic.get(t, group + '-x-generic')
    dest = existing.get(g) or existing.get(GROUP.get(group, 'text-x-generic'))
    for name in {t.replace('/', '-'), own.get(t, ''), g}:
        if not name or name in existing:
            continue
        rel = os.path.relpath(dest, mime_dir)
        os.symlink(rel, os.path.join(mime_dir, name + '.svg'))
        os.symlink(rel, os.path.join(mime_dir, name + '-symbolic.svg'))
        existing[name] = os.path.join(mime_dir, name + '.svg')
        aliases += 1
print('file types pointed at the generic ones:', aliases)

CONTEXT = {'actions': 'Actions', 'apps': 'Applications', 'categories': 'Categories',
           'devices': 'Devices', 'emblems': 'Emblems', 'emotes': 'Emotes',
           'mimetypes': 'MimeTypes', 'places': 'Places', 'status': 'Status', 'ui': 'UI'}
with open(os.path.join(DEST, 'index.theme'), 'w') as f:
    f.write('[Icon Theme]\nName=TempleOS-Thunar\n'
            "Comment=Adwaita's symbolic icons in TempleOS blue (generated)\n"
            'Inherits=Adwaita,hicolor\nHidden=true\n'
            'Directories=%s\n' % ','.join('scalable/' + c for c in contexts))
    for c in contexts:
        f.write('\n[scalable/%s]\nContext=%s\nSize=16\nMinSize=8\nMaxSize=512\nType=Scalable\n'
                % (c, CONTEXT.get(c, c.capitalize())))
print('icons in', DEST, '(%d)' % sum(len(glob.glob(os.path.join(DEST, 'scalable', c, '*-symbolic.svg')))
                                    for c in contexts))
