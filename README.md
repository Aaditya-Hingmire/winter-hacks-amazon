# Shaadi Seating Solver

Seat 400 guests at a winter Indian wedding in seconds. You write the families' rules in plain
Hinglish, the warmest tables go to the grandparents, and a late RSVP doesn't reshuffle the whole hall.

> *The LLM understands the family. The solver guarantees the plan.*

Built for **AWS Winter Hacks (WeMakeDevs)**, December 2026.

![Floor plan](docs/screenshots/floor-plan.png)

## What it does
- **Seats everyone, correctly.** Families sit together, and big joint families go on neighbouring
  tables. Wheelchair users get accessible tables, and no table is ever over capacity. Every rule
  marked "must" is guaranteed: a constraint solver (Google OR-Tools CP-SAT) proves it rather than
  guessing.
- **Understands Hinglish.** "Mohan chacha aur Raju chacha ko alag rakhna" becomes a typed
  `apart` rule. A Strands agent on Amazon Bedrock looks guests up by name and relation. When a
  name is ambiguous, it asks "which Kamla dadi?" instead of guessing. An offline parser handles
  common phrasings without AWS.
- **Warmth Map.** Each table's warmth is computed from where the heaters and the open gates are.
  Elders and kids get the warm tables, and a heat-map overlay shows why.
- **Late RSVPs without chaos.** When a guest is added, the hall is re-seated with the previous
  plan as an anchor. In our test this moved **0 of 400** existing guests; re-solving from scratch
  moved **277**.
- **Explains impossible requests.** If the rules contradict each other, it names the smallest set
  of rules that clash, in the family's own words.

## Quick start (local, no AWS account needed)

### Prerequisites
- **Python 3.12** (`python --version`)
- **Node.js 18 or newer** with npm (`node --version`)

### 1. Clone and set up (one time)
```bash
git clone <repo-url>
cd shaadi-seating-solver
```

**Backend**
```powershell
# Windows PowerShell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```
```bash
# macOS / Linux
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

**Frontend** (from the repo root)
```bash
cd frontend
cp .env.example .env        # Windows: copy .env.example .env
npm install
```

### 2. Run (two terminals)

**Terminal 1: backend API** on http://localhost:8000 (interactive docs at `/docs`)
```powershell
# Windows PowerShell
cd backend
.\.venv\Scripts\Activate.ps1
$env:USE_LLM="false"
uvicorn api.local_server:app --reload --port 8000
```
```bash
# macOS / Linux
cd backend
source .venv/bin/activate
USE_LLM=false uvicorn api.local_server:app --reload --port 8000
```

**Terminal 2: frontend** on http://localhost:5173
```bash
cd frontend
npm run dev
```

Open **http://localhost:5173**. The app loads a sample wedding with 400 guests, a hall and rules.
Click **Seat everyone** to solve it, which takes about 8 seconds.

### 3. Run the tests (optional)
```bash
cd backend          # with the venv activated
pytest -q           # 17 tests, about 30–70 s
```

### Troubleshooting
| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once |
| The frontend shows "Failed to fetch" | Start the backend first and check that `frontend/.env` has `VITE_API_URL=http://localhost:8000` |
| Port 8000 or 5173 is already in use | Stop the other process, or use `--port 8001` and update `VITE_API_URL` to match |
| Rule parsing tries to call AWS | Set `USE_LLM=false` before starting the backend; it defaults to `true` |

## Configuration
Backend environment variables (all optional for local use):

| Variable | Default | Purpose |
|---|---|---|
| `USE_LLM` | `true` | `false` uses the offline Hinglish parser; `true` uses the Strands agent on Bedrock |
| `BEDROCK_MODEL_ID` | `global.anthropic.claude-sonnet-4-6` | Bedrock model for the rules agent |
| `BEDROCK_REGION` | `AWS_REGION`, then `us-east-1` | Region for Bedrock calls |
| `PLANS_TABLE` | not set | DynamoDB table for plan versions. When it isn't set, plans are saved to local files |
| `LOCAL_PLAN_DIR` | `./.plans` | Where local plan versions are written |
| `SOLVER_WORKERS` | solver default | Number of CP-SAT worker threads |

