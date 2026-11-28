from micropython import const

# Sample rate: the only one supported (PDM clock 1.28 MHz, decimation 80).
SAMPLE_RATE = const(16000)
SAMPLES_PER_MS = const(16)

# Microphone slot of the SAI frame: 0, 1, or found by begin().
SLOT_AUTO = const(0xFF)

# Volume (digital gain 2 * v of the FIR stage).
VOLUME_MAX = const(6)

# Level window, in ms.
LEVEL_WINDOW_MIN_MS = const(1)
LEVEL_WINDOW_MAX_MS = const(4000)
LEVEL_WINDOW_DEFAULT_MS = const(100)

# dB conversions (spec section 10).
FULL_SCALE = const(32768)
LEVEL_FLOOR_DBFS = const(-120)
SENSITIVITY_DBFS = const(-26)  # datasheet: -26 dBFS at 94 dB SPL, 1 kHz
SENSITIVITY_REF_DB_SPL = const(94)
