"""Battery Tamagotchi example using BQ27441, MCP23009E D-PAD, the board screen and buzzer.

The creature ages based on the real battery percentage and periodically asks
to be fed or played with via the D-PAD. A correct answer triggers a happy
sprite + success sound; a wrong or missed answer triggers an angry sprite +
fail sound. The creature has three growth stages (battery at 70 % or more,
from 40 % to under 70 %, under 40 %). At the start of a round, an evolution
melody plays each time the stage changes, also when it goes back down
because the battery charges. When the battery drops below 10 %, the
evolution melody plays one last time and the game is over.

Controls:
    UP / DOWN  -> navigate the action menu
    LEFT       -> confirm selection

The screen is steami.Screen: the SSD1327 OLED on V1a/V1b, the round GC9A01
TFT on V1c. The layout is given in 128 px units and scaled with screen.u().
"""

import random
from time import sleep_ms, ticks_diff, ticks_ms

import micropython
from bq27441 import BQ27441
from machine import I2C, Pin
from mcp23009e import MCP23009E
from mcp23009e.const import (
    MCP23009_BTN_DOWN,
    MCP23009_BTN_LEFT,
    MCP23009_BTN_RIGHT,
    MCP23009_BTN_UP,
    MCP23009_DIR_INPUT,
    MCP23009_I2C_ADDR,
    MCP23009_LOGIC_LOW,
    MCP23009_PULLUP,
)
from pyb import Timer
from steami import Screen
from steami_screen import WHITE

# --- Hardware setup ---

screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

i2c = I2C("I2CINT")
reset_expander = Pin("RST_EXPANDER", Pin.OUT)
mcp = MCP23009E(i2c, address=MCP23009_I2C_ADDR, reset_pin=reset_expander)

fg = BQ27441(i2c)

buzzer_tim = Timer(1, freq=1000)
buzzer_ch = buzzer_tim.channel(4, Timer.PWM, pin=Pin("SPEAKER"))
buzzer_ch.pulse_width_percent(0)

# --- Constants ---

BUTTONS = {
    MCP23009_BTN_UP: "UP",
    MCP23009_BTN_DOWN: "DOWN",
    MCP23009_BTN_LEFT: "LEFT",
    MCP23009_BTN_RIGHT: "RIGHT",
}

ACTION = ["food", "play"]
NEED = ["I'm bored", "I'm hungry"]

IDLE_DISPLAY_MS = 1000
RESPONSE_TIMEOUT_MS = 5000
RESULT_DISPLAY_MS = 1000

# Rows, in 128 px units (scaled with screen.u)
CHARGE_Y = 10
NEED_Y = 20
SPRITE_Y = 64  # centre of the creature
ITEM_Y = 100
ITEM_SPACING = 14

# --- Sprites ---

SPRITE_BASE = [
    [0, 0, 15, 15, 0, 0, 0, 0, 0, 15, 15, 0, 0],
    [0, 15, 15, 15, 15, 0, 0, 0, 15, 15, 15, 15, 0],
    [0, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0],
    [0, 15, 0, 0, 15, 0, 0, 0, 15, 0, 0, 15, 0],
    [15, 0, 0, 0, 0, 15, 15, 15, 0, 0, 0, 0, 15],
    [15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [15, 0, 0, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 15, 0],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 0, 15, 0, 15, 15, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 0, 15, 0, 0, 0, 15, 0, 0, 0, 0],
]

SPRITE_HUNGRY = [
    [0, 0, 15, 15, 0, 0, 0, 0, 0, 15, 15, 0, 0],
    [0, 15, 15, 15, 15, 0, 0, 0, 15, 15, 15, 15, 0],
    [0, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0],
    [0, 15, 0, 0, 15, 0, 0, 0, 15, 0, 0, 15, 0],
    [15, 0, 0, 0, 0, 15, 15, 15, 0, 0, 0, 0, 15],
    [15, 0, 0, 0, 0, 15, 15, 15, 0, 0, 0, 0, 15],
    [0, 15, 0, 0, 0, 15, 15, 15, 0, 0, 0, 15, 0],
    [15, 0, 0, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 15, 0],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 0, 15, 0, 15, 15, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 0, 15, 0, 0, 0, 15, 0, 0, 0, 0],
]

