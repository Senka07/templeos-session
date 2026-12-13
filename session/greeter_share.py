#!/usr/bin/env python3
"""What the login screen borrows from the session.

The greeter (greeter/greeter.py) runs as the lightdm user, which can't read
your home folder. So the session copies what it needs to a folder the
greeter can read, /var/lib/templeos-greeter, which greeter/install.sh
creates owned by you:

  palette.txt   the applied palette
  theme.json    only "wallpaper" (with "image" pointing at the copy) and "scale"
  wallpaper.*   a copy of the wallpaper picture
  keyboard      XKB_LAYOUT, XKB_OPTIONS and XKB_MODEL from session.conf

background.py calls share() when it starts (and it starts again on a new
palette) and whenever theme.json changes. Files are only rewritten when
they differ. Without the folder (greeter not installed) it does nothing.

Usage: greeter_share.py   copies now and says what it did
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette

FOLDER = os.environ.get('TEMPLEOS_GREETER_DIR') or '/var/lib/templeos-greeter'
KEYS = ('XKB_LAYOUT', 'XKB_OPTIONS', 'XKB_MODEL')

def _put(name, data, changed):
    path = os.path.join(FOLDER, name)
    try:
        if open(path, 'rb').read() == data:
            return
    except OSError:
        pass
    tmp = path + '.new'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    changed.append(name)

def keyboard():
    """The keyboard lines of session.conf, read the way sh reads them."""
    conf = os.path.join(palette.config_dir(), 'session.conf')
    if not os.path.isfile(conf):
        return ''
    import subprocess
    script = '. "$1" >/dev/null 2>&1; ' + '; '.join(
        'printf "%s=%%s\\n" "$%s"' % (k, k) for k in KEYS)
    try:
        out = subprocess.run(['sh', '-c', script, 'sh', conf], capture_output=True,
                             text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ''
    return ''.join(l + '\n' for l in out.splitlines() if l.split('=', 1)[1:] != [''])

def share():
    """Copies what changed. Returns the names it wrote; never raises."""
    if not os.path.isdir(FOLDER) or not os.access(FOLDER, os.W_OK):
        return []
    changed = []
    try:
        _put('palette.txt', ('\n'.join(palette.current()) + '\n').encode(), changed)
        theme = palette.read_theme()
        out = {}
        if theme.get('scale') is not None:
            out['scale'] = theme['scale']
        w = theme.get('wallpaper')
        if isinstance(w, dict) and w.get('image'):
            src = os.path.expanduser(w['image'])
            ext = os.path.splitext(src)[1].lower() or '.img'
            name = 'wallpaper' + ext
            dst = os.path.join(FOLDER, name)
            try:
                st, dt = os.stat(src), os.stat(dst) if os.path.exists(dst) else None
                if dt is None or (st.st_size, int(st.st_mtime)) != (dt.st_size, int(dt.st_mtime)):
                    shutil.copy2(src, dst + '.new')
                    os.chmod(dst + '.new', 0o644)
                    os.replace(dst + '.new', dst)
                    changed.append(name)
                out['wallpaper'] = dict(w, image=dst)
            except OSError as e:
                print('greeter_share: wallpaper', e, file=sys.stderr)
            for f in os.listdir(FOLDER):    # pictures of before, with another extension
                if f.startswith('wallpaper.') and f != name and not f.endswith('.new'):
                    os.remove(os.path.join(FOLDER, f))
        _put('theme.json', (json.dumps(out, indent=2) + '\n').encode(), changed)
        _put('keyboard', keyboard().encode(), changed)
    except Exception as e:   # the login screen is never worth breaking the background for
        print('greeter_share:', e, file=sys.stderr)
    return changed

if __name__ == '__main__':
    if not os.path.isdir(FOLDER):
        print('%s does not exist: the login screen is not installed '
              '(sudo sh greeter/install.sh)' % FOLDER)
        sys.exit(1)
    done = share()
    print('copied: ' + ', '.join(done) if done else 'nothing changed')
