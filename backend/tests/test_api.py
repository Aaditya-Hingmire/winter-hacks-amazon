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


def test_control_room_flow(tmp_path, monkeypatch):
    """Seat (heater-proof) -> 'heater 2 band ho gaya' -> new version + move list -> history."""
    monkeypatch.setenv("LOCAL_PLAN_DIR", str(tmp_path))
    import api.service as svc
    svc._store = None
    _, sample = call("GET", "/sample")
    code, plan = call("POST", "/solve", {**sample, "event_id": "w", "robust": True,
                                         "time_limit_s": 4, "workers": 2})
    assert code == 200 and plan["version"] == 1
    assert all(row["elders_cold"] == 0 for row in plan["robustness"])

    code, live = call("POST", "/live-event", {"event_id": "w", "text": "heater 2 band ho gaya",
                                              "use_llm": False})
    assert code == 200 and live["status"] in ("OPTIMAL", "FEASIBLE")
    assert live["version"] == 2 and live["summary"] == "Heater H2 failed"
    assert not next(h for h in live["request"]["hall"]["heaters"] if h["id"] == "H2")["working"]
    assert live["moved_count"] <= 10 and live["whatsapp"].startswith("Update: Heater H2 failed")

    code, ask = call("POST", "/live-event", {"event_id": "w", "text": "Sharma family nahi aayegi",
                                             "use_llm": False})
    assert code == 200 and ask["status"] == "NEEDS_CLARIFICATION"

    code, hist = call("GET", "/plans/w/history", route="/plans/{event_id}/history",
                      params={"event_id": "w"})
    assert code == 200 and [v["version"] for v in hist["versions"]] == [2, 1]
    assert hist["versions"][0]["label"] == "Heater H2 failed"

    code, _ = call("POST", "/live-event", {"event_id": "nobody", "text": "heater 2 band"})
    assert code == 400
