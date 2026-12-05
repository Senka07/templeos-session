/* Screen locker of the TempleOS session.
 *
 * TempleOS has neither a password nor a lock; the look comes from its windows:
 * blue background, a double-line frame (focused window) made of the font's
 * glyphs 3..13 and the status line on top. A Bible passage comes through
 * standard input (the reference on the first line); shortcuts.py picks it with
 * the oracle.
 *
 * In C, and not in the GTK of the rest of the session, because an X11 locker
 * that crashes hands back the screen unlocked. That's also why:
 *
 *   exit 0     only with the right password (or --timeout, or if another lock is on)
 *   exit != 0  anything else: didn't grab the keyboard, broken PAM, a signal.
 *              The caller does `lock || dm-tool lock`, so a failure falls to
 *              LightDM's login screen, never to the open session.
 *
 * PAM service: vlock (plain pam_unix; on Arch it comes in the kbd package). The
 * login and system-auth stacks go through pam_faillock, which would lock the
 * whole account for a wrong password here, where it's easy to get the keyboard
 * layout wrong.
 *
 * The _TEMPLEOS_LOCK selection marks the screen as locked (X lets it go by
 * itself if the process dies); notifications.py looks at it and holds the
 * notifications.
 *
 * Usage: lock [--timeout SECONDS]
 *   --timeout unlocks by itself and shows the countdown: it's the safe way to
 *   try the password for the first time.
 *
 * Automatic test: -DTEST_PASSWORD='"..."' swaps PAM for a comparison.
 * install.sh doesn't define it.
 */
#define _GNU_SOURCE
#include <X11/XKBlib.h>
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <locale.h>
#include <poll.h>
#include <pwd.h>
#include <security/pam_appl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <time.h>
#include <unistd.h>

#include "font8x8.h" /* made from data/font8x8.json by install.sh */

#define LOCK_PAM_SERVICE "vlock"

/* Scale: the same rule as session/scale.py (the largest multiple of 640x480 that
 * fits, up to 4x; TEMPLEOS_SCALE fixes it), computed in main after opening the display */
static int E = 2, C = 16;

static void compute_scale(Display *d) {
    const char *fixed = getenv("TEMPLEOS_SCALE");
    int s = DefaultScreen(d), e;
    if (fixed && atoi(fixed) >= 1)
        e = atoi(fixed);
    else {
        int w = DisplayWidth(d, s) / 640, h = DisplayHeight(d, s) / 480;
        e = w < h ? w : h;
    }
    E = e < 1 ? 1 : e > 4 ? 4 : e;
    C = 8 * E;
}
enum { BLUE = 1, RED = 4, LTGRAY = 7, LTBLUE = 9, WHITE = 15 };
/* The original's VGA; read_palette() swaps it for the session's applied palette */
static unsigned PALETTE[16] = {
    0x000000, 0x0000AA, 0x00AA00, 0x00AAAA, 0xAA0000, 0xAA00AA, 0xAA5500, 0xAAAAAA,
    0x555555, 0x5555FF, 0x55FF55, 0x55FFFF, 0xFF5555, 0xFF55FF, 0xFFFF55, 0xFFFFFF};

/* palette.txt (session/palette.py): 16 RRGGBB lines. Any defect in the file
   leaves the VGA one: the lock never fails to come up because of a color. */
static void read_palette(void) {
    char path[4096], line[64];
    const char *cfg = getenv("TEMPLEOS_CFG"), *home = getenv("HOME");
    unsigned read_colors[16];
    int n = 0;
    FILE *f;
    if (cfg && *cfg)
        snprintf(path, sizeof path, "%s/palette.txt", cfg);
    else if (home)
        snprintf(path, sizeof path, "%s/.config/templeos/palette.txt", home);
    else
        return;
    if (!(f = fopen(path, "r")))
        return;
    while (n < 16 && fgets(line, sizeof line, f)) {
        char *end;
        unsigned long v = strtoul(line, &end, 16);
        if (end - line != 6 || (*end && *end != '\n'))
            break;
        read_colors[n++] = (unsigned)v;
    }
    fclose(f);
    if (n == 16)
        memcpy(PALETTE, read_colors, sizeof read_colors);
}
/* double-line frame glyphs (see BORDERS in xfwm4/make-theme.py) */
enum { H2 = 3, V2 = 5, TL2 = 7, TR2 = 9, BL2 = 11, BR2 = 13 };

