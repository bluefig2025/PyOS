# Three-button PS/2 mouse

The native Q35 startup in `hal/x86_64/platform/hal.c` enables the auxiliary
and keyboard ports, reads the controller configuration and enables translated
keyboard input and interrupts. It sends auxiliary defaults (F6) and reporting
enable (F4) via D4. Each command has bounded polling and up to three attempts.
A matching auxiliary FA confirms success. FE requests a retry. Failed ACKs
produce a serial warning and leave the mouse IRQ masked. A controller-level
input or configuration timeout remains fatal on this hardware target.

On success the PIC unmasks IRQ2 and IRQ12. Vector 44 enters the common dispatcher.
Python requires bit 3 in a packet header and resets an incomplete three-byte
packet after a gap over 200 ms. Sign flags extend the two motion bytes. Overflow
flags suppress motion and increment the error counter. X increases rightward,
Y increases downward after inversion, and movement is scaled by 1, 2 or 3
before clamping to the screen. Bits 1, 2 and 4 represent left, right and middle.

The pointer is drawn last with arrow, text and resize shapes. Its hotspot is
near the arrow tip or centered for the other shapes. The compositor clips at
the display boundary. The cursor visibility flag is internal. This driver uses
the base protocol without wheel negotiation or hotplug.
