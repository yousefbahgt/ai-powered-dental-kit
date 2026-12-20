<div align="center">

# AI-Powered Dental Kit

**A portable dental unit with intraoral imaging and AI-based caries screening**

[![Tests](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/tests.yml)
[![Docs](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/docs.yml/badge.svg)](https://yousefbahgt.github.io/ai-powered-dental-kit/)
[![Firmware](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/firmware.yml/badge.svg)](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/firmware.yml)
[![Android](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/android.yml/badge.svg)](https://github.com/yousefbahgt/ai-powered-dental-kit/actions/workflows/android.yml)
![Arduino Mega](https://img.shields.io/badge/MCU-Arduino%20Mega%202560-00979D?logo=arduino&logoColor=white)
![Kotlin](https://img.shields.io/badge/Android-Kotlin%20%7C%20Compose-7F52FF?logo=kotlin&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![YOLO11](https://img.shields.io/badge/AI-YOLO11-111F68)
![License](https://img.shields.io/badge/License-MIT-blue)

<img src="docs/images/hardware/bag_annotated.jpg" width="820" alt="Inside the AI-Powered Dental Kit">

Medical Engineering project, Department of Electronics and Communications Engineering,<br>
Obour High Institute of Engineering and Technology

[Documentation site](https://yousefbahgt.github.io/ai-powered-dental-kit/) · [Report (PDF)](docs/report/AI-Powered_Dental_Kit_Report.pdf) · [Hardware](docs/hardware.md) · [Protocol](docs/protocol.md) · [AI](ai/README.md)

</div>

---

## Overview

A dental chair supplies water, air, suction, a rotary instrument and a curing light, but it is fixed to the clinic. Students have few chances to practise outside lab hours, and outreach teams in schools, convoys and villages usually work without it. Early caries are also easy to miss during a quick visual check.

This kit puts the main functions of a dental chair in one carry case and adds an AI screening step:

- **Dental functions:** water, air, suction, a dental micromotor with PWM speed control and a 3 W blue curing LED, all driven by an Arduino Mega 2560 through MOSFET stages.
- **Safety:** tank interlocks (no water when the clean tank is low, no suction when the waste tank is full), a 20 s curing timer, a fuse, a main switch, an emergency stop and a switch per pump.
- **Three ways to operate it:** an Android app over Bluetooth, a PC dashboard over USB, and a foot pedal plus buttons on the case.
- **AI screening:** a 5 mm USB endoscope captures intraoral images, a YOLO11 detector marks visible caries with low / medium / high levels, and the findings are placed on a six-region dental chart.

> **Screening aid, not a diagnosis.** Every AI finding has to be confirmed by a dentist. This is a student prototype, not a certified medical device.

## System architecture

<p align="center"><img src="docs/diagrams/system_block_diagram.png" width="900" alt="System block diagram"></p>

| Block | Content |
| --- | --- |
| Power | Mains, 12 V / 20 A supply, fuse, main switch, emergency stop, 12 V bus. The logic runs from a separate USB 5 V. |
| Control | Arduino Mega 2560, HC-05 Bluetooth, two float switches, I2C LCD |
| Actuators | Water pump, air pump, vacuum pump, curing LED, micromotor (all 12 V, MOSFET-switched) |
| Interfaces | Android app (Bluetooth SPP), PC dashboard (Flask over USB serial), local controls |
| Imaging and AI | USB endoscope, YOLO11 caries detector served with Gradio |

More diagrams: [power](docs/diagrams/power.png) · [fluid paths](docs/diagrams/fluid.png) · [safety layers](docs/diagrams/safety.png) · [session workflow](docs/diagrams/workflow.png) · [firmware flow](docs/diagrams/fw_cmd.png) · [app flow](docs/diagrams/app.png) · [dashboard](docs/diagrams/pcdash.png) · [AI pipeline](docs/diagrams/ai_flow.png)

## Repository layout

```text
ai-powered-dental-kit/
├── firmware/        Arduino Mega firmware (commands, interlocks, timers, telemetry)
├── android/         Android app, Kotlin + Jetpack Compose
├── dashboard/       PC dashboard (Flask, OpenCV, SQLite)
├── ai/              dentalai package: data audit, training, thresholds, screening app, evaluation
├── tools/           kitctl.py, a serial CLI for bench tests
└── docs/            report, hardware, protocol, diagrams, images
```

## Quick start

**1. Firmware**

```bash
arduino-cli core install arduino:avr
arduino-cli lib install "LiquidCrystal I2C"
arduino-cli compile --fqbn arduino:avr:mega firmware/dental_unit
arduino-cli upload  --fqbn arduino:avr:mega -p COM3 firmware/dental_unit
```

**2. Check the unit from a PC**

```bash
pip install pyserial
python tools/kitctl.py --port COM3 status
python tools/kitctl.py --port COM3 send S1
```

**3. PC dashboard**

```bash
cd dashboard && pip install -r requirements.txt && python app.py
```

Open http://127.0.0.1:5000, pick the COM port and connect. On Windows, `start_dashboard.bat` does all of this. Details in [`dashboard/README.md`](dashboard/README.md).

**4. Android app**

```bash
cd android && ./gradlew assembleDebug
```

Pair the phone with the HC-05, open the app and press **CONNECT**. Details in [`android/README.md`](android/README.md).

**5. AI screening**

```bash
cd ai && pip install -e ".[app,train]"
python scripts/colab_chart_app.py      # needs the trained weights, see ai/README.md
```

Paste the printed `*.gradio.live` link into the **AI** tab of the app or open it in any browser.

## Communication protocol

All interfaces share one plain-text protocol at 9600 baud.

| Command | Effect | | Command | Effect |
| --- | --- | --- | --- | --- |
| `W1` / `W0` | Water on / off | | `L1` / `L0` | Curing LED on (20 s) / off |
| `A1` / `A0` | Air on / off | | `D:n` | Micromotor PWM, 0 to 255 |
| `B1` / `B0` | Water + air on / off | | `OFF` | Everything off |
| `S1` / `S0` | Suction on / off | | `Q` / `H` | Status (refresh / read only) |

The unit answers every command and also sends a status line every second:

```text
STAT,WATER=0,AIR=0,SUCTION=1,DRILL=120,LED=0,WATER_FLOAT=1,WASTE_FLOAT=1,PEDAL=0
```

The full specification is in [`docs/protocol.md`](docs/protocol.md).

## Interfaces

**Android app**

<p align="center"><img src="docs/images/app/app_1.jpg" width="640" alt="Dashboard, control and monitor pages"> <img src="docs/images/app/app_2.jpg" width="420" alt="Control page and AI tab"></p>

**PC dashboard** (Flask + SQLite, with the USB endoscope view)

<p align="center"><img src="docs/images/dashboard/pc_overview.jpg" width="860" alt="PC dashboard overview"></p>

| Hand tools | Alarms and events |
| --- | --- |
| <img src="docs/images/dashboard/pc_tools.jpg" alt="Hand tools page"> | <img src="docs/images/dashboard/pc_alarms.jpg" alt="Event log"> |

## AI caries screening

<p align="center"><img src="docs/diagrams/ai_flow.png" width="560" alt="AI training and inference pipeline"></p>

| Item | Value |
| --- | --- |
| Task | Detection of visible caries in intraoral photographs |
| Model | YOLO11 (Ultralytics), input 1024 px |
| Training data | 6,313 intraoral photographs with bounding boxes |
| Output | Box, confidence, risk level (low / medium / high), region chart |
| Validation mAP50 | about 0.87 |
| Serving | Gradio web app, opened from the phone app or a browser |

The validation set was also used to choose the risk thresholds, so 0.87 is somewhat optimistic. Test-set results will be published separately.

| Screening interface | Example output |
| --- | --- |
| <img src="docs/images/ai/gradio_1.jpg" alt="Gradio screening interface"> | <img src="docs/images/ai/result_case1.jpg" alt="Detected lesions on a lower occlusal view"> |

<p align="center"><img src="docs/images/ai/region_chart.png" width="560" alt="Region-level dental chart"></p>

The chart splits the mouth into six regions and keeps the highest finding in each one. Regions that were not photographed are marked *not visible* instead of healthy. A per-tooth chart (FDI numbering) is in progress, using a tooth segmentation model trained on IOP-Compass.

## Testing

| Test | Result |
| --- | --- |
| Every command from the app | Pass |
| Water blocked when the clean-water level is low | Pass |
| Suction blocked when the waste tank is full | Pass |
| Bluetooth link at working distance | Pass |
| Emergency stop with loads running | Pass |
| Foot pedal drives water and air | Pass |
| Dashboard over USB (commands, telemetry, event log) | Pass |
| `ai/` unit tests | 43 passed |
| `dashboard/` unit and API tests | 33 passed |
| `tools/` unit tests | 14 passed |
| Android protocol unit tests | 5 passed |
| Lint (`ruff check .`) | clean |

## Known limitations

- No Bluetooth link-loss failsafe yet: an output stays on if the link drops, until the E-stop or `OFF`.
- The water float sits above the tank bottom, so part of the clean-water tank is unused.
- The curing LED wavelength and irradiance have not been measured.
- AI results are validation-only, and the chart works per region, not per tooth.
- Breadboard wiring and a mains-powered supply; infection control has not been evaluated.

## Roadmap

<p align="center"><img src="docs/diagrams/roadmap.png" width="820" alt="Roadmap"></p>

- [ ] Heartbeat from the app and automatic `OFF` after 2 to 3 s of silence
- [ ] Custom PCBs for all circuits
- [ ] Battery power board to replace the 12 V supply and cut the weight
- [ ] New, lighter enclosure
- [ ] Per-tooth FDI chart (tooth segmentation + caries fusion)
- [ ] Gingivitis, calculus and plaque models
- [ ] On-device inference with TensorFlow Lite
- [ ] Dental LLM assistant for written reports and student questions
- [ ] Test-set and supervised clinical evaluation

## Team

| Name | ID | Name | ID |
| --- | --- | --- | --- |
| Yousef Mohamed Abdelmonem Bahgt | 222229 | Ahmed Mahmoud Mohamed Ali | 222234 |
| Kholoud Mohamed Mostafa | 222173 | Randa Hamdy Abdelmajed | 222122 |
| Michael Ashraf Zaref | 222242 | Keven Emad Fathy | 222033 |
| Amr Mohamed Farouk | 222190 | Andria Ayman Moris | 222006 |
| Aliaa Omar Mohamed | 222125 | Basma Reda Mohamed | 222287 |

**Supervisor:** Dr. Osama Abdelmoneim · **Teaching assistant:** Eng. Asmaa Refaat

## Data and references

- IOP-Compass, intraoral photographs with FDI tooth masks: https://ditto.ing.unimore.it/iop-compass/
- Ultralytics YOLO11: https://docs.ultralytics.com/models/yolo11/
- Arduino Mega 2560: https://docs.arduino.cc/hardware/mega-2560/
- Gradio: https://www.gradio.app/

Datasets and model weights are not stored in this repository. Each dataset keeps its own license.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [changelog](CHANGELOG.md). Changes that touch the interlocks or output switching must be tested on the unit.

## License

Code and documentation are released under the [MIT License](LICENSE). Dental images in `docs/images/ai/` are shown for illustration only and remain subject to the terms of their source datasets.
