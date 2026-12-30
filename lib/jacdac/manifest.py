metadata(
    description="Client of the Jacdac modules: the base, without the drivers of the modules",
    version="0.97.0",
)

# The driver of each module (jacdac_slider, jacdac_rgbring...) is installed on
# the board when a program needs it (package.json).
module("jacdac.py")
module("jacdac_byteport.py")
module("jacdac_choose.py")
module("jacdac_devices.py")
module("jacdac_native.py")
module("jacdac_port_stm32wb.py")
module("jacdac_sensor.py")
c_module("cmod")
