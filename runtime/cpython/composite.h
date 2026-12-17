#include "pixels.h"
// Software composition on checked XRGB surfaces. Distances are in half-pixels.
static uint32_t over_rgb(uint32_t dst, uint32_t src, unsigned a) {
  if (!a)
    return dst;
  if (a >= 255)
    return src;
  unsigned b = 256 - a;
  return ((((dst & 0xff00ff) * b + (src & 0xff00ff) * a) >> 8) & 0xff00ff) |
         ((((dst & 0xff00) * b + (src & 0xff00) * a) >> 8) & 0xff00);
}

static int offset_arg(Obj obj) {
  long k = number(obj);
  if (k < -16384 || k > 16384)
    invalid("layer offset");
  return k;
}

// Coverage of a rounded corner, using squared distance within the edge pixel.
static unsigned coverage(int distance2, int r) {
  int outside = (r + 1) * (r + 1) - distance2;
  if (outside <= 0)
    return 0;
  if (outside >= 4 * r)
    return 255;
  return (unsigned)(outside * 255) / (4 * r);
}

// dst, pitch, clipped x,y,w,h, solid or surface, width,height, relative x,y,
// radius, opacity, shadow falloff, optional stroke. The source is never
// retained.
static Obj layer(size_t n, const Obj *a) {
  int d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
      w = dimension(a[4]), h = dimension(a[5]), sw = dimension(a[7]),
      sh = dimension(a[8]), sx = offset_arg(a[9]), sy = offset_arg(a[10]),
      r = dimension(a[11]), opacity = dimension(a[12]), blur = dimension(a[13]);
  if (!sw || !sh || r > 128 || 2 * r > sw || 2 * r > sh || opacity > 255 ||
      blur > 48)
    invalid("invalid layer");
  uint32_t *dst = region(a[0], d, x, y, w, h, 1);
  bool solid = PyLong_Check(a[6]), stroke = a[14] != Py_None;
  uint32_t color = solid ? number(a[6]) & 0xffffff : 0;
  uint32_t border = stroke ? number(a[14]) & 0xffffff : 0;
  uint32_t *src = solid ? NULL : region(a[6], sw, 0, 0, sw, sh, 0);
  int radius = 2 * r, outer = radius + 2 * blur;
  for (int j = 0; j < h; j++, dst += d) {
    int v = j + sy, ey = v < sh / 2 ? v : sh - 1 - v;
    int dy = ey < r ? radius - 2 * ey - 1 : 0;
    for (int i = 0; i < w;) {
      int u = i + sx;
      // Opaque interior spans need neither a mask nor per-pixel blending.
      if (ey >= 1 && u >= r + 1 && u < sw - r - 1 && opacity == 255) {
        int count = sw - r - 1 - u;
        if (count > w - i)
          count = w - i;
        if (src)
          memmove(dst + i, src + v * sw + u, count * 4);
        else
          for (int k = i; k < i + count; k++)
            dst[k] = color;
        i += count;
        continue;
      }
      int ex = u < sw / 2 ? u : sw - 1 - u;
      int dx = ex < r ? radius - 2 * ex - 1 : 0;
      if (dx <= outer + 1 && dy <= outer + 1) {
        int dist = dx * dx + dy * dy;
        unsigned mask = (ex < 0 || ey < 0) ? 0 : coverage(dist, radius);
        uint32_t pixel = dst[i];
        if (blur && mask < 255 && dist < outer * outer) {
          unsigned strength =
              (outer * outer - dist) * 255 / (outer * outer - radius * radius);
          if (strength > 255)
            strength = 255;
          pixel = over_rgb(pixel, 0x040819, strength * strength / 750);
        }
        if (mask) {
          uint32_t c = solid ? color : src[v * sw + u];
          if (stroke && (ex <= r || ey <= r)) {
            unsigned inner =
                (!ex || !ey) ? 0 : coverage(dist, radius >= 2 ? radius - 2 : 0);
            c = over_rgb(border, c, inner);
          }
          pixel = over_rgb(pixel, c, mask * opacity / 255);
        }
        dst[i] = pixel;
      }
      i++;
    }
  }
  return Py_None;
}
METHOD(layer, 15, 15)

// Cairo ARGB32 is premultiplied. Accept unaligned frozen bytes as input.
static Obj sprite(size_t n, const Obj *a) {
  unsigned d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
           w = dimension(a[4]), h = dimension(a[5]), p = dimension(a[7]),
           sx = dimension(a[8]), sy = dimension(a[9]);
  uint32_t *dst = region(a[0], d, x, y, w, h, 1);
  Span info;
  span(a[6], &info, 0);
  if (sx + w > p || (uint64_t)(sy + h) * p > info.len / 4)
    invalid("sprite bounds");
  for (unsigned j = 0; j < h; j++) {
    uint8_t *s = (uint8_t *)info.buf + 4 * ((sy + j) * p + sx);
    for (unsigned i = 0; i < w; i++, s += 4) {
      if (!s[3])
        continue;
      uint32_t fg = s[0] | (s[1] << 8) | (s[2] << 16);
      dst[i] = fg + over_rgb(dst[i], 0, s[3]);
    }
    dst += d;
  }
  return Py_None;
}
METHOD(sprite, 10, 10)

// One vertical gradient column. Subpixel stops allow smooth curved bands.
static Obj ramp(size_t n, const Obj *a) {
  int d = dimension(a[1]), x = dimension(a[2]), h = dimension(a[3]);
  uint32_t *dst = region(a[0], d, x, 0, 1, h, 1);
  size_t len;
  Obj *stops;
  array_items(a[4], &len, &stops);
  if (len < 4 || len > 256 || len % 2)
    invalid("gradient stops");
  int y = 0, prev = 0;
  uint32_t start = 0;
  for (size_t i = 0; i < len; i += 2) {
    long pos = number(stops[i]);
    if (pos < -(1 << 24) || pos > (1 << 24) || (!i && pos > 0) ||
        (i && pos < prev))
      invalid("gradient order");
    uint32_t end = number(stops[i + 1]) & 0xffffff;
    if (i)
      while (y < h && y * 256 < pos) {
        unsigned ratio = (uint64_t)(y * 256 - prev) * 256 / (pos - prev);
        dst[y * d] = over_rgb(start, end, ratio);
        y++;
      }
    prev = pos;
    start = end;
  }
  return Py_None;
}
METHOD(ramp, 5, 5)

static Obj clock_start(size_t nargs, Obj const *args) {

  if (!boot->year)
    return Py_None;
  Obj fields[] = {integer(boot->year),   integer(boot->month),
                  integer(boot->day),    integer(boot->hour),
                  integer(boot->minute), integer(boot->second)};
  return tuple(6, fields);
}
METHOD(clock_start, 0, 0)
