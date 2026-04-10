"""
Compute the visible feed slice for every agent at the start of a round.

The "feed" is the shared append-only event log. Each agent sees only a subset:
- All WORLD_EVENT posts (system injections) from any round.
- Posts (CREATE_POST, REPOST with comment) from agents they follow, most recent first.
- The top trending post globally (by reposts+likes) from the last round, if any,
  regardless of follows — this is how new voices break into someone's feed.

Crucially, agents NEVER see their own posts in their feed (they already know).
We cap the feed at `feed_size_per_agent`.

Usage:
    python scripts/visible_feed.py <run_id>

Output: JSON on stdout, schema:
{
  "round": 3,
  "sim_time": "2026-04-09T14:00:00",
  "feeds": {
    "<agent_id>": {
      "events": [ ... event rows newest first ... ],
      "self_recent_actions": [ ... last up to 3 actions by this agent ... ]
    }
  }
}

This script is pure (reads state, prints JSON, no writes).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from typing import Any

from state import die, iter_jsonl, load_json, paths_for


def _sim_time(start_hour: int, hours_per_round: int, round_num: int) -> str:
    """Cheap simulated clock. Starts at an arbitrary epoch date for formatting."""
    base = dt.datetime(2026, 1, 1, start_hour, 0, 0)
    return (base + dt.timedelta(hours=hours_per_round * (round_num - 1))).isoformat(timespec="minutes")


def _score_trending(event: dict[str, Any]) -> int:
    return int(event.get("reposts", 0)) * 3 + int(event.get("likes", 0))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Compute per-agent visible feeds.")
    parser.add_argument("run_id", help="Run id from init_run.py")
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    state = load_json(p.state)
    agents_doc = load_json(p.agents)
    sim_config = load_json(p.sim_config)

    feed_size = state["config"]["feed_size_per_agent"]
    round_num = state["current_round"] + 1  # the round we're preparing FOR
    hours_per_round = sim_config["time"]["hours_per_round"]
    start_hour = sim_config["time"]["start_hour"]
    sim_time = _sim_time(start_hour, hours_per_round, round_num)

    agents = agents_doc["agents"]
    follows_map = {a["agent_id"]: set(a.get("follows", [])) for a in agents}

    all_events = list(iter_jsonl(p.feed))

    # Indexes
    by_id: dict[str, dict[str, Any]] = {e["event_id"]: e for e in all_events if e.get("event_id")}
    posts_by_author: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for e in all_events:
        aid = e.get("agent_id")
        if aid is None:
            continue
        posts_by_author[aid].append(e)

    # World events are always visible.
    world_events = [e for e in all_events if e.get("action") == "WORLD_EVENT"]

    # Posts visible as "content" (creates, reposts with comments). Likes/follows
    # don't show up in feeds — they're social signals, not content.
    content_events = [
        e
        for e in all_events
        if e.get("action") in ("CREATE_POST", "REPOST", "REPLY")
    ]

    # Trending from the most recent completed round (if any)
    last_round = state["current_round"]
    last_round_content = [e for e in content_events if e.get("round") == last_round]
    last_round_content.sort(key=_score_trending, reverse=True)
    top_trending = last_round_content[:3]

    feeds: dict[str, dict[str, Any]] = {}
    for agent in agents:
        aid = agent["agent_id"]
        following = follows_map.get(aid, set())

        # Followed content, newest first.
        followed = [
            e
            for e in content_events
            if e.get("agent_id") in following and e.get("agent_id") != aid
        ]
        followed.sort(key=lambda e: (e.get("round", 0), e.get("event_id", "")), reverse=True)

        # Merge: world events first, then trending, then followed content.
        # Deduplicate by event_id while preserving order.
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        for bucket in (world_events, top_trending, followed):
            for e in bucket:
                eid = e.get("event_id")
                if not eid or eid in seen:
                    continue
                if e.get("agent_id") == aid:
                    continue  # never show agent their own posts
                seen.add(eid)
                merged.append(e)
                if len(merged) >= feed_size:
                    break
            if len(merged) >= feed_size:
                break

        self_recent = sorted(
            posts_by_author.get(aid, []),
            key=lambda e: (e.get("round", 0), e.get("event_id", "")),
            reverse=True,
        )[:3]

        feeds[str(aid)] = {
            "events": merged,
            "self_recent_actions": self_recent,
        }

    print(
        json.dumps(
            {
                "run_id": args.run_id,
                "round": round_num,
                "sim_time": sim_time,
                "feeds": feeds,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
