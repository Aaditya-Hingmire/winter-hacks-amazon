# Shaadi Seating Solver: build guide

This guide explains **what** we built, **why** each design decision was made, and **how** to
continue in VS Code with Claude Code. Read it top to bottom once as a team (about 45 minutes),
then use the sections as reference while building.

**Contents**
1. The problem, stated precisely
2. Setup (Windows 11)
3. Phase 1: the core solver (CP-SAT), concept by concept
4. Phase 2: late RSVPs (minimal-change re-solve)
5. Phase 3: explaining "no solution" (unsat cores)
6. Phase 4: the rules agent (Strands + Bedrock)
7. Phase 5: the API and AWS deployment (SAM)
8. Phase 6: the frontend and Amplify Hosting
9. Phase 7: the unique feature, the Warmth Map
10. Demo video, writeup, and judging criteria
11. Interview prep: questions you will be asked
12. Remaining timeline and team split
13. Prompts for Claude Code
14. Troubleshooting

---

## 1. The problem, stated precisely

**Input**
- **Guests** (about 400). Each has a `family_id`, a side (bride/groom/both), an age group
  (child/adult/senior/elder), a wheelchair flag and a relation ("chacha", "dadi").
- **Hall**. Tables with position (x, y in metres), capacity, accessibility and zone (bride side or
  groom side). Also heaters, openings (gates, open tent sides) and the stage (mandap).
- **Rules** from the family: apart, together, warm_seat, near_stage, pin, avoid_table. Each one is
  either **hard** (must hold) or **soft** (a weighted wish).

**Output**: an assignment `guest → table`.

**Hard constraints**, which a valid plan can never break:

| # | Constraint | Why |
|---|---|---|
| H1 | every guest has exactly one table | obvious |
| H2 | seats used at a table ≤ capacity (a wheelchair counts as 2 seats) | physical space |
| H3 | a family sits together; a family too big for one table sits at neighbouring tables | social norm |
| H4 | wheelchair users only at accessible tables | safety |
| H5 | every hard user rule | the family said "must" |

**Soft objective**, minimise the weighted sum of:
- cold exposure: elders and kids at cold tables
- guests seated in the other side's zone
- unmet soft user rules
- (re-solve only) guests moved from their previous table

**Why it's hard.** With 97 family blocks and 44 tables there are 44⁹⁷ ≈ 10¹⁵⁹ raw assignments.
Lewis & Carroll (2016) show the problem generalises **graph k-colouring**: treat each "apart"
pair as an edge and each table as a colour. Graph colouring is NP-hard, so no known algorithm is
fast on every instance. We can't brute-force it, and a greedy pass ("seat the biggest family
first") gets stuck: it seats a family at a warm table, then later finds the wheelchair dadi has
nowhere to go. We need a solver that searches, backtracks and learns.

**Why not just ask an LLM?** An LLM produces a plausible-looking plan, but nothing *guarantees*
the uncles are apart or the capacity holds. With 400 guests a mistake becomes very likely,
and the user can't spot it. So the LLM does what it's good at (understanding language) and the
solver does what it's good at (guarantees). This split is the core of the pitch.

---

## 2. Setup (Windows 11)

Install once per laptop:
1. **Python 3.12** from python.org (tick "Add to PATH"). OR-Tools has wheels for 3.9–3.13, and Lambda runs 3.12.
2. **Node.js 20 LTS** or newer.
3. **Docker Desktop**. SAM builds the Lambda container image with it.
4. **AWS CLI v2** and **AWS SAM CLI** (both have MSI installers).
5. **VS Code** + the **Claude Code** extension. Open the repo folder; Claude Code reads `CLAUDE.md`.
6. Git. Push the repo to GitHub early, because Amplify Hosting deploys from it.

AWS account:
```powershell
aws configure            # access key, secret, region: ap-south-1 (Mumbai), output: json
aws sts get-caller-identity
```
Don't use the root user's keys: create an IAM user (or use IAM Identity Center) with admin rights for the
hackathon, and delete the keys afterwards. Also complete **student verification on AWS Builder Center**,
which the hackathon requires.

Run it locally (two terminals):
```powershell
# terminal 1
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest -q
$env:USE_LLM="false"
uvicorn api.local_server:app --reload --port 8000

# terminal 2
cd frontend
copy .env.example .env
npm install
npm run dev
```
Open http://localhost:5173 and click **Seat everyone**. For interactive API docs, open
http://localhost:8000/docs.

