# Shaadi Seating Solver

Seat 400 guests at a winter Indian wedding in seconds. You write the families' rules in plain
Hinglish, the warmest tables go to the grandparents, and the plan keeps them warm even if a heater
fails. On the day, the coordinator says what went wrong and gets back the few moves that fix it.

> *The LLM understands the family. The solver guarantees the plan.*

Built for **AWS Winter Hacks (WeMakeDevs)**, December 2026.

**Live app:** https://main.d12uz1eaxxip9t.amplifyapp.com · **API:** https://5x6hz8suq2.execute-api.ap-south-1.amazonaws.com (AWS, `ap-south-1`)

![Floor plan](docs/screenshots/floor-plan.png)

## The two headline features

**1. Heater-proof seating (plan for what goes wrong).** A gas heater runs out, or the night gets
colder after 11 pm. Most seating plans assume nothing goes wrong. Ours is checked against every
"one heater fails" scenario plus a colder late night, the same N-1 contingency rule power grids
are planned with. Elders and seniors are seated only at tables that stay warm in **every**
scenario. This is a hard constraint, so if it's impossible the app says so and explains why.

**2. Control room (recover on the day).** The coordinator types what happened, in Hinglish:
"heater 2 band ho gaya", "Mohan chacha ke saath 3 bachche aur aaye", "Pinky bua nahi aayegi".
An agent turns it into a typed, validated event. The solver re-seats with the fewest moves, keeps
every elder warm *right now*, and returns a short move list with a **Copy for WhatsApp** button
for the venue staff. Every update is saved as a new plan version, so the evening has a timeline.

They work as a pair: the first makes most disruptions free, and the second handles the rest.
Measured on the 400-guest sample, each heater failed in turn:

| Heater that fails | Normal plan: guests to move | Heater-proof plan: guests to move |
|---|---|---|
| H1 | 0 | 0 |
| H2 | 11 | 0 |
| H3 | 4 | 0–4 |
| H4 | 15 | 0–1 |
| H5 | 13 | 0 |
| **All five** | **43** | **at most 5** |

In every case no elder ends up at a cold table, and each re-seat takes under 2.5 s. Ranges come
from repeated runs, because the parallel solver isn't deterministic. The few heater-proof moves are
optional ones for families with kids, who aren't covered by the guarantee.

![Control room](docs/screenshots/control-room.png)

## What else it does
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
git clone https://github.com/Aaditya-Hingmire/winter-hacks-amazon.git
cd winter-hacks-amazon
```
The repository is private: ask the owner for access first.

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

1. Leave **Heater-proof** on and click **Seat everyone** (about 8 seconds). On **Floor plan**, the
   "If something goes wrong" card shows 0 cold elders for every heater failure.
2. Open **Control room** and type `heater 2 band ho gaya` (or click the example). Heater H2 is
   crossed out on the plan, and you should see "No one needs to move" plus a timeline entry.
3. To see the difference, turn **Heater-proof** off, click **Re-seat from scratch**, and repeat
   step 2: now some families have to move to keep the elders warm.

### 3. Run the tests (optional)
```bash
cd backend          # with the venv activated
pytest -q           # 35 tests, about 40–90 s
```

### Troubleshooting
| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once |
| The frontend shows "Failed to fetch" | Start the backend first and check that `frontend/.env` has `VITE_API_URL=http://localhost:8000` |
| Port 8000 or 5173 is already in use | Stop the other process, or use `--port 8001` and update `VITE_API_URL` to match |
| Rule or control-room parsing tries to call AWS | Set `USE_LLM=false` before starting the backend; it defaults to `true` |
| Control room says "Seat everyone first" | It works on the latest saved version: seat everyone once after loading or resetting the sample |

## Configuration
Backend environment variables (all optional for local use):

| Variable | Default | Purpose |
|---|---|---|
| `USE_LLM` | `true` | `false` uses the offline Hinglish parser; `true` uses the Strands agent on Bedrock |
| `BEDROCK_MODEL_ID` | `global.anthropic.claude-sonnet-4-6` | Bedrock model for the rules agent and the control-room events agent |
| `BEDROCK_REGION` | `AWS_REGION`, then `us-east-1` | Region for Bedrock calls |
| `PLANS_TABLE` | not set | DynamoDB table for plan versions. When it isn't set, plans are saved to local files |
| `LOCAL_PLAN_DIR` | `./.plans` | Where local plan versions are written |
| `SOLVER_WORKERS` | solver default | Number of CP-SAT worker threads |

To use the LLM path locally, configure AWS credentials (`aws configure`), enable Claude model
access in the Bedrock console, and start the backend with `USE_LLM=true`.

## Deploy to AWS
Everything runs in `ap-south-1` (Mumbai). You need the AWS CLI v2, the AWS SAM CLI and Docker Desktop
(running): `winget install Amazon.AWSCLI` and `winget install Amazon.SAM-CLI` on Windows.

