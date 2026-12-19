"""Offline rules-parser tests (no AWS needed)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.rules_agent import parse_rules, search_guests  # noqa: E402

HALL = json.loads((ROOT / "data" / "sample_hall.json").read_text())
GUESTS = json.loads((ROOT / "data" / "sample_guests.json").read_text())


def test_search_by_name_and_relation():
    hits = search_guests(GUESTS, "Mohan chacha")
    assert hits[0]["name"] == "Mohan Sharma" and hits[0]["exact"]


def test_parse_common_hinglish():
    out = parse_rules("Mohan chacha aur Raju chacha ko alag rakhna\n"
                      "Pinky bua ko table 44 pe mat bithana\n"
                      "Bride's college gang should sit together", GUESTS, HALL, use_llm=False)
    types = [r["type"] for r in out["rules"]]
    assert types == ["apart", "avoid_table", "together"]
    assert out["rules"][1]["table"] == "T44"
    assert out["rules"][2]["hard"] is False


def test_ambiguous_name_asks_instead_of_guessing():
    out = parse_rules("Kamla dadi ko heater ke paas bithana", GUESTS, HALL, use_llm=False)
    assert out["rules"] == []
    assert "ambiguous" in out["clarifications"][0]


def test_unknown_name_offers_closest():
    out = parse_rules("Suresh Gupta aur Anil Gupta ko alag rakhna", GUESTS, HALL, use_llm=False)
    assert out["rules"] == [] and "Closest" in out["clarifications"][0]
