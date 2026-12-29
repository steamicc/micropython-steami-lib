from micropython import const

# Sample rate: the only one supported (PDM clock 1.28 MHz, decimation 80).
SAMPLE_RATE = const(16000)
SAMPLES_PER_MS = const(16)

# Microphone slot of the SAI frame: 0, 1, or found by begin().
SLOT_AUTO = const(0xFF)
