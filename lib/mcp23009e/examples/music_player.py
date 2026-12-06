"""
Music player example using the MCP23009E D-PAD and the board buzzer.

Each D-PAD button plays a different 8-bit melody:

UP    -> Tetris
DOWN  -> Mario
LEFT  -> Zelda
RIGHT -> Pokemon

Each note is played with steami.tone(), which stops it by itself after its
duration; the next note starts after 1.3 times that duration, so the notes
are separated by a short silence. A frequency of 0 is a rest.
Ctrl+C stops the player and silences the buzzer.
"""

from time import sleep_ms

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
from steami import no_tone, tone

# Note frequencies (Hz)
NOTE_E4 = 330
NOTE_F4 = 349
NOTE_G4 = 392
NOTE_A4 = 440
NOTE_B4 = 494
NOTE_C5 = 523
NOTE_D5 = 587
NOTE_E5 = 659
NOTE_F5 = 698
NOTE_G5 = 784

# Melodies as (frequency, duration in ms) pairs; 0 Hz is a rest
TETRIS = (
    (NOTE_E5, 200), (NOTE_B4, 100), (NOTE_C5, 100), (NOTE_D5, 200),
    (NOTE_C5, 100), (NOTE_B4, 100), (NOTE_A4, 200), (NOTE_A4, 100),
    (NOTE_C5, 100), (NOTE_E5, 200), (NOTE_D5, 100), (NOTE_C5, 100),
    (NOTE_B4, 150), (NOTE_C5, 100), (NOTE_D5, 200), (NOTE_E5, 200),
    (NOTE_C5, 200), (NOTE_A4, 200), (NOTE_A4, 400),
)

MARIO = (
    (NOTE_E5, 150), (NOTE_E5, 150), (0, 150), (NOTE_E5, 150),
    (0, 150), (NOTE_C5, 150), (NOTE_E5, 150), (0, 150),
    (NOTE_G5, 300), (0, 300), (NOTE_G4, 300), (0, 300),
)

ZELDA = (
    (NOTE_A4, 300), (NOTE_F4, 300), (NOTE_C5, 400), (NOTE_A4, 300),
    (NOTE_F4, 300), (NOTE_C5, 400), (NOTE_A4, 200), (NOTE_G4, 200),
    (NOTE_E4, 600),
)

POKEMON = (
    (NOTE_D5, 200), (NOTE_D5, 200), (NOTE_D5, 200), (NOTE_G4, 400),
    (NOTE_D5, 200), (NOTE_C5, 200), (NOTE_B4, 200), (NOTE_A4, 400),
    (NOTE_G4, 200), (NOTE_D5, 200), (NOTE_E5, 200), (NOTE_F5, 200),
    (NOTE_G4, 600),
)

# D-PAD button -> melody, checked in this order (by GPIO number: RIGHT,
# DOWN, LEFT, UP): when several buttons are held, the first one wins.
MELODIES = (
    (MCP23009_BTN_RIGHT, POKEMON),
    (MCP23009_BTN_DOWN, MARIO),
    (MCP23009_BTN_LEFT, ZELDA),
    (MCP23009_BTN_UP, TETRIS),
)

# I2C and expander setup
i2c = I2C("I2CINT")
reset_expander = Pin("RST_EXPANDER", Pin.OUT)
mcp = MCP23009E(i2c, address=MCP23009_I2C_ADDR, reset_pin=reset_expander)


def setup_buttons():
    """Configure the D-PAD buttons as MCP23009E inputs with pull-ups."""
    for pin_number, _melody in MELODIES:
        mcp.setup(pin_number, MCP23009_DIR_INPUT, pullup=MCP23009_PULLUP)


def play(melody):
    """Play a melody note by note, blocking until its end."""
    for frequency, duration_ms in melody:
        tone(frequency, duration_ms)  # stops by itself; 0 Hz is silent
        sleep_ms(duration_ms * 13 // 10)
        no_tone()


def music_player():
    """Main loop: play the melody of the first pressed button."""
    try:
        setup_buttons()
    except OSError:
        print("The MCP23009E expander (I2C 0x20) did not answer.")
        return

    print("MusicPlayer — UP: Tetris, DOWN: Mario, LEFT: Zelda, RIGHT: Pokemon.")

    try:
        while True:
            for pin_number, melody in MELODIES:
                if mcp.get_level(pin_number) == MCP23009_LOGIC_LOW:
                    play(melody)
                    break
            sleep_ms(100)
    except KeyboardInterrupt:
        print("\nMusic player stopped.")
    finally:
        no_tone()


music_player()
