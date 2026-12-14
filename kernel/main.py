from kernel.boot import initialize
from userspace.pyinit import start

context = initialize()
start(context)
