"""
AWS Lambda entry point (API Gateway HTTP API, payload format 2.0).

One Lambda serves every route. API Gateway forwards the HTTP method + path in
event["requestContext"]["http"], and the JSON body as a string in event["body"].
We route it ourselves - small, explicit, and no framework cold-start cost.
"""
from __future__ import annotations

import base64
import json
import traceback

from api import service

ROUTES = {
    ("GET", "/sample"): lambda body, params: service.get_sample(),
    ("GET", "/event-id"): lambda body, params: service.new_event_id(),
    ("POST", "/parse-rules"): lambda body, params: service.post_parse_rules(body),
    ("POST", "/solve"): lambda body, params: service.post_solve(body),
    ("POST", "/explain"): lambda body, params: service.post_explain(body),
    ("POST", "/warmth"): lambda body, params: service.post_warmth(body),
    ("GET", "/plans/{event_id}"): lambda body, params: service.get_plan(params["event_id"]),
    ("POST", "/live-event"): lambda body, params: service.post_live_event(body),
    ("GET", "/plans/{event_id}/history"): lambda body, params: service.get_history(params["event_id"]),
}

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "content-type",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
}


def _respond(status: int, payload: dict) -> dict:
    return {"statusCode": status, "headers": {"Content-Type": "application/json", **CORS},
            "body": json.dumps(payload, default=str)}


def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "GET")
    route_key = event.get("routeKey", "")          # e.g. "POST /solve"
    if method == "OPTIONS":
        return _respond(200, {})
    path = route_key.split(" ", 1)[1] if " " in route_key else event.get("rawPath", "/")
    fn = ROUTES.get((method, path))
    if fn is None:
        return _respond(404, {"error": f"no route {method} {path}"})
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode()
        body = json.loads(raw)
        return _respond(200, fn(body, event.get("pathParameters") or {}))
    except (ValueError, KeyError) as exc:          # bad JSON / validation errors
        return _respond(400, {"error": str(exc)[:2000]})
    except Exception as exc:                       # noqa: BLE001
        traceback.print_exc()                      # goes to CloudWatch Logs
        return _respond(500, {"error": f"{type(exc).__name__}: {exc}"[:2000]})