enum { MAX_LINES = 12, MAX_COLS = 200, MIN_COLS = 46, TOKENS = 8 };

static Display *dpy;
static Window root, win;
static GC gc;
static int width, height;
static XIC ic;

static char password[1024];
static size_t npassword;
static char tokens[TOKENS + 1]; /* the field's drawing: doesn't give away the password's length */

static char passage[MAX_LINES + 1][MAX_COLS + 1];
static int npassage;
static const char *user;
static char layouts[8][16];
static int nlayouts;

static XImage *img_dlg, *img_top;
static int dlg_cols, dlg_rows, top_cols;

static const char *notice = "";
static int errors;
static long timeout_end; /* monotonic clock; 0 = no --timeout */

static long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000L + t.tv_nsec / 1000000L;
}

static void clear_password(void) {
    explicit_bzero(password, sizeof password);
    npassword = 0;
    tokens[0] = 0;
}

/* ------------------------------------------------------------ drawing */
static XImage *new_image(int cols, int rows) {
    int w = cols * C, h = rows * C, screen = DefaultScreen(dpy);
    char *px = malloc((size_t)w * h * 4);
    XImage *im;
    if (!px)
        exit(1);
    im = XCreateImage(dpy, DefaultVisual(dpy, screen), DefaultDepth(dpy, screen), ZPixmap, 0, px,
                      w, h, 32, 0);
    /* we write 0xRRGGBB directly; another screen format falls to the login screen */
    if (!im || im->bits_per_pixel != 32 || im->red_mask != 0xFF0000 || im->blue_mask != 0xFF)
        exit(1);
    return im;
}

static void replace_image(XImage **im, int cols, int rows) {
    if (*im)
        XDestroyImage(*im); /* frees the pixels too */
    *im = new_image(cols, rows);
}

static void glyph(XImage *im, int col, int row, unsigned char ch, int fg, int bg) {
    unsigned long long v = FONT[ch];
    unsigned f = PALETTE[fg], b = PALETTE[bg];
    int x, y, i, j;
    if (col < 0 || row < 0 || (col + 1) * C > im->width || (row + 1) * C > im->height)
        return;
    for (y = 0; y < 8; y++)
        for (x = 0; x < 8; x++) {
            unsigned p = (v >> (8 * y + x)) & 1 ? f : b;
            for (j = 0; j < E; j++) {
                unsigned *line = (unsigned *)(im->data + (row * C + y * E + j) * im->bytes_per_line);
                for (i = 0; i < E; i++)
                    line[col * C + x * E + i] = p;
            }
        }
}

static void write_text(XImage *im, int col, int row, const char *s, int fg, int bg) {
    for (; *s; s++, col++)
        glyph(im, col, row, (unsigned char)*s, fg, bg);
}

/* How many passage lines fit on the screen, and the dialog's size */
static int passage_rows(void) {
    int fits = height / C - 2 - 11; /* status on top + frame and fields */
    if (fits < 0)
        fits = 0;
    return npassage < fits ? npassage : fits;
}

static void layout(void) {
    int i, n = passage_rows(), cols = MIN_COLS, max_cols = width / C - 2;
    for (i = 0; i <= n && i < npassage + 1; i++) {
        int l = (int)strlen(passage[i]) + 4;
        if (l > cols)
            cols = l;
    }
    if (cols > max_cols)
        cols = max_cols;
    if (cols < 20)
        cols = 20;
    dlg_cols = cols;
    /* 8 without a passage: frame, blank, password, blank, notice, blank, keyboard, frame.
       With it, plus the reference, blank, the lines and another blank. */
    dlg_rows = 8 + (n ? n + 3 : 0);
    replace_image(&img_dlg, dlg_cols, dlg_rows);
    top_cols = 18;
    replace_image(&img_top, top_cols, 1);
}

static void clipped_line(int row, const char *s, int fg) {
    char buf[MAX_COLS + 1];
    int max = dlg_cols - 4;
    snprintf(buf, sizeof buf, "%.*s", max, s);
    write_text(img_dlg, 2, row, buf, fg, WHITE);
}

