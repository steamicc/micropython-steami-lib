# _im34dt05: C module of the IMP34DT05 microphone, listed by
# lib/im34dt05/manifest.py (c_module("cmod")) for the STeaMi firmware.
#
# py/py.mk only strips the $(USERMOD_DIR)/ prefix and builds the objects
# in $(BUILD)/<module directory name>/, here $(BUILD)/cmod/: the sources
# are listed with their directory.

IM34DT05_DIR := $(USERMOD_DIR)

# Scanned for QSTRs: the bindings only.
SRC_USERMOD_C += $(IM34DT05_DIR)/im34dt05_mod.c
SRC_USERMOD_LIB_C += $(IM34DT05_DIR)/im34dt05_sai.c $(IM34DT05_DIR)/im34dt05_isr.c \
    $(IM34DT05_DIR)/im34dt05_filter.c $(IM34DT05_DIR)/im34dt05_level.c \
    $(IM34DT05_DIR)/im34dt05_fft.c

# The objects holding interrupt-path code run from RAM: gcc must not turn
# their loops into calls to memcpy or memset, which stay in flash. A
# target-specific variable keeps the flag off the rest of the firmware
# (CFLAGS_USERMOD would add it to the CFLAGS of every file).
$(BUILD)/cmod/im34dt05_isr.o $(BUILD)/cmod/im34dt05_filter.o $(BUILD)/cmod/im34dt05_level.o \
$(BUILD)/cmod/im34dt05_sai.o: CFLAGS += -fno-tree-loop-distribute-patterns

# make micropython-firmware IM34DT05_DIAG=1: the diagnostic firmware
# (dominant(), stats(), reset_stats() and the DWT cycle counter).
ifeq ($(IM34DT05_DIAG),1)
CFLAGS_USERMOD += -DIM34DT05_DIAG
endif