**Repo map**
```
backend/
  solver/models.py      Pydantic models: Guest, Table, Hall, Rule, SolveRequest/Response
  solver/blocks.py      families -> blocks, big-family splitting, seat units, cold sensitivity
  solver/warmth.py      the Warmth Map model (heaters, draughts -> 0..1 warmth)
  solver/solver.py      THE CP-SAT MODEL (read this most carefully)
  solver/scoring.py     independent rule checker, stats, "why is this guest here?"
  agent/rules_agent.py  Strands agent + tools + offline parser
  api/service.py        route logic + PlanStore (DynamoDB or local files)
  api/lambda_handler.py AWS Lambda entry point
  api/local_server.py   FastAPI dev server, same routes
  data/generate_sample.py  the 400-guest sample wedding (fixed seed)
  tests/                17 tests: solver, API flow, agent
  Dockerfile            Lambda container image
infra/template.yaml     SAM: HTTP API, Lambda, DynamoDB, IAM
frontend/src/           App.jsx, FloorPlan.jsx (SVG), Panels.jsx, api.js, styles.css
amplify.yml             Amplify Hosting build spec
```

---

## 3. Phase 1: the core solver

### 3.1 What CP-SAT is
**Constraint programming (CP)**: you *declare* variables, the values they may take, and the
rules between them. The solver finds values that satisfy every rule, and optionally minimises
an objective. You describe *what* a valid plan is, not *how* to find it.

**SAT solving**: deciding whether a Boolean formula can be made true. Modern SAT solvers use
**CDCL** (conflict-driven clause learning). When a partial assignment fails, the solver works
out *why*, records that reason as a new clause, and never repeats that mistake anywhere in the
search tree. That's how they handle millions of variables.

**CP-SAT** (Google OR-Tools) combines both. It turns integer and Boolean constraints into
SAT-style reasoning ("lazy clause generation"), adds linear-programming relaxations for bounds,
and uses large-neighbourhood search (LNS: fix most of a good solution and re-optimise a small
part). With `num_workers = 8` it runs a **portfolio**: 8 different strategies in parallel that
share solutions and learned clauses. It has won the MiniZinc Challenge (the main CP solver
competition) many times.

**Status values you'll see**
- `OPTIMAL`: a plan was found, and it is *proven* that no better plan exists.
- `FEASIBLE`: a plan was found, but the time limit ran out before the proof. This is normal
  for big instances. Our plans are found within about 2 s and barely improve after 5 s, so we stop at 8 s.
- `INFEASIBLE`: it is *proven* that no plan satisfies all hard constraints. Section 5 explains how we say why.

### 3.2 Step 1: turn families into blocks (`blocks.py`)
A family always sits together, so we let the solver make **one decision per family** rather than one per person.

```
guest-level model : 400 guests × 44 tables = 17,600 Boolean variables
block-level model :  97 blocks × 44 tables =  4,268 (4,132 after pruning)
```
Fewer variables shrink the search space, and the "family together" constraint disappears
entirely because it is built into the model. Choosing a representation that makes a whole
class of constraints unnecessary is the most important modelling skill. Mention it in interviews.

**Big families.** The Malhotra joint family has 14 people, but tables seat 10. `_balanced_split`
cuts it into the fewest parts that fit, as evenly as possible (7 + 7, not 10 + 4), using the
**LPT heuristic**: sort members by size and always place the next one in the emptiest part. The
solver is then told that the parts must sit within `neighbour_radius` metres of each other (H3).

**Seat units.** A wheelchair takes the space of about 2 chairs, so `seat_units(g) = 2` for wheelchair users.
Capacity is checked in seat units.

**Cold sensitivity.** Elder 6, senior 3, child 2, adult 0. Adults are 0 on purpose: otherwise a
family of 8 adults would outweigh a dadi–dada couple for the warm table.

### 3.3 Step 2: decision variables (`solver.py`)
```python
x[b, t] = model.NewBoolVar(...)   # 1 if block b sits at table t
```
**Pruning.** We don't create `x[b,t]` if block b can never sit at table t: the block is bigger
than the table, or it has a wheelchair user and the table isn't accessible. A variable that
doesn't exist can't be chosen, so we get those constraints for free and the model is smaller.
The helper `B.X(b, t)` returns the variable, or the constant `0` for a pruned pair.

