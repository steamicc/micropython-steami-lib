"""Board check of the radio messages, on three STeaMi boards (not run in CI).

Run the same file on three boards at once, with ROLE changed on each:

  A  client: sends 10 requests of 60 bytes, each waits for the answer of B
  B  server: answers every request with a message of 60 bytes
  C  eavesdropper: counts every message of the group it hears (A and B)

Each board shows its radio name on the screen at start. Run it from the
repository root with the library sources mounted, so that the new code is
used instead of the frozen modules:

  mpremote connect <port> mount lib/steami run tests/manual/radio_messages_board.py

(edit ROLE and GROUP first, or copy the file). Expected: A reports
"RESULTAT A 10/10" with a median under 4000 ms; C reports 20/20.
With GROUP = 2 on C only (C sending, see SEND_ONLY), A and B must hear
nothing from C.
"""

import sys

# The firmware freezes an older steami: forget it, and look in the mounted
# lib/steami (/remote) first, so that the sources under test are the ones used.
for name in [k for k in sys.modules if k == "steami" or k.startswith("steami.")]:
    del sys.modules[name]
sys.path.insert(0, "/remote")

from time import sleep_ms, ticks_diff, ticks_ms  # noqa: E402

from steami import Radio, Screen  # noqa: E402

ROLE = "A"  # "A", "B" or "C"
GROUP = 1
TRIALS = 10
SIZE = 60  # bytes of text per message
TIMEOUT = 20000
# B waits for A to finish its message (3 frames x 3 rounds x 200 ms = 1.8 s):
# A hears nothing while it sends, so an earlier reply would be lost.
ANSWER_DELAY = 1500
IDLE_END = 40000  # B and C stop after this long without a message
SEND_ONLY = False  # C only: send in GROUP and print what it hears

screen = Screen()
screen.begin()
radio = Radio()
if not radio.begin():
    print("No radio:", radio.error())
    raise SystemExit
radio.set_group(GROUP)
radio.listen()

print(
    "ROLE", ROLE, "GROUP", GROUP, "NAME", radio.name(), "send_value", hasattr(radio, "send_value")
)
screen.clear()
screen.title(radio.name())
screen.value(ROLE)
screen.subtitle("group " + str(GROUP))
screen.show()


def text(prefix, n):
    return (prefix + "%02d-" % n + "x" * SIZE)[:SIZE]


def wait_for(prefix, timeout):
    """Wait for a message that starts with prefix; return it or None."""
    t0 = ticks_ms()
    while ticks_diff(ticks_ms(), t0) < timeout:
        message = radio.receive()
        if message:
            if message[2].startswith(prefix):
                return message
            print("other", message[3], message[2][:8])
        else:
            sleep_ms(10)
    return None


if ROLE == "A":
    ok = 0
    times = []
    for trial in range(TRIALS):
        t0 = ticks_ms()
        radio.send(text("REQ", trial))
        answer = wait_for("RSP%02d" % trial, TIMEOUT)
        elapsed = ticks_diff(ticks_ms(), t0) if answer else None
        print("trial", trial, "round trip ms", elapsed)
        if answer:
            ok += 1
            times.append(elapsed)
        sleep_ms(500)
    times.sort()
    print(
        "RESULTAT A",
        "%d/%d" % (ok, TRIALS),
        "median",
        times[len(times) // 2] if times else None,
        "max",
        times[-1] if times else None,
    )
elif ROLE == "B":
    count = 0
    t_end = ticks_ms()
    while ticks_diff(ticks_ms(), t_end) < IDLE_END:
        message = radio.receive()
        if not message:
            sleep_ms(10)
            continue
        count += 1
        t_end = ticks_ms()
        kind, name, value, sender = message
        print("heard", sender, value[:8], "len", len(value))
        if value.startswith("REQ"):
            sleep_ms(ANSWER_DELAY)
            radio.send(text("RSP", int(value[3:5])))
    print("RESULTAT B", "heard", count)
elif SEND_ONLY:
    # C sends 10 messages in its own group, and counts what it hears there.
    heard = 0
    for n in range(TRIALS):
        radio.send(text("OUT", n))
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < 1500:
            message = radio.receive()
            if message:
                heard += 1
                print("heard", message[3], message[2][:8])
            else:
                sleep_ms(10)
    print("RESULTAT C sent", TRIALS, "heard", heard)
else:
    count = 0
    t_end = ticks_ms()
    while ticks_diff(ticks_ms(), t_end) < IDLE_END:
        message = radio.receive()
        if not message:
            sleep_ms(10)
            continue
        count += 1
        t_end = ticks_ms()
        print("heard", message[3], message[2][:8], "len", len(message[2]), "total", count)
    print("RESULTAT C", "heard", count)
radio.end()
