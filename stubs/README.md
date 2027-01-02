# Stubs taken from micropython-stubs

`bluetooth` and `aioble` are in the firmware of the STeaMi, but not in
[micropython-stm32-stubs](https://pypi.org/project/micropython-stm32-stubs/), which
`micropython-steami-stubs` depends on. `scripts/build_stubs.py` adds the files of this
folder to the package, so that VS Code and pyright know both modules.

They come from [micropython-rp2-stubs](https://pypi.org/project/micropython-rp2-stubs/)
1.29.0.post1, by Jos Verlinde (MIT license, `LICENSE.md`), of
[micropython-stubs](https://github.com/josverl/micropython-stubs):

- `aioble/` is unchanged. Its classes, functions and parameters are those of the `aioble`
  that the firmware freezes (micropython-lib `c845f04`, aioble 0.6.3: same public API as
  `ee4bb8f`).
- `bluetooth.pyi` is corrected from `extmod/modbluetooth.c` of the firmware:
  - `gatts_notify` has its `conn_handle`, and `gatts_indicate` its `data`;
  - `gatts_set_buffer` takes a value handle, and `gatts_write` returns a length;
  - handles are integers, not `memoryview`;
  - `adv_data` of `gap_advertise` can be given by its name;
  - `None` is accepted where it stops or cancels (`gap_advertise`, `gap_scan`,
    `gap_connect`, `irq`);
  - `gap_pair` and `gap_passkey` are added, duplicate overloads are removed.

When micropython-stm32-stubs has these modules, this folder can go.
