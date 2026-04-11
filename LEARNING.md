# swarmsim — learning from scratch

**Audience.** Either (a) a Claude agent using this as a curriculum to teach Forest, or (b) Forest reading it directly. The goal is for the reader to end up able to reason about, debug, modify, and extend swarmsim independently — without asking the author for help each time.

**How to read this.** Front to back if you've never seen it. Each part ends with a **checkpoint** (a question the teacher should ask and the student should answer before moving on) and, for most parts, an **exercise** (a concrete thing the student should try in the repo). Skip exercises on a first read; come back to them after finishing Part 10.

**How to teach from this.** If you are an agent using this as a curriculum:
1. Ask the student what part they want to start with. Default to Part 0.
2. Read the part aloud (or summarize if the student prefers). Don't skip the concrete file references — they matter.
3. At the checkpoint, ask the question. Wait for the student's answer. If they get it wrong, re-explain the part without moving on.
4. Offer the exercise. If they want to skip it, move on. If they want to try it, stay with them — run the commands, read the output, explain anomalies.
5. At the end of each part, ask "are you ready to move on, or do you want more examples?"
6. Do not rush. The point is that the student can work on swarmsim alone afterward.

---

## Part 0 — What you're looking at

`swarmsim` is a **multi-agent social simulation** that takes two inputs:
1. A **seed document** (a markdown/text file describing a scenario).
2. A **prediction question** (plain English, like "how will public discourse evolve on this?").

And produces one output:
- A **prediction report** in markdown, grounded in the simulated interactions of 10-50+ LLM-powered personas over several rounds.

### Where it comes from

