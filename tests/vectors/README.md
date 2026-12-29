# Shared test cases

These files are the reference of the tests that this library and
[arduino-steami-lib](https://github.com/steamicc/arduino-steami-lib) (Arduino and CODAL) run
in the same way. arduino-steami-lib has a copy of each: change the file here first, then copy it.

- `radio_msg.json`: the frames of the radio messages (`tests/test_steami_radio_msg_mock.py`).
- `<driver>.json`: the cases of a driver (`tests/test_driver_vectors_mock.py`).

## The cases of a driver

A case starts from a chip described by its registers, calls the driver, and checks what the calls
return, then the registers.

| Key | Meaning |
|-----|---------|
| `registers` | Values at the start, one or more bytes in hexadecimal from an address. Those of a case replace the common ones; the others are 0. |
| `steps` | The calls, in order. `begin` creates the driver (`begin()` in C++). A step with `registers` changes the chip instead. |
| `call`, `args` | A method and its arguments, under their MicroPython names. The argument `callback` is a name: the test gives a function which records its calls. |
| `events` | As a `call`: the calls made to the callbacks since the last one, such as `"falling, change 0"`. |
| `expect` | A number, a boolean, a text, an object for a reading of several values, or `"error"`: an `OSError`, a `ValueError` or `nan` here, `NAN` or `false` in C++. An empty text is `None` here. Without it, the call must only succeed. |
| `after` | Registers at the end. |
| `effects` | For this case, other effects of some subcommands of `control`. |
| `differs` | A library (`python` or `cpp`) whose behaviour is not the one of the case, with the issue that follows it. The case must then fail there: once it passes, remove the key. |
| `address_size` | The number of bytes of a register address, 1 by default. |
| `auto_increment_bit` | Bit of the register address that a read of several bytes needs. |
| `address_mask` | The bits of the register address that the chip uses, all by default. |
| `writes_to` | For a register, the one that a write changes instead, such as the latch of an output. |
| `one_shot` | The bits (`mask`) of a register which start a single measure when they are `value`. It is over at once: they become `then`, 0 by default. |
| `control` | A control register of two bytes which runs a subcommand at its second byte. `answers`: for a subcommand, the address of what the register then answers. `effects`: the registers that a subcommand changes. |
| `fifo` | A register which gives the next bytes of a FIFO at each read. `level`: the register of the number of sets of `width` bytes. `status`: a register which is 1 while there are some, then 0. In a case, `fifo` is the list of the batches: the next one comes once the chip has given all the first. |

An address that the chip does not have, such as `0xF0`, can hold an answer of `control`. After a
case, the control register holds the last subcommand.

The values expected of a conversion are computed from the datasheet, not read from a driver.

The order and the number of the transactions on the bus are not compared: one library may read in
one go what the other reads byte by byte. The tests of one language only (types, names of the
exceptions, memory, interrupt pins), and those which need a chip that changes by itself, stay in each
library.
