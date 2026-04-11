# Cloud agent task: swarmsim first real run (40 agents × 8 rounds)

**You are a fresh Claude Code instance.** You have just cloned this repository. You have no prior context beyond what is in the repo. Read this file top to bottom before acting.

## Your goal

Execute the `swarmsim` pipeline on the Harbor Bay seed and produce a prediction report. This is the **first real simulation run** — no prior sim data exists in the repo. Your output should land on a new branch. You must not touch `main`.

## The repo

This is `swarmsim`, a multi-agent social simulation skill inspired by MiroFish/OASIS but adapted for Claude Code's `Agent` tool as the per-agent runtime. It has dynamic Opus/Sonnet/Haiku routing baked in via `scripts/router.py`.

- **`SKILL.md`** is the orchestration source of truth. Read it completely before anything else. It contains the pipeline, the stage-by-stage playbook, and the model routing rubric.
- **`prompts/`** holds prompt templates with `{{PLACEHOLDER}}` tokens. Fill them in at call time.
- **`scripts/`** holds stdlib-only Python helpers. The scaffold is already smoke-tested; you should not need to modify any script.
- **`seeds/example.md`** is the Harbor Bay AI zoning ordinance seed you'll use.
- **`runs/.gitkeep`** is the only tracked file under `runs/` in the base `.gitignore`. You will need to force-add your run's artifacts so they land on your branch (see "committing your work" below).

If you find yourself wanting to modify anything under `SKILL.md`, `prompts/`, `scripts/`, or `seeds/`, stop. That's out of scope for this task.

## Run parameters (bind these exactly)

| Parameter | Value |
|---|---|
| Run id | `run_001` |
| Seed | `seeds/example.md` |
| Agents | **40** |
| Rounds | **8** |
| Commit message prefix | `sim/run-001:` |
| Branch | whatever your harness assigns — see below |
| Requirement | *see below* |

**Requirement string** (copy verbatim when you call `init_run.py`):

> How will public discourse evolve on the Harbor Bay AI zoning ordinance between now and the council vote? What frames dominate, where do the undecided councilmembers land, and what amendments become politically inevitable? Surface the branches, not a single forecast.

## Branch setup (do this first, before any pipeline work)

**Use whatever branch your harness assigned you.** If your harness pre-checked out a branch (e.g. `claude/execute-agent-task-XXXX`), stay on it. Do not try to rename or recreate it. If you are running with no harness constraint, create `sim/run-001` yourself.

The point of the branch is isolation from `main` — the exact name does not matter for the audit, because every commit message starts with the prefix `sim/run-001:` regardless of branch name.

You will make multiple commits on this branch as the pipeline progresses. Do not merge to `main`. Do not open a PR automatically. When you're done, just push the branch.

## Pipeline execution

Follow `SKILL.md` stage-by-stage. The short version:

### Stage 0 — init
```bash
python scripts/init_run.py \
  --seed seeds/example.md \
  --requirement "<the requirement string above, verbatim>" \
  --agents 40 --rounds 8 --run-id run_001
```
Commit: `sim/run-001: stage 0 - initialize run`

### Stage 1 — ontology
- Consult router: `python scripts/router.py ontology_generation '{}' --explain`. Log the decision.
- Fill `prompts/ontology.md` (substitute `{{SEED_CONTENT}}` from `runs/run_001/seed.md` and `{{REQUIREMENT}}` from `runs/run_001/state.json`).
- Spawn **one** Agent tool call:
  - `subagent_type: general-purpose`
  - `model: <router's choice, typically "opus">`
  - `prompt`: the filled template + "Return only the JSON object. No prose, no fences."
- Parse JSON. On parse failure, re-run once with `task=json_repair`. Save to `runs/run_001/ontology.json`.
- Commit: `sim/run-001: stage 1 - ontology (<entity-type-count> types)`

### Stage 2 — personas
- 4 batches of 10 agents each. For each batch, consult router: `router.py persona_generation '{}'`.
- **Spawn all 4 batches in a single message with 4 parallel Agent tool calls.** Model: whatever the router said (default sonnet).
- Each call uses `prompts/persona.md` filled with the right `BATCH_SIZE=10`, `ID_OFFSET=<1|11|21|31>`, world summary, key tensions, entity types JSON, and the requirement.
- **Critical:** the moment each batch call returns, write its raw JSON array to disk **before anything else** — do not try to assemble in-context. Use these paths exactly: `runs/run_001/persona_batch_1.json`, `persona_batch_2.json`, `persona_batch_3.json`, `persona_batch_4.json`. This is the single most likely step to hit a context/timeout failure, so persist first, assemble second.
- Call the assembler script. It validates, dedupes, renumbers if necessary, and writes `agents.json`:
  ```bash
  python scripts/assemble_personas.py run_001 --from-dir runs/run_001
  ```
  It prints type/stance/influence distribution to stderr. Read that summary — if influence is skewed (e.g. all `high` or no `low`), something is wrong upstream.
