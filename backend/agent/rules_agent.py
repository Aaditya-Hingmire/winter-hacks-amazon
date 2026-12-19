"""
Rules agent: turns the family's plain-language (often Hinglish) instructions
into typed `Rule` objects the solver understands.

    "Mohan chacha aur Raju chacha ko alag rakhna"
        -> Rule(type="apart", guests=["G001", "G003"], hard=True)

WHY AN AGENT AND NOT JUST ONE LLM CALL?
The sentence says "Mohan chacha", not "G001". There may be two Mohans.
So the model needs to *look things up*. In Strands Agents you give the model
Python functions decorated with @tool; the model decides when to call them
(the "agent loop": think -> call tool -> read result -> think -> answer).
Our tools search the guest list and table list, so the LLM never has to hold
400 guests in its prompt and never invents a guest id.

WHY STRUCTURED OUTPUT?
We pass a Pydantic model (ParsedRules). Strands forces the final answer into
that schema and validates it. Then we validate it AGAIN against the real
guest/table ids. The LLM proposes; deterministic code checks; the human
confirms in the UI; only then does the solver see the rules. The LLM is
never trusted with correctness - that is the solver's job.

OFFLINE MODE: if Bedrock is not configured (no AWS credentials, or
USE_LLM=false), `parse_rules` falls back to a small regex parser that handles
the common phrasings. The demo and the tests keep working without the cloud.
"""
from __future__ import annotations

import difflib
import os
import re
import unicodedata
from typing import Optional

from pydantic import BaseModel, Field

from solver.models import Rule

# ----------------------------------------------------------------------------
# Output schema for the LLM
# ----------------------------------------------------------------------------
class ParsedRules(BaseModel):
    rules: list[Rule] = Field(default_factory=list,
                              description="One rule per instruction. Use guest ids returned by "
                                          "find_guests and table ids returned by list_tables.")
    clarifications: list[str] = Field(default_factory=list,
                                      description="Questions for the user when a name is "
                                                  "ambiguous or an instruction is unclear.")


SYSTEM_PROMPT = """You convert Indian wedding seating instructions (English, Hindi or Hinglish)
into structured seating rules.

Rule types:
- apart: listed guests must NOT share a table ("alag rakhna", "door rakhna", "keep apart").
- together: listed guests should share a table ("saath bithana", "ek table pe").
- warm_seat: listed guests need a warm, non-draughty table ("heater ke paas", "thand", "warm").
- near_stage: listed guests should sit close to the stage ("stage ke paas", "pheras dikhne chahiye").
- pin: listed guests must sit at a specific table id.
- avoid_table: listed guests must not sit at a specific table id ("... pe mat bithana").

How to work:
1. For every person mentioned, call find_guests with their name and/or relation
   (e.g. "Mohan chacha" -> query "Mohan chacha"). Use ONLY ids that the tool returns.
2. If a name matches several guests equally well, do not guess: add a clarification
   question listing the candidates, and skip that rule.
3. For table references call list_tables.
4. Hard vs soft: words like "must", "zaroor", "bilkul", "never", "mat", "alag" (fights)
   and health/safety needs (cold for elders, wheelchair) are hard. Wishes like
   "achha hoga", "if possible", "should" are soft with weight 30-70.
5. Copy the user's original sentence into source_text. Give rules ids R1, R2, ...
"""


# ----------------------------------------------------------------------------
# Guest search (shared by the LLM tools and the offline parser)
# ----------------------------------------------------------------------------
RELATION_WORDS = {
    "chacha", "chachi", "mama", "mami", "bua", "fufa", "masi", "mausi", "mausa", "dadi",
    "dada", "nana", "nani", "papa", "mummy", "cousin", "kid", "friend", "ji", "uncle",
    "aunty", "auntie", "bhaiya", "didi", "bhabhi", "jiju",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).strip()


