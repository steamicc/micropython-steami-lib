# Mockups of steami_screen

The mockups are the visual spec of [`steami_screen`](../../lib/steami_screen/README.md):
fifteen screens drawn by hand, before the library, for the round screen of the
STeaMi. This folder measures how far the library is from them, so that a change
that moves a widget away from the design is seen in its pull request.

| Path | Content |
| --- | --- |
| `svg/` | The mockups, drawn by hand |
| `ref/` | The same drawings as 384 px images. The font of an SVG depends on the computer: the comparison reads these |
| `render/` | What the library draws today, on the 128 px panel (V1a, V1b) and the 240 px one (V1c) |
| `scores.json` | How close each render is to its mockup |
| `compare.py` | The measure, the same file as in arduino-steami-lib |
| `review.py` | The calls of each screen, and the commands below |

The renders come from the library itself, through the `ssd1327` and `gc9a01`
drivers, on the framebuf stub of the tests: the pixels are those of the frame
sent to the panel. The panel itself (its colours, its brightness) is not
measured.

## Commands

```bash
make mockups         # print the scores, write a page in .build/mockups
make mockups-record  # accept the renders and the scores of today
```

`make test-mock` fails when a screen is not the accepted one. Look at the page:

- the change was not wanted: fix the library;
- it is wanted: run `make mockups-record` and commit the new images and scores.
  The pull request then shows the images before and after, and whether the
  screen is closer to its mockup or further from it.

The history of `scores.json` tells how the library moved over time.

## Reading a score

| Figure | Meaning |
| --- | --- |
| `similarity` | Light that the mockup and the screen share: 100 % is the same image, 0 % nothing in common |
| `missing` | Part of the mockup that is not on the screen: something is absent, smaller or darker |
| `extra` | Part of the screen that is not on the mockup: something is added, larger or brighter |

A widget out of place counts in both. The images are blurred first, by 2 % of
the width of the screen, because the bitmap fonts of the board never match the
font of the drawings. Even so, a screen made of text does not reach 100 %:
compare a score with the earlier ones of the same screen, not with another
screen.

`similarity` alone can miss a small text that disappears, when it was already
out of place. `missing` rises then, and `make test-mock` compares every pixel
with the accepted render anyway.

## Changing or adding a mockup

Edit the SVG, then draw its image, and record:

```bash
pip install cairosvg
python -c "import cairosvg; cairosvg.svg2png(url='tests/mockups/svg/NAME.svg', \
    write_to='tests/mockups/ref/NAME.png', output_width=384, output_height=384, \
    background_color='black')"
make mockups-record
```

A new one also needs its calls in `SCREENS` of `review.py`.

The mockups come from
[micropython-steami-tutorials](https://github.com/steamicc/micropython-steami-tutorials),
the project the library started from.
