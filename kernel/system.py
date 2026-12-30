import pyhal


def version():
    return pyhal.VERSION


def uptime():
    return pyhal.ticks_ms() // 1000


def memory_report():
    total, available, allocated, heap = pyhal.memory()
    return (f"MemTotal: {total // 1024} kB\nMemFree: {available // 1024} kB\n"
            f"MemAvailable: {available // 1024} kB\n"
            "PhysicalTotal: %d bytes\nPhysicalAvailable: %d bytes\n"
            "PhysicalAllocated: %d bytes\nRuntimeHeap: %d bytes\n"
            "GCAllocated: %d bytes\nGCFree: %d bytes\n" %
            (total, available, allocated, heap, pyhal.heap_usage(), heap - pyhal.heap_usage()))
