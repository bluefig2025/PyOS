.text
// SysV RDI holds the original boot_info, RSI the reserved stack top.
.global reenter_kernel
reenter_kernel:
 cli
 cld
 mov %rsi,%rsp
 and $-16,%rsp
 xor %ebp,%ebp
 call kernel_entry
 ud2

.global load_gdt
load_gdt:
 lgdt (%rdi)
 pushq $8
 leaq 1f(%rip),%rax
 pushq %rax
 lretq
1:
 mov $16,%ax
 mov %ax,%ds
 mov %ax,%es
 mov %ax,%ss
 xor %eax,%eax
 mov %ax,%fs
 mov %ax,%gs
 mov $24,%ax
 ltr %ax
 ret
.macro ISR num err=0
.global isr\num
isr\num:
 .if !\err
 pushq $0
 .endif
 pushq $\num
 jmp common_interrupt
.endm
ISR 0
ISR 1
ISR 2
ISR 3
ISR 4
ISR 5
ISR 6
ISR 7
ISR 8,1
ISR 9
ISR 10,1
ISR 11,1
ISR 12,1
ISR 13,1
ISR 14,1
ISR 15
ISR 16
ISR 17,1
ISR 18
ISR 19
ISR 20
ISR 21,1
ISR 22
ISR 23
ISR 24
ISR 25
ISR 26
ISR 27
ISR 28
ISR 29,1
ISR 30,1
ISR 31
ISR 32
ISR 33
ISR 39
ISR 44
ISR 47
ISR 48
ISR 49
ISR 50
ISR 51
ISR 64
ISR 65
ISR 66
ISR 67
ISR 68
ISR 69
ISR 70
ISR 71
ISR 128
ISR 255
// SYSCALL does not change RSP. Use a private per-CPU stack pointer
// before touching memory, then synthesize the same frame as an interrupt.
.global app_syscall
app_syscall:
 swapgs
 mov %rsp,%gs:8
 mov %gs:0,%rsp
 pushq $0x33
 pushq %gs:8
 swapgs
 pushq %r11
 pushq $0x2b
 pushq %rcx
 pushq $0
 pushq $129
common_interrupt:
 cld
 push %rax
 push %rbx
 push %rcx
 push %rdx
 push %rsi
 push %rdi
 push %rbp
 push %r8
 push %r9
 push %r10
 push %r11
 push %r12
 push %r13
 push %r14
 push %r15
 mov %rsp,%rdi
 and $-16,%rsp
 call interrupt_dispatch
 # Dispatcher returns the selected task interrupt frame.
 mov %rax,%rsp
 pop %r15
 pop %r14
 pop %r13
 pop %r12
 pop %r11
 pop %r10
 pop %r9
 pop %r8
 pop %rbp
 pop %rdi
 pop %rsi
 pop %rdx
 pop %rcx
 pop %rbx
 pop %rax
 add $16,%rsp
 iretq
.section .data.rel.ro,"aw"
.global msi_table
msi_table:
.quad isr64,isr65,isr66,isr67,isr68,isr69,isr70,isr71
.global isr_table
isr_table:
.quad isr0,isr1,isr2,isr3,isr4,isr5,isr6,isr7,isr8,isr9,isr10,isr11,isr12,isr13,isr14,isr15
.quad isr16,isr17,isr18,isr19,isr20,isr21,isr22,isr23,isr24,isr25,isr26,isr27,isr28,isr29,isr30,isr31,isr32,isr33
.section .note.GNU-stack,"",@progbits

// Relocated as a unit to a firmware-reserved SIPI page. No real-mode stack.
// DS initially points at the same 64 KiB segment as CS.
.section .data.rel.ro,"aw"
.balign 16
.code16
.global ap_start,ap_end,ap_cr3,ap_far,ap_gdtr,ap_stack,ap_long
ap_start:
 cli
 cld
 mov %cs,%ax
 mov %ax,%ds
 lgdtl (ap_gdtr-ap_start)
 mov $0x620,%eax
 mov %eax,%cr4
 movl (ap_cr3-ap_start),%eax
 mov %eax,%cr3
 mov $0xc0000080,%ecx
 rdmsr
 or $0x900,%eax
 wrmsr
 mov $0x80000011,%eax
 mov %eax,%cr0
 ljmpl *(ap_far-ap_start)
.code64
ap_long:
 mov $16,%ax
 mov %ax,%ds
 mov %ax,%es
 mov %ax,%ss
 mov ap_stack(%rip),%rsp
 movabs $ap_main,%rax
 call *%rax
 ud2
.balign 8
ap_stack: .quad 0
ap_cr3: .long 0
ap_far: .long 0
 .word 8
ap_gdtr: .word 55
 .long 0
ap_end:
