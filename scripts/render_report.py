"""
Assemble individual section markdown files into the final report.

Reads sections from runs/<run_id>/report/section_<NN>.md, ordered by the
outline, and writes runs/<run_id>/report/report.md with a title header and
the concatenated sections.

Usage:
    python scripts/render_report.py <run_id>
"""

from __future__ import annotations

import argparse
import sys

from state import die, load_json, paths_for


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    args = parser.parse_args(argv)

    p = paths_for(args.run_id)
    if not p.root.exists():
        die(f"run not found: {args.run_id}")

    outline = load_json(p.report_outline)
    state = load_json(p.state)

    pieces: list[str] = []
    title = outline.get("title", "Simulation Prediction Report")
    pieces.append(f"# {title}\n")
    pieces.append(f"*Run: `{args.run_id}` · Requirement: {state.get('requirement', '')}*\n")
    pieces.append("")

    for section in outline.get("sections", []):
        sid = section["section_id"]
        path = p.report_dir / f"section_{sid:02d}.md"
        if not path.exists():
            pieces.append(f"## {section['title']}\n\n*(section content missing)*\n")
            continue
        body = path.read_text(encoding="utf-8").strip()
        pieces.append(body + "\n")

    p.report_final.parent.mkdir(parents=True, exist_ok=True)
    p.report_final.write_text("\n".join(pieces), encoding="utf-8")
    print(str(p.report_final))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
