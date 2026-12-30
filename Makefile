SHELL := /bin/bash
.DEFAULT_GOAL := iso
VERSION := $(shell cat VERSION)
BUILD_TYPE ?= development
PROFILE ?= $(if $(filter 0,$(APPS)),minimal,full)
BUILD_DIR ?= build
DIST_DIR ?= dist
CACHE_DIR ?= $(HOME)/.cache/pyos
JOBS ?= $(patsubst -j%,%,$(firstword $(filter -j%,$(MAKEFLAGS))))
export PROFILE BUILD_TYPE BUILD_DIR DIST_DIR CACHE_DIR JOBS LOW_MEMORY DEBUG_LOGGING OFFLINE BUILD_ID
export PYTHONDONTWRITEBYTECODE=1
APPS := $(if $(filter minimal,$(PROFILE)),0,1)
export APPS
stages := check-deps configure toolchain kernel bootloader runtime userspace applications iso checksum clean distclean cache-clean
.PHONY: $(stages) help deps build image run run-serial debug test test-boot test-hardware audit
help:
	@echo "make [PROFILE=minimal|core|desktop|full] [JOBS=N] [OFFLINE=1]"
	@echo "deps $(stages) run debug test test-boot test-hardware test-browser installed"
deps:
	bash scripts/deps.sh
$(stages):
	@python3 tools/build.py $@
build: kernel bootloader
image: iso
run: image
	python3 tools/run.py
run-serial: image
	python3 tools/run.py --serial
debug: image
	python3 tools/run.py --serial --debug
test:
	python3 -m unittest discover -s tests/unit -v
	@set -e; tmp=$$(mktemp -d); trap 'rm -f "$$tmp/native"; rmdir "$$tmp"' EXIT; \
	$(CC) -std=c11 -Wall -Wextra -Ihal/include tests/native.c hal/x86_64/memory/physical.c -o "$$tmp/native"; "$$tmp/native"
.PHONY: bench test-webengine
bench: iso
	python3 tests/desktop/bench.py
test-webengine: iso
	python3 tests/desktop/webengine.py
test-boot: iso
	python3 tests/boot/smoke_iso.py
test-hardware: iso
	python3 tests/boot/hardware.py
	python3 tests/storage/nvme.py
	python3 tests/storage/sdcard.py
audit:
	python3 tools/audit.py
.PHONY: desktop run-desktop test-graphics test-input test-desktop test-desktop-boot screenshots release test-stress
desktop: image
run-desktop: run
test-graphics:
	python3 -m unittest discover -s tests/desktop -p test_graphics.py -v
test-input:
	python3 -m unittest discover -s tests/desktop -p test_input.py -v
test-desktop-boot: image
ifeq ($(APPS),1)
	python3 tests/desktop/live_iso.py
	python3 tests/desktop/xmain.py --modes
	python3 tests/desktop/resolution.py
	python3 tests/desktop/modes.py
endif
	PYOS_CLASSIC=1 python3 tests/desktop/modes.py
test-desktop screenshots: image
ifeq ($(APPS),1)
	python3 tests/desktop/xmain.py
	python3 tests/desktop/qt_desktop.py
endif
	PYOS_CLASSIC=1 python3 tests/desktop/interactive.py --screenshots
	PYOS_CLASSIC=1 python3 tests/desktop/workspaces.py --screenshots
.PHONY: test-apps test-browser test-processes
test-browser: image
	python3 tests/desktop/test_browser.py
	python3 tests/desktop/browser.py
	python3 tests/desktop/webengine.py
test-apps: image
	python3 tests/desktop/apps.py
	python3 tests/desktop/xmain.py
	python3 tests/desktop/qt_desktop.py
.PHONY: test-unix test-ipv6-live
test-unix: image
	python3 tests/desktop/permissions.py
	python3 tests/desktop/unix_runtime.py
test-ipv6-live: image
	python3 tests/desktop/external_ipv6.py
test-processes: image
	PYOS_CLASSIC=1 python3 tests/desktop/processes.py --screenshots
	PYOS_CLASSIC=1 python3 tests/desktop/processes.py --tcg
	PYOS_CLASSIC=1 python3 tests/desktop/multicore.py
test-stress: image
	PYOS_CLASSIC=1 python3 tests/desktop/stress.py
release: export BUILD_TYPE := release
release: iso
.PHONY: test-storage test-storage-guest test-persistence data-disk
test-storage:
	python3 -m unittest discover -s tests/storage -p test_storage.py -v
test-storage-guest: image
	python3 tests/storage/guest_storage.py
test-persistence: image
	PYOS_CLASSIC=1 python3 tests/storage/persistence.py
data-disk:
	python3 tools/data_disk.py

.PHONY: test-system-tools kernel installed rootfs repository test-ext2 test-pyinit test-journal test-services test-packages test-utils test-installer test-login
installed rootfs: image
	python3 tools/installed_image.py
repository:
	python3 tools/repository.py
test-ext2:
	python3 tests/storage/ext2_check.py
	python3 tests/storage/system_checks.py
test-pyinit test-journal test-services test-packages test-utils: image
	python3 tests/desktop/init_guest.py
	python3 tests/storage/units.py
test-installer: image
	python3 tests/storage/installation.py
test-login: image
	python3 tests/desktop/signin.py
test-system-tools: image
	python3 tests/desktop/system_tools.py
