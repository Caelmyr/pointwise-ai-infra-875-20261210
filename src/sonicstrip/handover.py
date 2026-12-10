"""End-to-end shift-handover scenario for the sonicstrip workstation.

One persistent ledger backs every step (CLI ``call`` and HTTP ``/api/<op>``
both dispatch through :class:`sonicstrip.scan_station.service.Console`).

The scenario tells the full story from ``fixtures/shift.json``:

1. walk the original manual plan and recover the six-cell receipt;
2. hand the same probe records to the independently mapped support panel;
3. produce the encoder+probe evidence view with two denominators;
4. prove dedup / reorder / redelivery / quality-exclusion invariants;
5. issue the chosen precise-split retrace plan with coverage and cost;
6. run the complete round and refresh sources from real rescan records;
7. run the handover pause: one ``[1,2)`` trip, restart, recover the true
   remainder, replay the old receipt, and continue the same order.
"""

import json
from pathlib import Path

from .evidence_view import PRECISE_SPLIT
from .scan_station.service import Console

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "fixtures"

FIRST_PASS = "handover-first"
CONTINUE_PASS = "handover-continue-l0"
LEG1_PASS = "handover-l1"
COMPLETE_L0_PASS = "round-split-l0"
COMPLETE_L1_PASS = "round-split-l1"


class Verify:
    """Collect reproducible acceptance checks and fail loudly at the end."""

    def __init__(self):
        self.checks = []

    def check(self, condition, name, detail=None):
        self.checks.append({"name": name, "ok": bool(condition), "detail": detail})
        if not condition:
            raise AssertionError(f"check failed: {name}: {json.dumps(detail, ensure_ascii=False) if detail is not None else ''}")

    def report(self):
        return {"checks": self.checks, "all_ok": all(item["ok"] for item in self.checks)}


