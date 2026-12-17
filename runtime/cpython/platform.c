// Single-threaded musl substrate. Each address space owns its page arena.
#define _GNU_SOURCE
#include <elf.h>
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <sys/auxv.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>
#ifdef USER
#include "process_abi.h"
#include "user.h"
extern char heap_start[];
#else
#include "hal.h"
#endif

#define PAGE 4096
static unsigned char pages[32768];
static uintptr_t start;
static size_t capacity, cursor;
#ifdef USER
static size_t committed;
#endif
size_t mapped;
static unsigned long now(void) {
#ifdef USER
  return call(SYS_TICKS, 0, 0);
#else
  return timer_ticks * 10;
#endif
}
static long output(const char *s, size_t n) {
#ifdef USER
  for (size_t i = 0; i < n; i += 1024)
    if (call(SYS_WRITE, (long)(s + i), n - i > 1024 ? 1024 : n - i) < 0)
      return -EIO;
#else
  serial_write(s, n);
#endif
  return n;
}
void runtime_exit(long status) {
#ifdef USER
  finish(status);
#else
  (void)status;
  panic("CPython stopped");
#endif
}
int __set_thread_area(void *p) {
#ifdef USER
  return call(SYS_TLS, (long)p, 0);
#else
  uintptr_t base = (uintptr_t)p;
  __asm__ volatile("wrmsr" ::"c"(0xc0000100), "a"((uint32_t)base),
                   "d"((uint32_t)(base >> 32))
                   : "memory");
  return 0;
#endif
}
long __syscall_cp_asm(volatile void *cancel, long nr, long a, long b, long c,
                      long d, long e, long f);
long pyos_call(long nr, long a, long b, long c, long d, long e, long f);
long __syscall_cp_asm(volatile void *cancel, long nr, long a, long b, long c,
                      long d, long e, long f) {
  return pyos_call(nr, a, b, c, d, e, f);
}
void __cp_begin(void) {}
void __cp_end(void) {}
void __cp_cancel(void) {}
int __clone(int (*fn)(void *), void *stack, int flags, void *arg, ...) {
  return -ENOSYS;
}
static long map_pages(size_t size) {
  if (!size || size > capacity * PAGE)
    return -ENOMEM;
  size_t n = (size + PAGE - 1) / PAGE;
  for (int pass = 0; pass < 2; pass++) {
    size_t first = pass ? 0 : cursor, run = 0;
    for (size_t i = first; i < capacity; i++) {
      run = pages[i] ? 0 : run + 1;
      if (run == n) {
        size_t pos = i + 1 - n;
#ifdef USER
        while (i >= committed) {
          if (call(SYS_GROW, 0, 0) < 0)
            return -ENOMEM;
          committed += HEAP_CHUNK / PAGE;
        }
#endif
        memset(pages + pos, 1, n);
        mapped += n * PAGE;
        cursor = i + 1;
        void *base = (void *)(start + pos * PAGE);
        memset(base, 0, n * PAGE);
        return (long)base;
      }
    }
  }
  return -ENOMEM;
}
long pyos_call(long nr, long a, long b, long c, long d, long e, long f) {
  switch (nr) {
  case SYS_mmap:
    if (!(d & MAP_ANONYMOUS) || d & MAP_FIXED || c & PROT_EXEC)
      return -ENOTSUP;
    return map_pages(b);
  case SYS_munmap: {
    size_t off = (uintptr_t)a - start;
    if (off % PAGE || off >= capacity * PAGE || !b ||
        (size_t)b > capacity * PAGE - off)
      return -EINVAL;
#ifdef USER
    if (start + off < USER_BASE + USER_END &&
        start + off + b > USER_BASE + USER_GUARD)
      return -EINVAL;
#endif
    for (size_t i = off / PAGE; i < (off + b + PAGE - 1) / PAGE; i++) {
      if (pages[i]) {
        pages[i] = 0;
        mapped -= PAGE;
      }
    }
    return 0;
  }
  case SYS_brk:
    return 0;
  case SYS_madvise:
    return -ENOSYS;
  case SYS_write:
    return a == 1 || a == 2 ? output((void *)b, c) : -EBADF;
  case SYS_writev: {
    if (a != 1 && a != 2)
      return -EBADF;
    struct iovec *v = (void *)b;
    long total = 0;
    for (int i = 0; i < c; i++) {
      long sent = output(v[i].iov_base, v[i].iov_len);
      if (sent < 0)
        return total ? total : sent;
      total += sent;
    }
    return total;
  }
  case SYS_read:
    return a == 0 ? 0 : -EBADF;
  case SYS_close:
    return a >= 0 && a < 3 ? 0 : -EBADF;
  case SYS_fcntl:
    return a >= 0 && a < 3 ? 0 : -EBADF;
  case SYS_ioctl:
    return -ENOTTY;
  case SYS_lseek:
    return -ESPIPE;
  case SYS_open:
  case SYS_openat:
  case SYS_stat:
  case SYS_lstat:
  case SYS_access:
  case SYS_readlink:
    return -ENOENT;
  case SYS_fstat:
  case SYS_newfstatat: {
    if (a < 0 || a > 2)
      return -ENOENT;
    struct stat *st = (void *)(nr == SYS_fstat ? b : c);
    memset(st, 0, sizeof(*st));
    st->st_mode = S_IFCHR | 0600;
    st->st_blksize = 4096;
    return 0;
  }
  case SYS_getcwd:
    if (b < 2)
      return -ERANGE;
    memcpy((void *)a, "/", 2);
    return 2;
  case SYS_rt_sigprocmask:
  case SYS_rt_sigaction:
  case SYS_sigaltstack:
  case SYS_getuid:
  case SYS_geteuid:
  case SYS_getgid:
  case SYS_getegid:
    return 0;
  case SYS_gettid:
  case SYS_getpid:
  case SYS_set_tid_address:
#ifdef USER
    return call(SYS_PID, 0, 0);
#else
    return 1;
#endif
  case SYS_futex:
    return (b & 127) == 1 ? 0 : -EAGAIN;
  case SYS_clock_gettime:
  case SYS_clock_getres: {
    struct timespec *t = (void *)b;
    unsigned long ms = nr == SYS_clock_gettime ? now() : 10;
    if (t) {
      t->tv_sec = ms / 1000;
      t->tv_nsec = ms % 1000 * 1000000;
      if (nr == SYS_clock_gettime && a == CLOCK_REALTIME) {
#ifdef USER
        t->tv_sec += call(SYS_EPOCH, 0, 0);
#else
        t->tv_sec += boot_epoch();
#endif
      }
    }
    return 0;
  }
  case SYS_nanosleep:
  case SYS_clock_nanosleep: {
    const struct timespec *t = (void *)(nr == SYS_nanosleep ? a : c);
    long ms = t->tv_sec * 1000 + (t->tv_nsec + 999999) / 1000000;
    if (nr == SYS_clock_nanosleep && b & TIMER_ABSTIME)
      ms -= (long)now();
    if (ms > 0) {
#ifdef USER
      return call(SYS_SLEEP, ms, 0);
#else
      unsigned long end = now() + ms;
      while (now() < end)
        __asm__ volatile("hlt");
#endif
    }
    return 0;
  }
  case SYS_getrandom: {
    // Fail explicitly if this machine cannot supply hardware randomness.
    unsigned int x, y, z, w;
    __asm__ volatile("cpuid"
                     : "=a"(x), "=b"(y), "=c"(z), "=d"(w)
                     : "a"(1), "c"(0));
    if (!(z & (1u << 30)))
      return -ENOSYS;
    for (long i = 0; i < b; i += 8) {
      unsigned long r;
      unsigned char ok = 0;
      for (int j = 0; j < 10 && !ok; j++)
        __asm__ volatile("rdrand %0; setc %1" : "=&r"(r), "=qm"(ok));
      if (!ok)
        return -EAGAIN;
      memcpy((void *)(a + i), &r, b - i < 8 ? b - i : 8);
    }
    return b;
  }
  case SYS_exit:
  case SYS_exit_group:
    runtime_exit(a);
    return -1;
  default:
    return -ENOSYS;
  }
}

