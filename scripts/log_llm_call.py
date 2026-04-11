"""
Append-only logger for actual LLM tool calls.

This is the companion to router.py. The router log records *decisions*
(which model would I pick if you spawned now?), which are pure-Python and
free. This script records *spawns* — every actual Agent tool invocation
that hit the wire, costing tokens.

Run_001 made a confused total at the end because the orchestrator counted
router_log.jsonl entries (654 router decisions) as LLM calls. The real LLM
call count was ~334. From now on, the orchestrator MUST call this after
every Agent tool spawn, so the cost trail is honest.

Usage:
    # CLI form: explicit flags
    python scripts/log_llm_call.py <run_id> \\
        --stage agent_turn \\
        --model haiku \\
        --agent-id 7 \\
        --round 3 \\
        --note "high-influence pivot round"

    # CLI form: JSON on stdin (for the orchestrator)
    echo '{"stage":"ontology_generation","model":"opus"}' | \\
        python scripts/log_llm_call.py <run_id> --stdin

    # Python form (other scripts can import and call directly):
    from log_llm_call import log_call
    log_call("run_001", stage="report_section_synthesis", model="opus",
             section_id=7)

Output: appends one JSON object per call to runs/<run_id>/llm_calls.jsonl.

Schema (all fields optional except ts, stage, model):
    ts:           ISO timestamp (auto)
    stage:        the swarmsim pipeline stage / task name
    model:        haiku | sonnet | opus
    agent_id:     int, for per-agent calls
    round:        int, for round-based calls
    section_id:   int, for report sections
    batch_id:     int, for persona batches
    note:         freeform string for context
    success:      bool, defaulting to True; set false to record failures

This file is gitignored under runs/* — but the count and breakdown live in
git history via stage commits. The cost-truth comes from THIS file, not
router_log.jsonl.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from state import die, paths_for


def log_call(run_id: str, **fields: Any) -> dict[str, Any]:
    """
    Append a single LLM call record to runs/<run_id>/llm_calls.jsonl.

    Returns the row that was written, in case the caller wants to inspect it.
    """
    p = paths_for(run_id)
    if not p.root.exists():
        die(f"run not found: {run_id}")

    row = {
        "ts": dt.datetime.now().isoformat(timespec="seconds"),
        "stage": fields.get("stage"),
        "model": fields.get("model"),
        "success": fields.get("success", True),
    }
    # Add optional fields only if present, to keep rows compact.
    for key in ("agent_id", "round", "section_id", "batch_id", "note"):
        if key in fields and fields[key] is not None:
            row[key] = fields[key]

    if not row["stage"] or not row["model"]:
        die("log_call requires at least stage and model")

    target = p.root / "llm_calls.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Log one LLM call to llm_calls.jsonl.")
    parser.add_argument("run_id")
    parser.add_argument("--stage", help="Pipeline stage / task name.")
    parser.add_argument("--model", choices=["haiku", "sonnet", "opus"], help="Model used.")
    parser.add_argument("--agent-id", type=int, default=None)
    parser.add_argument("--round", type=int, default=None)
    parser.add_argument("--section-id", type=int, default=None)
    parser.add_argument("--batch-id", type=int, default=None)
    parser.add_argument("--note", default=None)
    parser.add_argument("--failed", action="store_true", help="Mark this call as failed.")
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read a JSON object from stdin instead of using flags. Useful for batch logging.",
    )
    args = parser.parse_args(argv)

    if args.stdin:
        try:
            data = json.loads(sys.stdin.read())
        except json.JSONDecodeError as exc:
            die(f"stdin is not valid JSON: {exc}")
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            die("stdin must be a JSON object or list of objects")
        n = 0
        for item in data:
            if not isinstance(item, dict):
                die("stdin list entries must be objects")
            log_call(args.run_id, **item)
            n += 1
        print(json.dumps({"appended": n}))
        return 0

    fields: dict[str, Any] = {
        "stage": args.stage,
        "model": args.model,
        "agent_id": args.agent_id,
        "round": args.round,
        "section_id": args.section_id,
        "batch_id": args.batch_id,
        "note": args.note,
        "success": not args.failed,
    }
    row = log_call(args.run_id, **fields)
    print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
