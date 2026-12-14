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

static int offset_arg(mp_obj_t obj) {
  mp_int_t k = mp_obj_get_int(obj);
  if (k < -16384 || k > 16384)
    mp_raise_ValueError(MP_ERROR_TEXT("layer offset"));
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
static mp_obj_t layer(size_t n, const mp_obj_t *a) {
  int d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
      w = dimension(a[4]), h = dimension(a[5]), sw = dimension(a[7]),
      sh = dimension(a[8]), sx = offset_arg(a[9]), sy = offset_arg(a[10]),
      r = dimension(a[11]), opacity = dimension(a[12]), blur = dimension(a[13]);
  if (!sw || !sh || r > 128 || 2 * r > sw || 2 * r > sh || opacity > 255 ||
      blur > 48)
    mp_raise_ValueError(MP_ERROR_TEXT("invalid layer"));
  uint32_t *dst = region(a[0], d, x, y, w, h, MP_BUFFER_WRITE);
  bool solid = mp_obj_is_int(a[6]), stroke = a[14] != mp_const_none;
  uint32_t color = solid ? mp_obj_get_int_truncated(a[6]) & 0xffffff : 0;
  uint32_t border = stroke ? mp_obj_get_int_truncated(a[14]) & 0xffffff : 0;
  uint32_t *src = solid ? NULL : region(a[6], sw, 0, 0, sw, sh, MP_BUFFER_READ);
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
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(layer_obj, 15, 15, layer);

// Cairo ARGB32 is premultiplied. Accept unaligned frozen bytes as input.
static mp_obj_t sprite(size_t n, const mp_obj_t *a) {
  unsigned d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
           w = dimension(a[4]), h = dimension(a[5]), p = dimension(a[7]),
           sx = dimension(a[8]), sy = dimension(a[9]);
  uint32_t *dst = region(a[0], d, x, y, w, h, MP_BUFFER_WRITE);
  mp_buffer_info_t info;
  mp_get_buffer_raise(a[6], &info, MP_BUFFER_READ);
  if (sx + w > p || (uint64_t)(sy + h) * p > info.len / 4)
    mp_raise_ValueError(MP_ERROR_TEXT("sprite bounds"));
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
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(sprite_obj, 10, 10, sprite);

// One vertical gradient column. Subpixel stops allow smooth curved bands.
static mp_obj_t ramp(size_t n, const mp_obj_t *a) {
  int d = dimension(a[1]), x = dimension(a[2]), h = dimension(a[3]);
  uint32_t *dst = region(a[0], d, x, 0, 1, h, MP_BUFFER_WRITE);
  size_t len;
  mp_obj_t *stops;
  mp_obj_get_array(a[4], &len, &stops);
  if (len < 4 || len > 256 || len % 2)
    mp_raise_ValueError(MP_ERROR_TEXT("gradient stops"));
  int y = 0, prev = 0;
  uint32_t start = 0;
  for (size_t i = 0; i < len; i += 2) {
    mp_int_t pos = mp_obj_get_int(stops[i]);
    if (pos < -(1 << 24) || pos > (1 << 24) || (!i && pos > 0) ||
        (i && pos < prev))
      mp_raise_ValueError(MP_ERROR_TEXT("gradient order"));
    uint32_t end = mp_obj_get_int_truncated(stops[i + 1]) & 0xffffff;
    if (i)
      while (y < h && y * 256 < pos) {
        unsigned ratio = (uint64_t)(y * 256 - prev) * 256 / (pos - prev);
        dst[y * d] = over_rgb(start, end, ratio);
        y++;
      }
    prev = pos;
    start = end;
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(ramp_obj, 5, 5, ramp);

static mp_obj_t clock_start(void) {
  if (!boot->year)
    return mp_const_none;
  mp_obj_t fields[] = {
      mp_obj_new_int(boot->year),   mp_obj_new_int(boot->month),
      mp_obj_new_int(boot->day),    mp_obj_new_int(boot->hour),
      mp_obj_new_int(boot->minute), mp_obj_new_int(boot->second)};
  return mp_obj_new_tuple(6, fields);
}
static MP_DEFINE_CONST_FUN_OBJ_0(clock_start_obj, clock_start);
