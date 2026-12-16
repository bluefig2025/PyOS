"""Filesystem subset implemented by the PyOS user process interface."""

from uapi import getcwd, chdir, listdir, stat, mkdir, remove, rmdir, rename, fd
from process import getpid

open = fd.open
read = fd.read
write = fd.write
dup = fd.dup
close = fd.close
lseek = fd.lseek
