"""
Business logic behind every API route. Pure functions: dict in, dict out.

Both the AWS Lambda handler (lambda_handler.py) and the local FastAPI dev
server (local_server.py) call these, so local and cloud behave identically.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from agent.events_agent import parse_events, validate_events
from agent.rules_agent import parse_rules
from solver import SolveRequest, explain_seat, solve, warmth_grid
from solver.live import apply_event, move_list, whatsapp_text
from solver.models import Hall, Scenario

DATA = Path(__file__).resolve().parents[1] / "data"


# ----------------------------------------------------------------------------
# Storage: DynamoDB in the cloud, JSON files locally
# ----------------------------------------------------------------------------
class PlanStore:
    """Saves every plan version so a late RSVP can be re-solved against the
    last published plan.  Key design (DynamoDB):

        PK  event_id  (string)   e.g. "sharma-agarwal-wedding"
        SK  version   (number)   1, 2, 3 ...  (Query with ScanIndexForward=False
                                              + Limit=1 gives the latest)
    """

    def __init__(self):
        self.table_name = os.environ.get("PLANS_TABLE")
        if self.table_name:
            import boto3
            self.table = boto3.resource("dynamodb").Table(self.table_name)
        else:
            self.dir = Path(os.environ.get("LOCAL_PLAN_DIR", Path.cwd() / ".plans"))
            self.dir.mkdir(parents=True, exist_ok=True)

    def latest(self, event_id: str) -> dict | None:
        if self.table_name:
            from boto3.dynamodb.conditions import Key
            resp = self.table.query(KeyConditionExpression=Key("event_id").eq(event_id),
                                    ScanIndexForward=False, Limit=1)
            items = resp.get("Items", [])
            return json.loads(items[0]["body"]) if items else None
        files = sorted(self.dir.glob(f"{event_id}__v*.json"),
                       key=lambda p: int(p.stem.split("__v")[1]))
        return json.loads(files[-1].read_text()) if files else None

    def save(self, event_id: str, body: dict, label: str = "Seated everyone",
             moved: int = 0) -> int:
        """Append a version. `label` + `moved` are stored as small attributes next
        to the body, so the history timeline can be read without the 100 KB bodies:
        an event-sourced log of everything that happened to the plan."""
        prev = self.latest(event_id)
        version = (prev or {}).get("version", 0) + 1
        saved_at = int(time.time())
        body = {**body, "version": version, "saved_at": saved_at, "label": label, "moved": moved}
        if self.table_name:
            # DynamoDB items are limited to 400 KB; a 400-guest plan is ~100 KB.
            self.table.put_item(Item={"event_id": event_id, "version": version,
                                      "label": label, "moved": moved, "saved_at": saved_at,
                                      "body": json.dumps(body)})
        else:
            (self.dir / f"{event_id}__v{version}.json").write_text(json.dumps(body))
        return version

    def history(self, event_id: str) -> list[dict]:
        """Every version's label, newest first (Query with a projection, no bodies)."""
        if self.table_name:
            from boto3.dynamodb.conditions import Key
            resp = self.table.query(
                KeyConditionExpression=Key("event_id").eq(event_id), ScanIndexForward=False,
                ProjectionExpression="#v, #l, moved, saved_at",
                ExpressionAttributeNames={"#v": "version", "#l": "label"})
            return [{"version": int(i["version"]), "label": i.get("label", ""),
                     "moved": int(i.get("moved", 0)), "saved_at": int(i.get("saved_at", 0))}
                    for i in resp.get("Items", [])]
        out = []
        for p in self.dir.glob(f"{event_id}__v*.json"):
            b = json.loads(p.read_text())
            out.append({"version": b["version"], "label": b.get("label", ""),
                        "moved": b.get("moved", 0), "saved_at": b.get("saved_at", 0)})
        return sorted(out, key=lambda r: -r["version"])


_store: PlanStore | None = None


def store() -> PlanStore:
    global _store
    if _store is None:
        _store = PlanStore()
    return _store


# ----------------------------------------------------------------------------
# Route handlers
# ----------------------------------------------------------------------------
def get_sample() -> dict:
    return {"hall": json.loads((DATA / "sample_hall.json").read_text()),
            "guests": json.loads((DATA / "sample_guests.json").read_text()),
            "rules": json.loads((DATA / "sample_rules.json").read_text())}


def post_parse_rules(body: dict) -> dict:
    return parse_rules(body["text"], body["guests"], body["hall"], body.get("use_llm"))