static void draw_dialog(int cursor) {
    int x = (width - dlg_cols * C) / 2, y = (height - dlg_rows * C) / 2;
    int row, col, n = passage_rows(), i, j, group = 0, caps = 0;
    static const char title[] = " Locked ";
    char buf[128];
    XkbStateRec st;

    if (y < C)
        y = C;
    for (i = 0; i < img_dlg->height; i++) {  /* the palette's WHITE background (32 bpp, see above) */
        unsigned *l = (unsigned *)(void *)(img_dlg->data + (size_t)i * img_dlg->bytes_per_line);
        for (j = 0; j < img_dlg->width; j++)
            l[j] = PALETTE[WHITE];
    }
    for (row = 0; row < dlg_rows; row++) {
        int edge = row == 0 || row == dlg_rows - 1;
        glyph(img_dlg, 0, row, row == 0 ? TL2 : row == dlg_rows - 1 ? BL2 : V2, LTBLUE, WHITE);
        glyph(img_dlg, dlg_cols - 1, row, row == 0 ? TR2 : row == dlg_rows - 1 ? BR2 : V2,
              LTBLUE, WHITE);
        if (edge)
            for (col = 1; col < dlg_cols - 1; col++)
                glyph(img_dlg, col, row, H2, LTBLUE, WHITE);
    }
    /* inverted title, like the window bar's */
    write_text(img_dlg, (dlg_cols - (int)strlen(title)) / 2, 0, title, WHITE, LTBLUE);

    row = 2;
    if (n) {
        clipped_line(row++, passage[0], RED);
        row++;
        for (i = 1; i <= n; i++)
            clipped_line(row++, passage[i], BLUE);
        row++;
    }
    snprintf(buf, sizeof buf, "Password for %s:", user);
    clipped_line(row, buf, BLUE);
    col = 2 + (int)strlen(buf) + 1;
    if (col + TOKENS + 2 <= dlg_cols - 1) {
        write_text(img_dlg, col, row, tokens, LTBLUE, WHITE);
        col += (int)strlen(tokens);
        glyph(img_dlg, col, row, cursor ? 0xDB : ' ', BLUE, WHITE);
    }
    row += 2;
    if (timeout_end && !*notice) {
        snprintf(buf, sizeof buf, "TEST: opens by itself in %lds", (timeout_end - now_ms()) / 1000 + 1);
        clipped_line(row, buf, RED);
    } else if (errors && !strcmp(notice, "Wrong password")) {
        snprintf(buf, sizeof buf, "Wrong password (%d)", errors);
        clipped_line(row, buf, RED);
    } else
        clipped_line(row, notice, RED);
    row += 2;
    /* Alt+Shift switches the layout even with the keyboard grabbed: the right
       password in the wrong layout is the most likely mistake here */
    if (XkbGetState(dpy, XkbUseCoreKbd, &st) == Success) {
        group = st.group;
        caps = (st.locked_mods & LockMask) != 0;
    }
    snprintf(buf, sizeof buf, "Keyboard: %s%s", group < nlayouts ? layouts[group] : "?",
             caps ? "  CAPS" : "");
    clipped_line(row, buf, caps ? RED : LTBLUE);
    XPutImage(dpy, win, gc, img_dlg, 0, 0, x, y, img_dlg->width, img_dlg->height);
}

static void draw_top(void) {
    static const char *const DAYS[] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
    time_t t = time(NULL);
    struct tm tm;
    char buf[32];
    localtime_r(&t, &tm);
    /* same format as background.py's status line */
    snprintf(buf, sizeof buf, "%s %02d/%02d %02d:%02d:%02d", DAYS[tm.tm_wday], tm.tm_mon + 1,
             tm.tm_mday, tm.tm_hour, tm.tm_min, tm.tm_sec);
    write_text(img_top, 0, 0, buf, WHITE, BLUE);
    XPutImage(dpy, win, gc, img_top, 0, 0, 0, 0, img_top->width, img_top->height);
}