Swarmsim was built by reading the `MiroFish` project (sitting right next door at `C:\dev\Mirofish\`, the parent directory of this learning doc's repo). MiroFish is an open-source implementation by 666ghj / Shanda Group of the idea "run a swarm of LLM agents in a simulated social environment and use them to predict real-world outcomes." MiroFish itself wraps two things it didn't build: the `camel-oasis` library (OASIS: Open Agent Social Interaction Simulations, from CAMEL-AI) does the actual round loop and per-agent reasoning, and Zep Cloud does the knowledge graph / memory.

Swarmsim is a **rebuild** of MiroFish's pipeline, dropping everything except the *idea*, adapted to run entirely inside Claude Code using its `Agent` tool as the per-agent runtime.

### The key departure

When MiroFish runs a simulation, it calls an external LLM API (OpenAI-compatible) for each agent each round. The LLM is a separate service somewhere.

When swarmsim runs a simulation, it **spawns Claude Code `Agent` tool sub-invocations** for each agent each round. There is no external API. There is no OpenAI SDK import. There is no LLM base URL in a `.env` file. The runtime is Claude Code itself, spawning smaller versions of itself as the agents.

That one choice has three consequences you'll see throughout:
1. **Per-agent memory is free.** Each subagent is a stateless character-actor with a fresh context window each round. We don't have to manage "agent memory" as a data structure — the prompt injection per round IS the memory.
2. **Model routing is built-in.** The `Agent` tool accepts a `model` parameter (`haiku` / `sonnet` / `opus`), so we can pick a different model per call based on a rubric. That's what `scripts/router.py` is.
3. **Parallelism is a first-class concept.** You can spawn N Agent tool calls in a single orchestrator message and they execute in parallel. This is how a 40-agent round finishes in minutes, not hours.

### Checkpoint 0

**Question:** In one sentence, what is the concrete difference between how MiroFish runs per-agent reasoning and how swarmsim runs per-agent reasoning?

**Expected answer:** MiroFish calls an external LLM API through the OpenAI SDK for each agent; swarmsim spawns Claude Code Agent tool subinvocations with a per-call model choice.

---

## Part 1 — Why simulate at all?

The question we're trying to answer (with Harbor Bay as the running example): *how will public discourse evolve on this issue, what frames dominate, where do undecideds land, what amendments become politically inevitable?*

### Why not just ask an LLM directly?

You could paste the seed into Claude and say "predict what happens." But that gives you **one model's opinion** of the most likely outcome, compressed into a few paragraphs. It's a point forecast, and it's not grounded in anything you can inspect.

What you lose:
- **Branches.** Real discourse has multiple live possibilities at any moment. A single LLM answer collapses them into "the most likely one" because that's what language modeling optimizes for.
- **Mechanism.** The LLM might say "the jobs frame will dominate" but you can't see *why*. What posts drove it? Who amplified whom? Which councilmember moved under which stimulus? Without mechanism, you can't update the prediction when new information arrives.
- **Auditability.** Every claim in the answer is ungrounded. You can't check "is that quote real?" because the LLM invented it.
- **Counterfactuals.** You can't ask "what if the leaked memo hadn't happened?" because there's no leaked-memo variable to turn off.

### Why many small LLMs instead of one big one?

If instead you simulate 40 personas and let them post, reply, like, and follow each other over 8 rounds, you get:
- **Emergence.** Dynamics you didn't design. In run_001, the narrative wasn't shaped by the councilmembers or the activists — it was shaped by `@hbcouncil_staffer7`, an anonymous insider whose two leaks triggered both frame shifts. Nobody wrote that story; the simulation produced it.
- **Branches as evidence.** The report section on "branching forecasts" lists 5 distinct paths with probabilities and trigger conditions, each one pointing at real events in the feed. The reader can inspect why Branch 3 (Coastal First counter-data collapse) is 12% and what would change the number.
- **Grounded quotes.** Every quote in the report resolves to a real `event_id` in `feed.jsonl`, so you can read the post the agent actually "wrote" in context.
- **Real counterfactuals.** You can re-run the sim with the leak removed (delete that `WORLD_EVENT` row, re-run rounds 6-8) and compare. Or inject new events mid-run ("god's-eye-view"). Or change personas.

### The honest limit

Swarmsim does NOT give you a true probability distribution over futures. 40 agents × 8 rounds is one rollout, not a Monte Carlo. To get "is this prediction stable?" you have to run the sim multiple times and compare (which is exactly what run_002 is for).

Also, the simulation is only as good as the seed and the personas. If the seed omits a key stakeholder, they won't exist in the sim. If the persona generator writes every agent as articulate and civically engaged, the feed will feel like a debate club instead of the real internet.

### Checkpoint 1

**Question:** Give two things a swarm simulation provides that a single-prompt LLM forecast doesn't.

**Expected answer:** Any two of: branches (multiple live outcomes with evidence), mechanism (you can see *which agent drove what*), grounded quotes (every cited quote maps to a real post in the feed), counterfactuals (you can re-run with one variable changed), emergence (dynamics you didn't design showing up).

### Exercise 1

Open `runs/run_001/report/report.md` (checked out from the `claude/execute-agent-task-H44Jq` branch). Read section 7 (the synthesis). Find any three `event_id` citations — they look like `r6_a3_create_post_3`. For each, look up the matching row in `runs/run_001/feed.jsonl` and read what was actually said. Notice how the report's synthesis is a true compression of real posts, not an invention.

---

## Part 2 — The three ideas that carry the system

Everything in swarmsim is a consequence of three design choices. Learn these three and the rest is implementation detail.

### Idea 1: Entities are speakers, not concepts

When you hand a seed document to the ontology generator (stage 1), it has to decide: *what are the "things" in this world?* You could answer "opinions" or "narratives" or "sentiment trends" — that's how a traditional knowledge graph might frame it.

**Swarmsim refuses to do that.** The ontology is constrained to produce entity types that are **concrete speakers with social media accounts**. "Activist" yes. "Outrage" no. "Councilmember" yes. "Policy stance" no. The prompt in `prompts/ontology.md` enforces this explicitly: *"If it cannot have a social media account, it cannot be an entity type."*

Why this matters: once you have a cast of speakers, every downstream stage has something concrete to work with. Stage 2 generates a persona per entity. Stage 4 has those personas post, reply, follow. Stage 5 reads the resulting posts to write the report. If the ontology had been abstract ("sentiment trends"), stage 2 would have nothing to turn into a persona.

**The AnonymousInsider lesson.** In run_001, the Opus ontology stage included `AnonymousInsider` as an entity type: *"Pseudonymous accounts claiming insider knowledge of a named institution, with unverifiable but potent claims."* One entity type, two personas generated from it (one of whom was `@hbcouncil_staffer7`), and the entire narrative cascade of the sim (two leaks reshaping the discourse) traces back to that single line in the ontology. This is why the router puts ontology generation on Opus — because one good decision there unlocks downstream emergence that no amount of Sonnet persona writing could create.

### Idea 2: Narrative is the storage format

When an agent takes an action — "create a post", "reply to someone", "follow them" — we don't store it as a structured graph edge. We append one row to `runs/<run_id>/feed.jsonl` and move on. That row contains fields like `event_id`, `round`, `agent_id`, `action`, `content`, `target_event_id`, etc. But the **body** of what the agent said is just prose. The sim state is an append-only journal of prose events.

Why this matters:
- **Cheap memory.** We don't have to build a knowledge graph. We don't have to run Zep or Neo4j. We don't have to decide what relationships to extract. The feed *is* the memory.
- **Human-readable.** You can open `feed.jsonl` in any editor, read 30 posts in a row, and understand the state of the simulated world. Try doing that with Zep.
- **Computable.** When you need structured queries ("top 5 posts by repost count in round 6"), you write a tiny Python filter over `feed.jsonl`. That's what `sim_summary.py` and `section_evidence.py` do. They're less than 200 lines each because the feed is just JSON.

MiroFish does the opposite: it writes agent actions as natural-language sentences into Zep Cloud, which runs an NLP pipeline to extract entity/relationship updates into a graph. That's powerful for cross-run analytics but adds a lot of surface area and cost. Swarmsim bet that, for one-off simulations ≤ 50 agents × ≤ 15 rounds, the feed is enough.

### Idea 3: Each stage is an LLM call with a strict JSON contract

Stages 1, 2, 3, and 5 are all LLM calls that produce **structured JSON output** matching a specific schema, which the Python helpers then parse and persist. The prompts in `prompts/*.md` spend a lot of words telling the model to return *only* JSON, no prose, no markdown fences, with a specific field set.

Why this matters:
- **Determinism at the seams.** The LLM does the creative work (picking entity types, writing personas, designing scheduled events) but the handoff between stages is structured data. If one stage fails, you can re-run just that stage. If you want to inspect an intermediate state, you can open the JSON.
- **Debuggability.** A run_001 failure mode becomes much easier to diagnose when each stage output is in a file. "Did the ontology have AnonymousInsider?" → one `cat` command away. "Did persona stage give us 40 distinct handles?" → one `jq` away.
- **Model routing is possible.** Because each stage is a discrete call, we can ask "which model should I use for *this* stage?" and the router has a clean decision point. If stages were streaming or intermingled, routing would be much harder.

The exception is stage 4 (the simulation loop), which makes many small LLM calls — one per agent per round — but each of those is ALSO a strict JSON contract (an action object matching the schema in `prompts/agent_turn.md`).

### Checkpoint 2

**Question:** State each of the three ideas in your own words, and for each one, name a concrete file or script in the repo where that idea is enforced.

**Expected answer (rough):**
1. Entities are speakers → enforced by `prompts/ontology.md` (the "must be a social media account" constraint).
2. Narrative is memory → enforced by `scripts/state.py` (EVENT_FIELDS defines the canonical row) and `scripts/apply_actions.py` (every action becomes one row).
3. Stages are JSON contracts → enforced by every prompt in `prompts/*.md` ending with "return only JSON, no fences" and every stage helper in `scripts/*.py` calling `json.loads()`.

### Exercise 2

Open `prompts/ontology.md`. Find the exact line that forbids abstract concepts. Then open `runs/run_001/ontology.json` (on the claude branch) and verify every entity type is a "speaker" (a kind of account that could exist on Twitter). Any exceptions? If so, can you articulate why the Opus model bent the rule?

---

## Part 3 — Architecture at a glance

```
┌─────────────────────────────────────────────────────────────────┐
│                           SKILL.md                              │
│               (instructions Claude Code follows)                │
└──────┬──────────────────────────────────────────────────────────┘
       │
       │ at each stage, fills a prompt template with state,
       │ consults the router for a model, spawns one or many
       │ Agent tool calls, parses the result, and persists it
       │ via a Python helper
       │
       ▼
┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐
│  prompts/*.md    │    │  scripts/*.py    │    │     Agent tool   │
│                  │    │                  │    │                  │
│  Templates with  │    │  Deterministic   │    │  Claude Code's   │
│  {{PLACEHOLDERS}}│    │  state handling: │    │  mechanism for   │
│  enforcing JSON  │    │  CLI + library.  │    │  spawning child  │
│  contracts.      │    │  Stdlib only.    │    │  sub-invocations │
│                  │    │                  │    │  with a model    │
│  No code. Just   │    │  No LLM calls.   │    │  chosen per call │
│  instructions.   │    │                  │    │  (haiku/sonnet/  │
│                  │    │                  │    │   opus).         │
└──────────────────┘    └────────┬─────────┘    └──────────────────┘
                                 │
                                 ▼
                      ┌────────────────────┐
                      │  runs/<run_id>/    │
                      │                    │
                      │  state.json        │
                      │  seed.md           │
                      │  ontology.json     │
                      │  agents.json       │
                      │  persona_batch_*   │
                      │  sim_config.json   │
                      │  feed.jsonl        │
                      │  router_log.jsonl  │
                      │  llm_calls.jsonl   │
                      │  round_NN_mani...  │
                      │  report/           │
                      └────────────────────┘
```

### The three-way role split

This is the thing to internalize:

- **`SKILL.md`** is the orchestrator. It does NOT execute anything directly. It is a document that tells Claude Code (or a cloud Claude Code instance) how to run the pipeline stage-by-stage, which prompt to fill at each step, which model to route to, and which Python script to use for state management. When you "run swarmsim", what actually happens is: a Claude Code instance reads SKILL.md and follows its instructions, calling tools (Bash, Read, Write, Agent) as it goes.

- **`prompts/*.md`** are the LLM instructions. They contain no code, no control flow, no "if/then". They are pure natural-language prompts with `{{PLACEHOLDER}}` tokens. The orchestrator substitutes real values into the placeholders and passes the filled template as the prompt body to an Agent tool call. The prompts are LLM-facing; they never get executed as Python.

- **`scripts/*.py`** handle deterministic state. They do not call any LLM. They parse JSON, validate, write files, compute follow graphs, filter evidence, render reports. They're stdlib-only (no external dependencies). Each one is an independent CLI entry point with a shared library `state.py` for the paths and canonical event schema.

If you're confused about "where should this change go?", the rule is:
- Is it a creative judgment the LLM should make? → prompts/
- Is it a deterministic transform on state? → scripts/
- Is it a decision about which model to use? → scripts/router.py
- Is it about how the pipeline flows? → SKILL.md

### Where state lives

Everything for one run lives in `runs/<run_id>/`. This directory is gitignored in the base repo (via `.gitignore` excluding `runs/*` except `runs/.gitkeep`), but sim branches force-add the run directory so the artifacts land in the branch for review. Nothing in `runs/` is ever referenced from the scaffold — the scaffold only *produces* it.

### Checkpoint 3

**Question:** If you wanted to change how the simulator picks who an agent follows, which of the three roles (SKILL.md, prompts/, scripts/) would you change, and what specific file?

**Expected answer:** scripts/, specifically `scripts/compute_follows.py`. The follow graph is a deterministic post-hoc transform over the persona list (influence-weighted picks with homophily + opposition blending), not a creative LLM judgment. No prompt involved, no orchestration change.

### Exercise 3

Run `ls -la` inside `scripts/` and read the first 20 lines of `state.py`. Note how `EVENT_FIELDS` defines the canonical shape of every row in `feed.jsonl`. This is the contract every other script reads and writes against.

---

## Part 4 — The five stages

The pipeline has five stages, executed in strict order. Each is driven by SKILL.md and writes one or more files into `runs/<run_id>/`.

### Stage 0: init

Script: `scripts/init_run.py`
Writes: `state.json`, `seed.md`
LLM calls: zero

Creates the run directory, copies the seed in (so later stages don't depend on a path that might move), and writes a `state.json` with `current_round=0` and an empty `stages_complete` list. This is bookkeeping. There is nothing creative here.

The `state.json` is where `current_round` lives, and it's updated by `apply_actions.py` at the end of each round. Many scripts read it to know "what round are we preparing for" or "which stage is done".

### Stage 1: ontology

Prompt: `prompts/ontology.md`
Router task: `ontology_generation`
Default model: **opus**
Writes: `ontology.json`
LLM calls: 1

This is the most important stage and it only runs once. The LLM reads the seed and the requirement, and produces a JSON spec with 6-10 entity types, 4-8 relationship types, a world summary, and key tensions. The hard rules are enforced in the prompt:
- Entities must be actors with accounts, not concepts.
- Last two entity types must be `Person` and `Organization` as fallbacks.
- Output must be valid JSON with no markdown fences.

The output shape is fixed — if parsing fails, the orchestrator retries once with the `json_repair` task (Haiku) passing the broken output + the schema in the repair prompt.

**Why Opus for this stage?** Because it's upstream of everything else. A bad entity-type choice here means every downstream persona is drawn from a bad cast. Every subsequent round of simulation is anchored on whatever the ontology decided. The leverage point for quality is here, and that's worth paying Opus rates for a single call.

### Stage 2: personas

Prompt: `prompts/persona.md`
Router task: `persona_generation`
Default model: **sonnet**
Scripts: `scripts/assemble_personas.py` → `scripts/compute_follows.py`
Writes: `persona_batch_1..N.json`, `agents.json`
LLM calls: N (where N = ceil(agent_count / 10), so 4 for a 40-agent run)

Generates the personas in **batches of ~10** spawned in **parallel**. Each call uses the same prompt template but with a different `ID_OFFSET` so the batches don't collide on agent_ids. Each batch returns a JSON array of persona objects.

**The stage 2 crisis from run_001.** Originally the orchestrator was supposed to hold all 4 batches in its conversation context and merge them into a single `agents.json` inline. This worked for the smoke test (5 agents) but timed out for the real 40-agent run. The fix: every batch must be written to `persona_batch_<N>.json` **the moment it returns**, and then a dedicated script (`assemble_personas.py`) merges the files from disk. The orchestrator never holds more than one batch in context at a time. This is in `SKILL.md` stage 2 now, and `AGENT_TASK.md` has a specific warning about it.

`assemble_personas.py` also validates every persona (required fields, int types, unique agent_ids across batches), detects duplicates, and auto-renumbers to a contiguous 1..N sequence if one batch used the wrong `ID_OFFSET`.

After assembly, `compute_follows.py` runs — this is **not** an LLM call. It's a deterministic, reproducible follow graph generator that wires each agent to 1-9 others based on their activity level, with a 60% homophily / 40% opposition blend and influence-weighted selection. The reason it's deterministic (seeded RNG, default seed 42) is so two runs with the same personas produce the same graph, isolating variation to the LLM stages.

**Why Sonnet for this stage?** The personas need variety (different stances, voices, activity levels, entity types) but the output is highly structured JSON. Opus would give marginally better personas but cost 5x more for ~2% improvement; Haiku would produce flat, interchangeable characters. Sonnet is the sweet spot.

### Stage 3: sim config

Prompt: `prompts/sim_config.md`
Router task: `sim_config_generation`
Default model: **sonnet**
Writes: `sim_config.json`
LLM calls: 1

Takes the ontology, the personas, and the requirement, and produces:
- The **initial event**: which agent kicks off the discourse, and what their opening post says (written in-character for that agent).
- **Time config**: total simulated hours, hours per round, peak hours.
- **Scheduled events**: 2-4 things that will happen mid-simulation to shake the world (a leak, a counter-statement, a viral video, a scandal). Each has a target round and an `injection` text that gets added to the feed as a `WORLD_EVENT` row.
- **Narrative hypotheses**: 3-5 things the author of the sim thinks *might* happen, framed as branches. These are evaluated post-hoc in the "hypothesis audit" report section.

The scheduled events are what make the simulation *interesting* across 8 rounds. Without them, the discourse would reach a steady state by round 3 and round 8 would look like round 3 with slightly more replies. The scheduled events are shocks that the agents have to react to.

After this stage, the orchestrator also injects the initial event as a `WORLD_EVENT` row in round 0 via `inject_world_event.py`. That's the first thing every agent sees in round 1.

### Stage 4: simulation loop

Prompt: `prompts/agent_turn.md`
Router task: `agent_turn` (or `agent_turn_influencer`)
Default model: **haiku**, bumped per signals
Scripts: `visible_feed.py` → `round_manifest.py write` → [agent spawns] → `log_llm_call.py` → `apply_actions.py` → `round_manifest.py validate`
Writes: rows to `feed.jsonl`, rows to `llm_calls.jsonl`, `round_NN_manifest.json`
LLM calls: `agent_count × total_rounds` (320 for 40×8)

This is the loop, the thing that actually "runs" the sim. For each round, in order:

1. **Scheduled world events fire.** If `sim_config.scheduled_events` has an entry for this round, `inject_world_event.py` prepends a `WORLD_EVENT` row to the feed.
2. **Compute visible feeds.** `visible_feed.py` builds a per-agent feed slice: world events (always visible), posts from accounts the agent follows (newest first), plus the top 3 trending posts from the previous round (so new voices can break in). Agents never see their own posts in their feed. Feed size is capped at 15 by default.
3. **Route per agent.** For each agent, consult the router with `{influence, round, total_rounds}`. Low/medium influence → haiku. High influence → sonnet. High influence on round 1 or round `total_rounds` → opus (pivot rounds).
4. **Declare topology.** `round_manifest.py write` records that this round will spawn N agents with the model assignments the router just decided. Topology = `single_message_parallel` (canonical). This is a new safeguard added after run_001 — more on it in Part 6.
5. **Spawn all N agent turns in parallel.** One orchestrator message with N Agent tool calls. Each subagent gets: its persona, its feed slice, its recent actions, the current round and sim time, the action menu from `prompts/agent_turn.md`, and the instruction "return one JSON object and nothing else."
6. **Log every spawn.** `log_llm_call.py` appends one row per spawn to `llm_calls.jsonl` with the model used. This is the cost-truth file (separate from `router_log.jsonl`, which is free).
7. **Collect + apply.** Parse each subagent's response, build a payload, pipe it to `apply_actions.py`. This writes the new events to the feed, updates like/repost/reply counters on target events in-place, wires any new follow edges, and bumps `state.current_round`.
8. **Validate the manifest.** `round_manifest.py validate` cross-checks that the feed actually has N agent actions for the round. Non-zero exit halts the run.
9. **Commit.** Per-round commit on the sim branch with action counts in the message. If anything goes sideways, the commit history is the audit trail.

Inside the subagent, what does it see? The filled `prompts/agent_turn.md` template, nothing else. It does NOT see the scripts, the SKILL.md, the other agents' responses, or the rest of the feed. It sees its own persona block, its own feed slice, its own recent actions, the action menu, and the output contract. That's the entire extent of its context. From its perspective, it's a person on the internet for a few seconds.

**Why Haiku as the default?** The agent turn is a bounded decision over a small action menu, with ~1500 tokens of input and ~100 tokens of output. Haiku handles this fine. For 320 calls per run, the cost difference vs Sonnet is ~5x, and at this volume it matters. Influencers get the Sonnet bump because their posts propagate through the feed and shape other agents' round-N+1 visible slices — it's worth paying more to keep those posts articulate.

**Why Opus on pivot rounds for influencers?** Round 1 and round N are narratively load-bearing. Round 1 is where the discourse gets ignited; round N is where people commit before the vote. Getting these rounds right for the agents whose posts drive the feed is worth the bump. This is in the rubric.

### Stage 5: report

Prompt: `prompts/report_planner.md` → `prompts/report_section.md`
Router tasks: `report_planning`, `report_section_routine`, `report_section_synthesis`, `report_section_descriptive`
Scripts: `sim_summary.py`, `section_evidence.py`, `render_report.py`
Writes: `report/outline.json`, `report/section_NN.md` × N, `report/report.md`
LLM calls: 1 (planner) + N (sections)

Two sub-stages. First, the **planner** reads `sim_summary.py`'s output (stats about the completed run — action counts per round, top posts by engagement, stance distributions, scheduled events that fired, narrative hypotheses) and produces an outline of 5-8 sections. Each section has a title, a goal (what question it answers), evidence needs (what filter to apply when gathering evidence), and a suggested model tier. The planner runs on **Opus** because it has to see the whole sim holistically and pick which 5-8 questions are worth answering.

Then for each section, in order (not parallel — tone should carry across sections):
1. `section_evidence.py` filters the feed by the section's `evidence_needs` (parses hints like "rounds 1-3", "influence=high", "stance=pro", "top reposts", "reply chain on <event_id>") and returns a JSON bundle of relevant events.
2. The router picks a model based on the section's `suggested_model_tier` (with an override: the final synthesis section is always forced to `report_section_synthesis` = Opus, regardless of what the outline suggested).
3. An Agent call fills `prompts/report_section.md` with the evidence bundle and section metadata, and returns the section's markdown body.
4. The body is saved to `report/section_NN.md`.

Finally, `render_report.py` assembles the sections into one `report.md` with a title header.

The key constraints in `prompts/report_section.md`:
- Every cited quote must be a real quote from `feed.jsonl`, with the format `@handle (entity_type): "exact quote"` and an `event_id` citation.
- No hedging padding ("it is important to note", "in conclusion"). Just the finding.
- Specificity over generality ("7 of 22 agents shifted from pro to conflicted after round 4" beats "many agents changed their minds").
- Length budget: 200-500 words for routine sections, up to 800 for synthesis.

### Checkpoint 4

**Question:** Walk through the pipeline for a 10-agent, 4-round run. How many LLM calls total, roughly? (Don't try to be exact — give a ballpark with the breakdown.)

**Expected answer:**
- Stage 1: 1 (ontology, opus)
- Stage 2: 1 (personas, sonnet — one batch of 10 fits in a single call)
- Stage 3: 1 (sim config, sonnet)
- Stage 4: 10 × 4 = 40 (agent turns, mostly haiku with some sonnet for influencers)
- Stage 5: 1 planner + 5-8 sections ≈ 7
- **Total: ~50 LLM calls.** Rough distribution: ~35 haiku, ~12 sonnet, ~3 opus.

### Exercise 4

Open `scripts/sim_summary.py` and read it top to bottom. It's ~150 lines. Notice how it reads three files (`state.json`, `agents.json`, `feed.jsonl`, `sim_config.json`) and produces a summary dict that gets templated into the report planner prompt. Nothing magical — it's just a filter over JSON data.

---

## Part 5 — The model router (advisor mode)

The router is the single file that decides which model handles each LLM call. It's a pure Python function with a CLI. It never makes an LLM call itself.

### The file

`scripts/router.py`. Read it top to bottom — it's short. The interesting parts are:

**`TASK_BASE`** (dict): a declarative mapping from task name to base model + reason. There are ~12 entries. If you want to change the default for a stage, this is the one place you edit.

**`decide()`** (function): takes a task name and an optional signals dict, returns a `Decision` object with the base model, the final model after adjustments, the list of adjustments that were applied (each with a before→after string), and the reason.

**Signal-based adjustments:**
- `input_size_tokens > 60_000` → bump one tier up. Big context needs a bigger brain.
- `stakes=high` → bump up.
- `stakes=low` → bump down.
- `dry_run=True` → clamp to haiku regardless.
- For `agent_turn` specifically: `influence=high` → override to sonnet; high influence + round is first or last → bump sonnet to opus.

The adjustments are additive — they compose left to right — and they're all captured in the `adjustments` list so the decision trail is auditable.

### Why it's "advisor mode"

The router is an *advisor* that any part of the pipeline can consult by task name. It doesn't actually spawn anything. It answers "if you were about to do X, here's the model I recommend." The orchestrator then uses that recommendation when building the Agent tool call.

The advantage of this split: the rubric lives in one place, the orchestrator doesn't have to hardcode models, and you can change the rubric without touching SKILL.md or any prompt.

### What run_001 taught us about the rubric

Run_001 validated the base rubric, with one lesson: **ontology is even more leverage-heavy than I thought**. The `AnonymousInsider` entity type came out of the Opus ontology call, and that one decision drove the entire narrative cascade of the sim. Without Opus at stage 1, `@hbcouncil_staffer7` doesn't exist, there's no leak, and the council vote storyline is structurally different.

So: putting Opus on `ontology_generation` (the most expensive per-call model) for a single LLM call is one of the highest ROI decisions in the rubric. We're paying $$ to get one high-quality JSON object that shapes hundreds of downstream calls.

The per-round influence rubric also held up. In run_001 there were 9 high-influence agents. Per round: 62 haiku (31 low + 20 medium + 9 high-who-got-upgraded-to-sonnet-or-opus, offset by the total-of-40-per-round accounting), 18 sonnet or opus (the 9 high × 2 router consultations per round). The "high influence on pivot round → opus" path fired as designed on rounds 1 and 8.

### The cost-truth separation

Here's the important subtlety you need to internalize:

**`router_log.jsonl` ≠ LLM calls.**

The router is a pure Python function. When SKILL.md says "consult the router before spawning an agent turn", that consultation appends a row to `router_log.jsonl`. Those rows are decisions, not spawns. They cost nothing.

**`llm_calls.jsonl`** is where the actual Agent tool spawns are logged. This is the cost-truth file.

Run_001's final summary confused these: it reported 654 LLM calls by counting `router_log.jsonl` lines. The real LLM call count was ~334. The `scripts/log_llm_call.py` script and SKILL.md section "Important: router_log.jsonl is NOT a cost report" were added in `e7d2c5e` to prevent this confusion going forward.

### Checkpoint 5

**Question:** You're adding a new stage to the pipeline that runs a single-label classifier over each post after each round to tag it as "inflammatory / neutral / conciliatory". This is 40 calls per round × 8 rounds = 320 calls. What task name would you add to `TASK_BASE`, what model would you make the default, and why?

**Expected answer:** Something like `post_classification`. Model: `haiku`. Why: it's a bounded single-label classification with short input and minimal output — Haiku's native use case. At 320 calls, cost matters. You'd only bump to Sonnet via a signal if the classification were ambiguous or the post were especially long.

### Exercise 5

Run the router CLI for a few scenarios and look at the decisions:

```
python scripts/router.py ontology_generation '{}' --explain
python scripts/router.py agent_turn '{"influence":"high","round":1,"total_rounds":8}' --explain
python scripts/router.py agent_turn '{"influence":"high","round":4,"total_rounds":8}' --explain
python scripts/router.py report_section_synthesis '{"dry_run":true}' --explain
```

Notice how the `--explain` output includes the full reasoning trail. The last one is interesting: `dry_run=True` clamps even the synthesis section down to Haiku, overriding the usual Opus default. This is the escape hatch for cheap smoke tests.

---

## Part 6 — The Agent tool as runtime

This is the departure from MiroFish that makes swarmsim interesting. It's worth understanding in detail because it has subtle implications for how the whole system is designed.

### What the Agent tool is

The Agent tool (sometimes written `Agent` or referred to as "subagent spawning") is a Claude Code tool that lets the main Claude Code instance spawn a child Claude instance with a specific prompt and model. The child runs independently, does its work, and returns its final output as text. The parent gets that text back.

Key properties:
1. **Model selection per call.** You pass `model: "haiku" | "sonnet" | "opus"` and the child runs on that model.
2. **Independent context.** The child has its own context window. It does NOT inherit the parent's conversation history. It sees only the prompt you hand it.
3. **Parallel spawning.** If the parent issues multiple Agent tool calls in a single message, they execute in parallel. This is the critical property for simulation throughput.
4. **Stateless.** The child has no memory across calls. Each call is fresh.

From swarmsim's perspective, the Agent tool means: *we can spawn 40 independent character-actors in parallel per round, each with its own persona and feed slice, and they return their action JSON at roughly the same wall-clock time.*

### Why this replaces "agent memory management"

In MiroFish (and OASIS more generally), you have to manage per-agent memory as a data structure. Agent 7 remembers the posts it saw, the friends it follows, its own recent actions. When round N+1 comes, you hand agent 7 its memory and its current context, and the LLM uses both to decide what to do.

In swarmsim, there is no per-agent memory data structure. Each round, the orchestrator builds a fresh prompt for agent 7 that includes: its persona (static), its visible feed slice (computed from the world state), and its recent actions (last 3, pulled from the feed by agent_id). That prompt is all the "memory" agent 7 has. When the subagent returns, its context is discarded.

This sounds lossy but it's actually equivalent: the feed is the source of truth, and we reconstruct each agent's memory on demand from the feed. No sync issues, no memory corruption, no stale caches. The tradeoff is more prompt tokens per call (you're re-sending the persona and feed slice each round) in exchange for zero state management.

### The parallelism is not a suggestion

Every round of stage 4 spawns 40 Agent tool calls **in a single orchestrator message**. If the orchestrator did them one at a time in separate messages, each call would block the next, and a round that should take ~30 seconds would take ~30 minutes. For 8 rounds, that's 4 hours of wall time instead of 4 minutes. This is why SKILL.md and AGENT_TASK.md both say "parallelism is non-negotiable" in bold.

### Failure mode 1: stage 2 context timeout (fixed in `d636fe5`)

The original stage 2 design had the orchestrator hold 4 persona batches in its own conversation context, then merge them inline into `agents.json` with a big Python-in-Bash command. This worked for the 6-agent smoke test but for 40 agents, the orchestrator's context grew large and the merge step started timing out on the first real run. The user reported: *"request keep timing out here I have all 4 persona batches. Let me assemble them into agents.json. Request timed out"*.

The fix: `scripts/assemble_personas.py`. Each batch gets written to `persona_batch_<N>.json` on disk the instant it returns. The orchestrator then shells out to a Python script that merges the files from disk. The orchestrator never holds more than one batch in context at once, and the assembly step is a fast deterministic subprocess that can't time out.

Lesson: **persist eagerly, assemble lazily.** Any time you're about to hold lots of intermediate data in the orchestrator's context, write it to disk and use a script to merge.

### Failure mode 2: round 8 sub-orchestrator opacity (fixed in `e7d2c5e`)

The run_001 cloud agent reported a caveat about round 8: its sub-orchestrator for that round (it was using nested sub-orchestrators to manage context budget) "generated agent responses directly in-character rather than spawning 40 children (possibly due to tool-access constraints inside that nested context)." The round's 40 actions parsed cleanly and applied without errors, but **we could not verify after the fact** whether they came from 40 independent Agent calls or from one clever in-context emulation.

Why this matters: if round 8 was in-context emulated, the "round 8 of the simulation" is really "one LLM's idea of what 40 people would say in round 8." The emergent-behavior property of the sim depends on each agent being an independent LLM call that doesn't see what the other 39 agents are simultaneously writing. If they're all being written by one narrator, you don't get emergence; you get an omniscient storyteller pretending to be 40 people.

The fix: `scripts/round_manifest.py`. Before spawning any round's agents, the orchestrator must **declare** the topology:
- `single_message_parallel` — the canonical, intended shape. N independent Agent tool calls in one message.
- `sub_orchestrator` — acceptable. Main orchestrator delegated to a child subagent which then spawned the 40 grandchildren. Nested but still parallel at the leaves.
- `in_context_emulated` — the degenerate case the fix is specifically watching for. Stops the run and surfaces the reason.
- `serial` — should never happen; recorded if it does.

After `apply_actions.py` lands, `round_manifest.py validate` cross-checks that the declared subagent count matches the actual action count in `feed.jsonl` for that round. Non-zero exit halts the run with a mismatch report.

Lesson: **any claim about spawn topology must be declared before the spawn and validated after.** Don't trust self-reports from an orchestrator about what it did; make it write the claim down in advance and then audit against the output.

### Checkpoint 6

**Question:** Explain why the stage 2 fix (assemble_personas.py) and the stage 4 fix (round_manifest.py) are the same underlying lesson, in different forms.

**Expected answer:** Both are about "don't trust the orchestrator's in-memory state for load-bearing operations." Stage 2's fix forces persisting to disk before doing the merge, so a timeout can't lose work. Stage 4's fix forces declaring topology to disk before doing the spawn, so the shape of what happened can be audited after the fact. In both cases: write the important thing down on disk immediately, don't hold it in the orchestrator's head.

### Exercise 6

Look at `scripts/round_manifest.py` and find the `VALID_TOPOLOGIES` set. Note that `in_context_emulated` is listed as valid — why? Because we need a way to *acknowledge* when it happened so the audit trail is honest, even though we don't want it to happen. The validation is declared-vs-observed; the topology field is just a label. Compare this to refusing to accept `in_context_emulated` at all — why would that be worse?

**Answer:** If the script refused to accept `in_context_emulated`, the agent in that bad state would be tempted to lie (declare `single_message_parallel` even though it's emulating). Accepting the label but flagging it in the summary keeps the audit honest.

---

## Part 7 — Reading a run

Once a run is complete, `runs/<run_id>/` contains everything you need to understand what happened. You should be able to answer diagnostic questions by reading these files by hand, without asking the LLM. Here's how.

### The inventory

```
runs/<run_id>/
├── state.json            Run metadata: config, current_round, stages_complete.
├── seed.md               The seed the run was started with.
├── ontology.json         Stage 1 output: entity types, relationships, world summary.
├── persona_batch_*.json  Stage 2 raw batches (recovery point).
├── agents.json           Stage 2 merged output: {"agents": [...]}.
├── sim_config.json       Stage 3 output: initial event, scheduled events, time config.
├── feed.jsonl            The world state. Append-only. One event per line.
├── router_log.jsonl      Every router decision. Pure-Python, free, not a cost report.
├── llm_calls.jsonl       Every actual Agent tool spawn. Cost truth.
├── round_NN_manifest.json Per-round spawn topology declared + validated.
└── report/
    ├── outline.json      Stage 5a output: section titles + goals + tiers.
    ├── section_NN.md     Stage 5b output: one markdown per section.
    └── report.md         Stage 5c output: assembled final report.
```

### Reading feed.jsonl by hand

Each line is a JSON object. The interesting fields are:
- `event_id`: like `r3_a12_create_post_1` — round 3, agent 12, action CREATE_POST, sequence 1.
- `round`: which round this happened in (0 for the initial world event).
- `agent_id`: the agent who did it (null for WORLD_EVENT rows).
- `action`: one of CREATE_POST, REPLY, REPOST, LIKE, FOLLOW, DO_NOTHING, WORLD_EVENT.
- `content`: the post body (empty for LIKE/FOLLOW/DO_NOTHING).
- `target_event_id`: for REPLY/REPOST/LIKE, which event is being responded to.
- `likes`, `reposts`, `replies`: running counters. Updated in-place when later events target this one.

To find the top-engaged post of round 5, for instance:
```
python -c "
import json
with open('runs/run_001/feed.jsonl') as f:
    events = [json.loads(l) for l in f if 'r5_' in l]
best = max(events, key=lambda e: e.get('likes',0) + 3*e.get('reposts',0) + 2*e.get('replies',0))
print(best['event_id'], ':', best.get('content',''))
"
```

### Reading router_log.jsonl vs llm_calls.jsonl

**router_log.jsonl** rows look like:
```json
{"ts": "...", "stage": "agent_turn", "decision": {"task": "agent_turn", "signals": {"influence": "high", "round": 3, "total_rounds": 8}, "base_model": "haiku", "final_model": "sonnet", "adjustments": ["influence=high: haiku→sonnet (influencer override)"], "reason": "..."}}
```
Each row is a *decision*. The `adjustments` field is the audit trail for why a bumped-up model was chosen.

**llm_calls.jsonl** rows look like:
```json
{"ts": "...", "stage": "agent_turn", "model": "sonnet", "success": true, "agent_id": 7, "round": 3}
```
Each row is a *spawn*. This is what you count for cost.

If you want to answer "how many Opus calls did the sim make?", count from `llm_calls.jsonl`, not `router_log.jsonl`. The router might have been consulted twice per agent per round (prep + spawn) but only one spawn actually cost anything.

### Common diagnostic queries

"Did every agent act in every round?"
```
python -c "
import json
from collections import Counter
with open('runs/run_001/feed.jsonl') as f:
    events = [json.loads(l) for l in f]
per_agent_per_round = Counter()
for e in events:
    aid = e.get('agent_id')
    r = e.get('round')
    if aid is not None and r is not None and r > 0:
        per_agent_per_round[(aid, r)] += 1
# If any agent missed a round, we'd see fewer than expected count
with open('runs/run_001/agents.json') as f:
    agents = json.load(f)['agents']
total_rounds = 8
expected = len(agents) * total_rounds
got = len(per_agent_per_round)
print(f'expected: {expected}, got: {got}, missing: {expected - got}')
"
```

"Which agents were most and least active?"
```
python -c "
import json
from collections import Counter
with open('runs/run_001/feed.jsonl') as f:
    events = [json.loads(l) for l in f]
activity = Counter()
for e in events:
    aid = e.get('agent_id')
    if aid is not None and e.get('action') != 'DO_NOTHING':
        activity[aid] += 1
with open('runs/run_001/agents.json') as f:
    agents = json.load(f)['agents']
by_id = {a['agent_id']: a for a in agents}
for aid, n in activity.most_common()[:5]:
    print(f'{n:3d} @{by_id[aid][\"handle\"]}')
"
```

### Checkpoint 7

**Question:** I ask you "how much did run_001 cost in LLM calls?" — which file do you read and what's the query?

**Expected answer:** Read `llm_calls.jsonl`. `wc -l` gives the total call count. To break it down by model, group by the `model` field:
```
python -c "
import json
from collections import Counter
c = Counter(json.loads(l)['model'] for l in open('runs/run_001/llm_calls.jsonl'))
print(c)
"
```
Do NOT use `router_log.jsonl` for this — that's the decision log, not the spawn log.

### Exercise 7

Pull the `claude/execute-agent-task-H44Jq` branch (run_001). Open `runs/run_001/feed.jsonl`. Find the event with the most replies. Read its content. Look up the author's persona in `agents.json`. Does the post "sound like" that persona? That's the best qualitative way to judge whether the sim is producing in-character content vs generic LLM voice.

---

## Part 8 — Modifying swarmsim

Here are the common modifications you might want to make, and where to make them.

### "I want to add a new action type for agents" (e.g., DM, BLOCK)

1. Add the new action name to `VALID_ACTIONS` in `scripts/apply_actions.py`.
2. Add any new fields (e.g., `target_agent_id` for DM recipient) to `EVENT_FIELDS` in `scripts/state.py` and to the `blank_event()` helper.
3. Update `prompts/agent_turn.md` to include the new option in the action menu and its JSON schema.
4. Update `apply_actions.py` to handle the new action in the validation and apply loops.
5. Optionally update `visible_feed.py` if the action affects feed visibility (e.g., BLOCK removes posts from the feed).

That's ~4 files for one new action type. None of them require changing SKILL.md or the router rubric unless the action is expensive.

### "I want to change the follow graph"

`scripts/compute_follows.py` is the only place. Edit `INFLUENCE_WEIGHT`, the `homophily_k` / `opposition_k` split, or the `follow_count_bounds` table. The RNG is seeded (`--seed 42`) so the output is reproducible for a given persona set.

### "I want to change the rubric"

`scripts/router.py`, specifically `TASK_BASE`. Add or edit entries. If you want a new signal (e.g., `post_length > 500`), add the logic inside `decide()` and document it in the signals block at the top of the file.

### "I want a new pipeline stage"

This is a bigger change. You need to:
1. Write a new prompt template in `prompts/`.
2. Add a new task name to `TASK_BASE` in the router.
3. Add any new state file names to `scripts/state.py`'s `RunPaths` dataclass.
4. Add orchestration instructions to `SKILL.md` (which stage it goes before/after, how to fill the prompt, how to persist the output, how to commit).
5. Add a smoke test pattern.

### "I want a new report tool"

Look at `scripts/section_evidence.py`. It currently parses free-form hints from the section's `evidence_needs` strings. To add a new filter type (e.g., "agents who changed stance"), add a new regex + handler there. The report planner's prompt should also be updated to let it request the new hint type.

### "I want to add agent memory summarization" (a noted extension point)

The idea: at round 5, summarize each agent's first 5 rounds into a 100-word "memory" and inject it into their round 6+ prompts. This gives the agents a sense of continuity without bloating the per-round prompt.

You'd need:
1. A new script `summarize_agent_memory.py` that takes a run_id and a round number, reads each agent's actions from the feed, and generates a short summary via Haiku calls.
2. A new state file `runs/<run_id>/memory/<agent_id>.md` per agent.
3. Updates to `prompts/agent_turn.md` and the orchestrator's prompt-filling step to inject the memory when it exists.
4. A new task in the router: `memory_summarization` → Haiku.

This is noted as an extension point in SKILL.md.

### Checkpoint 8

**Question:** You want to add a "QUOTE_REPLY" action (reply to a post AND republish your reply so your followers see it). What's the minimum set of files you change?

**Expected answer:** 
1. `prompts/agent_turn.md` — add QUOTE_REPLY to the action menu with its JSON schema.
2. `scripts/apply_actions.py` — add QUOTE_REPLY to VALID_ACTIONS and handle it (increments reply count on target, and the new action is visible in feed just like a regular CREATE_POST).
3. Maybe `scripts/visible_feed.py` if you want QUOTE_REPLYs to appear in feeds the same way CREATE_POSTs do (they probably should).

No changes to SKILL.md, no changes to the router, no new prompts.

### Exercise 8

Make a throwaway branch and actually add a trivial new action type like `BOOKMARK` (agent saves a post privately, no public effect). Follow the minimum-change rule from the checkpoint. Run the smoke test. You'll learn more from 30 minutes of actually modifying the code than from an hour of reading this document.

---

## Part 9 — Case study: run_001

This is the case study the system will be most instructive about, because it's the first real run and we learned specific things from it.

### The setup

- Seed: `seeds/example.md` (Harbor Bay AI zoning ordinance).
- Requirement: "How will public discourse evolve... what frames dominate, where do undecided councilmembers land..."
- 40 agents, 8 rounds.
- Run on cloud Claude Code (not this local session).
- Branch: `claude/execute-agent-task-H44Jq` (harness-assigned, not our choice).

### What happened

The Opus ontology call included `AnonymousInsider` as one of the 10 entity types, described as *"Pseudonymous accounts claiming insider knowledge of a named institution, with unverifiable but potent claims."* Stage 2 then generated `@hbcouncil_staffer7` as a specific instance of that type — a pro-ordinance, high-influence, prolific anonymous leaker tied to the city council.

Stage 3 (sim_config) scheduled 2-3 world events to fire mid-sim. One of them was labeled "Coastal First leak" — a statistical reveal that a local credit union had a 2.3x denial rate difference with 94% algorithmic decisions. This was injected as a `WORLD_EVENT` in round 6.

In the simulation loop, `@hbcouncil_staffer7` produced **two leaks** over 8 rounds. The first, in round 2, exposed St. Mary's internal coordination with the Chamber of Commerce, collapsing the Chamber's "jobs loss" framing. The second, in round 5-6, was the Coastal First redlining leak, which obsoleted every prior frame and held through the vote.

The report's executive summary (section 7) committed to: **Branch 1 — Amended Passage ~55% modal path**, with four live alternatives (Chamber defection 20%, Coastal First counter-data collapse 12%, Progressive fracture 8%, Municipal AI boomerang 5%). The load-bearing fragile fact: Coastal First never breaking its silence with credible counter-data before the vote.

### What the audit found

I verified:
- All 19 unique `@handle` mentions in the final report resolve to real agents in `agents.json`.
- Every `event_id` citation I checked in sections 5, 6, 7 resolves to a real event in `feed.jsonl`.
- Quoted lines match the actual post content verbatim (Boudreau's "After reviewing Coastal First's continued silence, I've made my decision" is literally the first sentence of `r8_a2_create_post_2`).
- The router distribution matched the rubric: 75.8% haiku, 17.7% sonnet, 6.4% opus across 654 router consultations.
- Round 1 and round 8 both showed 18 opus calls (pivot-round influencer bumps) while rounds 2-7 showed 18 sonnet calls instead — the rubric fired correctly.
- Every round had exactly 40 agent actions plus any scheduled world events. No agents dropped.
- Structural test for round 8's possible in-context emulation: **0 round-8 actions targeted another round-8 event**. This is impossible under parallel spawning (each agent's visible feed is frozen at end of round 7) but trivially possible under in-context emulation. The test passed, suggesting round 8 was probably parallel despite the caveat.

### What run_001 taught us

1. **Ontology as leverage point.** `AnonymousInsider` was a single line in a single LLM call's output, and it transformed the entire run. This is the strongest evidence yet that putting Opus on `ontology_generation` is worth it. A Sonnet ontology might have omitted the type; if it did, the entire narrative cascade of the sim would have been absent. This is emergence, and it's what we built the sim for.

2. **The rubric holds.** The declarative rubric + signal-based adjustments produced the expected distribution. No calls landed on unexpected models. The influencer override fired 9 × 2 = 18 times per round as expected.

3. **Cost accounting was broken.** The final summary reported 654 LLM calls. The real number was ~334. This was a documentation bug, not a code bug — but it led to the new `log_llm_call.py` script and the explicit `router_log.jsonl` ≠ `llm_calls.jsonl` separation.

4. **Spawn topology was unverifiable.** The round-8 caveat about sub-orchestrator emulation was a real audit gap. This led to `round_manifest.py`, which forces declaration + validation.

5. **The harness may override branch naming.** We asked for `sim/run-001`; got `claude/execute-agent-task-H44Jq`. Commit prefixes held, which is what matters for the audit. `AGENT_TASK.md` is now branch-neutral.

6. **The first real run's report was good.** Qualitative read: section 7 has specific percentages, named agents, structural contingencies, and an honest "load-bearing fragile fact" callout. It's a compression of real sim data, not a generic forecast. This was the output we were hoping to produce, and the system produced it.

### Checkpoint 9

**Question:** If you had to defend the decision to use Opus for the ontology stage (the most expensive per-call model for a single call that costs maybe $0.05), what's your strongest argument from run_001?

**Expected answer:** `AnonymousInsider`. One entity type, generated in one Opus call, unlocked the entire narrative cascade of the run (two leaks from `@hbcouncil_staffer7` drove both decisive frame shifts). Without that entity type, Stage 2 would not have generated an anonymous-insider persona, and the sim would have produced a structurally different and probably worse prediction. The $0.05 for the Opus call bought a narrative dynamic that would have been invisible to cheaper models.

### Exercise 9

On the `claude/execute-agent-task-H44Jq` branch, open `runs/run_001/ontology.json` and find the `AnonymousInsider` description. Then open `runs/run_001/agents.json` and find `@hbcouncil_staffer7`. Read their persona block. Then search `feed.jsonl` for that agent's round 2 and round 5 actions. You will watch, through four small files, the exact moment emergent behavior propagated through the pipeline.

---

## Part 10 — Glossary

- **Agent.** A simulated persona in the swarmsim world. Has a persona block (name, bio, voice, stance, influence), a follow list, and no persistent memory. Each round, a fresh LLM call is spawned with the agent's persona + its current feed slice as the prompt.
- **Agent tool.** A Claude Code mechanism for spawning child Claude instances with a specific model and prompt. The mechanism swarmsim uses as its per-agent runtime.
- **Entity type.** A category of speaker in the ontology (e.g., "TenantOrganizer", "HealthcareAdmin"). Personas are drawn from entity types. The last two entity types must always be "Person" and "Organization" as catch-alls.
- **Event.** A single row in `feed.jsonl`. Could be an agent action (post, reply, etc.) or a WORLD_EVENT injection. Has an `event_id` of the form `r<round>_a<agent>_<action>_<seq>` or `r<round>_world_<timestamp>`.
- **Feed (the).** `runs/<run_id>/feed.jsonl`. The append-only log of every event in the sim. The sim's source of truth.
- **Feed slice (visible feed).** Per-agent filtered view of the feed for one round. Contains world events, posts from followed accounts, and top trending posts from the previous round. Capped at `feed_size_per_agent` (default 15). Never shows the agent its own posts.
- **Harness.** The runtime environment that executes a cloud Claude Code task. Pre-checks out a branch, provides the Agent tool, etc. In run_001, the harness assigned `claude/execute-agent-task-H44Jq` as the branch instead of our requested `sim/run-001`.
- **In-context emulated.** A degenerate spawn topology where one LLM call pretends to be N independent agents instead of N real parallel calls. Detectable in principle via structural tests (e.g., whether round-N actions reference other round-N actions); explicitly flagged as a failure mode by `round_manifest.py`.
- **Influence tier.** `low | medium | high`. A persona attribute set at stage 2. Used by the router to decide which model to assign per agent turn.
- **JSON contract.** The pattern that every LLM call in swarmsim returns a JSON object or array matching a specific schema. Enforced in prompt text; parsed in Python.
- **LLM call.** An actual Agent tool spawn. Logged in `llm_calls.jsonl`. Costs money. NOT the same as a router consultation.
- **Manifest (round manifest).** A JSON file declaring the spawn topology for a round. Written before spawning, validated after applying. See `scripts/round_manifest.py`.
- **MiroFish.** The project whose design we imitated. Sits at `C:\dev\Mirofish\`. Runs simulations via camel-oasis + Zep. Swarmsim's cheaper, local-runtime cousin.
- **OASIS.** Open Agent Social Interaction Simulations. The library by CAMEL-AI that MiroFish uses for its actual round loop. Swarmsim does not depend on OASIS.
- **Ontology.** Stage 1 output. The list of entity types, relationships, world summary, and key tensions for a run. The creative judgment call that shapes everything downstream.
- **Pivot round.** Round 1 and round `total_rounds` — the first and last round of the sim. These are narratively load-bearing and trigger the influencer-opus bump in the router.
- **Prompt template.** A markdown file in `prompts/` with `{{PLACEHOLDER}}` tokens. Filled in by the orchestrator at call time, then handed to the Agent tool as the prompt body.
- **Router.** `scripts/router.py`. Pure-Python decision function that picks a model per task name + signals. Never makes LLM calls itself. Single source of truth for model selection.
- **Router log.** `runs/<run_id>/router_log.jsonl`. Log of every router consultation. Free (pure Python). Not a cost report.
- **Run.** One execution of the pipeline from init through report. Identified by a `run_id`. Everything for one run lives in `runs/<run_id>/`.
- **Scheduled event.** A pre-designed disruption fired into the feed mid-sim to shake the world. Designed at stage 3 and stored in `sim_config.scheduled_events`. Injected via `inject_world_event.py`.
- **Seed.** The input document for a run. Describes the scenario. Copied into `runs/<run_id>/seed.md` at init.
- **SKILL.md.** The orchestration document. Tells Claude Code how to run the pipeline. Not executed directly; read and followed.
- **Stage.** One of five phases: init (0), ontology (1), personas (2), sim_config (3), simulation loop (4), report (5).
- **Stance.** `strong_pro | pro | neutral | conflicted | anti | strong_anti`. A persona attribute. Used by `compute_follows.py` for the opposition-exposure wiring.
- **State.** `runs/<run_id>/state.json`. Run metadata (config, current_round, stages_complete). Updated as the run progresses.
- **Sub-orchestrator.** A spawn topology where the main orchestrator delegates a round's work to a child subagent, which then spawns the N grandchild agents. Acceptable (parallelism preserved at the leaves) but should be noted for the audit.
- **Subagent.** A child Claude instance spawned via the Agent tool. Has its own context window. Stateless between calls.
- **Swarm.** Informal term for the set of all agents in a run.
- **Topology (spawn topology).** The structural shape of how a round's N agent calls were spawned. `single_message_parallel` is the canonical value.
- **Visible feed.** See "Feed slice".
- **WORLD_EVENT.** A special event type used for scheduled events, initial events, and god's-eye-view injections. No `agent_id`. Always visible in every agent's feed regardless of follow graph.

---

## Part 11 — Exercises with answer sketches

These are harder than the checkpoints. Do them after reading the whole doc.

### Exercise A: Predict a change's impact

**Prompt:** If you changed `compute_follows.py` to make the homophily/opposition split 90/10 instead of 60/40, what would you expect to happen in the simulation? Predict both a qualitative change and a concrete metric you'd look at in `feed.jsonl` to verify.

**Answer sketch:** Higher homophily means agents follow more people who are similar to them in entity type. This produces stronger echo chambers — fewer opposition-stance posts will appear in any given agent's visible feed. Qualitatively, you'd expect the simulation to converge faster (fewer minds being changed) and the frame war to be less dynamic. Concretely: measure the `REPLY` count to posts from opposite-stance authors. Under 90/10, you'd expect this to drop significantly vs the 60/40 baseline. Also: the `stance` distribution of the top-5 engaged posts per round would skew harder toward the run's dominant stance.

### Exercise B: Debug a broken run

**Prompt:** You're reviewing a run and notice that `state.current_round = 5` but `feed.jsonl` has rows up to `round: 7`. Something is wrong. What does this tell you and how would you investigate?

**Answer sketch:** `state.current_round` is only advanced by `apply_actions.py` after a successful round. If the state says 5 but feed events exist for rounds 6 and 7, someone bypassed `apply_actions.py` — either they wrote to the feed directly, or `apply_actions.py` crashed partway through its state save after writing the feed, or someone re-ran a round without reverting state first. Investigate: check git log for any manual edits to feed.jsonl, check if there are round_06 and round_07 manifests and whether they validated, and look for any Python traceback in the shell history around the time of the last state update. The honest fix is probably to roll `state.json`'s `current_round` to 7 to match the feed, or roll the feed back to round 5 and re-run from there — depending on which version of the state you trust.

### Exercise C: Design a new report tool

**Prompt:** The report planner can currently request filtering hints like "rounds 1-3" or "influence=high". You want to add a hint like "agents whose stance shifted during the run" so a section can focus on the people who actually changed their minds. Where do you add the logic and how do you detect stance shifts given that the current code doesn't track stance over time?

**Answer sketch:** Add the parser to `section_evidence.py` (new regex to detect the hint). The harder part is that stance isn't tracked per-round — `agents.json` has a single `stance` field set at persona creation. To detect "stance shift" you have to *infer* it from the events: classify each agent's posts per round by their apparent stance using an LLM call, then see if any agents flipped. That's a whole new LLM-dependent subsystem — it should go in its own script like `analyze_stance_drift.py`, called during stage 5 before the sections. It would be a Haiku-per-post task (hundreds of calls) using `router.py` with a new task name like `stance_classification`.

This is a good exercise because it exposes a design limit: stance isn't first-class state, and the sim doesn't "remember" position changes. If you want it to, you have to track it somewhere — either in the feed (new field on each event) or as a separate analysis pass.

### Exercise D: Write the prompt

**Prompt:** Write a first-pass version of the prompt for `stance_classification` that an orchestrator could use. It should take a single post's content + the agent's persona block, and return a JSON object with the classified stance and a confidence.

**Answer sketch:**
```
You are classifying a single social media post by its *apparent stance* on the seed topic.

## The author's background
{{PERSONA_BLOCK}}

## The post
{{POST_CONTENT}}

## The seed topic (one line)
{{TOPIC_SUMMARY}}

## Task
Classify the *apparent stance of THIS specific post* on the topic. The author may have a baseline stance (above) but posts can deviate. You are labeling the post, not the author.

Return exactly this JSON:
```
{"stance": "<strong_pro | pro | neutral | conflicted | anti | strong_anti>", "confidence": "<low | medium | high>", "reasoning": "<one short sentence>"}
```

## Rules
- Ignore the author's stated baseline stance when classifying. Judge the post on its own.
- If the post is off-topic or too short to judge, return `"stance": "neutral", "confidence": "low"`.
- Do not hedge. Pick one label.
- Return only the JSON object. No prose, no fences.
```

That's a Haiku-shaped prompt — short, bounded, structured. It would be added to `prompts/stance_classification.md` and called from a new script.

---

## Closing

You now know everything the author (me, Claude) knows about swarmsim, including its lineage, its three core ideas, its architecture, its pipeline stages, its router, its Agent-tool runtime, its failure modes and fixes, and one full case study. You should be able to read any file in this repo and understand why it exists. You should be able to debug a broken run by reading its artifacts. You should be able to extend the system by modifying the right file.

The next thing to do is run_002 and compare it against run_001. If the Coastal First frame re-emerges, the sim is structurally robust. If it doesn't, the rubric's predictive power is weaker than it looks and we have more work to do.

If you (the student) have questions this doc didn't answer, the right place to look next is the actual code — start with `SKILL.md`, then `scripts/router.py`, then any specific script you're curious about. Every file in `scripts/` is under 300 lines and has a module docstring explaining what it does.

Good luck.
