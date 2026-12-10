"""Send messages between STeaMi boards over BLE and print the ones received.

Works on every release with the BLE HCI Layer wireless stack installed. Run
it on two boards or more. Each board shows its radio name (STeaMi- and the
end of its address) on the screen and in the console, then shows a small
radio icon at the top of the screen while a message goes out or comes in.
Press A to send ("ping", n) with n going up by one; every message received
is printed with its sender. Press Ctrl-C to stop.

A message of 22 bytes or less takes about 0.6 s to send, and the board hears
nothing while it sends. Boards in different groups do not hear each other:
change GROUP (0 to 255) on some of them to try.
"""

from time import sleep_ms

from steami import Buttons, Radio, Screen

GROUP = 0

# Create and begin() the Screen first: the radio takes RAM from the heap.
screen = Screen()
screen.begin()
buttons = Buttons()
buttons.begin()
radio = Radio()
if not radio.begin():
    print("No radio:", radio.error())
    raise SystemExit

radio.set_group(GROUP)
radio.show_activity(screen)
radio.listen()

print("This board:", radio.name(), "- group", GROUP)
screen.clear()
screen.title(radio.name())
screen.subtitle("A: send")
screen.show()

count = 0
try:
    while True:
        if buttons.was_pressed("A"):
            count += 1
            print("Sending ping", count)
            radio.send_value("ping", count)
        message = radio.receive()
        while message:
            kind, name, value, sender = message
            print("From", sender, ":", value if name is None else (name, value))
            message = radio.receive()
        sleep_ms(10)
except KeyboardInterrupt:
    pass
finally:
    radio.end()
