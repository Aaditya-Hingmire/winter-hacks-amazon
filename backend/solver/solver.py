"""
The core: build a CP-SAT model from a SolveRequest and solve it.

Read docs/BUILD_GUIDE.md section 3 alongside this file. The model is:

  DECISION VARIABLES
    x[b, t] in {0, 1}   = 1 if block b (a family or part of one) sits at table t
                          Only created when the pair is even possible
                          (block fits the table; wheelchair -> accessible table).

  HARD CONSTRAINTS (never broken)
    (H1) every block sits at exactly one table          sum_t x[b,t] = 1
    (H2) table capacity                                 sum_b seats_b * x[b,t] <= cap_t
    (H3) parts of a split family sit at neighbouring tables
    (H4) wheelchair users only at accessible tables (done by pruning x[b,t])
    (H5) user rules marked hard: apart / together / pin / avoid_table / warm_seat / near_stage

  SOFT OBJECTIVE (minimise total penalty)
    (S1) cold exposure      w * cold_sensitivity_b * coldness_t * x[b,t]
    (S2) wrong side zone    w * (#guests of the other side) * x[b,t]
    (S3) user rules marked soft (each with its own weight)
    (S4) stability          w * (#guests previously at t) * (1 - x[b,t])   [re-solve only]

  HEATER-PROOF PLANNING (N-1 robust seating, `robust=True`)
    A scenario is one way the evening can go: heater H2 fails, or the night gets
    colder (warmth.default_scenarios). For every scenario s we know each table's
    coldness cold_s[t] on one shared scale (warmth.scenario_coldness). Then

        worst[t] = max_s cold_s[t]
        x[b,t] = 0   for every block b with an elder/senior and worst[t] >= 6

    i.e. elders only sit at tables that stay warm whichever single heater fails.
    It is one hard constraint group with its own switch literal, so when it is
    impossible the conflict explanation names it like any other rule.

    Why a guarantee and not a min-max objective: we also tried minimising
    Z >= sum sens_b * cold_s[t] * x[b,t] for every s. On the 400-guest sample it
    traded elders against kids' total exposure (4 elders still cold late at night)
    and lost a soft rule within the time limit, while the hard guarantee gave
    0 cold elders in every scenario, kept every rule, and solved just as fast.

  EXPLAINING "NO SOLUTION"
    Every hard user rule (and every split-family rule) is attached to its own
    Boolean "switch" literal and only enforced when the switch is on
    (OnlyEnforceIf). All switches are passed to CP-SAT as *assumptions*.
    If the model is infeasible, CP-SAT returns a subset of switches that is
    already enough to cause infeasibility (an "unsat core"). We translate that
    subset back into the user's own sentences.
"""
from __future__ import annotations

import math
import time
from collections import Counter

from ortools.sat.python import cp_model

from .blocks import Block, build_blocks, seat_units
from .models import AgeGroup, Rule, SolveRequest, SolveResponse
from .scoring import COLD_LIMIT, evaluate_rules, plan_stats, robustness_report
from .warmth import default_scenarios, scenario_coldness, table_coldness

COLD_LIMIT_FOR_WARM_SEAT = 6      # hard warm_seat: coldness must be below this
STAGE_LIMIT_FOR_NEAR_STAGE = 3    # hard near_stage: stage cost (0..10) must be <= this


# ----------------------------------------------------------------------------
# Input checks that do not need a solver
# ----------------------------------------------------------------------------
def validate_references(req: SolveRequest) -> list[str]:
    errors: list[str] = []
    gids = [g.id for g in req.guests]
    dup = [g for g, c in Counter(gids).items() if c > 1]
    if dup:
        errors.append(f"Duplicate guest ids: {dup[:5]}")
    tids = [t.id for t in req.hall.tables]
    if len(set(tids)) != len(tids):
        errors.append("Duplicate table ids in hall")
    gset, tset = set(gids), set(tids)
    for r in req.rules:
        missing = [g for g in r.guests if g not in gset]
        if missing:
            errors.append(f"Rule {r.id} mentions unknown guests {missing}")
        if r.table and r.table not in tset:
            errors.append(f"Rule {r.id} mentions unknown table {r.table}")
        if r.type == "near_stage" and not req.hall.stage:
            errors.append(f"Rule {r.id} needs a stage position in the hall")
    if not req.hall.tables:
        errors.append("Hall has no tables")
    return errors