int pthread_getattr_np(pthread_t t, pthread_attr_t *attr) {
  pthread_attr_init(attr);
#ifdef USER
  return pthread_attr_setstack(attr, (void *)(USER_BASE + USER_GUARD + PAGE),
                               USER_SOURCE - USER_GUARD - PAGE);
#else
  return pthread_attr_setstack(attr, (void *)boot->stack, boot->stack_size);
#endif
}
extern void __init_libc(char **, char *);
extern char tls_start[], tls_end[], tls_data_end[];
void libc_start(void) {
#ifdef USER
  start = (uintptr_t)heap_start;
  // Mark the guard, stack and input as occupied in the virtual arena.
  size_t fixed = (USER_BASE + USER_GUARD - start) / PAGE;
  committed = (USER_BASE + USER_END - start) / PAGE;
  memset(pages + fixed, 1, committed - fixed);
  capacity = committed + HEAP_CHUNKS * (HEAP_CHUNK / PAGE);
#else
  start = boot->heap;
  capacity = boot->heap_size / PAGE;
#endif
  if (capacity > sizeof(pages))
    capacity = sizeof(pages);
  static Elf64_Phdr tls;
  tls.p_type = PT_TLS;
  tls.p_align = 64;
  tls.p_vaddr = (uintptr_t)tls_start;
  tls.p_filesz = tls_data_end - tls_start;
  tls.p_memsz = tls_end - tls_start;
  static uintptr_t env[] = {
      0,        AT_PAGESZ,   PAGE, AT_PHDR, (uintptr_t)&tls, AT_PHNUM, 1,
      AT_PHENT, sizeof(tls), 0,    0};
  __init_libc((char **)env, "pyos");
}
