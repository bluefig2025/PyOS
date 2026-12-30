// Xvfb has one virtual CRTC. Its initial size is also its RandR ceiling.
// Keep the same server and client connections when changing the root.
#include <X11/extensions/Xrandr.h>

static int set_root_size(Display *d, Window root, int width, int height) {
  XRRScreenResources *res = XRRGetScreenResources(d, root);
  int ok = 0;
  if (!res || res->ncrtc != 1 || res->noutput != 1)
    goto done;
  RROutput out = res->outputs[0];
  RRCrtc crtc = res->crtcs[0];
  RRMode mode = None;
  for (int i = 0; i < res->nmode; ++i) {
    XRRModeInfo *m = &res->modes[i];
    if (m->width == width && m->height == height) {
      mode = m->id;
      break;
    }
  }
  if (!mode) {
    char name[32];
    XRRModeInfo spec = {.width = width, .height = height,
                        .hSyncStart = width + 16, .hSyncEnd = width + 48,
                        .hTotal = width + 160, .vSyncStart = height + 3,
                        .vSyncEnd = height + 8, .vTotal = height + 30,
                        .name = name};
    spec.nameLength = snprintf(name, sizeof(name), "%dx%d", width, height);
    spec.dotClock = 60UL * spec.hTotal * spec.vTotal;
    mode = XRRCreateMode(d, root, &spec);
    if (!mode)
      goto done;
    XRRAddOutputMode(d, out, mode);
    XRRFreeScreenResources(res);
    res = XRRGetScreenResources(d, root);
    if (!res)
      return 0;
  }
  if (XRRSetCrtcConfig(d, res, crtc, CurrentTime, 0, 0, None, RR_Rotate_0,
                       NULL, 0) != Success)
    goto done;
  XRRSetScreenSize(d, root, width, height, (width * 254 + 480) / 960,
                   (height * 254 + 480) / 960);
  XRRFreeScreenResources(res);
  res = XRRGetScreenResources(d, root);
  XWindowAttributes attr;
  ok = res && XRRSetCrtcConfig(d, res, crtc, CurrentTime, 0, 0, mode,
                                RR_Rotate_0, &out, 1) == Success &&
       XGetWindowAttributes(d, root, &attr) &&
       attr.width == width && attr.height == height;
done:
  if (res)
    XRRFreeScreenResources(res);
  return ok;
}

static void resize_workspace(int w, int h) {
  sw = w;
  sh = h;
  drag = NULL;
  for (Client *c = clients; c < clients + MAXWIN; ++c) {
    if (!c->frame)
      continue;
    if (c->zoom) {
      c->r = c->restore;
      c->zoom = 0;
      maximize(c);
    } else {
      fit_workspace(c);
    }
    decorate(c);
  }
  dirty = cursor_dirty = 1;
  raise_shell();
}
