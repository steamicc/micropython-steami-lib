"""Buzzer: tone() and no_tone(), as Arduino tone() and noTone().

The buzzer is on SPEAKER (PA11), driven by hardware PWM on Timer 1 channel 4.
The timer is created on first use. A timed tone stops by itself through a
one-shot soft timer, so tone() never blocks.

A soft timer callback is scheduled (mp_sched_schedule), not run in the
interrupt: deinit() cannot take back a callback already queued. The stop
callback therefore checks that its timer is still the pending stop, so a late
stop of an older tone never silences a newer one (as Arduino tone(), a new
tone replaces the previous one and its duration).
"""

_timer = None
_channel = None
_stop = None


def _cancel():
    # Clear _stop before any jump: a stop callback run at the jump then sees
    # None and does nothing, instead of clearing _stop under our feet.
    global _stop
    s = _stop
    _stop = None
    if s is not None:
        s.deinit()


def _expire(t):
    if t is _stop:
        no_tone()


def no_tone() -> None:
    """Silence the buzzer and cancel a pending timed stop."""
    _cancel()
    if _channel is not None:
        _channel.pulse_width_percent(0)


def tone(frequency: float, duration_ms: int = 0) -> None:
    """Play a square wave of frequency Hz on the buzzer.

    With duration_ms > 0, the tone stops by itself after that time, without
    blocking. A decimal duration (100 / 2, for example) is rounded down, as
    Arduino does. A frequency of 0 or less silences the buzzer.
    """
    global _timer, _channel, _stop
    # Convert before touching the buzzer: machine.Timer takes an integer
    # period, and an error after pulse_width_percent() would leave it sounding.
    duration_ms = int(duration_ms)
    if frequency <= 0:
        no_tone()
        return
    _cancel()
    if _timer is None:
        from pyb import Pin, Timer

        _timer = Timer(1, freq=frequency)
        _channel = _timer.channel(4, Timer.PWM, pin=Pin("SPEAKER"))
    else:
        _timer.freq(frequency)
    _channel.pulse_width_percent(50)
    if duration_ms > 0:
        from machine import Timer

        _stop = Timer(-1, mode=Timer.ONE_SHOT, period=duration_ms, callback=_expire)
