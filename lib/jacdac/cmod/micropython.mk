# _jacdac_bridge: C module of the Jacdac exchange buffer, listed by
# lib/jacdac/manifest.py (c_module("cmod")) for the STeaMi firmware.

JACDAC_BRIDGE_DIR := $(USERMOD_DIR)

# Scanned for QSTRs: the bindings only.
SRC_USERMOD_C += $(JACDAC_BRIDGE_DIR)/jacdac_bridge_mod.c
SRC_USERMOD_LIB_C += $(JACDAC_BRIDGE_DIR)/jacdac_bridge.c
