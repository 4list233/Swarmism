"""
Initialize a new simulation run.

Creates runs/<run_id>/ with:
- state.json (run metadata, config, current_round=0, stages_complete=[])
- seed.md (copy of the seed the user provided)

Usage:
    python scripts/init_run.py --seed seeds/example.md \\
        --requirement "How will this narrative spread across platforms?" \\
        --agents 20 --rounds 8 [--run-id custom_id]

Prints the run_id to stdout on success.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from state import RUNS_DIR, die, paths_for, save_json


def _make_run_id() -> str:
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"run_{ts}"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Initialize a swarmsim run.")
    parser.add_argument("--seed", required=True, help="Path to seed markdown/text file.")
    parser.add_argument(
        "--requirement",
        required=True,
        help="The user's prediction question or simulation goal.",
    )
    parser.add_argument("--agents", type=int, default=20, help="Target agent count.")
    parser.add_argument("--rounds", type=int, default=8, help="Number of simulation rounds.")
    parser.add_argument(
        "--feed-size",
        type=int,
        default=15,
        help="Max posts visible to any agent per round.",
    )
    parser.add_argument("--run-id", default=None, help="Override the auto-generated run id.")
    args = parser.parse_args(argv)

    seed_path = Path(args.seed)
    if not seed_path.exists():
        die(f"seed file not found: {seed_path}")

    run_id = args.run_id or _make_run_id()
    paths = paths_for(run_id)

    if paths.root.exists():
        die(f"run already exists: {paths.root}")

    paths.root.mkdir(parents=True, exist_ok=True)

    # Copy seed content into the run dir so future steps don't depend on an
    # external path that might move.
    seed_content = seed_path.read_text(encoding="utf-8")
    paths.seed.write_text(seed_content, encoding="utf-8")

    state = {
        "run_id": run_id,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "seed_filename": seed_path.name,
        "requirement": args.requirement,
        "config": {
            "agent_count_target": args.agents,
            "total_rounds": args.rounds,
            "feed_size_per_agent": args.feed_size,
        },
        "current_round": 0,
        "stages_complete": [],
    }
    save_json(paths.state, state)

    print(run_id)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
