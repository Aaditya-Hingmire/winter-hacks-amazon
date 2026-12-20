# CLAUDE.md: project context for Claude Code

Claude Code reads this file automatically when the repo is opened. Read it first,
then `docs/PROJECT_CONTEXT.md` (hackathon rules, decision history, prior work, status)
and `docs/BUILD_GUIDE.md` (full concepts and step-by-step plan).

## What this is
**Shaadi Seating Solver**: seats 400 guests at a winter Indian wedding. Built for the
AWS Winter Hacks (WeMakeDevs), deadline **Sun 20 Dec 2026, midnight IST**.
Submission needs a repo, a writeup and a demo video under 3 minutes (no live demo).
Team: four 4th-year CS/IT students. They want to understand every line, so explain
the reasoning behind each change, not just the code.

Pitch: *the LLM understands the family; the solver guarantees the plan.*
1. A Strands agent (Amazon Bedrock) turns Hinglish instructions into typed rules.
2. Google OR-Tools CP-SAT enforces every hard rule exactly and optimises soft ones.
3. **Warmth Map** (unique feature): table warmth computed from heater and door positions,
   so elders get warm seats.
4. A late RSVP re-solves with minimal change: 0 guests moved, against 277 when solving from scratch.
5. Impossible rule sets are explained as a minimal set of conflicting rules (MUS).
6. **Heater-proof seating** (`robust=true`): N-1 scenarios (each heater failing, a colder night) on one
   shared warmth scale; elders and seniors only at tables warm in every scenario (a hard switch literal).
7. **Control room** (`POST /live-event`): Hinglish → typed `LiveEvent` → minimal-change re-seat that
   keeps elders warm right now → move list + WhatsApp text → new plan version (timeline).
   Across all 5 heater failures: 43 guest moves for a normal plan, at most 5 for a heater-proof plan.

## Stack
- `backend/solver/`: pure Python + OR-Tools CP-SAT. No AWS imports here, ever.
- `backend/agent/`: Strands Agents + Bedrock, with an offline regex fallback.
- `backend/api/`: `service.py` (logic), `lambda_handler.py` (AWS), `local_server.py` (FastAPI dev).
- `infra/template.yaml`: AWS SAM. HTTP API → one container Lambda → DynamoDB.
- `frontend/`: React 18 + Vite, SVG floor plan. Hosted on AWS Amplify (`amplify.yml` at the repo root).

## Commands (Windows PowerShell; on macOS/Linux use `source .venv/bin/activate`)
```powershell
# backend
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m data.generate_sample          # regenerate sample JSON (fixed seed)
pytest -q                               # 35 tests, ~40-90 s
$env:USE_LLM="false"; uvicorn api.local_server:app --reload --port 8000   # http://localhost:8000/docs

# frontend (second terminal)
cd frontend
copy .env.example .env                  # VITE_API_URL=http://localhost:8000
npm install; npm run dev                # http://localhost:5173

# deploy backend (Docker Desktop must be running)
cd infra
sam build; sam deploy                   # samconfig.toml holds the settings
.\deploy-frontend.ps1                   # build frontend against the stack's ApiUrl, publish to Amplify
cfn-lint template.yaml
```

## Invariants: do not break these
- **Hard user rules are always attached to a switch literal** (`B.switch(...)` + `OnlyEnforceIf`).
  That is what makes infeasibility explanations work. Never add a hard rule without one.
- **All CP-SAT coefficients are integers.** Weights live in `Weights`; coldness is an integer from 0 to 10.
- **Never trust LLM output.** Rules are Pydantic-validated, their ids are checked against
  real guests and tables in `parse_rules`, and the user confirms them in the UI before solving.
- **The solver package stays pure** (no boto3, no HTTP), so it can be unit-tested offline.
- **Rule checking in `scoring.py` stays independent of the model.** It is the second opinion the tests rely on.
- When adding a rule type: update `RuleType` in models.py, `_add_rule` in solver.py,
  `evaluate_rules` in scoring.py, the agent's SYSTEM_PROMPT and offline parser, `RULE_LABEL`
  in frontend/src/pages/RulesPage.jsx, and add a test.
- **Warmth is always normalised against the hall as designed** (`_base_range` in warmth.py, every
  heater on). Never normalise a scenario or a hall with a broken heater on its own range: the scale
  re-stretches and the failure becomes invisible. Tests check this.
- **Live events never edit the plan directly.** They are validated `LiveEvent`s, applied by
  `solver/live.py`, then re-solved with the previous plan as an anchor.
- Keep solve time under about 10 s: API Gateway HTTP APIs time out at 30 s, and an LLM call can take 10 s.

## Status
- [x] Core solver: blocks, capacity, wheelchair, split families, 6 rule types, objective
- [x] Minimal-change re-solve (stability penalty + hints)
- [x] Infeasibility explanation (assumptions + core minimisation)
- [x] Warmth Map (`use_warmth_model=true`) + heat-map overlay
- [x] Rules agent (Strands) + offline parser + ambiguity questions
- [x] Lambda handler, local FastAPI server, DynamoDB plan versions
- [x] SAM template (lints clean). Deployed: stack `shaadi-seating-solver` in ap-south-1,
      API https://5x6hz8suq2.execute-api.ap-south-1.amazonaws.com (Lambda 3008 MB: new-account limit)
- [x] React UI: sidebar app (overview, floor plan, rules, guests, late changes) + "why this seat?"
- [x] Heater-proof seating (N-1 scenarios, hard guarantee, robustness report + card)
- [x] Control room (events agent + offline parser, `/live-event`, move list, history timeline)
- [x] Frontend on Amplify Hosting (manual zip deploy: `infra/deploy-frontend.ps1`),
      https://main.d12uz1eaxxip9t.amplifyapp.com
- [ ] Submit the Bedrock Anthropic use-case form, then test both agents live (offline parser until then)
- [ ] Record the demo video, write the writeup (section 10)
- [ ] Stretch goals (section 9.4): CSV upload, printable place cards, seat-level layout

## Style
Python: type hints, docstrings that explain *why*, small functions. React: function
components, no state library, plain CSS in `styles.css` using the CSS variables.
UI copy: sentence case, plain words, actions named by what they do ("Seat everyone").
