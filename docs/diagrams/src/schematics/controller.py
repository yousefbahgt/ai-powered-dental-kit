"""Sheet 1: Arduino Mega, operator inputs, HC-05 and LCD."""
import schemdraw
import schemdraw.elements as elm
from schemdraw.elements import IcPin

NAVY = "#1F3A5F"
GREY = "#5F6B7A"
STEEL = "#2E5C8A"
schemdraw.config(fontsize=16, font="DejaVu Sans", lw=1.6)


with schemdraw.Drawing(file="s1_raw.png", dpi=200, show=False) as d:
    d.config(unit=1.8)
    U1 = elm.Ic(pins=[
        IcPin(name="D2", side="left"), IcPin(name="D4", side="left"), IcPin(name="D7", side="left"),
        IcPin(name="D8", side="left"), IcPin(name="D10", side="left"),
        IcPin(name="D3 D5 D6 D9 D11", anchorname="OUT", side="right"),
        IcPin(name="SCL / D21", anchorname="SCL", side="right"),
        IcPin(name="SDA / D20", anchorname="SDA", side="right"),
        IcPin(name="RX1 / D19", anchorname="RX1", side="right"),
        IcPin(name="TX1 / D18", anchorname="TX1", side="right"),
        IcPin(name="5V", side="top"), IcPin(name="GND", side="bottom"),
    ], edgepadW=4.2, edgepadH=1.0, pinspacing=1.6, leadlen=0.8, label="", color=NAVY).right().at((0, 0))
    d += U1
    d += elm.Label().at((U1.center[0] - 0.6, U1.center[1] + 0.8)).label("U1\nArduino Mega 2560", fontsize=17, color=NAVY)

    # inputs: contact to GND, internal pull-up enabled in firmware
    for pin, name in [("D10", "S5  Waste float"), ("D8", "S4  LED button"), ("D7", "S3  Water float"),
                                     ("D4", "S2  Suction button"), ("D2", "S1  Foot pedal")]:
        d += elm.Line().left(0.6).at(getattr(U1, pin))
        d += elm.Switch().left().label(name, loc="top", fontsize=14)
        d += elm.Line().left(0.3)
        d += elm.Ground().right()
    d += elm.Label().at((U1.D2[0] - 2.4, U1.D2[1] - 1.15)).label("pull-ups: INPUT_PULLUP (internal)", fontsize=13, color=GREY)

    # supply
    d += elm.Line().up(0.7).at(getattr(U1, "5V"))
    d += elm.Vdd().label("+5 V  (USB)", fontsize=14)
    d += elm.Line().down(0.5).at(U1.GND)
    d += elm.Ground()

    # U2 HC-05
    U2 = elm.Ic(pins=[IcPin(name="TXD", side="left"), IcPin(name="RXD", side="left")],
                edgepadW=2.6, edgepadH=0.35, pinspacing=1.6, leadlen=0.6, label="", color=NAVY).right()
    d += U2.anchor("RXD").at((U1.TX1[0] + 6.2, U1.TX1[1]))
    d += elm.Label().at((U2.center[0] + 0.5, U2.center[1])).label("U2  HC-05\nVCC +5 V", fontsize=14, color=NAVY)
    d += elm.Resistor().right(2.2).at(U1.TX1).label("R1 1 kΩ", fontsize=13)
    n = d.here
    d += elm.Dot()
    d += elm.Line().tox(U2.RXD)
    d += elm.Resistor().up(1.5).at(n).label("R2 2 kΩ", loc="bottom", fontsize=13)
    d += elm.Line().up(0.25)
    d += elm.Label().label("GND", loc="top", fontsize=13)
    d += elm.Wire("-|").at(U1.RX1).to(U2.TXD)

    # U3 LCD
    U3 = elm.Ic(pins=[IcPin(name="SCL", side="left"), IcPin(name="SDA", side="left")],
                edgepadW=2.6, edgepadH=0.35, pinspacing=1.6, leadlen=0.6, label="", color=NAVY).right()
    d += U3.anchor("SDA").at((U1.SDA[0] + 6.2, U1.SDA[1]))
    d += elm.Label().at((U3.center[0] + 0.5, U3.center[1])).label("U3  LCD 16x2\nI2C 0x27, +5 V", fontsize=14, color=NAVY)
    d += elm.Line().at(U1.SDA).to(U3.SDA)
    d += elm.Line().at(U1.SCL).to(U3.SCL)

    # gate outputs
    d += elm.Line().right(3.6).at(U1.OUT)
    d += elm.Arrow().right(1.4).label("to Q1 to Q5 gates\n(sheet 2)", loc="bottom", fontsize=13, color=STEEL)