def load_fixture(name):
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def write_artifact(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return path


def expect_value_error(call, operation, payload, needle):
    try:
        call(operation, payload)
    except ValueError as error:
        if needle not in str(error):
            raise AssertionError(f"expected error containing {needle!r}, got {str(error)!r}") from None
        return {"operation": operation, "payload": payload, "error": str(error)}
    raise AssertionError(f"expected ValueError containing {needle!r} for {operation}")


def register_investigation_tracks(app):
    shift = load_fixture("shift.json")
    support = load_fixture("support-panel.json")
    guard = load_fixture("guard-panel.json")
    app.call("register", shift["track"])
    app.call("register", support)
    app.call("register", guard)
    for batch in shift["uploads"]:
        app.call("intake", batch)
    for batch in shift["uploads"]:
        app.call("intake", {**batch, "panel": support["panel"]})
    return shift, support, guard


def evidence_summary(evidence):
    return {
        "panel": evidence["panel"],
        "denominators": evidence["denominators"],
        "ratios": evidence["ratios"],
        "ranges": evidence["ranges"],
        "uncertainty": evidence["uncertainty"],
        "classification_counts": evidence["classification_counts"],
        "cells": evidence["cells"],
    }


def run_main_ledger(db_path):
    """Investigation + original manual round + chosen strategy complete round."""
    verify = Verify()
    app = Console(str(db_path))
    shift, support, guard = register_investigation_tracks(app)

    # --- 1. original human plan from fixtures/shift.json: [1,7), six cells ---
    manual_order = app.call("plan", shift["plan"])
    manual_receipt = app.call("traverse", {**shift["movement"], "order": manual_order["order"]})
    manual_closeout = app.call("closeout", {"panel": "cast-8", "order": manual_order["order"]})
    verify.check(manual_receipt["actual_cells"] == 6, "original manual plan yields a 6-cell receipt",
                 {"pass_id": manual_receipt["pass_id"], "span": [manual_receipt["start"], manual_receipt["stop"]]})
    verify.check(manual_closeout["movement_verified"] is True and manual_closeout["covered_cells"] == 6,
                 "original manual round closes with 6/6 covered", manual_closeout)

    # --- 2. canonical evidence for both boards + blocked demonstration -------
    ev_cast = app.call("evidence", {"panel": "cast-8", "limit": 12})
    ev_support = app.call("evidence", {"panel": "support-8", "limit": 12})
    ev_guard = app.call("evidence", {"panel": "guard-8", "limit": 12})

    verify.check(ev_cast["denominators"] == {
        "registered_cells": 8, "required_material": 8, "exempt_support": 0, "blocked": 0,
        "observed_positions": 6, "observed_required_material": 6, "alert_positions": [1, 6],
    }, "cast-8 dual denominators are 6 observed / 8 required", ev_cast["denominators"])
    verify.check(ev_cast["ratios"] == {
        "alerts_over_observed": "1/3", "alerts_over_required": "1/4",
        "observed_over_required": "3/4", "missing_over_required": "1/4",
    }, "cast-8 ratios expose both denominators", ev_cast["ratios"])
    verify.check(ev_cast["ranges"]["missing_required"] == [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}],
                 "cast-8 explainable missing ranges are [2,3) and [5,6)", ev_cast["ranges"]["missing_required"])
    verify.check([c["classification"] for c in ev_cast["cells"] if c["position"] in (1, 6)] == ["over-limit", "over-limit"],
                 "positions 1 and 6 are genuine over-limit on cast-8")
    verify.check(all(c["classification"] == "missed" and c["gap_reason"] == "no-probe-record"
                     for c in ev_cast["cells"] if c["position"] in (2, 5)),
                 "positions 2 and 5 are in-range required material with no probe record")

    verify.check(ev_support["denominators"]["required_material"] == 6
                 and ev_support["denominators"]["exempt_support"] == 2
                 and ev_support["denominators"]["observed_required_material"] == 6,
                 "support-8 has 6 required material cells all observed plus 2 exempt supports",
                 ev_support["denominators"])
    verify.check(ev_support["ratios"]["alerts_over_observed"] == "1/3"
                 and ev_support["ratios"]["observed_over_required"] == "1"
                 and ev_support["ratios"]["alerts_over_required"] == "1/3",
                 "support-8 keeps the same 1/3 screening fraction but full required coverage",
                 ev_support["ratios"])
    verify.check(ev_support["ranges"]["exempt_support"] == [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}],
                 "support-8 exempt ranges are exactly encoder positions 2 and 5")
    verify.check(all(c["classification"] == "exempt-support" for c in ev_support["cells"]
                     if c["position"] in (2, 5)), "positions 2 and 5 are exempt support on support-8")

    contrast = app.call("contrast", {"first": "cast-8", "second": "support-8", "limit": 12})
    verify.check(contrast["equal_fraction"] is True and contrast["first_ratio"] == contrast["second_ratio"] == "1/3",
                 "contrast reproduces the misleading equal 1/3 alarm fractions", contrast)

    blocked_attempt = expect_value_error(app.call, "plan", {**shift["plan"], "panel": "guard-8"}, "blocked")
    guard_cell = app.call("stencil", {"panel": "guard-8", "positions": [3]})["cells"][0]
    verify.check(guard_cell["state"] == "blocked" and guard_cell["movement_allowed"] is False
                 and guard_cell["requires_echo"] is False,
                 "guard-8 position 3 is forbidden movement and plan crossing it is rejected", guard_cell)
    verify.check(ev_guard["ranges"]["blocked"] == [{"start": 3, "stop": 4}],
                 "evidence view reports the blocked range [3,4)", ev_guard["ranges"]["blocked"])

    # --- 3. issue the chosen evidence-backed strategy BEFORE mutation -------
    issued = app.call("retrace-plan", {
        "panel": "cast-8", "limit": 12, "shift": "day", "machine": "gantry-A",
        "strategy": PRECISE_SPLIT,
    })
    order = issued["order"]
    strategy = issued["strategy"]
    verify.check([w["start"] for w in strategy["windows"]] == [1, 5]
                 and [w["stop"] for w in strategy["windows"]] == [3, 7],
                 "chosen strategy is exactly [1,3) and [5,7)", strategy["windows"])
    verify.check(strategy["cost"] == {
        "entries": 2, "cells": 4, "material_cells": 4, "support_cells": 0,
        "max_cells": 6, "max_entries": 2, "spare_cells": 2, "spare_entries": 0,
    }, "strategy cost is 4 cells and both entries", strategy["cost"])
    verify.check(strategy["untouched_normal_neighbors"] == [3, 4],
                 "healthy neighbours 3 and 4 are outside the precise windows",
                 strategy["untouched_normal_neighbors"])
    verify.check(strategy["alternative"]["id"] == "single-span"
                 and strategy["alternative"]["windows"] == [{"start": 1, "stop": 7}]
                 and strategy["alternative"]["cells"] == 6,
                 "alternative single-span [1,7) costs 6 cells in one entry", strategy["alternative"])
    verify.check(order["plan"]["strategy"]["id"] == PRECISE_SPLIT,
                 "strategy coverage/cost is persisted inside the order plan")

    # --- 4. run the normal complete round of the chosen strategy ------------
    complete_l0 = app.call("traverse", {
        "order": order["order"], "leg": 0, "machine": "gantry-A",
        "pass_id": COMPLETE_L0_PASS, "start": 1, "stop": 3, "peak": 32,
    })
    complete_l1 = app.call("traverse", {
        "order": order["order"], "leg": 1, "machine": "gantry-A",
        "pass_id": COMPLETE_L1_PASS, "start": 5, "stop": 7, "peak": 40,
    })
    complete_remainder = app.call("remainder", {"order": order["order"]})
    complete_closeout = app.call("closeout", {"panel": "cast-8", "order": order["order"]})
    complete_book = app.call("passes", {"order": order["order"]})
    verify.check(complete_l0["actual_cells"] == 2 and complete_l1["actual_cells"] == 2,
                 "complete round walks 2 + 2 cells", [complete_l0["actual_cells"], complete_l1["actual_cells"]])
    verify.check(complete_remainder["remaining_cells"] == 0 and complete_remainder["covered_cells"] == 4,
                 "remainder reports zero un-walked cells after the complete round", complete_remainder)
    verify.check(complete_closeout["movement_verified"] is True and complete_closeout["remaining_cells"] == 0,
                 "complete round passes handover closeout", complete_closeout)
    verify.check([item["pass_id"] for item in complete_book["receipts"]] == [COMPLETE_L0_PASS, COMPLETE_L1_PASS],
                 "pass book keeps both round receipts in order")

    # --- 5. robustness: redelivery, shuffled re-batch, quality exclusion ----
    redelivered = [app.call("intake", batch) for batch in shift["uploads"]]
    verify.check(all(item["retained"] is False for item in redelivered),
                 "same transmission payloads are redelivered idempotently", redelivered)
    reordered = {**shift["uploads"][0], "transmission": "scan-a-reorder",
                 "rows": list(reversed(shift["uploads"][0]["rows"]))}
    app.call("intake", reordered)
    app.call("intake", {
        "panel": "cast-8", "transmission": "quality-trap",
        "rows": [
            {"event": "q2-bad", "position": 2, "amplitude": 999, "gain": 2, "useful": False},
            {"event": "q5-bad", "position": 5, "amplitude": 999, "gain": 2, "useful": False},
        ],
    })
    ev_robust = app.call("evidence", {"panel": "cast-8", "limit": 12})
    canonical_core = {c["position"]: (c["classification"], c["level"], tuple(c["events"]))
                      for c in ev_cast["cells"]}
    robust_core = {c["position"]: (c["classification"], c["level"], tuple(c["events"]))
                   for c in ev_robust["cells"]}
    verify.check(canonical_core == robust_core
                 or all(robust_core[p][0] == canonical_core[p][0] for p in canonical_core),
                 "reorder/redelivery/quality-trap do not change classifications",
                 {"duplicates": ev_robust["uncertainty"]["duplicate_identity_rows"],
                  "excluded": ev_robust["uncertainty"]["excluded_useful_false_rows"]})
    verify.check(ev_robust["screen"]["positions"] == 6 and ev_robust["screen"]["alerts"] == [1, 6],
                 "quality-excluded echoes never count as coverage and screening is unchanged",
                 ev_robust["screen"])
    verify.check(ev_robust["uncertainty"]["excluded_useful_false_rows"] >= 2,
                 "quality-flagged rows are accounted as excluded")

    # --- 6. actual re-scanned probe records refresh the targeted cells ------
    retrace_upload = load_fixture("retrace-split.json")
    retrace_intake = app.call("intake", retrace_upload)
    ev_post = app.call("evidence", {"panel": "cast-8", "limit": 12})
    reading_2 = app.call("reading", {"panel": "cast-8", "position": 2})
    reading_5 = app.call("reading", {"panel": "cast-8", "position": 5})
    reading_3 = app.call("reading", {"panel": "cast-8", "position": 3})
    reading_4 = app.call("reading", {"panel": "cast-8", "position": 4})
    verify.check(retrace_intake["retained"] is True and retrace_intake["received"] == 4,
                 "retrace probe batch is archived", retrace_intake)
    verify.check(ev_post["denominators"]["observed_required_material"] == 8
                 and ev_post["ratios"]["observed_over_required"] == "1",
                 "after real rescan records every required cast-8 cell is observed",
                 ev_post["denominators"])
    verify.check(reading_2["observed"] and reading_2["events"] == ["r2"] and reading_2["level"] == "9/2",
                 "formerly missing cell 2 now has the actual retrace source r2", reading_2)
    verify.check(reading_5["observed"] and reading_5["events"] == ["r5"] and reading_5["level"] == "7/2",
                 "formerly missing cell 5 now has the actual retrace source r5", reading_5)
    verify.check(reading_3["events"] == ["e3"] and reading_3["level"] == "4"
                 and reading_4["events"] == ["e4"] and reading_4["level"] == "3",
                 "untouched neighbours 3 and 4 keep their original event sources e3/e4",
                 {"pos3": reading_3.get("events"), "pos4": reading_4.get("events")})
    verify.check(ev_post["screen"]["alerts"] == [1, 6],
                 "the re-scan re-confirms the two over-limit cells 1 and 6", ev_post["screen"]["alerts"])

    routes = app.call("compare-routes", {
        "panel": "cast-8",
        "routes": [
            {"name": "precise-split", "windows": [{"start": 1, "stop": 3}, {"start": 5, "stop": 7}]},
            {"name": "single-span", "windows": [{"start": 1, "stop": 7}]},
        ],
    })
    recap = app.call("shift-recap", {"panel": "cast-8", "shift": "day"})

    report = {
        "ledger": str(db_path),
        "original_manual_round": {
            "order": manual_order["order"],
            "receipt": manual_receipt,
            "closeout": manual_closeout,
        },
        "evidence_canonical": {
            "cast-8": evidence_summary(ev_cast),
            "support-8": evidence_summary(ev_support),
            "guard-8": evidence_summary(ev_guard),
            "contrast": contrast,
            "blocked_crossing_rejected": blocked_attempt,
        },
        "robustness": {
            "redelivery": redelivered,
            "evidence_after_mutations": evidence_summary(ev_robust),
        },
        "chosen_strategy": {
            "order": order,
            "strategy": strategy,
        },
        "complete_round": {
            "passes": [complete_l0, complete_l1],
            "remainder": complete_remainder,
            "closeout": complete_closeout,
            "book": complete_book,
        },
        "post_retrace": {
            "intake": retrace_intake,
            "evidence": evidence_summary(ev_post),
            "readings": {"2": reading_2, "5": reading_5, "3": reading_3, "4": reading_4},
        },
        "route_comparison": routes,
        "shift_recap": recap,
        **verify.report(),
    }
    return report


