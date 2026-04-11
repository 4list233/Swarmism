"""
Canonical per-agent prompt builder for stage 4 (simulation loop).

Why this exists: run_002 surfaced that compact / ad-hoc agent_turn prompts
caused refusal rates to spike (round 3 hit 13/40 refusals when the compact
prompts dropped the "simulated social media world" framing, then round 6-8
hit 22-27/40 refusals as late-round prompts got progressively looser). The
root cause was orchestrators free-handing the prompts instead of reliably
substituting into the canonical template in prompts/agent_turn.md, which
contains specific sentences that steer Claude past roleplay guardrails.

This script is the one place agent_turn prompts get built. The orchestrator
calls it once per round to materialize all N prompts as files on disk,
and then reads them via the Read tool when spawning the Agent calls. No
in-context prompt construction, no omitted framing, no corner-cutting.

Usage:
    # Build all 40 round-N prompts for a run, writing to:
    # runs/<run_id>/round_<NN>_prompts/agent_<i>.txt
    python scripts/build_agent_prompt.py <run_id>

    # Build just one agent's prompt (useful for fallback / retry):
    python scripts/build_agent_prompt.py <run_id> --agent-id 7

    # Override the round (default: state.current_round + 1):
    python scripts/build_agent_prompt.py <run_id> --round 5

The script depends on visible_feed.py's output for the feed slices, so
make sure you're at the correct round before running it. It does NOT
advance state or mutate anything except the prompt files.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from state import die, iter_jsonl, load_json, paths_for


TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "prompts" / "agent_turn.md"


def _sim_time(start_hour: int, hours_per_round: int, round_num: int) -> str:
    base = dt.datetime(2026, 1, 1, start_hour, 0, 0)
    return (base + dt.timedelta(hours=hours_per_round * (round_num - 1))).isoformat(timespec="minutes")


def _format_feed_block(feed: list[dict[str, Any]], agents_by_id: dict[int, dict[str, Any]]) -> str:
    """Turn a list of feed events into a human-readable block for the prompt."""
    if not feed:
        return "(feed is empty)"
    lines: list[str] = []
    for e in feed:
        eid = e.get("event_id", "?")
        author_id = e.get("agent_id")
        author = agents_by_id.get(author_id, {}) if author_id is not None else {}
        handle = author.get("handle", "system") if author_id is not None else "system"
        action = e.get("action", "?")
        content = (e.get("content") or "").strip()
        if action == "WORLD_EVENT":
            # Keep the full world event visible — it's often the trigger
            lines.append(f"[{eid}] WORLD EVENT: {content}")
        elif action == "REPLY":
            target = e.get("target_event_id") or "?"
            lines.append(f"[{eid}] @{handle} replied to {target}: {content}")
        elif action == "REPOST":
            target = e.get("target_event_id") or "?"
            comment = (e.get("comment") or "").strip()
            if comment:
                lines.append(f"[{eid}] @{handle} reposted {target}: {comment}")
            else:
                lines.append(f"[{eid}] @{handle} reposted {target}")
        else:  # CREATE_POST
            hashtags = " ".join(e.get("hashtags") or [])
            suffix = f" {hashtags}" if hashtags else ""
            lines.append(f"[{eid}] @{handle}: {content}{suffix}")
    return "\n".join(lines)


def _format_recent_actions(actions: list[dict[str, Any]]) -> str:
    if not actions:
        return "(you haven't posted yet)"
    lines: list[str] = []
    for e in actions:
        action = e.get("action", "?")
        content = (e.get("content") or "").strip()
        if action == "DO_NOTHING":
            reason = (e.get("reason") or "").strip()
            lines.append(f"round {e.get('round')}: stayed idle ({reason})")
        elif content:
            lines.append(f"round {e.get('round')}: {action} — {content[:160]}")
        else:
            lines.append(f"round {e.get('round')}: {action}")
    return "\n".join(lines)


def _most_recent_world_event(events: list[dict[str, Any]], round_num: int) -> str:
    """Return the most recent WORLD_EVENT up to and including this round."""
    world_events = sorted(
        [e for e in events if e.get("action") == "WORLD_EVENT" and int(e.get("round", 0)) <= round_num],
        key=lambda e: int(e.get("round", 0)),
    )
    if not world_events:
        return "(no scheduled world events so far)"
    latest = world_events[-1]
    return f"[round {latest.get('round')}] {latest.get('content', '')}"


def build_prompt(
    agent: dict[str, Any],
    visible: dict[str, Any],
    round_num: int,
    total_rounds: int,
    sim_time: str,
    world_event_text: str,
    agents_by_id: dict[int, dict[str, Any]],
    template: str,
) -> str:
    feed_block = _format_feed_block(visible.get("events") or [], agents_by_id)
    recent = _format_recent_actions(visible.get("self_recent_actions") or [])

    substitutions = {
        "{{NAME}}": agent.get("name", "?"),
        "{{HANDLE}}": agent.get("handle", "?"),
        "{{ENTITY_TYPE}}": agent.get("entity_type", "?"),
        "{{BIO}}": agent.get("bio", ""),
        "{{PERSONA}}": agent.get("persona", ""),
        "{{POSTING_STYLE}}": agent.get("posting_style", ""),
        "{{STANCE}}": agent.get("stance", "neutral"),
        "{{INFLUENCE}}": agent.get("influence", "low"),
        "{{ACTIVITY_LEVEL}}": agent.get("activity_level", "casual"),
        "{{INTERESTS}}": ", ".join(agent.get("interests") or []),
        "{{ROUND}}": str(round_num),
        "{{TOTAL_ROUNDS}}": str(total_rounds),
        "{{SIM_TIME}}": sim_time,
        "{{FOLLOWING_COUNT}}": str(agent.get("following_count", 0)),
        "{{FOLLOWER_COUNT}}": str(agent.get("follower_count", 0)),
        "{{WORLD_EVENT}}": world_event_text,
        "{{VISIBLE_FEED}}": feed_block,
        "{{RECENT_ACTIONS}}": recent,
    }

    out = template
    for k, v in substitutions.items():
        out = out.replace(k, v)

    # Sanity check: no leftover placeholders. If any, the template changed
    # and we're silently producing bad prompts. Fail loudly instead.
    import re as _re
    leftover = _re.findall(r"\{\{[A-Z_]+\}\}", out)
    if leftover:
        raise RuntimeError(f"unfilled placeholders in agent_turn template: {set(leftover)}")

    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Build per-agent prompts for one round.")
    parser.add_argument("run_id")
    parser.add_argument("--round", type=int, default=None)
    parser.add_argument("--agent-id", type=int, default=None, help="Build only one agent's prompt.")
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    state = load_json(p.state)
    agents_doc = load_json(p.agents)
    sim_config = load_json(p.sim_config)
    events = list(iter_jsonl(p.feed))

    round_num = args.round or (int(state.get("current_round", 0)) + 1)
    total_rounds = int(state["config"]["total_rounds"])

    start_hour = int(sim_config["time"]["start_hour"])
    hours_per_round = int(sim_config["time"]["hours_per_round"])
    sim_time = _sim_time(start_hour, hours_per_round, round_num)
    world_event_text = _most_recent_world_event(events, round_num)

    # Get the visible feed from visible_feed.py. Shell out so we inherit
    # whatever logic is canonical.
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).parent / "visible_feed.py"), args.run_id],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        vf = json.loads(result.stdout)
    except subprocess.CalledProcessError as exc:
        die(f"visible_feed.py failed: {exc.stderr}")
    except json.JSONDecodeError as exc:
        die(f"visible_feed.py output was not JSON: {exc}")

    # visible_feed is computed for state.current_round + 1, which matches
    # round_num unless the caller passed --round with a different value.
    if vf.get("round") != round_num:
        print(
            f"warn: visible_feed.py returned round {vf.get('round')} but we're building round {round_num}",
            file=sys.stderr,
        )

    feeds = vf.get("feeds") or {}
    agents_by_id = {a["agent_id"]: a for a in agents_doc["agents"]}

    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    output_dir = p.root / f"round_{round_num:02d}_prompts"
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.agent_id is not None:
        targets = [a for a in agents_doc["agents"] if a["agent_id"] == args.agent_id]
        if not targets:
            die(f"agent_id {args.agent_id} not in agents.json")
    else:
        targets = agents_doc["agents"]

    written = 0
    for agent in targets:
        aid = agent["agent_id"]
        visible = feeds.get(str(aid)) or feeds.get(aid) or {"events": [], "self_recent_actions": []}
        prompt_text = build_prompt(
            agent=agent,
            visible=visible,
            round_num=round_num,
            total_rounds=total_rounds,
            sim_time=sim_time,
            world_event_text=world_event_text,
            agents_by_id=agents_by_id,
            template=template,
        )
        out_path = output_dir / f"agent_{aid}.txt"
        out_path.write_text(prompt_text, encoding="utf-8")
        written += 1

    print(
        json.dumps(
            {
                "run_id": args.run_id,
                "round": round_num,
                "output_dir": str(output_dir),
                "prompts_written": written,
                "avg_length_chars": sum(
                    (output_dir / f"agent_{a['agent_id']}.txt").stat().st_size
                    for a in targets
                )
                // max(len(targets), 1),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
