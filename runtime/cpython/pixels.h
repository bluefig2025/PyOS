#pragma once
// Borrow checked Python-owned buffers for one call. No raw address escapes.
static unsigned dimension(Obj o) {
  long n = number(o);
  if (n < 0 || n > 16384)
    invalid("pixel coordinate");
  return n;
}
static uint32_t *region(Obj buffer, unsigned stride, unsigned x, unsigned y,
                        unsigned w, unsigned h, int flags) {
  Span info;
  span(buffer, &info, flags);
  if (!w || !h || x + w > stride ||
      ((uint64_t)(y + h) * stride) > info.len / 4 || ((uintptr_t)info.buf & 3))
    invalid("surface bounds");
  return (uint32_t *)info.buf + y * stride + x;
}
// dst, stride, x, y, width, height, color OR src, pitch, sx, sy
static Obj pixels(size_t n, const Obj *a) {
  unsigned d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
           w = dimension(a[4]), h = dimension(a[5]);
  uint32_t *dst = region(a[0], d, x, y, w, h, 1);
  if (n == 7) {
    uint32_t c = number(a[6]) & 0xffffff;
    for (unsigned j = 0; j < h; j++)
      for (unsigned i = 0; i < w; i++)
        dst[j * d + i] = c;
  } else if (n == 10) {
    unsigned s = dimension(a[7]);
    uint32_t *src = region(a[6], s, dimension(a[8]), dimension(a[9]), w, h, 0);
    for (unsigned j = 0; j < h; j++) {
      unsigned k = (uintptr_t)dst > (uintptr_t)src ? h - 1 - j : j;
      memmove(dst + k * d, src + k * s, w * 4);
    }
  } else
    invalid("invalid pixel operation");
  return Py_None;
}
METHOD(pixels, 7, 10)
// Antialiased bitmap coverage. Validate both spans before blending.
static Obj mask(size_t n, const Obj *a) {
  unsigned d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
           w = dimension(a[4]), h = dimension(a[5]);
  unsigned pitch = dimension(a[7]), sx = dimension(a[8]), sy = dimension(a[9]);
  uint32_t c = number(a[10]);
  Span m;
  span(a[6], &m, 0);
  if (sx + w > pitch || (sy + h) * pitch > m.len)
    invalid("mask bounds");
  uint32_t *dst = region(a[0], d, x, y, w, h, 1);
  for (unsigned j = 0; j < h; j++)
    for (unsigned i = 0; i < w; i++) {
      unsigned k = ((uint8_t *)m.buf)[(j + sy) * pitch + i + sx];
      if (!k)
        continue;
      uint32_t prev = dst[j * d + i], rgb = 0;
      for (int shift = 0; shift < 24; shift += 8)
        rgb |=
            ((((prev >> shift) & 255) * (255 - k) + ((c >> shift) & 255) * k) /
             255)
            << shift;
      dst[j * d + i] = rgb;
    }
  return Py_None;
}
METHOD(mask, 11, 11)
// One flag per 128 bytes in each row of a packed X damage rectangle.
#define SPAN_PIXELS 32
static unsigned char *damage_flags(Obj buffer, unsigned w, unsigned h) {
  Span flags;
  span(buffer, &flags, 1);
  if (flags.len < (w + SPAN_PIXELS - 1) / SPAN_PIXELS * h)
    invalid("short display damage map");
  return flags.buf;
}
static Obj present(size_t n, const Obj *a) {
  unsigned x = dimension(a[1]), y = dimension(a[2]), w = dimension(a[3]),
           h = dimension(a[4]);
  bounds(x, y, w, h);
  uint32_t *src = region(a[0], boot->width, x, y, w, h, 0);
  uint32_t *fb = (uint32_t *)boot->framebuffer + y * boot->stride + x;
  unsigned char *flags = n == 6 ? damage_flags(a[5], w, h) : NULL;
  size_t written = 0;
  for (unsigned j = 0; j < h; j++) {
    for (unsigned start = 0; start < w;) {
      unsigned end = w;
      if (flags) {
        while (start < w && !*flags) {
          start += SPAN_PIXELS;
          flags++;
        }
        if (start >= w)
          break;
        end = start;
        while (end < w && *flags) {
          end += SPAN_PIXELS;
          flags++;
        }
        if (end > w)
          end = w;
      }
      written += (end - start) * 4;
      if (boot->pixel_format)
        memcpy(fb + start, src + start, (end - start) * 4);
      else
        for (unsigned i = start; i < end; i++) {
          uint32_t c = src[i];
          fb[i] = ((c & 255) << 16) | (c & 0xff00) | (c >> 16);
        }
      start = end;
    }
    fb += boot->stride;
    src += boot->width;
  }
  return flags ? integer(written) : Py_None;
}
METHOD(present, 5, 6)
static Obj input_byte(size_t nargs, Obj const *args) {
  return integer(input_read());
}
METHOD(input_byte, 0, 0)
static Obj input_info(size_t nargs, Obj const *args) {

  Obj v[] = {integer(input_depth()), unsigned_integer(keyboard_dropped()),
             boolean(mouse_ready), integer(boot->text_only)};
  return tuple(4, v);
}
METHOD(input_info, 0, 0)
