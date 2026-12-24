"""Says whether the app's findings show a planted fault.

`before` are the findings on the unchanged board (`ready.text`), `after` those on the faulty copy.
"""
import math
import re

from pcbverify.checks import FAIL, INCONCLUSIVE, PASS

NEAR = 5.0      # mm from the planted strip
WORSE = 0.10    # a finding the board already had must be this much worse to count
SAME = 1.0      # mm: two findings whose ends lie this close are about the same copper
CURRENT_OFF = 2.0   # times too high or too low: the app's own current for a supply is wrong beyond this

SUITES = {"narrow": ("power", "current"), "thin_path": ("power", "current"), "drop_vias": ("power", "current"),
          "neck_ground": ("power", "current", "layers")}
STRIPS = ("narrow", "thin_path")            # the kinds whose finding can be asked to name the strip
RANK = {FAIL: 2, INCONCLUSIVE: 1}
# the app saying it cannot judge, which catches nothing
CANT = re.compile("is not connected to|is disconnected|has a zone that is not filled|gives no thickness|could not run")
CAPACITY = ": current it can carry"         # the one value where less is worse
NAMED = re.compile(r"(.+?)(?: drop at | voltage drop$| track heating$| via heating$| pour, |: current it can carry$)")
GENERAL = ("Copper thickness", "Power and heat")    # findings about every supply at once
POINT = r"\((-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)\)"


def order(checks):
    """Failures first, then inconclusive ones; within each, furthest past the limit first, no number last."""
    def key(c):
        past = c.value / c.limit if c.value is not None and c.limit else None
        return -RANK[c.verdict], past is None, -(past or 0)

    return sorted((c for c in checks if c.verdict in RANK), key=key)


def cannot_judge(c):
    # whatever stops the solver, it says so in a drop finding that has no number
    if " drop at " in c.name and c.verdict in RANK and (c.value is None or not math.isfinite(c.value)):
        return True
    return bool(CANT.search(c.note))


def mentions(text, word):
    return bool(word) and bool(re.search(r"(?<![\w+/.\-])" + re.escape(word) + r"(?![\w+/\-])", text))


def named_net(c):
    """The supply a finding is named after, or None."""
    m = NAMED.match(c.name)
    return m and m[1]


def about_net(c, net):
    named = named_net(c)
    if named is None:
        return any(mentions(t, net) for t in (c.name, c.where, c.note))
    return named == (net.rsplit("/", 1)[-1] if c.name.endswith(CAPACITY) else net)


def _points(text):
    return [(float(x), float(y)) for x, y in re.findall(POINT, text)]


def _off(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    f = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) if n else 0.0
    return math.dist(p, (a[0] + f * dx, a[1] + f * dy))


