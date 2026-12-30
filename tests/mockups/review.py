"""Measure how far the screens drawn by steami_screen are from their mockups.

    python -m tests.mockups.review               # print the scores
    python -m tests.mockups.review --out DIR     # and write a page to look at
    python -m tests.mockups.review --record      # accept the renders and scores

The screens are drawn by the library itself, through the real drivers, on the
framebuf stub of the tests: no board is needed. See README.md in this folder.
"""

import argparse
import html
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from tests.fake_machine import FakePin, FakeSPI
from tests.mockups.compare import Score, compare, load_mockup
from tests.runner.executor import cleanup_driver, load_driver_mock

FOLDER = Path(__file__).parent
SCORES = FOLDER / "scores.json"
# 128 px, 16 greys: V1a and V1b. 240 px, 16 colours: V1c.
PANELS = (128, 240)
# Another version of Pillow may blur a little differently, in points of %.
TOLERANCE = 0.5


# ----- The screens -----


def _temperature(s, colors):
    s.title("Temperature")
    s.value(23.5, unit="°C")
    s.subtitle("BME280")


def _battery(s, colors):
    s.title("Battery")
    s.value("72%", y_offset=-15)
    s.bar(72, y_offset=-12, color=colors.GREEN)
    s.subtitle("3842 mV", "BQ27441")


def _comfort(s, colors):
    cx, cy = s.center
    half = s.radius // 2
    s.title("Comfort")
    s.line(cx, cy - half, cx, cy + half, color=colors.DARK)
    s.value(23.5, unit="°C", at="W", label="TEMP")
    s.value(45, unit="%", at="E", label="HUM")
    s.subtitle("Comfortable", "BME280", color=colors.GREEN)


def _gauge(s, colors):
    s.gauge(342, min_val=0, max_val=500)
    s.title("Distance")
    s.value(342, unit="mm")
    s.subtitle("VL53L1X ToF")


# fmt: off
DISTANCES = [
    350, 375, 410, 390, 450, 525, 560, 540, 575, 610,
    590, 625, 600, 640, 610, 625, 590, 610, 650, 847,
]
# fmt: on


def _graph(s, colors):
    s.title("Dist. (mm)")
    s.graph(DISTANCES, min_val=0, max_val=1000)
    s.subtitle("VL53L1X", "20s window")


def _menu(s, colors):
    items = ["Temperature", "Humidity", "Distance", "Pressure", "Battery", "Compass"]
    s.title("Menu")
    s.menu(items, selected=2)


def _mood(s, colors):
    s.title("Mood")
    s.face("happy", compact=True, color=colors.GREEN)
    s.subtitle("HAPPY", color=colors.GREEN)


def _face(name):
    return lambda s, colors: s.face(name)


# The calls of each mockup, with the values written on it.
SCREENS = {
    "01_temperature": _temperature,
    "02_battery": _battery,
    "03_comfort_dual": _comfort,
    "04_circular_gauge": _gauge,
    "05_scrolling_graph": _graph,
    "06_dpad_menu": _menu,
    "07_compass": lambda s, colors: s.compass(0),
    "08_smiley_angry": _face("angry"),
    "08_smiley_happy": _face("happy"),
    "08_smiley_love": _face("love"),
    "08_smiley_reactive": _mood,
    "08_smiley_sad": _face("sad"),
    "08_smiley_sleeping": _face("sleeping"),
    "08_smiley_surprised": _face("surprised"),
    "09_watch": lambda s, colors: s.watch(10, 10, 30),
}


# ----- Drawing them -----


def _frame_levels(raw):
    """The 4-bit value of each pixel of a GS4_HMSB driver frame, as [y, x]."""
    data = np.frombuffer(bytes(raw.buffer), dtype=np.uint8)
    levels = np.stack([data >> 4, data & 15], axis=-1)
    return levels.reshape(raw.height, raw.width)


def render(draw, size):
    """Draw one screen with the library; return the pixels of its panel, as RGB."""
    driver = "ssd1327" if size == 128 else "gc9a01"
    load_driver_mock("steami_screen", None)
    module, _ = load_driver_mock(driver, None)
    try:
        package = sys.modules["steami_screen"]
        spi, pins = FakeSPI(1), [FakePin(n) for n in ("dc", "res", "cs")]
        if size == 128:
            raw = module.WS_OLED_128X128_SPI(spi, *pins)
            display = package.SSD1327Display(raw)
            palette = [(level * 17,) * 3 for level in range(16)]
        else:
            raw = module.GC9A01(spi, pins[0], pins[2])
            display = package.GC9A01Display(raw)
            palette = sys.modules["gc9a01.const"].PALETTE
        screen = package.Screen(display)
        screen.clear()
        draw(screen, package)
        screen.show()
        return np.array(palette, dtype=np.uint8)[_frame_levels(raw)]
    finally:
        cleanup_driver(driver)
        cleanup_driver("steami_screen")


