#!/bin/bash
set -eu
echo 'Installing Debian/Ubuntu build and VM packages; normal builds need no root.'
sudo apt-get update
sudo apt-get install -y curl ca-certificates xz-utils build-essential clang nasm binutils python3 git gnu-efi qemu-system-x86 ovmf xorriso dosfstools mtools gdisk gdb
if [[ $APPS == 1 ]]; then sudo apt-get install -y libpython3.13 python3-pyside6.qtwidgets qt6-qpa-plugins python3-pip-whl fonts-dejavu-core; fi
