#pragma once
#include <stdint.h>
mp_uint_t mp_hal_ticks_ms(void);
mp_uint_t mp_hal_ticks_us(void);
mp_uint_t mp_hal_ticks_cpu(void);
void mp_hal_delay_ms(mp_uint_t);
void mp_hal_delay_us(mp_uint_t);
int mp_hal_stdin_rx_chr(void);
mp_uint_t mp_hal_stdout_tx_strn(const char *, size_t);
static inline void mp_hal_set_interrupt_char(int c) { (void)c; }
