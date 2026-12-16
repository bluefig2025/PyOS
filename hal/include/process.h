#pragma once
#include <stddef.h>
#include <stdint.h>

#define PROCESS_LIMIT 32
#define CPU_LIMIT 8
#define OUTPUT_SIZE 8192
enum { FREE, READY, SLEEPING, INPUT, REQUEST, EXITED, FAULTED, KILLED };
struct process_info {
  uint32_t pid, state, slices, preemptions, status, length, dropped;
  uint64_t fault_at, error, rip;
  char name[32];
  unsigned cpus, service;
};
extern volatile uint64_t user_ticks;
uintptr_t process_init(uint64_t *root);
uint64_t *process_tick(uint64_t *frame);
uint64_t *process_trap(uint64_t *frame);
int process_spawn(const char *name, const char *source, size_t n,
                  const char *args, size_t arglen, unsigned probe,
                  const char *input, size_t inlen);
int process_line(uint32_t pid, const char *source, size_t n);
int process_stop(uint32_t pid);
int process_reap(uint32_t pid);
int process_snapshot(unsigned slot, struct process_info *info, char *out);
unsigned cpu_index(void);
unsigned cpu_count(void);
int cpu_start(unsigned id);
uint64_t cpu_ticks(unsigned id);
long process_message(uint32_t pid, char *data, size_t n, int reply);
void process_dispatch(uint32_t pid);
