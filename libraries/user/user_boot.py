"""Expose PyOS capabilities inside a fresh CPython interpreter."""
import builtins
import os
import io
import process
import sys
import uapi
from uapi import fd

argv = sys.argv
builtins.open = io.open = uapi.File
for name in ("getcwd","chdir","listdir","stat","mkdir","remove","rmdir","rename"):
    setattr(os, name, getattr(uapi, name))
for name in ("open","read","write","dup","close","lseek"):
    setattr(os, name, getattr(fd, name))
os.getpid = process.getpid

if not process.service():
    import pyos_import
    pyos_import.install(argv[0])
