"""
Summarize a completed simulation into the inputs needed by the report planner.

Used between the sim loop and stage 5. Computes:
- event_count, per-round action counts
- top 5 most-reposted events
- top 5 most-liked events
- top 5 most-replied events
- stance distribution at start
- influence distribution
- scheduled events that fired (from sim_config + feed)

Usage:
    python scripts/sim_summary.py <run_id>

Output: JSON on stdout, ready to be templated into prompts/report_planner.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from state import die, iter_jsonl, load_json, paths_for


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    state = load_json(p.state)
    agents_doc = load_json(p.agents)
    sim_config = load_json(p.sim_config)
    raw_events = list(iter_jsonl(p.feed))

    # Split events by whether they're real agent choices or parser fallbacks.
    # Real report stats come from the real pool; the fallback count gets
    # reported separately as a data-quality signal.
    fallback_events = [e for e in raw_events if e.get("fallback", False)]
    events = [e for e in raw_events if not e.get("fallback", False)]

    agents_by_id = {a["agent_id"]: a for a in agents_doc["agents"]}

    content_events = [e for e in events if e.get("action") in ("CREATE_POST", "REPLY", "REPOST")]

    action_counts_per_round: dict[int, Counter] = {}
    for e in events:
        r = int(e.get("round", 0))
        action_counts_per_round.setdefault(r, Counter())[e.get("action", "?")] += 1

    fallback_counts_per_round: dict[int, int] = {}
    for e in fallback_events:
        r = int(e.get("round", 0))
        fallback_counts_per_round[r] = fallback_counts_per_round.get(r, 0) + 1

    def top_by(key: str) -> list[dict]:
        sortable = [e for e in content_events if int(e.get(key, 0)) > 0]
        sortable.sort(key=lambda e: int(e.get(key, 0)), reverse=True)
        picks = sortable[: args.top]
        out = []
        for e in picks:
            author = agents_by_id.get(e.get("agent_id"), {})
            out.append(
                {
                    "event_id": e.get("event_id"),
                    "round": e.get("round"),
                    "author": f"@{author.get('handle', '?')} ({author.get('entity_type', '?')})",
                    "stance": author.get("stance"),
                    "influence": author.get("influence"),
                    "content": (e.get("content") or "")[:280],
                    "likes": e.get("likes", 0),
                    "reposts": e.get("reposts", 0),
                    "replies": e.get("replies", 0),
                }
            )
        return out

    start_stance_counter = Counter(a.get("stance", "neutral") for a in agents_doc["agents"])
    influence_counter = Counter(a.get("influence", "low") for a in agents_doc["agents"])

    scheduled = sim_config.get("scheduled_events", [])
    fired = [
        {**sched, "present_in_feed": any(
            e.get("action") == "WORLD_EVENT" and e.get("round") == sched.get("round")
            for e in events
        )}
        for sched in scheduled
    ]

    # Data-quality signal: how many per-round actions were parser fallbacks
    # rather than real agent responses. High values here mean the late
    # rounds are contaminated and the report synthesis should weigh
    # early-round evidence more heavily.
    total_agent_turn_rows = sum(
        1 for e in raw_events if e.get("agent_id") is not None and e.get("round", 0) > 0
    )
    total_fallbacks = len(fallback_events)
    refusal_rate = (
        total_fallbacks / total_agent_turn_rows if total_agent_turn_rows > 0 else 0.0
    )

    summary = {
        "run_id": args.run_id,
        "agent_count": len(agents_doc["agents"]),
        "rounds_completed": state.get("current_round", 0),
        "total_events": len(events),                    # real events only
        "content_events": len(content_events),
        "fallback_events": total_fallbacks,
        "refusal_rate_overall": round(refusal_rate, 3),
        "fallbacks_per_round": {str(r): n for r, n in sorted(fallback_counts_per_round.items())},
        "events_per_round": {str(r): dict(c) for r, c in sorted(action_counts_per_round.items())},
        "start_stances": dict(start_stance_counter),
        "influence_distribution": dict(influence_counter),
        "top_reposts": top_by("reposts"),
        "top_likes": top_by("likes"),
        "top_replies": top_by("replies"),
        "scheduled_events": fired,
        "narrative_hypotheses": sim_config.get("narrative_hypotheses", []),
        "world_summary": load_json(p.ontology).get("world_summary", ""),
        "key_tensions": load_json(p.ontology).get("key_tensions", []),
        "requirement": state.get("requirement", ""),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
