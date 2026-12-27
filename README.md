# templeos-session

A login session for Linux that looks and behaves like TempleOS. You pick
"TempleOS" in your login manager and get the blue wallpaper with the live task
monitor, the 8x8 font everywhere, window borders drawn with the font's own
line glyphs, the PersonalMenu with Terry's sprites, and F7 still asks God for
a word.

![The session running](docs/screenshot.png)

Nothing here was redrawn by hand. I wrote a reader for the TempleOS V5.03 ISO
and everything visual comes out of it: the font from `Kernel/FontStd.HC`, the
menu icons from the sprites embedded in the DolDoc files, the word list from
`Adam/God/Vocab.DD`, the Bible from `Misc/Bible.TXT`. Where the session does
something, I tried to do it the way the HolyC source does it, and the comments
say which file I took it from.

It runs as its own session next to whatever you already use. Your XFCE (or
anything else) settings aren't touched.

## What's in it

The wallpaper is `Adam/WallPaper.HC` ported to Python: status line on top with
the clock, FPS, memory and per-CPU load, and the task list at the bottom with
the same column layout as the original, filled with Linux processes. The `Term`
button blinks at 2.5 Hz like `Blink()` does and opens a terminal. The last key
you pressed shows in the top right corner.

Everything is drawn at a whole multiple of the original 640x480 screen: the
largest one that fits, up to 4x. That's 2x (16 px characters) on 1280x1024 and
1080p, 3x on 1440p, 4x on 4K and 1x on 1024x768. Whole numbers because the
font is made of pixels, and at 1.5x the pixels in a letter would come out in two
sizes. The status line, window frames and titles, menus, notifications, the
cursor and the lock screen follow it. If the resolution changes enough to
change the scale, the wallpaper, shortcuts and notification processes restart
themselves at the new one. `"scale"` in `theme.json` picks one yourself (see
"Making it yours"), and `TEMPLEOS_SCALE` in `session.conf` fixes it at 1 to 4
over everything. That's `session/scale.py`.

While the session starts, the screen shows the original's boot text, the
lines `Kernel/KMain.HC` prints with `RawPutChar` before there's a window
manager: white on black, no colors, the version and kernel compile time,
`Enable IRQ's`, the drive report from `DrvRep`, `MultiCore Start` and
`Loading Compiler`. The data is your machine's: the compile time of the Linux
kernel you're running, and your mounted drives with the letters the prompt
uses (C: is `/`). Linux has no ATA ports to print, so those two columns are
the device's major and minor numbers. It stays until the wallpaper has drawn
itself, and a click closes it. `TEMPLEOS_BOOT=0` turns it off. If your
monitor's native mode isn't the one you use, `TEMPLEOS_RESOLUTION` (like
`1280x1024`) makes the session start in yours instead of switching after
everything is open. That's `session/boot.py`.

Windows are managed by xfwm4 with a generated theme. The focused window gets
the double line border and the others the single line, which is the
`solid = task==sys_focus_task` test from `Adam/Gr/GrScrn.HC`. The title bar has
`MENU` on the left (it opens the window menu), the title in the middle and
`[X]` on the right. There's no minimize and no maximize button because
TempleOS doesn't have them; double click the title to maximize.

The terminal is kitty with the TempleOS VGA palette and a `C:/Home>` prompt.
The first one shows a fastfetch with the TempleOS logo sprite.

God is in there too. The oracle follows `Adam/God/HolySpirit.HC`: the timing of
your keypresses goes in as bits, and each function takes what it needs. F7
types a word into whatever window is focused, Shift+F7 opens a Bible passage
and F6 does the God Song dialog (Timer, Latch, OKAY) and then plays the hymn
as a square wave.

The JukeBox icon in the PersonalMenu opens the hymn player from
`Apps/Psalmody/JukeBox.HC`. It lists the songs in
`~/.local/share/templeos/Psalmody`, which starts out with the three examples
from the ISO plus `OhGreat` from `Demo/Snd`, each in the color of its category
and with its rating in front of the name. Pick one and it plays in a small
window with the words coming up note by note, over and over until you close it
or pick another. 0 to 9 rates the song, Delete removes it (to the trash; the
original just deletes it) and r asks God for your reward: lines of four God
words saved inside the song file, which show up in a red window next to the
song every time it plays. The God Song dialog has a `<Save>` link that puts
the hymn in the same folder as `God1`, `God2` and so on, in the format
Psalmody itself writes.

Thunar (Super+E) gets a theme of its own, modeled on the TempleOS file
manager (`Adam/ABlkDev/FileMgr.HC`) and the DolDoc documents: white
background, blue text, light blue lines, the selection drawn inverted, purple
column headers, the 8x8 font at its real size and square corners. Single line
borders mean normal and double lines mean focused, same as the windows. The
icons are the Adwaita symbolic set recolored to the text blue. Only Thunar
gets this. The programs it opens keep your normal theme.

The help is here too. Super+F1 or `Help` in the PersonalMenu opens a DolDoc
reader that shows the documents and source code from the ISO the way the
original editor does: colors, links, trees that open and close, sprites sitting
in the middle of the code, and HolyC highlighted by the same state machine as
`Adam/DolDoc/DocHighlight.HC`. Clicking a function name takes you to where it's
defined. Esc goes back one document, also like the original. In the session
terminal, `Bible Luke 2:8` opens it at that passage (`Bible John 3`,
`Bible 1 John`), through the same `BF:` link the original's documents use.

Notifications are DolDoc documents in the top right corner, from a small
`org.freedesktop.Notifications` service in `session/notifications.py`: the app name as
the title, the summary in red, the body in blue, actions as `$BT$` buttons.
While the screen is locked they wait in a queue, so nobody reads them over your
shoulder.

A critical notification comes with the beep TempleOS gives when something goes
wrong, the PC speaker at `Snd(62)` for half a second, and the others with a
short blip (both can be changed, see the session sounds under Making it
yours). It sounds when the notification arrives, even with the screen locked,
since the sound gives away nothing of the text. An update to one that was
already critical (a battery going down) doesn't beep again, a burst of them
sounds once, and an app can ask for silence with the `suppress-sound` hint.
`TEMPLEOS_BEEP=0` in `session.conf` keeps the critical ones quiet.

The volume and media keys work too, since there's no XFCE panel here to catch
them. Volume goes in steps of 5% (1% with Shift) through `wpctl`, and shows as
a notification with a bar of CP437 blocks, from the `value` hint. Holding the
key updates the same window instead of stacking new ones. Play, pause, next
and previous go over MPRIS to whichever player is playing, on the session bus
or the user bus. That's `session/media.py`; TempleOS itself has no volume, only
Ctrl+Alt+M, which now shows the same notification.