/* ------------------------------------------------------------ password */
__attribute__((unused)) static int conversation(int n, const struct pam_message **msg, struct pam_response **resp, void *_) {
    int i;
    struct pam_response *r = calloc((size_t)n, sizeof *r);
    (void)_;
    if (!r)
        return PAM_CONV_ERR;
    for (i = 0; i < n; i++)
        if (msg[i]->msg_style == PAM_PROMPT_ECHO_OFF || msg[i]->msg_style == PAM_PROMPT_ECHO_ON)
            r[i].resp = strdup(password);
    *resp = r;
    return PAM_SUCCESS;
}

static int authenticate(void) {
#ifdef TEST_PASSWORD /* only in the automatic test's binary; install.sh doesn't define it */
    return strcmp(password, TEST_PASSWORD) ? PAM_AUTH_ERR : PAM_SUCCESS;
#else
    struct pam_conv c = {conversation, NULL};
    pam_handle_t *h = NULL;
    int r = pam_start(LOCK_PAM_SERVICE, user, &c, &h);
    if (r != PAM_SUCCESS)
        return r;
    r = pam_authenticate(h, 0);
    if (r == PAM_SUCCESS)
        pam_setcred(h, PAM_REFRESH_CRED);
    pam_end(h, r);
    return r;
#endif
}

static void check(void) {
    XEvent ev;
    int r;
    notice = "Checking...";
    draw_dialog(0);
    XSync(dpy, False);
    r = authenticate();
    if (r == PAM_SUCCESS) {
        clear_password();
        XCloseDisplay(dpy);
        exit(0);
    }
    clear_password();
    /* Without being able to ask PAM, staying here would trap the owner forever:
       exit with an error and `|| dm-tool lock` goes to the login screen. */
    if (r != PAM_AUTH_ERR) {
        fprintf(stderr, "lock: PAM answered %d\n", r);
        exit(3);
    }
    errors++;
    notice = "Wrong password";
    while (XCheckTypedEvent(dpy, KeyPress, &ev)) /* what was typed during the check */
        ;
}

static void new_tokens(void) {
    int i;
    for (i = 0; i < TOKENS; i++)
        tokens[i] = rand() & 1 ? '*' : '.';
    tokens[TOKENS] = 0;
}

static void key(XKeyEvent *ev) {
    char buf[64];
    KeySym ks = NoSymbol;
    Status st = XLookupBoth;
    int n = ic ? Xutf8LookupString(ic, ev, buf, sizeof buf, &ks, &st)
               : XLookupString(ev, buf, sizeof buf, &ks, NULL);
    if (st == XBufferOverflow)
        return;
    /* Ctrl+Alt+L is still held when locking and the key repeats. AltGr is Mod5. */
    if (ev->state & (ControlMask | Mod1Mask | Mod4Mask)) {
        if ((ev->state & ControlMask) && ks == XK_u)
            clear_password();
        return;
    }
    switch (ks) {
    case XK_Return:
    case XK_KP_Enter:
        if (npassword)
            check();
        return;
    case XK_Escape:
        clear_password();
        notice = "";
        return;
    case XK_BackSpace:
        while (npassword && ((unsigned char)password[--npassword] & 0xC0) == 0x80) /* one UTF-8 character */
            password[npassword] = 0;
        password[npassword] = 0;
        if (npassword)
            new_tokens();
        else
            tokens[0] = 0;
        return;
    }
    if (n > 0 && (unsigned char)buf[0] >= 0x20 && buf[0] != 0x7F && npassword + n < sizeof password - 1) {
        memcpy(password + npassword, buf, (size_t)n);
        npassword += (size_t)n;
        password[npassword] = 0;
        new_tokens();
        notice = "";
    }
    explicit_bzero(buf, sizeof buf);
}