def prechecks(req: SolveRequest, blocks: list[Block], guest_block: dict[str, str]) -> list[str]:
    """Cheap arithmetic checks that give much clearer messages than a solver."""
    msgs: list[str] = []
    need = sum(seat_units(g) for g in req.guests)
    have = sum(t.capacity for t in req.hall.tables)
    if need > have:
        msgs.append(f"Not enough seats: guests need {need} seat units "
                    f"(a wheelchair counts as 2) but the hall has {have}. "
                    f"Add {math.ceil((need - have) / 10)} more 10-seat tables.")
    wc_need = sum(b.seats for b in blocks if b.needs_accessible)
    wc_have = sum(t.capacity for t in req.hall.tables if t.accessible)
    if wc_need and not wc_have:
        msgs.append("There are wheelchair users but no table is marked accessible.")
    elif wc_need > wc_have:
        msgs.append(f"Families with wheelchair users need {wc_need} seat units at "
                    f"accessible tables, but accessible tables only have {wc_have}. "
                    f"Mark more tables accessible.")
    fam = {g.id: g.family_id for g in req.guests}
    for r in req.rules:
        if r.type == "apart" and r.hard:
            seen: dict[str, str] = {}
            for gid in r.guests:
                b = guest_block.get(gid)
                if b in seen:
                    msgs.append(
                        f"Rule {r.id} ('{r.source_text or 'apart'}') asks to separate "
                        f"{seen[b]} and {gid}, but they are in the same family "
                        f"({fam[gid]}) and families always sit together. Change one "
                        f"guest's family or make the rule soft.")
                seen[b] = gid
    return msgs


# ----------------------------------------------------------------------------
# The model
# ----------------------------------------------------------------------------
class _Builder:
    """Small helper that keeps the model, variables and objective terms together."""

    def __init__(self, req: SolveRequest):
        self.req = req
        self.hall = req.hall
        self.tables = req.hall.tables
        self.W = req.weights
        self.m = cp_model.CpModel()
        self.x: dict[tuple[int, int], cp_model.IntVar] = {}
        self.obj_vars: list = []
        self.obj_coefs: list[int] = []
        self.obj_const = 0
        self.switches: list[tuple[cp_model.IntVar, str]] = []   # (literal, human message)

    # ---- helpers -----------------------------------------------------------
    def X(self, b: int, t: int):
        """x[b,t] if it exists, else the constant 0 (pair was impossible)."""
        return self.x.get((b, t), 0)

    def penalise(self, coef: int, var) -> None:
        if coef and not isinstance(var, int):
            self.obj_vars.append(var)
            self.obj_coefs.append(int(coef))

    def switch(self, message: str):
        lit = self.m.NewBoolVar(f"sw{len(self.switches)}")
        self.switches.append((lit, message))
        return lit

    def force_false(self, lit) -> None:
        """'If this switch is on, the model is infeasible' (used when a hard rule
        asks for something we pruned, e.g. pinning a wheelchair user to a
        non-accessible table)."""
        self.m.AddImplication(lit, lit.Not())


def _rule_text(r: Rule) -> str:
    return r.source_text or f"{r.type} {', '.join(r.guests)}" + (f" @ {r.table}" if r.table else "")


