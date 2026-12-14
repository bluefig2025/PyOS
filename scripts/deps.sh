#!/bin/bash
set -eu
echo 'Installing Debian/Ubuntu build and VM packages; normal builds need no root.'
sudo apt-get update
sudo apt-get install -y build-essential clang nasm binutils python3 git gnu-efi qemu-system-x86 ovmf xorriso dosfstools mtools gdisk gdb
