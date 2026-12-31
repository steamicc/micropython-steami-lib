# The type names that the annotations of lib/ use, declared in this one place.
#
# Nothing here goes on the board: MicroPython drops the annotations when it
# compiles a file, so lib/ imports nothing and writes these names in quotes
# (`color: "LedColor"`). Pyright and Pylance read this file by its name, ruff
# gets the names from `builtins` in pyproject.toml, and scripts/extract_api.py
# publishes them in the API file.
#
# A closed list of values is a Literal. When a program writes these values with
# names, Annotated gives the names, as "module.NAME" or "module.Class.NAME"; a
# name that does not exist fails tests/test_types_mock.py.

from array import array as array
from collections.abc import Callable, Iterator
from typing import Annotated, Any, Literal, Protocol, TypeAlias

# Classes of MicroPython and of lib/, under their own names.
from apds9960 import uAPDS9960 as uAPDS9960
from bme280 import BME280 as BME280
from bq27441 import BQ27441 as BQ27441
from daplink_bridge import DaplinkBridge as DaplinkBridge
from daplink_flash import DaplinkFlash as DaplinkFlash
from framebuf import FrameBuffer as FrameBuffer
from gc9a01 import GC9A01 as GC9A01
from im34dt05 import IMP34DT05 as IMP34DT05
from ism330dl import ISM330DL as ISM330DL
from jacdac import Module as Module
from jacdac_keycapbutton import KeycapButton as KeycapButton
from jacdac_rotarybutton import RotaryButton as RotaryButton
from lis2mdl import LIS2MDL as LIS2MDL
from machine import ADC as ADC
from machine import I2C as I2C
from machine import SPI as SPI
from machine import UART as UART
from machine import Pin as Pin
from machine import Signal as Signal
from mcp23009e import MCP23009E as MCP23009E
from mcp23009e import MCP23009ActiveLowPin as MCP23009ActiveLowPin
from mcp23009e import MCP23009Pin as MCP23009Pin
from ssd1327 import SSD1327 as SSD1327
from steami_config import SteamiConfig as SteamiConfig
from steami_screen import GC9A01Display as GC9A01Display
from steami_screen import Screen as Screen
from steami_screen import SSD1327Display as SSD1327Display
from vl53l1x import VL53L1X as VL53L1X
from wsen_hids import WSEN_HIDS as WSEN_HIDS
from wsen_pads import WSEN_PADS as WSEN_PADS

# --- machine, for the table of scripts/micropython_api.py ---
# The older names of the same values (OUT_PP, PULL_NONE: None...) are left out.
PinMode: TypeAlias = Annotated[
    int,
    "machine.Pin.OUT",
    "machine.Pin.IN",
    "machine.Pin.OPEN_DRAIN",
    "machine.Pin.ANALOG",
    "machine.Pin.ALT",
    "machine.Pin.ALT_OPEN_DRAIN",
]
PinPull: TypeAlias = Annotated[int, "machine.Pin.PULL_UP", "machine.Pin.PULL_DOWN"]
# The int is the two edges: IRQ_FALLING | IRQ_RISING.
PinTrigger: TypeAlias = Annotated[int, "machine.Pin.IRQ_FALLING", "machine.Pin.IRQ_RISING"]
# The int is the number of another channel.
AdcChannel: TypeAlias = Annotated[
    int, "machine.ADC.CORE_TEMP", "machine.ADC.CORE_VREF", "machine.ADC.VREF"
]
TimerMode: TypeAlias = Annotated[int, "machine.Timer.PERIODIC", "machine.Timer.ONE_SHOT"]
SpiFirstBit: TypeAlias = Annotated[int, "machine.SPI.MSB", "machine.SPI.LSB"]
SoftSpiFirstBit: TypeAlias = Annotated[int, "machine.SoftSPI.MSB", "machine.SoftSPI.LSB"]
# The int is 0, none, or the two: RTS | CTS.
UartFlow: TypeAlias = Annotated[int, "machine.UART.RTS", "machine.UART.CTS"]
UartTrigger: TypeAlias = Annotated[int, "machine.UART.IRQ_RX", "machine.UART.IRQ_RXIDLE"]
ResetCause: TypeAlias = Annotated[
    int,
    "machine.PWRON_RESET",
    "machine.HARD_RESET",
    "machine.WDT_RESET",
    "machine.DEEPSLEEP_RESET",
    "machine.SOFT_RESET",
]