def search_guests(guests: list[dict], query: str, limit: int = 5) -> list[dict]:
    """Rank guests by how well `query` matches their name and relation.

    Scoring: each query word that is a relation word ("chacha") must match the
    guest's relation; other words are fuzzy-matched against name tokens
    (difflib ratio >= 0.8 handles 'Mohan' vs 'Mohun', 'Kamla' vs 'Kamala').
    """
    words = [w for w in _norm(query).split() if w]
    name_words = [w for w in words if w not in RELATION_WORDS]
    rel_words = [w for w in words if w in RELATION_WORDS and w not in ("ji",)]
    scored = []
    for g in guests:
        tokens = _norm(g["name"]).split()
        rel = _norm(g.get("relation", ""))
        score = 0.0
        matched = 0
        for w in name_words:
            best = max((difflib.SequenceMatcher(None, w, t).ratio() for t in tokens), default=0)
            if best >= 0.8:
                score += best * 2
                matched += 1
            else:
                score -= 1
        for w in rel_words:
            score += 1.0 if (w == rel or w in rel) else -0.5
        if score > 0:
            scored.append((score, matched == len(name_words), g))
    scored.sort(key=lambda p: -p[0])
    return [{"id": g["id"], "name": g["name"], "relation": g.get("relation", ""),
             "family_id": g["family_id"], "side": g.get("side", ""), "score": round(s, 2),
             "exact": exact}
            for s, exact, g in scored[:limit]]


# ----------------------------------------------------------------------------
# LLM path (Strands Agents + Amazon Bedrock)
# ----------------------------------------------------------------------------
def _llm_parse(text: str, guests: list[dict], hall: dict) -> ParsedRules:
    from strands import Agent, tool
    from strands.models.bedrock import BedrockModel

    @tool
    def find_guests(query: str) -> list[dict]:
        """Search the wedding guest list by name and/or relation (e.g. 'Mohan chacha',
        'Kamla dadi', 'Pinky bua'). Returns up to 5 best matches with their guest ids."""
        return search_guests(guests, query)

    @tool
    def list_tables(only_accessible: bool = False) -> list[dict]:
        """List hall tables with id, capacity, zone (bride/groom side), accessibility and
        position. Use this to resolve references like 'table 12' or 'the DJ table'."""
        return [{"id": t["id"], "capacity": t.get("capacity", 10), "zone": t.get("zone"),
                 "accessible": t.get("accessible", False), "x": t["x"], "y": t["y"]}
                for t in hall["tables"] if t.get("accessible") or not only_accessible]

    model = BedrockModel(
        model_id=os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6"),
        region_name=os.environ.get("BEDROCK_REGION", os.environ.get("AWS_REGION", "us-east-1")),
        temperature=0.0,
    )
    agent = Agent(model=model, tools=[find_guests, list_tables],
                  system_prompt=SYSTEM_PROMPT, callback_handler=None)
    result = agent(f"Seating instructions from the family:\n{text}",
                   structured_output_model=ParsedRules)
    return result.structured_output


# ----------------------------------------------------------------------------
# Offline path (regex) - handles the common phrasings for demos and tests
# ----------------------------------------------------------------------------
_TABLE = re.compile(r"\b(?:table\s*|t)(\d{1,2})\b", re.I)
_SPLIT_NAMES = re.compile(r"\s*(?:,|\band\b|\baur\b|&|\+)\s*", re.I)
_STOP = re.compile(r"\b(ko|ka|ki|ke|ji|should|must|please|keep|sit|be|seated|the|at|on|pe|par"
                   r"|alag|saath|together|apart|separate|tables?|heater|paas|near|stage|warm"
                   r"|mat|bithana|bithao|rakhna|rakho|not|away|from|wali|wale|thand|nahi|lagni"
                   r"|chahiye|dikhne|pheras|se|door|ek|hi|same|different|speaker|dj)\b", re.I)


def _names_in(sentence: str) -> list[str]:
    s = _TABLE.sub(" ", sentence)
    s = re.sub(r"\(.*?\)", " ", s)
    # Cut at the first keyword: names come first in these sentences.
    head = re.split(r"\b(ko|should|must|keep|sit|ke paas|near|at|on|pe)\b", s, maxsplit=1, flags=re.I)[0]
    if not head.strip():
        head = s
    parts = [p.strip() for p in _SPLIT_NAMES.split(head) if p and p.strip()]
    names = []
    for p in parts:
        cleaned = _STOP.sub(" ", p)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            names.append(cleaned)
    # "Mohan chacha aur Raju chacha" style: handled by the split above.
    # "Nana-nani": split hyphenated relation pairs.
    out = []
    for n in names:
        if "-" in n and all(w.lower() in RELATION_WORDS for w in n.split("-")):
            out.extend(n.split("-"))
        else:
            out.append(n)
    return out


