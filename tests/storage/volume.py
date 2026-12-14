"""Host-only raw disk adapter for isolated FAT and partition tests."""

from kernel.block import Disk


class Raw:
    name = "fixture"

    def __init__(self, path):
        self.file = path.open("r+b")
        self.disk = Disk(self, path.stat().st_size // 512, 512)
        self.fail = None

    def request(self, op, lba, n, data):
        self.file.seek(lba * 512)
        if op == 0:
            return self.file.read(n * 512)
        if op == 1:
            if self.fail == lba:
                self.fail = None
                raise OSError("injected I/O failure")
            self.file.write(data)
        else:
            self.file.flush()
