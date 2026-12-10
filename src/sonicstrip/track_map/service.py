from collections import Counter

from ..storage import field
from .contracts import Track, number
from .encoder import Encoder


class Geometry:
    def __init__(self, path):
        self.encoder = Encoder(path)

    def register(self, body):
        return self.encoder.save(Track.parse(body))

    def read(self, panel):
        return self.encoder.load(panel)

    def outline(self, body):
        track = self.read(field(body, "panel"))
        start = number(body, "start", track.origin, track.stop)
        stop = number(body, "stop", start, track.stop)
        cells = track.region(start, stop)
        return {
            "panel": track.panel,
            "start": start,
            "stop": stop,
            "grid": list(cells),
            "states": dict(Counter(cells)),
            "traversable": "blocked" not in cells,
        }

    def inventory(self, body):
        if body:
            raise ValueError("track inventory takes an empty request")
        results = []
        for track in self.encoder.list():
            results.append({
                "panel": track.panel,
                "origin": track.origin,
                "stop": track.stop,
                "states": dict(Counter(track.states)),
                "max_cells": track.max_cells,
                "max_entries": track.max_entries,
            })
        return {"tracks": results}

    def stencil(self, body):
        track = self.read(field(body, "panel"))
        asked = field(body, "positions", list)
        if len(asked) > len(track.states):
            raise ValueError("position query exceeds register size")
        if len(set(number({"position": spot}, "position", track.origin, track.stop - 1) for spot in asked)) != len(asked):
            raise ValueError("positions must be unique")
        cells = []
        for spot in asked:
            state = track.region(spot, spot + 1)[0]
            cells.append({
                "position": spot,
                "requires_echo": state == "material",
                "movement_allowed": state != "blocked",
                "state": state,
            })
        return {"panel": track.panel, "cells": cells, "origin": track.origin}

    def capacity(self, body):
        track = self.read(field(body, "panel"))
        inventory = Counter(track.states)
        contiguous = 0
        longest = 0
        for state in track.states:
            if state == "blocked":
                contiguous = 0
            else:
                contiguous += 1
                longest = max(longest, contiguous)
        return {
            "panel": track.panel,
            "required_positions": inventory["material"],
            "support_positions": inventory["support"],
            "blocked_positions": inventory["blocked"],
            "largest_corridor": longest,
            "largest_single_entry": min(longest, track.max_cells),
            "max_entries": track.max_entries,
        }
