# Interrupts, timing and events

The kernel installs a private GDT and IDT, a 64-bit TSS, and an IST stack for
double faults. Exception stubs normalize hardware/no-error-code frames, save
general registers, align the SysV call stack and enter the diagnostic dispatcher.
CPU exceptions print vector, error code, RIP and CR2 through COM1, then halt with
interrupts disabled. Real divide, invalid opcode, GP, page and double faults are
generated and verified by the expanded VM suite. Double-fault testing deliberately
uses an unmapped stack so the CPU takes the TSS IST path.

The legacy 8259 PIC is remapped to vectors 32–47. IRQ0 and IRQ1 are enabled at first. Successful auxiliary setup also unmasks IRQ2 and IRQ12.

Spurious IRQ7/15 use ISR checks. Q35 PIT channel 0 runs at a nominal 100 Hz with
divisor 11932. `ticks_ms` returns counter*10, with roughly 10 ms resolution and
small divisor drift; this is monotonic uptime, not wall-clock time. There is no
RTC/NTP synchronization. Delays round up to a tick and idle with HLT.

IRQ0 increments the native 64-bit tick counter. IRQ1 and IRQ12 read the PS/2 data port and
queue tagged bytes into a 1,024-slot ring. When full it drops incoming bytes and counts losses.
See [PyInput](input-subsystem.md) for recovery. Native handlers
acknowledge the PIC before IRET. They never allocate Python objects or run Python.
The interpreter/input loop consumes events synchronously, translates scancodes in
Python and wakes cooperative tasks at safe points; GC cannot reenter from an IRQ.
Long-running Python applications must yield/control their execution explicitly;
the shell cannot preempt them. Serial input is polled, not interrupt-driven.

The PS/2 controller enables port 1, IRQ1 and translated Set 1; the keyboard receives
enable-scanning. Python tracks press/release, both Shift keys, Ctrl, Caps Lock,
ASCII, Enter, Backspace, Escape and extended arrows. USB, international layouts,
PrintScreen/Pause sequences, hotplug and LEDs are outside this version.

APIC migration will require ACPI MADT discovery, local/IOAPIC routing, interrupt
mask/EOI abstraction, calibrated per-CPU clocks and SMP-safe event queues. No APIC
or secondary-CPU support is claimed in 0.2.0.