### 3.4 Step 3: hard constraints
```python
# H1: each block at exactly one table
model.AddExactlyOne(x[b, t] for t in T if (b, t) in x)

# H2: capacity in seat units
model.Add(sum(seats[b] * x[b, t] for b in B if (b, t) in x) <= capacity[t])

# H3: part p of a split family at table t  =>  part q at a neighbouring table
model.Add(x[p, t] <= sum(x[q, u] for u in neighbours[t])).OnlyEnforceIf(switch)
```
Read H3 as an implication written in arithmetic. If `x[p,t] = 1`, the right-hand side must be
≥ 1, so q is at some neighbour of t. If `x[p,t] = 0`, the constraint is trivially true. Writing
"if-then" as an inequality over 0/1 variables is a standard **linearisation trick**.

**User rules** (`_add_rule`):

| Rule | Hard version | Soft version (penalty in objective) |
|---|---|---|
| apart | for each table: `sum(x[b,t] for b in rule) ≤ 1` | `v_t ≥ sum − 1`, penalty `w·v_t` (v_t = extra people at that table) |
| together | for each table: `x[b0,t] == x[b,t]` | `same_t ⇒ x[b0,t]` and `same_t ⇒ x[b,t]`, reward `w·same_t` |
| pin | `x[b, table] == 1` | penalty `w·(1 − x)` |
| avoid_table | `x[b, table] == 0` | penalty `w·x` |
| warm_seat | forbid tables with coldness ≥ 6 | penalty `w·coldness_t·x[b,t]` |
| near_stage | forbid tables with stage cost > 3 | penalty `w·stage_cost_t·x[b,t]` |

**The soft "together" trick.** We want a reward only when *both* blocks are at table t. That's
an AND of two Booleans, which isn't linear. We add `same_t` with two implications
`same_t ⇒ x[b0,t]` and `same_t ⇒ x[b,t]`. Because we're *minimising* `−w·same_t`, the solver
sets `same_t = 1` whenever it's allowed to, which is exactly when both are at t. We only need
the upper bounds: the objective pushes `same_t` up. Interviewers like this "one-sided
linearisation" argument.

**Constants in the objective.** "Penalty w unless together" is `w·(1 − same)` = `w − w·same`.
The `w` part is a constant (`B.obj_const`), and only `−w·same` touches variables. The stability
penalty uses the same trick.

### 3.5 Step 4: the objective
```
minimise  Σ 10 · coldSens_b · coldness_t · x[b,t]          (S1 cold exposure)
        + Σ 3 · (#other-side guests in b) · x[b,t]          (S2 zone; only bride/groom-zoned tables)
        + Σ soft-rule penalties                             (S3)
        + Σ 40 · (#guests of b previously at t) · (1 − x[b,t])   (S4 stability, re-solve only)
```
All weights are **integers**, because CP-SAT only accepts integer coefficients (it's exact
arithmetic, not floating point). That's why coldness is an integer from 0 to 10, not a float.
The weights are in `Weights` and can be tuned. Their sizes encode priorities: moving an already
seated guest (40) costs more than a guest sitting in the other side's zone (3).

### 3.6 Step 5: solve and read the answer
```python
solver = cp_model.CpSolver()
solver.parameters.max_time_in_seconds = 8
solver.parameters.num_workers = 8   # 4 on Lambda (4 GB of memory gives ~2.3 vCPU)
status = solver.Solve(model)
```
Then we read `solver.Value(x[b,t])` and expand blocks back into guests.

### 3.7 Checking the plan independently (`scoring.py`)
`evaluate_rules` re-checks every rule with plain Python loops over the final assignment, without
looking at the model. If the model has a bug (say, a constraint that was never added), the
checker catches it. The tests rely on this: `test_all_hard_rules_satisfied`,
`test_families_together_or_neighbouring` and the capacity test all recompute from scratch.

### 3.8 Try it yourself
```powershell
cd backend
python -c "import json; from solver import *; d=lambda f: json.load(open(f'data/sample_{f}.json')); r=solve(SolveRequest(hall=d('hall'), guests=d('guests'), rules=d('rules'), use_warmth_model=True)); print(r.status, r.solve_time_s, r.stats)"
```
Experiments to understand the model:
1. Set `time_limit_s=1`, then 20. Compare `objective`: how much does more time buy?
2. Make R1 soft (`"hard": false`) and add pins that put Mohan and Raju at the same table. Is it
   now FEASIBLE, with R1 reported as NOT MET?
3. Set `Weights(cold_per_sensitivity=0)`. Watch `avg_coldness_elders` rise to the hall average.

---

