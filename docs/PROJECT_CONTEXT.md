# Project context: Shaadi Seating Solver (AWS Winter Hacks 2026)

This file holds the full context and decision history of the project, for teammates and for
Claude Code. Put it in the repo at `docs/PROJECT_CONTEXT.md`. Read it once before working on the
code. Pair it with `CLAUDE.md` (working rules and commands) and `docs/BUILD_GUIDE.md`
(every concept explained, deployment steps, video script).

Last updated: Saturday 19 Dec 2026.

---

## 1. The hackathon

- **Event:** Amazon / AWS Winter Hacks by WeMakeDevs: https://www.wemakedevs.org/aws/winter
- **Brief:** "Build for winter, run it on AWS." Start with one person and one moment in their
  winter. An app, agent, tool or game is fine. Pick one thing you can get working by Sunday.
- **Timeline:** started Thu 17 Dec 2026, 08:00 IST. Build days 18–19 Dec.
  **Submissions close Sun 20 Dec 2026, midnight IST.** Team target: submit by 21:00, code freeze at 18:00.
- **Submission:** a GitHub repo, a writeup, and a **demo video under 3 minutes (no live demo)**.
- **Mandatory:** every teammate completes student verification on **AWS Builder Center**.
- **Team:** 1–4 people. We are four 4th-year (final-year, 2027) computer and IT engineering students.
- **Judging criteria:**
  1. Idea and impact: who it's for and why they'd use it this season
  2. Built on AWS: AWS open-source tools or AWS services, which is mandatory to win a prize
  3. Design and usability: someone outside the team can use it
  4. Execution: it works. "One feature that runs beats five that almost do."
  5. Demo video: 3 minutes
  - Local and deployed projects are judged equally. They judge what was built, not what was spent.
  - Past winners were agentic, voice, and heat-related projects.
- **Prizes:** ₹10 lakh total in AWS credits (1st: $3,000; 2nd–8th: $1,000 each).
- **Our real goal: the fast-track.** The top 10 students skip Amazon's screening round for a
  6-month internship or full-time role. Judges put forward pre-final-year and final-year projects
  to Amazon's University Talent Acquisition team, and **the project stands in for the screening**.
  Winning a prize is neither required nor enough. So the project must show strong engineering
  (algorithms, system design, AWS) that we can defend in an interview.
- **Allowed AWS tools listed on the page:**
  - Open source: Strands Agents, PartyRock, SAM CLI, LocalStack, Finch, EKS Anywhere, Firecracker, Corretto, OpenSearch, Cedar.
  - Cloud: Lambda, API Gateway, EC2, Lightsail, Amplify, ECS/Fargate, S3, DynamoDB, RDS, Cognito, SageMaker AI.
  - New accounts get up to $200 in credits.

## 2. How we chose the problem

The organisers offered six ideas (or our own):

