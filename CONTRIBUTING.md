# Contributing

Thanks for your interest in the kit. A few rules keep it safe and easy to maintain.

## Safety first

This is a dental prototype that drives pumps, a motor and a high-power LED. Any change to the firmware interlocks, the curing timer or the way outputs are switched has to be tested on the unit with the emergency stop within reach, and described in the pull request.

## Setup

```bash
pip install ruff pytest
pip install -e "./ai[dev]"
pip install -r dashboard/requirements.txt
```

## Before opening a pull request

```bash
ruff check .
(cd ai && pytest -q)
(cd dashboard && pytest -q tests)
pytest -q tools/tests
(cd android && ./gradlew testDebugUnitTest)
```

## Conventions

- One topic per pull request, with a short description of what changed and how it was tested.
- Keep the serial protocol backwards compatible. If a command or a status field changes, update `docs/protocol.md`, the app, the dashboard and `kitctl.py` together.
- Never commit datasets, trained weights, `.db` files, APKs or keystores.
