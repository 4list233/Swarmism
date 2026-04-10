"""
Wire up the follow graph after personas are generated.

Personas are generated in batches and each batch emits `follows: []` (the
model hasn't seen the other batches yet). This script builds a plausible
follow graph deterministically, post-hoc:

- Every agent follows 2-6 others by default.
- Agents preferentially follow agents of opposing stance (for conflict exposure)
  AND same entity_type (for homophily). Mix is ~60% homophily, 40% opposition.
- High-influence agents get more incoming follows (power law-ish).
- Each agent's own agent_id is excluded.

Also assigns follower_count / following_count fields derived from the graph.

Usage:
    python scripts/compute_follows.py <run_id>

Writes: agents.json (in place), with follows and counts populated.
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from typing import Any

from state import die, load_json, paths_for, save_json


INFLUENCE_WEIGHT = {"low": 1, "medium": 3, "high": 8}
STANCE_OPPOSITE = {
    "strong_pro": "strong_anti",
    "pro": "anti",
    "neutral": "conflicted",
    "anti": "pro",
    "strong_anti": "strong_pro",
    "conflicted": "neutral",
}


def _pick_weighted(candidates: list[dict[str, Any]], k: int, rng: random.Random) -> list[int]:
    """Weighted sample without replacement, by influence."""
    pool = list(candidates)
    chosen: list[int] = []
    for _ in range(min(k, len(pool))):
        weights = [INFLUENCE_WEIGHT.get(a.get("influence", "low"), 1) for a in pool]
        total = sum(weights)
        if total == 0:
            break
        r = rng.uniform(0, total)
        upto = 0
        for i, w in enumerate(weights):
            upto += w
            if upto >= r:
                chosen.append(pool[i]["agent_id"])
                pool.pop(i)
                break
    return chosen


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for reproducibility.")
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    doc = load_json(p.agents)
    agents: list[dict[str, Any]] = doc["agents"]
    rng = random.Random(args.seed)

    by_stance: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in agents:
        by_stance[a.get("stance", "neutral")].append(a)
        by_type[a.get("entity_type", "Person")].append(a)

    follow_count_bounds = {"lurker": (1, 3), "casual": (2, 5), "active": (3, 7), "prolific": (4, 9)}

    for a in agents:
        aid = a["agent_id"]
        lo, hi = follow_count_bounds.get(a.get("activity_level", "casual"), (2, 5))
        target_count = rng.randint(lo, hi)

        same_type = [x for x in by_type.get(a.get("entity_type", ""), []) if x["agent_id"] != aid]
        opposing_stance = [
            x
            for x in by_stance.get(STANCE_OPPOSITE.get(a.get("stance", "neutral"), "neutral"), [])
            if x["agent_id"] != aid
        ]
        everybody = [x for x in agents if x["agent_id"] != aid]

        homophily_k = max(1, int(round(target_count * 0.6)))
        opposition_k = target_count - homophily_k

        picks: list[int] = []
        picks += _pick_weighted(same_type, homophily_k, rng)
        picks += _pick_weighted(opposing_stance, opposition_k, rng)

        # Backfill from everybody if we came up short.
        remaining = target_count - len(picks)
        if remaining > 0:
            pool = [x for x in everybody if x["agent_id"] not in picks]
            picks += _pick_weighted(pool, remaining, rng)

        # Dedupe while preserving order.
        seen: set[int] = set()
        final: list[int] = []
        for pid in picks:
            if pid in seen:
                continue
            seen.add(pid)
            final.append(pid)

        a["follows"] = final

    # Derive follower counts from the graph.
    follower_count: dict[int, int] = defaultdict(int)
    for a in agents:
        for f in a.get("follows", []):
            follower_count[f] += 1

    for a in agents:
        a["following_count"] = len(a.get("follows", []))
        a["follower_count"] = follower_count.get(a["agent_id"], 0)

    save_json(p.agents, doc)

    print(
        f"compute_follows: {len(agents)} agents wired; "
        f"total edges={sum(a['following_count'] for a in agents)}; "
        f"max_followers={max((a['follower_count'] for a in agents), default=0)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