SPRITE_SAD = [
    [0, 0, 15, 15, 0, 0, 0, 0, 0, 15, 15, 0, 0],
    [0, 15, 15, 15, 15, 0, 0, 0, 15, 15, 15, 15, 0],
    [0, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0],
    [0, 15, 0, 15, 15, 0, 0, 0, 15, 15, 0, 15, 0],
    [15, 0, 0, 0, 0, 0, 15, 0, 0, 0, 0, 0, 15],
    [15, 0, 0, 0, 0, 15, 0, 15, 0, 0, 0, 0, 15],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [15, 0, 0, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 15, 0],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 0, 15, 0, 15, 15, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 0, 15, 0, 0, 0, 15, 0, 0, 0, 0],
]

SPRITE_HAPPY = [
    [0, 0, 15, 15, 0, 0, 0, 0, 0, 15, 15, 0, 0],
    [0, 15, 15, 15, 15, 0, 0, 0, 15, 15, 15, 15, 0],
    [0, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0],
    [0, 15, 0, 0, 15, 0, 0, 0, 15, 0, 0, 15, 0],
    [15, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0, 0, 15],
    [15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15],
    [0, 15, 0, 0, 0, 15, 15, 15, 0, 0, 0, 15, 0],
    [15, 0, 0, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 15, 0],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 0, 15, 0, 15, 15, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 0, 15, 0, 0, 0, 15, 0, 0, 0, 0],
]

SPRITE_ANGRY = [
    [0, 0, 15, 15, 0, 0, 0, 0, 0, 15, 15, 0, 0],
    [0, 15, 15, 15, 15, 0, 0, 0, 15, 15, 15, 15, 0],
    [0, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0],
    [0, 15, 0, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0],
    [15, 0, 0, 0, 15, 0, 0, 0, 15, 0, 0, 0, 15],
    [15, 0, 0, 0, 0, 0, 15, 0, 0, 0, 0, 0, 15],
    [0, 15, 0, 0, 0, 15, 0, 15, 0, 0, 0, 15, 0],
    [15, 0, 0, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0],
    [0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 15, 0],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 0, 15, 0, 15, 15, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0, 0, 0],
    [0, 0, 0, 0, 15, 0, 0, 0, 15, 0, 0, 0, 0],
]

SPRITE_DEAD = [
    [0, 0, 0, 0, 0, 0, 15, 15, 15, 15, 15, 15, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 0, 0, 0],
    [0, 0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0],
    [0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0, 15, 0, 15, 0],
    [0, 15, 0, 0, 15, 15, 0, 0, 0, 0, 0, 15, 0, 15, 0, 0, 15],
    [0, 15, 0, 15, 0, 0, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15],
    [0, 15, 0, 15, 0, 0, 0, 0, 0, 0, 15, 0, 15, 0, 15, 0, 15],
    [15, 0, 0, 0, 15, 0, 0, 0, 0, 0, 15, 15, 15, 15, 15, 0, 15],
    [15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 15, 15, 15, 15, 0, 15],
    [15, 0, 0, 0, 0, 0, 0, 0, 0, 15, 15, 15, 15, 15, 0, 15, 0],
    [0, 15, 0, 0, 0, 0, 0, 0, 0, 15, 0, 15, 0, 15, 0, 15, 0],
    [0, 0, 15, 15, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 0, 0],
    [0, 0, 0, 0, 0, 15, 15, 0, 0, 0, 0, 15, 15, 15, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 15, 15, 15, 15, 0, 0, 0, 0, 0, 0],
]

# --- Sounds ---

SOUND = {
    "start": [
        (523, 120),
        (659, 120),
        (784, 120),
        (1047, 400),
    ],
    "hungry": [
        (400, 150),
        (350, 150),
        (300, 300),
    ],
    "bored": [
        (500, 120),
        (650, 120),
        (800, 200),
    ],
    "success": [
        (600, 100),
        (800, 100),
        (1000, 200),
    ],
    "evolution": [
        (600, 120),
        (750, 120),
        (900, 120),
        (1100, 150),
        (1300, 300),
    ],
    "fail": [
        (500, 150),
        (400, 150),
        (300, 400),
    ],
}

# --- Helpers ---


def setup_buttons():
    """Configure all D-PAD buttons as inputs with pull-ups."""
    for pin_number in BUTTONS:
        mcp.setup(pin_number, MCP23009_DIR_INPUT, pullup=MCP23009_PULLUP)


def wait_for_button():
    """Poll D-PAD once and return the pressed button name, or None."""
    for pin_number, name in BUTTONS.items():
        if mcp.get_level(pin_number) == MCP23009_LOGIC_LOW:
            while mcp.get_level(pin_number) == MCP23009_LOGIC_LOW:
                sleep_ms(20)
            return name
    return None