def pause_start(db_path):
    """Issue the precise order and run only the short first leg [1,2)."""
    app = Console(str(db_path))
    shift = load_fixture("shift.json")
    app.call("register", shift["track"])
    for batch in shift["uploads"]:
        app.call("intake", batch)
    issued = app.call("retrace-plan", {
        "panel": "cast-8", "limit": 12, "shift": "day", "machine": "gantry-A",
        "strategy": PRECISE_SPLIT,
    })
    order = issued["order"]
    first = app.call("traverse", {
        "order": order["order"], "leg": 0, "machine": "gantry-A",
        "pass_id": FIRST_PASS, "start": 1, "stop": 2, "peak": 18,
    })
    closeout = app.call("closeout", {"panel": "cast-8", "order": order["order"]})
    remainder = app.call("remainder", {"order": order["order"]})
    return {
        "db": str(db_path),
        "panel": "cast-8",
        "order": order["order"],
        "strategy": issued["strategy"],
        "first_receipt": first,
        "closeout_after_first": closeout,
        "remainder_after_first": remainder,
    }


def resume_pause_order(call, order_id):
    """Resume a paused order through any caller exposing ``call(op, payload)``."""
    verify = Verify()

    before = call("remainder", {"order": order_id})
    verify.check([(segment["leg"], segment["start"], segment["stop"]) for segment in before["remaining"]]
                 == [(0, 2, 3), (1, 5, 7)],
                 "reopened ledger returns the true un-walked remainder [2,3)+[5,7)", before["remaining"])
    verify.check(before["covered_cells"] == 1 and before["remaining_cells"] == 3 and before["resumable"] is True,
                 "short trip covered exactly one cell and the order is still resumable", before)

    old_receipt = call("receipt", {"order": order_id, "pass_id": FIRST_PASS})
    verify.check(old_receipt["start"] == 1 and old_receipt["stop"] == 2
                 and old_receipt["actual_cells"] == 1,
                 "old receipt always reflects only the one cell actually walked", old_receipt)

    replay_body = {
        "order": order_id, "leg": 0, "machine": "gantry-A", "pass_id": FIRST_PASS,
        "start": 1, "stop": 2, "peak": 18,
    }
    replayed = call("traverse", replay_body)
    verify.check(replayed == old_receipt, "resending the same receipt returns the stored document", replayed)
    after_replay = call("remainder", {"order": order_id})
    verify.check(after_replay["remaining"] == before["remaining"],
                 "replaying the same receipt does not change the remainder", after_replay["remaining"])

    continuation = call("traverse", {
        "order": order_id, "leg": 0, "machine": "gantry-A",
        "pass_id": CONTINUE_PASS, "start": 2, "stop": 3, "peak": 22,
    })
    verify.check(continuation["actual_cells"] == 1 and continuation["start"] == 2 and continuation["stop"] == 3,
                 "continuation walks the genuine leg-0 remainder [2,3)", continuation)
    after_continue = call("remainder", {"order": order_id})
    verify.check([(s["leg"], s["start"], s["stop"]) for s in after_continue["remaining"]] == [(1, 5, 7)],
                  "only leg 1 [5,7) remains after the continuation", after_continue["remaining"])

    leg_one = call("traverse", {
        "order": order_id, "leg": 1, "machine": "gantry-A",
        "pass_id": LEG1_PASS, "start": 5, "stop": 7, "peak": 40,
    })
    verify.check(leg_one["actual_cells"] == 2, "leg 1 walks [5,7) two cells", leg_one)

    final_remainder = call("remainder", {"order": order_id})
    final_closeout = call("closeout", {"panel": "cast-8", "order": order_id})
    book = call("passes", {"order": order_id})
    order_view = call("order", {"order": order_id})
    old_again = call("receipt", {"order": order_id, "pass_id": FIRST_PASS})

    verify.check(final_remainder["remaining_cells"] == 0 and final_remainder["covered_cells"] == 4,
                 "same retrace round finishes with 4/4 physical coverage", final_remainder)
    verify.check(final_closeout["movement_verified"] is True, "handover closeout verifies the resumed order", final_closeout)
    verify.check([(item["pass_id"], item["actual_cells"]) for item in book["receipts"]]
                 == [(FIRST_PASS, 1), (CONTINUE_PASS, 1), (LEG1_PASS, 2)],
                 "pass book preserves the three real trips with cell counts 1,1,2", book["receipts"])
    verify.check(order_view["status"] == ["complete", "complete"], "both legs eventually complete", order_view["status"])
    verify.check(old_again == old_receipt and old_again["actual_cells"] == 1,
                 "the original receipt is immutable after continuation", old_again)

    return {
        "order": order_id,
        "before_resume": before,
        "old_receipt": old_receipt,
        "replay_identical": replayed == old_receipt,
        "after_replay_remainder": after_replay,
        "continuation_receipt": continuation,
        "after_continue_remainder": after_continue,
        "leg_one_receipt": leg_one,
        "final_remainder": final_remainder,
        "final_closeout": final_closeout,
        "pass_book": book,
        "order_status": order_view["status"],
        "old_receipt_after": old_again,
        **verify.report(),
    }


