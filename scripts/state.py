"""
Shared state helpers for swarmsim.

All other scripts import from here. Defines:
- paths: where state files live for a given run
- load/save helpers for JSON and JSONL files
- canonical field names for events

This is the only module other scripts should import from. Everything else is
a CLI entry point.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = REPO_ROOT / "runs"


@dataclass(frozen=True)
class RunPaths:
    run_id: str
    root: Path

    @property
    def state(self) -> Path:
        return self.root / "state.json"

    @property
    def seed(self) -> Path:
        return self.root / "seed.md"

    @property
    def ontology(self) -> Path:
        return self.root / "ontology.json"

    @property
    def agents(self) -> Path:
        return self.root / "agents.json"

    @property
    def sim_config(self) -> Path:
        return self.root / "sim_config.json"

    @property
    def feed(self) -> Path:
        return self.root / "feed.jsonl"

    @property
    def router_log(self) -> Path:
        return self.root / "router_log.jsonl"

    @property
    def report_dir(self) -> Path:
        return self.root / "report"

    @property
    def report_outline(self) -> Path:
        return self.report_dir / "outline.json"

    @property
    def report_final(self) -> Path:
        return self.report_dir / "report.md"


def paths_for(run_id: str) -> RunPaths:
    return RunPaths(run_id=run_id, root=RUNS_DIR / run_id)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)


def append_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            n += 1
    return n


def die(msg: str, code: int = 2) -> None:
    print(f"swarmsim: {msg}", file=sys.stderr)
    sys.exit(code)


# Canonical event schema. Every row in feed.jsonl is one of these.
# action types: CREATE_POST | REPLY | REPOST | LIKE | FOLLOW | DO_NOTHING | WORLD_EVENT
EVENT_FIELDS = {
    "event_id",       # str, globally unique, e.g. "r3_a12_post_1"
    "round",          # int, 0 for WORLD_EVENT at start, 1+ for rounds
    "agent_id",       # int | None (None for WORLD_EVENT)
    "action",         # str, one of the action types above
    "content",        # str, post/reply body; "" for LIKE/FOLLOW/DO_NOTHING
    "target_event_id", # str | None, for REPLY/REPOST/LIKE
    "target_agent_id", # int | None, for FOLLOW
    "hashtags",        # list[str], may be empty
    "comment",         # str, optional comment on REPOST
    "likes",           # int, running count of likes this event has received
    "reposts",         # int, running count of reposts
    "replies",         # int, running count of replies
    "timestamp",       # str ISO, simulated time
    "reason",          # str, internal note (e.g. DO_NOTHING reason)
    "fallback",        # bool, True when this row was SUBSTITUTED by the
                       # parser because the subagent's response failed to
                       # parse or validate (refused roleplay, emitted bad
                       # JSON, etc). Fallback rows are NOT real agent
                       # choices and must be filtered out of report
                       # evidence bundles and engagement analyses. Added
                       # after run_002 surfaced a 28.6% refusal rate that
                       # silently contaminated late-round action counts.
}


def blank_event() -> dict[str, Any]:
    """An event row with all fields defaulted; caller fills in what it needs."""
    return {
        "event_id": "",
        "round": 0,
        "agent_id": None,
        "action": "",
        "content": "",
        "target_event_id": None,
        "target_agent_id": None,
        "hashtags": [],
        "comment": "",
        "likes": 0,
        "reposts": 0,
        "replies": 0,
        "timestamp": "",
        "reason": "",
        "fallback": False,
    }
