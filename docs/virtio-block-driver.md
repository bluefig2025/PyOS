# VirtIO Block

`drivers/virtblk.py` accepts vendor `1af4`, modern block device `1042` or transitional `1001` with block subsystem ID 2 and usable modern capabilities. `vda`, `vdb` and subsequent names reflect discovery order. Identify the data volume by mount and read-only state.

The driver negotiates read-only, logical block size and flush where offered. It samples configuration generation around the capacity read and retries at most eight times. Capacity and request offsets on the wire use 512-byte units. Payload alignment uses the negotiated logical sector size.

The request chain carries a 16-byte header, an optional data span and a device-written status byte initialized to 255. Both status and exact used length must agree. Writes to read-only disks are rejected by PyBlock. A flush descriptor is issued if negotiated. Without FLUSH or CONFIG_WCE the transport uses write-through semantics. No discard, write-zeroes or resize support. See [transport](virtio-transport.md) and [tests](storage-testing.md).
