"""
Assemble persona batches into agents.json.

Stage 2 of the swarmsim pipeline generates personas in N parallel batches.
Each batch is a JSON array of persona objects. This script merges them into
the canonical `{"agents": [...]}` shape expected by compute_follows.py and
all downstream scripts.

Why this exists: assembling 4 batches of 10 personas in-context at the
orchestrator can time out or exceed context on large runs. Having the agent
write each batch to a file the moment it comes back, then calling this
script, is fast, deterministic, and can be retried cheaply if one call fails.

Usage:
    # Option A: point at a directory containing persona_batch_*.json
    python scripts/assemble_personas.py <run_id> \\
        --from-dir runs/<run_id>

    # Option B: pass explicit file paths in order
    python scripts/assemble_personas.py <run_id> \\
        --files batch1.json batch2.json batch3.json batch4.json

Validation (strict, exits non-zero on any failure):
- Each input file must parse as a JSON array.
- Every persona must have: agent_id, name, handle, entity_type, bio, persona,
  influence, stance, activity_level, posting_style, interests.
- agent_id values must be unique across all batches.
- After merge, agent_ids must form a contiguous sequence starting at 1.
- If not contiguous, the script renumbers them and warns — this recovers from
  the common failure mode where one batch used wrong ID_OFFSET.

Writes runs/<run_id>/agents.json as `{"agents": [...]}`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from state import die, load_json, paths_for, save_json


REQUIRED_FIELDS = {
    "agent_id",
    "name",
    "handle",
    "entity_type",
    "bio",
    "persona",
    "influence",
    "stance",
    "activity_level",
    "posting_style",
    "interests",
}


def _load_batches(files: list[Path]) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []
    for path in files:
        if not path.exists():
            die(f"batch file not found: {path}")
        data = load_json(path)
        if not isinstance(data, list):
            die(f"{path}: expected a JSON array of persona objects")
        batches.append(data)
    return batches


def _validate_persona(p: dict[str, Any], source: str, index: int) -> list[str]:
    errors: list[str] = []
    if not isinstance(p, dict):
        return [f"{source}[{index}]: not an object"]
    missing = REQUIRED_FIELDS - set(p.keys())
    if missing:
        errors.append(f"{source}[{index}]: missing fields: {sorted(missing)}")
    if "agent_id" in p and not isinstance(p["agent_id"], int):
        errors.append(f"{source}[{index}]: agent_id must be int, got {type(p['agent_id']).__name__}")
    if "interests" in p and not isinstance(p["interests"], list):
        errors.append(f"{source}[{index}]: interests must be a list")
    return errors


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Merge persona batches into agents.json.")
    parser.add_argument("run_id", help="Run id from init_run.py")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--from-dir",
        type=Path,
        help="Directory containing persona_batch_*.json (sorted lexicographically).",
    )
    g.add_argument(
        "--files",
        nargs="+",
        type=Path,
        help="Explicit list of batch files, applied in the order given.",
    )
    parser.add_argument(
        "--glob",
        default="persona_batch_*.json",
        help="Glob used with --from-dir. Default: persona_batch_*.json",
    )
    parser.add_argument(
        "--no-renumber",
        action="store_true",
        help="Error out if agent_ids are not already contiguous starting at 1 (default: auto-renumber with warning).",
    )
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    # Resolve batch files.
    if args.from_dir:
        if not args.from_dir.exists():
            die(f"--from-dir does not exist: {args.from_dir}")
        files = sorted(args.from_dir.glob(args.glob))
        if not files:
            die(f"no files matched {args.glob} in {args.from_dir}")
    else:
        files = list(args.files)

    print(f"assemble_personas: loading {len(files)} batch file(s):", file=sys.stderr)
    for f in files:
        print(f"  - {f}", file=sys.stderr)

    batches = _load_batches(files)

    # Validate each persona.
    errors: list[str] = []
    all_personas: list[dict[str, Any]] = []
    for bi, batch in enumerate(batches):
        source = str(files[bi])
        for i, persona in enumerate(batch):
            errs = _validate_persona(persona, source, i)
            errors.extend(errs)
            if not errs:
                all_personas.append(persona)

    if errors:
        for e in errors:
            print(f"  ERROR: {e}", file=sys.stderr)
        die(f"{len(errors)} validation error(s); refusing to write agents.json")

    # Check for duplicate agent_ids across batches.
    seen: dict[int, str] = {}
    dupes: list[str] = []
    for i, persona in enumerate(all_personas):
        aid = persona["agent_id"]
        if aid in seen:
            dupes.append(f"agent_id {aid}: appears in batches {seen[aid]} and [entry {i}]")
        else:
            seen[aid] = f"[entry {i}]"
    if dupes:
        for d in dupes:
            print(f"  ERROR: {d}", file=sys.stderr)
        die("duplicate agent_ids across batches; refusing to write")

    # Sort by agent_id as-given.
    all_personas.sort(key=lambda a: a["agent_id"])
    ids = [a["agent_id"] for a in all_personas]
    expected = list(range(1, len(all_personas) + 1))

    if ids != expected:
        if args.no_renumber:
            die(
                f"agent_ids not contiguous starting at 1: got {ids[:10]}{'...' if len(ids) > 10 else ''}, "
                f"expected 1..{len(all_personas)}. Pass without --no-renumber to auto-fix."
            )
        print(
            f"WARN: renumbering {len(all_personas)} personas from {ids[0]}..{ids[-1]} to 1..{len(all_personas)}",
            file=sys.stderr,
        )
        for new_id, persona in enumerate(all_personas, start=1):
            persona["agent_id"] = new_id

    # Every persona needs an empty follows array so compute_follows can
    # populate it later. Respect pre-existing follows if present.
    for persona in all_personas:
        persona.setdefault("follows", [])

    doc = {"agents": all_personas}
    save_json(p.agents, doc)

    # Report.
    from collections import Counter

    type_counts = Counter(a.get("entity_type", "?") for a in all_personas)
    stance_counts = Counter(a.get("stance", "?") for a in all_personas)
    influence_counts = Counter(a.get("influence", "?") for a in all_personas)

    print(
        f"assemble_personas: wrote {len(all_personas)} agents to {p.agents}",
        file=sys.stderr,
    )
    print(f"  entity_type: {dict(type_counts)}", file=sys.stderr)
    print(f"  stance:      {dict(stance_counts)}", file=sys.stderr)
    print(f"  influence:   {dict(influence_counts)}", file=sys.stderr)
    print(str(p.agents))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
