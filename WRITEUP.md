# Shaadi Seating Solver

*Seat 400 guests at a winter wedding, keep the grandparents warm even if a heater fails, and fix the plan in seconds when the evening changes.*

## The problem

It's December, and a family is seating 400 wedding guests under a shamiana. Kamla dadi uses a wheelchair and must not sit near the main gate, where the cold comes in. Mohan chacha and Raju chacha must sit at different tables. The night before, another family RSVPs with five people.

Someone does this by hand, on a chart covered in sticky notes, and every change undoes three others. Then, at 10 pm, a gas heater runs out, and dadi's warm table goes cold.

## What it does

- Turns rules written in Hinglish ("Mohan chacha aur Raju chacha ko alag rakhna") into checked seating rules, and asks "which Kamla dadi?" instead of guessing.
- Seats everyone: families together, wheelchair users at accessible tables, no table over capacity, every "must" rule guaranteed.
- Works out which tables are warm from the heaters and open gates, and gives them to elders and kids.
- **Heater-proof seating:** elders sit only at tables that stay warm even if any one heater fails, or the night gets colder.
- **Control room:** on the day, the coordinator types what happened ("heater 2 band ho gaya") and gets back the few moves needed, ready to paste into WhatsApp.

## How we built it

**Families as blocks.** A family always sits together, so we choose one table per family, not per person: 400 guests become 97 blocks. Families too big for a table are split evenly across neighbouring tables.

**A constraint solver, not a guess.** Wedding seating is NP-hard (it generalises graph colouring). We model it in Google OR-Tools CP-SAT with 4,132 yes/no variables: hard rules are constraints it can never break, and wishes are weighted penalties.

**Warmth Map.** Each point gets a warmth score: heat from each heater minus draught from each opening, both fading with distance. It's a simple, explainable model, not a physics simulation.

**Heater-proof seating (N-1).** Like power-grid planning, we check every case where one heater fails, plus a colder late night, all on one shared warmth scale so a failure really shows as colder tables. Elders and seniors may sit only at tables warm in every case.

**Minimal-change re-seating.** After a change, the solver starts from the current plan and pays a penalty per guest moved, so it moves people only when it must.

**Explaining clashes.** Every hard rule has its own switch. When no plan exists, the solver reports which switches conflict, and we shrink that to a minimal set (drop any one rule and a plan exists), shown in the family's own words.

**Trust, but verify, the AI.** The agents look guests up with tools and answer in a fixed schema. We check every ID against the real lists, the family confirms the rules, and an independent checker re-verifies every plan. The AI never seats anyone.

## Where AWS fits

**Running on AWS now** (region `ap-south-1`, deployed with AWS SAM):

- **Amazon API Gateway (HTTP API):** one HTTPS endpoint for nine routes.
- **AWS Lambda, container image in Amazon ECR:** OR-Tools' native libraries are too large for a zip package. One 3008 MB function runs the solver and both agents.
- **Amazon DynamoDB:** every plan version and control-room update is saved with what happened, so the evening's timeline is one query.
- **AWS Amplify Hosting:** serves the React frontend.

**Integrated, not yet active:** both agents are built with **Strands Agents** on **Amazon Bedrock** (Claude Sonnet 4.6), and that code is deployed. Bedrock calls start once the account's model use-case form is approved; until then both fall back to our offline Hinglish parser, which the live app uses today.

## Results

On the 400-guest, 44-table sample:

- Seats everyone in about 8 seconds, in the cloud and locally, with all 5 sample rules met.
- Heater-proof plan: 0 elders on cold tables in all 7 cases. In our run without it, 3 were cold late at night.
- Failing each of the 5 heaters in turn: 43 guest moves in total for a normal plan, at most 5 for a heater-proof one.
- A late RSVP of 5 guests moved 0 existing guests; re-seating from scratch moved 277.
- A contradictory rule set was explained by naming exactly the 3 clashing rules. 35 automated tests pass.

## What's next

Seat-level layout, CSV upload of guest lists, printable place cards, and a login for each family.

## AI tools we used

- **Claude Code (Anthropic)**, in VS Code: environment setup, the heater-proof seating and control-room features, tests, the AWS deployment, and documentation.
- [PLACEHOLDER: every other AI tool any teammate used, e.g. for the frontend redesign or earlier code]

## Team and links

- Team: [PLACEHOLDER: names of all four teammates]
- Live app: https://main.d12uz1eaxxip9t.amplifyapp.com
- Code: https://github.com/Aaditya-Hingmire/winter-hacks-amazon
- Demo video: [PLACEHOLDER: video link]
