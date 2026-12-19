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

from .models import Hall

R_HEAT = 3.5      # metres: where a heater's effect drops to half
R_DRAUGHT = 5.0   # metres: where a draught's effect drops to half

# Core-phase manual tags mapped onto the same 0..10 coldness scale.
TAG_COLDNESS = {"warm": 0, "neutral": 4, "cold": 10}


def _raw(hall: Hall, x: float, y: float) -> float:
    heat = sum(h.power / (1 + (math.dist((x, y), (h.x, h.y)) / R_HEAT) ** 2)
               for h in hall.heaters)
    cold = sum(o.draught / (1 + (math.dist((x, y), (o.x, o.y)) / R_DRAUGHT) ** 2)
               for o in hall.openings)
    return heat - cold


def warmth_grid(hall: Hall, step: float = 1.0) -> dict:
    """Warmth for a grid over the hall (used for the heat-map overlay).

    Returns {"step": s, "cols": c, "rows": r, "values": [[0..1]], "min": .., "max": ..}
    """
    cols = int(hall.width / step) + 1
    rows = int(hall.height / step) + 1
    raw = [[_raw(hall, c * step, r * step) for c in range(cols)] for r in range(rows)]
    flat = [v for row in raw for v in row]
    lo, hi = min(flat), max(flat)
    span = (hi - lo) or 1.0
    values = [[round((v - lo) / span, 3) for v in row] for row in raw]
    return {"step": step, "cols": cols, "rows": rows, "values": values, "min": lo, "max": hi}


def table_warmth(hall: Hall) -> dict[str, float]:
    """0..1 warmth for every table, normalised against the whole hall."""
    if not hall.heaters and not hall.openings:
        return {t.id: 0.5 for t in hall.tables}
    grid = warmth_grid(hall, step=1.0)
    lo, hi = grid["min"], grid["max"]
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
