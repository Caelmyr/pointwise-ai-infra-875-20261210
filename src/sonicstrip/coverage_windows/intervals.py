from collections import Counter

from .contracts import ValidatedPlan, Window


def validate(track, requested):
    windows = tuple(sorted(requested))
    if not windows or len(windows) > track.max_entries:
        raise ValueError("entry count violates track allowance")
    previous = None
    total = Counter()
    for window in windows:
        if previous is not None and previous.stop > window.start:
            raise ValueError("overlapping rescan windows")
        cells = track.region(window.start, window.stop)
        if "blocked" in cells:
            raise ValueError("rescan crosses a blocked grid cell")
        total.update(cells)
        previous = window
    if sum(total.values()) > track.max_cells:
        raise ValueError("planned travel exceeds cell allowance")
    return ValidatedPlan(track.panel, windows, total["material"], total["support"])


def subtract(source, taken):
    result = []
    for span in source:
        if span.stop <= taken.start or span.start >= taken.stop:
            result.append(span)
            continue
        if span.start < taken.start:
            result.append(Window(span.start, taken.start))
        if span.stop > taken.stop:
            result.append(Window(taken.stop, span.stop))
    return tuple(result)


def paths_for_states(track, valid):
    paths = []
    current = None
    for offset, label in enumerate(track.states):
        position = track.origin + offset
        if label in valid:
            if current is None:
                current = position
        elif current is not None:
            paths.append(Window(current, position))
            current = None
    if current is not None:
        paths.append(Window(current, track.stop))
    return paths
