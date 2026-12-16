# Interrupt routing

The [native entry path](interrupt-model.md) starts with the 8259 PIC. On a compatible Q35 MADT, `Interrupts` checks CPU APIC capability, the expected xAPIC and first IOAPIC bases, redirection capacity and distinct pins. Source overrides supply GSI, polarity and trigger mode. It programs masked routes, enables the local APIC and unmasks the routes. Unsupported configurations retain the PIC.

| Event | Vector | Service |
|---|---:|---|
| PIT | 32 | Monotonic ticks and preemption at nominal 100 Hz |
| PS/2 keyboard | 33 | Enqueue tagged controller byte |
| PS/2 mouse | 44 | Enqueue auxiliary byte |
| Scheduling IPI | 48 | Acknowledge on the receiving AP and select a process |
| Supervisor dispatch | 49 | Run one specified PID for at most one tick, ring 0 only |
| Panic stop | 50 | Halt other CPUs without taking scheduler locks |
| PCI MSI | 64–71 | Native interrupt counter and local EOI |
| System call | 128 | User-callable interrupt gate, no controller EOI |
| APIC spurious | 255 | Return without ordinary EOI |

AHCI can reserve a single MSI vector and target the current APIC ID. The implementation saves the old message registers, programs address and data before enable, masks controller sources on stop and restores PCI MSI state. The request path still verifies PxCI, status and transferred length and clears device status. A vector count is not proof of DMA completion. VirtIO uses polled used rings. There is no MSI-X driver or general PCI INTx routing.

`register(irq, callback)` snapshots the counter. Scheduler polling delivers deltas outside interrupt context. Counters can aggregate multiple events. Inspect `cat /proc/interrupts`. Python never runs in the assembly interrupt frame. The PIT remains routed to CPU 0. It sends a scheduling IPI to other processors.
The [scheduler](processes.md) serializes selection and address-space ownership. Each processor has its own GDT, TSS, trap stack, fault stack and saved supervisor frame.
