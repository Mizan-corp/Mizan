"""What is kept in memory for the site when homie runs short (README.md, "Memory on homie").

1 January 2027: the system's package jobs took the memory at night, the API's pages went to swap on a hard disk, it stopped
answering and was restarted. A container's mem_reservation is its memory.low, and that counts only as far as the slice above
it has a floor too. These read the files; what docker and the kernel do with them was tried on real containers.
"""
import re
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
COMPOSE = (SERVER / "compose.yaml").read_text(encoding="utf-8")


def block(name: str) -> str:
    """A service's lines, or an anchor's (x-api): all that is indented under its name."""
    lines = COMPOSE.splitlines()
    at = next(i for i, line in enumerate(lines) if line == f"  {name}:" or line.startswith(f"{name}:"))
    depth = len(lines[at]) - len(lines[at].lstrip())
    end = next((i for i in range(at + 1, len(lines)) if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= depth), len(lines))
    return "\n".join(lines[at + 1:end])


def mb(text: str, key: str) -> int:
    return int(re.search(rf"^ +{key}: (\d+)m\b", text, re.MULTILINE).group(1))


SITE = {"postgres": 180, "x-api": 380, "edge": 24, "tunnel": 48}


@pytest.mark.parametrize("name", SITE)
def test_what_serves_the_site_has_a_floor_below_its_limit(name):
    lines = block(name)
    assert mb(lines, "mem_reservation") == SITE[name] < mb(lines, "mem_limit")


def test_both_slots_take_the_apis():
    for slot in ("api-a", "api-b"):
        assert "<<: *api" in block(slot) and "mem_" not in block(slot)


def test_the_slice_above_them_has_room_for_all_four():
    low = int(re.search(r"^MemoryLow=(\d+)M$", (SERVER / "mizan-system-slice.conf").read_text(), re.MULTILINE).group(1))
    assert sum(SITE.values()) <= low <= sum(SITE.values()) + 32


def test_a_release_brings_up_only_the_slot_it_names():
    ups = [line for line in (SERVER / "deploy.sh").read_text().splitlines() if re.search(r"^\s*docker compose .*\bup\b", line)]
    assert ups and all(" --no-deps " in line for line in ups)