# --- steami ---
LedColor: TypeAlias = Annotated[
    Literal["RED", "GREEN", "BLUE"], "steami.Led.RED", "steami.Led.GREEN", "steami.Led.BLUE"
]

# The fields of steami.Vector, a namedtuple: lib/ cannot write their types.
class VectorFields:
    x: float
    y: float
    z: float

ReleaseName: TypeAlias = Annotated[
    Literal["V1a", "V1b", "V1c", "V1a/V1b", ""],
    "steami.Release.V1A",
    "steami.Release.V1B",
    "steami.Release.V1C",
    "steami.Release.V1AB",
    "steami.Release.UNKNOWN",
]
# The releases that Steami.begin() can force.
ForcedRelease: TypeAlias = Annotated[
    Literal["V1a", "V1b", "V1c"],
    "steami.Release.V1A",
    "steami.Release.V1B",
    "steami.Release.V1C",
]
ChipName: TypeAlias = Annotated[
    Literal[
        "BME280",
        "WSEN-HIDS",
        "WSEN-PADS",
        "APDS-9960",
        "VL53L1X",
        "ISM330DL",
        "LIS2MDL",
        "BQ27441",
        "MCP23009E",
        "SSD1327",
        "GC9A01",
        "IMP34DT05",
        "DAPLink",
    ],
    "steami.Chip.BME280",
    "steami.Chip.WSEN_HIDS",
    "steami.Chip.WSEN_PADS",
    "steami.Chip.APDS9960",
    "steami.Chip.VL53L1X",
    "steami.Chip.ISM330DL",
    "steami.Chip.LIS2MDL",
    "steami.Chip.BQ27441",
    "steami.Chip.MCP23009E",
    "steami.Chip.SSD1327",
    "steami.Chip.GC9A01",
    "steami.Chip.IMP34DT05",
    "steami.Chip.DAPLINK",
]
# What chip() gives: the chip of Radio has no constant, "" is no chip.
ChipInUse: TypeAlias = (
    Annotated[
        Literal[
            "BME280",
            "WSEN-HIDS",
            "WSEN-PADS",
            "APDS-9960",
            "VL53L1X",
            "ISM330DL",
            "LIS2MDL",
            "BQ27441",
            "MCP23009E",
            "SSD1327",
            "GC9A01",
            "IMP34DT05",
            "DAPLink",
        ],
        "steami.Chip.BME280",
        "steami.Chip.WSEN_HIDS",
        "steami.Chip.WSEN_PADS",
        "steami.Chip.APDS9960",
        "steami.Chip.VL53L1X",
        "steami.Chip.ISM330DL",
        "steami.Chip.LIS2MDL",
        "steami.Chip.BQ27441",
        "steami.Chip.MCP23009E",
        "steami.Chip.SSD1327",
        "steami.Chip.GC9A01",
        "steami.Chip.IMP34DT05",
        "steami.Chip.DAPLINK",
    ]
    | Literal["STM32WB55", ""]
)
FunctionName: TypeAlias = Annotated[
    Literal[
        "temperature",
        "humidity",
        "pressure",
        "distance",
        "accelerometer",
        "gyroscope",
        "magnetometer",
        "compass",
        "light",
        "proximity",
        "color",
        "gesture",
        "battery",
        "buttons",
        "pads",
        "usb_file",
        "screen",
        "microphone",
    ],
    "steami.Function.TEMPERATURE",
    "steami.Function.HUMIDITY",
    "steami.Function.PRESSURE",
    "steami.Function.DISTANCE",
    "steami.Function.ACCELEROMETER",
    "steami.Function.GYROSCOPE",
    "steami.Function.MAGNETOMETER",
    "steami.Function.COMPASS",
    "steami.Function.LIGHT",
    "steami.Function.PROXIMITY",
    "steami.Function.COLOR",
    "steami.Function.GESTURE",
    "steami.Function.BATTERY",
    "steami.Function.BUTTONS",
    "steami.Function.PADS",
    "steami.Function.USB_FILE",
    "steami.Function.SCREEN",
    "steami.Function.MICROPHONE",
]
StatusName: TypeAlias = Annotated[
    Literal[
        "ok", "not started", "not responding", "not on this board", "unknown board", "no memory"
    ],
    "steami.Status.OK",
    "steami.Status.NOT_STARTED",
    "steami.Status.NOT_RESPONDING",
    "steami.Status.NOT_ON_THIS_BOARD",
    "steami.Status.UNKNOWN_BOARD",
    "steami.Status.NO_MEMORY",
]
OriginName: TypeAlias = Annotated[
    Literal["forced", "config", "probe", "none"],
    "steami.Origin.FORCED",
    "steami.Origin.CONFIG",
    "steami.Origin.PROBE",
    "steami.Origin.NONE",
]
ButtonName: TypeAlias = Literal["A", "B", "MENU", "UP", "DOWN", "LEFT", "RIGHT"]
PadNumber: TypeAlias = Annotated[
    Literal[2, 3, 0, 1],
    "steami.PAD_P24",
    "steami.PAD_P25",
    "steami.PAD_P28",
    "steami.PAD_P29",
]
GestureName: TypeAlias = Annotated[
    Literal["LEFT", "RIGHT", "UP", "DOWN", "NEAR", "FAR", "NONE"],
    "steami.Gesture.LEFT",
    "steami.Gesture.RIGHT",
    "steami.Gesture.UP",
    "steami.Gesture.DOWN",
    "steami.Gesture.NEAR",
    "steami.Gesture.FAR",
    "steami.Gesture.NONE",
]
# "" when the compass, or the accelerometer, is unavailable.
CompassDirection: TypeAlias = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW", ""]
BoardOrientation: TypeAlias = Literal[
    "SCREEN_DOWN",
    "SCREEN_UP",
    "TOP_EDGE_DOWN",
    "BOTTOM_EDGE_DOWN",
    "RIGHT_EDGE_DOWN",
    "LEFT_EDGE_DOWN",
    "MOVING",
    "",
]
# Bytes of an int value in Radio.advertise().
RadioValueSize: TypeAlias = Literal[1, 2]
RadioMessageKind: TypeAlias = Annotated[
    Literal[0, 1, 2, 3],
    "steami.radio_msg.KIND_STRING",
    "steami.radio_msg.KIND_INT",
    "steami.radio_msg.KIND_FLOAT",
    "steami.radio_msg.KIND_TEXT",
]
LogCallback: TypeAlias = Callable[[str], object]
# A drawing call of the display that stands for a missing screen.
DisplayCall: TypeAlias = Callable[..., None]
# What a lazy __getattr__ gives: it depends on the name.
LazyName: TypeAlias = Any