# ----- Comparing them -----


def reference(name, size):
    """The mockup of a screen, as a panel would show it."""
    return load_mockup(FOLDER / "ref" / f"{name}.png", size, grey=size == 128)


def render_path(name, size):
    """The accepted render of a screen."""
    return FOLDER / "render" / f"{name}-{size}.png"


def accepted_render(name, size):
    """The pixels of the accepted render, None when there is none."""
    path = render_path(name, size)
    if not path.exists():
        return None
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.uint8)


def read_scores():
    """The accepted scores: {name: {size: Score}}."""
    data = json.loads(SCORES.read_text()) if SCORES.exists() else {}
    return {
        name: {int(size): Score(**score) for size, score in sizes.items()}
        for name, sizes in data.items()
    }


def record(renders, scores):
    """Accept the renders and their scores."""
    (FOLDER / "render").mkdir(exist_ok=True)
    for (name, size), pixels in renders.items():
        if not np.array_equal(pixels, accepted_render(name, size)):
            image = Image.fromarray(pixels).quantize(16, dither=Image.Dither.NONE)
            image.save(render_path(name, size), optimize=True)
    data = {name: {str(size): scores[name, size]._asdict() for size in PANELS} for name in SCREENS}
    SCORES.write_text(json.dumps(data, indent=2) + "\n")


def verdict(score, accepted):
    """What a score says next to the accepted one."""
    if accepted is None:
        return "new"
    change = score.similarity - accepted.similarity
    if abs(change) <= TOLERANCE:
        return "same"
    return "closer" if change > 0 else "further"


# ----- Reporting -----


def table(scores, accepted):
    """The scores as a Markdown table."""
    lines = [
        "| Mockup | Panel | Similarity | Accepted | Missing | Extra | |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for (name, size), score in scores.items():
        before = accepted.get(name, {}).get(size)
        lines.append(
            f"| {name} | {size} px | {score.similarity:.1f} % "
            f"| {f'{before.similarity:.1f} %' if before else '-'} "
            f"| {score.missing:.1f} % | {score.extra:.1f} % | {verdict(score, before)} |"
        )
    return "\n".join(lines)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Screens and mockups</title><style>
body {{ font-family: sans-serif; margin: 1em; background: #fff; color: #222 }}
td, th {{ padding: .4em; text-align: center }}
img {{ width: 240px; image-rendering: pixelated; background: #000 }}
.further {{ color: #b00020 }} .closer {{ color: #146c2e }}
</style></head><body><h1>Screens and mockups</h1>
<p>The difference shows the light that only one of the two images has.</p>
<table><tr><th>Screen</th><th>Mockup</th><th>Library</th><th>Difference</th></tr>
{rows}
</table></body></html>
"""


def write_page(folder, renders, scores, accepted):
    """Write index.html, with each mockup, its render and their difference."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for (name, size), pixels in renders.items():
        mockup, score = reference(name, size), scores[name, size]
        gap = np.abs(mockup.astype(np.int16) - pixels.astype(np.int16)).astype(np.uint8)
        cells = ""
        for kind, image in (("mockup", mockup), ("library", pixels), ("difference", gap)):
            file = f"{name}-{size}-{kind}.png"
            Image.fromarray(image).save(folder / file)
            cells += f'<td><img src="{html.escape(file)}" alt="{kind}"></td>'
        word = verdict(score, accepted.get(name, {}).get(size))
        rows.append(
            f"<tr><th>{html.escape(name)}<br>{size} px<br>{score.similarity:.1f} %"
            f'<br><span class="{word}">{word}</span></th>{cells}</tr>'
        )
    (folder / "index.html").write_text(PAGE.format(rows="\n".join(rows)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, help="folder of the page to write")
    parser.add_argument("--record", action="store_true", help="accept the renders and scores")
    args = parser.parse_args(argv)
    renders = {(n, size): render(draw, size) for n, draw in SCREENS.items() for size in PANELS}
    scores = {
        (name, size): compare(reference(name, size), pixels)
        for (name, size), pixels in renders.items()
    }
    accepted = read_scores()
    print(table(scores, accepted))
    if args.out:
        write_page(args.out, renders, scores, accepted)
    if args.record:
        record(renders, scores)


if __name__ == "__main__":
    main()