def solve(req: SolveRequest) -> SolveResponse:
    t0 = time.perf_counter()

    errors = validate_references(req)
    if errors:
        return SolveResponse(status="INVALID_INPUT", conflicts=errors)

    hall, tables, W = req.hall, req.hall.tables, req.weights
    robust = req.robust
    # Heater-proof planning only makes sense on computed warmth (a heater failing
    # cannot change a hand-written "warm" tag), so robust mode implies the model.
    coldness, warmth = table_coldness(hall, req.use_warmth_model or robust)
    scenarios = req.scenarios or default_scenarios(hall)
    scen_cold = scenario_coldness(hall, scenarios) if (hall.heaters or hall.openings) else {}

    max_seats = max(t.capacity for t in tables)
    acc_caps = [t.capacity for t in tables if t.accessible]
    blocks, guest_block = build_blocks(req.guests, max_seats, max(acc_caps) if acc_caps else None)
    bidx = {b.id: i for i, b in enumerate(blocks)}

    pre = prechecks(req, blocks, guest_block)
    if pre:
        return SolveResponse(status="INFEASIBLE", conflicts=pre, table_warmth=warmth,
                             solve_time_s=round(time.perf_counter() - t0, 3))

    B = _Builder(req)
    m, x = B.m, B.x
    T = range(len(tables))

    # ---- decision variables (with pruning) ---------------------------------
    for b, blk in enumerate(blocks):
        for t, tab in enumerate(tables):
            if blk.seats > tab.capacity:
                continue
            if blk.needs_accessible and not tab.accessible:
                continue
            x[b, t] = m.NewBoolVar(f"x[{blk.id},{tab.id}]")

    # (H1) each block at exactly one table
    for b, blk in enumerate(blocks):
        options = [x[b, t] for t in T if (b, t) in x]
        m.AddExactlyOne(options)

    # (H2) capacity
    for t, tab in enumerate(tables):
        terms = [blocks[b].seats * x[b, t] for b in range(len(blocks)) if (b, t) in x]
        if terms:
            m.Add(sum(terms) <= tab.capacity)

    # (H3) split families on neighbouring tables.  (H4 accessibility was handled by pruning above.)
    neighbours = {
        t: [u for u in T if math.dist((tables[t].x, tables[t].y), (tables[u].x, tables[u].y))
            <= hall.neighbour_radius]
        for t in T
    }
    families: dict[str, list[int]] = {}
    for b, blk in enumerate(blocks):
        if blk.n_parts > 1:
            families.setdefault(blk.family_id, []).append(b)
    for fam_id, parts in families.items():
        size = sum(blocks[p].seats for p in parts)
        lit = B.switch(f"Family {fam_id} ({size} people) is split into {len(parts)} parts "
                       f"that must sit at neighbouring tables (within {hall.neighbour_radius} m).")
        for p in parts:
            for q in parts:
                if p == q:
                    continue
                for t in T:
                    if (p, t) not in x:
                        continue
                    near = [x[q, u] for u in neighbours[t] if (q, u) in x]
                    if near:
                        m.Add(x[p, t] <= sum(near)).OnlyEnforceIf(lit)
                    else:
                        m.Add(x[p, t] == 0).OnlyEnforceIf(lit)

    # ---- (H5 hard / S3 soft) user rules -------------------------------------
    stage_cost = _stage_cost(hall)
    for r in req.rules:
        bl = sorted({bidx[guest_block[g]] for g in r.guests})
        text = _rule_text(r)
        lit = B.switch(f"Rule {r.id}: \"{text}\"") if r.hard else None
        _add_rule(B, r, bl, lit, coldness, stage_cost)

    # ---- default soft objectives -------------------------------------------
    for (b, t), var in x.items():
        blk, tab = blocks[b], tables[t]
        # (S1) cold exposure
        B.penalise(W.cold_per_sensitivity * blk.cold_sensitivity * coldness[tab.id], var)
        # (S2) side zone
        if tab.zone in ("bride", "groom"):
            other = "groom" if tab.zone == "bride" else "bride"
            B.penalise(W.wrong_side_zone * blk.side_counts.get(other, 0), var)

    # heater-proof guarantee (N-1): elders only at tables warm in EVERY scenario
    if robust and scen_cold:
        elder_ids = {g.id for g in req.guests if g.age_group in (AgeGroup.elder, AgeGroup.senior)}
        worst = {tab.id: max(c[tab.id] for c in scen_cold.values()) for tab in tables}
        lit = B.switch("Heater-proof: no elder or senior at a cold table, even if any one "
                       "heater fails or the night gets colder.")
        for (b, t), var in x.items():
            if worst[tables[t].id] >= COLD_LIMIT and elder_ids & set(blocks[b].guest_ids):
                m.Add(var == 0).OnlyEnforceIf(lit)

    # (S4) stability for re-solves
    prev = req.previous_plan or {}
    tindex = {tab.id: t for t, tab in enumerate(tables)}
    if prev:
        for b, blk in enumerate(blocks):
            counts = Counter(tindex[prev[g]] for g in blk.guest_ids
                             if g in prev and prev[g] in tindex)
            for t, c in counts.items():
                # penalty c*W*(1 - x)  ==  c*W  -  c*W*x
                B.obj_const += c * W.move_penalty
                if (b, t) in x:
                    B.penalise(-c * W.move_penalty, x[b, t])
            if counts:
                best_t = counts.most_common(1)[0][0]
                if (b, best_t) in x:
                    m.AddHint(x[b, best_t], 1)      # warm start from old plan

    m.Minimize(cp_model.LinearExpr.WeightedSum(B.obj_vars, B.obj_coefs) + B.obj_const)
    m.AddAssumptions([lit for lit, _ in B.switches])

    # ---- solve --------------------------------------------------------------
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = req.time_limit_s
    solver.parameters.num_workers = req.workers
    status = solver.Solve(m)
    elapsed = round(time.perf_counter() - t0, 3)

    base_stats = {"guests": len(req.guests), "blocks": len(blocks), "tables": len(tables),
                  "variables": len(x), "hard_switches": len(B.switches),
                  "split_families": len(families)}

    if status == cp_model.INFEASIBLE:
        return SolveResponse(status="INFEASIBLE", solve_time_s=elapsed,
                             conflicts=_explain(solver, m, B, req), table_warmth=warmth,
                             stats=base_stats)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return SolveResponse(status="TIMEOUT" if status == cp_model.UNKNOWN else "INVALID_INPUT",
                             solve_time_s=elapsed, table_warmth=warmth, stats=base_stats,
                             conflicts=["No plan found within the time limit. "
                                        "Increase time_limit_s or relax some rules."]
                             if status == cp_model.UNKNOWN else [solver.StatusName(status)])

    # ---- read the answer -----------------------------------------------------
    assignment: dict[str, str] = {}
    for (b, t), var in x.items():
        if solver.Value(var):
            for g in blocks[b].guest_ids:
                assignment[g] = tables[t].id
    by_table: dict[str, list[str]] = {tab.id: [] for tab in tables}
    for g, tid in assignment.items():
        by_table[tid].append(g)

    moved = [g for g, tid in assignment.items() if g in prev and prev[g] != tid]

    return SolveResponse(
        status="OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE",
        assignment=assignment,
        tables=by_table,
        objective=int(solver.ObjectiveValue()),
        best_bound=solver.BestObjectiveBound(),
        solve_time_s=elapsed,
        moved_guests=moved,
        rule_reports=evaluate_rules(req, assignment, coldness, stage_cost),
        table_warmth=warmth,
        robustness=robustness_report(req, assignment, scenarios, scen_cold),
        stats={**base_stats, **plan_stats(req, assignment, coldness), "robust": robust},
    )


