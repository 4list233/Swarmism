"""
Parse a round's raw response files into the apply_actions.py payload.

Why this exists: at scale (40 agents × 8 rounds), the orchestrator's own
context cannot hold all 40 prompts + all 40 responses per round AND still
have headroom to parse, validate, and build the apply_actions payload.
Run_002 got stuck here between round 1 spawn and apply.

The fix is the same pattern as stage 2's assemble_personas.py: persist
eagerly, process lazily. The orchestrator writes each raw response to
`runs/<run_id>/round_<NN>_responses/agent_<i>.txt` the instant it comes
back, commits, then shells out to this script. This script does the
in-context-heavy work in a subprocess where it has its own budget.

Responsibilities:

1. Read every `agent_<i>.txt` in the response directory.
2. Extract the first JSON object from each file, tolerating:
   - Raw JSON with no wrapping.
   - JSON inside ```json ... ``` or ``` ... ``` markdown fences.
   - Leading/trailing prose around the JSON block.
3. Validate the extracted action against the action schema. If invalid
   or unparseable, substitute `{"action": "DO_NOTHING", "reason": "..."}`
   with a specific reason string, so the round still applies cleanly.
4. Cross-reference the round manifest to get each agent's assigned model
   (for the llm_calls.jsonl logging step).
5. Emit the apply_actions.py payload on stdout, ready to pipe in.
6. Optionally (with --log-llm-calls), append one row per agent to
   runs/<run_id>/llm_calls.jsonl, using the manifest's model assignments.

Usage:
    # Parse round 1 and pipe directly into apply_actions.py
    python scripts/parse_round_actions.py <run_id> --round 1 \\
        | python scripts/apply_actions.py

    # Same but also log all 40 LLM calls to llm_calls.jsonl
    python scripts/parse_round_actions.py <run_id> --round 1 \\
        --log-llm-calls \\
        | python scripts/apply_actions.py

    # Dry-run: just emit the payload, don't log anything
    python scripts/parse_round_actions.py <run_id> --round 1

The parse-fail fallback is important: if 2 of 40 responses are malformed,
the round still applies with 38 real actions + 2 DO_NOTHINGs, and the
reasons land in the feed for audit. Compare that to crashing the whole
round, which loses 38 good actions.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

# Force UTF-8 I/O so special characters in agent responses (em-dashes, ≠, etc.)
# don't blow up on Windows' default cp1252 stdout encoding. This must happen
# before any print() calls.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr.encoding and sys.stderr.encoding.lower() != "utf-8":
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from state import die, load_json, paths_for


VALID_ACTIONS = {
    "CREATE_POST",
    "REPLY",
    "REPOST",
    "LIKE",
    "FOLLOW",
    "DO_NOTHING",
}

# Matches the first top-level {...} block in a string, respecting nested braces.
# We do this with a simple stack rather than a regex because JSON can contain
# braces inside string literals and a naive regex will mis-match.
def _extract_first_json_object(text: str) -> str | None:
    """
    Find and return the substring of the first complete top-level JSON object
    in `text`, or None if no balanced {...} block exists. Handles markdown
    fences and prose wrapping. Respects strings so braces inside "...\"{...\""
    don't throw off the brace counter.
    """
    # Strip ``` fences first — common case for models that wrap output.
    fence_pattern = re.compile(r"```(?:json)?\s*\n?(.*?)\n?```", re.DOTALL)
    m = fence_pattern.search(text)
    if m:
        text = m.group(1)

    depth = 0
    start = -1
    in_string = False
    escape = False
    for i, ch in enumerate(text):
        if escape:
            escape = False
            continue
        if in_string:
            if ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                return text[start : i + 1]
    return None


def _do_nothing(agent_id: int, reason: str) -> dict[str, Any]:
    # fallback=True marks this as a parser-substituted DO_NOTHING (not a real
    # agent choice). Downstream consumers (section_evidence.py, sim_summary.py)
    # use this to filter out parser noise from real discourse data.
    return {
        "agent_id": agent_id,
        "action": "DO_NOTHING",
        "reason": reason,
        "fallback": True,
    }


def _validate_action(action: dict[str, Any]) -> tuple[bool, str]:
    """
    Returns (is_valid, reason). If is_valid is False, the caller should
    substitute DO_NOTHING with the reason.
    """
    if not isinstance(action, dict):
        return False, "not an object"
    act = action.get("action")
    if act not in VALID_ACTIONS:
        return False, f"invalid action '{act}'"
    if act == "CREATE_POST" and not action.get("content"):
        return False, "CREATE_POST missing content"
    if act in ("REPLY", "REPOST", "LIKE") and not action.get("target_event_id"):
        return False, f"{act} missing target_event_id"
    if act == "FOLLOW" and action.get("target_agent_id") is None:
        return False, "FOLLOW missing target_agent_id"
    return True, ""


def _parse_file(path: Path, agent_id: int) -> tuple[dict[str, Any], str]:
    """
    Parse one response file. Returns (action_dict, status) where status is
    "ok" on success, or a short failure reason on fallback.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:
        return _do_nothing(agent_id, f"file read error: {exc}"), "file_error"

    if not text.strip():
        return _do_nothing(agent_id, "empty response file"), "empty"

    block = _extract_first_json_object(text)
    if block is None:
        return _do_nothing(agent_id, "no JSON object found in response"), "no_json"

    try:
        action = json.loads(block)
    except json.JSONDecodeError as exc:
        return _do_nothing(agent_id, f"json parse error: {exc.msg}"), "parse_error"

    ok, reason = _validate_action(action)
    if not ok:
        return _do_nothing(agent_id, f"schema error: {reason}"), "schema_error"

    # Inject the agent_id from the filename, overriding any value the model
    # may have returned (models sometimes echo an agent_id field that's wrong).
    action["agent_id"] = agent_id
    # Real agent choices are explicitly not fallbacks. Set this so downstream
    # filters can trust the field is always present.
    action["fallback"] = False
    return action, "ok"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Parse a round's raw agent responses.")
    parser.add_argument("run_id")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument(
        "--responses-dir",
        default=None,
        help="Override the responses directory (default: runs/<run_id>/round_<NN>_responses/).",
    )
    parser.add_argument(
        "--timestamp",
        default=None,
        help="Override the apply_actions timestamp (default: now).",
    )
    parser.add_argument(
        "--log-llm-calls",
        action="store_true",
        help="Also append one row per agent to llm_calls.jsonl, using the manifest for models.",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help="Override the round manifest path (default: runs/<run_id>/round_<NN>_manifest.json).",
    )
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    responses_dir = Path(args.responses_dir) if args.responses_dir else (
        p.root / f"round_{args.round:02d}_responses"
    )
    if not responses_dir.exists():
        die(f"responses dir not found: {responses_dir}")

    manifest_path = Path(args.manifest) if args.manifest else (
        p.root / f"round_{args.round:02d}_manifest.json"
    )
    if not manifest_path.exists():
        die(f"manifest not found: {manifest_path}")

    manifest = load_json(manifest_path)
    manifest_model: dict[int, str] = {}
    for sa in manifest.get("subagents", []):
        aid = sa.get("agent_id")
        if isinstance(aid, int):
            manifest_model[aid] = sa.get("model", "haiku")

    # Find all agent files. Accept agent_<N>.txt in any number order.
    response_files = sorted(
        responses_dir.glob("agent_*.txt"),
        key=lambda f: int(re.match(r"agent_(\d+)", f.stem).group(1))
        if re.match(r"agent_(\d+)", f.stem)
        else 0,
    )
    if not response_files:
        die(f"no agent_*.txt files in {responses_dir}")

    # Parse each file. Log results to stderr as we go.
    actions: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    per_agent_status: list[tuple[int, str]] = []
    for f in response_files:
        m = re.match(r"agent_(\d+)", f.stem)
        if not m:
            print(f"WARN: skipping unexpected filename {f.name}", file=sys.stderr)
            continue
        agent_id = int(m.group(1))
        action, status = _parse_file(f, agent_id)
        actions.append(action)
        status_counts[status] = status_counts.get(status, 0) + 1
        per_agent_status.append((agent_id, status))

    # Sort actions by agent_id for deterministic output.
    actions.sort(key=lambda a: a["agent_id"])

    print(f"parse_round_actions: round {args.round}, {len(actions)} agents", file=sys.stderr)
    for s, n in sorted(status_counts.items()):
        print(f"  {s}: {n}", file=sys.stderr)
    fails = [aid for aid, st in per_agent_status if st != "ok"]
    if fails:
        print(f"  fallback agents: {sorted(fails)}", file=sys.stderr)

    # Optional: log LLM calls.
    if args.log_llm_calls:
        ts = dt.datetime.now().isoformat(timespec="seconds")
        llm_log_path = p.root / "llm_calls.jsonl"
        llm_log_path.parent.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, Any]] = []
        for aid, status in per_agent_status:
            rows.append(
                {
                    "ts": ts,
                    "stage": "agent_turn",
                    "model": manifest_model.get(aid, "haiku"),
                    "success": status == "ok",
                    "agent_id": aid,
                    "round": args.round,
                }
            )
        with llm_log_path.open("a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(
            f"  logged {len(rows)} llm_calls entries (successes: {sum(1 for r in rows if r['success'])})",
            file=sys.stderr,
        )

    # Build and emit the apply_actions payload.
    payload = {
        "run_id": args.run_id,
        "round": args.round,
        "timestamp": args.timestamp or dt.datetime.now().isoformat(timespec="minutes"),
        "actions": actions,
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
