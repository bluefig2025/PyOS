// Exercise a standard Xlib connection with no PyOS-specific drawing calls.
#include <X11/Xlib.h>
#include <stdio.h>
#include <string.h>
int main(void) {
  Display *d = XOpenDisplay(NULL);
  if (!d) {
    fprintf(stderr, "Cannot open X display\n");
    return 1;
  }
  Window w = XCreateSimpleWindow(
      d, DefaultRootWindow(d), DisplayWidth(d, 0) < 820 ? 10 : 192,
      DisplayHeight(d, 0) < 520 ? 60 : 150, 620, 300, 0, 0, 0xf5f7fa);
  XStoreName(d, w, "X11 on PyOS");
  XSelectInput(d, w, ExposureMask | ButtonPressMask | KeyPressMask);
  XMapWindow(d, w);
  GC gc = XCreateGC(d, w, 0, NULL);
  int clicks = 0;
  for (;;) {
    XEvent e;
    XNextEvent(d, &e);
    if (e.type == KeyPress)
      break;
    if (e.type == ButtonPress) {
      printf("X11 button %u\n", e.xbutton.button);
      clicks++;
    }
    if (e.type != ButtonPress && e.type != Expose)
      continue;
    XSetForeground(d, gc, 0x17314b);
    XFillRectangle(d, w, gc, 0, 0, 620, 74);
    XSetForeground(d, gc, 0xffffff);
    const char *title = "X Window System    /    PyOS 26.0";
    XDrawString(d, w, gc, 28, 44, title, strlen(title));
    XSetForeground(d, gc, 0xf5f7fa);
    XFillRectangle(d, w, gc, 0, 74, 620, 150);
    for (int i = 0; i < 8; i++) {
      XSetForeground(d, gc, 0x2876b8 + i * 0x080800);
      XFillRectangle(d, w, gc, 28 + 72 * i, 102, 58,
                     36 + ((i + clicks) % 8) * 10);
    }
    XSetForeground(d, gc, 0xf5f7fa);
    XFillRectangle(d, w, gc, 0, 225, 620, 75);
    XSetForeground(d, gc, 0x17314b);
    char msg[100];
    snprintf(msg, sizeof(msg),
             "Xlib  -  Click count = %d    /    Click to redraw or press a key "
             "to exit",
             clicks);
    XDrawString(d, w, gc, 28, 266, msg, strlen(msg));
    XSync(d, False);
    printf("X11 frame %d\n", clicks);
    fflush(stdout);
  }
  XCloseDisplay(d);
  return 0;
}