# ----------------------------------------------------------------------------
# Rules -> constraints
# ----------------------------------------------------------------------------
def _stage_cost(hall) -> dict[str, int]:
    """0 (closest to stage) .. 10 (furthest), per table."""
    if not hall.stage:
        return {t.id: 0 for t in hall.tables}
    d = {t.id: math.dist((t.x, t.y), (hall.stage["x"], hall.stage["y"])) for t in hall.tables}
    lo, hi = min(d.values()), max(d.values())
    span = (hi - lo) or 1.0
    return {tid: round(10 * (v - lo) / span) for tid, v in d.items()}


def _add_rule(B: _Builder, r: Rule, bl: list[int], lit, coldness, stage_cost) -> None:
    m, X, tables = B.m, B.X, B.tables
    T = range(len(tables))
    w = r.weight

    if r.type == "apart":
        for t in T:
            vars_t = [X(b, t) for b in bl if not isinstance(X(b, t), int)]
            if len(vars_t) < 2:
                continue
            if r.hard:
                m.Add(sum(vars_t) <= 1).OnlyEnforceIf(lit)
            else:
                # v = number of "extra" people from the list at this table
                v = m.NewIntVar(0, len(vars_t) - 1, "")
                m.Add(v >= sum(vars_t) - 1)
                B.penalise(w, v)

    elif r.type == "together":
        b0 = bl[0]
        for b in bl[1:]:
            if r.hard:
                for t in T:
                    a, c = X(b0, t), X(b, t)
                    if isinstance(a, int) and isinstance(c, int):
                        continue                    # both impossible: fine
                    m.Add(a == c).OnlyEnforceIf(lit)
            else:
                # same_t = 1 only if both blocks are at table t
                B.obj_const += w                    # pay w unless they end up together
                for t in T:
                    a, c = X(b0, t), X(b, t)
                    if isinstance(a, int) or isinstance(c, int):
                        continue
                    same = m.NewBoolVar("")
                    m.AddImplication(same, a)
                    m.AddImplication(same, c)
                    B.penalise(-w, same)

    elif r.type in ("pin", "avoid_table"):
        t = next(i for i, tab in enumerate(tables) if tab.id == r.table)
        for b in bl:
            v = X(b, t)
            if r.type == "pin":
                if r.hard:
                    if isinstance(v, int):
                        B.force_false(lit)      # impossible pin (e.g. wheelchair)
                    else:
                        m.Add(v == 1).OnlyEnforceIf(lit)
                else:
                    B.obj_const += w
                    B.penalise(-w, v)
            else:
                if r.hard:
                    if not isinstance(v, int):
                        m.Add(v == 0).OnlyEnforceIf(lit)
                else:
                    B.penalise(w, v)

    elif r.type in ("warm_seat", "near_stage"):
        cost = coldness if r.type == "warm_seat" else stage_cost
        limit = COLD_LIMIT_FOR_WARM_SEAT - 1 if r.type == "warm_seat" else STAGE_LIMIT_FOR_NEAR_STAGE
        for b in bl:
            for t in T:
                v = X(b, t)
                if isinstance(v, int):
                    continue
                c = cost[tables[t].id]
                if r.hard:
                    if c > limit:
                        m.Add(v == 0).OnlyEnforceIf(lit)
                else:
                    B.penalise(w * c, v)