# --- steami_screen, gc9a01, ssd1327, steami_config, daplink_bridge, daplink_flash ---
# A colour is (red, green, blue), each 0-255, or a legacy int: a grey level 0-15.
ScreenColor: TypeAlias = Annotated[
    tuple[int, int, int] | int,
    "steami_screen.RED",
    "steami_screen.GREEN",
    "steami_screen.BLUE",
    "steami_screen.YELLOW",
    "steami_screen.WHITE",
    "steami_screen.LIGHT",
    "steami_screen.GRAY",
    "steami_screen.DARK",
    "steami_screen.BLACK",
]
# A place on the round screen, or the (x, y) of the top left corner in pixels.
Position: TypeAlias = (
    Literal["CENTER", "N", "S", "E", "W", "NE", "NW", "SE", "SW"] | tuple[int, int]
)
# The places alone: Screen.value() takes no (x, y).
CardinalPosition: TypeAlias = Literal["CENTER", "N", "S", "E", "W", "NE", "NW", "SE", "SW"]
# A key of steami_screen.FACES, or a drawing: 8 rows of 8 pixels, the left one in bit 7.
Face: TypeAlias = (
    Literal[
        "happy",
        "sad",
        "surprised",
        "sleeping",
        "angry",
        "love",
        "skull",
        "neutral",
        "wink",
        "joy",
        "silly",
        "confused",
        "cool",
        "yes",
        "no",
        "heart",
    ]
    | tuple[int, int, int, int, int, int, int, int]
    | list[int]
    | bytes
    | bytearray
)