| Idea | Verdict |
|---|---|
| Fog Mode (train connection alerts) | Depends on patchy real-time rail data, risky in the time left |
| **Shaadi Seating Solver** (seat 400 wedding guests) | **Chosen** |
| Clear Air Window (smog vs cricket practice) | Depends on external air-quality feeds |
| Andaaz Se (dadi's cooking video → recipe) | First recommendation (voice + agent, matches past winners), but the team couldn't take it on right now |
| Blanket Run (donation logistics) | Good concurrency story, weaker on video; backup |
| Secret Santa, Sorted | Too simple for final-years; many teams will pick it |

**Why Shaadi Seating Solver:**
- At its core it's a constraint-satisfaction / optimisation problem (NP-hard). That's real
  algorithmic depth, and it maps directly onto Amazon interview topics.
- Its "hard part" (re-seating after a last-minute RSVP with minimal disruption) is a meaningful feature to show.
- It demos visually: a floor plan, plus "a family RSVP'd and nobody else had to move."
- We can add an agent cheaply (plain-language rules), which matches past winners.
- It's tied to winter: draughts, heaters, grandparents in the cold.

**Original brief text:** "Seat 400 guests at a winter wedding. Give grandparents a spot away from
the draught, leave space for wheelchairs, and keep those two uncles at separate tables. The hard
part: finding a workable seating plan when everyone wants the same warm tables, then adjusting it
when a family RSVPs at the last minute." Suggested stack: Amplify, Step Functions, Lambda.

## 3. The problem, precisely

- **Inputs:** guests (family, side, age group, wheelchair flag, relation), a hall (tables with
  position, capacity, accessibility, bride/groom zone; heaters; openings; the stage), and the
  family's rules.
- **Output:** guest → table.
- **Hard constraints:** one table per guest; capacity (a wheelchair counts as 2 seats); families
  together (big families at neighbouring tables); wheelchair users at accessible tables; every rule marked "must".
- **Soft objective:** cold exposure for elders and kids, guests in the wrong side's zone, unmet
  soft rules, and (on re-solve) guests moved from their previous seat.
- **Why it's hard:** it generalises graph k-colouring (an "apart" pair is an edge, a table is a colour), so it's NP-hard.
  There are about 10¹⁵⁹ raw assignments; greedy approaches get stuck; an LLM can't guarantee the constraints.

## 4. Existing solutions (prior work)

**Papers**
- Bellows & Peterson (2012), *Finding an optimal seating chart* (Annals of Improbable Research).
  A mixed-integer program for 107 guests and 11 tables; after 36 hours it had a good plan but no optimality proof.
  https://improbable.com/2012/02/12/finding-an-optimal-seating-chart-for-a-wedding/
- Lewis & Carroll (2016), *Creating seating plans: a practical application* (J. Oper. Res. Soc.).
  A heuristic behind weddingseatplanner.com, compared with an integer program.
  https://orca.cardiff.ac.uk/90131 · Tabu search paper: https://www.rhydLewis.eu/papers/WSPTabu.pdf
- Polytechnique Montréal DS4DM-2017-015: compares CP, IP and metaheuristics on the wedding seating problem.
  https://cerc-datascience.polymtl.ca/wp-content/uploads/2018/01/Technical-Report_DS4DM_2017_015.pdf
- University of Toronto: restaurant table management with CP and stability under changes (relevant to late RSVPs).
  https://tidel.mie.utoronto.ca/pubs/vidottoBAI06.pdf

**Open-source code**
- https://github.com/lrafeei/wedding-seating-generator (simulated annealing)
- https://github.com/katrinae/SeatingChartCreator (Python, GUI, multi-day events)
- https://github.com/Ozzah/SeatingPlanOptimization (MIP with CBC/SCIP)
- https://github.com/linanqiu/wedding-optimization-simulated-annealing (notebook)
- https://github.com/mlennig/wedding_seating_EA (genetic algorithm)
- https://github.com/stitchfix/seetd (local search)
- https://github.com/ankane/or-tools-ruby (has a wedding seating helper)
- https://migibert.github.io/posts/wedding-csp (OR-Tools CP-SAT blog post, closest to our stack)
- https://ampl.com/mo-book/notebooks/04/dinner-seat-allocation.html (families-at-tables LP)

**Commercial:** weddingseatplanner.com, Smart Seating Planner, Venngage AI seating chart,
Seatbee, Taskade template, PerfectTablePlan, Zola and The Knot drag-and-drop planners.

**The gap we fill:** solver tools are correct but need a hand-built relationship matrix, don't
understand plain language, ignore the venue, and re-solve from scratch. LLM tools are friendly
but can silently break hard rules. **Pitch: "The LLM understands the family. The solver guarantees the plan."**

## 5. What has been built (all in this repo)

| Part | Where | Status |
|---|---|---|
| CP-SAT solver (blocks, capacity, wheelchair, split families, 6 rule types, objective) | `backend/solver/` | Done, tested |
| Minimal-change re-solve after a late RSVP | `solver.py` (stability penalty + hints) | Done, tested |
| Explaining infeasibility (assumptions + minimal conflicting set) | `solver.py` `_explain`, `_minimise_core` | Done, tested |
| **Warmth Map** (unique feature) | `backend/solver/warmth.py` + heat-map overlay | Done, tested |
| Rules agent: Strands Agents + Bedrock, offline regex fallback, asks about ambiguous names | `backend/agent/rules_agent.py` | Done; Bedrock path **not yet tested with real credentials** |
| API: Lambda handler, local FastAPI server, DynamoDB plan versions | `backend/api/` | Done, tested locally |
| AWS SAM template (HTTP API → container Lambda → DynamoDB) | `infra/template.yaml` | Lints clean; **not yet deployed** |
| React floor-plan UI (rules, late changes, find a guest + "Why T26?") | `frontend/` | Done; verified end to end in a browser |
| Amplify Hosting build spec | `amplify.yml` | Written; **not yet deployed** |
| Tests | `backend/tests/` (17) | All passing |

**Rule types:** `apart`, `together`, `warm_seat`, `near_stage`, `pin`, `avoid_table`. Each one is hard ("Must") or soft ("Nice to have", weighted).

**API routes:** `GET /sample`, `GET /event-id`, `POST /parse-rules`, `POST /solve`
(optional `event_id`, `previous_plan`, `resolve_from_latest`, `use_warmth_model`),
`POST /explain`, `POST /warmth`, `GET /plans/{event_id}`.

**Architecture**
```
React (Amplify Hosting) ──HTTPS──► API Gateway HTTP API ──► Lambda (container, Python 3.12)
                                                              ├─ solver/  OR-Tools CP-SAT
                                                              ├─ agent/   Strands ──► Bedrock (Claude)
                                                              └─ api/     plan versions ──► DynamoDB
```

**Key design decisions (and why)**
- **Families become blocks:** 400 guests → 97 blocks, about 4,100 variables. The "family together" constraint disappears by construction.
- **Big families** are split evenly (LPT heuristic) and must sit within 6 m of each other.
- **Cold sensitivity:** elder 6, senior 3, child 2, adult 0, so adults can't outvote grandparents for warm tables.
- **Integer weights only** (CP-SAT needs them); coldness is an integer from 0 to 10.
- **Every hard rule has a switch literal** (`OnlyEnforceIf`) passed as an assumption, so we can extract and minimise unsat cores.
- **The solver is pure Python** (no AWS imports). An independent checker in `scoring.py` verifies every plan.
- **The LLM proposes, code validates ids, the human confirms, the solver guarantees.** The LLM never seats anyone.
- **One container Lambda** (OR-Tools native libraries), 4 GB memory, solve capped at 8 s (HTTP API timeout is 30 s).
- **DynamoDB:** PK `event_id`, SK `version` (number), on-demand billing.

**Measured results (sample: 400 guests, 44 tables, 3 joint families, 4 wheelchair users)**
- Seats everyone in about 8 s (good plans appear within about 2 s). Status is FEASIBLE, which is normal at this size.
- All 5 sample rules met; 0 elders at cold tables; elders' average coldness 2.3 against 3.5 for everyone (warmth model on).
- Late RSVP (+5 guests): minimal-change re-solve **moved 0 guests in 0.9 s**; re-solving from scratch moved **277**.
- Contradictory rules → explanation names exactly the 3 clashing rules.

**Sample data characters (used in the demo):** Mohan Sharma and Raju Verma (the two uncles,
rule R1 apart), Kamla Devi Agarwal (wheelchair dadi, R2 warm seat), the bride's college gang
(R3 together), Savitri and Venkat Iyer (nana–nani, R4 near stage), Pinky Bansal (bua, R5 not at the DJ table T44).
Regenerate with `python -m data.generate_sample` (fixed seed 2026).

## 6. Unique feature: the Warmth Map

Existing tools model who sits with whom, never *where the hall is cold*. We compute a warmth
score for every point from heater and opening positions:
```
heat = Σ power / (1 + (d/3.5)²),   draught = Σ draught / (1 + (d/5)²)
warmth = minmax(heat − draught) → 0..1,   coldness(table) = round(10·(1 − warmth))
```
This is an inverse-square-style proxy. It is explainable and tunable, but it's not a physics
simulation; say so honestly in the writeup. The UI shows it as a heat map, and "Why T26?"
explains each seat. Stretch idea with the best value for the time: a **"heater broke"** button
that removes a heater and re-seats with minimal change.

## 7. What's left (in order)

1. Every teammate: AWS Builder Center student verification.
2. Deploy the backend: `cd infra; sam build; sam deploy --guided` (region ap-south-1, Docker Desktop running). BUILD_GUIDE section 7.
3. Enable Bedrock and test the LLM path. Find the right inference-profile id for ap-south-1
   (default `global.anthropic.claude-sonnet-4-6`) and set the SAM parameter `BedrockModelId`. BUILD_GUIDE section 6.
4. Deploy the frontend on Amplify Hosting from GitHub and set `VITE_API_URL` to the SAM `ApiUrl`. BUILD_GUIDE section 8.
5. Optional stretch: "heater broke", then CSV upload, then printable table lists.
6. Record the video (script in BUILD_GUIDE section 10), write the writeup, **submit by 21:00 Sunday**.

**Team split (suggested)**
- Solver lead: solver tuning, the "heater broke" feature, tests.
- Agent/AWS lead: SAM deploy, Bedrock, CloudWatch.
- Frontend lead: Amplify deploy, UI polish.
- Video/writeup lead: architecture diagram, recording, writeup, submission.

## 8. Quick start (any teammate)

Commands are for Windows PowerShell. On macOS/Linux use `source .venv/bin/activate` and `cp`.
```powershell
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest -q                                   # expect 17 passed
$env:USE_LLM="false"; uvicorn api.local_server:app --reload --port 8000

# second terminal
cd frontend
copy .env.example .env
npm install; npm run dev                    # open http://localhost:5173, click "Seat everyone"
```
Prerequisites: Python 3.12, Node 20+, Docker Desktop, AWS CLI v2, AWS SAM CLI, VS Code with the Claude Code extension.

## 9. Using this with Claude Code

Open the repo root in VS Code. Claude Code loads `CLAUDE.md` automatically. Start a session with:
> Read docs/PROJECT_CONTEXT.md, CLAUDE.md and docs/BUILD_GUIDE.md. Summarise the current status and the next unfinished task for my role (<your role>), then help me do it. Explain each change before making it.

Ready-made prompts for each step (deploy, Bedrock, stretch features, pre-submission review) are in BUILD_GUIDE section 13.

**Working agreements for the team**
- Work on branches (`feat/heater-broke`, `fix/...`) and open small PRs to `main`. Amplify deploys from `main`.
- Run `pytest -q` before every push. Don't merge red tests.
- Respect the invariants in `CLAUDE.md` (switch literals for hard rules, integer weights, a pure solver, never trusting LLM ids).
- Never commit AWS keys or `.env` files (`.gitignore` already covers `.env`).
- After 18:00 Sunday: fixes only, no new features.
