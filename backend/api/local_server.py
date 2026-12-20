"""
Local development server with the same routes as the Lambda.

    cd backend
    uvicorn api.local_server:app --reload --port 8000

Then open http://localhost:8000/docs for interactive API docs (Swagger UI),
and run the frontend with VITE_API_URL=http://localhost:8000.
"""
from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from api import service

app = FastAPI(title="Shaadi Seating Solver (local)")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _wrap(fn, *args):
    try:
        return fn(*args)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)[:2000]) from exc


@app.get("/sample")
def sample():
    return service.get_sample()


@app.get("/event-id")
def event_id():
    return service.new_event_id()


@app.post("/parse-rules")
def parse_rules(body: dict = Body(...)):
    return _wrap(service.post_parse_rules, body)


@app.post("/solve")
def solve(body: dict = Body(...)):
    return _wrap(service.post_solve, body)


@app.post("/explain")
def explain(body: dict = Body(...)):
    return _wrap(service.post_explain, body)


@app.post("/warmth")
def warmth(body: dict = Body(...)):
    return _wrap(service.post_warmth, body)


@app.get("/plans/{event_id}")
def plan(event_id: str):
    return service.get_plan(event_id)


@app.post("/live-event")
def live_event(body: dict = Body(...)):
    return _wrap(service.post_live_event, body)


@app.get("/plans/{event_id}/history")
def history(event_id: str):
    return service.get_history(event_id)
