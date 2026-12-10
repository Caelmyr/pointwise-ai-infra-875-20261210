import random

from .echo_stats.reduction import moments, summarize
from .echo_stats.service import displacement
from .profile import measure


def demo(app, fixture):
    track = app.call("register", fixture["track"])
    cards = [app.call("intake", batch) for batch in fixture["uploads"]]
    evidence = app.call("screen", fixture["plan"])
    order = app.call("plan", fixture["plan"])
    receipt = app.call("traverse", {**fixture["movement"], "order": order["order"]})
    result = app.call("closeout", order)
    return {"track": track, "uploads": cards, "screen": evidence, "plan": order, "receipt": receipt, "closeout": result}


def batch(size):
    return [{"event": f"e-{index}", "position": index % 127, "amplitude": 11 * (index % 5),
             "gain": 1 + index % 3, "useful": index % 11 != 0} for index in range(size)]


def bench(size, trials):
    return measure(size, trials, batch, lambda rows: moments(summarize(rows), 17))


def fuzz(seed, rounds):
    if not 1 <= rounds <= 20_000:
        raise ValueError("invalid number of trials")
    rng = random.Random(seed)
    base = batch(31)
    expected = summarize(base)
    mismatches = 0
    for _ in range(rounds):
        shift = rng.randrange(-2000000, 2000000)
        transformed = [{**row, "position": row["position"] + shift} for row in base]
        rng.shuffle(transformed)
        mismatches += summarize(transformed) != displacement(expected, shift)
    return {"seed": seed, "rounds": rounds, "violations": mismatches}
