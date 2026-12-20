"""
Events agent: turns what the coordinator types on the day into typed LiveEvents.

    "heater 3 band ho gaya"            -> HeaterFailure(heater_id="H3")
    "Gupta ji ke 4 log extra aaye"     -> GuestsArrived(family_id="F012", count=4)
    "Mehta family nahi aayegi"         -> NoShow(family_id="F047")
    "Raju chacha ko Pinky bua se alag rakhna" -> NewRule(apart ...)

Same design as the rules agent (read rules_agent.py first):
  * The LLM (Strands + Bedrock) looks guests and heaters up with tools, so it
    never invents an id, and answers in a validated schema (ParsedEvents).
  * The ids are checked AGAIN against the real hall and guest list.
  * If a name is ambiguous it asks ("which Sharma?") instead of guessing.
  * Without AWS (USE_LLM=false) a small regex parser handles the common phrasings.
"""
from __future__ import annotations

import os
import re
from typing import Optional

from pydantic import BaseModel, Field, TypeAdapter

from agent.rules_agent import _norm, _offline_parse, search_guests
from solver.models import (AgeGroup, GuestsArrived, HeaterFailure, HeaterRestored, LiveEvent,
                           NewRule, NoShow)

_EVENTS = TypeAdapter(list[LiveEvent])


class ParsedEvents(BaseModel):
    events: list[LiveEvent] = Field(default_factory=list,
                                    description="What happened, in order. Use ids from the tools.")
    clarifications: list[str] = Field(default_factory=list,
                                      description="Questions when a name or heater is unclear.")


SYSTEM_PROMPT = """You are the control-room assistant at an Indian winter wedding.
The coordinator tells you, in English, Hindi or Hinglish, what just happened.
Turn it into structured events:
- heater_failure {heater_id}: a heater stopped ("band ho gaya", "kharab", "gas khatam", "off").
- heater_restored {heater_id}: a heater works again ("chalu ho gaya", "theek ho gaya").
- guests_arrived {family_id or family_name, count, age_group, wheelchair}: extra people came
  ("4 log extra aaye", "2 bachche aur aaye"). Use family_id of the guest they came with.
- no_show {family_id or guest_ids}: someone will not come ("nahi aayenge", "cancel").
- new_rule {rule}: a new seating wish (same rule types as the planner: apart, together,
  warm_seat, near_stage, pin, avoid_table).
Always call find_guests for every person and list_heaters for heaters. Use ONLY returned ids.
If a name matches several families, ask instead of guessing (add a clarification).
"""

# ----------------------------------------------------------------------------
# Offline parser
# ----------------------------------------------------------------------------
_NUM_WORDS = {"ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4,
              "four": 4, "paanch": 5, "panch": 5, "five": 5, "chhe": 6, "che": 6, "six": 6,
              "saat": 7, "seven": 7, "aath": 8, "eight": 8, "nau": 9, "nine": 9, "das": 10,
              "ten": 10}
_HEATER = re.compile(r"\bheater\s*(?:no\.?|number|#)?\s*(h?\d+)\b|\b(h\d+)\b", re.I)
_FAIL = re.compile(r"band|kharab|khatam|bujh|off|fail|broke|stopped|not working|nahi chal"
                   r"|dead|gas (?:khatam|over)", re.I)
_RESTORE = re.compile(r"chalu|theek|thik|fixed|wapas|restored|working again|back on|\bon\b", re.I)
_ARRIVE = re.compile(r"aaye|aa gaye|aagaye|aayi|aa gayi|arrived|came|turned up|extra|walk.?in", re.I)
_NOSHOW = re.compile(r"nahi aa|nahin aa|not coming|won'?t come|cancel|no.?show|nahi aayeg"
                     r"|nahi aaenge|nahi pahunch", re.I)
_COUNT = re.compile(r"\b(\d{1,2}|" + "|".join(_NUM_WORDS) + r")\s+(?:log|people|guests|members"
                    r"|bachch?e|kids|children|buzurg|elders|aur|more|extra|adults?)\b", re.I)
_NAME_CUT = re.compile(r"\b(ke|ki|ka|ko|family|parivaar|ghar|wale|with|ji ke|ke saath"
                       r"|nahi|nahin|not|won'?t|will|\d+)\b", re.I)


def _count(text: str) -> int:
    m = _COUNT.search(text)
    if not m:
        return 1
    tok = m.group(1).lower()
    return int(tok) if tok.isdigit() else _NUM_WORDS[tok]


def _family_of(text: str, guests: list[dict]) -> tuple[Optional[str], Optional[str]]:
    """Find which family a sentence talks about. Returns (family_id, question)."""
    head = _NAME_CUT.split(text, maxsplit=1)[0].strip()
    head = re.sub(r"\b(aaj|abhi|just|now|the|wedding|shaadi|mein|me)\b", " ", head, flags=re.I)
    head = re.sub(r"\s+", " ", head).strip()
    if not head:
        return None, None
    hits = search_guests(guests, head, limit=5)
    if not hits or not hits[0]["exact"]:
        return None, f"Which family is \"{head}\"? No guest matches that name."
    top = [h for h in hits if hits[0]["score"] - h["score"] < 0.3]
    families = {h["family_id"] for h in top}
    if len(families) > 1:
        opts = "; ".join(f"{h['name']} ({h['relation'] or h['family_id']})" for h in top[:4])
        return None, f"\"{head}\" matches more than one family: {opts}. Which one?"
    return hits[0]["family_id"], None


