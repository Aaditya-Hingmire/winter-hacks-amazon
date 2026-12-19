"""
Step 1 of solving: turn 400 guests into ~100 "blocks".

WHY: A family always sits together, so there is no point letting the solver
decide each family member's table separately. If the Sharma family (6 people)
is one block, the solver makes ONE decision instead of six, and it can never
accidentally split them up. This shrinks the search space massively:

    guest-level model : 400 guests x 40 tables = 16,000 yes/no variables
    block-level model : ~110 blocks x 40 tables =  4,400 yes/no variables

and removes a whole class of constraints ("keep family together").

BIG FAMILIES: an Indian joint family of 14 does not fit on a 10-seat table.
Such a family is split into balanced "parts" (7 + 7, not 10 + 4) and the
solver is told the parts must sit at neighbouring tables.

SEAT UNITS: a wheelchair needs the space of about two chairs, so a wheelchair
user counts as WHEELCHAIR_SEATS seat units when we check table capacity.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .models import AgeGroup, Guest

WHEELCHAIR_SEATS = 2

# How strongly each age group feels the cold (used by the warmth objective).
# Adults are 0 on purpose: otherwise a family of 8 adults would "outvote"
# a dadi-dada couple for the warm table. Warm seats go to elders and kids.
COLD_SENSITIVITY = {
    AgeGroup.child: 2,
    AgeGroup.adult: 0,
    AgeGroup.senior: 3,
    AgeGroup.elder: 6,
}


@dataclass
class Block:
    id: str
    family_id: str
    guest_ids: list[str]
    seats: int                       # seat units needed (wheelchair = 2)
    part: int = 0                    # 0..n_parts-1 for split families
    n_parts: int = 1
    needs_accessible: bool = False
    side: str = "both"
    cold_sensitivity: int = 0        # sum over members
    side_counts: dict = field(default_factory=dict)


def seat_units(g: Guest) -> int:
    return WHEELCHAIR_SEATS if g.wheelchair else 1


def _balanced_split(members: list[Guest], max_seats: int) -> list[list[Guest]]:
    """Split a family into the fewest parts that fit, as evenly as possible.

    Greedy: sort members by seat units (wheelchair users first) and always
    drop the next member into the currently emptiest part. This is the classic
    LPT (longest processing time) heuristic for balanced partitioning.
    """
    total = sum(seat_units(g) for g in members)
    n_parts = math.ceil(total / max_seats)
    while True:
        parts: list[list[Guest]] = [[] for _ in range(n_parts)]
        loads = [0] * n_parts
        for g in sorted(members, key=lambda g: -seat_units(g)):
            i = min(range(n_parts), key=lambda k: loads[k])
            parts[i].append(g)
            loads[i] += seat_units(g)
        if max(loads) <= max_seats:
            return parts
        n_parts += 1                    # extremely rare: needs one more part


def build_blocks(guests: list[Guest], max_table_seats: int,
                 accessible_max_seats: int | None = None) -> tuple[list[Block], dict[str, str]]:
    """Group guests by family_id into blocks.

    Returns (blocks, guest_id -> block_id).
    """
    by_family: dict[str, list[Guest]] = defaultdict(list)
    for g in guests:
        by_family[g.family_id].append(g)

    blocks: list[Block] = []
    guest_block: dict[str, str] = {}

    for fam_id, members in by_family.items():
        total = sum(seat_units(g) for g in members)
        has_wc = any(g.wheelchair for g in members)
        # A family with a wheelchair user must fit an accessible table, which
        # may be smaller than the biggest table in the hall.
        limit = max_table_seats
        if has_wc and accessible_max_seats:
            limit = accessible_max_seats

        groups = [members] if total <= limit else _balanced_split(members, limit)
        n = len(groups)
        for i, grp in enumerate(groups):
            bid = fam_id if n == 1 else f"{fam_id}#{i + 1}"
            sides = Counter(g.side for g in grp)
            blk = Block(
                id=bid,
                family_id=fam_id,
                guest_ids=[g.id for g in grp],
                seats=sum(seat_units(g) for g in grp),
                part=i,
                n_parts=n,
                needs_accessible=any(g.wheelchair for g in grp),
                side=sides.most_common(1)[0][0],
                cold_sensitivity=sum(COLD_SENSITIVITY[g.age_group] for g in grp),
                side_counts=dict(sides),
            )
            blocks.append(blk)
            for g in grp:
                guest_block[g.id] = bid
    return blocks, guest_block