- Run `python scripts/compute_follows.py run_001` to wire the follow graph.
- Commit: `sim/run-001: stage 2 - personas (40 agents wired)`
  - Force-add the batch files too: `git add -f runs/run_001/persona_batch_*.json runs/run_001/agents.json`
  - Keeping the raw batches in history gives a recovery point if agents.json is later corrupted.

### Stage 3 — sim config
- Consult router: `router.py sim_config_generation '{}'`.
- Summarize agent population (counts by stance and influence — do this directly from agents.json).
- Fill `prompts/sim_config.md`. Spawn one Agent call at the router's model.
- Parse JSON, save to `runs/run_001/sim_config.json`.
- Inject the initial event as round 0 using `inject_world_event.py`:
  ```bash
  python scripts/inject_world_event.py run_001 --round 0 \
    --headline "Initial post by @<poster_handle>" \
    --injection "<initial_event.post_content>"
  ```
- Commit: `sim/run-001: stage 3 - sim config + initial event`

### Stage 4 — simulation loop (rounds 1 through 8)

For each round 1..8:

1. **Scheduled events.** If `sim_config.scheduled_events` has an entry with matching round, inject it via `inject_world_event.py` first.
2. **Build per-agent prompts via the canonical script** (which internally runs visible_feed):
   ```bash
   python scripts/build_agent_prompt.py run_001
   ```
   Writes 40 prompt files to `runs/run_001/round_<NN>_prompts/agent_<i>.txt`. **Do NOT hand-write compact prompts** — run_002 surfaced that compact prompts dropping the "simulated social media world" framing spiked the refusal rate from 2% at round 2 to 67% at round 8. The canonical builder guarantees the full template with all placeholders filled.
3. **Read each prompt file via the Read tool** right before spawning. Do not re-synthesize the prompt text in the orchestrator — the file is the source of truth.
4. **Route per agent.** For each agent call, consult:
   ```
   python scripts/router.py agent_turn '{"influence":"<level>","round":<N>,"total_rounds":8}'
   ```
   Append the full decision (`--explain`) to `runs/run_001/router_log.jsonl`. Note: **haiku is disabled**, so the router will never return it — low/medium influence agents get Sonnet, high-influence pivot rounds get Opus.
5. **Declare the spawn topology BEFORE spawning** — write the round manifest:
   ```bash
   python scripts/round_manifest.py write run_001 --round <N> \
     --topology single_message_parallel \
     --subagents '[{"agent_id":1,"model":"<model>"}, {"agent_id":2,"model":"<model>"}, ...40 entries...]'
   ```
   Topology MUST be `single_message_parallel` for this run unless your harness physically prevents it. If you have to nest into a sub-orchestrator for context budget reasons, use topology `sub_orchestrator` and add a `--note` explaining why. **Never use `in_context_emulated` without an explicit reason in the note** — that's the failure mode we are specifically trying to detect.
6. **Spawn all 40 agent turns IN PARALLEL in a single orchestrator message.** One message, 40 tool calls, each with `subagent_type: general-purpose` and the model the router chose. The prompt for each is the filled template plus the explicit instruction "Return exactly one JSON object matching the action schema. No other text."
7. **The moment each response comes back, SAVE IT TO DISK AS A FILE before doing anything else.** Use the Write tool. For each agent `i` in 1..40, save the raw response text (exactly as it came back from the Agent call, no parsing) to:
   ```
   runs/run_001/round_<NN>_responses/agent_<i>.txt
   ```
   This is non-negotiable. Run_002 round 1 stalled here because the orchestrator tried to parse 40 responses in-context after the spawn and ran out of context budget. **Save first, parse later.** If 40 Write calls in one message hits a rate limit, batch them in groups of 10 across parallel messages — but always save all 40 before proceeding to parse.
8. **Parse and apply from disk** via the parser script, which does all the in-context-heavy work in its own subprocess:
   ```bash
   python scripts/parse_round_actions.py run_001 --round <N> --log-llm-calls \
     | python scripts/apply_actions.py
   ```
   The `--log-llm-calls` flag appends one row per agent to `llm_calls.jsonl` (cost-truth file), using the round manifest for per-agent model assignments. The parser handles raw JSON, markdown-fenced JSON, and prose-wrapped JSON, and substitutes `DO_NOTHING` with a specific reason for any response that fails to parse or validate, so the round applies cleanly even if 1-2 of 40 were malformed.
9. **Validate the round manifest** against the applied feed:
    ```bash
    python scripts/round_manifest.py validate run_001 --round <N>
    ```
    Must exit 0. Non-zero exit means the manifest claimed a different number of subagents than actually produced actions — investigate immediately.
10. **Print a status line:** `round N/8 complete: <action counts>, top new post: <event_id> (<engagement>)`.
11. **Commit:** `sim/run-001: round N/8 complete (<action counts>)`. Force-add all the new artifacts:
    ```bash
    git add -f runs/run_001/round_<NN>_prompts/ \
               runs/run_001/round_<NN>_responses/ \
               runs/run_001/round_<NN>_manifest.json \
               runs/run_001/llm_calls.jsonl \
               runs/run_001/feed.jsonl \
               runs/run_001/agents.json \
               runs/run_001/state.json \
               runs/run_001/router_log.jsonl
    ```
    Keeping the raw prompt AND response files in history gives you a recovery point if the apply step is ever questioned, and lets you re-run variants via `replay_with_variant.py` later.

