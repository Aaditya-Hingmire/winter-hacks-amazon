"""
After solving: check every rule against the final plan, compute summary
stats, and answer "why is this guest sitting here?".

Checking rules *independently* of the solver is good engineering: it is a
second opinion. If the solver says a hard rule is satisfied but this checker
disagrees, there is a bug in the model - the tests rely on this.
"""
from __future__ import annotations

from collections import Counter

from .blocks import COLD_SENSITIVITY
from .models import AgeGroup, RuleReport, SolveRequest

COLD_LIMIT = 6        # same threshold as hard warm_seat in solver.py
STAGE_LIMIT = 3


def evaluate_rules(req: SolveRequest, assignment: dict[str, str],
                   coldness: dict[str, int], stage_cost: dict[str, int]) -> list[RuleReport]:
    names = {g.id: g.name for g in req.guests}
    out: list[RuleReport] = []
    for r in req.rules:
        seats = {g: assignment.get(g) for g in r.guests}
        if r.type == "apart":
            c = Counter(seats.values())
            clash = [t for t, n in c.items() if n > 1]
            ok = not clash
            detail = "all at different tables" if ok else f"share table(s) {clash}"
        elif r.type == "together":
            ok = len(set(seats.values())) == 1
            detail = (f"together at {next(iter(seats.values()))}" if ok
                      else f"split across {sorted(set(seats.values()))}")
        elif r.type == "pin":
            ok = all(t == r.table for t in seats.values())
            detail = f"at {r.table}" if ok else f"seated at {sorted(set(seats.values()))}"
        elif r.type == "avoid_table":
            ok = all(t != r.table for t in seats.values())
            detail = f"kept away from {r.table}" if ok else f"someone is at {r.table}"
        elif r.type == "warm_seat":
            worst = max(coldness[t] for t in seats.values())
            ok = worst < COLD_LIMIT
            detail = f"coldest seat in group has coldness {worst}/10"
        else:  # near_stage
            worst = max(stage_cost[t] for t in seats.values())
            ok = worst <= STAGE_LIMIT
            detail = f"furthest seat in group has stage distance {worst}/10"
        who = ", ".join(names.get(g, g) for g in r.guests[:4])
        out.append(RuleReport(rule_id=r.id, satisfied=ok,
                              detail=f"{'OK' if ok else 'NOT MET'} ({'hard' if r.hard else 'soft'}): "
                                     f"{r.source_text or r.type} -> {who}: {detail}"))
    return out


def plan_stats(req: SolveRequest, assignment: dict[str, str], coldness: dict[str, int]) -> dict:
    caps = {t.id: t.capacity for t in req.hall.tables}
    used = Counter(assignment.values())
    sens = [(g, COLD_SENSITIVITY[g.age_group]) for g in req.guests]
    elders = [g for g in req.guests if g.age_group in (AgeGroup.elder, AgeGroup.senior)]
    elder_cold = [coldness[assignment[g.id]] for g in elders if g.id in assignment]
    all_cold = [coldness[assignment[g.id]] for g in req.guests if g.id in assignment]
    return {
        "tables_used": len(used),
        "seats_filled_pct": round(100 * sum(used.values()) / max(1, sum(caps.values())), 1),
        "elders_and_seniors": len(elders),
        "elders_on_cold_tables": sum(1 for c in elder_cold if c >= COLD_LIMIT),
        "avg_coldness_elders": round(sum(elder_cold) / len(elder_cold), 2) if elder_cold else None,
        "avg_coldness_everyone": round(sum(all_cold) / len(all_cold), 2) if all_cold else None,
        "weighted_cold_exposure": sum(s * coldness[assignment[g.id]] for g, s in sens
                                      if g.id in assignment),
    }


def robustness_report(req: SolveRequest, assignment: dict[str, str], scenarios: list,
                      scen_cold: dict[str, dict[str, int]]) -> list[dict]:
    """How the plan holds up in every scenario, computed WITHOUT the model.

    This is the second opinion for heater-proof planning, the same way
    evaluate_rules() is for the rules: tests compare it between a normal and a
    heater-proof plan instead of trusting the solver's own objective value.
    """
    if not scen_cold:
        return []
    sens = [(g, COLD_SENSITIVITY[g.age_group]) for g in req.guests if g.id in assignment]
    elders = [g for g in req.guests if g.age_group in (AgeGroup.elder, AgeGroup.senior)
              and g.id in assignment]
    out = []
    for s in scenarios:
        cold = scen_cold[s.id]
        out.append({
            "scenario": s.id,
            "label": s.label,
            "heaters_off": list(s.heaters_off),
            "elders_cold": sum(1 for g in elders if cold[assignment[g.id]] >= COLD_LIMIT),
            "weighted_exposure": sum(v * cold[assignment[g.id]] for g, v in sens),
        })
    return out


def explain_seat(req: SolveRequest, assignment: dict[str, str], guest_id: str,
                 table_warmth: dict[str, float]) -> list[str]:
    """Human-readable reasons for one guest's seat ("Why is Dadi at T03?")."""
    g = next(x for x in req.guests if x.id == guest_id)
    t = assignment.get(guest_id)
    if t is None:
        return [f"{g.name} is not seated."]
    table = next(x for x in req.hall.tables if x.id == t)
    family = [x.name for x in req.guests if x.family_id == g.family_id
              and assignment.get(x.id) == t and x.id != g.id]
    reasons = [f"{g.name} sits at {t}."]
    if family:
        reasons.append(f"With family: {', '.join(family[:6])}" + (" ..." if len(family) > 6 else ""))
    w = table_warmth.get(t)
    if w is not None and g.age_group in (AgeGroup.elder, AgeGroup.senior, AgeGroup.child):
        level = "one of the warmest" if w >= 0.7 else "a moderately warm" if w >= 0.4 else "a cooler"
        article = "an" if g.age_group.value[0] in "aeiou" else "a"
        reasons.append(f"As {article} {g.age_group.value}, {g.name.split()[0]} was given {level} table "
                       f"(warmth {w:.2f}).")
    if req.robust and g.age_group != AgeGroup.adult:
        from .warmth import default_scenarios, scenario_coldness   # local: avoid import cycle
        scenarios = req.scenarios or default_scenarios(req.hall)
        cold = scenario_coldness(req.hall, scenarios)
        bad = [s.label.lower() for s in scenarios if cold[s.id][t] >= COLD_LIMIT]
        reasons.append(f"Heater-proof: {t} stays warm in every scenario we checked "
                       f"(any one heater failing, a colder late night)." if not bad else
                       f"Heater-proof check: {t} gets cold if {', or '.join(bad)}.")
    if g.wheelchair:
        reasons.append(f"{t} is wheelchair-accessible.")
    if table.zone == g.side:
        reasons.append(f"{t} is in the {g.side}'s side of the hall.")
    for r in req.rules:
        if guest_id in r.guests:
            reasons.append(f"Rule {r.id}: {r.source_text or r.type}")
    return reasons
