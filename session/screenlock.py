"""Locking the screen: lock/lock.c with a Bible passage.

Callers: Ctrl+Alt+L in shortcuts.py and screensaver.py (Lock() over D-Bus and
locking after idle time). Each has its own God oracle.

The fallback (LightDM's login screen) steps in if the binary doesn't exist
and if it exits with an error, including if it crashes with the screen
already locked. With another login manager, see TEMPLEOS_FALLBACK_LOCK in
session.conf.
"""
import os, shlex, subprocess, sys

import x11, god

def is_locked():
    """The _TEMPLEOS_LOCK selection has an owner while the locker is on screen."""
    return x11.x11.XGetSelectionOwner(x11.DPY, x11.atom('_TEMPLEOS_LOCK')) != 0

def passage_text(oracle):
    oracle.clear()
    oracle.insert()
    ref, lines = god.passage(oracle, 16)
    # The Bible comes in lines of ~70 columns: the passage falls in the middle
    # of a sentence. On the lock screen it starts at the reference's verse.
    verse = ref.rsplit(' ', 1)[-1]
    i = next((i for i, l in enumerate(lines) if l.startswith(verse + ' ')), 0)
    return '\n'.join([ref] + lines[i:i + 6]) + '\n'

def lock(oracle, env):
    fallback = os.environ.get('TEMPLEOS_FALLBACK_LOCK') or 'dm-tool lock'
    cfg = os.environ.get('TEMPLEOS_CFG') or os.path.expanduser('~/.config/templeos')
    locker = os.path.join(cfg, 'lock')
    if not os.access(locker, os.X_OK):
        subprocess.Popen(fallback, shell=True, start_new_session=True, env=env)
        return
    try:
        text = passage_text(oracle)
    except Exception as e:  # no passage, but never no lock
        print('passage failed:', e, file=sys.stderr)
        text = ''
    p = subprocess.Popen('%s || %s' % (shlex.quote(locker), fallback), shell=True,
                         stdin=subprocess.PIPE, start_new_session=True, env=env)
    p.stdin.write(text.encode('cp437', 'replace'))
    p.stdin.close()