```powershell
aws login --region ap-south-1        # or: aws configure (access key + region)

# Backend: container Lambda + HTTP API + DynamoDB (about 10 minutes the first time)
cd infra
sam build
sam deploy                           # settings in samconfig.toml; prints ApiUrl when done

# Frontend: builds against the stack's ApiUrl and publishes to Amplify Hosting
.\deploy-frontend.ps1                # prints the live URL
```
Re-run `sam build; sam deploy` after backend changes, and `.\deploy-frontend.ps1` after frontend
changes. The frontend is a manual (zip) Amplify deployment, so a `git push` does not redeploy it.

Notes from the first deploy:
- **Lambda memory is 3008 MB**, the limit for new AWS accounts (CPU scales with memory, about
  1.8 vCPU), with `SOLVER_WORKERS=2`. A 400-guest solve takes about 8.5 s in the cloud.
- **Bedrock:** the agents use `global.anthropic.claude-sonnet-4-6` (SAM parameter
  `BedrockModelId`). Before the first call, an account must submit the Anthropic use-case form once
  (Bedrock console → Model catalog → a Claude model). Until then every agent call falls back to
  the offline parser, and the response's `errors` field says so.
- `aws login` credentials last up to 12 hours; sign in again before the next deploy.

## Architecture
```
 Browser (React, Amplify Hosting)
        │  HTTPS JSON
        ▼
 Amazon API Gateway (HTTP API)
        │
        ▼
 AWS Lambda (container image, Python 3.12)
   ├─ solver/   OR-Tools CP-SAT model, warmth scenarios, live events ── pure Python, unit-tested
   ├─ agent/    Strands Agents (rules + live events) ──► Amazon Bedrock (Claude)
   └─ api/      routes, plan versions + event timeline ──► Amazon DynamoDB
```
Every seating and every control-room update is stored as a new version (partition key `event_id`,
sort key `version`), labelled with what happened, so the timeline is a single DynamoDB Query.
Locally, `api/local_server.py` (FastAPI) serves the same routes as the Lambda.

## Project structure
```
backend/
  solver/       CP-SAT model: family blocks, constraints, scoring, warmth and heater-failure
                scenarios, live.py (apply day-of events, build move lists). No AWS imports.
  agent/        Hinglish → typed rules (rules_agent.py) and typed live events (events_agent.py),
                Strands + Bedrock with an offline fallback
  api/          service.py (logic), lambda_handler.py (AWS), local_server.py (FastAPI dev server)
  data/         sample guests, hall and rules, plus generate_sample.py (fixed seed)
  tests/        pytest suite for the solver, agent and API
frontend/       React 18 + Vite: sidebar app with overview, floor plan, rules, guests, late-change
                and control-room pages
infra/          AWS SAM template (HTTP API → container Lambda → DynamoDB), samconfig.toml,
                deploy-frontend.ps1 (build + publish the frontend to Amplify)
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
| GET | `/plans/{event_id}` | The latest saved plan version for an event |
| POST | `/live-event` | Control room: `{event_id, text}` or `{event_id, events}` → re-seat, move list, new version |
| GET | `/plans/{event_id}/history` | Every version's label (what happened) and how many guests moved |

`/solve` takes `robust: true` for heater-proof seating, and returns a `robustness` report: the
number of elders on cold tables in each scenario.

## Current progress
Status as of 20 Dec 2026: everything below is on `main` and **deployed on AWS** (https://main.d12uz1eaxxip9t.amplifyapp.com).

**Done**
- [x] Core solver: family blocks, capacity, wheelchair access, split families, 6 rule types, objective
- [x] Minimal-change re-solve for late RSVPs (stability penalty and hints)
- [x] Infeasibility explanation (minimal set of conflicting rules)
- [x] Warmth Map and heat-map overlay
- [x] Rules agent (Strands) with offline parser and ambiguity questions
- [x] Lambda handler, local FastAPI server, plan versions (DynamoDB or local files)
- [x] React UI: floor plan, rules, late RSVP, find guest, "why here?"
- [x] **Heater-proof seating:** N-1 scenarios on one shared warmth scale, hard guarantee with conflict explanation, robustness report
- [x] **Control room:** typed live events (heater failed or restored, guests arrived, no-show, new rule), Hinglish events parser (Strands + offline), minimal-change re-seat, move list, WhatsApp text, version timeline
- [x] SAM template (passes `cfn-lint`)
- [x] 35 tests passing. A 400-guest solve takes about 8 s; a control-room re-seat takes 0.4–2.5 s.
- [x] Backend deployed with SAM: API Gateway HTTP API → container Lambda (3008 MB) → DynamoDB
- [x] Frontend deployed on Amplify Hosting (`infra/deploy-frontend.ps1`), checked end to end in a browser

**To do**
- [ ] Submit the Bedrock use-case form, then test both agents live (rules and control-room events).
      Until then the deployed app uses the offline parser for both.
- [ ] Record the demo video (under 3 minutes) and write the submission writeup
- [ ] Stretch goals: CSV upload, printable place cards, seat-level layout

More background on each deployment step is in [docs/BUILD_GUIDE.md](docs/BUILD_GUIDE.md) sections 7–8.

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
