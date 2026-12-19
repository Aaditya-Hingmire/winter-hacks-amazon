"""Data model for the Shaadi Seating Solver.

An *event* is a plain JSON-compatible dict (so it can travel through API Gateway,
Step Functions and DynamoDB unchanged). `Event` parses it into typed objects and
groups guests into *households* -- the unit the solver actually seats. A household
(a couple and their kids, an elderly couple, a single friend) always sits at one
table; whole *families* are kept together as a soft preference.
"""
from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass, field

ELDER_AGE = 65        # gets "warm seat" priority
VERY_ELDER_AGE = 80   # gets extra priority when warm seats are scarce

RULE_TYPES = {"apart", "together", "pin", "avoid_table"}


@dataclass
class Table:
    id: str
    capacity: int
    x: float = 0.0
    y: float = 0.0
    zone: str = "Z0"
    side: str = "neutral"          # "bride" | "groom" | "neutral"
    draughty: bool = False         # near the entrance / open side of the shamiana
    near_heater: bool = False
    accessible: bool = False       # step-free, room for a wheelchair
    wheelchair_slots: int = 0      # chairs that can be removed for wheelchairs
    near_stage: bool = False


@dataclass
class Guest:
    id: str
    name: str
    household: str
    family: str | None = None
    side: str = "neutral"
    age: int = 30
    wheelchair: bool = False
    close_family: bool = False     # immediate family of the couple
    groups: list[str] = field(default_factory=list)   # friend groups, e.g. "bride_college"
    relation: str | None = None    # free text, e.g. "Mohan chacha"


@dataclass
class Rule:
    id: str
    type: str                      # apart | together | pin | avoid_table
    guests: list[str]
    table: str | None = None
    note: str = ""


@dataclass
class Household:
    id: str
    members: list[Guest]

    @property
    def size(self) -> int:
        return len(self.members)

    @property
    def elder_weight(self) -> int:
        """Priority for warm seats: 2 per guest aged 65-79, 3 per guest aged 80+."""
        return sum(3 if g.age >= VERY_ELDER_AGE else 2 if g.age >= ELDER_AGE else 0
                   for g in self.members)

    @property
    def n_wheelchair(self) -> int:
        return sum(g.wheelchair for g in self.members)

    @property
    def n_close(self) -> int:
        return sum(g.close_family for g in self.members)

    @property
    def family(self) -> str | None:
        return next((g.family for g in self.members if g.family), None)

    @property
    def side(self) -> str:
        return Counter(g.side for g in self.members).most_common(1)[0][0]

    @property
    def groups(self) -> set[str]:
        return {grp for g in self.members for grp in g.groups}

    @property
    def label(self) -> str:
        head = self.members[0].name
        return head if self.size == 1 else f"{head} (+{self.size - 1})"


class Event:
    def __init__(self, data: dict):
        self.raw = data
        self.name = data.get("event", {}).get("name", "Wedding")
        self.tables: list[Table] = [Table(**t) for t in data["tables"]]
        self.table_by_id = {t.id: t for t in self.tables}
        self.guests: dict[str, Guest] = {}
        for g in data["guests"]:
            guest = Guest(**g)
            self.guests[guest.id] = guest
        hh: dict[str, list[Guest]] = {}
        for g in self.guests.values():
            hh.setdefault(g.household, []).append(g)
        self.households = [Household(hid, members) for hid, members in hh.items()]
        self.household_by_id = {h.id: h for h in self.households}
        self.rules = [Rule(**r) for r in data.get("rules", [])]
        self.weights = data.get("weights", {})

    def household_of(self, guest_id: str) -> Household:
        return self.household_by_id[self.guests[guest_id].household]

    @property
    def total_seats(self) -> int:
        return sum(t.capacity for t in self.tables)

    def input_errors(self) -> list[str]:
        """Malformed input (as opposed to rules that conflict with each other)."""
        errs = []
        if len(self.table_by_id) != len(self.tables):
            errs.append("Duplicate table ids.")
        if len(self.guests) != len(self.raw["guests"]):
            errs.append("Duplicate guest ids.")
        for r in self.rules:
            if r.type not in RULE_TYPES:
                errs.append(f"Rule {r.id}: unknown type '{r.type}'.")
            for gid in r.guests:
                if gid not in self.guests:
                    errs.append(f"Rule {r.id}: unknown guest '{gid}'.")
            if r.type in ("pin", "avoid_table") and r.table not in self.table_by_id:
                errs.append(f"Rule {r.id}: unknown table '{r.table}'.")
        return errs


def apply_changes(data: dict, changes: dict) -> dict:
    """Return a new event dict with late changes applied.

    changes = {
      "add_guests":    [guest dicts],
      "remove_guests": [guest ids],
      "update_guests": [{"id": ..., <fields to change>}],
      "add_rules":     [rule dicts],
      "remove_rules":  [rule ids],
    }
    """
    new = copy.deepcopy(data)
    removed = set(changes.get("remove_guests", []))
    new["guests"] = [g for g in new["guests"] if g["id"] not in removed]
    by_id = {g["id"]: g for g in new["guests"]}
    for patch in changes.get("update_guests", []):
        by_id[patch["id"]].update({k: v for k, v in patch.items() if k != "id"})
    new["guests"].extend(copy.deepcopy(changes.get("add_guests", [])))

    drop_rules = set(changes.get("remove_rules", []))
    rules = []
    for r in new.get("rules", []) + copy.deepcopy(changes.get("add_rules", [])):
        if r["id"] in drop_rules:
            continue
        r["guests"] = [g for g in r["guests"] if g not in removed]
        need = 2 if r["type"] in ("apart", "together") else 1
        if len(r["guests"]) >= need:
            rules.append(r)
    new["rules"] = rules
    return new
