"""Descriptors for the primary shell. Execution globals supply the local table as fd."""

from kernel.main import context

open = context.fd.open
close = context.fd.close
dup = context.fd.dup
read = context.fd.read
write = context.fd.write
lseek = context.fd.lseek
ioctl = context.fd.ioctl