def _offline_events(text: str, guests: list[dict], hall: dict) -> ParsedEvents:
    events, questions = [], []
    heater_ids = {h["id"].upper(): h["id"] for h in hall.get("heaters", [])}
    for sent in [s.strip() for s in re.split(r"[\n.;]+", text) if s.strip()]:
        low = sent.lower()
        hm = _HEATER.search(sent)
        if hm and (_FAIL.search(low) or _RESTORE.search(low)):
            raw = (hm.group(1) or hm.group(2)).upper()
            hid = heater_ids.get(raw if raw.startswith("H") else f"H{raw}")
            if hid is None:
                questions.append(f"There is no heater \"{raw}\". Heaters: {', '.join(heater_ids.values())}.")
                continue
            failed = bool(_FAIL.search(low)) and not re.search(r"chalu|theek|thik|fixed|wapas", low)
            events.append(HeaterFailure(heater_id=hid) if failed else HeaterRestored(heater_id=hid))
            continue
        if _NOSHOW.search(low):
            fam, q = _family_of(sent, guests)
            if fam:
                events.append(NoShow(family_id=fam))
            else:
                questions.append(q or f"Who will not come? \"{sent}\"")
            continue
        if _ARRIVE.search(low):
            fam, q = _family_of(sent, guests)
            if q:
                questions.append(q)
                continue
            age = (AgeGroup.child if re.search(r"bachch?e|bacche|kids?|children", low) else
                   AgeGroup.elder if re.search(r"buzurg|elders?|dadi|dada|nani|nana", low) else
                   AgeGroup.adult)
            events.append(GuestsArrived(family_id=fam, family_name="" if fam else "Walk-in",
                                        count=_count(sent), age_group=age,
                                        wheelchair="wheelchair" in low))
            continue
        # Anything else may be a new seating wish: reuse the rules parser.
        parsed = _offline_parse(sent, guests, hall)
        events += [NewRule(rule=r) for r in parsed.rules]
        questions += parsed.clarifications
    return ParsedEvents(events=events, clarifications=questions)


# ----------------------------------------------------------------------------
# LLM path (Strands Agents + Amazon Bedrock)
# ----------------------------------------------------------------------------
def _llm_events(text: str, guests: list[dict], hall: dict) -> ParsedEvents:
    from strands import Agent, tool
    from strands.models.bedrock import BedrockModel

    @tool
    def find_guests(query: str) -> list[dict]:
        """Search the guest list by name and/or relation ('Gupta ji', 'Kamla dadi').
        Returns up to 5 matches with guest id and family_id."""
        return search_guests(guests, query)

    @tool
    def list_heaters() -> list[dict]:
        """List the hall's heaters with id, position and whether each is working now."""
        return [{"id": h["id"], "x": h["x"], "y": h["y"], "working": h.get("working", True)}
                for h in hall.get("heaters", [])]

    model = BedrockModel(
        model_id=os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6"),
        region_name=os.environ.get("BEDROCK_REGION", os.environ.get("AWS_REGION", "us-east-1")),
        temperature=0.0,
    )
    agent = Agent(model=model, tools=[find_guests, list_heaters],
                  system_prompt=SYSTEM_PROMPT, callback_handler=None)
    result = agent(f"Update from the coordinator:\n{text}", structured_output_model=ParsedEvents)
    return result.structured_output


# ----------------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------------
def parse_events(text: str, guests: list[dict], hall: dict,
                 use_llm: Optional[bool] = None) -> dict:
    """Returns {"mode", "events": [dict], "clarifications", "errors"}."""
    if use_llm is None:
        use_llm = os.environ.get("USE_LLM", "true").lower() == "true"
    mode, errors = "offline", []
    if use_llm:
        try:
            parsed = _llm_events(text, guests, hall)
            mode = "llm"
        except Exception as exc:                      # no creds, no model access, throttled ...
            errors.append(f"LLM unavailable ({type(exc).__name__}: {str(exc)[:160]}); "
                          f"used offline parser.")
            parsed = _offline_events(text, guests, hall)
    else:
        parsed = _offline_events(text, guests, hall)

    # Never trust ids blindly, not even our own parser's.
    gids = {g["id"] for g in guests}
    fids = {g["family_id"] for g in guests}
    hids = {h["id"] for h in hall.get("heaters", [])}
    good = []
    for ev in parsed.events:
        bad = None
        if isinstance(ev, (HeaterFailure, HeaterRestored)) and ev.heater_id not in hids:
            bad = ev.heater_id
        elif isinstance(ev, (GuestsArrived, NoShow)) and ev.family_id and ev.family_id not in fids:
            bad = ev.family_id
        elif isinstance(ev, NoShow) and any(g not in gids for g in ev.guest_ids):
            bad = ev.guest_ids
        elif isinstance(ev, NewRule) and any(g not in gids for g in ev.rule.guests):
            bad = ev.rule.guests
        if bad:
            errors.append(f"Dropped {ev.type}: unknown id {bad}")
        else:
            good.append(ev.model_dump(mode="json"))
    return {"mode": mode, "events": good, "clarifications": parsed.clarifications,
            "errors": errors}


def validate_events(raw: list[dict]) -> list:
    """Typed events from JSON (quick-action buttons in the UI send these directly)."""
    return _EVENTS.validate_python(raw)
