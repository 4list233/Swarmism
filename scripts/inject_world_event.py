"""
Inject a scheduled world event into the feed before a given round.

Used by SKILL.md at the start of any round where sim_config.scheduled_events
has a matching entry. Also used by the user for "god's-eye-view" mid-run
injections (the Mirofish variable injection feature).

Usage:
    python scripts/inject_world_event.py <run_id> --round 3 \\
        --headline "Breaking: ..." --injection "Full text of the event post"

Appends a WORLD_EVENT row to feed.jsonl with agent_id=None. Does NOT
increment state.current_round.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from state import append_jsonl, blank_event, die, paths_for


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--headline", required=True)
    parser.add_argument("--injection", required=True)
    parser.add_argument("--timestamp", default=None)
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    ts = args.timestamp or dt.datetime.now().isoformat(timespec="minutes")

    e = blank_event()
    e["event_id"] = f"r{args.round}_world_{int(dt.datetime.now().timestamp())}"
    e["round"] = args.round
    e["agent_id"] = None
    e["action"] = "WORLD_EVENT"
    e["content"] = f"[{args.headline}]\n\n{args.injection}"
    e["timestamp"] = ts

    append_jsonl(p.feed, [e])
    print(json.dumps({"event_id": e["event_id"], "round": args.round}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
