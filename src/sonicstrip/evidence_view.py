"""Duty-officer evidence view: encoder geometry joined to probe readings.

The encoder map is the authority for what a cell *is* (required material,
exempt support, forbidden blocked).  The echo archive is reduced with the
existing gain-normalisation and event-identity dedup logic, so the view never
invents coverage from quality-excluded or conflicting observations.
"""

from collections import defaultdict
from fractions import Fraction

from .echo_stats.reduction import summarize
from .echo_stats.service import screen as screen_report
from .storage import field
from .track_map.contracts import number
from .coverage_windows.contracts import Window
from .coverage_windows.intervals import subtract, validate


PRECISE_SPLIT = "precise-split"
SINGLE_SPAN = "single-span"
STRATEGIES = (PRECISE_SPLIT, SINGLE_SPAN)

CLASS_OVER_LIMIT = "over-limit"
CLASS_NORMAL = "normal"
CLASS_MISSED = "missed"
CLASS_EXEMPT = "exempt-support"
CLASS_BLOCKED = "blocked"


def ratio(numerator, denominator):
    if not denominator:
        return None
    return str(Fraction(numerator, denominator))


def contiguous_runs(positions):
    """Merge sorted integer positions into half-open [start, stop) runs."""
    runs = []
    for position in sorted(set(positions)):
        if runs and position == runs[-1]["stop"]:
            runs[-1]["stop"] = position + 1
        else:
            runs.append({"start": position, "stop": position + 1})
    return [Window(item["start"], item["stop"]) for item in runs]


def build_evidence(request, geometry, echo):
    panel = field(request, "panel")
    limit = number(request, "limit", 0, 10**10)
    track = geometry.read(panel)

    profile = summarize(echo.rows(panel))
    points = {point.position: point for point in profile.points}
    raw_by_position = defaultdict(list)
    for row in echo.rows(panel):
        raw_by_position[row["position"]].append(row)

    cells = []
    classification_counts = defaultdict(int)
    alert_positions = []
    required_observed = 0
    missed_positions = []
    exempt_positions = []
    blocked_positions = []
    certain_missing = 0
    quality_rejected = 0
    identity_conflict = 0

    for offset, state in enumerate(track.states):
        position = track.origin + offset
        point = points.get(position)
        raw_rows = raw_by_position.get(position, [])
        excluded_rows = sum(1 for row in raw_rows if not row["useful"])
        cell = {
            "position": position,
            "state": state,
            "requires_echo": state == "material",
            "movement_allowed": state != "blocked",
            "observed": point is not None,
            "level": str(point.exact) if point is not None else None,
            "events": list(point.event_ids) if point is not None else [],
            "reading_count": point.count if point is not None else 0,
            "raw_rows": len(raw_rows),
            "excluded_rows": excluded_rows,
            "classification": None,
            "gap_reason": None,
        }

        if state == "blocked":
            cell["classification"] = CLASS_BLOCKED
            blocked_positions.append(position)
        elif state == "support":
            cell["classification"] = CLASS_EXEMPT
            exempt_positions.append(position)
        elif point is not None:
            required_observed += 1
            if point.exact > limit:
                cell["classification"] = CLASS_OVER_LIMIT
                alert_positions.append(position)
            else:
                cell["classification"] = CLASS_NORMAL
        else:
            cell["classification"] = CLASS_MISSED
            missed_positions.append(position)
            useful_rows = [row for row in raw_rows if row["useful"]]
            if not raw_rows:
                cell["gap_reason"] = "no-probe-record"
                certain_missing += 1
            elif not useful_rows:
                cell["gap_reason"] = "quality-excluded"
                quality_rejected += 1
            else:
                cell["gap_reason"] = "event-identity-conflict"
                identity_conflict += 1

        classification_counts[cell["classification"]] += 1
        cells.append(cell)

    required = classification_counts[CLASS_NORMAL] + classification_counts[CLASS_OVER_LIMIT] + classification_counts[CLASS_MISSED]
    exempt = classification_counts[CLASS_EXEMPT]
    blocked = classification_counts[CLASS_BLOCKED]
    observed_total = len(profile.points)
    all_alert_positions = [point.position for point in profile.points if point.exact > limit]

    missing_ranges = [window.document() for window in contiguous_runs(missed_positions)]
    exempt_ranges = [window.document() for window in contiguous_runs(exempt_positions)]
    blocked_ranges = [window.document() for window in contiguous_runs(blocked_positions)]

    screen = screen_report({"panel": panel, "limit": limit}, echo)

    return {
        "panel": panel,
        "limit": limit,
        "encoder": {
            "origin": track.origin,
            "stop": track.stop,
            "registered_cells": len(track.states),
            "max_cells": track.max_cells,
            "max_entries": track.max_entries,
        },
        "denominators": {
            "registered_cells": len(track.states),
            "required_material": required,
            "exempt_support": exempt,
            "blocked": blocked,
            "observed_positions": observed_total,
            "observed_required_material": required_observed,
            "alert_positions": alert_positions,
        },
        "ratios": {
            # Screening denominator: positions with a retained reduced reading.
            "alerts_over_observed": ratio(len(all_alert_positions), observed_total),
            # Applicable-range denominators from the encoder map.
            "alerts_over_required": ratio(len(alert_positions), required),
            "observed_over_required": ratio(required_observed, required),
            "missing_over_required": ratio(len(missed_positions), required),
        },
        "cells": cells,
        "ranges": {
            "missing_required": missing_ranges,
            "exempt_support": exempt_ranges,
            "blocked": blocked_ranges,
            "alert": [{"position": position} for position in alert_positions],
        },
        "uncertainty": {
            "missing_cells": len(missed_positions),
            "definite_missing_no_record": certain_missing,
            "missing_quality_rejected": quality_rejected,
            "missing_identity_conflict": identity_conflict,
            "excluded_useful_false_rows": profile.ignored,
            "duplicate_identity_rows": profile.duplicates,
            "conflicted_event_ids": list(profile.conflicts),
        },
        "classification_counts": dict(classification_counts),
        "screen": screen,
    }


