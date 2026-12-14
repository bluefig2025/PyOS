// Borrow checked Python-owned buffers for one call. No raw address escapes.
static unsigned dimension(mp_obj_t o) {
  mp_int_t n = mp_obj_get_int(o);
  if (n < 0 || n > 16384)
    mp_raise_ValueError(MP_ERROR_TEXT("pixel coordinate"));
  return n;
}
static uint32_t *region(mp_obj_t buffer, unsigned stride, unsigned x,
                        unsigned y, unsigned w, unsigned h, int flags) {
  mp_buffer_info_t info;
  mp_get_buffer_raise(buffer, &info, flags);
  if (!w || !h || x + w > stride ||
      ((uint64_t)(y + h) * stride) > info.len / 4 || ((uintptr_t)info.buf & 3))
    mp_raise_ValueError(MP_ERROR_TEXT("surface bounds"));
  return (uint32_t *)info.buf + y * stride + x;
}
// dst, stride, x, y, width, height, color OR src, pitch, sx, sy
static mp_obj_t pixels(size_t n, const mp_obj_t *a) {
  unsigned d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
           w = dimension(a[4]), h = dimension(a[5]);
  uint32_t *dst = region(a[0], d, x, y, w, h, MP_BUFFER_WRITE);
  if (n == 7) {
    uint32_t c = mp_obj_get_int_truncated(a[6]) & 0xffffff;
    for (unsigned j = 0; j < h; j++)
      for (unsigned i = 0; i < w; i++)
        dst[j * d + i] = c;
  } else if (n == 10) {
    unsigned s = dimension(a[7]);
    uint32_t *src =
        region(a[6], s, dimension(a[8]), dimension(a[9]), w, h, MP_BUFFER_READ);
    for (unsigned j = 0; j < h; j++) {
      unsigned k = (uintptr_t)dst > (uintptr_t)src ? h - 1 - j : j;
      memmove(dst + k * d, src + k * s, w * 4);
    }
  } else
    mp_raise_ValueError(MP_ERROR_TEXT("invalid pixel operation"));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(pixels_obj, 7, 10, pixels);
// Antialiased bitmap coverage. Validate both spans before blending.
static mp_obj_t mask(size_t n, const mp_obj_t *a) {
  unsigned d = dimension(a[1]), x = dimension(a[2]), y = dimension(a[3]),
           w = dimension(a[4]), h = dimension(a[5]);
  unsigned pitch = dimension(a[7]), sx = dimension(a[8]), sy = dimension(a[9]);
  uint32_t c = mp_obj_get_int_truncated(a[10]);
  mp_buffer_info_t m;
  mp_get_buffer_raise(a[6], &m, MP_BUFFER_READ);
  if (sx + w > pitch || (sy + h) * pitch > m.len)
    mp_raise_ValueError(MP_ERROR_TEXT("mask bounds"));
  uint32_t *dst = region(a[0], d, x, y, w, h, MP_BUFFER_WRITE);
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
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mask_obj, 11, 11, mask);
static mp_obj_t present(size_t n, const mp_obj_t *a) {
  unsigned x = dimension(a[1]), y = dimension(a[2]), w = dimension(a[3]),
           h = dimension(a[4]);
  bounds(x, y, w, h);
  uint32_t *src = region(a[0], boot->width, x, y, w, h, MP_BUFFER_READ);
  uint32_t *fb = (uint32_t *)boot->framebuffer + y * boot->stride + x;
  for (unsigned j = 0; j < h; j++) {
    if (boot->pixel_format)
      memcpy(fb, src, w * 4);
    else
      for (unsigned i = 0; i < w; i++) {
        uint32_t c = src[i];
        fb[i] = ((c & 255) << 16) | (c & 0xff00) | (c >> 16);
      }
    fb += boot->stride;
    src += boot->width;
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(present_obj, 5, 5, present);
static mp_obj_t input_byte(void) { return MP_OBJ_NEW_SMALL_INT(input_read()); }
static MP_DEFINE_CONST_FUN_OBJ_0(input_byte_obj, input_byte);
static mp_obj_t input_info(void) {
  mp_obj_t v[] = {MP_OBJ_NEW_SMALL_INT(input_depth()),
                  mp_obj_new_int_from_ull(keyboard_dropped()),
                  mp_obj_new_bool(mouse_ready),
                  mp_obj_new_bool(boot->text_only)};
  return mp_obj_new_tuple(4, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_info_obj, input_info);
