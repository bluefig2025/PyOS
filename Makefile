SHELL := /bin/bash
VERSION := $(shell cat VERSION)
CC ?= gcc
BUILD_TYPE ?= development
DEBUG_LOGGING ?= 1
APPS ?= 1
export APPS NETWORK
JOBS ?= $(shell nproc)
PYOS_TOOLCHAIN ?= $(HOME)/.cache/pyos/3.13.5-musl-1.2.5
export PYOS_TOOLCHAIN JOBS BUILD_TYPE
export QEMU OVMF_CODE OVMF_VARS MEMORY CPUS ACCEL
.PHONY: help deps configure build image iso run run-serial debug test test-boot clean distclean audit
help:
	@echo 'PyOS: deps configure build image iso run run-serial debug test test-boot audit clean distclean desktop run-desktop test-graphics test-input test-desktop test-desktop-boot test-stress screenshots test-storage test-storage-guest test-persistence test-processes test-apps data-disk release'
	@echo 'Options: APPS NETWORK CC BUILD_TYPE QEMU OVMF_CODE OVMF_VARS MEMORY CPUS ACCEL (auto/kvm/tcg)'
deps:
	bash scripts/deps.sh
configure:
	bash runtime/cpython/build.sh
	bash runtime/cpython/libc.sh
	python3 tools/configure.py --build-type $(BUILD_TYPE) --debug-logging $(DEBUG_LOGGING)
build: configure
	bash runtime/cpython/link.sh
	mkdir -p build dist
	$(CC) -I/usr/include/efi -I/usr/include/efi/x86_64 -Ihal/include -fpic -fshort-wchar -mno-red-zone -fno-stack-protector -DEFI_FUNCTION_WRAPPER -g -c boot/uefi/main.c -o build/loader.o
	ld -nostdlib -znocombreloc -T /usr/lib/elf_x86_64_efi.lds -shared -Bsymbolic /usr/lib/crt0-efi-x86_64.o build/loader.o -L/usr/lib -lefi -lgnuefi -o build/loader.so
	objcopy -j .text -j .rodata -j .sdata -j .data -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc --target=efi-app-x86_64 build/loader.so build/BOOTX64.EFI
	objcopy --strip-debug build/cp/kernel.elf dist/PyOS-$(VERSION)-x86_64.elf
image: build
ifeq ($(APPS),1)
	bash runtime/apps/fetch.sh
	python3 runtime/apps/bundle.py
endif
	python3 tools/image.py
iso: image
run: image
	python3 tools/run.py
run-serial: image
	python3 tools/run.py --serial
debug: image
	python3 tools/run.py --serial --debug
test:
	python3 -m unittest discover -s tests/unit -v
	$(CC) -std=c11 -Wall -Wextra -Ihal/include tests/native.c hal/x86_64/memory/physical.c -o /tmp/pyos-native-test
	/tmp/pyos-native-test
test-boot: image
	python3 tests/boot/test_boot.py
audit:
	python3 tools/audit.py
clean:
	rm -rf build
distclean: clean
	rm -rf dist

.PHONY: desktop run-desktop test-graphics test-input test-desktop test-desktop-boot screenshots release test-stress
desktop: image
run-desktop: run
test-graphics:
	python3 -m unittest discover -s tests/desktop -p test_graphics.py -v
test-input:
	python3 -m unittest discover -s tests/desktop -p test_input.py -v
test-desktop-boot: image
	python3 tests/desktop/modes.py
test-desktop screenshots: image
	python3 tests/desktop/interactive.py --screenshots
	python3 tests/desktop/workspaces.py --screenshots
.PHONY: test-apps test-processes
test-apps: image
	python3 tests/desktop/apps.py
test-processes: image
	python3 tests/desktop/processes.py --screenshots
	python3 tests/desktop/processes.py --tcg
	python3 tests/desktop/multicore.py
test-stress: image
	python3 tests/desktop/stress.py
release: image
	python3 tools/report.py
	python3 tools/package_windows.py
.PHONY: test-storage test-storage-guest test-persistence data-disk
test-storage:
	python3 -m unittest discover -s tests/storage -p test_storage.py -v
test-storage-guest: image
	python3 tests/storage/guest_storage.py
test-persistence: image
	python3 tests/storage/persistence.py
data-disk:
	python3 tools/data_disk.py
