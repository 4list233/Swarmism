---
name: swarmsim
description: Run a multi-agent social simulation to predict how a scenario might unfold. Inspired by MiroFish/OASIS but uses Claude Code's Agent tool as the per-agent runtime, with dynamic Opus/Sonnet/Haiku routing via scripts/router.py. Use this when the user wants to simulate public discourse, stakeholder dynamics, or policy reactions around a seed document, and get a prediction report grounded in the simulated interactions.
---

# swarmsim

A multi-agent social simulation that takes a seed document + a prediction question and produces a report grounded in the simulated discourse of 10-50+ LLM-powered personas over multiple rounds.

**Design philosophy (inherited from MiroFish and OASIS, adapted for Claude Code):**
1. **Entities are speakers.** The seed document is reframed into a cast of actors who can post.
2. **Narrative is the memory.** The shared feed is the world state. No graph DB, no external memory service.
3. **Each stage is an LLM call with a strict JSON contract.** Prompts live in `prompts/`; Python handles deterministic state.
4. **Dynamic model routing.** `scripts/router.py` picks Opus/Sonnet/Haiku per task based on a rubric + signals. *Every* LLM call in this skill MUST go through the router — no hardcoded models in prompts or in this skill.
5. **The Agent tool is the runtime.** When this skill needs to run N per-agent turns, it spawns N Agent tool calls in parallel with the model chosen by the router. There is no API key, no subprocess, no OASIS dependency.

## Your job as the orchestrator

When a user invokes this skill, you are the orchestrator. Your responsibilities:
- Drive the pipeline stage by stage (ontology → personas → sim_config → rounds → report).
- Validate and persist each stage's output via the Python scripts in `scripts/`.
- For every LLM call, consult `scripts/router.py` with a task name and signals to get the model.
- Spawn per-agent turns in **parallel** using the Agent tool (one message with N tool calls) — never serially unless N ≤ 2.
- Log every router decision to `runs/<run_id>/router_log.jsonl`.
- Surface interim summaries to the user after each stage so they can steer or abort.
- Never skip validation. If a stage output fails to parse as JSON, re-run that stage with task `json_repair`.

## Arguments this skill accepts

The skill is invoked as a natural-language instruction. Parse the user's request for:
- **seed**: path to a seed file (defaults to `seeds/example.md` if the user says "demo" or "example")
- **requirement**: the user's prediction question (required — ask if missing)
- **agents**: target count (default 20, minimum 10, allow up to 50+; warn if >40 about cost)
- **rounds**: number of simulation rounds (default 8, min 4, max 15)
- **run_id**: optional override

If the user asks for "a dry run" or "smoke test", pass `--feed-size 8` and use fewer rounds (3-4). The router will also see `dry_run=True` signals on every call, clamping everything to Haiku.

## Directory layout

```
swarmsim/
├── SKILL.md             ← this file
├── prompts/             ← prompt templates, with {{PLACEHOLDER}} tokens
│   ├── ontology.md
│   ├── persona.md
│   ├── sim_config.md
│   ├── agent_turn.md
│   ├── report_planner.md
│   └── report_section.md
├── scripts/
│   ├── state.py                  ← shared helpers (import-only)
│   ├── router.py                 ← model router (CLI + library); haiku DISABLED
│   ├── init_run.py               ← create new run directory
│   ├── assemble_personas.py      ← merge persona batches into agents.json
│   ├── compute_follows.py        ← wire follow graph after personas exist
│   ├── visible_feed.py           ← compute per-agent feeds for a round
│   ├── build_agent_prompt.py     ← CANONICAL prompt builder for agent turns
│   ├── round_manifest.py         ← per-round spawn topology (write/validate/summary)
│   ├── parse_round_actions.py    ← parse raw response files → apply_actions payload
│   ├── log_llm_call.py           ← append-only LLM call logger (cost truth)
│   ├── apply_actions.py          ← stdin: batch of actions → feed.jsonl + agents.json
│   ├── inject_world_event.py     ← scheduled or user-injected world events
│   ├── replay_with_variant.py    ← clone + counterfactual variant + truncate
│   ├── sim_summary.py            ← stats for report planner (excludes fallbacks)
│   ├── section_evidence.py       ← filter feed → section evidence (excludes fallbacks)
│   └── render_report.py          ← assemble final report.md
├── seeds/
│   └── example.md            ← demo seed (Harbor Bay AI ordinance)
└── runs/
    └── <run_id>/             ← everything for one simulation run
        ├── state.json
        ├── seed.md
        ├── ontology.json
        ├── agents.json
        ├── persona_batch_*.json    ← raw stage-2 batches (recovery point)
        ├── sim_config.json
        ├── feed.jsonl              ← the world state; append-only
        ├── router_log.jsonl        ← every model-routing decision (FREE; pure Python)
        ├── llm_calls.jsonl         ← every actual Agent tool spawn (COST; truth source)
        ├── round_NN_manifest.json  ← declared spawn topology + post-hoc validation
        ├── round_NN_prompts/       ← canonical prompts from build_agent_prompt.py
        │   └── agent_*.txt
        ├── round_NN_responses/     ← raw agent response files (recovery point)
        │   └── agent_*.txt
        ├── variant.json            ← (variant runs only) replay_with_variant marker
        └── report/
            ├── outline.json
            ├── section_01.md ... section_NN.md
            └── report.md
```