# ----------------------------------------------------------------------------
# Infeasibility explanation
# ----------------------------------------------------------------------------
def _explain(solver: cp_model.CpSolver, m: cp_model.CpModel, B: _Builder,
             req: SolveRequest) -> list[str]:
    core = list(solver.SufficientAssumptionsForInfeasibility())
    if not core and B.switches:
        # Core extraction is most reliable single-threaded; retry quickly.
        s1 = cp_model.CpSolver()
        s1.parameters.num_workers = 1
        s1.parameters.max_time_in_seconds = min(10.0, req.time_limit_s)
        if s1.Solve(m) == cp_model.INFEASIBLE:
            core = list(s1.SufficientAssumptionsForInfeasibility())
    core = _minimise_core(m, B, core)
    by_index = {lit.Index(): msg for lit, msg in B.switches}
    reasons = [by_index[i] for i in core if i in by_index]
    if not reasons:
        return ["The hall layout cannot fit these families under the capacity limits "
                "(no single rule is to blame). Add tables or increase table capacity."]
    head = ("These rules cannot all be satisfied at the same time. "
            "Relax or remove at least one of them:")
    return [head] + reasons


def _minimise_core(m: cp_model.CpModel, B: _Builder, core: list[int]) -> list[int]:
    """Shrink a 'sufficient' set of conflicting rules to a *minimal* one.

    CP-SAT's core is guaranteed to be infeasible, but may include innocent
    rules. Deletion-based minimisation: try dropping each rule in turn; if the
    rest is still infeasible, the dropped rule was innocent - leave it out.
    The result is a Minimal Unsatisfiable Subset (MUS): removing ANY one rule
    from it makes the problem solvable, which is exactly what the user needs
    to know. Each check is a pure feasibility solve, so it is fast.
    """
    if len(core) <= 1:
        return core
    lits = {lit.Index(): lit for lit, _ in B.switches}
    m.ClearObjective()                      # feasibility only from here on
    current = list(core)
    for idx in list(core):
        trial = [i for i in current if i != idx]
        m.ClearAssumptions()
        m.AddAssumptions([lits[i] for i in trial])
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = 5.0
        s.parameters.num_workers = 1
        if s.Solve(m) == cp_model.INFEASIBLE:
            current = trial                 # still infeasible without it -> innocent
    return current
