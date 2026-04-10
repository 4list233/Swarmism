"""
Model router for swarmsim.

Design philosophy (the "advisor mode" the user asked for):
- Each call site declares a TASK NAME. The router owns the rubric.
- The rubric is a rubric, not a lookup. Signals adjust the base choice.
- Three models: haiku (fast, cheap, 200-token decisions), sonnet (balanced,
  creative-structured), opus (deep reasoning, holistic synthesis).
- Downgrade is allowed under low-stakes signals. Upgrade is allowed under
  high-input-size, high-stakes, or "this output shapes everything downstream"
  signals.
- The router never calls an LLM itself. It is a pure function.

Usage from Python:
    from scripts.router import choose_model, explain
    model = choose_model("agent_turn", {"influence": "high", "round": 3})
    print(explain("agent_turn", {"influence": "high", "round": 3}))

Usage from the SKILL.md orchestration layer (Claude Code):
    python scripts/router.py agent_turn '{"influence": "high"}'
    -> prints: sonnet

    python scripts/router.py agent_turn '{"influence": "high"}' --explain
    -> prints reasoning as JSON

The router is the single source of truth for model selection. If you want to
change defaults, change the rubric here — not in the prompts, not in SKILL.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Rubric: base model per task.
# ---------------------------------------------------------------------------
# Keep this table short. Tasks not listed default to sonnet.
#
# Model meanings:
#   - haiku:  high-volume, structured, repetitive, bounded output. ~$
#   - sonnet: creative-but-structured, synthesis, most report sections. ~$$
#   - opus:   deep reasoning, holistic judgment, cross-section synthesis. ~$$$$
# ---------------------------------------------------------------------------
TASK_BASE = {
    # Stage 1: ontology. Shapes everything downstream. Worth the Opus tax.
    "ontology_generation": {
        "model": "opus",
        "reason": "Ontology defines the entire cast of the simulation; one bad type choice poisons every downstream persona. Deep understanding of the seed document is required.",
    },
    # Stage 2: personas. Batched, creative-structured, cost-sensitive.
    "persona_generation": {
        "model": "sonnet",
        "reason": "Persona batching needs creative variety with structure. Sonnet handles both well at ~1/5 the cost of Opus.",
    },
    # Stage 3: sim config. Narrative design choice that affects every round.
    "sim_config_generation": {
        "model": "sonnet",
        "reason": "Balances timing, initial event, and scheduled interruptions. Structured output, moderate judgment.",
    },
    # Stage 4: per-agent turn. HUGE volume. Must be cheap by default.
    "agent_turn": {
        "model": "haiku",
        "reason": "Bounded action menu, short input, short JSON output, hundreds of calls per run. Cost-critical; haiku handles the structure fine.",
    },
    # Same stage but for influencers whose words shape the discourse.
    "agent_turn_influencer": {
        "model": "sonnet",
        "reason": "High-follower agents drive narrative direction. Worth the extra cost on the ~10-15% of turns that shape the feed.",
    },
    # Stage 5a: report planning. Needs the whole simulation in view.
    "report_planning": {
        "model": "opus",
        "reason": "The outline determines report quality. Opus sees the whole simulation holistically and picks the 5-8 questions worth answering.",
    },
    # Stage 5b: routine report sections (summarization, description).
    "report_section_routine": {
        "model": "sonnet",
        "reason": "Standard synthesis from pre-filtered evidence. Sonnet's the sweet spot.",
    },
    # Stage 5c: synthesis sections (executive summary, final prediction).
    "report_section_synthesis": {
        "model": "opus",
        "reason": "Final synthesis connects findings across sections and delivers the prediction. This is the load-bearing output of the whole system.",
    },
    # Stage 5d: pure description sections (what the feed contained, stats).
    "report_section_descriptive": {
        "model": "haiku",
        "reason": "Pure description of pre-computed stats. No judgment needed; haiku is fine and 20x cheaper.",
    },
    # Misc: JSON repair, validation, classification.
    "json_repair": {
        "model": "haiku",
        "reason": "Re-emit valid JSON given invalid JSON plus a schema. Trivial transform.",
    },
    "classification": {
        "model": "haiku",
        "reason": "Single-label classification from a short menu. Haiku's native use case.",
    },
}

RANK = {"haiku": 0, "sonnet": 1, "opus": 2}
BY_RANK = {0: "haiku", 1: "sonnet", 2: "opus"}


@dataclass
class Decision:
    task: str
    signals: dict[str, Any]
    base_model: str
    final_model: str
    adjustments: list[str] = field(default_factory=list)
    reason: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "signals": self.signals,
            "base_model": self.base_model,
            "final_model": self.final_model,
            "adjustments": self.adjustments,
            "reason": self.reason,
        }


def _bump(model: str, delta: int) -> str:
    """Move up or down the rank ladder, clamped."""
    new_rank = max(0, min(2, RANK[model] + delta))
    return BY_RANK[new_rank]


def decide(task: str, signals: dict[str, Any] | None = None) -> Decision:
    """
    Core routing function. Returns a Decision with the final model and the
    reasoning trail, so SKILL.md and logs can audit every choice.
    """
    signals = signals or {}
    base = TASK_BASE.get(task)
    adjustments: list[str] = []

    if base is None:
        base_model = "sonnet"
        reason = f"Task '{task}' not in rubric; defaulting to sonnet."
        adjustments.append("unknown_task_default")
    else:
        base_model = base["model"]
        reason = base["reason"]

    model = base_model

    # --- Upgrade signals ---------------------------------------------------

    # Very large input context → upgrade one tier.
    input_size = signals.get("input_size_tokens")
    if isinstance(input_size, (int, float)) and input_size > 60_000:
        before = model
        model = _bump(model, +1)
        if model != before:
            adjustments.append(f"input_size>{60_000}: {before}→{model}")

    # High stakes (user-marked or task-marked) → upgrade one tier.
    if signals.get("stakes") == "high":
        before = model
        model = _bump(model, +1)
        if model != before:
            adjustments.append(f"stakes=high: {before}→{model}")

    # Per-agent turn overrides: influential agents get Sonnet even though
    # agent_turn defaults to Haiku. We do this by dispatching to the
    # influencer task, but also honoring explicit signals.
    if task == "agent_turn":
        influence = signals.get("influence")
        if influence == "high":
            before = model
            model = "sonnet"
            adjustments.append(f"influence=high: {before}→sonnet (influencer override)")
        # Critical pivot rounds: last round and first round are where
        # narrative direction is set. Upgrade influencers further.
        round_num = signals.get("round")
        total_rounds = signals.get("total_rounds")
        if (
            influence == "high"
            and isinstance(round_num, int)
            and isinstance(total_rounds, int)
            and (round_num == 1 or round_num == total_rounds)
        ):
            before = model
            model = _bump(model, +1)  # sonnet → opus
            if model != before:
                adjustments.append(
                    f"influencer on pivot round {round_num}/{total_rounds}: {before}→{model}"
                )

    # --- Downgrade signals -------------------------------------------------

    # Explicit low-stakes signal → downgrade one tier (but never below haiku).
    if signals.get("stakes") == "low":
        before = model
        model = _bump(model, -1)
        if model != before:
            adjustments.append(f"stakes=low: {before}→{model}")

    # Dry-run / smoke-test signal → clamp to haiku.
    if signals.get("dry_run") is True:
        before = model
        model = "haiku"
        if before != "haiku":
            adjustments.append(f"dry_run=True: {before}→haiku")

    return Decision(
        task=task,
        signals=signals,
        base_model=base_model,
        final_model=model,
        adjustments=adjustments,
        reason=reason,
    )


def choose_model(task: str, signals: dict[str, Any] | None = None) -> str:
    """Thin convenience wrapper — returns just the model name."""
    return decide(task, signals).final_model


def explain(task: str, signals: dict[str, Any] | None = None) -> dict[str, Any]:
    """Returns the full Decision as a dict for logging."""
    return decide(task, signals).to_json()


# ---------------------------------------------------------------------------
# CLI: let SKILL.md shell out to this without importing Python.
# ---------------------------------------------------------------------------

def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="swarmsim model router. Prints the chosen model to stdout."
    )
    parser.add_argument("task", help="Task name from the rubric (e.g. agent_turn)")
    parser.add_argument(
        "signals",
        nargs="?",
        default="{}",
        help="JSON object of signals, e.g. '{\"influence\":\"high\",\"round\":3}'",
    )
    parser.add_argument(
        "--explain",
        action="store_true",
        help="Print the full decision as JSON instead of just the model name.",
    )
    args = parser.parse_args(argv)

    try:
        signals = json.loads(args.signals)
    except json.JSONDecodeError as exc:
        print(f"invalid signals JSON: {exc}", file=sys.stderr)
        return 2

    if args.explain:
        print(json.dumps(explain(args.task, signals), indent=2))
    else:
        print(choose_model(args.task, signals))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