### Important: router_log.jsonl is NOT a cost report

The router is a pure Python function. Every consultation appends a row to `router_log.jsonl` but does not cost a token. **Use `llm_calls.jsonl` for cost accounting.** This separation was added after run_001 — that run reported "654 LLM calls" by counting router decisions, but the real LLM call count was ~334. The two files measure different things and both belong on the branch.

## Pipeline (in order)

### Stage 0 — init
1. Parse user args (seed path, requirement, agents, rounds).
2. Run:
   ```
   python scripts/init_run.py --seed <seed> --requirement "<req>" --agents <N> --rounds <R>
   ```
3. Capture the printed `run_id`. All following steps reference it.
4. Tell the user the run_id and the agent count / round count you'll use.

### Stage 1 — ontology
1. Read `seeds/<file>` and the `requirement` from `runs/<run_id>/state.json`.
2. Ask the router: `python scripts/router.py ontology_generation '{"input_size_tokens":<rough estimate>}' --explain`. Append the decision to `router_log.jsonl`.
3. Load `prompts/ontology.md` and substitute `{{SEED_CONTENT}}` and `{{REQUIREMENT}}`.
4. Spawn **one** Agent tool call with:
   - `subagent_type: general-purpose`
   - `model: <router's choice>` (typically `opus`)
   - `prompt`: the filled template, plus an explicit note: "Return only the JSON object. No prose, no fences."
5. Parse the returned text as JSON. If parse fails, re-run with task `json_repair` (Haiku), passing the broken output + the schema in the prompt.
6. Save to `runs/<run_id>/ontology.json`.
7. Update `state.json`: append `"ontology"` to `stages_complete`.
8. Show the user the `entity_types` list + `world_summary` so they can sanity-check. If they want adjustments, rerun this stage.

### Stage 2 — personas
1. Decide batch size: N agents / ceil(N/10) batches of ~10 each. Batches of 10 keep the JSON array small enough for reliable generation.
2. For each batch, ask router: `router.py persona_generation '{"batch_size":10}'`. Default is `sonnet`.
3. Spawn **all batches in parallel** via a single message with multiple Agent tool calls. Each call:
   - Uses the filled `prompts/persona.md` template with `{{BATCH_SIZE}}`, `{{ID_OFFSET}}`, `{{WORLD_SUMMARY}}`, `{{KEY_TENSIONS}}`, `{{ENTITY_TYPES_JSON}}`, `{{REQUIREMENT}}`.
   - Asks for a JSON array.
4. **Write each batch's raw JSON array to disk the moment it returns**, before doing anything else with it. This is defensive: if the orchestrator times out during assembly, the work is not lost. Save as `runs/<run_id>/persona_batch_1.json`, `..._2.json`, etc.
5. Call the assembler script — it parses, validates, dedupes, renumbers if needed, and writes the canonical `agents.json`:
   ```
   python scripts/assemble_personas.py <run_id> --from-dir runs/<run_id>
   ```
   It prints a distribution summary (entity_type / stance / influence) to stderr. Do NOT assemble batches inline in the orchestrator context — the script exists specifically so this step cannot time out.
6. Wire the follow graph:
   ```
   python scripts/compute_follows.py <run_id>
   ```
   This populates `follows`, `follower_count`, `following_count` deterministically based on influence, stance-opposition, and homophily. No LLM call needed.
7. Update `state.json`: append `"personas"`.
8. Report to user: distribution of entity_types, stances, and influence tiers. Let them abort if the mix looks wrong.

