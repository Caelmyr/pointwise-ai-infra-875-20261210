from collections import defaultdict
from fractions import Fraction
from statistics import median

from .contracts import Point, Profile


def unique(rows):
    records = {}
    conflicts = set()
    ignored = duplicates = 0
    for row in rows:
        if not row["useful"]:
            ignored += 1
            continue
        key = row["event"]
        if key not in records:
            records[key] = row
        elif records[key] == row:
            duplicates += 1
        else:
            conflicts.add(key)
    for key in conflicts:
        del records[key]
    return records, conflicts, ignored, duplicates


def summarize(rows):
    retained, conflicts, ignored, duplicates = unique(rows)
    grouped = defaultdict(dict)
    for event, row in retained.items():
        normalized = Fraction(row["amplitude"], row["gain"])
        grouped[row["position"]][event] = normalized
    result = []
    for spot, values in sorted(grouped.items()):
        result.append(Point(
            position=spot,
            exact=median(values.values()),
            count=len(values),
            event_ids=tuple(sorted(values)),
        ))
    return Profile(tuple(result), tuple(sorted(conflicts)), ignored, duplicates)


def moments(profile, limit):
    values = [point.exact for point in profile.points]
    excessive = [point.position for point in profile.points if point.exact > limit]
    if values:
        ratio = str(Fraction(len(excessive), len(values)))
    else:
        ratio = None
    return {
        "positions": len(values),
        "alerts": excessive,
        "alert_fraction": ratio,
        "min_level": str(min(values)) if values else None,
        "max_level": str(max(values)) if values else None,
    }