def _near(fault, points, stretches=()):
    """Whether a point, or a straight stretch between two points, lies within NEAR of the planted strip."""
    line = fault.detail.get("line") or [fault.xy]
    for a, b in stretches:
        n = int(math.dist(a, b) / 0.5) + 1
        points = points + [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
    return any(_off(p, a, b) <= NEAR for p in points for a, b in zip(line, line[1:] or line))


def _place(fault, text, xy=None):
    stretches = [((float(a), float(b)), (float(c), float(d))) for a, b, c, d in re.findall(POINT + " to " + POINT, text)]
    return _near(fault, _points(text) + ([tuple(xy)] if xy else []), stretches)


def names_strip(fault, c):
    """Whether one part of the finding's place gives the strip's layer and a spot near it."""
    layer = fault.detail["layer"]
    return any((f"on {layer}," in part or f"{layer} at " in part) and _place(fault, part) for part in c.where.split(";"))


def about(fault, c):
    """Right kind and right place."""
    if c.suite not in SUITES[fault.kind]:
        return False
    part = any(mentions(t, r) for r in fault.refs for t in (c.name, c.where, c.note))
    if fault.kind == "neck_ground":             # almost everything names ground, so the net alone says nothing
        return part or _place(fault, c.where, c.xy)
    if named_net(c) is not None and not about_net(c, fault.net):
        return False                            # another supply's finding, though it may name the same part
    return part or about_net(c, fault.net) or _place(fault, c.where, c.xy)


def _same_copper(a, b):
    """For a heating finding: the same kind of item, width and layer, with an end in the same place."""
    return a.where.split(" (")[0] == b.where.split(" (")[0] and any(
        math.dist(p, q) <= SAME for p in _points(a.where) for q in _points(b.where))


def is_new(c, before):
    old = [b for b in before if (b.suite, b.name) == (c.suite, c.name)]
    if c.where.startswith("via at") or " track on " in c.where.split(";")[0] and c.suite == "current":
        old = [b for b in old if _same_copper(b, c)]
    if not old or RANK.get(c.verdict, 0) > max(RANK.get(b.verdict, 0) for b in old):
        return True
    was = [b.value for b in old if b.value is not None]
    if c.value is None or not was:
        return False
    if c.name.endswith(CAPACITY):
        return c.value < min(was) * (1 - WORSE)
    return c.value > max(was) and c.value >= max(was) * (1 + WORSE) - 1e-9


def match(fault, before, after):
    """The findings on the faulty board that show the fault, first as the app would list them."""
    return [c for c in order(after) if about(fault, c) and not cannot_judge(c) and is_new(c, before)]


def result(fault, before, after, told=False):
    """"caught", "flagged", "not checked", "wrongly passed" or "missed". With `told`, a strip must be named to be caught."""
    found = match(fault, before, after)
    if found:
        strip = told and fault.kind in STRIPS
        return "caught" if any(c.verdict == FAIL and (not strip or names_strip(fault, c)) for c in found) else "flagged"
    if any(cannot_judge(c) and (c.name in GENERAL or about(fault, c)) for c in after):
        return "not checked"
    return "wrongly passed" if any(c.verdict == PASS and about(fault, c) for c in after) else "missed"


def stage(fault, rail, after, told=False):
    """Where a case that was not caught got lost, as far as the app's own findings tell."""
    mine = [c for c in after if c.suite in ("power", "current")]
    if any(cannot_judge(c) and c.name in GENERAL for c in after):
        return "not checked"                    # the analysis itself did not run, or could judge no supply at all
    if not told and not any(named_net(c) == rail["net"] and " drop at " in c.name and
                            c.name.rsplit(" drop at ", 1)[1] in {p.split(".")[0] for p in rail["load"]} for c in mine):
        return "supply"                         # nothing filled in, and the app never found this supply or its load
    if any(("not connected" in c.note or "disconnected" in c.note) and about_net(c, rail["net"]) for c in mine):
        return "connect"
    if any(cannot_judge(c) and about(fault, c) for c in after):
        return "not checked"
    amps = [float(a) for c in mine if c.suite == "current" and about_net(c, rail["net"])
            for a in re.findall(r"Carries ([\d.]+) A", c.note)]
    if not told and amps and not rail["amps"] / CURRENT_OFF <= max(amps) <= rail["amps"] * CURRENT_OFF:
        return "current"                        # the supply was found, but not what it carries
    judged = [c for c in mine if about_net(c, fault.net) or about_net(c, rail["net"])]
    there = (lambda c: names_strip(fault, c)) if fault.kind in STRIPS else (lambda c: _place(fault, c.where, c.xy))
    failed = [c for c in judged if c.verdict == FAIL]
    if failed:
        return "unknown" if any(there(c) for c in failed) else "place"
    return "heat" if judged else "unknown"


def place(fault, before, after):
    """The position of the first match among all findings, counted from 1."""
    found = match(fault, before, after)
    return next(i for i, c in enumerate(order(after), 1) if c is found[0]) if found else None


def new_failures(before, after):
    """For a harmless change: every failure the unchanged board did not have."""
    return [c for c in after if c.verdict == FAIL and is_new(c, before)]
