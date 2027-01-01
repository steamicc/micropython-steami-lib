"""The MicroPython API of the firmware, written by hand, for the API file of a release.

Plain data, read by scripts/extract_api.py ("source": "micropython"). Nothing
here comes from stubs: the stubs describe other boards (a STM32F405) and
CPython, so each name and each signature was checked in the C sources of the
firmware, the fork steamicc/micropython-steami, branch stm32-steami-rev1d-final
(commit 54202bd95 on 2027-01-01, read with `git show origin/...:path`, no
checkout), for the board STEAM32_WB55RG: ROM level EXTRA_FEATURES
(ports/stm32/mpconfigport.h:35), double floats, STM32WB55, MICROPY_PREVIEW_VERSION_2
= 0 (py/mpconfig.h:68). The file:line next to each entry are those of that commit.

A signature is the text of a parameter list: "name" is required (the C code
raises without it), "name=default" is optional, with its real default when the
argument table gives it and "..." when the argument is optional with no
meaningful default (absent, or "keep the current value"). "*args" keeps its
star; keyword-only parameters ("*, x") are listed in order without the marker.
No required parameter follows an optional one. Parameter names are those of the
MicroPython documentation, or of the C argument table when the documentation
has none.

TYPES, below MODULES, gives the types of the same functions: one text each,
"name: type, name: type -> result" (no result for "__init__"), with every
parameter of the signature. They were read in the same C sources, unchanged
since: what the code does with an argument (mp_obj_get_int: int), and what it
returns. "object" says that the type is not described: a callback, any value.
A type is written as in lib/ (see "Type annotations" in CONTRIBUTING.md), and
the modes of machine are declared in typings/__builtins__.pyi.

When the firmware moves to another MicroPython or changes an option that
one of these modules depends on, check this file again; the pull request
workflow (firmware.yml) fails when VERSION differs from the fork's
py/mpconfig.h (MICROPY_VERSION_MAJOR/MINOR/MICRO).
"""

# Names are written as words, one block per module, to compare them with the C sources.
# ruff: noqa: SIM905, C420

VERSION = "v1.30.0"

