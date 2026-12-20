# Firmware (Arduino Mega 2560)

`dental_unit/dental_unit.ino` runs the kit: it reads the operator inputs and tank sensors, accepts commands from USB and Bluetooth, enforces the interlocks and reports the state once per second.

![Firmware flowcharts](../docs/diagrams/fw_cmd.png)

## Build and upload

**Arduino IDE**

1. Install the board package *Arduino AVR Boards*.
2. Install the library **LiquidCrystal I2C** (Frank de Brabander) from the Library Manager.
3. Open `dental_unit/dental_unit.ino`, select **Arduino Mega or Mega 2560**, pick the COM port and upload.

**arduino-cli**

```bash
arduino-cli core install arduino:avr
arduino-cli lib install "LiquidCrystal I2C"
arduino-cli compile --fqbn arduino:avr:mega firmware/dental_unit
arduino-cli upload  --fqbn arduino:avr:mega -p COM3 firmware/dental_unit
```

Disconnect the HC-05 TX line from RX1 if an upload over USB fails, then reconnect it.

## Behaviour

| Item | Value |
| --- | --- |
| Serial ports | `Serial` (USB) and `Serial1` (HC-05), both 9600 baud |
| Telemetry | One `STAT,...` line per second on both ports, plus one after every command |
| LCD refresh | 500 ms (water and waste tank states) |
| Curing LED | Switches off after 20 s |
| Button debounce | 40 ms, falling edge |
| Command buffer | 30 characters per port |
| Start-up | Every output forced off before the ports open |

The full command set and the status line are documented in [`docs/protocol.md`](../docs/protocol.md), and the pin map in [`docs/hardware.md`](../docs/hardware.md).

## Quick test without the app

Open the Serial Monitor at 9600 baud with *Newline* line ending and type `H`, `S1`, `D:100`, `OFF`. Or use the CLI:

```bash
pip install pyserial
python tools/kitctl.py --port COM3 status
python tools/kitctl.py --port COM3 send S1
python tools/kitctl.py --port COM3 monitor
```