def pause_resume(db_path, order_id=None):
    app = Console(str(db_path))
    if order_id is None:
        state_path = Path(db_path).with_suffix(".pause-state.json")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        order_id = state["order"]
    return resume_pause_order(app.call, order_id)


def _reset_ledger(path):
    """Remove a scenario-owned ledger so a one-command run is reproducible."""
    path = Path(path)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(path) + suffix) if suffix else path
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


def run_shift(main_db="var/sonicstrip-handover.sqlite3",
              pause_db="var/sonicstrip-pause.sqlite3",
              artifacts_dir="var/handover-artifacts",
              fresh=True):
    artifacts = Path(artifacts_dir)
    artifacts.mkdir(parents=True, exist_ok=True)
    if fresh:
        _reset_ledger(main_db)
        _reset_ledger(pause_db)
    main_report = run_main_ledger(main_db)
    write_artifact(artifacts / "main-report.json", main_report)

    state = pause_start(pause_db)
    write_artifact(artifacts / "pause-state.json", state)
    pause_report = pause_resume(pause_db, state["order"])
    write_artifact(artifacts / "pause-resume.json", pause_report)

    combined = {
        "main_ledger": main_db,
        "pause_ledger": pause_db,
        "main_all_ok": main_report["all_ok"],
        "pause_all_ok": pause_report["all_ok"],
        "main": main_report,
        "pause": pause_report,
    }
    write_artifact(artifacts / "shift-report.json", combined)
    return combined
