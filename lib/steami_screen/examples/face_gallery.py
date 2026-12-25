"""
Cycle through the 16 built-in faces.
"""

from time import sleep_ms

from steami import Screen

# --- Display setup ---
screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

faces = [
    ("happy", "HAPPY"),
    ("sad", "SAD"),
    ("surprised", "SURPRISED"),
    ("sleeping", "SLEEPING"),
    ("angry", "ANGRY"),
    ("love", "LOVE"),
    ("skull", "SKULL"),
    ("neutral", "NEUTRAL"),
    ("wink", "WINK"),
    ("joy", "JOY"),
    ("silly", "SILLY"),
    ("confused", "CONFUSED"),
    ("cool", "COOL"),
    ("yes", "YES"),
    ("no", "NO"),
    ("heart", "HEART"),
]

compact = True

while True:
    compact = not compact
    for expression, label in faces:
        screen.clear()
        screen.face(expression, compact=compact)
        screen.show()
        print("Showing face:", label, "Compact:", compact)
        sleep_ms(1000)