# What Screen needs of a display: SSD1327Display, GC9A01Display, or a class of the
# program. Screen also uses these when the display has them: width, height, is_color,
# rect, fill_rect, native_fill, show_rows, draw_scaled_text, draw_small_text,
# draw_medium_text, draw_arc, draw_glyphs.
class ScreenBackend(Protocol):
    def fill(self, color: ScreenColor, /) -> object: ...
    def pixel(self, x: int, y: int, color: ScreenColor, /) -> object: ...
    def line(self, x1: int, y1: int, x2: int, y2: int, color: ScreenColor, /) -> object: ...
    def text(self, string: str, x: int, y: int, color: ScreenColor, /) -> object: ...
    def show(self) -> object: ...

# fill_rect(x, y, w, h, color): the colour is a ScreenColor, or the driver's own value
# for the fill_rect of a raw driver.
FillRect: TypeAlias = Callable[..., object]
# A font of steami_screen.spleen: width, height, ascent, characters (None: all), data.
FontFace: TypeAlias = tuple[int, int, int, str | None, bytes]
# The source of GC9A01.blit(): a FrameBuffer, or its (buffer, width, height, format[, stride]).
BlitSource: TypeAlias = (
    FrameBuffer
    | tuple[bytes | bytearray | memoryview, int, int, int]
    | tuple[bytes | bytearray | memoryview, int, int, int, int]
)
SteamiConfigSensor: TypeAlias = Literal[
    "lis2mdl", "ism330dl", "bme280", "wsen_hids", "wsen_pads", "hts221"
]
SteamiConfigSaveReason: TypeAlias = Annotated[
    Literal["no_config_zone", "too_large", "invalid_value", "erase_failed", "write_failed"],
    "steami_config.SteamiConfigSaveError.NO_CONFIG_ZONE",
    "steami_config.SteamiConfigSaveError.TOO_LARGE",
    "steami_config.SteamiConfigSaveError.INVALID_VALUE",
    "steami_config.SteamiConfigSaveError.ERASE_FAILED",
    "steami_config.SteamiConfigSaveError.WRITE_FAILED",
]
MagnetometerAxis: TypeAlias = Literal["X", "Y", "Z"]

