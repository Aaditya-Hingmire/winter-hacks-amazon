"""
UNIQUE FEATURE: the Warmth Map.

Existing seating tools only know "who sits with whom". In a December wedding
on a lawn or in a half-open shamiana, *where* a table is matters just as much:
the table next to the entry gate gets a cold draught every time it opens, and
the table under a patio heater is the one every dadi wants.

Instead of asking the family to tag every table as warm/cold by hand, we
compute a warmth score for every point in the hall from the positions of the
heaters and openings (doors, open sides of the tent).

THE MODEL (a deliberately simple, explainable approximation):

    heat(p)    = sum over heaters  h:  power_h   / (1 + (d(p,h) / R_HEAT)^2)
    draught(p) = sum over openings o:  draught_o / (1 + (d(p,o) / R_DRAUGHT)^2)
    raw(p)     = heat(p) - draught(p)

* Radiant heat from a patio heater falls off roughly with the square of
  distance (inverse-square law). Using 1 + (d/R)^2 instead of d^2 avoids the
  value blowing up to infinity right next to the heater, and R sets "how far
  the heater reaches".
* A draught behaves similarly: strong at the door, fading into the hall.
* We then min-max normalise raw values over the whole hall to 0..1,
  so 1.0 = warmest spot in this hall, 0.0 = coldest spot.

The solver uses  coldness(table) = round(10 * (1 - warmth(table)))  as an
integer 0..10, multiplied by each guest's cold-sensitivity (elders 5, kids 2,
adults 1), so the warm tables go to the people who need them most.

This is not a CFD simulation, and the write-up should say so honestly: it is
a cheap, explainable proxy that beats manual tagging and gives a great visual.
"""
from __future__ import annotations

import math

from .models import Hall, Scenario

R_HEAT = 3.5      # metres: where a heater's effect drops to half
R_DRAUGHT = 5.0   # metres: where a draught's effect drops to half

# Core-phase manual tags mapped onto the same 0..10 coldness scale.
TAG_COLDNESS = {"warm": 0, "neutral": 4, "cold": 10}


def _raw(hall: Hall, x: float, y: float, heaters_off: frozenset[str] = frozenset(),
         draught_factor: float = 1.0, heat_factor: float = 1.0,
         as_designed: bool = False) -> float:
    """Heat minus draught at (x, y). Broken heaters (working=False) give no heat,
    unless as_designed=True, which is used only to fix the shared scale."""
    heat = sum(h.power / (1 + (math.dist((x, y), (h.x, h.y)) / R_HEAT) ** 2)
               for h in hall.heaters
               if h.id not in heaters_off and (h.working or as_designed))
    cold = sum(o.draught / (1 + (math.dist((x, y), (o.x, o.y)) / R_DRAUGHT) ** 2)
               for o in hall.openings)
    return heat_factor * heat - draught_factor * cold


def _raw_grid(hall: Hall, step: float, **scenario) -> list[list[float]]:
    cols = int(hall.width / step) + 1
    rows = int(hall.height / step) + 1
    return [[_raw(hall, c * step, r * step, **scenario) for c in range(cols)] for r in range(rows)]


def _base_range(hall: Hall, step: float = 1.0) -> tuple[float, float]:
    """Min and max of the hall AS DESIGNED (every heater on, normal draughts).

    Every warmth number is normalised against this one range. Then a heater
    that fails, or a colder night, shows up as tables getting colder, instead
    of the scale silently re-stretching so the coldest spot still reads 0.0.
    """
    flat = [v for row in _raw_grid(hall, step, as_designed=True) for v in row]
    return min(flat), max(flat)


def _scenario_args(heaters_off=(), draught_factor: float = 1.0, heat_factor: float = 1.0) -> dict:
    return {"heaters_off": frozenset(heaters_off), "draught_factor": draught_factor,
            "heat_factor": heat_factor}