## 4. Phase 2: late RSVPs (minimal-change re-solve)

**The problem.** If the plan is re-solved from scratch after the Sharma family RSVPs, the solver
may find an equally good but completely different plan. In our test it **moved 277 of 400
guests**. The place cards are printed and families have been told where they sit, so that's a disaster.

**The fix: a stability term.** Pass `previous_plan` (guest → table). For each block and each
table its members previously sat at, add the penalty `40 · count · (1 − x[b, t_prev])`. Moving
anyone now costs 40 per person, so the solver only moves people when it really has to (for
example, to make room). **Result: 0 guests moved, and the re-solve took 0.9 s.**

**Hints (warm start).** `model.AddHint(x[b, t_prev], 1)` gives CP-SAT the old plan as a
starting point. Hints are suggestions, not constraints, so they speed up the search without
restricting it. That's why the re-solve takes 0.9 s instead of 8 s.

**In the cloud.** Every successful solve with an `event_id` is saved in DynamoDB as a new version.
`resolve_from_latest: true` loads the latest version as `previous_plan`, so the plan
history is auditable (v1 → v2 → v3).

This is the brief's "hard part": *"adjusting it when a family RSVPs at the last minute."* Lead with it in the video.

---

## 5. Phase 3: explaining "no solution"

When the family writes contradictory rules ("Mohan and Raju apart", "Mohan at T10",
"Raju at T10"), a bare `INFEASIBLE` is useless. We want: *"These three rules clash; relax one."*

