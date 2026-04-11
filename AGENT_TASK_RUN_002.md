# Cloud agent task: swarmsim second real run (run_002)

**You are a fresh Claude Code instance.** You have cloned this repo. Read `AGENT_TASK.md` first — it contains the full pipeline playbook. This file (`AGENT_TASK_RUN_002.md`) is a thin layer on top that specifies what's different for run_002.

## The point of this run

This is a **retest with the same seed and requirement as run_001**, to answer two questions:

1. **Is the prediction stable across runs?** If the Coastal First / lending-discrimination frame re-emerges and dominates again, the simulation is producing a structural insight, not a lucky rollout. If a completely different frame wins and the vote outcome flips, the rubric's contribution is more narrative-randomness than predictive power.
2. **Do the new logging + manifest safeguards work in practice?** Run_001 conflated router decisions with LLM calls and left the round-8 spawn topology unverifiable. Run_002 must produce clean `llm_calls.jsonl` cost accounting and 8 validated round manifests.

## What's new since run_001 (read before starting)

Three fixes landed on `main`. You should read them before doing anything:

1. **`scripts/log_llm_call.py`** — new script. After every actual Agent tool spawn, you MUST append a row to `runs/run_002/llm_calls.jsonl` via this script. This is the cost-truth file. Do NOT count `router_log.jsonl` lines as LLM calls — those are free pure-Python decisions.

2. **`scripts/round_manifest.py`** — new script. Before spawning each round's 40 agent turns, call `round_manifest.py write run_002 --round <N> --topology single_message_parallel --subagents '[...]'`. After `apply_actions.py` lands, call `round_manifest.py validate run_002 --round <N>` — it must exit 0. If you're forced by context budget to use topology `sub_orchestrator`, that's allowed but must be declared and noted. **`in_context_emulated` is a hard failure mode** — if you find yourself about to use it, stop and surface the reason instead.

3. **`scripts/assemble_personas.py`** — already used in run_001 and worked. Keep using it.

SKILL.md and AGENT_TASK.md have been updated to wire these in. Read Stage 4 of AGENT_TASK.md carefully before entering the simulation loop.

## Run parameters (bind these exactly)

| Parameter | Value |
|---|---|
| Run id | `run_002` |
| Seed | `seeds/example.md` (**identical to run_001 — do not modify**) |
| Agents | **40** |
| Rounds | **8** |
| Requirement | **verbatim identical to run_001** (see below) |
| Commit message prefix | `sim/run-002:` |
| Branch | whatever the harness assigned you |

**Requirement string** (copy verbatim when you call `init_run.py` — identical to run_001):

> How will public discourse evolve on the Harbor Bay AI zoning ordinance between now and the council vote? What frames dominate, where do the undecided councilmembers land, and what amendments become politically inevitable? Surface the branches, not a single forecast.

## Things you must NOT change from run_001

To keep this a clean A/B test:
- Do not modify the seed.
- Do not modify the requirement.
- Do not modify `prompts/*.md` (even if you think one could be clearer).
- Do not modify `scripts/router.py` or the routing rubric.
- Do not modify any existing script.
- Do not change agent counts or round counts.

If you find yourself wanting to change any of the above, stop and leave it — that's a finding for the human reviewer, not a change to make in this run.

## Things you should watch for (and report in the final summary)

1. **Does the AnonymousInsider entity type appear in your ontology?** In run_001, the ontology included `AnonymousInsider`, and the narrative cascade was driven by `@hbcouncil_staffer7`, an anonymous leaker. If your ontology omits `AnonymousInsider`, flag it — it means Opus made a different world-design call this time.
2. **Does `@hbcouncil_staffer7` (or an equivalent anonymous insider persona) get generated at stage 2?** Report their agent_id if so.
3. **Do the scheduled world events land the same way?** The `sim_config.md` prompt produces 2-4 scheduled events; compare yours to run_001's (they're in `runs/run_001/sim_config.json` on the `claude/execute-agent-task-H44Jq` branch — but do NOT look at them during your run, only during the final report generation).
4. **Does the Coastal First leak frame re-emerge?** If yes, that's evidence the prediction is structurally robust. If no, note which frame won instead.
5. **Router distribution on `llm_calls.jsonl`**: expected roughly 75-80% haiku, 15-20% sonnet, 5-8% opus across ~340 actual calls. Large deviations are worth flagging.
6. **Round manifests**: all 8 must validate ok. Report the topology mix (ideally all `single_message_parallel`).

## What to do if something looks broken mid-run

- JSON parse failure on a stage output → retry once with `task=json_repair` (Haiku), then fall back to the human.
- A persona batch comes back wrong-size or duplicated → the `assemble_personas.py` script will detect and refuse; re-run that one batch.
- A round's `round_manifest.py validate` exits non-zero → do NOT continue to the next round. Commit what you have, push with commit message `sim/run-002: BLOCKED round <N> manifest mismatch`, and stop.
- Context pressure forces you to nest into a sub-orchestrator → allowed, but declare topology `sub_orchestrator` with a `--note` explaining why, and make sure the sub-orchestrator still spawns 40 real Agent tool calls (not in-context emulation).

## When you are done

Push the branch and stop. Do not merge, do not open a PR.

Run these integrity commands and include their output in your final summary:

```bash
python scripts/round_manifest.py summary run_002
wc -l runs/run_002/llm_calls.jsonl runs/run_002/router_log.jsonl runs/run_002/feed.jsonl
python scripts/sim_summary.py run_002 | python -c "import sys, json; d=json.load(sys.stdin); print('events:', d['total_events'], '| rounds:', d['rounds_completed'], '| agents:', d['agent_count'])"
```

Then print:
- Branch pushed: `<your-branch-name>`
- Commit count
- **Actual LLM call count** (from `wc -l llm_calls.jsonl`) — this must be the number you report as "LLM calls", NOT router_log.jsonl
- Model distribution from `llm_calls.jsonl`
- Round manifest summary (topology mix, any failures)
- Final report path
- Opening paragraph of section 7 (synthesis) verbatim
- **Answers to the six "things you should watch for" questions above**
- Any blockers or anomalies

The human will compare your run_002 artifacts against run_001's on the `claude/execute-agent-task-H44Jq` branch to assess prediction stability.
