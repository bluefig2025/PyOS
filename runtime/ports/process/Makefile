include ../../micropython/py/mkenv.mk
.DEFAULT_GOAL := all
ROOT := $(abspath ../../..)
QSTR_DEFS = ../pyos/qstrdefsport.h
FROZEN_MANIFEST = manifest.py
MPY_LIB_DIR = $(TOP)
MPY_TOOL_FLAGS = -mlongint-impl=mpz -mmpz-dig-size=32
MICROPY_ROM_TEXT_COMPRESSION = 0
include $(TOP)/py/py.mk
INC += -I. -I../pyos -I$(TOP) -I$(BUILD) -I$(ROOT)/hal/include -I$(ROOT)/build
CFLAGS += $(INC) -std=gnu99 -Os -g -ffreestanding -fno-builtin -fno-stack-protector -fno-pie -mcmodel=large -mno-red-zone -mgeneral-regs-only -fno-asynchronous-unwind-tables -fdata-sections -ffunction-sections -Wall
SRC_C = main.c shared/libc/string0.c shared/libc/printf.c shared/runtime/gchelper_generic.c
SRC_QSTR += main.c
OBJ += $(BUILD)/frozen_content.o $(PY_CORE_O) $(addprefix $(BUILD)/,$(SRC_C:.c=.o))
all: $(BUILD)/user.bin
$(BUILD)/user.elf: $(OBJ) user.ld
	$(CC) -nostdlib -no-pie -Wl,-T,user.ld,-Map=build/user.map,--gc-sections,--build-id=none -o $@ $(OBJ) -lgcc
	$(SIZE) $@
$(BUILD)/user.bin: $(BUILD)/user.elf
	objcopy -O binary $< $@
include $(TOP)/py/mkrules.mk