MODULES = {
    # extmod/modtime.c; ports/stm32/mpconfigport.h:111-113 (gmtime..., time, time_ns on)
    "time": {
        "fonctions": {
            "gmtime": "secs=...",  # modtime.c:77 (0..1 argument; gmtime = localtime, :203)
            "localtime": "secs=...",  # modtime.c:77
            "mktime": "local_time",  # modtime.c:97 (1 argument, an 8- or 9-tuple)
            "sleep": "secs",  # modtime.c:131
            "sleep_ms": "ms",  # modtime.c:140
            "sleep_us": "us",  # modtime.c:149
            "ticks_add": "ticks, delta",  # modtime.c:197
            "ticks_cpu": "",  # modtime.c:164
            "ticks_diff": "ticks1, ticks2",  # modtime.c:176
            "ticks_ms": "",  # modtime.c:154
            "ticks_us": "",  # modtime.c:159
            "time": "",  # modtime.c:108
            "time_ns": "",  # modtime.c:115
        },
    },
    # extmod/modrandom.c (EXTRA_FUNCS and float on)
    "random": {
        "fonctions": {
            "choice": "sequence",  # modrandom.c:185
            "getrandbits": "n",  # modrandom.c:101
            "randint": "a, b",  # modrandom.c:175
            "random": "",  # modrandom.c:205
            "randrange": "start, stop=..., step=1",  # modrandom.c:164 (1..3; one argument is the stop)
            "seed": "n=None",  # modrandom.c:120 (0..1)
            "uniform": "a, b",  # modrandom.c:212
        },
    },
    # py/modmath.c; every MICROPY_PY_MATH_* option is on at the EXTRA level
    "math": {
        "fonctions": {
            # one argument, MATH_FUN_1* (modmath.c:99-220), mp_math_*_obj :292-385
            **{
                name: "x"
                for name in (
                    "acos acosh asin asinh atan atanh ceil cos cosh degrees erf erfc exp "
                    "expm1 fabs factorial floor frexp gamma isfinite isinf isnan lgamma "
                    "log10 log2 modf radians sin sinh sqrt tan tanh trunc"
                ).split()
            },
            "atan2": "y, x",  # modmath.c:160 (MATH_FUN_2)
            "copysign": "x, y",  # modmath.c:175
            "fmod": "x, y",  # modmath.c:188
            "isclose": "a, b, rel_tol=1e-9, abs_tol=0",  # modmath.c:255 (KW; rel_tol :228, abs_tol :229)
            "ldexp": "x, exp",  # modmath.c:201 (MATH_FUN_2_FLT_INT)
            "log": "x, base=...",  # modmath.c:279 (1..2)
            "pow": "x, y",  # modmath.c:116
        },
        "constantes": ["e", "inf", "nan", "pi", "tau"],  # modmath.c:391-396
    },
    # py/modgc.c (gc and MICROPY_ENABLE_GC on, ALLOC_THRESHOLD at CORE level)
    "gc": {
        "fonctions": {
            "collect": "",  # modgc.c:42
            "disable": "",  # modgc.c:49
            "enable": "",  # modgc.c:56
            "isenabled": "",  # modgc.c:61
            "mem_alloc": "",  # modgc.c:82
            "mem_free": "",  # modgc.c:74
            "threshold": "amount=...",  # modgc.c:100 (0..1: without argument, returns the value)
        },
    },
    # py/modstruct.c
    "struct": {
        "fonctions": {
            "calcsize": "fmt",  # modstruct.c:121
            "pack": "fmt, *v",  # modstruct.c:232 (1..max)
            "pack_into": "fmt, buffer, offset, *v",  # modstruct.c:258 (3..max)
            "unpack": "fmt, data, offset=0",  # modstruct.c:265: same object as unpack_from
            "unpack_from": "fmt, data, offset=0",  # modstruct.c:180 (2..3)
        },
    },
    # py/modsys.c; PS1_PS2, STDFILES, MAXSIZE at EXTRA; ATEXIT, EXC_INFO, SETTRACE off;
    # GETSIZEOF, INTERN, TRACEBACKLIMIT only at EVERYTHING
    "sys": {
        "fonctions": {
            "exit": "retval=0",  # modsys.c:201 (0..1)
            "print_exception": "exc, file=sys.stdout",  # modsys.c:220 (1..2)
        },
        # modsys.c:312-377; platform is "pyboard" (mpconfigport.h:94)
        "constantes": (
            "argv byteorder implementation maxsize modules path platform ps1 ps2 stderr "
            "stdin stdout version version_info"
        ).split(),
    },
    # extmod/modmachine.c, ports/stm32/modmachine.c, ports/stm32/mpconfigport.h:114-168
    "machine": {
        "fonctions": {
            "deepsleep": "time_ms=...",  # extmod/modmachine.c:122 (0..1)
            "disable_irq": "",  # modmachine.c:132
            "enable_irq": "state",  # modmachine.c:139
            # modmachine.c:111 (0..4); stm32 modmachine.c:356-376 reads sysclk, ahb, apb1, apb2
            "freq": "sysclk=..., hclk=..., pclk1=..., pclk2=...",
            "idle": "",  # modmachine.c:80
            "lightsleep": "time_ms=...",  # modmachine.c:117 (0..1)
            "reset": "",  # modmachine.c:87
            "reset_cause": "",  # modmachine.c:92
            # extmod/modmachine.c:162: the object of sys.exit (0..1 argument, an undocumented
            # exit value that is left out)
            "soft_reset": "",
            "time_pulse_us": "pin, pulse_level, timeout_us=1000000",  # extmod/machine_pulse.c:78 (2..3)
            "unique_id": "",  # modmachine.c:101
        },
        # ports/stm32/modmachine.c:112-116
        "constantes": "DEEPSLEEP_RESET HARD_RESET PWRON_RESET SOFT_RESET WDT_RESET".split(),
        "classes": {
            # ports/stm32/pin.c; legacy names on (MICROPY_PY_MACHINE_PIN_LEGACY = !PREVIEW_VERSION_2),
            # ALT_SUPPORT on (mpconfigboard_common.h:57,62)
            "Pin": {
                # pin.c:250 (1..any: Pin(id), or init arguments after the id), :337-344
                "init": "id, mode=..., pull=None, af=-1, *, value=..., alt=-1",
                "methodes": {
                    "af": "",  # pin.c:545
                    "af_list": "",  # :494
                    "debug": "state=...",  # :318 (class method, 1..2)
                    "dict": "dict=...",  # :306 (class method)
                    "gpio": "",  # :518
                    "high": "",  # :428 (= on)
                    "init": "mode, pull=None, af=-1, *, value=..., alt=-1",  # :402 (mode required: :337; value, alt KW_ONLY :342,344)
                    "irq": "handler=None, trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, hard=False",  # :434-436
                    "low": "",  # :421 (= off)
                    "mapper": "fun=...",  # :294 (class method)
                    "mode": "",  # :527 (getter)
                    "name": "",  # :461
                    "names": "",  # :480
                    "off": "",  # :421
                    "on": "",  # :428
                    "pin": "",  # :510
                    "port": "",  # :502
                    "pull": "",  # :536 (getter)
                    "value": "value=...",  # :414 (0..1)
                },
                "constantes": (
                    "IN OUT OPEN_DRAIN ALT ALT_OPEN_DRAIN ANALOG PULL_UP PULL_DOWN IRQ_RISING "
                    "IRQ_FALLING OUT_PP OUT_OD AF_PP AF_OD PULL_NONE "
                    # AF constants: output of boards/make-pins.py on stm32wb55_af.csv and the
                    # board's pins.csv (pins_af_const.h)
                    "AF12_TIM1 AF14_TIM16 AF14_TIM17 AF14_TIM2 AF1_TIM1 AF1_TIM2 AF2_TIM2 "
                    "AF3_SPI2 AF3_TIM1 AF4_I2C1 AF4_I2C3 AF5_SPI1 AF5_SPI2 AF7_USART1 AF8_LPUART1"
                ).split(),
            },
            # ports/stm32/machine_adc.c:635; the options of extmod/machine_adc.c are off
            # (modmachine.h:40-70): only read_u16 remains. CORE_VBAT and CORE_VDD depend on
            # the HAL of the WB: left out.
            "ADC": {
                "init": "pin",  # machine_adc.c:635 (exactly 1 argument: mp_arg_check_num 1, 1)
                "methodes": {"read_u16": ""},  # extmod/machine_adc.c:101
                "constantes": ["CORE_TEMP", "CORE_VREF", "VREF"],  # machine_adc.c:602-606
            },
            # ports/stm32/machine_i2c.c: STM32WB has no hardware driver, the bus is the soft one
            # (:133-185) with only `transfer` in its protocol (:231-233): init, start, stop,
            # readinto and write raise OSError "I2C operation not supported"
            # (extmod/machine_i2c.c:324, 363, 377, 391, 415); scl and sda are refused (:215).
            "I2C": {
                "init": "id, *, freq=100000, timeout=50000",  # machine_i2c.c:202-206 (id required, the rest KW_ONLY)
                "methodes": {
                    "deinit": "",  # extmod/machine_i2c.c:339
                    "readfrom": "addr, nbytes, stop=True",  # :445 (3..4)
                    "readfrom_into": "addr, buf, stop=True",  # :459
                    "readfrom_mem": "addr, memaddr, nbytes, *, addrsize=8",  # :584-587, :609
                    "readfrom_mem_into": "addr, memaddr, buf, *, addrsize=8",  # :630
                    "scan": "",  # :357
                    "writeto": "addr, buf, stop=True",  # :474
                    "writeto_mem": "addr, memaddr, buf, *, addrsize=8",  # :651
                    "writevto": "addr, vector, stop=True",  # :520
                },
                "constantes": [],
            },
            # ports/stm32/machine_spi.c (protocol with init, deinit, transfer: :140-144);
            # extmod/machine_spi.c; sck, mosi and miso are refused (:76)
            "SPI": {
                "init": "id, baudrate=500000, *, polarity=0, phase=0, bits=8, firstbit=SPI.MSB",  # :55-63 (polarity... KW_ONLY :57-60)
                "methodes": {
                    "deinit": "",  # extmod/machine_spi.c:55
                    "init": "*, baudrate=-1, polarity=-1, phase=-1, bits=-1, firstbit=-1",  # :109-113 (all KW_ONLY) (ports/stm32/machine_spi.c)
                    "read": "nbytes, write=0",  # :70 (2..3)
                    "readinto": "buf, write=0",  # :79 (2..3)
                    "write": "buf",  # :87
                    "write_readinto": "write_buf, read_buf",  # :100
                },
                "constantes": ["LSB", "MSB"],  # extmod/machine_spi.c:110-111
            },
            # ports/stm32/machine_uart.c: init table :172-182, constructor :321-423 (id, then the
            # init arguments); extmod/machine_uart.c table :138-166; streams py/stream.c
            "UART": {
                "init": (
                    "id, baudrate=..., bits=8, parity=None, stop=1, *, flow=0, timeout=0, "
                    "timeout_char=0, rxbuf=-1, read_buf_len=64"
                ),
                "methodes": {
                    "any": "",  # extmod/machine_uart.c:84
                    "deinit": "",  # :77
                    "flush": "",  # py/stream.c:502
                    "init": (
                        "baudrate, bits=8, parity=None, stop=1, *, flow=0, timeout=0, "
                        "timeout_char=0, rxbuf=-1, read_buf_len=64"
                    ),  # ports/stm32/machine_uart.c:172-182 (baudrate required)
                    "irq": "handler=None, trigger=0, hard=False",  # shared/runtime/mpirq.c:40-44
                    "read": "nbytes=...",  # py/stream.c:252 (1..2)
                    "readchar": "",  # extmod/machine_uart.c:112
                    "readinto": "buf, nbytes=...",  # py/stream.c:318 (2..3)
                    "readline": "size=...",  # py/stream.c:420 (1..2)
                    "sendbreak": "",  # extmod/machine_uart.c:101
                    "txdone": "",  # :91
                    "write": "buf",  # py/stream.c:308 (2..4: max_len and offset forms undocumented)
                    "writechar": "char",  # extmod/machine_uart.c:120
                },
                "constantes": [
                    "CTS",
                    "IRQ_RX",
                    "IRQ_RXIDLE",
                    "RTS",
                ],  # ports/stm32/machine_uart.c:48-52
            },
            # extmod/machine_timer.c (the soft timer on this port)
            "Timer": {
                "init": (  # :98-109 (id optional, only -1), :45-52
                    "id=-1, *, mode=Timer.PERIODIC, callback=..., period=..., tick_hz=1000, "
                    "freq=None, hard=False"
                ),
                "methodes": {
                    "deinit": "",  # :138
                    "init": (
                        "*, mode=Timer.PERIODIC, callback=..., period=..., tick_hz=1000, "
                        "freq=None, hard=False"
                    ),  # :47-52
                },
                "constantes": ["ONE_SHOT", "PERIODIC"],  # :144-145
            },
            # ports/stm32/machine_pwm.c: constructor :548 (pin first, then the init arguments),
            # init table :519-523 (extmod/machine_pwm.c:128-136 for the methods); duty() is off
            # (MICROPY_PY_MACHINE_PWM_DUTY is not defined for this port)
            "PWM": {
                "init": "dest, freq=..., *, duty_u16=..., duty_ns=..., invert=...",
                "methodes": {
                    "deinit": "",  # extmod/machine_pwm.c:130
                    "duty_ns": "value=...",  # :136 (1..2)
                    "duty_u16": "value=...",  # :135 (1..2)
                    "freq": "value=...",  # :131 (1..2)
                    "init": "freq=..., *, duty_u16=..., duty_ns=..., invert=...",  # :129
                },
                "constantes": [],
            },
            # extmod/machine_i2c.c:690-763 (software I2C: scl and sda required, :693-696); the
            # methods are those of the shared locals dict :653-674 (start, stop, readinto and
            # write exist: the soft protocol has them, :745-753)
            "SoftI2C": {
                "init": "scl, sda, *, freq=400000, timeout=50000",  # :693-696
                "methodes": {
                    "deinit": "",  # :655 (no-op: deinit is NULL, :747)
                    "init": "scl, sda, *, freq=400000, timeout=50000",  # :654
                    "readfrom": "addr, nbytes, stop=True",  # :445
                    "readfrom_into": "addr, buf, stop=True",  # :459
                    "readfrom_mem": "addr, memaddr, nbytes, *, addrsize=8",  # :584-587
                    "readfrom_mem_into": "addr, memaddr, buf, *, addrsize=8",  # :630
                    "readinto": "buf, nack=True",  # :409 (2..3)
                    "scan": "",  # :357
                    "start": "",  # :371
                    "stop": "",  # :385
                    "write": "buf",  # :431
                    "writeto": "addr, buf, stop=True",  # :474
                    "writeto_mem": "addr, memaddr, buf, *, addrsize=8",  # :651
                    "writevto": "addr, vector, stop=True",  # :520
                },
                "constantes": [],
            },
            # extmod/machine_spi.c:157-196 (constructor), :198-238 (init), locals dict :102-112;
            # sck, mosi and miso are required keyword-only arguments (:183-187)
            "SoftSPI": {
                "init": (
                    "baudrate=500000, *, polarity=0, phase=0, bits=8, firstbit=SoftSPI.MSB, "
                    "sck, mosi, miso"
                ),  # :159-167
                "methodes": {
                    "deinit": "",  # :104 (no-op)
                    "init": (
                        "baudrate=-1, polarity=-1, phase=-1, *, firstbit=-1, sck=..., "
                        "mosi=..., miso=..."
                    ),  # :202-209
                    "read": "nbytes, write=0",  # :70
                    "readinto": "buf, write=0",  # :79
                    "write": "buf",  # :87
                    "write_readinto": "write_buf, read_buf",  # :100
                },
                "constantes": ["LSB", "MSB"],  # :110-111
            },
            # extmod/machine_signal.c: the first form of the documentation, Signal(pin,
            # invert=False); the second form (the arguments of Pin(...) plus invert=) is not
            # described. Also callable, which a method list cannot say.
            "Signal": {
                "init": "pin, *, invert=False",  # :43-107 (n_args == 1, invert :98)
                "methodes": {
                    "off": "",  # :164
                    "on": "",  # :163
                    "value": "x=...",  # :162 (1..2)
                },
                "constantes": [],
            },
            # ports/stm32/machine_wdt.c, extmod/machine_wdt.c:43-48 and :79-84 (feed only: the
            # timeout_ms method is off, MICROPY_PY_MACHINE_WDT_TIMEOUT_MS is not defined)
            "WDT": {
                "init": "id=0, timeout=5000",  # extmod/machine_wdt.c:46-47
                "methodes": {"feed": ""},  # :80
                "constantes": [],
            },
            # ports/stm32/rtc.c
            "RTC": {
                "init": "",  # :598 (no argument)
                "methodes": {
                    "calibration": "cal=...",  # :920 (1..2)
                    "datetime": "datetimetuple=...",  # :699 (1..2)
                    "info": "",  # :622
                    "init": "",  # :610
                    "wakeup": "timeout, callback=None",  # :870 (2..4: wakeup(None), wakeup(ms, callback))
                },
                "constantes": [],
            },
        },
    },
}

