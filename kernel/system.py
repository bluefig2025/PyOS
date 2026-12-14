import pyhal
import gc


def version():
    return pyhal.VERSION


def uptime():
    return pyhal.ticks_ms() // 1000


def memory_report():
    total, available, allocated, heap = pyhal.memory()
    return ("PhysicalTotal: %d bytes\nPhysicalAvailable: %d bytes\n"
            "PhysicalAllocated: %d bytes\nRuntimeHeap: %d bytes\n"
            "GCAllocated: %d bytes\nGCFree: %d bytes\n" %
            (total, available, allocated, heap, gc.mem_alloc(), gc.mem_free()))
