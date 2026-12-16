include ../../micropython/py/mkenv.mk
.DEFAULT_GOAL := all
ROOT := $(abspath ../../..)
QSTR_DEFS = qstrdefsport.h
FROZEN_MANIFEST = manifest.py
MPY_LIB_DIR = $(TOP)
MPY_TOOL_FLAGS = -mlongint-impl=mpz -mmpz-dig-size=32
MICROPY_ROM_TEXT_COMPRESSION = 1
include $(TOP)/py/py.mk
INC += -I. -I$(TOP) -I$(BUILD) -I$(ROOT)/hal/include -I$(ROOT)/build
CFLAGS += $(INC) -std=gnu99 -Os -g -ffreestanding -fno-builtin -fno-stack-protector -fno-pie -mno-red-zone -fno-omit-frame-pointer -fno-optimize-sibling-calls -mgeneral-regs-only -fno-asynchronous-unwind-tables -fdata-sections -ffunction-sections -Wall -Wno-misleading-indentation
ifeq ($(BUILD_TYPE),debug)
CFLAGS += -O0
endif
ifeq ($(BUILD_TYPE),release)
CFLAGS += -O2 -DNDEBUG
endif
SRC_C = main.c module.c shared/libc/string0.c shared/libc/printf.c shared/runtime/gchelper_generic.c
SRC_QSTR += module.c main.c
OBJ += $(PY_CORE_O) $(addprefix $(BUILD)/,$(SRC_C:.c=.o)) $(BUILD)/frozen_content.o
$(OBJ) $(BUILD)/panic.o $(BUILD)/hal.o $(BUILD)/physical.o $(BUILD)/entry.o $(BUILD)/process.o: $(ROOT)/build/compiler.flags
all: $(BUILD)/kernel.elf
$(BUILD)/panic.o: $(ROOT)/hal/x86_64/platform/panic.c
	$(CC) $(CFLAGS) -MMD -MP -MF $@.d -c $< -o $@
$(BUILD)/hal.o: $(ROOT)/hal/x86_64/platform/hal.c $(ROOT)/hal/include/hal.h
	$(CC) $(CFLAGS) -MMD -MP -MF $@.d -c $< -o $@
$(BUILD)/entry.o: $(ROOT)/hal/x86_64/interrupts/entry.S
	$(CC) $(CFLAGS) -MMD -MP -MF $@.d -c $< -o $@
$(BUILD)/physical.o: $(ROOT)/hal/x86_64/memory/physical.c $(ROOT)/hal/include/memory.h
	$(CC) $(CFLAGS) -MMD -MP -MF $@.d -c $< -o $@
$(BUILD)/process.o: $(ROOT)/hal/x86_64/process.c $(ROOT)/hal/include/process.h
	$(CC) $(CFLAGS) -MMD -MP -MF $@.d -c $< -o $@
$(BUILD)/user.o: ../process/build/user.bin
	mkdir -p $(BUILD)
	cd ../process/build && objcopy -I binary -O elf64-x86-64 -B i386:x86-64 --rename-section .data=.rodata,alloc,load,readonly,data,contents user.bin $(abspath $@)
$(BUILD)/kernel.elf: $(BUILD)/panic.o $(BUILD)/process.o $(BUILD)/user.o $(OBJ) $(BUILD)/hal.o $(BUILD)/entry.o $(BUILD)/physical.o $(ROOT)/hal/x86_64/kernel.ld $(ROOT)/tools/panic_symbols.py
	$(CC) -nostdlib -no-pie -Wl,-z,noexecstack,-T,$(ROOT)/hal/x86_64/kernel.ld,--gc-sections,--build-id=none,-Map,$(BUILD)/kernel.map -o $@.linked $(filter %.o,$^) -lgcc
	python3 $(ROOT)/tools/panic_symbols.py $@.linked $(BUILD)/panic-symbols.bin
	objcopy --update-section .panic_symbols=$(BUILD)/panic-symbols.bin $@.linked $@
	$(SIZE) $@
include $(TOP)/py/mkrules.mk
-include $(BUILD)/panic.o.d $(BUILD)/process.o.d $(BUILD)/hal.o.d $(BUILD)/entry.o.d $(BUILD)/physical.o.d