# --- apds9960, bme280, bq27441, im34dt05, scd4x, vl53l1x, wsen-hids, wsen-pads ---
Apds9960Mode: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6, 7],
    "apds9960.const.APDS9960_MODE_POWER",
    "apds9960.const.APDS9960_MODE_AMBIENT_LIGHT",
    "apds9960.const.APDS9960_MODE_PROXIMITY",
    "apds9960.const.APDS9960_MODE_WAIT",
    "apds9960.const.APDS9960_MODE_AMBIENT_LIGHT_INT",
    "apds9960.const.APDS9960_MODE_PROXIMITY_INT",
    "apds9960.const.APDS9960_MODE_GESTURE",
    "apds9960.const.APDS9960_MODE_ALL",
]
Apds9960LedDrive: TypeAlias = Annotated[
    Literal[0, 1, 2, 3],
    "apds9960.const.APDS9960_LED_DRIVE_100MA",
    "apds9960.const.APDS9960_LED_DRIVE_50MA",
    "apds9960.const.APDS9960_LED_DRIVE_25MA",
    "apds9960.const.APDS9960_LED_DRIVE_12_5MA",
]
Apds9960ProximityGain: TypeAlias = Annotated[
    Literal[0, 1, 2, 3],
    "apds9960.const.APDS9960_PGAIN_1X",
    "apds9960.const.APDS9960_PGAIN_2X",
    "apds9960.const.APDS9960_PGAIN_4X",
    "apds9960.const.APDS9960_PGAIN_8X",
]
Apds9960AmbientLightGain: TypeAlias = Annotated[
    Literal[0, 1, 2, 3],
    "apds9960.const.APDS9960_AGAIN_1X",
    "apds9960.const.APDS9960_AGAIN_4X",
    "apds9960.const.APDS9960_AGAIN_16X",
    "apds9960.const.APDS9960_AGAIN_64X",
]
Apds9960GestureGain: TypeAlias = Annotated[
    Literal[0, 1, 2, 3],
    "apds9960.const.APDS9960_GGAIN_1X",
    "apds9960.const.APDS9960_GGAIN_2X",
    "apds9960.const.APDS9960_GGAIN_4X",
    "apds9960.const.APDS9960_GGAIN_8X",
]
Apds9960LedBoost: TypeAlias = Annotated[
    Literal[0, 1, 2, 3],
    "apds9960.const.APDS9960_LED_BOOST_100",
    "apds9960.const.APDS9960_LED_BOOST_150",
    "apds9960.const.APDS9960_LED_BOOST_200",
    "apds9960.const.APDS9960_LED_BOOST_300",
]
Apds9960GestureWaitTime: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6, 7],
    "apds9960.const.APDS9960_GWTIME_0MS",
    "apds9960.const.APDS9960_GWTIME_2_8MS",
    "apds9960.const.APDS9960_GWTIME_5_6MS",
    "apds9960.const.APDS9960_GWTIME_8_4MS",
    "apds9960.const.APDS9960_GWTIME_14_0MS",
    "apds9960.const.APDS9960_GWTIME_22_4MS",
    "apds9960.const.APDS9960_GWTIME_30_8MS",
    "apds9960.const.APDS9960_GWTIME_39_2MS",
]
Apds9960Direction: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6],
    "apds9960.const.APDS9960_DIR_NONE",
    "apds9960.const.APDS9960_DIR_LEFT",
    "apds9960.const.APDS9960_DIR_RIGHT",
    "apds9960.const.APDS9960_DIR_UP",
    "apds9960.const.APDS9960_DIR_DOWN",
    "apds9960.const.APDS9960_DIR_NEAR",
    "apds9960.const.APDS9960_DIR_FAR",
]
Bme280Oversampling: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5],
    "bme280.const.OSRS_SKIP",
    "bme280.const.OSRS_X1",
    "bme280.const.OSRS_X2",
    "bme280.const.OSRS_X4",
    "bme280.const.OSRS_X8",
    "bme280.const.OSRS_X16",
]
Bme280Filter: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4],
    "bme280.const.FILTER_OFF",
    "bme280.const.FILTER_2",
    "bme280.const.FILTER_4",
    "bme280.const.FILTER_8",
    "bme280.const.FILTER_16",
]
Bme280Standby: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5],
    "bme280.const.STANDBY_0_5_MS",
    "bme280.const.STANDBY_62_5_MS",
    "bme280.const.STANDBY_125_MS",
    "bme280.const.STANDBY_250_MS",
    "bme280.const.STANDBY_500_MS",
    "bme280.const.STANDBY_1000_MS",
]
Bq27441CurrentType: TypeAlias = Annotated[
    Literal[0, 1, 2],
    "bq27441.device.CurrentMeasureType.AVG",
    "bq27441.device.CurrentMeasureType.STBY",
    "bq27441.device.CurrentMeasureType.MAX",
]
Bq27441CapacityType: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6, 7, 8],
    "bq27441.device.CapacityMeasureType.REMAIN",
    "bq27441.device.CapacityMeasureType.FULL",
    "bq27441.device.CapacityMeasureType.AVAIL",
    "bq27441.device.CapacityMeasureType.AVAIL_FULL",
    "bq27441.device.CapacityMeasureType.REMAIN_F",
    "bq27441.device.CapacityMeasureType.REMAIN_UF",
    "bq27441.device.CapacityMeasureType.FULL_F",
    "bq27441.device.CapacityMeasureType.FULL_UF",
    "bq27441.device.CapacityMeasureType.DESIGN",
]
Bq27441SocType: TypeAlias = Annotated[
    Literal[0, 1],
    "bq27441.device.SocMeasureType.FILTERED",
    "bq27441.device.SocMeasureType.UNFILTERED",
]
Bq27441SohType: TypeAlias = Annotated[
    Literal[0, 1],
    "bq27441.device.SohMeasureType.PERCENT",
    "bq27441.device.SohMeasureType.SOH_STAT",
]
Bq27441TemperatureType: TypeAlias = Annotated[
    Literal[0, 1],
    "bq27441.device.TempMeasureType.BATTERY",
    "bq27441.device.TempMeasureType.INTERNAL_TEMP",
]
Bq27441GpoutFunction: TypeAlias = Annotated[
    Literal[0, 1],
    "bq27441.device.GpoutFunctionType.SOC_INT",
    "bq27441.device.GpoutFunctionType.BAT_LOW",
]
# The slots 0 and 1 have no name.
Im34dt05Slot: TypeAlias = Literal[0, 1] | Annotated[Literal[0xFF], "im34dt05.SLOT_AUTO"]
# In seconds.
Scd4xPeriod: TypeAlias = Annotated[
    Literal[5, 30],
    "scd4x.const.PERIOD_5_S",
    "scd4x.const.PERIOD_30_S",
]
WsenHidsRate: TypeAlias = Annotated[
    Literal[1, 2, 3],
    "wsen_hids.WSEN_HIDS.ODR_1_HZ",
    "wsen_hids.WSEN_HIDS.ODR_7_HZ",
    "wsen_hids.WSEN_HIDS.ODR_12_5_HZ",
]
WsenHidsAverage: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6, 7],
    "wsen_hids.WSEN_HIDS.AVG_2",
    "wsen_hids.WSEN_HIDS.AVG_4",
    "wsen_hids.WSEN_HIDS.AVG_8",
    "wsen_hids.WSEN_HIDS.AVG_16",
    "wsen_hids.WSEN_HIDS.AVG_32",
    "wsen_hids.WSEN_HIDS.AVG_64",
    "wsen_hids.WSEN_HIDS.AVG_128",
    "wsen_hids.WSEN_HIDS.AVG_256",
]
WsenPadsRate: TypeAlias = Annotated[
    Literal[1, 2, 3, 4, 5, 6, 7],
    "wsen_pads.const.ODR_1_HZ",
    "wsen_pads.const.ODR_10_HZ",
    "wsen_pads.const.ODR_25_HZ",
    "wsen_pads.const.ODR_50_HZ",
    "wsen_pads.const.ODR_75_HZ",
    "wsen_pads.const.ODR_100_HZ",
    "wsen_pads.const.ODR_200_HZ",
]