# mp_get_buffer_raise(MP_BUFFER_READ) takes a str too, MP_BUFFER_WRITE does not.
_READ = "bytes | bytearray | memoryview | str"
_WRITE = "bytearray | memoryview"
_PIN = "Pin | str"  # pin_find(), ports/stm32/pin.c:100: a Pin, or the name of one
_INT_OR_NONE = "int | None"  # a getter that is also a setter: None when it sets
_DATE = "tuple[int, int, int, int, int, int, int, int]"

_I2C_TRANSFERS = {
    "deinit": "-> None",
    "readfrom": "addr: int, nbytes: int, stop: bool -> bytes",
    "readfrom_into": f"addr: int, buf: {_WRITE}, stop: bool -> None",
    "readfrom_mem": "addr: int, memaddr: int, nbytes: int, addrsize: int -> bytes",
    "readfrom_mem_into": f"addr: int, memaddr: int, buf: {_WRITE}, addrsize: int -> None",
    "scan": "-> list[int]",
    "writeto": f"addr: int, buf: {_READ}, stop: bool -> int",
    "writeto_mem": f"addr: int, memaddr: int, buf: {_READ}, addrsize: int -> None",
    "writevto": "addr: int, vector: list | tuple, stop: bool -> int",
}
_SPI_TRANSFERS = {
    "deinit": "-> None",
    "read": "nbytes: int, write: int -> bytes",
    "readinto": f"buf: {_WRITE}, write: int -> None",
    "write": f"buf: {_READ} -> None",
    "write_readinto": f"write_buf: {_READ}, read_buf: {_WRITE} -> None",
}
_UART_INIT = (
    "baudrate: int, bits: int, parity: int | None, stop: int, flow: UartFlow, timeout: int, "
    "timeout_char: int, rxbuf: int, read_buf_len: int"
)
_TIMER_INIT = (
    "mode: TimerMode, callback: object, period: int, tick_hz: int, freq: float | None, hard: bool"
)
_PWM_INIT = "freq: int, duty_u16: int, duty_ns: int, invert: int"
_SOFT_I2C_INIT = f"scl: {_PIN}, sda: {_PIN}, freq: int, timeout: int"

