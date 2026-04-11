# Cloud agent task: swarmsim run_003 — counterfactual replay (no screenshot)

**You are a fresh Claude Code instance.** You have cloned this repo. Read `AGENT_TASK.md` first (the general pipeline playbook), then this file (the thin wrapper specifying what run_003 is about).

## The point of this run

Run_002 finished with a falsifiable claim in section 8 of its report:

> **The outcome is robust to persona-layer variance; it is not robust to whether a legible artifact arrives before round 3. Remove the screenshot and Branch A collapses into Branch C. That is the single variable worth monitoring in any real-world analogue.**

Run_003 is the experiment that tests this claim. A local session has already prepared the checkpoint using `scripts/replay_with_variant.py`: it cloned run_002 to a new run_id `run_002_no_screenshot`, removed the r2 AUTO-REASSIGN scheduled event from `sim_config.json`, truncated rounds 2-8 feed/manifests/responses/llm_calls, rolled `state.current_round` back to 1, and pushed the checkpoint as a new branch.

**Your job is to resume from round 2 on that checkpoint and carry the pipeline through to the report.** The only difference from run_002 is that the r2 screenshot never fires. Everything else — personas, follow graph, round 1 actions, remaining scheduled events — is identical.

If the synthesis section of your run_003 report lands on **Branch A (amended YES)**, section 8's claim is **falsified** — the outcome was robust to the screenshot, not load-bearing on it. If you land on **Branch C (deferral / study extension)** or somewhere else entirely, the claim is **confirmed or refined**. Either answer is a real finding.

## Starting state (read this before touching anything)

1. `git checkout sim/run-002-no-screenshot` (or whatever branch your harness assigned — see below)
2. `git pull`
3. Inspect the checkpoint:
   ```bash
   cat runs/run_002_no_screenshot/variant.json
   cat runs/run_002_no_screenshot/state.json
   python scripts/sim_summary.py run_002_no_screenshot | head -40
   ```
   You should see: `current_round: 1`, 41 feed events (round 0 world event + 40 round 1 actions), scheduled_events at rounds 4 and 6 only (no round 2 entry), and `run_002_no_screenshot` as the run_id.
4. **DO NOT re-run stages 0, 1, 2, 3, or round 1.** They are complete and frozen. Starting from scratch would discard the r2-specific intervention.

## Critical fixes since run_002 (read the updated docs)

Run_002 surfaced three quality problems and the main branch has fixes:

1. **Haiku is disabled.** `scripts/router.py` now has `DISABLED_MODELS = {"haiku"}` and never returns haiku. Low/medium influence agents now get Sonnet by default; high-influence pivot rounds still get Opus. You will spend more tokens than run_002 did, but you should see near-zero refusals.

2. **Prompts are built by the canonical script, not hand-written.** Use `scripts/build_agent_prompt.py run_002_no_screenshot` at the start of every round. It writes `runs/run_002_no_screenshot/round_<NN>_prompts/agent_<i>.txt` using the full `prompts/agent_turn.md` template with all placeholders filled. **DO NOT hand-write compact prompts.** Run_002 proved that compact prompts dropped the "simulated social media world" framing and spiked refusal rates from 2% to 67%.

3. **Fallback rows are marked.** Parser-substituted DO_NOTHINGs now carry `fallback: true` in the feed. `section_evidence.py` excludes them by default, `sim_summary.py` reports a refusal_rate, and `round_manifest.py validate` warns when any round exceeds 15% fallbacks. You should see these warnings be rare or absent thanks to the Haiku disable.

Read `SKILL.md` stage 4 in full. It has been updated with the new round loop steps: 4c now starts with `build_agent_prompt.py`.

## Run parameters (bind these exactly)

| Parameter | Value |
|---|---|
| Run id | `run_002_no_screenshot` (**not `run_003`** — the run_id matches the variant dir) |
| Source run (read-only) | `run_002` (on branch `claude/execute-agent-task-002-QJqqE`) |
| Seed | `seeds/example.md` (unchanged from runs 001 and 002) |
| Agents | 40 (unchanged) |
| Rounds | 8 (unchanged; rounds 1 complete, round 2 is where you start) |
| Requirement | identical to run_001 and run_002 (already in state.json) |
| Commit message prefix | `sim/run-003:` |
| Branch | whatever the harness assigned you |

## Pipeline execution (start at round 2)

Follow `AGENT_TASK.md` stage 4 starting at round 2, with these specific notes:

### Round 2 (first round you run)
- **Do NOT inject a scheduled event for round 2.** The whole point of this run is that the r2 screenshot is absent. If you find yourself running `inject_world_event.py` for round 2, STOP — you're doing the variant wrong.
- Run `build_agent_prompt.py run_002_no_screenshot` to generate all 40 prompt files for round 2. The visible feed for each agent will include the round 0 initial post and any round 1 actions from accounts they follow, but will NOT include the screenshot. That's the intended state.
- Route, declare topology, spawn in parallel, persist responses, parse+apply, validate. Same as any other round.

### Rounds 3, 5, 7, 8 (no scheduled events)
- Straight pipeline loop.

### Round 4
- **DO inject** the scheduled event: Chamber of Commerce $14M study + Tenants Union press conference. It's still in `sim_config.json`.

### Round 6
- **DO inject** the scheduled event: small-business carve-out amendment. Still in `sim_config.json`.

### Round 8
- Pivot round — influencers get opus per the router. Final simulation round.

### Stage 5 — report
- **IMPORTANT:** The report's synthesis section (the final Opus section) should explicitly answer the counterfactual question: *"Does amended-YES survive without the r2 screenshot?"* Frame the section to answer whether section 8 of run_002's report was vindicated or falsified.
- Do NOT read run_002's report during your own report writing. Run your pipeline independently and let the synthesis land wherever it lands. The comparison happens after both runs are frozen, not during writing.
- Reference `variant.json` in section 8 so a reviewer can find the source run and the variant spec.

## What to watch and report in your final summary

1. **Refusal rate.** Expected to drop sharply from run_002's 28.6% overall / 67% in round 8, since haiku is disabled. Report the aggregate refusal rate from `python scripts/round_manifest.py summary run_002_no_screenshot`. If it's still high, something is wrong beyond the haiku disable.

2. **Which frame wins.** In run_001 the lending-discrimination frame dominated. In run_002 the healthcare-scheduling frame dominated (driven by the screenshot). In run_003, with the screenshot absent, which frame wins? Report the top 5 posts by engagement in rounds 2-4, the dominant hashtags, and whether any world event OR any agent post anchors the discourse.

3. **Does Diane Okafor (agent 1, conflicted-high-influence councilmember) still pivot?** In run_002 she pivoted within the same round the screenshot landed (`r2_a1_reply_1`). Without the screenshot, does she still commit, and on what? Or does she stay in "balanced approach" posture?

4. **Which branch emerges?** The four live branches from run_002 were: A (amended YES), B (clean YES), C (deferral/study extension), and there was no D named in run_002's section 8. Your synthesis should pick one. If none of A/B/C fits, name a new branch and defend it.

5. **Hypothesis scorecard.** Run_002's scorecard was: H1 PARTIAL, H2 FALSIFIED, H3 PARTIAL, H4 VOIDED, H5 UNREALIZED. Run the same audit on your run and compare.

6. **Model distribution and cost.** Report the llm_calls.jsonl totals. With haiku disabled you should see roughly 70-80% sonnet, 20-30% opus, 0% haiku.

## What NOT to do

- Do not modify `SKILL.md`, `prompts/`, `scripts/`, `seeds/`, `AGENT_TASK.md`, `AGENT_TASK_RUN_002.md`, `AGENT_TASK_RUN_003.md`.
- Do not modify `runs/run_002/` or any other completed run directory.
- Do not inject the r2 scheduled event under any circumstance. If a prompt or template seems to assume it exists, ignore it — check `sim_config.json` as the source of truth.
- Do not re-run rounds 0, 1, or any stage earlier than round 2.
- Do not merge to main.
- Do not open a PR.
- Do not compare your synthesis against run_002's during writing — frozen comparison happens post-hoc.

## When you are done

Push the branch and stop. Run the integrity commands and include them in the summary:

```bash
python scripts/round_manifest.py summary run_002_no_screenshot
wc -l runs/run_002_no_screenshot/llm_calls.jsonl \
      runs/run_002_no_screenshot/feed.jsonl \
      runs/run_002_no_screenshot/router_log.jsonl
python scripts/sim_summary.py run_002_no_screenshot | python -c "import sys, json; d=json.load(sys.stdin); print('events:', d['total_events'], '| rounds:', d['rounds_completed'], '| fallbacks:', d.get('fallback_events', 0), '| refusal_rate:', d.get('refusal_rate_overall', 0))"
```

Then print your six-watchpoint answers plus the opening paragraph of the synthesis section verbatim. The local session will pull your branch, diff against run_002, and decide whether section 8's claim was vindicated, falsified, or refined.