### Stage 3 — sim_config
1. Summarize the agent population (counts by stance, counts by influence) — you can do this directly from `agents.json`, no script needed.
2. Router: `router.py sim_config_generation '{}'`. Default `sonnet`.
3. Fill `prompts/sim_config.md` with `{{WORLD_SUMMARY}}`, `{{KEY_TENSIONS}}`, `{{REQUIREMENT}}`, `{{SEED_CONTENT}}`, `{{AGENT_COUNT}}`, `{{STANCE_DISTRIBUTION}}`, `{{INFLUENCE_DISTRIBUTION}}`, `{{TOTAL_ROUNDS}}`.
4. Spawn one Agent call at the router's model. Parse JSON, save to `runs/<run_id>/sim_config.json`.
5. Inject the initial event into the feed **as round 0**:
   - Build a JSON action payload: `{"run_id":..., "round":1, "actions":[{"agent_id": <initial_event.poster_agent_id>, "action":"CREATE_POST", "content":"<initial_event.post_content>"}]}`
   - **Wait.** Actually, the initial event is special: it predates round 1. Inject it as a WORLD_EVENT to keep round counting clean:
     ```
     python scripts/inject_world_event.py <run_id> --round 0 \
         --headline "Initial event (poster: @<handle>)" \
         --injection "<initial_event.post_content>"
     ```
6. Update `state.json`: append `"sim_config"`.

### Stage 4 — simulation loop

For `round in 1..total_rounds`:

#### 4a. Scheduled world events
If `sim_config.scheduled_events` has an entry with `round == current_round + 1`, inject it first:
```
python scripts/inject_world_event.py <run_id> --round <N> \
    --headline "<headline>" --injection "<injection>"
```

#### 4b. Compute visible feeds
```
python scripts/visible_feed.py <run_id>
```
This prints JSON with per-agent feed slices and self-recent-actions. Capture it.

#### 4c. Spawn all agent turns in parallel

**Build all N agent prompts via the canonical script.** Do NOT hand-write compact prompts inline — run_002 surfaced that compact prompts dropping the "simulated social media world" framing spiked the refusal rate from 2% (round 2) to 67% (round 8). The fix is one canonical prompt filler:
```
python scripts/build_agent_prompt.py <run_id>
```
This writes `runs/<run_id>/round_<NN>_prompts/agent_<i>.txt` for every agent, using the full `prompts/agent_turn.md` template with every `{{PLACEHOLDER}}` substituted from that agent's record, its visible feed slice, the round / sim_time, and the most recent world event. The script fails loudly if any placeholder is left unfilled. **Read each prompt file via the Read tool before spawning** — never generate the prompt text inline in the orchestrator.

**Model selection per agent.** For each agent call, ask the router:
```
python scripts/router.py agent_turn '{"influence":"<a.influence>","round":<N>,"total_rounds":<R>}'
```
- Low/medium influence → sonnet (haiku is disabled — see router.py DISABLED_MODELS for context)
- High influence → sonnet (or opus on the first and last round)

**Declare the spawn topology BEFORE spawning.** Write the round manifest first:
```
python scripts/round_manifest.py write <run_id> --round <N> \
  --topology single_message_parallel \
  --subagents '[{"agent_id":1,"model":"haiku"}, {"agent_id":2,"model":"sonnet"}, ...]'
```
The `--subagents` JSON list must contain one entry per planned spawn, with the model the router chose for each. Topology values: `single_message_parallel` (canonical), `sub_orchestrator` (acceptable for context budget), `in_context_emulated` (degenerate fallback — use only as a last resort and the audit will flag it), `serial` (never; recorded only if it accidentally happens).

Group agents by chosen model and spawn them in **one orchestrator message** with N Agent tool calls. Do NOT serialize. Use `subagent_type: general-purpose` for all of them and set `model` per the router.

Each sub-prompt should end with: *"Return exactly one JSON object matching the action schema. No other text."*

#### 4d. Persist each response to disk immediately

**The moment each agent call returns, write its raw text to disk.** Do not parse in-context. Do not build the payload in-context. Do not hold 40 responses in the orchestrator's working memory — at scale, that causes the orchestrator to run out of context budget and stall between spawn and apply (this is exactly what happened to run_002 round 1).

For each agent `i` in 1..N, save the raw response text to:
```
runs/<run_id>/round_<NN>_responses/agent_<i>.txt
```

Use the Write tool. Do not transform the text. Do not extract the JSON yet. Just save the string as it came back from the Agent call. If 40 Write calls in a row hits rate limits, batch them in groups of 10 in parallel messages — but always save before proceeding.

