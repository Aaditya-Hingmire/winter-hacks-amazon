"""
The day-of control room: apply a live event to the plan, then say who has to move.

    "heater 3 band ho gaya"  --events agent-->  HeaterFailure(heater_id="H3")
                             --apply_event-->   same request, H3.working = False
                             --solve(previous_plan=last plan)--> new plan
                             --move_list-->     "Sharma family (4): T12 -> T07"

WHY RE-SOLVE AND NOT PATCH BY HAND?
After a heater fails, "move the elders at the cold table" sounds easy, but the
warm tables they could go to are full, and making room means moving someone
else, who may be in an "apart" rule ... That chain is exactly what the solver
is good at. The stability penalty (S4 in solver.py) makes every move cost
something, so it only moves people when the alternative is worse, and the
hints start the search from the current plan.

Everything here is pure (no AWS, no HTTP), like the rest of the solver package.
"""
from __future__ import annotations

from collections import defaultdict

from .models import (GuestsArrived, Guest, HeaterFailure, HeaterRestored, NewRule,
                     NoShow, Rule, SolveRequest)


def apply_event(req: SolveRequest, ev) -> tuple[SolveRequest, str]:
    """Return a NEW request with the event applied, plus a one-line summary.

    Raises ValueError for events that point at things that do not exist
    (never trust ids, even from our own agent).
    """
    req = req.model_copy(deep=True)
    if isinstance(ev, (HeaterFailure, HeaterRestored)):
        heater = next((h for h in req.hall.heaters if h.id == ev.heater_id), None)
        if heater is None:
            raise ValueError(f"No heater called {ev.heater_id}. "
                             f"Heaters: {', '.join(h.id for h in req.hall.heaters)}")
        heater.working = isinstance(ev, HeaterRestored)
        return req, f"Heater {heater.id} {'is working again' if heater.working else 'failed'}"

    if isinstance(ev, GuestsArrived):
        return _add_guests(req, ev)

    if isinstance(ev, NoShow):
        return _remove_guests(req, ev)

    if isinstance(ev, NewRule):
        ids = {g.id for g in req.guests}
        missing = [g for g in ev.rule.guests if g not in ids]
        if missing:
            raise ValueError(f"New rule mentions unknown guests {missing}")
        used = {r.id for r in req.rules}
        rid = ev.rule.id if ev.rule.id not in used else _next_id(used, "R")
        req.rules.append(ev.rule.model_copy(update={"id": rid}))
        return req, f"New rule {rid}: {ev.rule.source_text or ev.rule.type}"

    raise ValueError(f"Unknown event {ev!r}")


def _next_id(used: set[str], prefix: str, width: int = 0) -> str:
    n = 1
    while f"{prefix}{n:0{width}d}" in used:
        n += 1
    return f"{prefix}{n:0{width}d}"


def family_label(guests: list[Guest], family_id: str) -> str:
    """'Sharma family' from the most common surname, or the family id."""
    members = [g for g in guests if g.family_id == family_id]
    if not members:
        return family_id
    surnames = defaultdict(int)
    for g in members:
        parts = g.name.split()
        if len(parts) > 1:
            surnames[parts[-1]] += 1
    return f"{max(surnames, key=surnames.get)} family" if surnames else members[0].name


def _add_guests(req: SolveRequest, ev: GuestsArrived) -> tuple[SolveRequest, str]:
    used = {g.id for g in req.guests}
    if ev.family_id:
        members = [g for g in req.guests if g.family_id == ev.family_id]
        if not members:
            raise ValueError(f"No family {ev.family_id}")
        fam_id, side = ev.family_id, members[0].side
        label = family_label(req.guests, fam_id)
    else:
        fam_id = _next_id({g.family_id for g in req.guests}, "LATE")
        side = ev.side
        label = f"{ev.family_name or 'Walk-in'} family"
    base = label.replace(" family", "")
    for i in range(ev.count):
        gid = _next_id(used, "L", 3)
        used.add(gid)
        req.guests.append(Guest(id=gid, name=f"{base} guest {i + 1}", family_id=fam_id,
                                side=side, age_group=ev.age_group,
                                wheelchair=ev.wheelchair and i == 0, relation="late arrival",
                                tags=["late"]))
    who = "person" if ev.count == 1 else "people"
    return req, f"{ev.count} more {who} arrived with the {label}"


def _remove_guests(req: SolveRequest, ev: NoShow) -> tuple[SolveRequest, str]:
    gone = set(ev.guest_ids)
    if ev.family_id:
        gone |= {g.id for g in req.guests if g.family_id == ev.family_id}
    known = {g.id for g in req.guests}
    if not gone or not gone <= known:
        raise ValueError(f"No-show mentions unknown guests or family: {sorted(gone - known) or ev.family_id}")
    label = family_label(req.guests, ev.family_id) if ev.family_id else f"{len(gone)} guest(s)"
    req.guests = [g for g in req.guests if g.id not in gone]
    # Rules that mention them: drop the names; drop the rule if it no longer makes sense.
    kept: list[Rule] = []
    for r in req.rules:
        rest = [g for g in r.guests if g not in gone]
        need = 2 if r.type in ("apart", "together") else 1
        if len(rest) >= need:
            kept.append(r.model_copy(update={"guests": rest}))
    req.rules = kept
    return req, f"{label} will not come ({len(gone)} seat(s) freed)"


def move_list(prev: dict[str, str], new: dict[str, str], guests: list[Guest],
              reason: str = "") -> dict:
    """Group the differences between two plans into instructions for venue staff.

    Returns {"moves": [{family, count, names, from, to, reason}],
             "new_seats": [{family, count, to}], "moved_count": n}
    Grouped by (family, from, to) because staff move families, not people.
    """
    by_id = {g.id: g for g in guests}
    moves: dict[tuple, list[str]] = defaultdict(list)
    seated: dict[tuple, list[str]] = defaultdict(list)
    for gid, table in new.items():
        g = by_id.get(gid)
        if g is None:
            continue
        if gid not in prev:
            seated[(g.family_id, table)].append(g.name)
        elif prev[gid] != table:
            moves[(g.family_id, prev[gid], table)].append(g.name)
    out_moves = [{"family": family_label(guests, f), "family_id": f, "count": len(names),
                  "names": names, "from": a, "to": b, "reason": reason}
                 for (f, a, b), names in sorted(moves.items(), key=lambda kv: (kv[0][1], kv[0][2]))]
    out_new = [{"family": family_label(guests, f), "family_id": f, "count": len(names),
                "names": names, "to": t} for (f, t), names in sorted(seated.items())]
    return {"moves": out_moves, "new_seats": out_new,
            "moved_count": sum(m["count"] for m in out_moves)}


def whatsapp_text(summary: str, plan: dict) -> str:
    """Plain text for the venue staff group. No markdown: it is pasted into WhatsApp."""
    lines = [f"Update: {summary}"]
    if not plan["moves"]:
        lines.append("No one needs to move.")
    for i, m in enumerate(plan["moves"], 1):
        lines.append(f"{i}. {m['family']} ({m['count']}): {m['from']} -> {m['to']}")
    for s in plan["new_seats"]:
        lines.append(f"Seat {s['family']} ({s['count']}) at {s['to']}")
    return "\n".join(lines)


__all__ = ["apply_event", "move_list", "whatsapp_text", "family_label"]
