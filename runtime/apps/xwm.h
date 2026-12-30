// Window manager for the primary display. Shell artwork is uploaded to X
// pixmaps. All stacking, clipping, grabs and client drawing belong to X.Org.
#include <X11/Xatom.h>
#include <X11/cursorfont.h>
#include <X11/extensions/Xfixes.h>
#include <X11/extensions/shape.h>
#include <X11/keysym.h>
#include <string.h>
// XDamage report-nonempty coalesces drawing until the next root capture.
extern Bool XDamageQueryExtension(Display *, int *, int *);
extern XID XDamageCreate(Display *, Drawable, int);
extern void XDamageSubtract(Display *, XID, XID, XID);
static XID damage;
static int fixes_event, cursor_dirty = 1;
static Cursor arrow, moving, sizing;
static int cursor_style = -1;

// XShmGetImage excludes the pointer. Fetch it separately, including
// client-defined cursors and the hotspot selected by a pointer grab.
static struct {
  int16_t x, y;
  uint16_t width, height, xhot, yhot;
  uint32_t serial;
  uint32_t argb[512 * 512];
} pointer_image;
static size_t pointer_size;

static int read_pointer(Display *d) {
  XFixesCursorImage *im = XFixesGetCursorImage(d);
  if (!im) {
    // A cursor owned by a disconnected client may no longer be readable.
    // Keep its last good image but always follow the live pointer.
    Window root, child;
    int x, y, local_x, local_y;
    unsigned mask;
    if (!pointer_size || !XQueryPointer(d, DefaultRootWindow(d), &root, &child,
                                        &x, &y, &local_x, &local_y, &mask))
      return 0;
    pointer_image.x = x;
    pointer_image.y = y;
    cursor_dirty = 0;
    return 1;
  }
  pointer_image.x = im->x;
  pointer_image.y = im->y;
  pointer_image.width = im->width;
  pointer_image.height = im->height;
  pointer_image.xhot = im->xhot;
  pointer_image.yhot = im->yhot;
  pointer_image.serial = im->cursor_serial;
  if (im->width > 512 || im->height > 512) {
    pointer_image.width = pointer_image.height = 0;
  }
  size_t n = (size_t)pointer_image.width * pointer_image.height;
  for (size_t j = 0; j < n; j++)
    pointer_image.argb[j] = (uint32_t)im->pixels[j];
  pointer_size = 16 + n * sizeof(uint32_t);
  XFree(im);
  cursor_dirty = 0;
  return 1;
}
static int damage_event, dirty = 1;
#define BAR 32
#define MAXWIN 64
struct record {
  int xid, pid, space, hidden, x, y, w, h;
};
typedef struct {
  struct record r, restore;
  Window frame;
  int zoom;
} Client;
static Client clients[MAXWIN], *focus, *drag;
static Display *display;
static Window desktop, panes[4];
static GC pen;
static int sw, sh, space, changed, resizing, dx, dy;
static size_t art_capacity;
static Atom root_cursor;
static Atom protocols, del, netpid, active, listing, current, cardinal, wmstate;
static struct layer {
  int index, x, y, w, h, style;
  char pixels[];
} *art;
static int ignore_error(Display *d, XErrorEvent *e) { return 0; }
static int clamp(int v, int lo, int hi) {
  return v < lo ? lo : v > hi ? hi : v;
}
static Atom atom(char *name) { return XInternAtom(display, name, False); }
static void prop(Window w, Atom a, Atom type, unsigned long v) {
  XChangeProperty(display, w, a, type, 32, PropModeReplace, (unsigned char *)&v,
                  1);
}
static void publish(void) {
  struct record rows[MAXWIN];
  Window ids[MAXWIN];
  int count = 0;
  for (Client *c = clients; c < clients + MAXWIN; c++)
    if (c->frame) {
      rows[count] = c->r;
      ids[count++] = c->r.xid;
    }
  // The broker needs geometry updates. X clients only need property
  // notifications when the list, focus or workspace actually changes.
  static Window last_ids[MAXWIN], last_focus;
  static int last_count = -1, last_space = -1;
  Window selected = focus ? focus->r.xid : 0;
  if (last_count < 0 || last_focus != selected)
    prop(desktop, active, XA_WINDOW, last_focus = selected);
  if (last_space != space)
    prop(desktop, current, cardinal, last_space = space);
  if (count != last_count || memcmp(last_ids, ids, count * sizeof(Window))) {
    XChangeProperty(display, desktop, listing, XA_WINDOW, 32, PropModeReplace,
                    (unsigned char *)ids, count);
    memcpy(last_ids, ids, count * sizeof(Window));
    last_count = count;
  }
  syscall(609, rows, count, selected);
  changed = 0;
}
static void bitmap(Drawable dest, int w, int h, char *data) {
  XImage *img = XCreateImage(display, DefaultVisual(display, 0), 24, ZPixmap, 0,
                             data, w, h, 32, w * 4);
  if (img) {
    XPutImage(display, dest, pen, img, 0, 0, 0, 0, w, h);
    img->data = NULL;
    XDestroyImage(img);
  }
}
static void decorate(Client *c) {
  if (!c || !c->frame)
    return;
  char *title = NULL;
  XFetchName(display, c->r.xid, &title);
  if (syscall(601, art->pixels, c->r.w, title ? title : "Application",
              focus == c) == 0)
    bitmap(c->frame, c->r.w, BAR, art->pixels);
  if (title)
    XFree(title);
}
static void raise_shell(void) {
  for (int i = 1; i < 4; i++)
    if (panes[i])
      XRaiseWindow(display, panes[i]);
}
static void set_root_cursor(unsigned glyph, int gold) {
  Cursor next = XCreateFontCursor(display, glyph);
  if (gold) {
    XColor ink = {.red = 65535, .green = 0xdfdf, .blue = 0x7272};
    XColor paper = {0};
    XRecolorCursor(display, next, &ink, &paper);
  }
  XDefineCursor(display, desktop, next);
  if (arrow)
    XFreeCursor(display, arrow);
  arrow = next;
  cursor_dirty = 1;
}
static void layers(void) {
  for (int i = 0; i < 4 && syscall(607, art, art_capacity) == 1;
       i++) {
    int k = art->index, w = art->w, h = art->h;
    if (cursor_style != art->style) {
      cursor_style = art->style;
      set_root_cursor(cursor_style == 2 ? XC_X_cursor : XC_left_ptr,
                      cursor_style == 1);
    }
    if (!w) {
      if (panes[k]) {
        XDestroyWindow(display, panes[k]);
        panes[k] = 0;
        XUngrabKeyboard(display, CurrentTime);
      }
      continue;
    }
    if (!panes[k]) {
      XSetWindowAttributes a = {.override_redirect = True,
                                .event_mask = ButtonPressMask |
                                              PointerMotionMask |
                                              LeaveWindowMask | KeyPressMask};
      panes[k] = XCreateWindow(display, desktop, art->x, art->y, w, h, 0,
                               CopyFromParent, InputOutput, CopyFromParent,
                               CWOverrideRedirect | CWEventMask, &a);
      XStoreName(display, panes[k],
                 (char *[]){"PyOS", "PyOS Panel", "PyOS Dock", "PyOS Menu"}[k]);
    }
    if (k)
      XMoveResizeWindow(display, panes[k], art->x, art->y, w, h);
    Pixmap bg = XCreatePixmap(display, desktop, w, h, 24);
    bitmap(bg, w, h, art->pixels);
    XSetWindowBackgroundPixmap(display, panes[k], bg);
    XClearWindow(display, panes[k]);
    XFreePixmap(display, bg);
    if (k >= 2) {
      int r = k == 2 ? 20 : 15;
      Pixmap mask = XCreatePixmap(display, desktop, w, h, 1);
      GC g = XCreateGC(display, mask, 0, NULL);
      XSetForeground(display, g, 0);
      XFillRectangle(display, mask, g, 0, 0, w, h);
      XSetForeground(display, g, 1);
      XFillRectangle(display, mask, g, r, 0, w - 2 * r, h);
      XFillRectangle(display, mask, g, 0, r, w, h - 2 * r);
      for (int j = 0; j < 4; j++)
        XFillArc(display, mask, g, (j & 1) ? w - 2 * r : 0,
                 (j & 2) ? h - 2 * r : 0, 2 * r, 2 * r, 0, 360 * 64);
      XShapeCombineMask(display, panes[k], ShapeBounding, 0, 0, mask, ShapeSet);
      XFreeGC(display, g);
      XFreePixmap(display, mask);
    }
    if (k) {
      XMapRaised(display, panes[k]);
      raise_shell();
    }
    if (k == 3)
      XGrabKeyboard(display, panes[3], False, GrabModeAsync, GrabModeAsync,
                    CurrentTime);
  }
}
static Client *find(Window w) {
  for (Client *c = clients; c < clients + MAXWIN; c++)
    if (c->frame && (c->frame == w || c->r.xid == w))
      return c;
  return NULL;
}
static int visible(Client *c) {
  return c->frame && !c->r.hidden && c->r.space == space;
}
static void geometry(Client *c) {
  struct record *r = &c->r;
  r->w = clamp(r->w, 112, sw - 2);
  r->h = clamp(r->h, 40, sh - BAR - 42);
  r->x = clamp(r->x, 0, sw - r->w - 2);
  r->y = clamp(r->y, 38, sh - BAR - r->h - 2);
  XMoveResizeWindow(display, c->frame, r->x, r->y, r->w, r->h + BAR);
  XMoveResizeWindow(display, r->xid, 0, BAR, r->w, r->h);
  XEvent ev = {0};
  ev.xconfigure = (XConfigureEvent){.type = ConfigureNotify,
                                    .display = display,
                                    .event = r->xid,
                                    .window = r->xid,
                                    .x = r->x + 1,
                                    .y = r->y + BAR + 1,
                                    .width = r->w,
                                    .height = r->h};
  XSendEvent(display, r->xid, False, StructureNotifyMask, &ev);
  changed = 1;
}
// Keep newly placed windows and resized workspaces clear of the dock.
// Explicit moves and resizes can still use the full screen.
static void fit_workspace(Client *c) {
  int bottom = sh - (sh < 680 ? 76 : 90);
  c->r.h = clamp(c->r.h, 40, bottom - BAR - 40);
  c->r.y = clamp(c->r.y, 38, bottom - BAR - c->r.h - 2);
  geometry(c);
}
static void activate(Client *c) {
  Client *prev = focus;
  focus = c;
  changed = 1;
  if (c) {
    c->r.hidden = 0;
    XMapRaised(display, c->frame);
    XSetInputFocus(display, c->r.xid, RevertToPointerRoot, CurrentTime);
    prop(c->r.xid, wmstate, wmstate, NormalState);
    raise_shell();
  } else
    XSetInputFocus(display, PointerRoot, RevertToPointerRoot, CurrentTime);
  if (prev != c) {
    decorate(prev);
    decorate(c);
  }
}
static void cycle(void) {
  int base = focus ? focus - clients : MAXWIN - 1;
  for (int i = 1; i <= MAXWIN; i++) {
    Client *c = &clients[(base + i) % MAXWIN];
    if (visible(c)) {
      activate(c);
      return;
    }
  }
  activate(NULL);
}
static void minimize(Client *c) {
  c->r.hidden = 1;
  XUnmapWindow(display, c->frame);
  prop(c->r.xid, wmstate, wmstate, IconicState);
  cycle();
}
static void workspace(int i) {
  space = i;
  for (Client *c = clients; c < clients + MAXWIN; c++)
    if (c->frame) {
      if (visible(c))
        XMapWindow(display, c->frame);
      else
        XUnmapWindow(display, c->frame);
    }
  cycle();
}
static void maximize(Client *c) {
  if (c->zoom)
    c->r = c->restore;
  else {
    c->restore = c->r;
    c->r.x = 0;
    c->r.y = 38;
    c->r.w = sw - 2;
    c->r.h = sh - 40 - BAR - (sh < 680 ? 76 : 90);
  }
  c->zoom = !c->zoom;
  geometry(c);
}
static void dismiss(Client *c) {
  Atom *arr = NULL;
  int n = 0, ok = 0;
  if (XGetWMProtocols(display, c->r.xid, &arr, &n)) {
    for (int i = 0; i < n; i++)
      if (arr[i] == del)
        ok = 1;
    XFree(arr);
  }
  if (!ok) {
    XKillClient(display, c->r.xid);
    return;
  }
  XEvent ev = {0};
  ev.xclient = (XClientMessageEvent){.type = ClientMessage,
                                     .display = display,
                                     .window = c->r.xid,
                                     .message_type = protocols,
                                     .format = 32};
  ev.xclient.data.l[0] = del;
  ev.xclient.data.l[1] = CurrentTime;
  XSendEvent(display, c->r.xid, False, NoEventMask, &ev);
}
static void manage(Window w) {
  Client *c = find(w);
  if (c) {
    XMapWindow(display, w);
    activate(c);
    return;
  }
  for (c = clients; c < clients + MAXWIN && c->frame; c++)
    ;
  if (c == clients + MAXWIN)
    return;
  XWindowAttributes a;
  if (!XGetWindowAttributes(display, w, &a))
    return;
  int offset = (c - clients) % 5 * 24;
  c->r = (struct record){w,
                         0,
                         space,
                         0,
                         (sw - a.width) / 2 + offset,
                         (sh - a.height - BAR) / 2 - 15 + offset,
                         a.width,
                         a.height};
  Atom type;
  int format;
  unsigned long count, extra;
  unsigned char *data = NULL;
  if (XGetWindowProperty(display, w, netpid, 0, 1, False, cardinal, &type,
                         &format, &count, &extra, &data) == Success &&
      count && format == 32)
    c->r.pid = *(long *)data;
  if (data)
    XFree(data);
  c->frame =
      XCreateSimpleWindow(display, desktop, 0, 0, 1, 1, 1, 0x7486AE, 0x1c2743);
  XSelectInput(display, c->frame,
               SubstructureRedirectMask | SubstructureNotifyMask |
                   ExposureMask | ButtonPressMask | ButtonReleaseMask |
                   ButtonMotionMask);
  XSelectInput(display, w, PropertyChangeMask);
  XAddToSaveSet(display, w);
  XSetWindowBorderWidth(display, w, 0);
  XReparentWindow(display, w, c->frame, 0, BAR);
  XGrabButton(display, AnyButton, AnyModifier, w, False, ButtonPressMask,
              GrabModeSync, GrabModeAsync, None, None);
  fit_workspace(c);
  XMapWindow(display, w);
  activate(c);
}
static void shell(int type, int x, int y, int code) {
  long cmd = syscall(608, type, x, y, code);
  if (cmd >= 2 && cmd <= 5)
    workspace(cmd - 2);
  else if (cmd > 5) {
    Client *c = find(cmd);
    if (c) {
      if (c == focus)
        minimize(c);
      else
        activate(c);
    }
  }
}
static void handle(XEvent *e) {
  Window w = e->xany.window;
  Client *c = find(w);
  switch (e->type) {
  case MapRequest:
    manage(e->xmaprequest.window);
    break;
  case ConfigureRequest: {
    XConfigureRequestEvent *v = &e->xconfigurerequest;
    c = find(v->window);
    if (!c) {
      XWindowChanges wc = {
          v->x,     v->y,     v->width, v->height, v->border_width,
          v->above, v->detail};
      XConfigureWindow(display, v->window, v->value_mask, &wc);
    } else if (!c->zoom) {
      if (v->value_mask & CWWidth)
        c->r.w = v->width;
      if (v->value_mask & CWHeight)
        c->r.h = v->height;
      geometry(c);
    }
    break;
  }
  case UnmapNotify:
  case DestroyNotify: {
    Window win =
        e->type == UnmapNotify ? e->xunmap.window : e->xdestroywindow.window;
    c = find(win);
    if (c && win == c->r.xid && w == c->frame) {
      if (drag == c)
        drag = NULL;
      if (focus == c)
        focus = NULL;
      if (e->type == UnmapNotify) {
        XReparentWindow(display, win, desktop, c->r.x, c->r.y);
        XRemoveFromSaveSet(display, win);
      }
      XDestroyWindow(display, c->frame);
      memset(c, 0, sizeof(*c));
      changed = 1;
      if (!focus)
        cycle();
    }
    break;
  }
  case ClientMessage:
    if (e->xclient.window == desktop &&
        e->xclient.message_type == root_cursor && e->xclient.format == 32) {
      long glyph = e->xclient.data.l[0];
      if (glyph >= 0 && glyph < XC_num_glyphs && !(glyph & 1))
        set_root_cursor((unsigned)glyph, 0);
      break;
    }
    if (c && e->xclient.message_type == active && c->r.space == space)
      activate(c);
    if (c && e->xclient.message_type == atom("WM_CHANGE_STATE") &&
        e->xclient.data.l[0] == IconicState)
      minimize(c);
    break;
  case Expose:
    if (c && !e->xexpose.count)
      decorate(c);
    break;
  case PropertyNotify:
    if (c && e->xproperty.atom == XA_WM_NAME)
      decorate(c);
    break;
  case ButtonPress: {
    XButtonEvent *v = &e->xbutton;
    if (v->button >= 4) {
      if (c && w != c->frame)
        XAllowEvents(display, ReplayPointer, v->time);
      break;
    }
    if (!c) {
      shell(4, v->x_root, v->y_root, v->button);
      break;
    }
    if (panes[3])
      shell(12, 0, 0, 0);
    activate(c);
    int alt = v->state & Mod1Mask;
    if (w != c->frame && !alt) {
      XAllowEvents(display, ReplayPointer, v->time);
      break;
    }
    if (w != c->frame)
      XAllowEvents(display, AsyncPointer, v->time);
    int from = c->r.w - v->x;
    if (w == c->frame && v->button != Button1 && from <= 96)
      break;
    if (w == c->frame && from <= 32)
      dismiss(c);
    else if (w == c->frame && from <= 64)
      maximize(c);
    else if (w == c->frame && from <= 96)
      minimize(c);
    else if (!c->zoom) {
      drag = c;
      resizing = v->button == 3;
      dx = v->x_root - (resizing ? c->r.w : c->r.x);
      dy = v->y_root - (resizing ? c->r.h : c->r.y);
      XGrabPointer(display, c->frame, False,
                   ButtonMotionMask | ButtonReleaseMask, GrabModeAsync,
                   GrabModeAsync, None, resizing ? sizing : moving,
                   CurrentTime);
    }
    break;
  }
  case ButtonRelease:
    drag = NULL;
    XUngrabPointer(display, CurrentTime);
    break;
  case MotionNotify:
    if (drag) {
      int x = e->xmotion.x_root - dx, y = e->xmotion.y_root - dy;
      if (resizing) {
        drag->r.w = x;
        drag->r.h = y;
      } else {
        drag->r.x = x;
        drag->r.y = y;
      }
      geometry(drag);
    } else if (!c)
      shell(6, e->xmotion.x_root, e->xmotion.y_root, 0);
    break;
  case LeaveNotify:
    if (!c)
      shell(6, e->xcrossing.x_root, e->xcrossing.y_root, 0);
    break;
  case KeyPress: {
    KeySym k = XLookupKeysym(&e->xkey, 0);
    if (k == XK_Tab && !panes[3])
      cycle();
    else if (focus && (e->xkey.state & Mod1Mask) &&
             !(e->xkey.state & ControlMask) &&
             (k == XK_Left || k == XK_Right || k == XK_Up || k == XK_Down)) {
      if (k == XK_Down && !focus->zoom)
        minimize(focus);
      else if (k == XK_Down || (k == XK_Up && focus->zoom == 1))
        maximize(focus);
      else {
        if (!focus->zoom)
          focus->restore = focus->r;
        focus->zoom = k == XK_Up ? 1 : 2;
        focus->r.x = k == XK_Right ? sw / 2 : 0;
        focus->r.y = 38;
        focus->r.w = (k == XK_Up ? sw : sw / 2) - 2;
        focus->r.h = sh - 40 - BAR - (sh < 680 ? 76 : 90);
        geometry(focus);
      }
    } else if (k == XK_F4 && focus)
      dismiss(focus);
    else if (k == XK_t && (e->xkey.state & ControlMask))
      shell(10, 0, 0, 0);
    else if ((k == XK_Left || k == XK_Right) && (e->xkey.state & ControlMask) &&
             (e->xkey.state & Mod1Mask))
      shell(11, 0, 0, (space + (k == XK_Left ? 3 : 1)) % 4);
    else if (k >= XK_1 && k <= XK_4 && (e->xkey.state & Mod4Mask))
      shell(11, 0, 0, k - XK_1);
    else
      shell(2, 0, 0, k);
    break;
  }
  }
}
static void bindkey(KeySym k, int mod) {
  KeyCode code = XKeysymToKeycode(display, k);
  if (code)
    for (int i = 0; i < 4; i++)
      XGrabKey(display, code,
               mod | (i & 1 ? LockMask : 0) | (i & 2 ? Mod2Mask : 0), desktop,
               False, GrabModeAsync, GrabModeAsync);
}
static void wm_init(Display *d, Window root, int width, int height, int capacity) {
  display = d;
  desktop = panes[0] = root;
  sw = width;
  sh = height;
  art_capacity = sizeof(*art) + capacity * 4;
  art = malloc(art_capacity);
  if (!art)
    exit(15);
  XSetErrorHandler(ignore_error);
  int error;
  if (!XFixesQueryExtension(d, &fixes_event, &error)) {
    fputs("XFIXES required for the desktop pointer\n", stderr);
    exit(17);
  }
  XFixesSelectCursorInput(d, root, XFixesDisplayCursorNotifyMask);
  moving = XCreateFontCursor(d, XC_fleur);
  sizing = XCreateFontCursor(d, XC_bottom_right_corner);
  if (XDamageQueryExtension(d, &damage_event, &error))
    damage = XDamageCreate(d, root, 3);
  pen = XCreateGC(d, root, 0, NULL);
  root_cursor = atom("_PYOS_ROOT_CURSOR");
  protocols = atom("WM_PROTOCOLS");
  del = atom("WM_DELETE_WINDOW");
  netpid = atom("_NET_WM_PID");
  wmstate = atom("WM_STATE");
  active = atom("_NET_ACTIVE_WINDOW");
  listing = atom("_NET_CLIENT_LIST");
  current = atom("_NET_CURRENT_DESKTOP");
  cardinal = XA_CARDINAL;
  XSelectInput(d, root,
               SubstructureRedirectMask | SubstructureNotifyMask |
                   ButtonPressMask);
  prop(root, atom("_NET_NUMBER_OF_DESKTOPS"), cardinal, 4);
  bindkey(XK_Tab, Mod1Mask);
  bindkey(XK_F4, Mod1Mask);
  bindkey(XK_Left, Mod1Mask);
  bindkey(XK_Right, Mod1Mask);
  bindkey(XK_Up, Mod1Mask);
  bindkey(XK_Down, Mod1Mask);
  bindkey(XK_t, ControlMask | Mod1Mask);
  bindkey(XK_Left, ControlMask | Mod1Mask);
  bindkey(XK_Right, ControlMask | Mod1Mask);
  bindkey(XK_Super_L, 0);
  bindkey(XK_Super_R, 0);
  for (int i = 0; i < 4; i++)
    bindkey(XK_1 + i, Mod4Mask);
  publish();
  layers();
}
static void wm_pump(void) {
  for (int i = 0; i < 256 && XPending(display); i++) {
    XEvent ev;
    XNextEvent(display, &ev);
    if (ev.type == fixes_event + XFixesCursorNotify)
      cursor_dirty = 1;
    else if (damage && ev.type == damage_event)
      dirty = 1;
    else
      handle(&ev);
  }
  if (changed)
    publish();
  layers();
}