Do not skip the per-round commits. If anything goes sideways, the commit history is the audit trail.

### Stage 5 — report

1. Run `python scripts/sim_summary.py run_001` to get the stats bundle.
2. Consult router: `router.py report_planning '{}'` — should be Opus. Fill `prompts/report_planner.md` with the sim_summary fields. Spawn one Opus Agent call. Parse JSON, save to `runs/run_001/report/outline.json`.
3. For each section in the outline (**loop, NOT parallel** — sections should share tone):
   - Run `python scripts/section_evidence.py run_001 --section '<section JSON>'` to get the filtered evidence bundle.
   - Consult router with the section's `suggested_model_tier` (or `report_section_routine` if missing). Override to `report_section_synthesis` (Opus) for the **final** section regardless of what the outline says.
   - Fill `prompts/report_section.md` with the evidence bundle and section metadata. Spawn one Agent call.
   - Capture the returned markdown. Save to `runs/run_001/report/section_<NN>.md` (zero-padded).
   - Commit: `sim/run-001: report section <NN>/<total>`
4. Run `python scripts/render_report.py run_001` to assemble the final `report.md`.
5. Commit: `sim/run-001: final report`

## Committing your work

The base `.gitignore` excludes everything under `runs/` except `runs/.gitkeep`. **You must force-add your run directory** so it lands on your branch:

```bash
git add -f runs/run_001/
git add runs/run_001/.gitkeep  # if you created one
git commit -m "sim/run-001: <stage>"
```

Do not modify `.gitignore` — force-add instead. This keeps `main` clean while letting the branch carry the full artifact set.

## When you are done

Push your branch and stop:

```bash
git push -u origin <your-branch-name>
```

Run the manifest summary as a final integrity check:
```bash
python scripts/round_manifest.py summary run_001
```
This should show 8 manifests, all `topology=single_message_parallel` (or `sub_orchestrator` if you nested), all `validated=ok`. A non-zero exit code here is a hard failure — surface it in your final summary.

Print a final summary to stdout:
- Branch pushed: `<your-branch-name>`
- Commit count: N
- Final report path: `runs/run_001/report/report.md`
- Opening paragraph of the final (synthesis) report section, verbatim
- **Actual LLM call count from `wc -l runs/run_001/llm_calls.jsonl`** (NOT from router_log.jsonl — that file counts router decisions, which are pure-Python and free)
- Model distribution from `llm_calls.jsonl`: X haiku, Y sonnet, Z opus
- Spawn topology summary: which rounds used which topology, any validation failures
- Any rounds that had to fall back to `sub_orchestrator` or `in_context_emulated`, with the notes you wrote at manifest-write time

Do **not** open a pull request. Do **not** merge to `main`. The human will review the branch manually and decide next steps.

## Cost and behavior expectations

- Expect roughly 340 actual LLM calls (the cost-relevant count, from `llm_calls.jsonl`). Breakdown:
  - 1 ontology (opus)
  - 4 persona batches (sonnet each)
  - 1 sim config (sonnet)
  - 320 agent turns across 8 rounds × 40 agents (mostly haiku, ~15% sonnet for influencers, ~5% opus for influencers on pivot rounds 1 and 8)
  - 1 report planner (opus)
  - 5-8 report sections (mix, final one is opus)
- The router will be consulted ~640+ times — that's expected and free (router_log.jsonl). Do not confuse router decisions with LLM calls.
- Parallelism is non-negotiable. 40 simultaneous Agent tool calls per round is the expected shape. If your orchestrator tries to serialize these, the run will take hours instead of minutes.
- Warn but do not abort if a single call fails. Substitute `DO_NOTHING` with reason `"action malformed"` or `"call failed"`, log the failed call to `llm_calls.jsonl` with `--failed`, and move on.

## Out of scope for this run (do NOT do these)

- Do not modify `SKILL.md`, `prompts/`, `scripts/`, or `seeds/`.
- Do not change the Haiku/Sonnet/Opus rubric in `router.py`.
- Do not add new dependencies. The scripts are stdlib-only by design.
- Do not tune agent counts or rounds. 40 and 8, exactly.
- Do not delete `runs/smoke_test/` if it's on disk locally; it's already gitignored and irrelevant to your branch.
- Do not merge or rebase against `main` mid-run.
- Do not open a pull request.

## If you get stuck

- JSON parse failures: retry once with task `json_repair` (haiku).
- A script errors out: read the error, check `state.json` for the last stage completed, re-run from that stage's beginning. The commit history tells you where you were.
- A round's actions don't validate: the `apply_actions.py` error report on stderr tells you which action[i] failed. Fix it (or substitute DO_NOTHING) and re-run just that round's apply step.
- You genuinely cannot proceed: commit whatever state you have, push the branch with the last commit message starting `sim/run-001: BLOCKED -`, and exit. A human will pick it up from the branch.
