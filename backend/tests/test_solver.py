"""
Tests for the core solver.  Run from backend/:   pytest -q

Each test checks the plan with code that is independent of the CP-SAT model
(plain Python loops), so a modelling bug cannot hide behind itself.
"""
import copy
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from solver import SolveRequest, solve  # noqa: E402
from solver.blocks import seat_units  # noqa: E402

DATA = ROOT / "data"
FAST = dict(time_limit_s=5, workers=2)


@pytest.fixture(scope="module")
def sample():
    return (json.loads((DATA / "sample_hall.json").read_text()),
            json.loads((DATA / "sample_guests.json").read_text()),
            json.loads((DATA / "sample_rules.json").read_text()))


@pytest.fixture(scope="module")
def base_plan(sample):
    hall, guests, rules = sample
    req = SolveRequest(hall=hall, guests=guests, rules=rules, **FAST)
    return req, solve(req)


def gid(guests, name):
    return next(g["id"] for g in guests if g["name"] == name)


# --------------------------------------------------------------------------
def test_everyone_seated_and_capacity(base_plan):
    req, res = base_plan
    assert res.status in ("OPTIMAL", "FEASIBLE")
    assert len(res.assignment) == len(req.guests)
    load = Counter()
    for g in req.guests:
        load[res.assignment[g.id]] += seat_units(g)
    for t in req.hall.tables:
        assert load[t.id] <= t.capacity, f"{t.id} over capacity"


def test_families_together_or_neighbouring(base_plan):
    req, res = base_plan
    pos = {t.id: (t.x, t.y) for t in req.hall.tables}
    fam_tables = defaultdict(set)
    for g in req.guests:
        fam_tables[g.family_id].add(res.assignment[g.id])
    for fam, ts in fam_tables.items():
        ts = list(ts)
        for a in ts:
            for b in ts:
                assert math.dist(pos[a], pos[b]) <= req.hall.neighbour_radius + 1e-6, fam


def test_wheelchair_users_at_accessible_tables(base_plan):
    req, res = base_plan
    acc = {t.id for t in req.hall.tables if t.accessible}
    for g in req.guests:
        if g.wheelchair:
            assert res.assignment[g.id] in acc, g.name


def test_all_hard_rules_satisfied(base_plan):
    _, res = base_plan
    for rep in res.rule_reports:
        if "(hard)" in rep.detail:
            assert rep.satisfied, rep.detail


def test_warm_tables_go_to_elders(sample):
    hall, guests, rules = sample
    res = solve(SolveRequest(hall=hall, guests=guests, rules=rules, use_warmth_model=True, **FAST))
    assert res.status in ("OPTIMAL", "FEASIBLE")
    assert res.stats["avg_coldness_elders"] < res.stats["avg_coldness_everyone"]


# --------------------------------------------------------------------------
def test_late_rsvp_minimal_change(sample, base_plan):
    """A family of 5 RSVPs late. Re-solving with the previous plan should move
    far fewer people than solving from scratch."""
    hall, guests, rules = sample
    _, res = base_plan
    late = [{"id": f"L{i}", "name": f"Late Guest {i}", "family_id": "LATE", "side": "groom",
             "age_group": "elder" if i == 0 else "adult"} for i in range(5)]
    guests2 = guests + late

    stable = solve(SolveRequest(hall=hall, guests=guests2, rules=rules,
                                previous_plan=res.assignment, **FAST))
    fresh = solve(SolveRequest(hall=hall, guests=guests2, rules=rules, **FAST))
    assert stable.status in ("OPTIMAL", "FEASIBLE")
    moved_fresh = sum(1 for g, t in fresh.assignment.items()
                      if g in res.assignment and res.assignment[g] != t)
    assert len(stable.moved_guests) <= 15
    assert len(stable.moved_guests) < moved_fresh
    assert {g["id"] for g in late} <= set(stable.assignment)


# --------------------------------------------------------------------------
def test_conflicting_rules_are_explained(sample):
    hall, guests, rules = sample
    mohan, raju = gid(guests, "Mohan Sharma"), gid(guests, "Raju Verma")
    bad = copy.deepcopy(rules) + [
        {"id": "P1", "type": "pin", "guests": [mohan], "table": "T10", "hard": True,
         "source_text": "Mohan chacha at T10"},
        {"id": "P2", "type": "pin", "guests": [raju], "table": "T10", "hard": True,
         "source_text": "Raju chacha at T10"},
    ]
    res = solve(SolveRequest(hall=hall, guests=guests, rules=bad, **FAST))
    assert res.status == "INFEASIBLE"
    text = " ".join(res.conflicts)
    assert "R1" in text and "P1" in text and "P2" in text
    assert "R5" not in text          # unrelated rule must not be blamed


def test_apart_inside_one_family_is_caught(sample):
    hall, guests, _ = sample
    a, b = gid(guests, "Mohan Sharma"), gid(guests, "Leela Sharma")
    res = solve(SolveRequest(hall=hall, guests=guests, rules=[
        {"id": "X", "type": "apart", "guests": [a, b], "hard": True}], **FAST))
    assert res.status == "INFEASIBLE"
    assert "same family" in res.conflicts[0]


def test_not_enough_seats(sample):
    hall, guests, _ = sample
    small = copy.deepcopy(hall)
    small["tables"] = small["tables"][:30]
    res = solve(SolveRequest(hall=small, guests=guests, **FAST))
    assert res.status == "INFEASIBLE"
    assert "Not enough seats" in res.conflicts[0]


def test_unknown_guest_in_rule(sample):
    hall, guests, _ = sample
    res = solve(SolveRequest(hall=hall, guests=guests, rules=[
        {"id": "Z", "type": "apart", "guests": ["NOPE1", "NOPE2"]}], **FAST))
    assert res.status == "INVALID_INPUT"


# --------------------------------------------------------------------------
def test_tiny_problem_elder_gets_warm_table():
    """Hand-checkable: 2 tables of 2. One warm, one cold. Dadi must get warm."""
    hall = {"tables": [{"id": "W", "x": 0, "y": 0, "capacity": 2, "warmth": "warm"},
                       {"id": "C", "x": 20, "y": 0, "capacity": 2, "warmth": "cold"}]}
    guests = [{"id": "d", "name": "Dadi", "family_id": "f1", "age_group": "elder"},
              {"id": "a", "name": "Amit", "family_id": "f2"},
              {"id": "b", "name": "Bina", "family_id": "f3"}]
    res = solve(SolveRequest(hall=hall, guests=guests, **FAST))
    assert res.status == "OPTIMAL"
    assert res.assignment["d"] == "W"