def post_solve(body: dict) -> dict:
    """Solve. Optional body["event_id"]: save the result as a new plan version.
    Optional body["resolve_from_latest"]: use the latest saved plan as previous_plan."""
    event_id = body.pop("event_id", None)
    from_latest = body.pop("resolve_from_latest", False)
    if from_latest and event_id and not body.get("previous_plan"):
        latest = store().latest(event_id)
        if latest:
            body["previous_plan"] = latest["result"]["assignment"]
    req = SolveRequest.model_validate(body)
    if os.environ.get("SOLVER_WORKERS"):
        req.workers = int(os.environ["SOLVER_WORKERS"])
    res = solve(req).model_dump()
    if event_id and res["status"] in ("OPTIMAL", "FEASIBLE"):
        label = (f"Re-seated ({len(res['moved_guests'])} moved)" if req.previous_plan
                 else "Seated everyone" + (" (heater-proof)" if req.robust else ""))
        res["version"] = store().save(event_id, {"request": req.model_dump(mode="json"),
                                                 "result": res}, label=label,
                                      moved=len(res["moved_guests"]))
        res["event_id"] = event_id
    return res


def post_explain(body: dict) -> dict:
    req = SolveRequest.model_validate(body["request"])
    return {"guest_id": body["guest_id"],
            "reasons": explain_seat(req, body["assignment"], body["guest_id"],
                                    body.get("table_warmth", {}))}


def post_warmth(body: dict) -> dict:
    hall = Hall.model_validate(body["hall"])
    return warmth_grid(hall, step=body.get("step", 1.0), heaters_off=body.get("heaters_off", []),
                       draught_factor=body.get("draught_factor", 1.0))


def post_live_event(body: dict) -> dict:
    """The control room. body: {event_id, text} or {event_id, events: [...]}.

    1. Load the latest plan version for this wedding.
    2. Text -> typed events (events agent), or take typed events from a button.
    3. Apply each event to the request (pure code, ids checked).
    4. Re-solve with the latest plan as the anchor (minimal change).
    5. Save a new version labelled with what happened; return the move list.
    """
    event_id = body["event_id"]
    latest = store().latest(event_id)
    if not latest:
        raise ValueError("No plan saved for this wedding yet. Seat everyone first.")
    req = SolveRequest.model_validate(latest["request"])
    prev = latest["result"]["assignment"]

    parsed = {"mode": "direct", "clarifications": [], "errors": []}
    if body.get("events"):
        events = validate_events(body["events"])
    else:
        text = (body.get("text") or "").strip()
        if not text:
            raise ValueError("Say what happened, e.g. \"heater 3 band ho gaya\".")
        parsed = parse_events(text, [g.model_dump(mode="json") for g in req.guests],
                              req.hall.model_dump(mode="json"), body.get("use_llm"))
        events = validate_events(parsed["events"])
    if not events:
        return {"status": "NEEDS_CLARIFICATION", "clarifications": parsed["clarifications"]
                or ["I could not tell what happened. Try \"heater 2 band ho gaya\"."],
                "errors": parsed["errors"], "mode": parsed["mode"]}

    summaries = []
    for ev in events:
        req, summary = apply_event(req, ev)
        summaries.append(summary)
    summary = "; ".join(summaries)
    req.previous_plan = {g: t for g, t in prev.items() if g in {x.id for x in req.guests}}
    # On the day the promise is "no elder is cold RIGHT NOW", for every plan.
    # Re-applying N-1 here would protect against a SECOND failure on top of this
    # one (N-2) and reshuffle the hall; a heater-proof plan already kept its
    # elders warm through this failure, so it typically needs no moves at all.
    req.robust = True
    req.scenarios = [Scenario(id="base", label="Right now")]
    if os.environ.get("SOLVER_WORKERS"):
        req.workers = int(os.environ["SOLVER_WORKERS"])
    res = solve(req).model_dump()
    out = {"status": res["status"], "summary": summary, "mode": parsed["mode"],
           "clarifications": parsed["clarifications"], "errors": parsed["errors"],
           "events": [e.model_dump(mode="json") for e in events]}
    if res["status"] not in ("OPTIMAL", "FEASIBLE"):
        # The old plan stays the live one; tell the coordinator why it can't adapt.
        return {**out, "conflicts": res["conflicts"]}
    moves = move_list(prev, res["assignment"], req.guests, reason=summary)
    version = store().save(event_id, {"request": req.model_dump(mode="json"), "result": res},
                           label=summary, moved=moves["moved_count"])
    return {**out, **moves, "version": version, "plan": res,
            "request": {"hall": req.hall.model_dump(mode="json"),
                        "guests": [g.model_dump(mode="json") for g in req.guests],
                        "rules": [r.model_dump(mode="json") for r in req.rules]},
            "whatsapp": whatsapp_text(summary, moves)}


def get_history(event_id: str) -> dict:
    return {"event_id": event_id, "versions": store().history(event_id)}


def get_plan(event_id: str) -> dict:
    latest = store().latest(event_id)
    return latest or {"error": f"no plan saved for {event_id}"}


def new_event_id() -> dict:
    return {"event_id": f"wedding-{uuid.uuid4().hex[:8]}"}
