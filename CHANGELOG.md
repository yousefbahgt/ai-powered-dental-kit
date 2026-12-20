# Changelog

## [1.2.0] - 2026-12-20

### Added
- Circuit diagrams on three sheets (controller, MOSFET driver stages, power) with their schemdraw sources in `docs/diagrams/src/schematics`.
- Circuit and power schematic sections in `docs/hardware.md`.

### Changed
- Report: schematics in Chapter 3 next to the text that describes them, and a bring-up procedure in section 3.11.

## [1.1.0] - 2026-12-20

### Added
- PC dashboard camera detection and camera index selection.
- Unit tests for the dashboard (parser, API, tank warnings), the Android protocol parser and `kitctl`.
- `ArduinoProtocol` in the Android app: one tested place for status parsing and command strings.
- Documentation site (MkDocs), lint (ruff), Dependabot, issue and pull request templates.

### Fixed
- Dashboard: non-status lines from the Mega no longer mark the controller as online.
- Dashboard: SQLite connections are closed after each query.
- Dashboard: events and serial text are escaped before they are shown in the page.

### Removed
- Dashboard "Electrical" page (the kit has no voltage or current sensors yet).

## [1.0.0] - 2026-12-15

### Added
- Arduino Mega firmware: water, air, suction, curing LED and micromotor control, tank interlocks, 20 s curing timer, telemetry on USB and Bluetooth.
- Android app with dashboard, control, monitor, training and AI pages.
- PC dashboard with live status, hand tools, endoscope view, event log and history.
- `dentalai` package and the YOLO11 caries screening app.
- Project report, hardware and protocol documentation.
