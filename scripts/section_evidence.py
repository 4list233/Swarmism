"""
Build the evidence bundle for one report section.

Given a section's `evidence_needs` (free-form strings from the report planner),
this is a deliberately simple filter: it supports a few structured hints and
otherwise hands the planner's raw needs through so the section-writer agent
can interpret them against the included data.

Structured hints recognized in evidence_needs strings (case-insensitive):
- "rounds 1-3" / "round 5" / "rounds 4-8"    → filter events to those rounds
- "influence=high"                            → only events from high-influence agents
- "stance=pro"                                → only events from agents with that stance
- "entity_type=Journalist"                    → only events from that entity type
- "action=REPLY" / "action=CREATE_POST"       → only that action
- "top reposts" / "top likes"                 → sort/limit to top 5
- "reply chain on <event_id>"                 → include that event + its direct replies
- "follower graph"                            → include the full follow graph

If none of the hints match, the bundle defaults to the top 30 content events by
engagement across the whole run.

Usage:
    python scripts/section_evidence.py <run_id> --section '<json>'

The section arg is the section object from the outline; we read its
`evidence_needs` list. Output is a JSON bundle on stdout.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

from state import die, iter_jsonl, load_json, paths_for


ROUND_RANGE = re.compile(r"rounds?\s*(\d+)(?:\s*[-–to]+\s*(\d+))?", re.IGNORECASE)
KV = re.compile(r"(influence|stance|entity_type|action)\s*=\s*([A-Za-z_]+)", re.IGNORECASE)
REPLY_CHAIN = re.compile(r"reply\s+chain\s+on\s+([A-Za-z0-9_]+)", re.IGNORECASE)


def _match_event(
    e: dict[str, Any],
    agents_by_id: dict[int, dict[str, Any]],
    round_filter: tuple[int, int] | None,
    kv_filters: list[tuple[str, str]],
    action_filter: set[str] | None,
    include_fallbacks: bool,
) -> bool:
    # Fallback rows are parser-substituted DO_NOTHINGs, not real agent
    # choices. Exclude them from evidence bundles by default so the
    # report writer sees only real discourse. Run_002's late rounds had
    # up to 67% fallback rate; including those would let the writer
    # "cite" silent refusals as if they were decisions.
    if not include_fallbacks and e.get("fallback", False):
        return False
    if round_filter:
        lo, hi = round_filter
        r = int(e.get("round", 0))
        if r < lo or r > hi:
            return False
    if action_filter and e.get("action") not in action_filter:
        return False
    author = agents_by_id.get(e.get("agent_id")) if e.get("agent_id") is not None else None
    for key, val in kv_filters:
        if not author:
            return False
        if key == "entity_type" and author.get("entity_type") != val:
            return False
        if key == "influence" and author.get("influence") != val:
            return False
        if key == "stance" and author.get("stance") != val:
            return False
    return True


def _format_event(e: dict[str, Any], agents_by_id: dict[int, dict[str, Any]]) -> dict[str, Any]:
    author = agents_by_id.get(e.get("agent_id"), {}) if e.get("agent_id") is not None else {}
    return {
        "event_id": e.get("event_id"),
        "round": e.get("round"),
        "action": e.get("action"),
        "author_handle": author.get("handle"),
        "author_name": author.get("name"),
        "entity_type": author.get("entity_type"),
        "stance": author.get("stance"),
        "influence": author.get("influence"),
        "content": e.get("content"),
        "target_event_id": e.get("target_event_id"),
        "comment": e.get("comment"),
        "likes": e.get("likes"),
        "reposts": e.get("reposts"),
        "replies": e.get("replies"),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--section", required=True, help="JSON-encoded section object from the outline.")
    parser.add_argument("--max-events", type=int, default=30)
    parser.add_argument(
        "--include-fallbacks",
        action="store_true",
        help="Include parser-substituted fallback DO_NOTHINGs in the bundle. "
             "Default excludes them. Only use this for debugging the refusal "
             "pattern itself — never for real report sections.",
    )
    args = parser.parse_args(argv)

    try:
        section = json.loads(args.section)
    except json.JSONDecodeError as exc:
        die(f"--section is not valid JSON: {exc}")

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    agents_doc = load_json(p.agents)
    agents_by_id = {a["agent_id"]: a for a in agents_doc["agents"]}
    events = list(iter_jsonl(p.feed))

    needs: list[str] = section.get("evidence_needs", []) or []

    # Parse hints out of the free-form needs.
    round_filter: tuple[int, int] | None = None
    kv_filters: list[tuple[str, str]] = []
    action_filter: set[str] = set()
    include_follow_graph = False
    wants_top_reposts = False
    wants_top_likes = False
    reply_chain_targets: list[str] = []

    for hint in needs:
        lo_hi = ROUND_RANGE.search(hint)
        if lo_hi:
            lo = int(lo_hi.group(1))
            hi = int(lo_hi.group(2) or lo_hi.group(1))
            round_filter = (min(lo, hi), max(lo, hi))
        for kv in KV.finditer(hint):
            key = kv.group(1).lower()
            val = kv.group(2)
            if key == "action":
                action_filter.add(val.upper())
            else:
                kv_filters.append((key, val))
        rc = REPLY_CHAIN.search(hint)
        if rc:
            reply_chain_targets.append(rc.group(1))
        if "follower graph" in hint.lower() or "follow graph" in hint.lower():
            include_follow_graph = True
        if "top reposts" in hint.lower():
            wants_top_reposts = True
        if "top likes" in hint.lower():
            wants_top_likes = True

    filtered = [
        e
        for e in events
        if _match_event(
            e,
            agents_by_id,
            round_filter,
            kv_filters,
            action_filter or None,
            include_fallbacks=args.include_fallbacks,
        )
    ]
    fallback_excluded = sum(1 for e in events if e.get("fallback", False))
    if fallback_excluded and not args.include_fallbacks:
        print(
            f"section_evidence: excluded {fallback_excluded} fallback rows from the pool "
            f"(pass --include-fallbacks to include)",
            file=sys.stderr,
        )

    # Sorting.
    if wants_top_reposts:
        filtered.sort(key=lambda e: int(e.get("reposts", 0)), reverse=True)
    elif wants_top_likes:
        filtered.sort(key=lambda e: int(e.get("likes", 0)), reverse=True)
    else:
        # Default: by engagement score
        filtered.sort(
            key=lambda e: int(e.get("reposts", 0)) * 3
            + int(e.get("replies", 0)) * 2
            + int(e.get("likes", 0)),
            reverse=True,
        )

    picked = filtered[: args.max_events]
    event_rows = [_format_event(e, agents_by_id) for e in picked]

    # Reply chains.
    chains: dict[str, list[dict[str, Any]]] = {}
    for target in reply_chain_targets:
        root = next((e for e in events if e.get("event_id") == target), None)
        if not root:
            continue
        replies = [
            _format_event(e, agents_by_id)
            for e in events
            if e.get("target_event_id") == target and e.get("action") == "REPLY"
        ]
        chains[target] = [_format_event(root, agents_by_id), *replies]

    bundle: dict[str, Any] = {
        "section_id": section.get("section_id"),
        "section_title": section.get("title"),
        "evidence_needs": needs,
        "applied_filters": {
            "rounds": round_filter,
            "kv_filters": kv_filters,
            "action_filter": sorted(action_filter) if action_filter else None,
        },
        "events": event_rows,
        "reply_chains": chains,
    }

    if include_follow_graph:
        bundle["follow_graph"] = [
            {
                "agent_id": a["agent_id"],
                "handle": a.get("handle"),
                "entity_type": a.get("entity_type"),
                "influence": a.get("influence"),
                "stance": a.get("stance"),
                "follows": a.get("follows", []),
                "follower_count": a.get("follower_count"),
            }
            for a in agents_doc["agents"]
        ]

    print(json.dumps(bundle, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