def warmth_grid(hall: Hall, step: float = 1.0, heaters_off=(), draught_factor: float = 1.0,
                heat_factor: float = 1.0) -> dict:
    """Warmth for a grid over the hall (used for the heat-map overlay).

    Values are normalised against the hall as designed (_base_range), so with
    a heater off or a colder night the map visibly gets colder instead of
    re-stretching to fill 0..1 again. With nothing broken this is exactly the
    plain min-max map.

    Returns {"step": s, "cols": c, "rows": r, "values": [[0..1]], "min": .., "max": ..}
    """
    args = _scenario_args(heaters_off, draught_factor, heat_factor)
    raw = _raw_grid(hall, step, **args)
    rows, cols = len(raw), len(raw[0])
    lo, hi = _base_range(hall, step)
    span = (hi - lo) or 1.0
    values = [[round(min(1.0, max(0.0, (v - lo) / span)), 3) for v in row] for row in raw]
    return {"step": step, "cols": cols, "rows": rows, "values": values, "min": lo, "max": hi}


def table_warmth(hall: Hall) -> dict[str, float]:
    """0..1 warmth for every table, normalised against the whole hall."""
    if not hall.heaters and not hall.openings:
        return {t.id: 0.5 for t in hall.tables}
    lo, hi = _base_range(hall)
    span = (hi - lo) or 1.0
    return {t.id: round(min(1.0, max(0.0, (_raw(hall, t.x, t.y) - lo) / span)), 3)
            for t in hall.tables}


def table_coldness(hall: Hall, use_warmth_model: bool) -> tuple[dict[str, int], dict[str, float]]:
    """Integer coldness 0..10 per table, plus the 0..1 warmth used for display."""
    if use_warmth_model:
        w = table_warmth(hall)
        return {tid: round(10 * (1 - v)) for tid, v in w.items()}, w
    cold = {t.id: TAG_COLDNESS[t.warmth] for t in hall.tables}
    return cold, {tid: round(1 - c / 10, 2) for tid, c in cold.items()}


# ----------------------------------------------------------------------------
# Heater-proof planning: the same hall under several "what could go wrong" scenarios
# ----------------------------------------------------------------------------
LATE_NIGHT_DRAUGHT = 1.5   # after 11 pm the air outside is colder: draughts bite harder


def default_scenarios(hall: Hall) -> list[Scenario]:
    """N-1 contingency set: normal evening, each single heater failing, and a late night.

    N-1 is how power grids are planned: the system must still work if any ONE
    component fails. Two heaters failing at once is much rarer, and planning for
    every combination would make every table "cold" and the plan meaningless.
    """
    broken = [h.id for h in hall.heaters if not h.working]
    out = [Scenario(id="base", label="Right now" if broken else "Everything working")]
    out += [Scenario(id=f"{h.id}_off", label=f"Heater {h.id} fails", heaters_off=[h.id])
            for h in hall.heaters if h.working]
    if hall.openings:
        out.append(Scenario(id="late_night", label="Late night, colder draughts",
                            draught_factor=LATE_NIGHT_DRAUGHT))
    return out


def scenario_coldness(hall: Hall, scenarios: list[Scenario]) -> dict[str, dict[str, int]]:
    """Integer coldness 0..10 per table, for every scenario, on ONE shared scale.

    The shared scale matters. table_warmth() min-max normalises each hall to
    0..1, so if we normalised each scenario separately, switching off a heater
    would re-stretch the scale and the coldest table would still read 0.0
    "relative" warmth: the damage would be invisible. Instead every scenario
    is measured against the NORMAL evening's range and clamped, so a table that
    loses its heater really does get a higher coldness number.
    """
    if not hall.heaters and not hall.openings:
        return {s.id: {t.id: 5 for t in hall.tables} for s in scenarios}
    lo, hi = _base_range(hall)
    span = (hi - lo) or 1.0
    out: dict[str, dict[str, int]] = {}
    for s in scenarios:
        args = _scenario_args(s.heaters_off, s.draught_factor, s.heat_factor)
        out[s.id] = {
            # round warmth to 3 places first, exactly like table_warmth(), so the
            # "base" scenario reproduces the normal coldness numbers bit for bit
            t.id: round(10 * (1 - round(min(1.0, max(0.0, (_raw(hall, t.x, t.y, **args) - lo)
                                                     / span)), 3)))
            for t in hall.tables
        }
    return out
