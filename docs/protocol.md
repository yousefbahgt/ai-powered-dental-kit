# Serial protocol

The Android app, the PC dashboard and `tools/kitctl.py` all talk to the Arduino Mega with the same plain-text protocol. The Mega listens on two ports at once:

| Port | Physical link | Baud | Used by |
| --- | --- | --- | --- |
| `Serial` (Serial0) | USB | 9600 | PC dashboard, `kitctl.py`, Arduino Serial Monitor |
| `Serial1` (pins 18/19) | HC-05 Bluetooth (SPP) | 9600 | Android app |

![Command and telemetry flow](diagrams/comm.png)

## Commands

A command is a short ASCII line ended by `\n` or `\r`. The firmware trims it and converts it to upper case, so `w1`, `W1` and ` W1 ` are the same. Lines longer than 30 characters are dropped.

| Command | Effect |
| --- | --- |
| `W1` / `W0` | Water request on / off |
| `A1` / `A0` | Air on / off |
| `B1` / `B0` | Water and air together on / off |
| `S1` / `S0` | Suction on / off |
| `L1` / `L0` | Curing LED on (starts the 20 s timer) / off |
| `D:n` | Micromotor PWM duty, `n` = 0 to 255 (clamped) |
| `OFF` | Every output off and every request cleared |
| `Q` | Re-apply the outputs and reply with a status line |
| `H` | Reply with a status line, change nothing |

Every command is answered with one status line on the port that sent it. Unknown text changes nothing but still gets a status reply.

## Status line (telemetry)

The unit also sends a status line on **both** ports once per second and after every local change (buttons, curing timeout):

```text
STAT,WATER=0,AIR=0,SUCTION=1,DRILL=120,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0
```

| Field | Values | Meaning |
| --- | --- | --- |
| `WATER`, `AIR`, `SUCTION` | 0 / 1 | Real output state **after** the interlocks, read back from the pins |
| `DRILL` | 0 to 255 | Current micromotor PWM duty |
| `LED` | 0 / 1 | Curing LED state |
| `WATER_FLOAT` | 1 = clean-water tank full, 0 = level low | Water is blocked while this is 0 |
| `WASTE_FLOAT` | **0 = waste tank full**, 1 = not full | Suction is blocked while this is 0 |
| `PEDAL` | 0 / 1 | Foot pedal pressed |

`WASTE_FLOAT` uses an inverted convention on purpose, to stay compatible with the first version of the app.

## Interlocks

![Interlock logic](diagrams/logic.png)

| Output | On when |
| --- | --- |
| Water pump | (pedal OR water requested) AND clean-water tank full |
| Air pump | pedal OR air requested |
| Vacuum pump | suction requested AND waste tank not full |
| Curing LED | requested AND on for less than 20 s |
| Micromotor | duty from the last `D:n` |

The outputs are recomputed on every pass of the main loop, so a sensor change takes effect within one cycle even if no command arrives.

## Example session

```text
> H
STAT,WATER=0,AIR=0,SUCTION=0,DRILL=0,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0
> S1
STAT,WATER=0,AIR=0,SUCTION=1,DRILL=0,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0
> D:120
STAT,WATER=0,AIR=0,SUCTION=1,DRILL=120,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0
> OFF
STAT,WATER=0,AIR=0,SUCTION=0,DRILL=0,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0
```

## Known gap

There is no link-loss failsafe yet: if the Bluetooth link drops while an output is on, the output stays on until the emergency stop is pressed or `OFF` arrives from another port. The planned fix is a heartbeat from the app every second and an automatic `OFF` in the firmware after 2 to 3 s of silence.
