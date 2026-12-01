"""意图/实体规则解析评测。

用法：
    python bench/run_eval.py --parser rules
    python bench/run_eval.py --parser rules --out bench/results_rules.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from goalcal.llm.rules import parse_checkin_answer, parse_with_rules  # noqa: E402

CASES = ROOT / "bench" / "cases_intents.jsonl"


def load_cases() -> list[dict]:
    with CASES.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def check(case: dict, action) -> tuple[bool, list[str]]:
    exp = case["expect"]
    problems: list[str] = []

    if action.intent != exp["intent"]:
        problems.append(f"intent {action.intent} != {exp['intent']}")

    if "start" in exp and action.start is not None:
        want = datetime.fromisoformat(exp["start"]).replace(tzinfo=action.start.tzinfo)
        if abs((action.start - want).total_seconds()) > 90 * 60:
            problems.append(f"start {action.start:%m-%d %H:%M} != {want:%m-%d %H:%M}")
    elif "start" in exp and action.start is None:
        problems.append("start missing")

    if "duration_min" in exp and action.duration_min != exp["duration_min"]:
        problems.append(f"duration {action.duration_min} != {exp['duration_min']}")

    if "window" in exp:
        if action.window is None:
            problems.append("window missing")
        else:
            tzinfo = action.window[0].tzinfo
            want_s = datetime.fromisoformat(exp["window"][0]).replace(tzinfo=tzinfo)
            want_e = datetime.fromisoformat(exp["window"][1]).replace(tzinfo=tzinfo)
            if (
                abs((action.window[0] - want_s).total_seconds()) > 60
                or abs((action.window[1] - want_e).total_seconds()) > 60
            ):
                problems.append(
                    f"window {action.window[0]:%m-%d %H:%M}–{action.window[1]:%H:%M} != {exp['window']}"
                )

    if "deadline" in exp and (action.deadline is None or action.deadline.isoformat() != exp["deadline"]):
        problems.append(f"deadline {action.deadline} != {exp['deadline']}")

    if "state" in exp and action.state != exp["state"]:
        problems.append(f"state {action.state} != {exp['state']}")

    if "checkin_outcome" in exp and action.checkin_outcome != exp["checkin_outcome"]:
        problems.append(f"checkin_outcome {action.checkin_outcome} != {exp['checkin_outcome']}")

    title_needle = exp.get("title_contains")
    if title_needle and title_needle.lower() not in (action.title or "").lower():
        problems.append(f"title '{action.title}' missing '{title_needle}'")

    return (not problems), problems


def run(parser_name: str, cases: list[dict]) -> list[dict]:
    rows = []
    for case in cases:
        now = datetime.fromisoformat(case["now"])
        context = case.get("context")
        action = None
        if context and context.get("expecting") == "checkin":
            action = parse_checkin_answer(case["text"], now)
        if action is None:
            action = parse_with_rules(case["text"], now)
        action = action.normalized(now)
        ok, problems = check(case, action)
        rows.append(
            {
                "id": case["id"],
                "text": case["text"],
                "expected": json.dumps(case["expect"], ensure_ascii=False),
                "got_intent": action.intent,
                "got_start": action.start.isoformat() if action.start else "",
                "got_deadline": action.deadline.isoformat() if action.deadline else "",
                "pass": "PASS" if ok else "FAIL",
                "problems": "; ".join(problems),
            }
        )
    return rows


def summarize(rows: list[dict], parser_name: str) -> None:
    total = len(rows)
    passed = sum(r["pass"] == "PASS" for r in rows)
    print(f"\n[{parser_name}] {passed}/{total} = {passed / total:.1%}")
    fails = [r for r in rows if r["pass"] == "FAIL"]
    for r in fails:
        print(f"  ✗ {r['id']}: {r['text']}  → {r['problems']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", choices=["rules"], default="rules")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    cases = load_cases()
    rows = run(args.parser, cases)
    for r in rows:
        r["parser"] = args.parser
    summarize(rows, args.parser)

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nwritten: {out}")


if __name__ == "__main__":
    main()
