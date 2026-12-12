"""
scroll_text.py
Scroll a long text across the middle of the screen, like the micro:bit's
display.scroll(), then again in another colour and faster.
"""

from time import sleep_ms

from steami import Screen

# --- Display setup ---
screen = Screen()
screen.begin()  # allocate the frame buffer early in the program
screen.clear()
screen.show()  # scroll() only updates the text band

# --- Demo loop ---
while True:
    screen.scroll("Hello STeaMi, this text scrolls across the screen")
    sleep_ms(500)

    screen.scroll("Faster, in green", delay_ms=30, color=(0, 255, 0))
    sleep_ms(500)
