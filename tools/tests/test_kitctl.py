import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kitctl import normalize_command, parse_stat  # noqa: E402

LINE = "STAT,WATER=0,AIR=1,SUCTION=1,DRILL=120,LED=0,WATER_FLOAT=1,WASTE_FLOAT=0,PEDAL=0"


def test_parse_valid_line():
    s = parse_stat(LINE + "\r\n")
    assert s["AIR"] == 1 and s["DRILL"] == 120
    assert s["water_tank_full"] is True
    assert s["waste_tank_full"] is True  # WASTE_FLOAT=0 means full


@pytest.mark.parametrize("bad", ["", "DENTAL UNIT READY - USB DASHBOARD", "STAT,WATER=x", "STAT,WATER=1"])
def test_parse_rejects_other_lines(bad):
    assert parse_stat(bad) is None


@pytest.mark.parametrize("cmd,expected", [("w1", "W1"), (" off ", "OFF"), ("d:255", "D:255"), ("D:0", "D:0")])
def test_normalize_valid(cmd, expected):
    assert normalize_command(cmd) == expected


@pytest.mark.parametrize("cmd", ["D:256", "D:-1", "X1", "", "D:"])
def test_normalize_invalid(cmd):
    with pytest.raises(ValueError):
        normalize_command(cmd)