The volume can be changed without the keys, too. After the workspaces, the
status line has two more fields, written like the rest of it. `♪45%` is the
volume of the default output (`♪MUTE` in red when it's muted): the wheel over
it changes it 5% at a time, a right click mutes, and a left click opens a
small Volume window under it, with a bar of blocks for the output and the
input (click a block to jump there), mute, and the list of devices. Clicking a
device makes it the default, and PipeWire moves what's playing to it. `NET`
is white with internet, yellow when you're connected but the internet isn't
there (only the local network, or a hotel's login page), and `NET:--` in red
with no connection at all. A click opens a Network window with each device,
the connection, the address and, on Wi-Fi, the network and signal, plus links
to NetworkManager's connection editor and nmtui. A second click on a field
closes its window.

Neither field polls while the status line draws its 30 frames a second. The
volume listens to `pactl subscribe`, which the pulse server of PipeWire uses
to announce every change, wherever it came from, and NetworkManager announces
its state on the system bus. The `♪` isn't in the TempleOS font, so it went
into the extra glyphs with the accented letters (`font/make-font.py`). Without
`wpctl` or NetworkManager, the field just isn't there. That's
`session/indicators.py`, `volume.py` and `network.py`.

AutoComplete works in the session terminal. As you type, a window in the
corner (column 51, line 13 of the original screen, like `ACDocRst(51,13)`)
shows the word, up to ten known words that start with it (F01 to F10, the most
used first) and ten dictionary words from there on (0 to 9). Ctrl+F1 to F10
and Ctrl+0 to 9 swap the word for one of them, and Ctrl+Shift+0 to 9 opens the
definition, as in `Doc/KeyAlloc.DD`. In the original, Ctrl+Shift+F1 to F10
jump to the source code of F01 to F10. Here they open it in the help reader:
a file from the current folder opens as is, a command that's a script opens
its source, and any other command opens its man page. Those keys were kitty's
own shortcuts (its docs, editing and reloading its config), so the session's
`kitty.conf` gives them to the terminal. The known words are the ones in your zsh
history and the names in the current folder, which is the closest thing a
shell has to the original's words from every document it has seen. The
dictionary is the original's, the 1913 Webster in `ACWords.DATA` and
`ACDefs.DATA`, read from `iso-extracted/`; without it, `/usr/share/dict/words`
with no definitions. The window only shows while that terminal has the focus.
To give Ctrl+F1 to F10 back to AutoComplete, the session removes xfwm4's
Ctrl+F1 to F10 workspace shortcuts (only if they're still the defaults);
`TEMPLEOS_AC_CTRL_F=0` keeps them. Ctrl+0 to 9 reach zsh through sequences
the session's `kitty.conf` sends, which also means Ctrl+Shift+digit no longer
picks a kitty window there. That's `session/autocomplete.py` and
`session/autocomplete.zsh`.

TempleOS has no system tray either, but Steam, Discord or a network applet
vanish without one. Their icons sit in the status line, left of the last key,
one per text cell. Icons that come as data or as an icon name
(StatusNotifierItem, which most apps use now) are redrawn at 16x16 in the 16
TempleOS colors, with no shades. Their menus open as DolDoc documents: one item
per line, `<<` to come back from a submenu, arrows and Enter work, Esc or a
click outside closes. Left click activates, middle click is the secondary
action, right click is the menu and the wheel scrolls. An icon asking for
attention blinks like the original's `Blink()`, and pointing at one shows its
name where the last key goes. Old XEMBED icons (Wine, GtkStatusIcon) are
windows the app draws itself, so those keep their own colors.
`TEMPLEOS_TRAY=0` turns the tray off and `TEMPLEOS_TRAY_COLORS=0` keeps
the original colors. That's `session/tray.py`, run inside the wallpaper.

Ctrl+Alt+L locks the screen with a small program of its own, `lock/lock.c`.
TempleOS has no lock screen and no passwords, so this one is made of its
windows: blue background, the status line clock, a double line window with a
Bible passage picked by the oracle, and the password field.

The original has no screen saver either, so by default the screen never locks
by itself. Set `TEMPLEOS_LOCK_MIN` in `session.conf` and it locks after that
many minutes without keyboard or mouse. `session/screensaver.py` owns
`org.freedesktop.ScreenSaver`, so when Firefox, VLC or OBS ask the screen to
stay on during a video, the countdown waits, and so does the monitor if you
let it sleep. Flatpak apps get there too, through the desktop portal.

Ctrl+Alt+Z zooms the whole screen and Ctrl+Alt+Shift+Z zooms back out, the
same as `Adam/Gr/GrEnd.HC`: 2x, 4x and 8x, hard pixels, centered on the mouse.
Like the original, the view doesn't slide along with the mouse. It stays put
until the pointer gets within 8 pixels of the edge and then jumps to center on
it again (`WinMsUpdate` in `Adam/Win.HC`). The mouse keeps working on the real
screen underneath, so you can click and type while zoomed.

Ctrl+Alt+G opens the grid form from `Adam/Win.HC`, the same fields as the
`CGridGlbls` class: Snap Grid, Show Grid, Show Coordinates, spacing, offset and
mouse speed. Esc saves and Shift+Esc cancels, like every DolDoc form, and
Ctrl+Alt+Shift+G turns it all off again (`GridInit`). The numbers are TempleOS
pixels, so at 2x a spacing of 8 is 16 screen pixels, one character cell,
and the coordinates go up to 639 on a 1280 wide screen. With Snap Grid
on the pointer only stops on grid points, and the zoom magnifies the grid along
with everything else.

There are four workspaces named C:, D:, E: and F: in the status line. TempleOS
doesn't have workspaces, but I needed them.

## Screenshots

All of these are 1280x1024, taken in the Xephyr test session described below.

![F7 typing God's words into the terminal, and a God Passage](docs/god.png)

I typed `echo God says:` and pressed F7 six times, then Shift+F7 for a
passage, which picks the line the same way `GodBiblePassage` does.

![The ASCII table and the God Song dialog](docs/ascii-god-song.png)

Ctrl+Alt+A and F6. Both windows are drawn glyph by glyph from the font, and
the `F6` in the top right corner is the last key indicator.

![Workspace D: with htop and the Bible](docs/workspace.png)

Workspace D: with htop and Ctrl+Alt+B. The terminal is plain kitty, so
anything that runs in a terminal gets the font and the palette.

![Thunar with its own theme, showing the menu sprites](docs/thunar.png)

Super+E opens Thunar with its own theme. This is `data/menu`, the sprites
the reader pulled out of the ISO for the PersonalMenu.

![The help reader showing the graphics overview](docs/help.png)

Super+F1 and the graphics overview from `Doc/GraphicsOverview.DD`. That stack
of pages is one sprite embedded in the document.

The reader also opens Linux man pages, since TempleOS has no man and its help
is DolDoc. `Man ls` (or `Man printf 3`) in the session terminal formats the
page with `man` at the window's width and turns it into DolDoc with the
colors of the original's help pages: the title centered in purple like
`Doc/KeyAlloc.DD`, section names in purple, options in green like the keys
there, arguments underlined, and every reference like `dircolors(1)` is a red
link you can follow. Plain `man` still works as before. That's
`session/manual.py`.

![HolyC source with a sprite between the comment and the code](docs/source.png)

TempleOS source files can hold pictures. This is
`Demo/Graphics/SpritePlot.HC`: the stick figure is in the file, and `<1>` in the
code below is a pointer to it.

![Three notifications stacked in the corner](docs/notifications.png)

Notifications from `notify-send`, one with action buttons and a critical one
with the red title.

![The lock screen with a passage from Daniel](docs/lock.png)

Ctrl+Alt+L. The password field changes with each key without showing how long
the password is.

## Shortcuts

These are the TempleOS ones. In the original F6, F7 and Ctrl+M belong to the
DolDoc editor, which is in every window; here they are global.

| Key | What it does |
|---|---|
| Ctrl+Alt+T | terminal |
| Ctrl+Alt+X | close the focused window |
| Ctrl+Alt+N | next window |
| Ctrl+Alt+M | mute toggle |
| Ctrl+Alt+S | screenshot to the clipboard |
| Ctrl+Alt+B | the Bible, from Genesis |
| Ctrl+Alt+A | ASCII table in the TempleOS font |
| Ctrl+Alt+Z | zoom in (2x, 4x, 8x); with Shift, zoom out |
| Ctrl+Alt+G | mouse grid form; with Shift, grid off |
| Super (tap) | window menu |
| Ctrl+M | show or hide the PersonalMenu |
| F7 | God Word, typed into the focused window |
| Shift+F7 | God Passage |
| F6 | God Song |
| Ctrl+Alt+Delete | Log Out |
| Ctrl+Alt+L | lock the screen (not in the original, which has no lock) |
| Super+C | Settings: palette, wallpaper, fonts, scale and sounds (not in the original) |
| Ctrl+F1 to F10 | in the terminal, swap the word for AutoComplete's F01 to F10 |
| Ctrl+0 to 9 | in the terminal, swap the word for dictionary word 0 to 9 |
| Ctrl+Shift+0 to 9 | that dictionary word's definition |
| volume and media keys | volume, mute, mic mute, play/pause, next, previous (not in the original) |

Workspaces: Super+1 to 4 switches, Super+Shift+1 to 4 takes the focused window
along, and xfwm4's own Ctrl+Alt+arrows also work. Ctrl+F1 to F4 don't switch
workspaces here: like in the original, they belong to AutoComplete.
Super+W closes a window.

Super+F1 opens the help reader. It's not plain F1, because that key belongs to
your apps. Inside the reader F1 is the help index, Esc goes back, Shift+Esc
closes, Tab and Enter walk the links, Ctrl+F searches (F3 repeats) and
Ctrl+plus and Ctrl+minus change the text between 8, 12 and 16 px.

Since F6, F7 and Ctrl+M are grabbed globally, apps won't see them. Firefox
uses F6 and F7, mc and htop use them too, and Ctrl+M is Enter in a terminal.
If that bothers you, that part is in `session/shortcuts.py`, in `main()`.

There's also a set of shortcuts that just launch programs (Super+K for a
terminal, Super+E for Thunar, Alt+F2 for the app finder and so on). Those
live in `~/.config/templeos/programs.json` and you can change them freely.

## Install

Tested on Arch with xfwm4 4.20, kitty 0.49 and Python 3.14, on X11. It will
not work on Wayland, since the wallpaper and the shortcuts talk to Xlib.

Required (Arch names): `xfwm4`, `dbus`, `python`, `python-gobject`,
`python-cairo`, `python-pillow`, `gtk3`, `kitty`, `zsh`, `xdotool`,
`xorg-xrdb`, `xorg-xcursorgen`.

Optional: `fastfetch`, `xsettingsd` (keeps the cursor the same in GTK apps),
`xorg-setxkbmap`, `libpulse` (the God Song, the JukeBox, the sounds and the Volume window),
`wireplumber` (the volume keys and the volume on the status line), `networkmanager` (`NET`),
`polkit-gnome`, `libxss` (the screen saver service and the idle lock), `thunar`, `gcc` (builds the screen locker and the module that
themes Thunar), and `qemu-desktop` if you want the TempleOS logo in the menu to boot the real
thing.

```sh
git clone https://github.com/Senka07/templeos-session && cd templeos-session
./install.sh --check   # only checks dependencies
./install.sh           # installs into your $HOME
sudo install -m644 build/templeos.desktop /usr/share/xsessions/
```

Log out and choose "TempleOS" in the session list. Any login manager that reads
`/usr/share/xsessions` should work. I use LightDM. If the screen locker ever
fails, it falls back to `dm-tool lock`, so on GDM or SDDM set
`TEMPLEOS_FALLBACK_LOCK` in `session.conf` to a locker you have.

The first time, test the locker with a timeout. It opens by itself after that
many seconds, so a problem with your password setup can't lock you out:

```sh
~/.config/templeos/lock --timeout 60; echo $?
```

`install.sh` only writes to paths that belong to the session:
`~/.local/share/themes/TempleOS`, `~/.local/share/themes/TempleOS-Thunar`,
`~/.local/share/icons/TempleOS` (the cursor),
`~/.local/share/icons/TempleOS-Thunar`, `~/.local/share/fonts/TempleStd.ttf`,
`~/.config/fontconfig/conf.d/60-templeos.conf`, `~/.config/templeos/` and
`~/.local/share/applications/templeos-settings.desktop` (with `OnlyShowIn`, so
other desktops don't list it). The session also runs its own D-Bus with its own xfconf, so the xfwm4 settings
of a normal XFCE session stay as they were.

### Debian and Fedora

I only run it on Arch, but nothing in it is tied to Arch. These are the same
packages on Debian (12 and 13) and Fedora (44), checked against their package
lists:

```sh
# Debian
sudo apt install xfwm4 dbus-daemon python3 python3-gi python3-gi-cairo python3-cairo \
  python3-pil gir1.2-gtk-3.0 kitty zsh xdotool x11-xserver-utils x11-apps
# Fedora
sudo dnf install xfwm4 dbus-daemon python3 python3-gobject python3-cairo \
  python3-pillow gtk3 kitty zsh xdotool xrdb xcursorgen
```

And the optional ones:

| Arch | Debian | Fedora |
|---|---|---|
| `fastfetch` | `fastfetch` (not in 12) | `fastfetch` |
| `xsettingsd` | `xsettingsd` | `xsettingsd` |
| `xorg-setxkbmap` | `x11-xkb-utils` | `setxkbmap` |
| `libpulse` | `pulseaudio-utils` | `pulseaudio-utils` |
| `wireplumber` | `wireplumber` | `wireplumber` |
| `networkmanager` | `network-manager` | `NetworkManager` |
| `polkit-gnome` | `policykit-1-gnome` (only in 12) | not packaged |
| `libxss` | `libxss1` | `libXScrnSaver` |
| `thunar` | `thunar` | `Thunar` |
| `gcc` | `gcc libgtk-3-dev libx11-dev libpam0g-dev` | `gcc gtk3-devel libX11-devel pam-devel` |
| `kbd` (for vlock) | `vlock` | `kbd` |
| `less` | `less` | `less` |
| `lightdm` | `lightdm` | `lightdm` |
| `qemu-desktop` | `qemu-system-x86` | `qemu-system-x86` |

The gcc line is longer outside Arch because Arch ships the headers with the
libraries and the others put them in `-dev` and `-devel` packages. Without
them the locker and the Thunar module don't build, and `install.sh` says so.

Debian 12 has older versions than the ones I test with (xfwm4 4.18, kitty
0.26), so if something looks off there, that's the first suspect. Debian 13
and Fedora 44 are close to Arch (xfwm4 4.20 on both).

### The login screen (optional, LightDM only)

`greeter/` has a LightDM login screen in the session's style: the blue
background, the status line, a window with the double frame and a Bible
passage, like the lock screen, so locking and logging in look the same. It
shows your wallpaper and palette, and starts in your keyboard layout, so
Alt+Shift works there too. Tab or the arrows move between user, password,
session and the power links, Left and Right change the user or the session,
Enter logs in. Shut Down and Restart want a second Enter.

There's only one login screen for every session, and I didn't want TempleOS
taking over the login of my other desktops. So it follows the last session:
if the user it would show last logged in to TempleOS, this screen;
otherwise the greeter that was there before. `greeter/start.py` decides,
before connecting to LightDM, by asking AccountsService, and then replaces
itself with the right one.

```sh
sudo sh greeter/install.sh       # again after updating the repository
sudo sh greeter/uninstall.sh     # back to the previous greeter
python3 greeter/greeter.py --preview   # in any X, Xephyr too: password "temple"
```

The greeter runs as the `lightdm` user, which can't read your home folder.
So `install.sh` copies the code to `/usr/share/templeos-greeter` and creates
`/var/lib/templeos-greeter` owned by you, where the session keeps a copy of
the palette, the wallpaper picture, the scale and the keyboard lines of
`session.conf` (`session/greeter_share.py`, run by the wallpaper whenever
`theme.json` changes). The picture is converted on the greeter's side, since
X there is usually at the monitor's native resolution and not the one the
session switches to.

A greeter that crashes leaves the machine without a way to log in, so
`start.py` counts the starts that never got the screen up for 3 seconds. After
two in a row it steps aside for the previous greeter until `install.sh` runs
again.

### Trying it without logging out

If you have Xephyr (`xorg-server-xephyr`), this opens the whole session in a
window, with a throwaway HOME:

```sh
sh session/test.sh                         # 1280x1024 on :9
TEMPLEOS_SCREEN=1366x768 sh session/test.sh
sh session/stop-test.sh                   # stops only the test
```

Before pushing a change I run the smoke test. It starts the same test session,
waits for the wallpaper and the boot screen, then resizes the Xephyr window a
few times (which is a RandR change inside it), and at each step checks that
the session's processes are alive, the wallpaper and the status line cover the
new screen, the right edge of the screen isn't black, the first terminal still
fits, and no traceback showed up in the log. It saves a screenshot per step and
a contact sheet, and exits with 1 if anything failed:

```sh
python3 session/smoke.py            # about 20 seconds
python3 session/smoke.py --keep     # leaves the test running at the end
```

It can't go above your monitor's size, since Xephyr is a window on it, so a
change of scale (which needs 1280x960 or more on a 1280x1024 monitor) isn't
covered.

## Making it yours

Everything you'd want to change is in `~/.config/templeos/`. These files are
copied there the first time and never overwritten after that.

The colors, the wallpaper, the snow, the mascot, the fonts and the sounds also have a window. Super+C opens
Settings, and it's in the app finder too as "TempleOS Settings" (only inside
this session). It's a DolDoc page: arrows or Tab pick the line, left and right
pick the option, Enter or a click applies it right away, Esc closes. Choosing
a picture or a font opens a list where typing filters it, and Backspace on an
empty filter goes up a folder. The window doesn't keep anything of its own: it
runs the same `Palette`, `Wallpaper`, `Snow`, `Mascot`, `Font` and `Sound` commands described below, so
`theme.json` stays the one place where the choices live, and if you edit it
by hand the window catches up in a couple of seconds.

`session.conf` has the keyboard layout (the session doesn't run xfsettingsd,
so it won't pick up the layout from XFCE), the locker fallback, the minutes
before the screen locks by itself, and switches to let the monitor sleep, hide
the last key indicator or start with the menu hidden.

It also takes a list of processes to keep out of the task monitor on the
wallpaper, `TEMPLEOS_HIDE="steam* discord"`. Whatever those programs
started goes with them, so hiding a terminal hides the shells in it too. I
added it because the monitor shows the busiest processes, and before a
screenshot I kept having to close things I didn't want in the picture. The
wallpaper reads the file again when it changes, so there's no need to log out.

`menu.json` is the PersonalMenu. Each icon has a sprite from `data/menu/`, a
label and a command. Programs that aren't installed are left out of the menu,
so the default list is fine to keep even if you don't use half of it. If you
installed before the JukeBox existed, your copy still has Audacious on the
JukeBox sprite; change that line to
`{"sprite": "JukeBox.png", "label": "JukeBox", "action": "jukebox"}`.

`programs.json` is the program shortcuts, as `"Ctrl+Alt+F": "thunar"`.

`theme.json` picks the colors. TempleOS code asks for colors by name (BLUE,
WHITE, LTBLUE...) and the palette says what RGB each name is. The original
can change it while running: `GrPaletteSet` in `Adam/Gr/GrPalette.HC`, which
`Demo/Graphics/Palette.HC` uses to turn the screen gray with `gr_palette_gray`.
The session works the same way. `{"palette": "amber"}` picks one of the
palettes in `data/palettes.json`:

| name | what it looks like |
|---|---|
| `vga` | the original's, and the default |
| `gray` | the original's other palette, 16 grays in order |
| `amber`, `green` | amber and green monochrome monitors |
| `night` | dark windows with light text, blue wallpaper |
| `lain` | dark, in purple and cyan |
| `christmas` | pine green wallpaper, red frames, gold text |

![The same screen in the six palettes](docs/palettes.png)

The same screen in the first six, in the order of the table (shrunk to half,
which is scale 1). Everything follows the palette, the sprites in the menu and
the wallpaper picture included.

A list of 16 colors instead of a name is a palette of your own, in the order
BLACK, BLUE, GREEN, CYAN, RED, PURPLE, BROWN, LTGRAY, DKGRAY, LTBLUE, LTGREEN,
LTCYAN, LTRED, LTPURPLE, YELLOW, WHITE. `"colors": {"BLUE": "#202060"}` changes
single colors on top of either. In the session terminal, `Palette` lists them
and `Palette amber` switches (`Palette --help` explains it). From anywhere else:

```sh
python3 session/palette.py use amber   # writes theme.json and applies
python3 session/palette.py apply       # applies what theme.json says
python3 session/palette.py             # lists the palettes
python3 session/palette.py check       # contrast of the color pairs the session draws
```

Applying regenerates the xfwm4 and Thunar themes, the Thunar icons, the
terminal config and the fastfetch logo, then writes `palette.txt`, which is what
the running programs read. Frames, wallpaper, menus, notifications, the help
reader and open terminals change within a couple of seconds, without logging
out. A `theme.json` edited by hand and not applied takes effect at the next
login.

Emacs gets a theme for each palette too, in `~/.config/templeos/emacs/`:
`templeos-vga`, `templeos-gray`, `templeos-amber`, `templeos-green`,
`templeos-night` and `templeos-lain`, plus `templeos-own` when the palette is
your own. They're one theme, `emacs/templeos-vga-theme.el`, with the original
editor's syntax colors (`DOC_COLOR_*` in `Kernel/KernelA.HH`), copied once per
palette. Its faces only ask for colors by name, like the rest of the session,
so in the dark palettes the text is light without a second theme to keep. To
have Emacs follow the palette, add this to your init file after your own
theme:

```elisp
(when (getenv "TEMPLEOS_SESSION")
  (load "~/.config/templeos/emacs/templeos-session" t t)
  (when (fboundp 'templeos-session-follow)
    (templeos-session-follow)))
```

From then on, switching palettes changes the theme of every Emacs already open
within a second. If you'd rather keep your own Emacs theme, the Emacs line in
Settings switches between "follows the palette" and "keeps its theme"
(`"emacs": "keep"` in `theme.json`, or `Palette emacs keep` in the terminal).
The themes stay there either way, for `M-x load-theme` in any session.

`theme.json` can also put a picture behind the task monitor. The original's
wallpaper is plain blue, but the picture is drawn its way: converted at the
TempleOS resolution (the screen divided by the scale, 640x512 on 1280x1024),
enlarged without smoothing, in the palette's colors. Each picture has its own
filter:

| filter | what it does |
|---|---|
| `lineart` | line drawing: lines in BLUE, dark areas in LTBLUE, the rest WHITE. On a drawing those are its own lines; on a photo the edges become lines (XDoG). |
| `colors` | the 16 palette colors with Floyd-Steinberg dithering, the way a VGA card would show a photo |
| `sprite` | for pixel art already in the 16 VGA colors, like the original's sprites: enlarged without smoothing, each color turned into the palette's color of the same name, the way the menu sprites follow the palette |
| `original` | the picture as it is, at screen size |

![Durer's rhinoceros with lineart](docs/wallpaper-lineart.png)

`lineart` on Albrecht Dürer's rhinoceros woodcut (1515). A woodcut is already
lines on white, so it comes out almost as it is.

![Bruegel's Tower of Babel with colors](docs/wallpaper-colors.png)

`colors` on Bruegel's Tower of Babel (1563). Up close it's only the 16 colors
of the palette, dithered.

```sh
Wallpaper ~/Pictures/lain.png lineart --position right    # in the session terminal
Wallpaper none                                         # back to plain blue
Wallpaper --help                                       # all the options, with examples
python3 session/wallpaper.py preview img.png colors out.png  # just convert, to look at it
```

In `theme.json` it's
`"wallpaper": {"image": "...", "filter": "lineart", "fit": "contain", "position": "right", "area": "free"}`.
`area` is `free`, the space between the status line and the task monitor,
where nothing is written over the picture, or `screen`, the whole screen with
the task monitor over it. `fit` is `contain` (whole picture, blue around it)
or `cover` (fills the area, the rest is cut), `position` is `center`,
`left` or `right`, and
`ink`, `paper` and `shadow` change the three colors of `lineart` (`"shadow":
null` leaves it out). Transparent parts of a PNG show the blue. The wallpaper
picks up changes to `theme.json` within two seconds, and the converted picture
is cached in `~/.cache/templeos/` until the picture, the options, the palette
or the screen size change.

Snow can fall on the wallpaper. The flakes are TempleOS pixels (2x2 when
they're close), in the palette's WHITE near and LTGRAY far, falling between
the status line and the task monitor, behind every window and in front of the
picture. The original has no weather; this is for December.

```sh
Snow on          # or light, heavy
Snow off
Snow --help
```

In `theme.json` it's `"snow": "normal"` (`light`, `normal`, `heavy`, or
`false`), or `"snow": {"amount": "heavy", "wind": 4}` for wind, in TempleOS
pixels per second (negative blows to the left). The wallpaper draws the blue,
the picture and the monitor once and only redraws the flakes over them, so it
costs little.

A mascot can stand on the task monitor, in the free area of the wallpaper,
behind every window. She's pixel art in the 16 colors, drawn at the session's
scale and recolored with the palette. Click her and she says something in a
DolDoc balloon: one of Terry's sayings, God's words (like F7) or a Bible
verse. Click the balloon to close it, or it goes away by itself. She only
talks when clicked.

```sh
Mascot make ~/Pictures/her.png her    # turns a picture into a mascot
Mascot her                            # puts her on (Mascot off takes her off)
Mascot side left                      # or right, the default
Mascot say                            # prints something she'd say
Mascot --help
```

A mascot is a folder in `~/.config/templeos/mascots/NAME/` with `mascot.png`
(the picture in TempleOS pixels, VGA colors, transparent around her), and
optionally `mascot.json` (`"name"` on the balloon's frame, `"says"` weighing
`terry`, `god`, `bible` and `own`, and `"credit"` for whoever drew her) and
`sayings.txt` with her own lines. `make` takes a plain light background off,
keeps only the biggest figure (a signature in the corner goes away), shrinks
her to 112 TempleOS pixels wide (`--width` changes it), turns her into the 16
colors and outlines her edge in black. After that `mascot.png` is an ordinary
PNG: touch it up in any paint program and the background picks up the change
in a couple of seconds. If she doesn't fit between the status line and the
monitor (a small screen), she stays hidden.

She can dance, too, if you give her the steps. Put the frames in a `dance`
folder inside hers, PNGs made the same way as `mascot.png`, and they play in
the order of their names, 80 ms each (`"dance_ms"` in `mascot.json` changes
that). A right click on her opens a small window with `Dance` (or
`Stop dancing`), `Say something` and `Other side`. She only dances when you
ask, and goes back to her picture when you stop her; the balloon stays where
it was while she moves. Only the square around her is redrawn, so a dance
costs about as much as standing still. Pulling frames out of a GIF is up to
you: the ones I use came from a GIF with a black background, which `make`
doesn't handle, so I made those with a separate script.

Terry's sayings are in `data/terry.txt`, almost all copied from the documents
in TempleOS's own `/Doc` (Charter, Welcome, FAQ, Reliability, Demands), each
group with the file it came from.

No mascot is installed with the session, because the pictures people would
want (a favorite character, fan art) usually belong to someone else. The Lain
from my video, dance included, is a separate download:
[lain-mascot.zip](https://github.com/Senka07/templeos-session/releases/download/lain-mascot/lain-mascot.zip).

![The eight frames of Lain's dance, in the TempleOS shirt](docs/dances.jpg)

```sh
mkdir -p ~/.config/templeos/mascots
unzip lain-mascot.zip -d ~/.config/templeos/mascots
Mascot lain                           # then right click her and pick Dance
```

The standing picture is fan art by Zoolpal. The art belongs to its authors and
isn't covered by the MIT license of the session.

The task monitor has three sizes, set with `"monitor"` in `theme.json` or
`python3 session/wallpaper.py monitor compact`:

| size | per CPU | lines with 4 CPUs |
|---|---|---|
| `full` | the two busiest tasks, each with the yellow line of where the kernel stopped its threads, like the original | 24 |
| `compact` | the busiest task (the default) | 12 |
| `minimal` | only the load and context switches | 7 |

Its band at the bottom keeps the height of the chosen size, so the picture
above doesn't change size every second, and it never takes more than 40% of
the screen: on a small screen or with many CPUs the monitor drops to the next
size that fits. On 1280x1024 with 4 CPUs, `compact` leaves 1280x816 for the
picture.

`theme.json` also has the sizes and the fonts:

```json
"scale": "auto",
"terminal": {"font": "Temple Std", "size": 12},
"thunar":   {"font": "Temple Std", "size": 8}
```

`scale` is the size of everything the session draws (frames, titles, menus,
status line, notifications, task monitor, cursor, lock screen): `auto` or 1
to 4. A chosen scale can go past the automatic one up to the point where half
the original screen still fits (320x240 TempleOS pixels, so 3x on 1280x1024);
past that it's lowered. Windows that are open when it grows are moved down
so their title bars don't end up under the status line.

`terminal` and `thunar` take any installed font, sizes in pixels (the session
fixes 96 DPI, so 12 px is 9 pt). Temple Std is a pixel font, so only 8, 16,
24... px give every stroke the same width; the terminal's 12 px is a
compromise between 8, too small to read, and 16, which eats the screen. If you
have the Ultimate Oldschool PC Font Pack installed, its `Ac437` fonts are the
same era as the VGA palette. In the session terminal:

```sh
Font                                    # what's applied, and the terminal cell size
Font terminal 16                        # same font, 16 px
Font terminal "Ac437 IBM VGA 8x16" 16
Font thunar 16
Font scale 3                            # or auto
Font list vga                           # monospace fonts with "vga" in the name
Font default                            # back to the defaults (or: Font default terminal)
Font --help
```

That's `session/fonts.py`, which writes `theme.json` and applies it the same way
as the palette (`palette.py apply` applies both): the applied choice goes to
`fonts.json`, open terminals reload their config, Thunar restarts if it has
no window open, and a new scale restarts the wallpaper, shortcuts,
notifications and AutoComplete in it within two seconds. The first terminal's
size at login is worked out from the cell of the chosen font.

The session has sounds too, played on the PC speaker the way TempleOS plays
everything: a square wave, one note at a time. The original only beeps when
something goes wrong and plays the God Song on F6; here each event of the
session has its own:

| event | when | default |
|---|---|---|
| `login` | the wallpaper shows up after the boot screen | `chime` |
| `logout` | Log Out, before the session closes | `farewell` |
| `lock` / `unlock` | the screen locks, the right password | `close` / `open` |
| `notification` | a notification arrives | `blip` |
| `critical` | a critical one arrives | `beep`, the original's `Snd(62)` |
| `volume-keys` | the volume keys | `tock` |
| `workspace` | switching to another workspace | `tick` |

A sound is one of the names in `Sound list`, notes written as `Play()` takes
them, or a Psalmody song from the JukeBox folder, which plays for 4 seconds.
That last one means anything you compose in Psalmody, or any God Song you
keep with F6's `<Save>`, can become the login sound. The notation is the
original's: a digit for the octave, `w h q e s` for the duration, the notes
`A` to `G` with `#` or `b`. `5sCEGe6C` is C, E and G of octave 5 as
sixteenths and a high C as an eighth, which is the `chime`.

```sh
Sound                        # each event and what it plays
Sound login fanfare
Sound lock 4eGEC             # notes of your own
Sound unlock OhGreat.HC      # a JukeBox song
Sound workspace none
Sound volume 20              # 1 to 50, 12 by default (the JukeBox's)
Sound off
Sound --help
```

In Settings it's the Sounds section: pick the event, then Test, Choose... (the
named sounds and the songs, with a filter) or Default. It all goes to
`"sounds"` in `theme.json`, read again at every event, so there's nothing to
restart. The lock and unlock sounds come from `screensaver.py`, which already
watched the lock, so they play however the screen got locked. The logout
waits for its sound before closing the session (3 seconds at most), because
ending the session takes the sound server's client with it.

A map of the code in `session/`: `background.py` is the wallpaper and the
status line, `shortcuts.py` the shortcuts and menu, `god.py` the oracle and
the hymn, `music.py` the `Play()` engine, `jukebox.py` and `psalmody.py` the
JukeBox and its song files, `doc.py` the DolDoc-style windows, `text.py` draws
text straight from the glyphs, `notifications.py` is notifications, `sounds.py` the session sounds,
`doldoc.py`, `reader.py` and `manual.py` the help reader, `scale.py` the
scale, `fonts.py` the fonts and sizes, `palette.py` the colors,
`wallpaper.py` the wallpaper picture, `snow.py` the snow, `mascot.py` the mascot, `autocomplete.py` and
`autocomplete.zsh` the AutoComplete, `media.py` the volume and media keys,
`tray.py` the system tray, `zoom.py` the zoom, `grid.py` the mouse grid,
`indicators.py`, `volume.py` and `network.py` the volume and network on the status line, `screensaver.py` the screen saver service, `greeter_share.py` what the login screen borrows, `systemd-bridge.py` the systemd
bridge described below, and `screenlock.py` plus `lock/` the screen locker.

Older installs had the code, the config files and their keys in Portuguese.
`install.sh` converts `~/.config/templeos` once (after a backup to
`~/.config/templeos.backup-DATE`) and renames an old `iso-extraida/` to
`iso-extracted/`.

## Christmas

TempleOS has a Christmas game, `Demo/Games/Wenceslas.HC`: Good King Wenceslas
carrying fire through the snow, with the carol's melody in `Play()` and its
words in a popup. `data/christmas/` turns the session into that, with pieces
you switch on one by one:

```sh
Palette christmas
Wallpaper ~/templeos-session/data/christmas/wenceslas.png sprite   # where you cloned it
Snow on
cp ~/templeos-session/data/christmas/*.HC ~/.local/share/templeos/Psalmody/
Bible Luke 2:8
```

`wenceslas.png` is drawn by `data/christmas/scene.py` from the original's
own sprites: the log cabin, the bare tree, the burning tree and the peasant
from the game, two pines from `Apps/Titanium` and `Demo/Games/BlackDiamond`,
plus what the game draws in code (the snow on the ground and the moon) and
the page's footsteps in the snow. It's in the 16 VGA colors at 640x400, so
the `sprite` filter keeps it sharp and it follows the palette. `python3 data/christmas/scene.py` draws
it again from `iso-extracted/`.

The three `.HC` files are songs in the format of the ISO's Psalmody examples,
so the JukeBox plays them with the words coming up note by note: Silent Night,
Jingle Bells, and Good King Wenceslas with Terry's notes from the game and the
words its popup shows. All of them are in the public domain. Luke 2:8 is the
shepherds keeping watch over their flock by night.

To go back: `Palette vga`, `Wallpaper none`, `Snow off`.

## Rebuilding from the ISO

The font, the sprites and the text files are already in `data/` and `font/`,
so you don't need the ISO to install. You do need it for the help reader, to
have the menu logo boot TempleOS in QEMU, or to regenerate those files. Get
`TempleOS.ISO` from templeos.org and:

```sh
mkdir -p iso && cp ~/Downloads/TempleOS.ISO iso/
python3 extraction/redsea.py iso/TempleOS.ISO iso-extracted
python3 font/make-font.py         # needs python-fonttools
```

`extraction/sprite.py` renders the sprites of any DolDoc file:
`python3 extraction/sprite.py iso-extracted/Kernel/FontStd.HC out/ file.DD...`

## Things that cost me time

The ISO doesn't open with 7z, bsdtar or xorriso. There's an ISO9660 volume
descriptor, but the actual file system is RedSea, Terry's own: 512 byte
clusters, 64 byte directory entries, and the first entry of every directory
is the directory itself. Most files inside are compressed with his LZW
(`Kernel/Compress.HC`), and there's a detail there I missed for a while: at 12
bits the table only recycles leaf entries. Without that the decoder goes into
an infinite loop, which I found out on `FileMgr.HC`.

There was a second one in the same decoder, and it took me much longer to
notice because nothing crashed. I marked the end of a code chain with 4095,
which is also a valid code. Once the table wrapped around and entry 4095
became a prefix, chains stopped early and letters went missing: Acts had
"the chi f priests" and "that ht they caught nothing". The original stops at
`code<min_table_entry`, and now mine does too. The check that would have
caught it right away: every `.Z` file stores its expanded size, and the Bible
was coming out 1153 bytes short. The line numbers in `Adam/God/GodBible.HC`
now land exactly on each book's title.

XGrabKey grabs the whole keyboard while the grabbed key is held down. F7 was
typing God's word without its first letter, because that letter came to my
process instead of the window. Now the word is typed when F7 is released. The
same thing makes GTK believe no window is active during a shortcut, so
Ctrl+M asks the window manager (`_NET_ACTIVE_WINDOW`) instead of trusting
`is_active()`.

The Super key had a version of the same problem. Tapping it opens the window
menu, but while it's held down every key comes to the shortcut process, so
xfwm4 never sees Super+1. That's why the workspace shortcuts are in
`shortcuts.py` and not in xfwm4, and why the menu only opens if Super is
released with nothing pressed in between.

The cursor kept changing depending on the window. Kitty and xfwm4 read
Xcursor settings, GTK apps ask XSETTINGS (and fall back to
`~/.config/gtk-3.0/settings.ini` when nobody answers), and the root window
uses whatever the server has. The session now runs xsettingsd with only the
cursor in it, and the wallpaper sets the root cursor.

That still wasn't all of it. In Okular the browse tool and links showed a
hand from a different theme. Qt asks for names like `openhand`,
`closedhand` and `pointing_hand`, and when a theme doesn't have a name,
libXcursor looks in the `default` theme (`~/.icons/default`) instead of
falling back to the arrow. So the generator now covers every name Qt uses
(the old hash names too) plus every name found in the cursor themes you have
installed. `blank` and `none` are left out on purpose, since those are meant
to be invisible. If you install a new cursor theme later, run
`python3 cursor/make-cursor.py ~/.local/share/icons` again.

Steam would start and then the screen looked frozen as soon as its window
came up. It wasn't frozen. Without a compositor, Steam's web view on NVIDIA
maps a full screen window and never paints it, so what you see is whatever
was behind it a moment ago. The session now turns on xfwm4's own compositor,
with shadows and zoom off, so nothing looks different. Steam picks how to
draw when it starts, so if it was already open you have to quit and open it
again.

The wallpaper was supposed to follow resolution changes, and on my machine it
didn't: the screen was 1280x1024 and the wallpaper was still 1920x1080, with
the Term button and the bottom of the task monitor off screen. GTK sends
`size-changed` when the RandR event arrives, but its root window only gets the
new size from the `ConfigureNotify` that comes after, so reading the root
window in the handler gave the old size. Now it reads the X screen size a bit
later and checks again every few seconds. The same thing was hiding behind the
boot layout: X starts at the monitor's native mode and my resolution is set a
few seconds after login, so the first terminal was sized for the wrong screen.
For the first 90 seconds after login a resolution change now redoes that
layout too.

Theming only Thunar was harder than theming Thunar. With `GTK_THEME` it
works, but every program Thunar opens inherits the variable, so your image
viewer and text editor come up in TempleOS colors too. What I ended up with is
`thunar/theme-app.c`, a tiny GTK module loaded through `GTK_MODULES`. It sets
the theme and icon theme as settings inside the Thunar process, then removes
itself and its variables from the environment before Thunar launches
anything. The session starts `thunar --daemon` through `session/thunar.sh`, so
every Thunar window, including the ones other apps ask for over D-Bus, comes
from that one process.

The blue icons had a catch. I expected GTK to go through the list of names
for a file type and stop at the first one my theme has, so a generic
`text-x-generic` would cover every text file. Thunar doesn't do that: it takes
the first name that exists in any installed theme. Some app had put a
colorful `text-plain` in hicolor, and `.txt` files came out with it. Now
`thunar/make-icons.py` reads the shared-mime-info database and gives every
type and alias its own name in the theme, pointing at the blue generic of its
group.

Thunar also showed "1.7 MiB" with a solid block in place of the space. Sizes
are written with a non-breaking space (U+00A0), which is 0xFF in CP437, and
0xFF in the TempleOS font is a filled square. The font now maps U+00A0 to the
space glyph.

On X11, a locker that crashes hands your session back unlocked, so it's C and not the
GTK the rest of the session uses, and the shortcut runs `lock || dm-tool lock`:
only the right password exits with 0, and anything else lands on the login
screen. I tested that with `kill -9` while locked. It uses the `vlock` PAM
service because `login` and `system-auth` go through `pam_faillock`, and three
typos with the wrong keyboard layout would lock the whole account for ten
minutes. If the service file doesn't exist it refuses to lock at all, since PAM
would fall through to the `other` policy and reject even the right password.

The session runs on its own D-Bus (the `dbus-run-session` at the top of
`session.sh`, so xfconf reads the session's settings and not XFCE's), and every
app opened from it talks to that bus. Anything that didn't start from the
session doesn't: systemd user services and timers, cron jobs, a script over
ssh. Those reach the user bus at `$XDG_RUNTIME_DIR/bus`, where nobody answered
for notifications, so they either got lost or woke up xfce4-notifyd in plain
GTK. `notifications.py` holds the name on both buses now, and the replies (which
button was clicked, when it closed) go back on the bus the notification came
from. Try it with
`DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus notify-send hi`.
`TEMPLEOS_USER_BUS=0` turns it off; the test session in Xephyr does
that, or it would take the name from the real one.

The same split broke `systemd-run --user --wait` from a session terminal, with
"Process org.freedesktop.systemd1 exited with status 1". Plain `systemd-run
--user` and `systemctl --user` talk to systemd's own socket and never noticed,
but `--wait`, `--pty`, `--pipe` and `--shell` look for systemd on the session
bus, and so does `flatpak run` when it puts each app in its own scope. The
session bus has no systemd, only a `.service` file whose command is
`/bin/false`, which is what the error is about. `session/systemd-bridge.py` takes
the `org.freedesktop.systemd1` name on the session bus and passes every call
through to the real one, file descriptors included, and every signal back. One
detail took a second look: `--wait` asks for `AddRef`, which keeps the finished
unit loaded until whoever asked goes away, so its exit status can still be read.
To systemd that is the bridge, which never goes away, so the bridge watches the
real client and calls `UnrefUnit` when it leaves.

Notification text can't go straight to the glyphs. The upper half of the
TempleOS font follows CP437, so `é` drawn as a Latin-1 byte would come out as
`Θ`. It goes through a conversion first. Emoji just leave.

CP437 has no `ã`, no `õ` and almost no accented capitals, and Terry was clear
he didn't want more ("We do not want UTF, just 8-bit characters", in
`Doc/Demands.DD`). In Portuguese that shows up everywhere: a window titled
"Configuração" had the `ã` drawn by some other font, smaller, in the middle of
the word. So `font/make-font.py` builds the missing ones out of Terry's own
letters. A capital is squeezed from 7 rows to 5 by dropping rows that repeat
their neighbor, which keeps the bars of the A and the E, and the accent goes
in the two rows on top. Acute and grave take one row with a blank one under
it, like the `É` and `Ñ` already in the font; the tilde and the circumflex
need both rows. Curly quotes and the shorter dashes map to the straight ones,
since 8x8 has no room for a curve. These live in `data/font8x8-extra.json`,
and the notifications use them too.

If you update the font over an older install, `fc-cache` needs `-f`.
Overwriting a file doesn't change the folder's date, so without it fontconfig
decides nothing changed and keeps serving the old font.

The zoom can't just read the screen and blow it up. Its own window covers the
screen, so a capture of the screen would include the zoom itself, a mirror
inside a mirror. With a compositor running, every top level window already
has a pixmap of its own (the Composite extension), so `session/zoom.py` reads
those instead, bottom to top, and lets the X server scale them with the Render
extension and the "nearest" filter. Nothing comes back to Python, which is why
it runs at 60 fps on a few percent of one core. Without a compositor it asks
for automatic redirection, which gives every window a pixmap without changing
what's on screen. The window has an empty input region, so clicks fall
through to whatever is under them, and the real cursor is hidden while the
zoom is on and drawn scaled, the way TempleOS draws it into the screen before
zooming.

Ctrl+Alt+Shift+Z couldn't get out of the zoom on a keyboard where Alt+Shift
switches layouts (`grp:alt_shift_toggle`, a common setting for anyone with two
layouts). With that option, whichever of Shift and Alt goes down second stops
being a modifier and becomes `ISO_Next_Group`. Shift after Alt and the X
server reports Ctrl+Alt+Z, which zooms in again; Alt after Shift and it
reports Ctrl+Shift+Z, which the session didn't even grab. Either way the
layout flips too. So the zoom asks which keys are physically down
(`XQueryKeymap`) instead of trusting the modifiers, and puts the layout back
the way it was at the last zoom step. Ctrl+Shift+Z is grabbed only while the
zoom is on, and synchronously: the keyboard freezes for that one key press,
and if Alt isn't down the press is handed back to the focused window
(`XAllowEvents` with `ReplayKeyboard`), so redo still works in editors.
Ctrl+Alt+Shift+G had the same problem and uses the same fix.

TempleOS snaps the mouse by keeping two positions, the real one
(`ms.presnap`) and the rounded one everybody sees (`ms.pos`). X has only one
pointer, so `session/grid.py` keeps the real position itself and moves the
pointer to the grid point with `XWarpPointer`. It wakes up on XInput2 raw
motion events, adds what the pointer moved since the last warp to the real
position, and warps relative to where the pointer is now, so a movement that
arrives between reading and warping isn't lost. The grid itself is a
transparent window with an empty input region, kept on top. While the form is
open the grid has a hole where the form is: in TempleOS window text sits on
the 8 pixel grid and the lines fall between the letters, here they cut right
through them. I first tried stacking the grid under the form, and the X
server agreed, but xfwm4's compositor kept painting the grid on top until the
form moved.

My first regex for finding DolDoc commands froze on the bigger files, with
nested groups backtracking forever. A DolDoc command is simple enough for a
small hand written scanner: `$`, then anything up to the next `$` that's not
inside quotes. That scanner went through all 642 text files in the ISO without
a failure, at 80 and 40 columns, with the trees open and closed.

The idle lock doesn't keep a clock of its own. The X server already counts
idle time for its built-in screen saver, so `screensaver.py` sets that timeout
and registers itself as an external screen saver with a 1x1 input-only window
(`XScreenSaverSetAttributes`). When time runs out, X maps that invisible window
instead of blanking the screen and sends a `ScreenSaverNotify`, and the
locker starts. The reason to do it this way is that mpv, and SDL games on
older SDL versions, skip D-Bus and call `XScreenSaverSuspend` on the X server
directly, and a clock of my own would never know. A D-Bus `Inhibit()` turns into the
same `XScreenSaverSuspend`, and every request is dropped when the app that
made it leaves the bus, so a browser that crashes during a video doesn't keep
the screen awake forever. On exit it puts back whatever `xset` had before.

The songs are HolyC programs and there's no HolyC compiler here, so
`session/psalmody.py` reads only what songs actually use: `Play()`, strings
printed on their own, `music.tempo`, `music.stacatto_factor`,
`MusicSettingsRst`, `Fs->text_attr` and the loop. The octave and the note
length live in the global `music` in the original and carry over from one
`Play()` to the next (the second line of `OhGreat` starts with `5G` and no
length, so that G is a half note held over from the `hE` that ends the line
before), so `session/music.py` keeps one state for the whole song. The words that look empty in the song files aren't:
Psalmody writes 0x1F, `CH_SHIFT_SPACE`, for a note with no word, and TempleOS
prints it as a space. That's why the second line of a verse starts a few
columns in, here and in the original. The words are timed against the sound:
a thread writes the square wave to `pacat` at most 120 ms ahead of the clock,
and each word shows up when its note starts, plus the 50 ms of buffer pacat is
asked to keep.

Log Out used to send SIGTERM to `getppid()`, because `session.sh` ends with an
`exec` into xfwm4. Restart `shortcuts.py` with the session running and the parent
is something else entirely. Now `session.sh` exports its own PID before the
`exec`.

## Limitations

The terminal keeps its font size whatever the scale, so on 1440p or 4K pick a
bigger one with `Font terminal 24`. The help reader and the JukeBox keep the
scale they were opened in until they're opened again. The xfwm4 window menu and
Alt+Tab list take the scale from login time: a resolution change that changes
the scale redraws the frames and titles at once, but those two only after
logging in again. And in the first 90 seconds after login, when the boot
layout still follows resolution changes, it decides whether the PersonalMenu
fits by the old scale.

A new palette reaches the xfwm4 window menu and the Alt+Tab list only after
logging in again, since GTK reads the CSS once when it starts. Thunar gets it
when all its windows are closed. Pictures already shown in a terminal, like
the fastfetch logo, keep the colors they had. With the monochrome palettes the
menu sprites become shades of one color too, which is what a palette swap does
in the original.

xfwm4 can't make `MENU` blink, scroll the title or show the task address
like the original title bar does. That would need a window manager of my own.

The help reader only reads. You can't edit or copy text, macros like "Take Tour"
need the real system and just say so, and 3D meshes and a few rare sprite types
aren't drawn. It leaves out `Adam/God/HSNotes.DD` and
`Demo/AcctExample/PersonalNotes.DD`, which have offensive content. About 20 of
the 5674 links are broken because they point to files that aren't in the ISO.

Qt apps pick between the two tray protocols when they start, so a Qt app
that was already open when the tray came up (after updating, say) only shows
its icon once it's restarted. Tray tooltips only show the title, and menu
items show no icons.

Notifications only show text, no icons. The only sound is the beep on critical
ones; a `sound-name` or `sound-file` an app asks for is ignored.

The JukeBox plays the songs and shows their words and colors, but the
"has graphics" songs don't get their graphics (the candle in `night`, the
sheep in `prosper`), since that's HolyC drawing code. A song of your own that
uses more HolyC than `Play()` and printing, like variables or `if`, won't play
right either.

The locker has the limits of any X11 locker: Ctrl+Alt+Backspace (if you enabled
it) ends the session and Ctrl+Alt+F2 switches to a console. With two monitors
its window is centered on the whole screen, so it falls across the gap.

In Thunar's icon view the selection box has rounded corners. Thunar draws
that itself and the theme can't reach it.

The original draws the mouse pointer with XOR. Xcursor can't, so it's a black
arrow with a white outline.

## Removing it

```sh
sudo rm /usr/share/xsessions/templeos.desktop
rm -r ~/.local/share/themes/TempleOS ~/.local/share/icons/TempleOS \
      ~/.local/share/themes/TempleOS-Thunar ~/.local/share/icons/TempleOS-Thunar \
      ~/.local/share/fonts/TempleStd.ttf \
      ~/.config/fontconfig/conf.d/60-templeos.conf ~/.config/templeos \
      ~/.local/share/applications/templeos-settings.desktop
```

## Credits

TempleOS was written by Terry A. Davis (1969-2018) and released into the
public domain. Everything in `data/` and the font come from it. My code is
under the MIT license.

The pictures in the wallpaper screenshots are public domain, from Wikimedia
Commons: Albrecht Dürer, *The Rhinoceros* (1515), and Pieter Bruegel the
Elder, *The Tower of Babel* (1563, Kunsthistorisches Museum, Vienna).