To use the LLM path locally, configure AWS credentials (`aws configure`), enable Claude model
access in the Bedrock console, and start the backend with `USE_LLM=true`.

## Architecture
```
 Browser (React, Amplify Hosting)
        │  HTTPS JSON
        ▼
 Amazon API Gateway (HTTP API)
        │
        ▼
 AWS Lambda (container image, Python 3.12)
   ├─ solver/   OR-Tools CP-SAT model ─────────── pure Python, unit-tested
   ├─ agent/    Strands Agents ──► Amazon Bedrock (Claude)
   └─ api/      routes, plan versions ──► Amazon DynamoDB
```
Locally, `api/local_server.py` (FastAPI) serves the same routes as the Lambda.

## Project structure
```
backend/
  solver/       CP-SAT model: family blocks, constraints, scoring, warmth (no AWS imports)
  agent/        Hinglish → typed rules (Strands + Bedrock, with an offline fallback)
  api/          service.py (logic), lambda_handler.py (AWS), local_server.py (FastAPI dev server)
  data/         sample guests, hall and rules, plus generate_sample.py (fixed seed)
  tests/        pytest suite for the solver, agent and API
frontend/       React 18 + Vite: sidebar app with overview, floor plan, rules, guests and late-change pages
infra/          AWS SAM template: HTTP API → container Lambda → DynamoDB
docs/           BUILD_GUIDE.md (concepts and deploy steps), PROJECT_CONTEXT.md (decisions, status)
amplify.yml     Amplify Hosting build spec for the frontend
```

## API routes
| Method | Route | What it does |
|---|---|---|
| GET | `/sample` | Sample guests, hall and rules |
| GET | `/event-id` | A new event id |
| POST | `/parse-rules` | Turns Hinglish text into typed rules |
| POST | `/solve` | Seats everyone; returns assignments, rule reports, conflicting rules and table warmth |
| POST | `/explain` | Explains why a guest sits at their table ("why this seat?") |
| POST | `/warmth` | Warmth grid for the hall (heat-map overlay) |
| GET | `/plans/{event_id}` | Saved plan versions for an event |

## Current progress
Status as of 20 Dec 2026:

**Done and working locally**
- [x] Core solver: family blocks, capacity, wheelchair access, split families, 6 rule types, objective
- [x] Minimal-change re-solve for late RSVPs (stability penalty and hints)
- [x] Infeasibility explanation (minimal set of conflicting rules)
- [x] Warmth Map and heat-map overlay
- [x] Rules agent (Strands) with offline parser and ambiguity questions
- [x] Lambda handler, local FastAPI server, plan versions (DynamoDB or local files)
- [x] React UI: floor plan, rules, late RSVP, find guest, "why here?"
- [x] SAM template (passes `cfn-lint`)
- [x] 17 tests passing. A 400-guest solve takes about 8 s.

**To do**
- [ ] Deploy the backend with SAM (`cd infra; sam build; sam deploy --guided`; needs Docker Desktop)
- [ ] Enable Bedrock model access and test the LLM path end to end
- [ ] Deploy the frontend on Amplify Hosting and set `VITE_API_URL` to the SAM `ApiUrl` output
- [ ] Record the demo video (under 3 minutes) and write the submission writeup
- [ ] Stretch goals: CSV upload, printable place cards, seat-level layout

Deployment steps are in [docs/BUILD_GUIDE.md](docs/BUILD_GUIDE.md) sections 7–8.

## Prior work
Wedding seating is NP-hard: it generalises graph colouring and k-partitioning
(Lewis & Carroll, *J. Oper. Res. Soc.* 2016). Bellows & Peterson (2012) solved a 107-guest
wedding as a mixed-integer program; after 36 hours their solver had a good plan but no proof
of optimality. We group each family into one block (400 guests become 97 blocks), use CP-SAT
with integer weights, and stop at a high-quality plan in about 8 seconds.

## Further reading
- [CLAUDE.md](CLAUDE.md): contributor notes and invariants that must not break
- [docs/BUILD_GUIDE.md](docs/BUILD_GUIDE.md): every concept explained, deploy steps, video script
- [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md): hackathon rules, decision history, status
