"""Finds the supplies of a board from its circuit. No single name, pin or shape decides: independent clues are added up.

Every rule is written for any board and says why it holds. Its limits are explained in references/rules.md.
"""
import re

from .network import value

SENSE = 0.5               # ohm: at 1 A a larger resistor loses more than half a volt, so it does not sit in a supply
LEAST_COIL = 1e-7         # H: converters use larger coils; smaller ones match antennas
SWITCH_PIN = r"v?(sw|lx|ph|phase)(_?\d{1,2}|_?[a-d]|_?node)?"      # the pin a converter's coil hangs on; SWDIO is none
SUPPLY_PIN = r"v(cc|dd|bus|in|bat|sys|io|ref)\w*|p?v_?in\w*|avdd\w*|dvdd\w*|\+?\d+v\d*|vs|v\+"
CONNECTOR = r"(J|P|X|CN|CON|USB|BT|BAT|TB|K)\d"
GATE = r"(g|b|gate|base)\d?"


def is_(kinds, ref):
    return bool(re.match(rf"({kinds})\d", ref))


def role(f, ref, pin):
    """What KiCad's library says the pin does, or nothing: older boards and Altium files do not have it."""
    return f.b.info[ref].get("roles", {}).get(pin, "")


def nets_of(f, ref):
    return {net for net, _ in f.pins(ref).values() if net}


def pad_on(f, ref, net):
    return next(p for p in f.by_net[net] if p.ref == ref)


def small(f, ref):
    """A net tie, or a resistor for measuring current."""
    k, ohm = value(f.b.parts.get(ref, "")) if is_("R|RS", ref) else (None, None)
    return is_("NT", ref) or ohm is not None and k in ("R", None) and ohm <= SENSE


def returns(f):
    """Ground, and what a net tie or a current-sense resistor joins to it: almost no voltage is lost there, so both sides are the way back."""
    out, todo = set(f.ground), list(f.ground)
    while todo:
        for ref in {p.ref for p in f.by_net.get(todo.pop(), [])}:
            if f.fitted(ref) and small(f, ref):
                new = nets_of(f, ref) - out
                out |= new
                todo += new
    return out


def caps(f, net):
    """Capacitors from a net to ground."""
    return {p.ref for p in f.by_net.get(net, []) if is_("C", p.ref) and f.fitted(p.ref) and nets_of(f, p.ref) & f.back - {net}}


def channel(f, ref):
    """The nets a transistor's current runs between: all but its gate or base. None if the part is no transistor."""
    names = {re.sub(r"\d$", "", name.lower()) for _, name in f.pins(ref).values()}
    if is_("Q", ref) or names >= {"g", "d", "s"} or names >= {"b", "c", "e"}:
        return {net for net, name in f.pins(ref).values() if net and not re.fullmatch(GATE, name, re.I)}
    return None


def diode(f, ref):
    """(anode net, cathode net), or None. Without pin names pad 1 is the cathode, as in KiCad's own libraries."""
    if not is_("D|CR", ref):
        return None
    side = lambda pat, pad: {net for net, name in f.pins(ref).values() if re.fullmatch(pat, name, re.I)} or {f.pins(ref).get(pad, ("",))[0]}
    a, k = side(r"a\d?|anode|\+", "2"), side(r"[kc]\d?|cathode|-", "1")
    return (*a, *k) if len(a) == len(k) == 1 and a != k and "" not in a | k else None


def feeds_chip(f, ref, but):
    """The pad where a chip takes its power: a supply pin by role or name, or the only net with capacitors that is left."""
    held = {net: name for net, name in f.pins(ref).values() if net and net not in f.back | but and caps(f, net)}
    named = [net for n, (net, name) in f.pins(ref).items() if net in held and (role(f, ref, n) == "power_in" or re.fullmatch(SUPPLY_PIN, name, re.I))]
    return pad_on(f, ref, (named or list(held))[0]) if named or len(held) == 1 else None


def converter(f, coil):
    """{sw, in, out} of a converter built around this coil, with the pads where current enters and leaves, or None.

    One end of the coil is switched between two sides, so it has no capacitor to ground, but a transistor or diode to
    ground and another one to a supply. A chip can hold either or both. Every such converter works like that, whatever
    its nets and controller are called."""
    ends, text = nets_of(f, coil), f.b.parts.get(coil, "")
    if len(ends) != 2 or ends & f.back or re.search(r"\d\s?(R|k|Ω|ohms?)(?!\w)", text) or (value(text)[1] or 1) < LEAST_COIL:
        return None
    for sw in ends:
        far, = ends - {sw}
        near = {p.ref for p in f.by_net[sw] if f.fitted(p.ref)}
        if caps(f, sw) or not caps(f, far) or any(re.match(CONNECTOR, r) for r in near):
            continue
        low = high = up = None
        for r in sorted(near):
            d, other = diode(f, r), (channel(f, r) or set()) - {sw, far}
            low = low or other & f.back or d and d[1] == sw and d[0] in f.back
            high = high or next((pad_on(f, r, n) for n in sorted(other - f.back) if caps(f, n)), None)
            up = up or (pad_on(f, r, d[1]) if d and d[0] == sw and d[1] != far and caps(f, d[1]) else None)
        for r in sorted(near):
            if is_("U|IC", r) and nets_of(f, r) & f.back and not (low and high):
                enter = feeds_chip(f, r, {sw, far})
                if enter and not up and (low or any(net == sw and re.fullmatch(SWITCH_PIN, name, re.I) for net, name in f.pins(r).values())):
                    low, high = True, enter
                low = low or up
        if low and high:
            return {"sw": sw, "in": high, "out": pad_on(f, coil, far)}
        if low and up:                                     # the coil hangs on the input, and the diode charges the output: a boost converter
            return {"sw": sw, "in": pad_on(f, coil, far), "out": up}
    return None