#### 4e. Parse and apply from disk

Now shell out to the parser:
```
python scripts/parse_round_actions.py <run_id> --round <N> --log-llm-calls \
    | python scripts/apply_actions.py
```

`parse_round_actions.py` handles the in-context-heavy work in its own subprocess budget:
- Reads every `runs/<run_id>/round_<NN>_responses/agent_*.txt`
- Extracts the first JSON object from each (tolerates raw JSON, markdown-fenced JSON, and prose-wrapped JSON)
- Validates each action against the schema
- Falls back to `DO_NOTHING` with a specific reason string for any response that fails to parse or validate (so the round applies cleanly even if 2 of 40 were malformed)
- Cross-references `round_<NN>_manifest.json` to get per-agent model assignments
- With `--log-llm-calls`, appends 40 rows to `llm_calls.jsonl` (one per agent, using the manifest's model)
- Emits the apply_actions payload on stdout

The orchestrator's only job between spawn and apply is: save the 40 files, then run one shell pipeline. Everything else is delegated to the subprocess.

`apply_actions.py` then appends new events, updates counters, wires new follows, and bumps `state.current_round`.

**Validate the round manifest** after the apply step lands:
```
python scripts/round_manifest.py validate <run_id> --round <N>
```
This cross-checks the declared subagent count against the actual action count in `feed.jsonl`. Non-zero exit means the spawn shape did not match what was declared — surface this immediately.

#### 4e. Interim summary to user

After each round, print a 3-4 line status: round N/R complete, action type counts, top new post (by likes+reposts combined), any follow-graph changes.

Loop until `current_round == total_rounds`.

### Stage 5 — report

#### 5a. Summarize the sim
```
python scripts/sim_summary.py <run_id>
```
Capture the JSON output. This has everything the planner needs.

#### 5b. Plan the outline
Router: `router.py report_planning '{"input_size_tokens":<estimated from event count>}'`. Default `opus`. Fill `prompts/report_planner.md` with the sim_summary fields. Spawn one Agent call. Parse JSON, save to `runs/<run_id>/report/outline.json`.

Show the user the outline (titles + goals). Let them tweak before writing.

#### 5c. Write each section
For each section in the outline (loop, NOT parallel — sections should build on each other's tone):

1. Run `python scripts/section_evidence.py <run_id> --section '<json of the section>'`. This gives you a pre-filtered evidence bundle for that section.
2. Router: `router.py <section.suggested_model_tier or 'report_section_routine'> '{}'`. Honor the outline's `suggested_model_tier` hint if present.
3. Fill `prompts/report_section.md` with the evidence bundle + section metadata.
4. Spawn one Agent call, capture the returned markdown, save to `runs/<run_id>/report/section_<NN>.md` (where NN is zero-padded section_id).

For the final section (usually "executive summary / prediction"), ALWAYS use `report_section_synthesis` (opus), regardless of what the outline suggested. This is load-bearing.

#### 5d. Render the final report
```
python scripts/render_report.py <run_id>
```
Prints the path to `report.md`. Show the user the path and read back the first section (the synthesis) as a summary.

## Router log contract

Every time you call `router.py ... --explain`, append the parsed decision object to `runs/<run_id>/router_log.jsonl`:
```json
{"ts": "<ISO>", "stage": "agent_turn", "decision": {...}}
```
This is how we'll measure which model choices were worth it and iterate on the rubric.

Cheap way to append from the shell:
```
python scripts/router.py agent_turn '{"influence":"high"}' --explain \
  | python -c "import sys, json, datetime as dt, pathlib; \
p = pathlib.Path('runs/<run_id>/router_log.jsonl'); \
d = json.loads(sys.stdin.read()); \
p.parent.mkdir(parents=True, exist_ok=True); \
p.open('a').write(json.dumps({'ts':dt.datetime.now().isoformat(timespec='seconds'),'stage':'agent_turn','decision':d})+'\n')"
```

Or just do the append inline from within your orchestration loop — whichever is cleaner.

## Cost and safety notes

- **Cost scales as agents × rounds.** 20 agents × 8 rounds = 160 per-agent calls + ~30 other calls = ~190 LLM calls per run. Most go to Haiku. A 40-agent 12-round run hits ~510 calls.
- **Warn the user if `agents × rounds > 400`** before starting the simulation loop.
- **Per-agent calls can burst large.** 20 parallel Agent tool calls in a single message is expected. Claude Code handles this, but the user will see a lot of activity at once.
- **Do not let subagents see the full codebase.** The agent_turn prompt should be fully self-contained — persona, feed slice, rules, action schema. Each subagent is a stateless character actor. It does not need to know about this skill, the scripts, or the pipeline.
- **Never commit runs/.** Add to .gitignore if developing further.

## Error recovery

- **Bad JSON from any stage?** Re-run that specific call with `task=json_repair`. If it fails twice, abort the run and surface the broken output to the user.
- **Agent turn produces malformed action?** Substitute a `DO_NOTHING` with `reason="action malformed"` and log it. Do not crash the round.
- **Partial round complete then crash?** `state.current_round` only advances when `apply_actions.py` succeeds. Re-running the round from Stage 4a will be idempotent for world events (they get new event_ids) but NOT for agent actions — so back up feed.jsonl before reruns and diff.

## Extension points (for future versions of this skill)

- **Dual platform.** Add a `platform` field to events and duplicate the loop for twitter-style and reddit-style feeds, as MiroFish does.
- **Agent memory summarization.** Per-agent rolling summaries at 5-round intervals, stored in `runs/<run_id>/memory/<agent_id>.md`, injected into agent_turn prompts after round 5.
- **God's-eye injection mid-run.** `inject_world_event.py` already supports this. Expose it as a `--inject` flag on the skill.
- **Persona calibration.** Run a 1-round dry pass at the start and regenerate any persona whose first action is visibly out of character (detected by a Sonnet classifier call). Optional.
- **Live reports.** Render `report.md` after every round using the partial feed, so the user can watch the prediction sharpen.

## Quick reference: stage → task name → default model

| Stage | Router task name | Default | Upgrade signals |
|---|---|---|---|
| Ontology | `ontology_generation` | opus | — (opus is the top) |
| Personas (per batch) | `persona_generation` | sonnet | `input_size>60k` → opus |
| Sim config | `sim_config_generation` | sonnet | `stakes=high` → opus |
| Agent turn (normal) | `agent_turn` | ~~haiku~~ → **sonnet** | `influence=high` → sonnet; high-influence + pivot round → opus |
| Agent turn (influencer) | `agent_turn_influencer` | sonnet | pivot round → opus |
| Report planning | `report_planning` | opus | — |
| Report section (routine) | `report_section_routine` | sonnet | — |
| Report section (synthesis/exec) | `report_section_synthesis` | opus | — |
| Report section (descriptive) | `report_section_descriptive` | ~~haiku~~ → **sonnet** | — |
| JSON repair | `json_repair` | ~~haiku~~ → **sonnet** | — |

**Haiku is disabled** (`DISABLED_MODELS = {"haiku"}` in router.py). Every task that would have routed to Haiku now bumps up to Sonnet, with the disable recorded in the adjustment log. The rubric rows above still show the cost-ideal defaults so we remember what we would have used if Haiku weren't refusing roleplay. Re-enable by removing "haiku" from `DISABLED_MODELS` after verifying a future Haiku version handles the persona prompts reliably.

When in doubt, call `router.py <task> '{}' --explain` and log the decision. The router is the single source of truth.

## Counterfactual replay (scripts/replay_with_variant.py)

After a run finishes, you can clone it with one variable changed and re-simulate only the affected rounds. This turns the synthesis's falsifiable claims into actual experiments.

Example — run_002's section 8 claim "*remove the screenshot and Branch A collapses into Branch C*":
```
python scripts/replay_with_variant.py \
  --source run_002 \
  --target run_002_no_screenshot \
  --delete-scheduled-event --round 2 \
  --note "test section 8 claim: is amended-YES load-bearing on r2 screenshot?"
```
This copies `runs/run_002/` to `runs/run_002_no_screenshot/`, removes the r2 scheduled event from `sim_config.json`, truncates the feed and llm_calls.jsonl from round 2 onward, deletes round 2-8 manifests/responses/prompts/report, rolls `state.current_round` back to 1, and writes `variant.json` documenting the change. An orchestrator then resumes from round 2 on the new run_id, using the same pipeline playbook — only the variant differs.

Supported variants (MVP):
- `--delete-scheduled-event --round N`: remove a WORLD_EVENT that was scheduled to fire in round N
- `--delete-event <event_id>`: remove one specific event from the feed
- `--mute-agent <agent_id>`: set one agent's activity_level to "lurker" for the rest of the run

Two variant runs with identical seeds differing by one variable are the only honest way to test whether the prediction is structurally robust or noise.
