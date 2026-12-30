// Keep a named root cursor owned by the long-lived display manager.
// Otherwise the server can stop returning its image once xsetroot exits.
#include <X11/Xlib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern int XmuCursorNameToIndex(const char *);

int main(int argc, char **argv) {
  const char *name = getenv("DISPLAY");
  if (argc == 3 && !strcmp(argv[1], "-cursor_name") && name &&
      (!strcmp(name, ":0") || !strcmp(name, ":0.0"))) {
    int glyph = XmuCursorNameToIndex(argv[2]);
    Display *d = glyph >= 0 ? XOpenDisplay(NULL) : NULL;
    if (d) {
      Atom request = XInternAtom(d, "_PYOS_ROOT_CURSOR", True);
      if (request) {
        Window root = DefaultRootWindow(d);
        XEvent e = {0};
        e.xclient.type = ClientMessage;
        e.xclient.window = root;
        e.xclient.message_type = request;
        e.xclient.format = 32;
        e.xclient.data.l[0] = glyph;
        int sent = XSendEvent(d, root, False, SubstructureRedirectMask, &e);
        XCloseDisplay(d);
        return sent ? 0 : 1;
      }
      XCloseDisplay(d);
    }
  }
  execv("/bin/xsetroot.real", argv);
  perror("xsetroot");
  return 1;
}
