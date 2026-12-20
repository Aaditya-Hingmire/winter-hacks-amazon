"""
Data models for the Shaadi Seating Solver.

Everything that enters or leaves the solver is one of these Pydantic models.
Pydantic gives us two things for free:
  1. Validation - a bad JSON payload fails loudly with a clear error
     instead of silently producing a wrong seating plan.
  2. A JSON schema - the rules agent (LLM) is forced to output exactly
     the `Rule` shape below, so its output can be validated before the
     solver ever sees it.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field, model_validator


# --------------------------------------------------------------------------
# Guests
# --------------------------------------------------------------------------
class AgeGroup(str, Enum):
    child = "child"
    adult = "adult"
    senior = "senior"   # 60-75
    elder = "elder"     # 75+  (dadi, nana ji ...)


class Guest(BaseModel):
    id: str
    name: str
    family_id: str = Field(
        description="Guests with the same family_id always sit together "
        "(split across neighbouring tables only if the family is bigger than a table)."
    )
    side: Literal["bride", "groom", "both"] = "both"
    age_group: AgeGroup = AgeGroup.adult
    wheelchair: bool = False
    relation: str = ""          # e.g. "chacha", "dadi", "college friend"
    tags: list[str] = []        # free-form, e.g. ["vip", "jain"]


# --------------------------------------------------------------------------
# Hall
# --------------------------------------------------------------------------
class Table(BaseModel):
    id: str
    x: float                    # metres from the left wall
    y: float                    # metres from the entrance wall
    capacity: int = 10
    accessible: bool = False    # room for a wheelchair, no step
    zone: Literal["bride", "groom", "neutral"] = "neutral"
    # Core-phase warmth tag. The Warmth Map feature (warmth.py) replaces
    # this with a value computed from heater / door positions.
    warmth: Literal["warm", "neutral", "cold"] = "neutral"


class Heater(BaseModel):
    id: str
    x: float
    y: float
    power: float = 1.0          # relative strength (1.0 = standard patio heater)
    working: bool = True        # False after a "heater failed" live event


class Opening(BaseModel):
    """A door, open side of a shamiana, or service entrance that lets cold air in."""
    id: str
    x: float
    y: float
    draught: float = 1.0        # relative strength of the cold draught


class Hall(BaseModel):
    name: str = "Banquet Hall"
    width: float = 40.0
    height: float = 30.0
    tables: list[Table]
    heaters: list[Heater] = []
    openings: list[Opening] = []
    stage: Optional[dict] = None   # {"x":..,"y":..} for drawing only
    neighbour_radius: float = 6.0  # metres: tables this close count as "neighbours"


# --------------------------------------------------------------------------
# Rules (the constraint language)
# --------------------------------------------------------------------------
RuleType = Literal[
    "apart",        # these guests must not share a table
    "together",     # these guests should share a table
    "warm_seat",    # these guests should get warm (non-draughty) tables
    "pin",          # these guests must sit at `table`
    "avoid_table",  # these guests must not sit at `table`
    "near_stage",   # these guests should sit close to the stage
]


class Rule(BaseModel):
    id: str
    type: RuleType
    guests: list[str] = Field(min_length=1)
    table: Optional[str] = None
    hard: bool = True
    weight: int = Field(default=50, ge=1, le=1000,
                        description="Importance when soft (ignored when hard).")
    source_text: str = ""       # the original sentence, kept for explanations

    @model_validator(mode="after")
    def _check(self) -> "Rule":
        if self.type in ("apart", "together") and len(self.guests) < 2:
            raise ValueError(f"Rule {self.id}: '{self.type}' needs at least 2 guests")
        if self.type in ("pin", "avoid_table") and not self.table:
            raise ValueError(f"Rule {self.id}: '{self.type}' needs a table id")
        return self


# --------------------------------------------------------------------------
# Live events (the day-of control room)
# --------------------------------------------------------------------------
# What can happen during the evening, as typed events. The events agent turns
# "heater 3 band ho gaya" into HeaterFailure(heater_id="H3"); Pydantic validates
# it (a discriminated union on `type`) and live.apply_event() changes the
# request. The LLM never edits the plan directly.
class HeaterFailure(BaseModel):
    type: Literal["heater_failure"] = "heater_failure"
    heater_id: str


class HeaterRestored(BaseModel):
    type: Literal["heater_restored"] = "heater_restored"
    heater_id: str


class GuestsArrived(BaseModel):
    """Extra people turned up: with an existing family (family_id) or as a new family."""
    type: Literal["guests_arrived"] = "guests_arrived"
    family_id: Optional[str] = None
    family_name: str = ""
    count: int = Field(ge=1, le=30)
    age_group: AgeGroup = AgeGroup.adult
    wheelchair: bool = False
    side: Literal["bride", "groom", "both"] = "both"


class NoShow(BaseModel):
    """A family (or some guests) will not come: free their seats, move nobody else."""
    type: Literal["no_show"] = "no_show"
    family_id: Optional[str] = None
    guest_ids: list[str] = []


class NewRule(BaseModel):
    type: Literal["new_rule"] = "new_rule"
    rule: Rule


LiveEvent = Annotated[Union[HeaterFailure, HeaterRestored, GuestsArrived, NoShow, NewRule],
                      Field(discriminator="type")]


# --------------------------------------------------------------------------
# Solver settings and I/O
# --------------------------------------------------------------------------
class Scenario(BaseModel):
    """One way the evening could go: some heaters off, draughts stronger, ...

    Heater-proof planning (N-1 contingency, as power grids do it) seats guests
    so that elders stay warm in *every* scenario, not just the one where all
    the equipment works.
    """
    id: str
    label: str
    heaters_off: list[str] = []
    draught_factor: float = Field(default=1.0, ge=0, le=5)   # >1: colder night / gate left open
    heat_factor: float = Field(default=1.0, ge=0, le=5)      # <1: heaters running low on gas


class Weights(BaseModel):
    """Soft-constraint weights. Bigger = more important. Integers because
    CP-SAT works with integer coefficients only."""
    cold_per_sensitivity: int = 10   # x guest cold-sensitivity x table coldness (0..10)
    wrong_side_zone: int = 3         # per guest seated in the other side's zone
    move_penalty: int = 40           # per guest moved during a re-solve


class SolveRequest(BaseModel):
    hall: Hall
    guests: list[Guest]
    rules: list[Rule] = []
    weights: Weights = Weights()
    previous_plan: Optional[dict[str, str]] = Field(
        default=None,
        description="guest_id -> table_id from an earlier plan. When given, the "
        "solver tries to keep these guests where they are (minimal-change re-solve).")
    use_warmth_model: bool = False   # turn on the Warmth Map feature
    robust: bool = Field(default=False, description="Heater-proof mode: guarantee that no "
                         "elder or senior sits at a cold table in ANY scenario (any one heater "
                         "failing, a colder late night). If that is impossible, the conflict "
                         "explanation says so like for any other hard rule.")
    scenarios: Optional[list[Scenario]] = Field(
        default=None, description="Scenarios for heater-proof mode and the robustness "
        "report. None = one per heater failure plus a late-night scenario.")
    time_limit_s: float = 8.0
    workers: int = 8


class RuleReport(BaseModel):
    rule_id: str
    satisfied: bool
    detail: str


class SolveResponse(BaseModel):
    status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "INVALID_INPUT", "TIMEOUT"]
    assignment: dict[str, str] = {}                 # guest_id -> table_id
    tables: dict[str, list[str]] = {}               # table_id -> [guest_id]
    objective: Optional[int] = None
    best_bound: Optional[float] = None
    solve_time_s: float = 0.0
    moved_guests: list[str] = []
    rule_reports: list[RuleReport] = []
    conflicts: list[str] = []                       # plain-language infeasibility reasons
    table_warmth: dict[str, float] = {}             # table_id -> 0..1 (1 = warmest)
    robustness: list[dict] = []                     # per scenario: elders on cold tables, exposure
    stats: dict = {}
