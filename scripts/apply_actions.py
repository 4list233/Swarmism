"""
Apply a round's agent actions to the feed.

Reads a JSON payload on stdin of the form:
{
  "run_id": "...",
  "round": 3,
  "actions": [
    {"agent_id": 1, "action": "CREATE_POST", "content": "...", "hashtags": [...]},
    {"agent_id": 2, "action": "LIKE", "target_event_id": "r2_a7_post_1"},
    {"agent_id": 3, "action": "REPLY", "target_event_id": "r2_a7_post_1", "content": "..."},
    {"agent_id": 4, "action": "REPOST", "target_event_id": "r2_a7_post_1", "comment": "..."},
    {"agent_id": 5, "action": "FOLLOW", "target_agent_id": 7, "reason": "..."},
    {"agent_id": 6, "action": "DO_NOTHING", "reason": "..."}
  ]
}

Effects:
- Append one event row per action to feed.jsonl (even DO_NOTHING, for audit).
- For LIKE/REPOST/REPLY, increment the counters on the target event in-place
  (by rewriting feed.jsonl — fine for our scale).
- For FOLLOW, mutate agents.json to add the new edge.
- Increment state.current_round to match the round being applied.

Usage:
    cat payload.json | python scripts/apply_actions.py

Exits non-zero on validation errors with a JSON error report on stderr.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from state import (
    blank_event,
    die,
    iter_jsonl,
    load_json,
    paths_for,
    save_json,
)


VALID_ACTIONS = {
    "CREATE_POST",
    "REPLY",
    "REPOST",
    "LIKE",
    "FOLLOW",
    "DO_NOTHING",
}


def _build_event(round_num: int, seq: int, timestamp: str, action: dict[str, Any]) -> dict[str, Any]:
    aid = action["agent_id"]
    act = action["action"]
    e = blank_event()
    e["event_id"] = f"r{round_num}_a{aid}_{act.lower()}_{seq}"
    e["round"] = round_num
    e["agent_id"] = aid
    e["action"] = act
    e["timestamp"] = timestamp
    e["content"] = action.get("content", "") or ""
    e["target_event_id"] = action.get("target_event_id")
    e["target_agent_id"] = action.get("target_agent_id")
    e["hashtags"] = action.get("hashtags", []) or []
    e["comment"] = action.get("comment", "") or ""
    e["reason"] = action.get("reason", "") or ""
    # Preserve the parser's fallback marker. Real agent actions have
    # fallback=False; parser-substituted DO_NOTHINGs have fallback=True.
    e["fallback"] = bool(action.get("fallback", False))
    return e


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
    except json.JSONDecodeError as exc:
        die(f"stdin is not valid JSON: {exc}")

    run_id = payload.get("run_id")
    round_num = payload.get("round")
    actions = payload.get("actions")
    timestamp = payload.get("timestamp", "")
    if not run_id or not isinstance(round_num, int) or not isinstance(actions, list):
        die("payload must have run_id, round (int), actions (list)")

    p = paths_for(run_id)
    if not p.root.exists():
        die(f"run not found: {run_id}")

    state = load_json(p.state)
    if round_num != state["current_round"] + 1:
        die(
            f"round mismatch: payload round={round_num}, "
            f"state.current_round={state['current_round']} (expected {state['current_round'] + 1})"
        )

    agents_doc = load_json(p.agents)
    agents_by_id = {a["agent_id"]: a for a in agents_doc["agents"]}

    errors: list[str] = []

    # Validate actions first so we don't half-apply.
    for i, action in enumerate(actions):
        if not isinstance(action, dict):
            errors.append(f"action[{i}]: not an object")
            continue
        act = action.get("action")
        aid = action.get("agent_id")
        if act not in VALID_ACTIONS:
            errors.append(f"action[{i}]: invalid action '{act}'")
        if aid not in agents_by_id:
            errors.append(f"action[{i}]: unknown agent_id {aid}")
        if act in ("REPLY", "REPOST", "LIKE") and not action.get("target_event_id"):
            errors.append(f"action[{i}]: {act} missing target_event_id")
        if act == "FOLLOW" and action.get("target_agent_id") not in agents_by_id:
            errors.append(f"action[{i}]: FOLLOW target {action.get('target_agent_id')} unknown")
        if act == "CREATE_POST" and not action.get("content"):
            errors.append(f"action[{i}]: CREATE_POST requires content")

    if errors:
        print(json.dumps({"errors": errors}, indent=2), file=sys.stderr)
        sys.exit(3)

    # Load existing feed.
    all_events = list(iter_jsonl(p.feed))
    by_id = {e.get("event_id"): e for e in all_events if e.get("event_id")}

    new_events: list[dict[str, Any]] = []
    seq = 1
    for action in actions:
        e = _build_event(round_num, seq, timestamp, action)
        new_events.append(e)
        seq += 1

    # Apply counter updates to existing events.
    for action in actions:
        tid = action.get("target_event_id")
        if not tid:
            continue
        if tid not in by_id:
            # Silent: might reference an event that was pruned or a bad ref.
            # We already validated existence above only for REPLY/REPOST/LIKE.
            continue
        target = by_id[tid]
        if action["action"] == "LIKE":
            target["likes"] = int(target.get("likes", 0)) + 1
        elif action["action"] == "REPOST":
            target["reposts"] = int(target.get("reposts", 0)) + 1
        elif action["action"] == "REPLY":
            target["replies"] = int(target.get("replies", 0)) + 1

    # Apply FOLLOW edges.
    for action in actions:
        if action["action"] != "FOLLOW":
            continue
        follower = agents_by_id[action["agent_id"]]
        tgt = action["target_agent_id"]
        follows = follower.setdefault("follows", [])
        if tgt not in follows:
            follows.append(tgt)

    # Rewrite feed.jsonl with updated counters + append new events.
    combined = all_events + new_events
    with p.feed.open("w", encoding="utf-8") as fh:
        for e in combined:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")

    # Persist updated agents + state.
    save_json(p.agents, agents_doc)
    state["current_round"] = round_num
    save_json(p.state, state)

    # Report.
    action_counts: dict[str, int] = {}
    for e in new_events:
        action_counts[e["action"]] = action_counts.get(e["action"], 0) + 1

    print(
        json.dumps(
            {
                "run_id": run_id,
                "round": round_num,
                "new_events": len(new_events),
                "action_counts": action_counts,
                "total_feed_events": len(combined),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
