# Hardware

![Inside the case](images/hardware/bag_annotated.jpg)

## Bill of materials

| # | Component | Specification | Function |
| --- | --- | --- | --- |
| 1 | Microcontroller | Arduino Mega 2560 | Runs the firmware |
| 2 | Bluetooth module | HC-05 on Serial1, 9600 baud | Link to the Android app |
| 3 | Power supply | 12 V DC, 20 A, switched-mode | Supplies all 12 V loads |
| 4 | Water pump | 12 V DC | Water spray |
| 5 | Air pump | 12 V DC | Air for drying |
| 6 | Vacuum pump | 12 V DC | Suction into the waste tank |
| 7 | Dental micromotor | Ready-made, PWM speed control | Rotary instrument |
| 8 | Curing LED | 3 W high-power blue LED | Light curing of composite |
| 9 | Driver stages | MOSFET modules (logic-level), flyback diode on the motor | Switch the 12 V loads |
| 10 | Level sensors | 2 float switches | Clean-water and waste tank state |
| 11 | Tanks | 600 ml clean water, 600 ml waste | Fluid storage |
| 12 | Operator inputs | Foot pedal, suction button, LED button | Local control |
| 13 | Display | LCD 16x2 with I2C backpack (address 0x27) | Tank states |
| 14 | Camera | 5 mm endoscope, USB Type-C, waterproof, 5 m semi-rigid cable | Intraoral images |
| 15 | Protection | Fuse, main switch, emergency stop, one switch per pump | Electrical safety |

## Pin map (Arduino Mega 2560)

All inputs use `INPUT_PULLUP`, so an active button or float switch reads `LOW`.

| Pin | Signal | Direction | Notes |
| --- | --- | --- | --- |
| D2 | Foot pedal | Input | LOW = pressed; drives water and air together |
| D3 | Vacuum pump MOSFET | Output | Suction |
| D4 | Suction button | Input | Toggles suction |
| D5 | Water pump MOSFET | Output | Water |
| D6 | Air pump MOSFET | Output | Air |
| D7 | Clean-water float | Input | LOW = tank full |
| D8 | LED button | Input | Toggles the curing LED |
| D9 | Curing LED driver | Output | Off after 20 s |
| D10 | Waste float | Input | LOW = tank full |
| D11 | Micromotor PWM | Output (PWM, ~490 Hz) | Duty 0 to 255 |
| D18 / D19 | TX1 / RX1 to HC-05 | Serial | 9600 baud |
| SDA / SCL (D20 / D21) | LCD backpack | I2C | Address 0x27 |
| USB | Serial0 | Serial | PC dashboard and 5 V supply |

## Block diagram

![System block diagram](diagrams/system_block_diagram.png)

## Power

![Power distribution](diagrams/power.png)

- Mains feeds the 12 V supply, then the fuse, the main switch and the emergency stop, then the 12 V distribution point.
- The emergency stop is in the 12 V line itself, so it stops every load without relying on the firmware.
- Each pump also has its own switch in series with its MOSFET stage.
- The Mega and the HC-05 take 5 V from a separate USB connection.
- **The 12 V ground and the Arduino ground must be joined at one point.** The MOSFET gates are driven from the Mega, and without a common reference they switch unreliably.

## Fluid paths

![Fluid paths](diagrams/fluid.png)

The clean-water float works as a low-level guard: the water pump only runs while the float reads full, so the pump never runs dry. The waste float stops suction when the waste tank is full.

## Safety layers

![Safety layers](diagrams/safety.png)

## Assembly notes

- The prototype uses a solderless breadboard for the driver stages and signal wiring. Moving every circuit to a PCB is the first item on the roadmap.
- The HC-05 RX pin is a 3.3 V input. Feed it from the Mega TX1 through a voltage divider (for example 1 kΩ / 2 kΩ).
- Keep the pump and motor wires twisted and away from the signal lines.
