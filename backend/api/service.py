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

from agent.rules_agent import parse_rules
from solver import SolveRequest, explain_seat, solve, warmth_grid
from solver.models import Hall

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

    def save(self, event_id: str, body: dict) -> int:
        prev = self.latest(event_id)
        version = (prev or {}).get("version", 0) + 1
        body = {**body, "version": version, "saved_at": int(time.time())}
        if self.table_name:
            # DynamoDB items are limited to 400 KB; a 400-guest plan is ~100 KB.
            self.table.put_item(Item={"event_id": event_id, "version": version,
                                      "body": json.dumps(body)})
        else:
            (self.dir / f"{event_id}__v{version}.json").write_text(json.dumps(body))
        return version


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
        res["version"] = store().save(event_id, {"request": req.model_dump(mode="json"),
                                                 "result": res})
        res["event_id"] = event_id
    return res


def post_explain(body: dict) -> dict:
    req = SolveRequest.model_validate(body["request"])
    return {"guest_id": body["guest_id"],
            "reasons": explain_seat(req, body["assignment"], body["guest_id"],
                                    body.get("table_warmth", {}))}


def post_warmth(body: dict) -> dict:
    hall = Hall.model_validate(body["hall"])
    return warmth_grid(hall, step=body.get("step", 1.0))


def get_plan(event_id: str) -> dict:
    latest = store().latest(event_id)
    return latest or {"error": f"no plan saved for {event_id}"}


def new_event_id() -> dict:
    return {"event_id": f"wedding-{uuid.uuid4().hex[:8]}"}
