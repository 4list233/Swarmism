"""
Per-round spawn topology manifest.

Why this exists: in run_001 the cloud agent reported that one of its rounds
(round 8) may have been generated in-context by a sub-orchestrator instead
of being spawned as 40 parallel Agent tool calls. We could not prove or
disprove this after the fact because nothing recorded the spawn shape.

This script forces the orchestrator to *declare* the spawn topology before
applying actions. Two responsibilities:

1. WRITE the manifest at round-start, after the orchestrator has decided
   how it will spawn this round. Run BEFORE the actual Agent tool spawns
   so the declaration is committed up-front.

2. VALIDATE the manifest after the round's actions are applied, by
   cross-checking that the action count in feed.jsonl for that round
   matches the manifest's declared subagent count.

Topology values:
    single_message_parallel  - all N agent turns spawned in one orchestrator
                               message with N parallel Agent tool calls.
                               This is the canonical, intended topology.
    sub_orchestrator         - main orchestrator delegated to a child
                               subagent which then spawned the N grandchildren.
                               Used when context budget forces nesting.
                               Acceptable but should be flagged in audit.
    in_context_emulated      - explicit acknowledgment that the responses
                               were generated in-context by a single
                               LLM call rather than N independent calls.
                               This is a degenerate fallback. The audit
                               trail must say so.
    serial                   - N spawns issued one after another in
                               separate messages. Slow and wasteful;
                               recorded in case it ever happens.

Usage (CLI):
    # Write at round-start
    python scripts/round_manifest.py write run_001 --round 3 \\
        --topology single_message_parallel \\
        --subagents '[{"agent_id":1,"model":"haiku"}, ...]'

    # Validate after round-apply
    python scripts/round_manifest.py validate run_001 --round 3

    # Summarize all manifests for a run
    python scripts/round_manifest.py summary run_001

Files written: runs/<run_id>/round_<NN>_manifest.json (NN zero-padded).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from typing import Any

from state import die, iter_jsonl, load_json, paths_for, save_json


VALID_TOPOLOGIES = {
    "single_message_parallel",
    "sub_orchestrator",
    "in_context_emulated",
    "serial",
}


def _manifest_path(run_id: str, round_num: int):
    p = paths_for(run_id)
    return p.root / f"round_{round_num:02d}_manifest.json"


def cmd_write(args: argparse.Namespace) -> int:
    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    if args.topology not in VALID_TOPOLOGIES:
        die(f"invalid topology: {args.topology}; valid: {sorted(VALID_TOPOLOGIES)}")

    try:
        subagents = json.loads(args.subagents)
    except json.JSONDecodeError as exc:
        die(f"--subagents is not valid JSON: {exc}")

    if not isinstance(subagents, list):
        die("--subagents must be a JSON list of objects")
    for i, sa in enumerate(subagents):
        if not isinstance(sa, dict):
            die(f"--subagents[{i}] must be an object")
        if "agent_id" not in sa or "model" not in sa:
            die(f"--subagents[{i}] missing agent_id or model")

    manifest = {
        "run_id": args.run_id,
        "round": args.round,
        "topology": args.topology,
        "subagent_count": len(subagents),
        "declared_at": dt.datetime.now().isoformat(timespec="seconds"),
        "subagents": subagents,
        "validated": None,  # Filled in by `validate`.
    }
    if args.note:
        manifest["note"] = args.note

    target = _manifest_path(args.run_id, args.round)
    save_json(target, manifest)
    print(json.dumps({"wrote": str(target), "subagent_count": len(subagents)}))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    target = _manifest_path(args.run_id, args.round)
    if not target.exists():
        die(f"manifest not found for round {args.round}: {target}")

    manifest = load_json(target)

    # Count agent actions in this round (excluding WORLD_EVENT).
    actions_in_round = 0
    distinct_agent_ids = set()
    for e in iter_jsonl(p.feed):
        if e.get("round") != args.round:
            continue
        if e.get("action") == "WORLD_EVENT":
            continue
        actions_in_round += 1
        if e.get("agent_id") is not None:
            distinct_agent_ids.add(e["agent_id"])

    declared = manifest.get("subagent_count", 0)
    declared_ids = {sa.get("agent_id") for sa in manifest.get("subagents", [])}

    issues: list[str] = []
    if declared != actions_in_round:
        issues.append(
            f"action count mismatch: manifest declared {declared} subagents, "
            f"feed has {actions_in_round} agent actions in round {args.round}"
        )
    missing = declared_ids - distinct_agent_ids
    extra = distinct_agent_ids - declared_ids
    if missing:
        issues.append(f"declared but no action recorded: {sorted(missing)}")
    if extra:
        issues.append(f"action recorded but not declared: {sorted(extra)}")

    result = {
        "round": args.round,
        "topology": manifest.get("topology"),
        "declared_subagents": declared,
        "actions_observed": actions_in_round,
        "distinct_agents_acted": len(distinct_agent_ids),
        "issues": issues,
        "ok": len(issues) == 0,
        "validated_at": dt.datetime.now().isoformat(timespec="seconds"),
    }

    manifest["validated"] = result
    save_json(target, manifest)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 4


def cmd_summary(args: argparse.Namespace) -> int:
    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    rows: list[dict[str, Any]] = []
    for path in sorted(p.root.glob("round_*_manifest.json")):
        m = load_json(path)
        v = m.get("validated") or {}
        rows.append(
            {
                "round": m.get("round"),
                "topology": m.get("topology"),
                "declared": m.get("subagent_count"),
                "validated": "ok" if v.get("ok") else ("FAIL" if v else "not_validated"),
                "issues": v.get("issues", []),
            }
        )

    print(json.dumps({"run_id": args.run_id, "rounds": rows}, ensure_ascii=False, indent=2))

    # Non-zero exit if any round used a degenerate topology or has unresolved issues.
    bad = [
        r
        for r in rows
        if r["topology"] in ("in_context_emulated", "serial") or r["validated"] != "ok"
    ]
    return 0 if not bad else 5


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Per-round spawn topology manifests.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    w = sub.add_parser("write", help="Declare topology at round start.")
    w.add_argument("run_id")
    w.add_argument("--round", type=int, required=True)
    w.add_argument("--topology", required=True, choices=sorted(VALID_TOPOLOGIES))
    w.add_argument(
        "--subagents",
        required=True,
        help="JSON list of {agent_id, model} objects, one per declared spawn.",
    )
    w.add_argument("--note", default=None)
    w.set_defaults(func=cmd_write)

    v = sub.add_parser("validate", help="Cross-check manifest against feed.")
    v.add_argument("run_id")
    v.add_argument("--round", type=int, required=True)
    v.set_defaults(func=cmd_validate)

    s = sub.add_parser("summary", help="Summarize all manifests for a run.")
    s.add_argument("run_id")
    s.set_defaults(func=cmd_summary)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
