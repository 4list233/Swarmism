"""
Clone a completed run, apply a counterfactual variant, and prepare it for
replay from the affected round onward.

The point of this script: run_002's synthesis section 8 made a falsifiable
claim — *"Remove the screenshot and Branch A collapses into Branch C"*.
That's not a thought experiment; it's a testable assertion. This script
turns assertions like that into an experiment you can actually run:

1. Clone source run directory to a new run_id.
2. Apply the variant (delete a scheduled event, mute an agent, etc).
3. Truncate feed / manifests / responses / llm_calls / report for every
   round at or after the earliest affected round.
4. Roll state.current_round back to (earliest_affected_round - 1).
5. Write a variant.json recording what changed and why.
6. Print the new run_id and the round number to resume from.

The resumption itself is done by the orchestrator (SKILL.md / AGENT_TASK.md)
— this script only prepares the checkpoint. A cloud agent can then pick up
the variant run from round N and carry it through to the report, producing
a counterfactual parallel to the source run that can be compared side by
side.

Supported variants (MVP — extensible):

--delete-scheduled-event --round N
    Remove the scheduled_events[i] entry whose round == N from sim_config,
    AND delete any WORLD_EVENT rows in feed.jsonl for that round. The
    earliest-affected round is N, so everything from round N onward gets
    truncated and will be re-simulated.

--delete-event <event_id>
    Delete a specific event by event_id from feed.jsonl. If the event is
    a WORLD_EVENT, its round is the earliest-affected round. If it's an
    agent action, its round + 1 is the earliest affected (the round after
    the action happened, since other agents already saw it).

--mute-agent <agent_id>
    Set the target agent's activity_level to "lurker" in agents.json, so
    they mostly DO_NOTHING on replay. The earliest-affected round is
    state.current_round + 1 on the source — i.e. the variant replays from
    scratch of the loop, not from the start of the run. Use when you want
    to see how the sim would have gone if a specific persona had been
    passive.

Usage:

    # The motivating example: run_002 without the St. Mary's screenshot
    python scripts/replay_with_variant.py \\
        --source run_002 \\
        --target run_002_no_screenshot \\
        --delete-scheduled-event --round 2 \\
        --note "counterfactual: remove r2 AUTO-REASSIGN screenshot to test section 8 claim"

Output: prints a JSON object with the new run_id, earliest_affected_round,
and the path to variant.json.

Files written:
    runs/<target>/                      copied from source
    runs/<target>/variant.json          variant specification + source run_id
    runs/<target>/state.json            current_round rolled back
    runs/<target>/feed.jsonl            truncated
    runs/<target>/agents.json           may be mutated by variant
    runs/<target>/sim_config.json       may be mutated by variant
    runs/<target>/llm_calls.jsonl       truncated
    runs/<target>/router_log.jsonl      NOT truncated (router decisions are
                                        free and don't affect correctness)
    runs/<target>/report/               DELETED
    runs/<target>/round_NN_manifest.json    deleted for rounds >= affected
    runs/<target>/round_NN_responses/   deleted for rounds >= affected
    runs/<target>/round_NN_prompts/     deleted for rounds >= affected
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from state import die, iter_jsonl, load_json, paths_for, save_json, RUNS_DIR


def _copy_run(source_id: str, target_id: str) -> None:
    src = RUNS_DIR / source_id
    dst = RUNS_DIR / target_id
    if not src.exists():
        die(f"source run not found: {src}")
    if dst.exists():
        die(f"target run already exists: {dst} (refusing to overwrite)")
    shutil.copytree(src, dst)


def _truncate_feed(feed_path: Path, earliest_affected_round: int) -> int:
    """Keep only rows from rounds strictly before earliest_affected_round."""
    if not feed_path.exists():
        return 0
    kept: list[dict[str, Any]] = []
    removed = 0
    for row in iter_jsonl(feed_path):
        if int(row.get("round", 0)) < earliest_affected_round:
            kept.append(row)
        else:
            removed += 1
    with feed_path.open("w", encoding="utf-8") as fh:
        for row in kept:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return removed


def _truncate_llm_calls(llm_path: Path, earliest_affected_round: int) -> int:
    """Keep llm_call rows whose round is strictly < earliest OR have no round (stage calls)."""
    if not llm_path.exists():
        return 0
    kept: list[dict[str, Any]] = []
    removed = 0
    for row in iter_jsonl(llm_path):
        round_val = row.get("round")
        if round_val is None or int(round_val) < earliest_affected_round:
            kept.append(row)
        else:
            removed += 1
    with llm_path.open("w", encoding="utf-8") as fh:
        for row in kept:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return removed


def _delete_round_artifacts(run_root: Path, earliest_affected_round: int) -> dict[str, int]:
    """Delete manifest files, response dirs, and prompt dirs for affected rounds."""
    stats = {"manifests": 0, "response_dirs": 0, "prompt_dirs": 0}
    for f in run_root.glob("round_*_manifest.json"):
        r = _extract_round(f.stem)
        if r is not None and r >= earliest_affected_round:
            f.unlink()
            stats["manifests"] += 1
    for d in run_root.glob("round_*_responses"):
        r = _extract_round(d.name)
        if r is not None and r >= earliest_affected_round:
            shutil.rmtree(d)
            stats["response_dirs"] += 1
    for d in run_root.glob("round_*_prompts"):
        r = _extract_round(d.name)
        if r is not None and r >= earliest_affected_round:
            shutil.rmtree(d)
            stats["prompt_dirs"] += 1
    # Also wipe the report dir — any completed report is no longer valid.
    report = run_root / "report"
    if report.exists():
        shutil.rmtree(report)
    return stats


def _extract_round(name: str) -> int | None:
    # round_03_manifest, round_03_responses, round_03_prompts
    parts = name.split("_")
    if len(parts) < 2 or parts[0] != "round":
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None


def _rollback_state(state_path: Path, earliest_affected_round: int) -> None:
    state = load_json(state_path)
    state["current_round"] = earliest_affected_round - 1
    save_json(state_path, state)


def _write_variant_marker(
    target_root: Path,
    source_id: str,
    target_id: str,
    variant_spec: dict[str, Any],
    earliest_affected_round: int,
    truncation_stats: dict[str, int],
) -> None:
    marker = {
        "source_run_id": source_id,
        "target_run_id": target_id,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "variant": variant_spec,
        "earliest_affected_round": earliest_affected_round,
        "truncation": truncation_stats,
    }
    save_json(target_root / "variant.json", marker)


def apply_delete_scheduled_event(
    target_root: Path, round_num: int
) -> tuple[int, dict[str, Any]]:
    """Remove scheduled_events[round_num] and any world events in feed for that round."""
    sim_config_path = target_root / "sim_config.json"
    sim_config = load_json(sim_config_path)
    events = sim_config.get("scheduled_events", []) or []
    before_count = len(events)
    removed_events = [e for e in events if e.get("round") == round_num]
    sim_config["scheduled_events"] = [e for e in events if e.get("round") != round_num]
    after_count = len(sim_config["scheduled_events"])
    if before_count == after_count:
        die(f"no scheduled_event found in sim_config for round {round_num}")
    save_json(sim_config_path, sim_config)
    return round_num, {
        "variant_type": "delete_scheduled_event",
        "target_round": round_num,
        "removed_scheduled_events": removed_events,
    }


def apply_delete_event(
    target_root: Path, event_id: str
) -> tuple[int, dict[str, Any]]:
    """Delete one event by id from feed. Truncation happens in the main flow."""
    feed_path = target_root / "feed.jsonl"
    matched: dict[str, Any] | None = None
    kept: list[dict[str, Any]] = []
    for row in iter_jsonl(feed_path):
        if row.get("event_id") == event_id:
            matched = row
            continue
        kept.append(row)
    if matched is None:
        die(f"event_id not found in feed: {event_id}")
    # Rewrite feed without the deleted row.
    with feed_path.open("w", encoding="utf-8") as fh:
        for row in kept:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    earliest_round = int(matched.get("round", 0))
    # If it's a world event, the earliest affected round is its own round.
    # If it's an agent action, downstream is from round+1 (others already saw it).
    if matched.get("action") != "WORLD_EVENT":
        earliest_round = earliest_round + 1
    return earliest_round, {
        "variant_type": "delete_event",
        "deleted_event_id": event_id,
        "deleted_event_preview": {
            "round": matched.get("round"),
            "action": matched.get("action"),
            "content": (matched.get("content") or "")[:200],
        },
    }


def apply_mute_agent(
    target_root: Path, agent_id: int
) -> tuple[int, dict[str, Any]]:
    """Set an agent's activity_level to lurker. Affects all future rounds."""
    agents_path = target_root / "agents.json"
    doc = load_json(agents_path)
    matched = None
    for a in doc["agents"]:
        if a["agent_id"] == agent_id:
            matched = a
            break
    if matched is None:
        die(f"agent_id {agent_id} not in agents.json")
    old_level = matched.get("activity_level")
    matched["activity_level"] = "lurker"
    save_json(agents_path, doc)
    # The earliest affected round is whatever round we're about to run next
    # on the source. But since we're preparing a replay, we need the state
    # file to tell us. Read it fresh.
    state = load_json(target_root / "state.json")
    earliest = int(state.get("current_round", 0)) + 1
    return earliest, {
        "variant_type": "mute_agent",
        "agent_id": agent_id,
        "previous_activity_level": old_level,
        "new_activity_level": "lurker",
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Replay a run with a counterfactual variant.")
    parser.add_argument("--source", required=True, help="Source run_id to clone from.")
    parser.add_argument("--target", required=True, help="New run_id to create.")
    parser.add_argument("--note", default="", help="Free-text note describing the intent of this variant.")

    # Variant options (exactly one must be chosen).
    variant_group = parser.add_mutually_exclusive_group(required=True)
    variant_group.add_argument(
        "--delete-scheduled-event",
        action="store_true",
        help="Remove a scheduled world event (requires --round).",
    )
    variant_group.add_argument(
        "--delete-event",
        metavar="EVENT_ID",
        default=None,
        help="Delete a specific event_id from the feed.",
    )
    variant_group.add_argument(
        "--mute-agent",
        metavar="AGENT_ID",
        type=int,
        default=None,
        help="Set an agent's activity_level to lurker.",
    )
    parser.add_argument("--round", type=int, help="Round number for --delete-scheduled-event.")
    args = parser.parse_args(argv)

    if args.delete_scheduled_event and args.round is None:
        die("--delete-scheduled-event requires --round")

    _copy_run(args.source, args.target)
    target = paths_for(args.target)

    # Dispatch to the variant handler.
    if args.delete_scheduled_event:
        earliest_round, variant_spec = apply_delete_scheduled_event(target.root, args.round)
    elif args.delete_event:
        earliest_round, variant_spec = apply_delete_event(target.root, args.delete_event)
    elif args.mute_agent is not None:
        earliest_round, variant_spec = apply_mute_agent(target.root, args.mute_agent)
    else:
        die("no variant selected — this should be unreachable")

    variant_spec["note"] = args.note

    # Truncate: feed, llm_calls, and round artifacts from earliest_round onward.
    feed_removed = _truncate_feed(target.feed, earliest_round)
    llm_removed = _truncate_llm_calls(target.root / "llm_calls.jsonl", earliest_round)
    truncation = _delete_round_artifacts(target.root, earliest_round)
    truncation["feed_rows_removed"] = feed_removed
    truncation["llm_call_rows_removed"] = llm_removed

    # Roll state back.
    _rollback_state(target.state, earliest_round)

    _write_variant_marker(
        target.root, args.source, args.target, variant_spec, earliest_round, truncation
    )

    result = {
        "source_run_id": args.source,
        "target_run_id": args.target,
        "earliest_affected_round": earliest_round,
        "variant": variant_spec,
        "truncation": truncation,
        "next_action": (
            f"resume from round {earliest_round} on run_id={args.target}. "
            f"The orchestrator should treat this as a normal run from the "
            f"checkpoint state.current_round={earliest_round - 1} onward."
        ),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