def _offline_parse(text: str, guests: list[dict], hall: dict) -> ParsedRules:
    rules: list[Rule] = []
    questions: list[str] = []
    sentences = [s.strip() for s in re.split(r"[\n.;]+", text) if s.strip()]
    table_ids = {t["id"] for t in hall["tables"]}
    for sent in sentences:
        low = sent.lower()
        if re.search(r"\balag\b|apart|separate|door rakh|not together|different table", low):
            rtype, hard, weight = "apart", True, 100
        elif re.search(r"heater|thand|warm|cold|garam", low):
            rtype, hard, weight = "warm_seat", True, 100
        elif re.search(r"stage", low):
            rtype, hard, weight = "near_stage", False, 40
        elif re.search(r"\bmat\b|avoid|not at|away from|never at", low) and _TABLE.search(sent):
            rtype, hard, weight = "avoid_table", True, 100
        elif _TABLE.search(sent):
            rtype, hard, weight = "pin", True, 100
        elif re.search(r"saath|together|same table|ek table|ek hi table", low):
            rtype, hard, weight = "together", False, 60
        else:
            questions.append(f"Could not understand: \"{sent}\"")
            continue
        if re.search(r"if possible|achha hoga|accha hoga|try|prefer|should", low) and rtype != "apart":
            hard = False
            weight = min(weight, 60)

        table = None
        if rtype in ("pin", "avoid_table"):
            num = int(_TABLE.search(sent).group(1))
            table = f"T{num:02d}"
            if table not in table_ids:
                questions.append(f"Table {table} in \"{sent}\" does not exist.")
                continue

        ids: list[str] = []
        ok = True
        names = _names_in(sent)
        # If the sentence names a group ("college gang"), use tags.
        if re.search(r"college", low):
            ids = [g["id"] for g in guests if "college" in g.get("tags", [])]
            names = []
        for name in names:
            hits = search_guests(guests, name, limit=3)
            if not hits:
                questions.append(f"No guest matches \"{name}\" in \"{sent}\".")
                ok = False
                break
            opts = "; ".join(f"{h['name']} ({h['relation']}, {h['id']})" for h in hits)
            if not hits[0]["exact"]:
                questions.append(f"No guest is called \"{name}\". Closest: {opts}. Who did you mean?")
                ok = False
                break
            if len(hits) > 1 and hits[0]["score"] - hits[1]["score"] < 0.3:
                questions.append(f"\"{name}\" is ambiguous: {opts}. Which one?")
                ok = False
                break
            ids.append(hits[0]["id"])
        if not ok:
            continue
        ids = list(dict.fromkeys(ids))
        need = 2 if rtype in ("apart", "together") else 1
        if len(ids) < need:
            questions.append(f"Need {need} guests for \"{sent}\", found {len(ids)}.")
            continue
        rules.append(Rule(id=f"R{len(rules) + 1}", type=rtype, guests=ids, table=table,
                          hard=hard, weight=weight, source_text=sent))
    return ParsedRules(rules=rules, clarifications=questions)


# ----------------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------------
def parse_rules(text: str, guests: list[dict], hall: dict,
                use_llm: Optional[bool] = None) -> dict:
    """Parse instructions. Returns {"mode", "rules", "clarifications", "errors"}."""
    if use_llm is None:
        use_llm = os.environ.get("USE_LLM", "true").lower() == "true"
    mode, error = "offline", None
    parsed: ParsedRules
    if use_llm:
        try:
            parsed = _llm_parse(text, guests, hall)
            mode = "llm"
        except Exception as exc:                      # no creds, no model access, throttled ...
            error = f"LLM unavailable ({type(exc).__name__}: {str(exc)[:160]}); used offline parser."
            parsed = _offline_parse(text, guests, hall)
    else:
        parsed = _offline_parse(text, guests, hall)

    # Never trust ids blindly: drop rules that reference unknown guests/tables.
    gids = {g["id"] for g in guests}
    tids = {t["id"] for t in hall["tables"]}
    good, errors = [], [error] if error else []
    for r in parsed.rules:
        bad = [g for g in r.guests if g not in gids]
        if bad or (r.table and r.table not in tids):
            errors.append(f"Dropped rule {r.id}: unknown ids {bad or r.table}")
            continue
        good.append(r.model_dump())
    return {"mode": mode, "rules": good, "clarifications": parsed.clarifications, "errors": errors}
