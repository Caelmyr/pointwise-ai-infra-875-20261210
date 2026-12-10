from ..storage import field
from ..track_map.contracts import number
from .reduction import moments, summarize


def screen(request, source):
    name = field(request, "panel")
    limit = number(request, "limit", 0, 10**10)
    profile = summarize(source.rows(name))
    report = moments(profile, limit)
    return {
        "panel": name,
        "limit": limit,
        "evidence": profile.document(),
        **report,
    }


def displacement(profile, delta):
    from .contracts import Point, Profile

    shifted = []
    for point in profile.points:
        shifted.append(Point(point.position + delta, point.exact, point.count, point.event_ids))
    return Profile(tuple(shifted), profile.conflicts, profile.ignored, profile.duplicates)


def compare(request, source):
    first = screen({**request, "panel": field(request, "first")}, source)
    second = screen({**request, "panel": field(request, "second")}, source)
    original = first["alert_fraction"]
    observed = second["alert_fraction"]
    return {
        "first": first["panel"],
        "second": second["panel"],
        "equal_fraction": original == observed,
        "first_positions": first["positions"],
        "second_positions": second["positions"],
        "first_ratio": original,
        "second_ratio": observed,
    }

def thresholds(request, source):
    panel = field(request, "panel")
    raw_limits = field(request, "limits", list)
    if not 1 <= len(raw_limits) <= 100:
        raise ValueError("need between 1 and 100 thresholds")
    limits = [number({"limit": item}, "limit", 0, 10**10) for item in raw_limits]
    if len(set(limits)) != len(limits):
        raise ValueError("thresholds must be unique")
    profile = summarize(source.rows(panel))
    reports = []
    for limit in sorted(limits):
        reading = moments(profile, limit)
        reports.append({"limit": limit, **reading})
    return {
        "panel": panel,
        "retained_positions": len(profile.points),
        "excluded_events": len(profile.conflicts) + profile.ignored,
        "reports": reports,
    }


def level_at(request, source):
    panel = field(request, "panel")
    position = number(request, "position", -10**8, 10**8 + 3999)
    profile = summarize(source.rows(panel))
    for reading in profile.points:
        if reading.position == position:
            return {"panel": panel, "observed": True, **reading.document()}
    return {
        "panel": panel,
        "position": position,
        "observed": False,
        "count": 0,
        "events": [],
        "level": None,
    }