TYPES = {
    "time": {
        "fonctions": {
            "gmtime": f"secs: int | None -> {_DATE}",
            "localtime": f"secs: int | None -> {_DATE}",
            "mktime": "local_time: tuple | list -> int",
            "sleep": "secs: float -> None",
            "sleep_ms": "ms: int -> None",
            "sleep_us": "us: int -> None",
            "ticks_add": "ticks: int, delta: int -> int",
            "ticks_cpu": "-> int",
            "ticks_diff": "ticks1: int, ticks2: int -> int",
            "ticks_ms": "-> int",
            "ticks_us": "-> int",
            "time": "-> int",
            "time_ns": "-> int",
        },
    },
    "random": {
        "fonctions": {
            # any object with a length and an index, and the item it holds
            "choice": "sequence: list | tuple | str | range | bytes | bytearray -> object",
            "getrandbits": "n: int -> int",
            "randint": "a: int, b: int -> int",
            "random": "-> float",
            "randrange": "start: int, stop: int, step: int -> int",
            "seed": "n: int | None -> None",
            "uniform": "a: float, b: float -> float",
        },
    },
    "math": {
        "fonctions": {
            **{
                name: "x: float -> float"
                for name in (
                    "acos acosh asin asinh atan atanh cos cosh degrees erf erfc exp expm1 "
                    "fabs gamma lgamma log10 log2 radians sin sinh sqrt tan tanh"
                ).split()
            },
            **{name: "x: float -> int" for name in "ceil floor trunc".split()},
            **{name: "x: float -> bool" for name in "isfinite isinf isnan".split()},
            "atan2": "y: float, x: float -> float",
            "copysign": "x: float, y: float -> float",
            "factorial": "x: int -> int",
            "fmod": "x: float, y: float -> float",
            "frexp": "x: float -> tuple[float, int]",
            "isclose": "a: float, b: float, rel_tol: float, abs_tol: float -> bool",
            "ldexp": "x: float, exp: int -> float",
            "log": "x: float, base: float -> float",
            "modf": "x: float -> tuple[float, float]",
            "pow": "x: float, y: float -> float",
        },
    },
    "gc": {
        "fonctions": {
            "collect": "-> None",  # MICROPY_PY_GC_COLLECT_RETVAL is off
            "disable": "-> None",
            "enable": "-> None",
            "isenabled": "-> bool",
            "mem_alloc": "-> int",
            "mem_free": "-> int",
            "threshold": f"amount: int -> {_INT_OR_NONE}",
        },
    },
    "struct": {
        "fonctions": {
            "calcsize": "fmt: str | bytes -> int",
            "pack": "fmt: str | bytes, v: object -> bytes",
            "pack_into": f"fmt: str | bytes, buffer: {_WRITE}, offset: int, v: object -> None",
            "unpack": f"fmt: str | bytes, data: {_READ}, offset: int -> tuple",
            "unpack_from": f"fmt: str | bytes, data: {_READ}, offset: int -> tuple",
        },
    },
    "sys": {
        "fonctions": {
            "exit": "retval: object -> None",
            "print_exception": "exc: object, file: object -> None",
        },
    },
    "machine": {
        "fonctions": {
            "deepsleep": "time_ms: int -> None",
            "disable_irq": "-> int",
            "enable_irq": "state: int -> None",
            "freq": (
                "sysclk: int, hclk: int, pclk1: int, pclk2: int -> tuple[int, int, int, int] | None"
            ),
            "idle": "-> None",
            "lightsleep": "time_ms: int -> None",
            "reset": "-> None",
            "reset_cause": "-> ResetCause",
            "soft_reset": "-> None",
            "time_pulse_us": f"pin: {_PIN}, pulse_level: int, timeout_us: int -> int",
            "unique_id": "-> bytes",
        },
        "classes": {
            "Pin": {
                "__init__": (
                    f"id: {_PIN}, mode: PinMode, pull: PinPull | None, af: int, "
                    "value: int | bool, alt: int"
                ),
                "af": "-> int",
                "af_list": "-> list",
                "debug": "state: bool -> bool | None",
                "dict": "dict: dict -> dict | None",
                "gpio": "-> int",
                "high": "-> None",
                "init": (
                    "mode: PinMode, pull: PinPull | None, af: int, value: int | bool, "
                    "alt: int -> None"
                ),
                "irq": "handler: object, trigger: PinTrigger, hard: bool -> None",
                "low": "-> None",
                "mapper": "fun: object -> object",
                "mode": "-> PinMode",
                "name": "-> str",
                "names": "-> list[str]",
                "off": "-> None",
                "on": "-> None",
                "pin": "-> int",
                "port": "-> int",
                "pull": "-> PinPull",
                "value": f"value: int | bool -> {_INT_OR_NONE}",
            },
            "ADC": {"__init__": f"pin: {_PIN} | AdcChannel", "read_u16": "-> int"},
            # i2c_find_peripheral() and spi_find_index(): a number, or the name of a bus
            "I2C": {"__init__": "id: int | str, freq: int, timeout: int", **_I2C_TRANSFERS},
            "SPI": {
                "__init__": (
                    "id: int | str, baudrate: int, polarity: int, phase: int, bits: int, "
                    "firstbit: SpiFirstBit"
                ),
                "init": (
                    "baudrate: int, polarity: int, phase: int, bits: int, "
                    "firstbit: SpiFirstBit -> None"
                ),
                **_SPI_TRANSFERS,
            },
            "UART": {
                "__init__": f"id: int | str, {_UART_INIT}",
                "any": "-> int",
                "deinit": "-> None",
                "flush": "-> None",
                "init": f"{_UART_INIT} -> None",
                "irq": "handler: object, trigger: UartTrigger, hard: bool -> object",
                # None: nothing came before the timeout (py/stream.c)
                "read": "nbytes: int -> bytes | None",
                "readchar": "-> int",
                "readinto": f"buf: {_WRITE}, nbytes: int -> {_INT_OR_NONE}",
                "readline": "size: int -> bytes | None",
                "sendbreak": "-> None",
                "txdone": "-> bool",
                "write": f"buf: {_READ} -> {_INT_OR_NONE}",
                "writechar": "char: int -> None",
            },
            "Timer": {
                "__init__": f"id: int, {_TIMER_INIT}",
                "deinit": "-> None",
                "init": f"{_TIMER_INIT} -> None",
            },
            "PWM": {
                "__init__": f"dest: {_PIN}, {_PWM_INIT}",
                "deinit": "-> None",
                "duty_ns": f"value: int -> {_INT_OR_NONE}",
                "duty_u16": f"value: int -> {_INT_OR_NONE}",
                "freq": f"value: int -> {_INT_OR_NONE}",
                "init": f"{_PWM_INIT} -> None",
            },
            "SoftI2C": {
                "__init__": _SOFT_I2C_INIT,
                "init": f"{_SOFT_I2C_INIT} -> None",
                "readinto": f"buf: {_WRITE}, nack: bool -> None",
                "start": "-> None",
                "stop": "-> None",
                "write": f"buf: {_READ} -> int",
                **_I2C_TRANSFERS,
            },
            "SoftSPI": {
                "__init__": (
                    "baudrate: int, polarity: int, phase: int, bits: int, "
                    f"firstbit: SoftSpiFirstBit, sck: {_PIN}, mosi: {_PIN}, miso: {_PIN}"
                ),
                "init": (
                    "baudrate: int, polarity: int, phase: int, firstbit: SoftSpiFirstBit, "
                    f"sck: {_PIN}, mosi: {_PIN}, miso: {_PIN} -> None"
                ),
                **_SPI_TRANSFERS,
            },
            "Signal": {
                "__init__": f"pin: {_PIN} | Signal, invert: bool",
                "off": "-> None",
                "on": "-> None",
                "value": f"x: int | bool -> {_INT_OR_NONE}",
            },
            "WDT": {"__init__": "id: int, timeout: int", "feed": "-> None"},
            "RTC": {
                "__init__": "",
                "calibration": f"cal: int -> {_INT_OR_NONE}",
                "datetime": f"datetimetuple: {_DATE} | list[int] -> {_DATE} | None",
                "info": "-> int",
                "init": "-> None",
                "wakeup": "timeout: int | None, callback: object -> None",
            },
        },
    },
}
