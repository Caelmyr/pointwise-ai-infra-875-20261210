from ..storage import field
from .contracts import Window
from .intervals import paths_for_states, subtract, validate


def schedule(request, geometry):
    panel = field(request, "panel")
    track = geometry.read(panel)
    data = field(request, "windows", list)
    intervals = [Window.parse(item) for item in data]
    return validate(track, intervals)


def travel(request, geometry):
    track = geometry.read(field(request, "panel"))
    traversable = paths_for_states(track, {"material", "support"})
    supports = paths_for_states(track, {"support"})
    return {
        "panel": track.panel,
        "traversable": [span.document() for span in traversable],
        "supports": [span.document() for span in supports],
        "physical_span": {"start": track.origin, "stop": track.stop},
    }


def compare_windows(source, done):
    requested = tuple(Window.parse(item) for item in source)
    checked = tuple(Window.parse(item) for item in done)
    remaining = requested
    for interval in checked:
        remaining = subtract(remaining, interval)
    before = sum(item.length for item in requested)
    outstanding = sum(item.length for item in remaining)
    return {
        "planned_cells": before,
        "remaining_cells": outstanding,
        "covered": before - outstanding,
        "remaining": [item.document() for item in remaining],
    }

def compare_routes(request, geometry):
    panel = field(request, "panel")
    operators = field(request, "routes", list)
    if not 1 <= len(operators) <= 16:
        raise ValueError("need between 1 and 16 alternative routes")
    track = geometry.read(panel)
    results = []
    labels = set()
    for choice in operators:
        if not isinstance(choice, dict):
            raise ValueError("route alternatives must be objects")
        name = field(choice, "name")
        if name in labels:
            raise ValueError("route labels must be unique")
        labels.add(name)
        plan = schedule({**choice, "panel": panel}, geometry)
        results.append({
            "name": name,
            **plan.document(),
            "spare_moves": track.max_cells - plan.material - plan.support,
            "spare_entries": track.max_entries - len(plan.windows),
        })
    return {"panel": panel, "routes": results}


def intersect(first, second):
    start = max(first.start, second.start)
    stop = min(first.stop, second.stop)
    if start < stop:
        return Window(start, stop)
    return None


def covered_in_region(region, receipts):
    actual = []
    for receipt in receipts:
        overlap = intersect(region, Window.parse(receipt))
        if overlap is not None:
            actual.append(overlap.document())
    return compare_windows([region.document()], actual)