def retrace_targets(evidence):
    """Cells that a retrace must cover: confirmed over-limit plus gaps."""
    return [
        cell["position"]
        for cell in evidence["cells"]
        if cell["classification"] in (CLASS_OVER_LIMIT, CLASS_MISSED)
    ]


def _cost(track, validated):
    total_cells = validated.material + validated.support
    return {
        "entries": len(validated.windows),
        "cells": total_cells,
        "material_cells": validated.material,
        "support_cells": validated.support,
        "max_cells": track.max_cells,
        "max_entries": track.max_entries,
        "spare_cells": track.max_cells - total_cells,
        "spare_entries": track.max_entries - len(validated.windows),
    }


def build_strategy(track, evidence, choice):
    """Derive a budget-valid strategy and its auditable coverage/cost note."""
    if choice == "auto":
        choice = PRECISE_SPLIT
    if choice not in STRATEGIES:
        raise ValueError("strategy must be one of precise-split, single-span, auto")

    targets = retrace_targets(evidence)
    if not targets:
        raise ValueError("evidence has no over-limit or missing required cells; no retrace target")

    alerts = set(evidence["denominators"]["alert_positions"])
    missing = set(_missing_positions(evidence))
    if choice == PRECISE_SPLIT:
        windows = contiguous_runs(targets)
        chosen_id = PRECISE_SPLIT
    else:
        windows = [Window(min(targets), max(targets) + 1)]
        chosen_id = SINGLE_SPAN

    validated = validate(track, windows)

    alternative_id = SINGLE_SPAN if chosen_id == PRECISE_SPLIT else PRECISE_SPLIT
    alternative_target_windows = (
        [Window(min(targets), max(targets) + 1)]
        if alternative_id == SINGLE_SPAN
        else contiguous_runs(targets)
    )
    alternative = {"id": alternative_id}
    try:
        alt_validated = validate(track, alternative_target_windows)
        alternative.update({
            "valid": True,
            "windows": [window.document() for window in alt_validated.windows],
            **_cost(track, alt_validated),
        })
    except ValueError as error:
        alternative.update({"valid": False, "error": str(error)})

    hull = Window(min(targets), max(targets) + 1)
    target_set = set(targets)
    # Healthy (observed, non-alert) cells inside the target hull: the neighbours
    # a broad single span would sweep in addition to the evidenced targets.
    hull_neighbors = sorted(position for position in range(hull.start, hull.stop)
                            if position not in target_set)
    remaining = [hull]
    for window in validated.windows:
        next_remaining = []
        for span in remaining:
            next_remaining.extend(subtract([span], window))
        remaining = next_remaining
    outside_windows = sorted(position for span in remaining for position in range(span.start, span.stop))

    chosen_cells = validated.material + validated.support
    if chosen_id == PRECISE_SPLIT:
        consequence = (
            f"精确分段只重走目标格 {targets}：超限 {sorted(alerts)} 与漏测 "
            f"{sorted(missing)} 各成连续段，共 {chosen_cells} 格、"
            f"{len(validated.windows)} 次进出（用满 max_entries={track.max_entries}）。"
            f"正常邻格 {outside_windows} 不在窗口内，其既有回波来源（事件身份与倍率归一结果）保持不变。"
        )
    else:
        consequence = (
            f"单段一次进出走满 {chosen_cells} 格，覆盖目标 {targets}，"
            f"但会顺带重走正常邻格 {hull_neighbors}；只有把本轮实际重新扫得的回波入库，"
            "才能更新这些邻格的记录来源。"
        )

    meta = {
        "id": chosen_id,
        "label": "精确分段复扫" if chosen_id == PRECISE_SPLIT else "单段整跨复扫",
        "target_positions": targets,
        "covers": {
            "over_limit_positions": sorted(alerts),
            "missing_positions": sorted(missing),
        },
        "windows": [window.document() for window in validated.windows],
        "cost": _cost(track, validated),
        "untouched_normal_neighbors": outside_windows if chosen_id == PRECISE_SPLIT else [],
        "additionally_swept_neighbors": hull_neighbors if chosen_id == SINGLE_SPAN else [],
        "consequence": consequence,
        "alternative": alternative,
        "selection": "precise-split is selected for this shift: it covers every evidenced "
                     "gap/alert with the fewest cells and exactly the allowed entries, and "
                     "never rewrites healthy neighbour records.",
    }
    return validated, meta


def _missing_positions(evidence):
    return [
        cell["position"]
        for cell in evidence["cells"]
        if cell["classification"] == CLASS_MISSED
    ]
