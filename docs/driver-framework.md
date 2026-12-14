# PyDriver

`kernel/hardware.py` creates a `Registry` per boot, with platform, PCI and block buses. `Device` records a unique name, bus, kind, parent, capabilities, driver, instance, state and last error. PCI functions use bus, slot and function names. A disk points to its controller and a partition to its disk. Inspect `/sys/devices`, `/sys/drivers` and `/proc/devices`.

The platform adapters describe the boot UART, PIT and PS/2 keyboard. The auxiliary input and GOP devices depend on native initialization. Those drivers remain initialized before the Python registry exists. PCI drivers are built-in classes registered in deterministic order.

| State | Transition |
|---|---|
| DISCOVERED | A bus has constructed a device. |
| UNBOUND | Registration succeeded. Unsupported functions stay visible. |
| PROBING | The first matching class constructs an instance and calls `start`. |
| ACTIVE | The instance initialized successfully. Only active controllers publish disks. |
| FAILED | Initialization raised. The registry records the error and attempts `stop` before releasing resources. |

A failed stop quarantines claims. A safe explicit unbind stops the instance, releases claims and returns the device to UNBOUND. A mounted disk or child partition blocks storage detach. This internal lifecycle does not implement live device removal, suspension, automatic rescanning or dynamic modules. See [adding a driver](driver-development-guide.md).
