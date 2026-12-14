# Modern VirtIO PCI

`drivers/virtio.py` maps the common, notification, ISR and device configuration capabilities of a modern PCI function. It validates lengths and BAR types and applies the notification offset multiplier. The transport enables memory decoding and bus mastering, disables INTx, resets, acknowledges the device, negotiates two feature words with VERSION_1, confirms FEATURES_OK, programs queue zero and sets DRIVER_OK.

The contiguous allocation holds descriptors at byte 0, available ring at 2048, used ring at 4096, block header/status at 6144/6160 and payload at 8192. A split ring accepts a power-of-two size from 4 through 128. One chain owns the queue at a time. The head is zero. Descriptor direction is from the device's perspective.

Fences separate publishing a chain, advancing the available index, notifying and consuming the used entry. Used index rollover is modulo 65536. A wrong head, unexpected index, invalid completion length or timeout fails the operation. Reset stops subsequent submissions on transport errors. No packed rings, multiqueue, legacy port transport or interrupt-driven completion. See [VirtIO 1.2](https://docs.oasis-open.org/virtio/virtio/v1.2/virtio-v1.2.html).
