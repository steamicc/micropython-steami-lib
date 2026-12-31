"""Presence of the external sensors of the hardware scenarios.

A scenario with ``external: true`` tests a sensor that is not on the board but
plugged into its Qwiic port. Without the sensor, its hardware tests are
skipped: a full run on a board alone stays green.
"""


def skip_reason(scenario, bridge, found):
    """Return why a hardware test is skipped, or None when the sensor answers.

    found keeps the result per bus and address, so that a run looks once.
    """
    if not scenario.get("external"):
        return None
    bus = scenario["i2c"]["id"]
    address = scenario["i2c_address"]
    if (bus, address) not in found:
        script = f"from machine import I2C\nresult = {address} in I2C({bus}).scan()\n"
        found[bus, address] = bridge.run_raw_script(script)
    if found[bus, address]:
        return None
    return f"no {scenario['driver']} at 0x{address:02X} on I2C({bus})"
