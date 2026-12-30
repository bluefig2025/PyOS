// Native X.Org session. Xlib reads the server's root, XTEST injects input.
// Desktop mode owns the complete root. Preview mode is for legacy boots.
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/XShm.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/shm.h>
#include <sys/wait.h>
#include <unistd.h>

extern int XTestFakeMotionEvent(Display *, int, int, int, unsigned long);
extern int XTestFakeButtonEvent(Display *, unsigned, Bool, unsigned long);
extern int XTestFakeKeyEvent(Display *, unsigned, Bool, unsigned long);

#include "xwm.h"
#include "display_mode.h"
struct input {
  int type, detail, x, y;
};
struct batch {
  int width, height;
  struct input events[128];
};

static pid_t spawn(char **argv) {
  pid_t pid = fork();
  if (!pid) {
    execvp(argv[0], argv);
    perror(argv[0]);
    _exit(127);
  }
  return pid;
}

int main(int argc, char **argv) {
  int primary = argc >= 4 && !strcmp(argv[1], "--desktop");
  int dynamic = primary && argc == 5 && !strcmp(argv[4], "--randr");
  int width = primary ? atoi(argv[2]) : 640,
      height = primary ? atoi(argv[3]) : 440;
  if (width < 640 || width > 1920 || height < 440 || height > 1080)
    return 14;
  char *name = primary ? ":0" : ":1", mode[40];
  int max_w = dynamic ? 1920 : width, max_h = dynamic ? 1080 : height;
  snprintf(mode, sizeof(mode), "%dx%dx24", max_w, max_h);
  setenv("DISPLAY", name, 1);
  setenv("QT_QPA_PLATFORM", "xcb", 1);
  setenv("QT_XCB_NO_MITSHM", "1", 1);
  pid_t server =
      spawn((char *[]){"Xvfb", name, "-screen", "0", mode, "-nolisten", "tcp",
                       "-noreset", "-fp", "/usr/share/fonts/X11/misc", NULL});
  if (server < 0)
    return 1;
  Display *d = NULL;
  for (int retry = 0; !d && retry < 300; ++retry) {
    if (waitpid(server, NULL, WNOHANG) == server)
      return 2;
    usleep(50000);
    d = XOpenDisplay(name);
  }
  if (!d)
    return 3;
  Window root = DefaultRootWindow(d);
  if (dynamic) {
    XSetErrorHandler(ignore_error);
    if ((width != max_w || height != max_h) &&
        !set_root_size(d, root, width, height))
      return 19;
    XWarpPointer(d, None, root, 0, 0, 0, 0, width / 2, height / 2);
  }
  XShmSegmentInfo segment = {0};
  XImage *image = XShmCreateImage(d, DefaultVisual(d, 0), 24, ZPixmap, NULL,
                                  &segment, max_w, max_h);
  if (!image || image->bits_per_pixel != 32)
    return 8;
  segment.shmid =
      shmget(IPC_PRIVATE, image->bytes_per_line * max_h, IPC_CREAT | 0600);
  if (segment.shmid < 0)
    return 11;
  image->data = segment.shmaddr = shmat(segment.shmid, NULL, 0);
  if (image->data == (void *)-1 || !XShmAttach(d, &segment))
    return 12;
  XSync(d, False);
  shmctl(segment.shmid, IPC_RMID, NULL);
  XSetWindowBackground(d, root, 0x294562);
  XClearWindow(d, root);
  XSync(d, False);
  if (primary)
    wm_init(d, root, width, height, max_w * max_h);
  else if (argc > 1) {
    if (spawn(argv + 1) < 0)
      return 4;
  } else {
    spawn((char *[]){"xclock", "-geometry", "248x248+40+46", "-update", "1",
                     NULL});
    spawn((char *[]){"xeyes", "-geometry", "260x160+334+90", NULL});
  }
  uint32_t *pixels = NULL;
  int w = 0, h = 0, idle = 0, quiet = 0;
  XserverRegion region = damage ? XFixesCreateRegion(d, NULL, 0) : None;
  int initial = 1;
  for (;;) {
    struct batch b;
    long count = syscall(606, &b, sizeof(b));
    if (count < 0)
      return 5;
    if (dynamic && (b.width != width || b.height != height)) {
      int ok = b.width >= 800 && b.width <= max_w &&
               b.height >= 600 && b.height <= max_h &&
               set_root_size(d, root, b.width, b.height);
      // Only the display owner can acknowledge a pending request. Roll
      // RandR back if the scanout driver rejects the corresponding mode.
      if (syscall(606, NULL, 0L, b.width, b.height, ok) == 0 && ok) {
        width = b.width;
        height = b.height;
        resize_workspace(width, height);
      } else if (!set_root_size(d, root, width, height)) {
        return 20;
      }
      XWarpPointer(d, None, root, 0, 0, 0, 0, width / 2, height / 2);
      dirty = initial = 1;
      b.width = width;
      b.height = height;
    }
    if (b.width != w || b.height != h) {
      w = b.width;
      h = b.height;
      if (w < 1 || h < 1 || w > 1920 || h > 1080)
        return 6;
      if (!primary) {
        free(pixels);
        pixels = malloc(w * h * 4);
        if (!pixels)
          return 7;
      }
    }
    for (long i = 0; i < count; ++i) {
      struct input ev = b.events[i];
      if (ev.type >= 4)
        XTestFakeMotionEvent(d, 0, ev.x * width / w, ev.y * height / h, 0);
      if (ev.type == 4 || ev.type == 5)
        XTestFakeButtonEvent(d, ev.detail, ev.type == 4, 0);
      if (ev.type == 2 || ev.type == 3)
        XTestFakeKeyEvent(d, ev.detail, ev.type == 2, 0);
    }
    if (primary)
      wm_pump();
    int capture = !primary || !damage || dirty;
    XRectangle parts[8];
    int pieces = 0;
    XRectangle area = {0, 0, width, height};
    if (damage && dirty) {
      // Subtract atomically before capture so later drawing stays pending.
      XDamageSubtract(d, damage, None, region);
      dirty = 0;
      if (!initial) {
        int rectangles = 0;
        XRectangle bounds = {0};
        XRectangle *list =
            XFixesFetchRegionAndBounds(d, region, &rectangles, &bounds);
        if (list) {
          if (rectangles && bounds.x >= 0 && bounds.y >= 0 &&
              bounds.x + bounds.width <= width &&
              bounds.y + bounds.height <= height)
          {
            area = bounds;
            // A caret and a panel clock should not pull a whole screen.
            if (primary && rectangles > 1 && rectangles <= 8) {
              unsigned total = 0;
              for (int i=0; i<rectangles; ++i) {
                parts[i] = list[i];
                total += (unsigned)list[i].width * list[i].height;
              }
              if (total * 2 + 16384 < (unsigned)bounds.width * bounds.height)
                pieces = rectangles;
            }
          }
          else if (!rectangles)
            capture = 0;
          XFree(list);
        }
      }
    }
    for (int i = 0; i < pieces; i++) {
      area = parts[i];
      if (i + 1 == pieces) break;
      image->width = area.width;
      image->height = area.height;
      image->bytes_per_line = area.width * 4;
      if (!XShmGetImage(d, root, image, area.x, area.y, AllPlanes))
        return 13;
      unsigned origin = ((unsigned)area.y << 16) | (unsigned)area.x;
      if (syscall(602, image->data, area.width, area.height,
                  &pointer_image, pointer_size, (unsigned long)origin) < 0)
        return 16;
    }
    if (capture) {
      // Depth 24 with 32 bits per pixel. Pack just the changed rectangle
      // at the start of the full-capacity shared segment.
      image->width = area.width;
      image->height = area.height;
      image->bytes_per_line = area.width * 4;
      if (!XShmGetImage(d, root, image, area.x, area.y, AllPlanes))
        return 13;
      initial = 0;
    }
    if (primary) {
      // CursorNotify covers shape changes. Periodic sampling also
      // catches XWarpPointer without requesting a whole root frame.
      if (capture || count || cursor_dirty || ++idle >= 6) {
        idle = 0;
        if (!read_pointer(d) && !pointer_size)
          return 18;
        unsigned origin = ((unsigned)area.y << 16) | (unsigned)area.x;
        if (syscall(602, capture ? image->data : NULL, area.width, area.height,
                    &pointer_image, pointer_size, (unsigned long)origin) < 0)
          return 16;
      } else
        XFlush(d);
    } else {
      for (int y = 0; y < h; ++y) {
        uint32_t *src = (uint32_t *)(image->data +
                                     (y * height / h) * image->bytes_per_line);
        for (int x = 0; x < w; ++x)
          pixels[y * w + x] = src[x * width / w];
      }
      syscall(602, pixels, w, h, 1);
    }
    int status;
    pid_t child;
    while ((child = waitpid(-1, &status, WNOHANG)) > 0) {
      if (child == server)
        return 9;
      if (!primary && argc > 1)
        return WIFEXITED(status) ? WEXITSTATUS(status) : 10;
    }
    if (count || capture) quiet = 0;
    else if (quiet < 12) quiet++;
    usleep(primary ? (quiet >= 12 ? 20000 : 10000) : 50000);
  }
}