/* ------------------------------------------------------------ setup */
static void read_passage(void) {
    /* The short wait is only for the case of input being a pipe that never closes */
    struct pollfd p = {0, POLLIN, 0};
    char buf[(MAX_COLS + 1) * (MAX_LINES + 1)], *s, *end;
    size_t got = 0;
    long limit = now_ms() + 300;
    if (isatty(0))
        return;
    while (got < sizeof buf - 1 && now_ms() < limit && poll(&p, 1, 100) > 0) {
        ssize_t r = read(0, buf + got, sizeof buf - 1 - got);
        if (r <= 0)
            break;
        got += (size_t)r;
    }
    buf[got] = 0;
    for (s = buf; s && *s && npassage <= MAX_LINES; s = end) {
        end = strchr(s, '\n');
        if (end)
            *end++ = 0;
        {
            size_t l = strlen(s); /* the zeroed array guarantees the string's end */
            memcpy(passage[npassage++], s, l < MAX_COLS ? l : MAX_COLS);
        }
    }
    npassage = npassage > 0 ? npassage - 1 : 0; /* the first line is the reference */
}

static void read_layouts(void) {
    Atom type;
    int fmt;
    unsigned long n, rest;
    unsigned char *d = NULL;
    Atom a = XInternAtom(dpy, "_XKB_RULES_NAMES", True);
    nlayouts = 0;
    /* rules\0model\0layouts\0variants\0options */
    if (a != None && XGetWindowProperty(dpy, root, a, 0, 1024, False, XA_STRING, &type, &fmt, &n,
                                        &rest, &d) == Success && d && n) {
        const char *s = (const char *)d, *end = s + n;
        int i;
        for (i = 0; i < 2 && s < end; i++)
            s += strlen(s) + 1;
        while (s < end && *s && nlayouts < 8) {
            size_t l = strcspn(s, ",");
            snprintf(layouts[nlayouts++], sizeof layouts[0], "%.*s", (int)l, s);
            s += l;
            if (*s == ',')
                s++;
            else
                break;
        }
    }
    if (d)
        XFree(d);
}

static int grab_input(Cursor cursor) {
    /* The shortcut that called us still holds the keyboard until the key is released */
    long limit = now_ms() + 5000;
    struct timespec t = {0, 50000000};
    int keyboard = 0, pointer = 0;
    while (now_ms() < limit) {
        if (!keyboard)
            keyboard = XGrabKeyboard(dpy, root, False, GrabModeAsync, GrabModeAsync, CurrentTime) == GrabSuccess;
        if (!pointer)
            pointer = XGrabPointer(dpy, root, False, 0, GrabModeAsync, GrabModeAsync, None, cursor,
                                    CurrentTime) == GrabSuccess;
        if (keyboard && pointer)
            return 1;
        nanosleep(&t, NULL);
    }
    return 0;
}

/* Without the service's file, PAM falls to the "other" policy, which usually
   refuses everything: not even the right password would unlock. Better not to
   lock at all and leave it to the fallback. */
static int pam_service_exists(void) {
    return access("/etc/pam.d/" LOCK_PAM_SERVICE, R_OK) == 0 ||
           access("/usr/lib/pam.d/" LOCK_PAM_SERVICE, R_OK) == 0;
}

static void open_input_method(void) {
    /* With the built-in XIM the br layout's dead keys compose accents */
    XIM im;
    XSetLocaleModifiers("@im=none");
    im = XOpenIM(dpy, NULL, NULL, NULL);
    if (im)
        ic = XCreateIC(im, XNInputStyle, XIMPreeditNothing | XIMStatusNothing, XNClientWindow, win,
                       XNFocusWindow, win, NULL);
}

