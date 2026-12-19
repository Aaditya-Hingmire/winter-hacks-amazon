"""
API tests: call the Lambda handler with fake API Gateway events, exactly as
AWS would.  Storage uses local JSON files (no PLANS_TABLE env var set).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.lambda_handler import handler  # noqa: E402


def call(method, path, body=None, route=None, params=None):
    event = {"routeKey": f"{method} {route or path}", "rawPath": path,
             "requestContext": {"http": {"method": method, "path": path}},
             "pathParameters": params, "body": json.dumps(body) if body is not None else None}
    resp = handler(event, None)
    return resp["statusCode"], json.loads(resp["body"])


def test_full_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_PLAN_DIR", str(tmp_path))
    import api.service as svc
    svc._store = None

    code, sample = call("GET", "/sample")
    assert code == 200 and len(sample["guests"]) == 400

    code, parsed = call("POST", "/parse-rules", {
        "text": "Mohan chacha aur Raju chacha ko alag rakhna", "guests": sample["guests"],
        "hall": sample["hall"], "use_llm": False})
    assert code == 200 and parsed["rules"][0]["type"] == "apart"

    body = {**sample, "event_id": "test-wedding", "time_limit_s": 4, "workers": 2}
    code, plan = call("POST", "/solve", body)
    assert code == 200 and plan["status"] in ("OPTIMAL", "FEASIBLE") and plan["version"] == 1

    # Late RSVP: 3 more guests, re-solve against the saved plan.
    late = [{"id": f"L{i}", "name": f"Late {i}", "family_id": "LATE"} for i in range(3)]
    body2 = {**sample, "guests": sample["guests"] + late, "event_id": "test-wedding",
             "resolve_from_latest": True, "time_limit_s": 4, "workers": 2}
    code, plan2 = call("POST", "/solve", body2)
    assert code == 200 and plan2["version"] == 2
    assert len(plan2["moved_guests"]) <= 10

    code, why = call("POST", "/explain", {"request": {**sample, "time_limit_s": 4},
                                          "assignment": plan2["assignment"],
                                          "guest_id": "G006",
                                          "table_warmth": plan2["table_warmth"]})
    assert code == 200 and any("wheelchair" in r for r in why["reasons"])

    code, grid = call("POST", "/warmth", {"hall": sample["hall"]})
    assert code == 200 and grid["rows"] > 10

    code, latest = call("GET", "/plans/test-wedding", route="/plans/{event_id}",
                        params={"event_id": "test-wedding"})
    assert code == 200 and latest["version"] == 2


def test_bad_request():
    code, err = call("POST", "/solve", {"hall": {"tables": []}})
    assert code == 400
    code, _ = call("GET", "/nope")
    assert code == 404
