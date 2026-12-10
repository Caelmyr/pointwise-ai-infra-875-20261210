#!/usr/bin/env python3
"""Reproducible entry point for the sonicstrip shift handover narrative.

Examples (run from the repository root):

  python3 scripts/shift_handover.py all
  python3 scripts/shift_handover.py main --db var/sonicstrip-handover.sqlite3 \
      --artifacts var/handover-artifacts
  python3 scripts/shift_handover.py pause-start --db var/sonicstrip-pause.sqlite3 \
      --state var/handover-artifacts/pause-state.json
  python3 scripts/shift_handover.py pause-resume --db var/sonicstrip-pause.sqlite3 \
      --state var/handover-artifacts/pause-state.json

The script drives the same Console ledger adapter as
``python3 -m sonicstrip call`` and the HTTP server.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sonicstrip.handover import (  # noqa: E402
    pause_resume,
    pause_start,
    run_main_ledger,
    run_shift,
    write_artifact,
)
from sonicstrip.scan_station.service import Console  # noqa: E402


def print_json(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description="sonicstrip shift handover scenario")
    sub = parser.add_subparsers(dest="command", required=True)

    all_cmd = sub.add_parser("all", help="run main round and pause/resume on separate ledgers")
    all_cmd.add_argument("--main-db", default="var/sonicstrip-handover.sqlite3")
    all_cmd.add_argument("--pause-db", default="var/sonicstrip-pause.sqlite3")
    all_cmd.add_argument("--artifacts", default="var/handover-artifacts")

    main_cmd = sub.add_parser("main", help="investigation, evidence and the complete chosen round")
    main_cmd.add_argument("--db", default="var/sonicstrip-handover.sqlite3")
    main_cmd.add_argument("--artifacts", default="var/handover-artifacts")

    start_cmd = sub.add_parser("pause-start", help="issue the split order and walk only [1,2)")
    start_cmd.add_argument("--db", required=True)
    start_cmd.add_argument("--state", required=True)

    resume_cmd = sub.add_parser("pause-resume", help="reopen the ledger and continue the paused order")
    resume_cmd.add_argument("--db", required=True)
    resume_cmd.add_argument("--state", required=True)

    evidence_cmd = sub.add_parser("evidence", help="print the evidence view for one panel")
    evidence_cmd.add_argument("--db", default="var/sonicstrip.sqlite3")
    evidence_cmd.add_argument("--panel", required=True)
    evidence_cmd.add_argument("--limit", type=int, default=12)

    args = parser.parse_args(argv)

    if args.command == "all":
        report = run_shift(args.main_db, args.pause_db, args.artifacts)
        summary = {
            "main_all_ok": report["main_all_ok"],
            "pause_all_ok": report["pause_all_ok"],
            "main_order": report["main"]["chosen_strategy"]["order"]["order"],
            "pause_order": report["pause"]["order"],
            "artifacts": args.artifacts,
        }
        print_json(summary)
        if not (report["main_all_ok"] and report["pause_all_ok"]):
            return 1
        return 0

    if args.command == "main":
        report = run_main_ledger(args.db)
        write_artifact(Path(args.artifacts) / "main-report.json", report)
        print_json({
            "all_ok": report["all_ok"],
            "manual_order": report["original_manual_round"]["order"],
            "manual_receipt_cells": report["original_manual_round"]["receipt"]["actual_cells"],
            "strategy_order": report["chosen_strategy"]["order"]["order"],
            "complete_closeout": report["complete_round"]["closeout"],
            "artifact": str(Path(args.artifacts) / "main-report.json"),
        })
        return 0 if report["all_ok"] else 1

    if args.command == "pause-start":
        state = pause_start(args.db)
        write_artifact(args.state, state)
        print_json({
            "order": state["order"],
            "first_pass": state["first_receipt"]["pass_id"],
            "first_cells": state["first_receipt"]["actual_cells"],
            "closeout_after_first": state["closeout_after_first"],
            "remainder_after_first": [
                {"leg": item["leg"], "start": item["start"], "stop": item["stop"]}
                for item in state["remainder_after_first"]["remaining"]
            ],
            "state_file": args.state,
        })
        return 0

    if args.command == "pause-resume":
        state = json.loads(Path(args.state).read_text(encoding="utf-8"))
        report = pause_resume(args.db, state["order"])
        out = Path(args.state).with_name("pause-resume.json")
        write_artifact(out, report)
        print_json({
            "all_ok": report["all_ok"],
            "order": report["order"],
            "final_closeout": report["final_closeout"],
            "passes": [(item["pass_id"], item["actual_cells"]) for item in report["pass_book"]["receipts"]],
            "artifact": str(out),
        })
        return 0 if report["all_ok"] else 1

    if args.command == "evidence":
        app = Console(args.db)
        print_json(app.call("evidence", {"panel": args.panel, "limit": args.limit}))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