**Step 1: prechecks** (`prechecks()`). Cheap arithmetic before solving: total seats, accessible
seats, "apart" between members of the same family. These give the clearest messages ("Add 2
more 10-seat tables").

**Step 2: switch literals + assumptions.** Each hard rule gets its own Boolean switch:
```python
lit = model.NewBoolVar("sw3")
model.Add(sum(...) <= 1).OnlyEnforceIf(lit)     # rule active only if lit is true
model.AddAssumptions([all switches])            # "assume every switch is on"
```
If the model is infeasible *under these assumptions*, CP-SAT can return
`SufficientAssumptionsForInfeasibility()`: a subset of switches that already causes
infeasibility. In SAT terms, this is an **unsatisfiable core**.

**Step 3: core minimisation** (`_minimise_core`). That core is *sufficient* but may include
innocent rules. Our first test caught Pinky bua's unrelated rule in it. **Deletion-based
minimisation** fixes that: drop each rule in turn; if the rest is still infeasible, the dropped
rule was innocent, so leave it out. The result is a **Minimal Unsatisfiable Subset (MUS)**:
removing *any* rule from it makes the problem solvable, which is exactly what the user needs.
Each check is a pure feasibility solve (objective cleared), taking milliseconds.

Output from the test:
```
These rules cannot all be satisfied at the same time. Relax or remove at least one of them:
Rule R1: "Mohan chacha aur Raju chacha ko alag tables pe rakhna"
Rule P1: "Mohan chacha at T10"
Rule P2: "Raju chacha at T10"
```

---

## 6. Phase 4: the rules agent (Strands + Bedrock)

**The design principle: the LLM proposes, code verifies, the human confirms, then the solver
guarantees.** The LLM is never trusted with correctness.

**Why an agent, not one prompt.** "Mohan chacha" is not a guest id, and there may be several
Mohans. In **Strands Agents** (AWS's open-source agent framework) you decorate Python functions
with `@tool`. The model reads their docstrings and decides when to call them. This is the
**agent loop**: think → call a tool → read the result → think → answer. Our tools:
- `find_guests(query)`: fuzzy search on name and relation (difflib ratio ≥ 0.8 handles
  spelling variants like Kamla/Kamala). The 400-guest list never goes into the prompt.
- `list_tables(only_accessible)`: resolves "table 12".

**Structured output.** `agent(prompt, structured_output_model=ParsedRules)` makes Strands return
a validated Pydantic object, so the JSON shape is guaranteed. Then `parse_rules` drops any rule
whose ids don't exist, and the UI shows the rules for confirmation ("Add these rules").

**Ambiguity is a feature.** If "Kamla dadi" matches three guests, the agent (and the offline
parser) asks *"Which one?"* and lists them. Show this in the demo: it proves the system doesn't guess.

**Offline fallback.** With no AWS credentials, or `USE_LLM=false`, a regex parser handles the
common phrasings (alag, saath, heater, stage, "table 44 pe mat"). The demo and the tests keep
working without the cloud, and the response's `mode` says which path ran.

**Enabling Bedrock**
1. AWS console → Amazon Bedrock → *Model catalog*, in your region (ap-south-1). Open a Claude
   model. If asked, submit Anthropic's one-time use-case form.
2. Copy the **inference profile id** shown for your region. The default in the code is
   `global.anthropic.claude-sonnet-4-6` (Strands' own default). If that isn't available in your
   region, use the profile id you see (often prefixed `apac.`) and pass it as the SAM parameter
   `BedrockModelId`, or locally as `$env:BEDROCK_MODEL_ID`.
3. Test locally:
   ```powershell
   $env:USE_LLM="true"; $env:BEDROCK_REGION="ap-south-1"
   python -c "import json; from agent.rules_agent import parse_rules; h=json.load(open('data/sample_hall.json')); g=json.load(open('data/sample_guests.json')); print(parse_rules('Kamla Devi dadi ko heater ke paas bithana, aur Mohan chacha ko Raju chacha se door rakhna', g, h))"
   ```
   `mode` should be `"llm"`. If it says offline, `errors` contains the reason.

---

## 7. Phase 5: the API and AWS deployment

**Architecture**
```
React (Amplify Hosting) ──HTTPS──► API Gateway HTTP API ──► Lambda (container) ──► DynamoDB
                                                              └──► Bedrock (via Strands)
```
- **Why one Lambda for all routes.** It's simpler to deploy and debug, and it only has one cold
  start. `lambda_handler.py` routes on `event["routeKey"]` (e.g. `"POST /solve"`), which is the
  API Gateway **payload format 2.0**.
- **Why a container image.** OR-Tools ships native libraries. Container images can be up to
  10 GB and build the same way on every laptop, whereas zip packages are capped at 250 MB unzipped.
- **Why 4096 MB of memory.** Lambda allocates CPU in proportion to memory (up to 6 vCPU at
  10 GB). CP-SAT's parallel workers benefit from more cores. `SOLVER_WORKERS=4`.
- **Timeouts.** HTTP APIs end requests at 30 s, so solves are capped at 8 s.
- **DynamoDB key design.** Partition key `event_id`, sort key `version` (number). "Latest plan"
  is a `Query` with `ScanIndexForward=False, Limit=1`. Items are limited to 400 KB; a 400-guest
  plan is about 100 KB. Billing is on-demand (`PAY_PER_REQUEST`), so an idle table costs nothing.
- **IAM least privilege.** The function gets CRUD on its own table only (`DynamoDBCrudPolicy`),
  plus `bedrock:InvokeModel*`.
- **The same code runs locally.** `local_server.py` (FastAPI) calls the same `service.py`,
  and `PlanStore` writes JSON files instead of DynamoDB when `PLANS_TABLE` isn't set.

**Deploy**
```powershell
cd infra
cfn-lint template.yaml                  # should print nothing
sam build                               # builds the container (Docker Desktop must be running)
sam deploy --guided                     # first time: accept defaults, region ap-south-1,
                                        # "ApiFunction has no authentication. OK?" -> y
# note the ApiUrl output
curl https://<api-id>.execute-api.ap-south-1.amazonaws.com/sample
```
Test locally against the real container: `sam local start-api` (port 3000).

**Cost.** Lambda, API Gateway and DynamoDB stay inside the free tier at hackathon volumes. Bedrock
charges per token: about 2–5k tokens per rule-parsing call, a fraction of a rupee each. Your
$200 of new-account credits more than covers it. When you're done: `sam delete`.

**Security note for the writeup.** The demo API is public and unauthenticated. For a real product,
add Cognito sign-in and an API Gateway JWT authoriser. Saying this shows you know the gap.

---

## 8. Phase 6: the frontend

**Component map**
- `App.jsx`: all state (hall, guests, rules, plan, change banner). Calls `api.js`.
- `FloorPlan.jsx`: pure SVG. Hall metres × 20 = pixels. **The y-axis is flipped**
  (`fy(y) = (height − y)·S`) because the hall's y = 0 is the entrance at the bottom, while SVG
  y grows downward. Seats are dots placed around each table at angle `2πi / capacity`,
  coloured by age; wheelchair users are squares; guests who just moved get gold rings.
  The heat map is a grid of `<rect>` cells coloured on a cold → neutral → warm ramp.
- `Panels.jsx`: Family rules (textarea → agent → confirm), Late changes (add a family or
  remove a guest → re-seat with `previous_plan`), Find a guest (search → "Why T26?").
- `styles.css`: one token set (CSS variables). Marigold and plum for the wedding, cold blue and
  heater amber for the warmth map. Fonts: Yatra One (title) and Mukta (UI).

**Deploy on Amplify Hosting**
1. Push the repo to GitHub.
2. AWS console → Amplify → *Create new app* → GitHub → pick the repo and branch.
3. It's a monorepo: Amplify detects `amplify.yml` at the root, with `appRoot: frontend`.
4. Add the environment variable `VITE_API_URL` = your ApiUrl from SAM (no trailing slash).
5. Deploy. Every `git push` redeploys.

---

## 9. Phase 7: the unique feature, the Warmth Map

### 9.1 Why it's the right feature
- **It's winter-specific.** The brief says *"give grandparents a spot away from the draught."*
  Existing tools (weddingseatplanner.com, Venngage, PerfectTablePlan) only model who sits with
  whom, not *where in the hall* is cold.
- **It's visual.** A heat map with cold blue at the gate, amber halos at heaters, and elder dots
  clustered in the warm zones makes the value clear in a few seconds of video.
- **It's explainable.** "Why is Dadi at T26?" → "As an elder, Kamla was given one of the warmest tables (warmth 0.80)."

### 9.2 The model (`warmth.py`)
```
heat(p)    = Σ_heaters  power   / (1 + (d/3.5 m)²)
draught(p) = Σ_openings draught / (1 + (d/5 m)²)
warmth(p)  = minmax_normalise(heat − draught) over the hall      → 0..1
coldness(t) = round(10 · (1 − warmth(t)))                        → integer 0..10 for CP-SAT
```
Radiant heat falls off roughly with distance squared (the inverse-square law). `1 + (d/R)²`
avoids the value blowing up next to the heater, and R controls how far the heater reaches.
**Be honest in the writeup**: this is a cheap, explainable proxy, not a fluid simulation, and the
constants are tunable. That honesty reads as engineering maturity.

Results on the sample: elders' average coldness is 2.3 against 3.5 for everyone, and 0 elders sit at cold tables.

### 9.3 How to demo it
1. Toggle **Warmth map** off: plain floor plan.
2. Toggle it on: the heat map appears. Point at the main gate (blue) and the heaters (amber).
3. Click **Seat everyone**. Plum elder dots cluster around the heaters.
4. Find "Kamla Devi" → **Why T26?** → the warmth reason plus "wheelchair-accessible".

### 9.4 Stretch ideas (only if the core is deployed and recorded)
Ranked by value per hour:
1. **"Heater broke" scenario**: delete heater H3 and re-seat with minimal change. Elders near it move
   to other warm spots and nobody else moves. About 30 minutes (UI button + `previous_plan`), and a great video moment.
2. **CSV guest upload**: parse in the browser, map columns. About 1 hour.
3. **Printable place cards / table list PDF**: `window.print()` with a print stylesheet. About 45 minutes.
4. **Drag a heater on the plan**: the warmth grid recomputes live (`/warmth`). About 1.5 hours.
5. Seat-level layout (who sits next to whom): a second solve inside each table. Skip it for now.

---

## 10. Demo video, writeup, and judging criteria

**How the criteria map to features**

| Criterion | What we show |
|---|---|
| Idea and impact | Indian winter weddings, 400 guests, elders in the cold, constant last-minute RSVPs |
| Built on AWS | Strands Agents + Bedrock, Lambda (container), API Gateway, DynamoDB, Amplify; architecture slide |
| Design and usability | Hinglish input, "which Kamla dadi?" question, heat map, "Why T26?" |
| Execution | It works: 400 guests in about 8 s, 35 tests, deployed URL |
| Demo video | Script below, under 3 minutes |

**Video script (2:50)**
| Time | Shot | Voice-over |
|---|---|---|
| 0:00–0:15 | Photo of a wedding seating chart covered in sticky notes | "400 guests, two uncles who can't sit together, and a dadi who mustn't sit near the gate in December." |
| 0:15–0:35 | App loads, warmth map on | "Shaadi Seating Solver. The hall knows where the heaters are and where the cold comes in." |
| 0:35–1:05 | Type "Kamla dadi ko heater ke paas bithana" → agent asks "which Kamla dadi?" → retype "Kamla Devi dadi…" → rule found → Add these rules | "Write the family's rules in your own words. An agent on Amazon Bedrock looks up the guests, and asks when a name is ambiguous instead of guessing." |
| 1:05–1:30 | Heater-proof on → Seat everyone → "If something goes wrong" card: 0 in every row | "A constraint solver seats all 400 in about 8 seconds and guarantees every 'must' rule. And it plans for the worst: whichever heater fails, no elder ends up cold." |
| 1:30–2:05 | Control room → type "heater 2 band ho gaya" → green "No one needs to move", H2 crossed out, Copy for WhatsApp | "10 pm, heater 2 runs out of gas. The coordinator just says so. A normal plan would need 11 guests to move; across all five heaters, 43. Ours: none here, at most 5 in total." |
| 2:05–2:20 | Type "Mohan chacha ke saath 3 bachche aur aaye" → move list → timeline shows each version | "Extra kids turn up. They get seats, nobody else is disturbed, and every change is saved." |
| 2:20–2:40 | Architecture diagram | "Strands Agents and Bedrock for language, OR-Tools CP-SAT on Lambda for guarantees, DynamoDB for an event-sourced plan history, Amplify for hosting." |
| 2:40–2:50 | Two clashing pin rules → red banner listing exactly the clashing rules | "And impossible requests get explained in the family's own words." |

Record at 1080p with OBS, zoom in on the UI, and keep each shot under 25 seconds.

**Writeup outline**
1. Problem: one person, one moment (the dadi in the cold, the late RSVP).
2. What it does: the five bullets from the README.
3. How it works: blocks → CP-SAT model (a short version of section 3), the Warmth Map formula,
   the minimal-change re-solve, MUS explanations, agent + verification.
4. AWS architecture and why each service.
5. Results: 400 guests, 97 blocks, 4,132 variables, about 8 s; re-solve 0.9 s, 0 guests moved against 277;
   heater-proof: 0 cold elders in all 7 scenarios at no extra solve time; across all 5 single-heater
   failures, 43 guest moves for a normal plan against at most 5 for a heater-proof one; 35 tests.
6. Prior work: Bellows & Peterson 2012, Lewis & Carroll 2016, and how we differ.
7. Limitations and next steps: honest warmth proxy, no auth yet, seat-level layout.

---

## 11. Interview prep: questions you will be asked

- **Why is heater-proof a hard guarantee and not a min-max objective?** We built and measured both.
  Minimising the worst scenario's total cold exposure traded elders against kids (4 elders still
  cold late at night) and lost a soft rule within the 8 s limit. The hard N-1 constraint gave 0
  cold elders in every scenario, kept every rule and solved just as fast. It also has a switch
  literal, so when it's impossible the MUS names it.
- **Why only N-1 and not two heaters failing?** Same reason as power grids: single failures are
  the likely ones. Guarding against every pair would make almost every table "cold" and leave the
  guarantee impossible to meet.
- **Why does the control room not re-apply N-1 after a failure?** That would guard against a
  *second* failure on top of the first (N-2) and reshuffle the hall: our first version moved 31
  guests because of this. On the day the promise is "warm right now", for every plan.
- **What was the subtle bug in the warmth scale?** Warmth is min-max normalised. Normalising a
  scenario on its own range re-stretches the scale, so losing a heater looks harmless. Everything
  is measured against the hall as designed; a test checks that removing a heater never makes a
  table warmer.

- **Why CP-SAT and not simulated annealing or a genetic algorithm?** Metaheuristics can't
  *guarantee* hard constraints or prove infeasibility; they only make violations unlikely. CP-SAT
  guarantees the hard rules, reports optimality or infeasibility, and gives us unsat cores for
  explanations. Annealing would be a fair choice for 10,000+ guests with soft rules only.
- **Why not an integer program (MIP)?** It's possible. Bellows & Peterson did it, and their solver
  ran for 36 hours without proving optimality. Our model is full of logical constraints
  (implications, enforcement literals) where CP-SAT's SAT core is strong, and assumptions
  give us cores natively.
- **What's the complexity?** NP-hard (it reduces from graph colouring). In practice the block
  aggregation and pruning keep it at about 4k Boolean variables, and CP-SAT finds a high-quality
  plan in about 2 s.
- **How do you know the plan is correct?** An independent checker re-verifies every rule
  without the model, and the tests assert capacity, family adjacency, accessibility and all hard rules.
- **What breaks at 5,000 guests?** Solve time. Mitigations: decomposition (seat each side separately,
  then fix), LNS with more time asynchronously (Step Functions + polling), or symmetry breaking
  for identical tables.
- **Why is the LLM not allowed to seat people?** No guarantees, and errors are invisible. The LLM
  does language → structure, and deterministic code verifies it.
- **How would you scale the API?** Lambda already scales horizontally. For long solves, move to
  async: POST returns a job id, a Step Functions state machine runs the solve, and the client polls.
- **What would you add with Cognito?** User pools for planners, a JWT authoriser on the HTTP API,
  `event_id` scoped to the user id, and per-event sharing.
- **Explain one linearisation.** The soft "together" reward with one-sided implications (section 3.4).

---

## 12. Remaining timeline and team split

Deadline: **Sun 20 Dec, 23:59 IST**. Aim to submit by **21:00** to leave a buffer.

| When | Solver lead | Agent/AWS lead | Frontend lead | Video/writeup lead |
|---|---|---|---|---|
| Sat night | Run tests, read solver.py with section 3 | AWS account, IAM user, Bedrock access, `sam build` | Run UI locally, read FloorPlan.jsx | Builder Center verification for all 4, draft the writeup |
| Sun until 12:00 | Tune weights, add "heater broke" (9.4 #1) | `sam deploy`, LLM path working in the cloud | Amplify deploy, point to ApiUrl | Architecture diagram, shot list |
| Sun 12–17 | Bug fixes, more tests | CloudWatch logs check, `cfn-lint` | Polish, CSV upload if time | Record screen captures |
| Sun 17–21 | Freeze code at 18:00 | Freeze at 18:00 | Freeze at 18:00 | Edit video, finish writeup, **submit** |

Rule: **after 18:00, only fixes, no features.** One feature that runs beats five that almost do.

---

## 13. Prompts for Claude Code

Open the repo root in VS Code, open the Claude Code panel, and paste these one at a time.
Each starts by pointing Claude at the context it needs.

**Get oriented**
> Read CLAUDE.md and docs/BUILD_GUIDE.md. Then run the backend tests and tell me if anything fails on my machine (Windows 11, PowerShell). Explain each failure before fixing it.

**Learn the model**
> Walk me through backend/solver/solver.py function by function, mapping each part to the H1–H5 and S1–S4 constraints in BUILD_GUIDE section 3. Quiz me with 3 questions at the end.

**Deploy the backend**
> Follow BUILD_GUIDE section 7 to deploy the backend with SAM to ap-south-1. Run cfn-lint first. Before each command, explain what it does. Stop and ask me before `sam deploy` confirms the changeset.

**Enable the LLM path**
> Help me test the Strands agent against Bedrock (BUILD_GUIDE section 6). Find the right inference profile id for ap-south-1 and update the SAM parameter. Show me the agent's tool calls for one Hinglish sentence.

**Stretch: heater broke**
> Add a "A heater stopped working" control to the Late changes panel: pick a heater, remove it from the hall, recompute the warmth grid, and re-seat with previous_plan. Keep the invariants in CLAUDE.md. Add a backend test showing elders near the removed heater move and nobody else moves.

**Stretch: CSV upload**
> Add CSV guest upload to the frontend (columns: name, family, side, age_group, wheelchair, relation). Parse in the browser without new dependencies, validate, show errors per row, then replace the guest list.

**Before submitting**
> Review the whole repo as a hackathon judge would: does it run from the README, are there dead code paths, broken copy, or missing error messages? List issues by severity, then fix the top 5.

---

## 14. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `pip install ortools` fails | Python too new or too old. Use 3.12 and recreate the venv. |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| UI says "Could not reach the solver API" | Backend not running, or `.env` has the wrong `VITE_API_URL`. Restart `npm run dev` after editing `.env`. |
| `sam build` hangs or errors on Docker | Start Docker Desktop and make sure the WSL2 backend is enabled. |
| 504 from API Gateway | The solve plus LLM took more than 30 s. Lower `time_limit_s`, check CloudWatch logs. |
| `mode: offline` in the cloud | Bedrock access missing or wrong model id. Read `errors` in the response, then check the IAM policy and region. |
| `AccessDeniedException` for Bedrock | Model not enabled in this region, or the inference profile needs cross-region access; use `Resource: "*"` (already set). |
| Status `FEASIBLE`, not `OPTIMAL` | Normal for 400 guests. See section 3.1. |
| CORS error in the browser | API Gateway's CorsConfiguration handles it. Check the URL has no trailing slash and the route exists. |
| Amplify build fails | Check that `appRoot: frontend` matches, and that `VITE_API_URL` is set in Amplify environment variables. |