# --- ism330dl, jacdac, lis2mdl, mcp23009e ---
Ism330dlAccelOdr: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6, 7, 8],
    "ism330dl.const.ACCEL_ODR_POWER_DOWN",
    "ism330dl.const.ACCEL_ODR_12_5HZ",
    "ism330dl.const.ACCEL_ODR_26HZ",
    "ism330dl.const.ACCEL_ODR_52HZ",
    "ism330dl.const.ACCEL_ODR_104HZ",
    "ism330dl.const.ACCEL_ODR_208HZ",
    "ism330dl.const.ACCEL_ODR_416HZ",
    "ism330dl.const.ACCEL_ODR_833HZ",
    "ism330dl.const.ACCEL_ODR_1660HZ",
]
Ism330dlAccelScale: TypeAlias = Annotated[
    Literal[2, 4, 8, 16],
    "ism330dl.const.ACCEL_FS_2G",
    "ism330dl.const.ACCEL_FS_4G",
    "ism330dl.const.ACCEL_FS_8G",
    "ism330dl.const.ACCEL_FS_16G",
]
Ism330dlGyroOdr: TypeAlias = Annotated[
    Literal[0, 1, 2, 3, 4, 5, 6, 7, 8],
    "ism330dl.const.GYRO_ODR_POWER_DOWN",
    "ism330dl.const.GYRO_ODR_12_5HZ",
    "ism330dl.const.GYRO_ODR_26HZ",
    "ism330dl.const.GYRO_ODR_52HZ",
    "ism330dl.const.GYRO_ODR_104HZ",
    "ism330dl.const.GYRO_ODR_208HZ",
    "ism330dl.const.GYRO_ODR_416HZ",
    "ism330dl.const.GYRO_ODR_833HZ",
    "ism330dl.const.GYRO_ODR_1660HZ",
]
Ism330dlGyroScale: TypeAlias = Annotated[
    Literal[125, 250, 500, 1000, 2000],
    "ism330dl.const.GYRO_FS_125DPS",
    "ism330dl.const.GYRO_FS_250DPS",
    "ism330dl.const.GYRO_FS_500DPS",
    "ism330dl.const.GYRO_FS_1000DPS",
    "ism330dl.const.GYRO_FS_2000DPS",
]
Ism330dlOrientation: TypeAlias = Literal[
    "SCREEN_DOWN",
    "SCREEN_UP",
    "TOP_EDGE_DOWN",
    "BOTTOM_EDGE_DOWN",
    "RIGHT_EDGE_DOWN",
    "LEFT_EDGE_DOWN",
    "MOVING",
]
Ism330dlMotion: TypeAlias = Literal[
    "TURNING_RIGHT",
    "TURNING_LEFT",
    "TILTING_LEFT",
    "TILTING_RIGHT",
    "TILTING_DOWN",
    "TILTING_UP",
    "STABLE",
]
# The code and the payload of an event.
JacdacEventCallback: TypeAlias = Callable[[int, bytes], object]
# One of the module classes (KeycapButton, Slider...), not an object of it.
JacdacModuleClass: TypeAlias = type[Module]
# Flags, device id, service index, command and payload of each packet of a frame.
JacdacPackets: TypeAlias = Iterator[tuple[int, bytes, int, int, bytes]]

