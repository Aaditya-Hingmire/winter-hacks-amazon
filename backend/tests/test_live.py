"""
Tests for heater-proof planning and the day-of control room.  Run from backend/:  pytest -q

As in test_solver.py, results are checked with code that does not use the
CP-SAT model (robustness_report, plain loops), so a modelling bug cannot hide.
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.events_agent import parse_events  # noqa: E402
from solver import SolveRequest, solve  # noqa: E402
from solver.blocks import seat_units  # noqa: E402
from solver.live import apply_event, move_list  # noqa: E402
from solver.models import GuestsArrived, Hall, HeaterFailure, NoShow  # noqa: E402
from solver.scoring import COLD_LIMIT  # noqa: E402
from solver.warmth import default_scenarios, scenario_coldness, table_coldness  # noqa: E402

DATA = ROOT / "data"
FAST = dict(time_limit_s=5, workers=2)


@pytest.fixture(scope="module")
def sample():
    return {"hall": json.loads((DATA / "sample_hall.json").read_text()),
            "guests": json.loads((DATA / "sample_guests.json").read_text()),
            "rules": json.loads((DATA / "sample_rules.json").read_text())}


@pytest.fixture(scope="module")
def robust_plan(sample):
    req = SolveRequest(**sample, use_warmth_model=True, robust=True, **FAST)
    t0 = time.perf_counter()
    res = solve(req)
    return req, res, time.perf_counter() - t0


def _elders(req):
    return [g for g in req.guests if g.age_group.value in ("elder", "senior")]


def _capacity_ok(req, assignment):
    caps = {t.id: t.capacity for t in req.hall.tables}
    used = Counter()
    for g in req.guests:
        used[assignment[g.id]] += seat_units(g)
    return all(used[t] <= caps[t] for t in used)


# --------------------------------------------------------------------------
# Scenarios and the shared warmth scale
# --------------------------------------------------------------------------
def test_base_scenario_matches_normal_coldness(sample):
    hall = Hall.model_validate(sample["hall"])
    cold = scenario_coldness(hall, default_scenarios(hall))
    assert cold["base"] == table_coldness(hall, True)[0]


def test_losing_a_heater_never_makes_a_table_warmer(sample):
    """On a shared scale, removing heat can only raise coldness. If each scenario
    were normalised on its own, this would fail (the scale re-stretches)."""
    hall = Hall.model_validate(sample["hall"])
    cold = scenario_coldness(hall, default_scenarios(hall))
    for sid, c in cold.items():
        assert all(c[t] >= cold["base"][t] for t in c), sid
    assert any(cold["H2_off"][t] > cold["base"][t] for t in cold["base"])


def test_broken_heater_in_hall_equals_its_scenario(sample):
    """What the planner predicted for 'H2 fails' is exactly what the hall reports
    once H2 is marked broken on the day."""
    hall = Hall.model_validate(sample["hall"])
    predicted = scenario_coldness(hall, default_scenarios(hall))["H2_off"]
    broken = hall.model_copy(deep=True)
    next(h for h in broken.heaters if h.id == "H2").working = False
    assert table_coldness(broken, True)[0] == predicted


# --------------------------------------------------------------------------
# Heater-proof planning
# --------------------------------------------------------------------------
def test_heater_proof_plan_keeps_every_elder_warm_in_every_scenario(robust_plan):
    req, res, _ = robust_plan
    assert res.status in ("OPTIMAL", "FEASIBLE")
    cold = scenario_coldness(req.hall, default_scenarios(req.hall))
    for sid, c in cold.items():                       # independent check
        assert all(c[res.assignment[g.id]] < COLD_LIMIT for g in _elders(req)), sid
    assert all(row["elders_cold"] == 0 for row in res.robustness)
    assert all(r.satisfied for r in res.rule_reports if "(hard)" in r.detail)
    assert _capacity_ok(req, res.assignment)


def test_heater_proof_solve_is_fast_enough(robust_plan):
    assert robust_plan[2] < 10                         # API Gateway budget (see CLAUDE.md)


def test_impossible_heater_proof_is_explained():
    """One heater, two tables: the warm one fits one family of elders, so the
    second family can only go to the cold table. The explanation must say that
    the heater-proof guarantee is what cannot be met."""
    hall = {"tables": [{"id": "W", "x": 1, "y": 1, "capacity": 4},
                       {"id": "C", "x": 19, "y": 1, "capacity": 4}],
            "heaters": [{"id": "H1", "x": 0, "y": 0}],
            "openings": [{"id": "door", "x": 20, "y": 0}], "width": 20, "height": 4}
    guests = [{"id": f"e{i}", "name": f"Elder {i}", "family_id": f"f{i // 3}",
               "age_group": "elder"} for i in range(6)]
    res = solve(SolveRequest(hall=hall, guests=guests, robust=True, **FAST))
    assert res.status == "INFEASIBLE"
    assert any("Heater-proof" in c for c in res.conflicts)


# --------------------------------------------------------------------------
# Live events
# --------------------------------------------------------------------------
def test_heater_failure_on_heater_proof_plan_needs_few_moves(robust_plan):
    req, res, _ = robust_plan
    new_req, summary = apply_event(req, HeaterFailure(heater_id="H2"))
    assert "H2" in summary
    new_req.previous_plan = res.assignment
    after = solve(new_req)
    cold, _ = table_coldness(new_req.hall, True)
    assert all(cold[after.assignment[g.id]] < COLD_LIMIT for g in _elders(new_req))
    assert len(after.moved_guests) <= 10               # usually 0; CP-SAT is not deterministic


def test_no_show_moves_nobody(robust_plan):
    req, res, _ = robust_plan
    fam = req.guests[0].family_id
    new_req, _ = apply_event(req, NoShow(family_id=fam))
    assert all(g.family_id != fam for g in new_req.guests)
    new_req.previous_plan = {g: t for g, t in res.assignment.items()
                             if g in {x.id for x in new_req.guests}}
    after = solve(new_req)
    assert after.moved_guests == []


def test_late_family_is_seated_and_capacity_holds(robust_plan):
    req, res, _ = robust_plan
    new_req, summary = apply_event(req, GuestsArrived(family_name="Kapoor", count=4))
    new_ids = {g.id for g in new_req.guests} - {g.id for g in req.guests}
    assert len(new_ids) == 4 and "Kapoor" in summary
    new_req.previous_plan = res.assignment
    after = solve(new_req)
    assert after.status in ("OPTIMAL", "FEASIBLE")
    assert new_ids <= set(after.assignment)
    assert _capacity_ok(new_req, after.assignment)
    moves = move_list(res.assignment, after.assignment, new_req.guests)
    assert sum(s["count"] for s in moves["new_seats"]) == 4


def test_unknown_heater_is_rejected(robust_plan):
    with pytest.raises(ValueError):
        apply_event(robust_plan[0], HeaterFailure(heater_id="H9"))


def test_move_list_groups_by_family():
    from solver.models import Guest
    guests = [Guest(id="a", name="Ravi Sharma", family_id="F1"),
              Guest(id="b", name="Asha Sharma", family_id="F1"),
              Guest(id="c", name="Om Rao", family_id="F2")]
    out = move_list({"a": "T1", "b": "T1", "c": "T2"}, {"a": "T3", "b": "T3", "c": "T2"}, guests)
    assert out["moved_count"] == 2
    assert out["moves"] == [{"family": "Sharma family", "family_id": "F1", "count": 2,
                             "names": ["Ravi Sharma", "Asha Sharma"], "from": "T1", "to": "T3",
                             "reason": ""}]


# --------------------------------------------------------------------------
# Events parser (offline)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("heater 3 band ho gaya", {"type": "heater_failure", "heater_id": "H3"}),
    ("H2 ki gas khatam", {"type": "heater_failure", "heater_id": "H2"}),
    ("heater 2 chalu ho gaya", {"type": "heater_restored", "heater_id": "H2"}),
])
def test_parse_heater_events(sample, text, expected):
    out = parse_events(text, sample["guests"], sample["hall"], use_llm=False)
    assert out["events"] == [expected]


def test_parse_arrivals_and_no_shows(sample):
    g, h = sample["guests"], sample["hall"]
    ev = parse_events("Mohan chacha ke saath 3 bachche aur aaye", g, h, use_llm=False)["events"][0]
    mohan = next(x for x in g if x["name"] == "Mohan Sharma")
    assert ev["type"] == "guests_arrived" and ev["count"] == 3 and ev["age_group"] == "child"
    assert ev["family_id"] == mohan["family_id"]
    ev = parse_events("Pinky bua nahi aayegi", g, h, use_llm=False)["events"][0]
    assert ev["type"] == "no_show"


def test_ambiguous_family_asks_instead_of_guessing(sample):
    out = parse_events("Sharma family nahi aayegi", sample["guests"], sample["hall"], use_llm=False)
    assert out["events"] == [] and "Which one" in out["clarifications"][0]


def test_unknown_heater_asks(sample):
    out = parse_events("heater 9 band", sample["guests"], sample["hall"], use_llm=False)
    assert out["events"] == [] and "no heater" in out["clarifications"][0]