int main(int argc, char **argv) {
    XSetWindowAttributes at;
    XWindowAttributes ra;
    Atom mark;
    Pixmap empty;
    Cursor cursor;
    XColor black = {0};
    static const char bit = 0;
    int screen, i, blink = -1;
    time_t sec = 0;
    struct passwd *pw = getpwuid(getuid());
    struct pollfd pfd;

    prctl(PR_SET_DUMPABLE, 0); /* no core dump nor ptrace reading the password */
    mlock(password, sizeof password);
    srand((unsigned)time(NULL) ^ (unsigned)getpid());
    setlocale(LC_CTYPE, "");
    user = pw ? pw->pw_name : getenv("USER");
    if (!user)
        return 1;
#ifndef TEST_PASSWORD
    if (!pam_service_exists()) {
        fprintf(stderr, "lock: missing /etc/pam.d/" LOCK_PAM_SERVICE "\n");
        return 4;
    }
#endif
    for (i = 1; i + 1 < argc; i++)
        if (!strcmp(argv[i], "--timeout"))
            timeout_end = now_ms() + atol(argv[i + 1]) * 1000;

    read_palette();
    if (!(dpy = XOpenDisplay(NULL)))
        return 1;
    compute_scale(dpy);
    XkbUseExtension(dpy, NULL, NULL);
    screen = DefaultScreen(dpy);
    root = RootWindow(dpy, screen);
    mark = XInternAtom(dpy, "_TEMPLEOS_LOCK", False);
    if (XGetSelectionOwner(dpy, mark) != None)
        return 0; /* already locked */

    empty = XCreateBitmapFromData(dpy, root, &bit, 1, 1);
    cursor = XCreatePixmapCursor(dpy, empty, empty, &black, &black, 0, 0);
    /* Grab before showing anything: a screen that looks locked with the
       keyboard loose would be worse than nothing */
    if (!grab_input(cursor)) {
        fprintf(stderr, "lock: could not grab the keyboard and pointer\n");
        return 2;
    }

    XGetWindowAttributes(dpy, root, &ra);
    width = ra.width;
    height = ra.height;
    at.override_redirect = True;
    at.background_pixel = PALETTE[BLUE];
    at.cursor = cursor;
    at.event_mask = ExposureMask | VisibilityChangeMask | StructureNotifyMask;
    win = XCreateWindow(dpy, root, 0, 0, (unsigned)width, (unsigned)height, 0, CopyFromParent, InputOutput,
                        CopyFromParent, CWOverrideRedirect | CWBackPixel | CWCursor | CWEventMask, &at);
    XStoreName(dpy, win, "TempleOS Locked");
    gc = XCreateGC(dpy, win, 0, NULL);
    XSetSelectionOwner(dpy, mark, win, CurrentTime);
    /* anything showing up on top (tooltip, menu, new window) or the screen changing size */
    XSelectInput(dpy, root, SubstructureNotifyMask | StructureNotifyMask);
    open_input_method();
    user = strdup(user);
    read_passage();
    read_layouts();
    layout();
    XMapRaised(dpy, win);

    pfd.fd = ConnectionNumber(dpy);
    pfd.events = POLLIN;
    for (;;) {
        int dirty = 0, cursor_on;
        long ms = now_ms();
        time_t s = time(NULL);
        while (XPending(dpy)) {
            XEvent ev;
            XNextEvent(dpy, &ev);
            if (XFilterEvent(&ev, win))
                continue;
            switch (ev.type) {
            case KeyPress:
                key(&ev.xkey);
                dirty = 1;
                break;
            case Expose:
                if (!ev.xexpose.count)
                    dirty = 2;
                break;
            case VisibilityNotify:
                if (ev.xvisibility.state != VisibilityUnobscured)
                    XRaiseWindow(dpy, win);
                break;
            case MapNotify:
                if (ev.xmap.window != win)
                    XRaiseWindow(dpy, win);
                break;
            case UnmapNotify:
                if (ev.xunmap.window == win)
                    XMapRaised(dpy, win);
                break;
            case ConfigureNotify:
                if (ev.xconfigure.window == root) {
                    if (ev.xconfigure.width != width || ev.xconfigure.height != height) {
                        width = ev.xconfigure.width;
                        height = ev.xconfigure.height;
                        XMoveResizeWindow(dpy, win, 0, 0, (unsigned)width, (unsigned)height);
                        layout();
                        XClearWindow(dpy, win);
                        dirty = 2;
                    }
                } else if (ev.xconfigure.window != win)
                    XRaiseWindow(dpy, win);
                break;
            }
        }
        if (timeout_end) {
            if (ms >= timeout_end) {
                clear_password();
                XCloseDisplay(dpy);
                return 0;
            }
            dirty = dirty ? dirty : 1;
        }
        cursor_on = (int)(ms / 500 % 2);
        if (cursor_on != blink) {
            blink = cursor_on;
            dirty = dirty ? dirty : 1;
        }
        if (s != sec) {
            sec = s;
            dirty = dirty ? dirty : 1; /* the layout and Caps may have changed */
        }
        if (dirty) {
            draw_dialog(cursor_on);
            draw_top();
        }
        XFlush(dpy);
        poll(&pfd, 1, 200);
    }
}