# The way to the Jacdac line on one board: jacdac_port_stm32wb.Port.
class JacdacPort(Protocol):
    def start(self) -> None: ...
    # False: the line was not silent, nothing was sent. `force` sends without the look.
    def send(self, frame: bytes, background: bool = False, force: bool = False) -> bool | None: ...
    def poll(self, buf: bytearray) -> int: ...
    def busy(self) -> bool: ...
    def device_id(self) -> bytes: ...
    def background(self, callback: JacdacBackground, period_ms: int) -> bool: ...

# What a port calls every period.
JacdacBackground: TypeAlias = Callable[[], object]
Lis2mdlOdr: TypeAlias = Literal[10, 20, 50, 100]
Lis2mdlMode: TypeAlias = Literal["continuous", "single", "idle"]
# power_on() takes no "idle".
Lis2mdlPowerOnMode: TypeAlias = Literal["continuous", "single"]
Lis2mdlAxis: TypeAlias = Literal["X", "Y", "Z"]
Lis2mdlDirection: TypeAlias = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
# Gives (ax, ay, az) in g: ISM330DL.acceleration_g.
Lis2mdlReadAccel: TypeAlias = Callable[[], tuple[float, float, float]]
Mcp23009Direction: TypeAlias = Annotated[
    Literal[0, 1],
    "mcp23009e.const.MCP23009_DIR_OUTPUT",
    "mcp23009e.const.MCP23009_DIR_INPUT",
]
Mcp23009Pullup: TypeAlias = Annotated[
    Literal[0, 1],
    "mcp23009e.const.MCP23009_NO_PULLUP",
    "mcp23009e.const.MCP23009_PULLUP",
]
Mcp23009Polarity: TypeAlias = Annotated[
    Literal[0, 1],
    "mcp23009e.const.MCP23009_POL_SAME",
    "mcp23009e.const.MCP23009_POL_INVERTED",
]
Mcp23009Level: TypeAlias = Annotated[
    Literal[0, 1],
    "mcp23009e.const.MCP23009_LOGIC_LOW",
    "mcp23009e.const.MCP23009_LOGIC_HIGH",
]
# The int is -1: keep the current mode.
Mcp23009PinMode: TypeAlias = Annotated[
    int,
    "mcp23009e.MCP23009Pin.IN",
    "mcp23009e.MCP23009Pin.OUT",
]
# The int is -1: keep the current pull-up, or 0: none.
Mcp23009PinPull: TypeAlias = Annotated[
    int,
    "mcp23009e.MCP23009Pin.PULL_UP",
]
# The int is the two edges: IRQ_FALLING | IRQ_RISING.
Mcp23009PinTrigger: TypeAlias = Annotated[
    int,
    "mcp23009e.MCP23009Pin.IRQ_FALLING",
    "mcp23009e.MCP23009Pin.IRQ_RISING",
]
# The level of the event.
Mcp23009ChangeCallback: TypeAlias = Callable[[int], object]
Mcp23009EdgeCallback: TypeAlias = Callable[[], object]
# The GPIO number and the level of the event.
Mcp23009WatchCallback: TypeAlias = Callable[[int, int], object]
Mcp23009PinCallback: TypeAlias = Callable[[MCP23009Pin], object]
Mcp23009ActiveLowPinCallback: TypeAlias = Callable[[MCP23009ActiveLowPin], object]
# Milliseconds; 15 in the short mode only.
Vl53l1xBudget: TypeAlias = Literal[33, 20, 50, 100, 200, 500, 15]
Vl53l1xMode: TypeAlias = Literal["short", "long"]
