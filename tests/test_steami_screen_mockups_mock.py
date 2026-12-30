"""The screens of steami_screen against their mockups (tests/mockups/README.md)."""

import numpy as np
import pytest

from tests.mockups import review
from tests.mockups.compare import compare

ACCEPT = (
    "look at both images with `make mockups`, then accept the new ones with `make mockups-record`"
)
CASES = [(name, size) for name in review.SCREENS for size in review.PANELS]


@pytest.mark.parametrize(("name", "size"), CASES)
def test_mock_screen_is_the_accepted_one(name, size):
    pixels = review.render(review.SCREENS[name], size)
    score = compare(review.reference(name, size), pixels)
    accepted = review.read_scores()[name][size]
    word = review.verdict(score, accepted)
    assert np.array_equal(pixels, review.accepted_render(name, size)), (
        f"{name} at {size} px changed, and is as far from its mockup as before"
        if word == "same"
        else f"{name} at {size} px is {word}: similarity with the mockup "
        f"{accepted.similarity} % -> {score.similarity} %"
    ) + f": {ACCEPT}"
    assert score == pytest.approx(accepted, abs=review.TOLERANCE), ACCEPT


def test_mock_every_mockup_has_a_screen_and_its_files():
    names = set(review.SCREENS)
    assert {p.stem for p in (review.FOLDER / "ref").glob("*.png")} == names
    assert {p.stem for p in (review.FOLDER / "svg").glob("*.svg")} == names
    assert set(review.read_scores()) == names
    renders = {p.name for p in (review.FOLDER / "render").glob("*.png")}
    assert renders == {f"{name}-{size}.png" for name, size in CASES}


# ----- The measure itself -----


def _disc(size, x, y, radius, color=(255, 255, 255)):
    rows, columns = np.ogrid[:size, :size]
    inside = (columns - x) ** 2 + (rows - y) ** 2 <= radius * radius
    return np.where(inside[..., None], color, 0).astype(np.uint8)


def test_mock_same_image_is_100():
    image = _disc(128, 64, 64, 20)
    assert compare(image, image) == (100, 0, 0)


def test_mock_similarity_drops_as_a_shape_moves_away():
    mockup = _disc(128, 64, 64, 10)
    scores = [compare(mockup, _disc(128, 64 + dx, 64, 10)).similarity for dx in range(0, 30, 3)]
    assert scores == sorted(scores, reverse=True)
    assert scores[1] < 95
    assert scores[-1] < 5


def test_mock_missing_and_extra_tell_which_image_has_more():
    small, large = _disc(128, 64, 64, 10), _disc(128, 64, 64, 20)
    assert compare(large, small).missing > 50
    assert compare(large, small).extra < 5
    assert compare(small, large).extra > 50
    assert compare(small, large).missing < 5


def test_mock_the_colour_counts():
    white, red = _disc(128, 64, 64, 20), _disc(128, 64, 64, 20, (255, 0, 0))
    assert compare(white, red).missing > 60


def test_mock_black_screens():
    black, image = np.zeros((128, 128, 3), np.uint8), _disc(128, 64, 64, 20)
    assert compare(black, black) == (100, 0, 0)
    assert compare(image, black) == (0, 100, 0)
    assert compare(black, image) == (0, 0, 100)


@pytest.mark.parametrize("size", review.PANELS)
@pytest.mark.parametrize("name", ["01_temperature", "02_battery", "05_scrolling_graph"])
def test_mock_a_title_too_low_is_further_and_further(name, size):
    """Text moved by a few pixels is seen, although its font is not the mockup's."""

    def similarity(rows):
        def moved(screen, colors):
            def title(text):
                x = screen.center[0] - screen.text_width(text) // 2
                screen.text(text, at=(x, screen.u(20 + rows)), color=colors.GRAY)

            screen.title = title
            review.SCREENS[name](screen, colors)

        return compare(review.reference(name, size), review.render(moved, size)).similarity

    scores = [similarity(rows) for rows in (0, 4, 8)]
    assert scores[0] - scores[1] > review.TOLERANCE
    assert scores[1] - scores[2] > review.TOLERANCE