@micropython.native
def draw_character(cy, scale, sprite):
    """Draw a pixel-art sprite centred on the screen, its centre at row cy.

    Each sprite pixel is a square of scale * k px (k = 1 on 128 px, 2 on 240 px).
    """
    block = scale * screen.k
    x0 = screen.width // 2 - len(sprite[0]) * block // 2
    y0 = cy - len(sprite) * block // 2
    for y, row in enumerate(sprite):
        for x, color in enumerate(row):
            if color:
                screen.rect(x0 + x * block, y0 + y * block, block, block, WHITE, fill=True)


def text_centered(text, y):
    """Draw text centred horizontally, its top at row y (128 px units)."""
    char_w = screen.width // screen.max_chars  # 8 px on 128 and on 240
    screen.text(text, at=(screen.width // 2 - len(text) * char_w // 2, screen.u(y)))


def stage_scale(charge):
    """Return the creature's growth stage for a battery charge: 1, 2 or 3.

    The stage is also the sprite scale: the creature grows as the battery drains.
    """
    if charge >= 70:
        return 1
    if charge >= 40:
        return 2
    return 3


def create_screen(selected_index, need, sprite, charge):
    """Render one game frame: sprite, need text, charge and action menu."""
    screen.clear()
    text_centered(need, NEED_Y)
    text_centered(str(charge), CHARGE_Y)

    draw_character(screen.u(SPRITE_Y), stage_scale(charge), sprite)

    for index, label in enumerate(ACTION):
        row_y = ITEM_Y + index * ITEM_SPACING
        prefix = ">" if index == selected_index else " "
        text_centered(prefix + label, row_y)

    screen.show()


def create_game_over_screen():
    """Display the game-over screen."""
    screen.clear()
    text_centered("Game Over", NEED_Y)
    draw_character(screen.u(SPRITE_Y), 3, SPRITE_DEAD)
    screen.show()


def action_check(selected_index, need):
    """Check if the selected action matches the current need."""
    name = ACTION[selected_index]
    return (need == "I'm bored" and name == "play") or (need == "I'm hungry" and name == "food")


def sound_effect(name):
    """Play a short melody from the SOUND dictionary."""
    for freq, duration_ms in SOUND[name]:
        buzzer_tim.freq(freq)
        buzzer_ch.pulse_width_percent(10)
        sleep_ms(duration_ms)
        buzzer_ch.pulse_width_percent(0)
        sleep_ms(30)


# --- Main game loop ---


def main():
    """Run the Tamagotchi game."""
    setup_buttons()
    sound_effect("start")
    is_alive = True
    previous_stage = stage_scale(fg.state_of_charge())

    try:
        while is_alive:
            selected_index = 0
            charge = fg.state_of_charge()

            # Evolution: the growth stage changed (up as the battery drains,
            # down if it charges)
            stage = stage_scale(charge)
            if stage != previous_stage:
                sound_effect("evolution")
                previous_stage = stage

            # Idle phase
            create_screen(selected_index, " ", SPRITE_BASE, charge)
            sleep_ms(IDLE_DISPLAY_MS)

            # Need phase
            need = random.choice(NEED)
            if need == "I'm bored":
                sprite = SPRITE_SAD
                sound_effect("bored")
            else:
                sprite = SPRITE_HUNGRY
                sound_effect("hungry")

            create_screen(selected_index, need, sprite, charge)

            # Response phase
            start = ticks_ms()
            win = None

            while True:
                elapsed = ticks_diff(ticks_ms(), start)
                if elapsed >= RESPONSE_TIMEOUT_MS:
                    break

                button = wait_for_button()
                if button == "UP":
                    selected_index = (selected_index - 1) % len(ACTION)
                    create_screen(selected_index, need, sprite, charge)
                elif button == "DOWN":
                    selected_index = (selected_index + 1) % len(ACTION)
                    create_screen(selected_index, need, sprite, charge)
                elif button == "LEFT":
                    win = action_check(selected_index, need)
                    break
                sleep_ms(20)

            # Result phase
            if win:
                create_screen(selected_index, need, SPRITE_HAPPY, charge)
                sound_effect("success")
            else:
                create_screen(selected_index, need, SPRITE_ANGRY, charge)
                sound_effect("fail")
            sleep_ms(RESULT_DISPLAY_MS)

            if charge < 10:
                is_alive = False
                sound_effect("evolution")
                create_game_over_screen()
    finally:
        buzzer_ch.pulse_width_percent(0)


main()
