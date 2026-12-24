"""Finds the supplies of a board from its circuit. No single name, pin or shape decides: independent clues are added up.

Every rule is written for any board and says why it holds. Its limits are explained in references/rules.md.
"""
import re

from .network import value

# What each clue counts for. A net with ENOUGH points is a supply, and one with SURE points certainly is.
CLUES = {"output": 3.0, "name": 2.0, "driver": 2.0, "power out": 1.5, "volts": 1.5, "pins": 1.0, "caps": 1.0, "fed": 1.0, "feeds": 1.0, "connector": 1.0, "copper": 0.5, "signal": -1.0}
ENOUGH, SURE = 2.0, 4.0
SENSE = 0.5               # ohm: at 1 A a larger resistor loses more than half a volt, so it does not sit in a supply
LEAST_COIL = 1e-7         # H: converters use larger coils; smaller ones match antennas
SWITCH_PIN = r"v?(sw|lx|ph|phase)(_?\d{1,2}|_?[a-d]|_?node)?"      # the pin a converter's coil hangs on; SWDIO is none
SUPPLY_PIN = r"v_?(cc|dd|bus|in|bat|sys|io|ref)\w*|p?v_?in\w*|avdd\w*|dvdd\w*|\+?\d+v\d*|vs|v\+"
CONNECTOR = "J|P|X|CN|CON|USB|BT|BAT|TB"      # K is a relay
INPUT = r"(^|[_/+.\-(])(v?in\d?|vbus|usb\w*|v?bat\w*|dc_?in|pwr_?in|power_?in|vraw|solar|ac)($|[_/+.\-)])"      # nets that bring power in
OUTPUT = r"out|load|mot|servo|heat|fan|led|pump|valve"                                                        # and nets that take it away
DRIVER_PIN = r"(vm|vmm|vmot|vbb|pvdd|pvcc|vpwr)(_?\w)?"    # where a driver takes the power for a motor or speaker, apart from its logic supply
POWER_OUT = r"[a-d]?(v?out|o)_?([a-dupnvw]?\d?|\d[a-d])[+-]?|[12][ab]"      # and where it gives it: OUT1, AOUT2, OA1, OUTP, 1B
SENSE_PIN = r"(v|vbus|vin|vout)?_?(sense|sns|det)|v?fb|adj|en|pg|pgood"      # whole names of pins that take and give no supply current; VDD_SW or VDD_INT may be a supply
GATE = r"(g|b|gate|base)\d?"


def is_(kinds, ref):
    return bool(re.match(rf"({kinds})\d", ref))


def connector(f, ref):
    """Whether a fitted part leads off the board. X is also the letter of crystals."""
    return is_(CONNECTOR, ref) and f.fitted(ref) and not re.search(r"crystal|oscillator|xtal|tcxo", f'{f.b.info[ref]["lib"]} {f.b.parts.get(ref, "")}', re.I)


def role(f, ref, pin):
    """What KiCad's library says the pin does, or nothing: older boards and Altium files do not have it."""
    return f.b.info[ref].get("roles", {}).get(pin, "")


def takes_power(f, ref, pin):
    """Whether a pin is one a part takes its power from. Its role decides if KiCad's library gives one: a pin called VBUS that is a plain input only measures it."""
    name, kind = f.pins(ref).get(pin, ("", ""))[1], role(f, ref, pin)
    return kind == "power_in" or kind in ("", "passive", "unspecified", "power_out") and bool(re.fullmatch(f"{SUPPLY_PIN}|{DRIVER_PIN}", name, re.I)) and f.named(name) != "signal"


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
    held = {net for net in nets_of(f, ref) - f.back - but if caps(f, net)}
    named = [net for n, (net, _) in f.pins(ref).items() if net in held and takes_power(f, ref, n)]
    return pad_on(f, ref, (named or list(held))[0]) if named or len(held) == 1 else None


def converter(f, coil):
    """{sw, in, out} of a converter built around this coil, with the pads where current enters and leaves, or None.

    One end of the coil is switched between two sides, so it has no capacitor to ground, but a transistor or diode to
    ground and another one to a supply. A chip can hold either or both. Every such converter works like that, whatever
    its nets and controller are called."""
    ends, text = nets_of(f, coil), f.b.parts.get(coil, "")
    if len(ends) != 2 or ends & f.back or re.search(r"\d\s?(R|k|Ω|ohms?)(?!\w)", text) or (value(text)[1] or 1) < LEAST_COIL:
        return None
    for sw in sorted(ends):
        far, = ends - {sw}
        near = {p.ref for p in f.by_net[sw] if f.fitted(p.ref)}
        if caps(f, sw) or not caps(f, far) or any(connector(f, r) for r in near):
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


def drivers(f):
    """{net: (pad, chip, net it takes its power from)} for the power outputs of motor drivers and the like.

    Only a chip that switches real current has a supply pin just for that, so an amplifier or logic chip is left out."""
    out = {}
    for ref in f.b.info:
        if is_("U|IC|M|A", ref) and f.fitted(ref) and ref not in f.regs:
            power = next((net for net, name in f.pins(ref).values() if net and net not in f.back and re.fullmatch(DRIVER_PIN, name, re.I)), None)
            for n, (net, name) in f.pins(ref).items():
                if power and net and net not in f.back | {power} and role(f, ref, n) != "input" and re.fullmatch(POWER_OUT, name, re.I):
                    out.setdefault(net, (f"{ref}.{n}", ref, power))
    return out


def clues(f, net):
    """[(what points to a supply, points)] from the net alone, before asking where its current comes from."""
    ps, out = [p for p in f.by_net[net] if f.fitted(p.ref)], []
    add = lambda text, kind: out.append((text, CLUES[kind]))
    pin = lambda p: f.pins(p.ref).get(p.number, ("", ""))[1]
    if reg := next((r for r, x in f.regs.items() if x["out"] == net), None):
        add(f"output of {reg}", "output")
    if net in f.drivers:
        add(f"power output {f.drivers[net][0]} of a driver", "driver")
    named = f.named(net)
    if named:
        add({"name": "its name", "volts": "a voltage in its name", "signal": "but its name is that of a signal"}[named], named)
    if named != "name" and any(connector(f, p.ref) and re.fullmatch(r"vbus\w*", pin(p), re.I) for p in ps):
        add("a USB connector's VBUS pin", "name")
    made = [p for p in ps if role(f, p.ref, p.number) == "power_out" and not connector(f, p.ref)]
    if made and not reg:
        add(f"{made[0].name} is marked as a power output", "power out")
    users = list(dict.fromkeys(p.ref for p in ps if p not in made and takes_power(f, p.ref, p.number)))
    if users:
        add(f"supply pins of {', '.join(users[:3])}" + (f" and {len(users) - 3} more" if len(users) > 3 else ""), "pins")
    if n := len(caps(f, net)):
        add(f"{n} capacitor{'s' * (n > 1)} to ground", "caps")
    if f.area.get(net, 0) > sum(max(map(area, p.polys), default=0) for p in ps):      # a teardrop is smaller than its pad
        add("poured copper", "copper")
    return out


def area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2


def socket(f, net):
    """The connector pad that most likely carries the power of a net."""
    looks = lambda p: bool(re.search(r"usb|dc|jack|barrel|screw|power|batt|jst", f.b.info[p.ref]["lib"] + f.b.parts[p.ref], re.I))
    return max((p for p in f.by_net[net] if connector(f, p.ref)), key=lambda p: (looks(p), max(map(area, p.polys), default=0)), default=None)


def feeder(f, net, supplies, but):
    """(pad, why, part) that probably feeds a net when nothing better was found. The part is given if it is in series with what comes before."""
    ps = [p for p in f.by_net[net] if f.fitted(p.ref)]
    for p in ps:
        if not connector(f, p.ref) and re.fullmatch(r"(v|sys|p)?_?out\w*|vo|vsys|d\d?", f.pins(p.ref).get(p.number, ("", ""))[1], re.I) and channel(f, p.ref) is None:
            return p.name, f"output pin of {p.ref}", None
    def rank(p):
        other = nets_of(f, p.ref) - {net} - f.back
        return not other & supplies, is_("R", p.ref), value(f.b.parts.get(p.ref, ""))[1] or 0      # from another supply if there is one, and else through the smallest resistor
    c = [p for p in ps if is_("D|F|FB|Q|SW|L|R|JP", p.ref) and (x := nets_of(f, p.ref) - {net} - f.back) and p.ref not in but and (x & supplies or not is_("R|SW", p.ref)) and (not (d := diode(f, p.ref)) or d[1] == net)]
    if c:
        best = min(c, key=rank)
        return best.name, f"{best.ref}, probably the part that feeds it", None if is_("R", best.ref) else best.ref
    p = socket(f, net)
    return (p.name, f"connector {p.ref}", None) if p else (None, "no source was recognised", None)


def always_on(f, ref):
    """A transistor whose gate only goes to ground is never switched. It protects against a reversed supply, so power comes in through it."""
    gates = {net for net, name in f.pins(ref).values() if net and re.fullmatch(GATE, name, re.I)}
    for g in gates - f.back:
        rest = {p.ref for p in f.by_net[g] if p.ref != ref and f.fitted(p.ref)}
        if not all(is_("R|C|D", r) for r in rest) or not any(is_("R", r) and nets_of(f, r) & f.back for r in rest):
            return False
    return bool(gates)


def links(f):
    """{net: [(part, the net on its other side, whether a signal switches it)]} for the parts that pass a supply on.

    What sits in series carries all the current that leaves on its other side, on any board: a fuse, ferrite, coil,
    closed jumper, switch or small resistor both ways, a transistor both ways, a diode only forward."""
    out = {}
    for ref in f.b.info:
        if not f.fitted(ref):
            continue
        d, t, ends, text = diode(f, ref), channel(f, ref), nets_of(f, ref), f'{f.b.info[ref]["lib"]} {f.b.parts.get(ref, "")}'
        if d:
            pairs = [d] if not re.search(r"(?<![a-z])led", text, re.I) else []
        elif t is not None:
            pairs = [(a, b) for a in sorted(t) for b in sorted(t) if a != b]
        elif len(ends) == 2 and (is_("F|FB|L|NT", ref) or small(f, ref) or is_("JP|SW|S", ref) and not re.search(r"open|push|tact|button", text, re.I)):
            pairs = [tuple(ends), tuple(ends)[::-1]]
        elif is_("L|FL", ref) and len(ends) == 4 and len(ends & f.back) == 1 and len(plus := [n for n in ends - f.back if not n.endswith("-")]) == 2:
            pairs = [tuple(plus), tuple(plus)[::-1]]       # a choke in both wires of a supply: one of them ends in ground, and the other wire is left
        else:
            continue
        for a, b in pairs:
            if not {a, b} & f.back:
                out.setdefault(a, []).append((ref, b, t is not None and not always_on(f, ref)))
    switched = {(a, b) for a, x in out.items() for _, b, s in x if s}      # a diode across a switched transistor only catches what a coil sends back
    return {a: [(ref, b, s or (a, b) in switched) for ref, b, s in x] for a, x in out.items()}


def words(rail):
    """How a supply was found and how sure that is, for a person to judge."""
    *most, last = rail["clues"]
    return f"{'Surely' if rail['sure'] == 'sure' else 'Likely'} a supply: {', '.join(most) + ' and ' if most else ''}{last}."


def find(f):
    """{net: {clues, sure, source, source_why, up, through}} of every supply, each after the one that feeds it.

    `up` is the supply it comes from and `through` the part in between."""
    f.drivers = drivers(f)
    known = {x["sw"] for x in f.regs.values()} | {net for r in f.b.info if is_("U|IC", r) for net, name in f.pins(r).values() if re.fullmatch(SWITCH_PIN, name, re.I)}
    skip = lambda n: not n or n in f.back or n in known and not caps(f, n) or n.endswith("-") and n[:-1] + "+" in f.by_net and not caps(f, n)
    own = {n: clues(f, n) for n in f.by_net if not skip(n)}
    inputs = {x["in"] for x in f.regs.values()} | {power for _, _, power in f.drivers.values()}
    inputs &= set(own)
    onward, before = links(f), {}
    for a, x in onward.items():
        for ref, b, switched in x:
            before.setdefault(b, []).append((ref, a, switched))
    first = {}                                             # net -> (source pad, why, the supply before it, the part between them)
    strong = lambda: [n for n in own if n not in first and (n in inputs or sum(w for _, w in own[n]) >= ENOUGH)]

    def enter(n):
        p = socket(f, n)
        first[n] = p.name, f"connector {p.ref}", None, None

    def passes(n, ref, m):
        first[m] = pad_on(f, ref, m).name, f"{ref}, which passes on {n}", n, ref

    def after_(n, m):
        """Whether the current of n went through m before, so that n cannot feed m."""
        seen = set()
        while n and n != m and n not in seen:
            seen.add(n)
            n = first[n][2] if n in first and first[n][2] else next((x["in"] for x in f.regs.values() if x["out"] == n), None)
        return n == m

    def spread():
        todo = list(first)
        while todo:
            n = todo.pop(0)
            for ref, m, _ in onward.get(n, []):
                if m in own and m not in first and not (diode(f, ref) and not caps(f, m)) and not after_(n, m):      # a diode without a capacitor behind it clamps a signal or charges a gate
                    passes(n, ref, m)
                    todo.append(m)

    def trace(n, switches):
        """Against the current, to the nearest connector."""
        came, todo = {n: None}, [n]
        while todo:
            m = todo.pop(0)
            if socket(f, m) and (m in inputs or not re.search(OUTPUT, m, re.I)):
                enter(m)
                while came[m]:
                    ref, down = came[m]
                    passes(m, ref, down)
                    m = down
                return
            for ref, a, switched in before.get(m, []):
                if a in own and a not in came and a not in first and (switches or not switched):
                    came[a] = ref, m
                    todo.append(a)

    def guess(n, but=()):
        """The part that probably feeds n, and behind it the net that is fed in turn, for as far as that goes."""
        pad, why, ref = feeder(f, n, rest - {n}, but)
        first[n] = pad, why, None, None
        back = next((m for r, m, _ in before.get(n, []) if r == ref and m in own and m not in first), None)
        if back and (caps(f, back) or not is_("L", ref) and not diode(f, ref)):      # behind a coil or diode a net without capacitors switches, and is no supply
            guess(back, {*but, ref})
            passes(back, ref, n)

    for r, x in f.regs.items():
        if x["out"] in own:
            first.setdefault(x["out"], (x["source"], f"output of {r}", None, None))
    for n, (pad, ref, power) in f.drivers.items():
        if n in own:
            first.setdefault(n, (pad, f"output of {ref}, which passes on {power}", power if power in own else None, ref))
    for n in strong():
        made = next((p for p in f.by_net[n] if role(f, p.ref, p.number) == "power_out" and f.fitted(p.ref) and not connector(f, p.ref)), None)
        p = socket(f, n)
        if made:
            first[n] = made.name, f"output of {made.ref}", None, None
        elif p and (re.search(INPUT, n, re.I) or role(f, p.ref, p.number) == "power_out"):
            enter(n)
    spread()
    for want in (lambda n: n in inputs, lambda n: True):   # what a converter draws from came in somewhere, so its way in is the surest
        for n in strong():
            if n not in inputs and want(n) and socket(f, n) and not re.search(OUTPUT, n, re.I):
                enter(n)
        spread()
        for switches in (False, True):
            for n in strong():
                if n not in first and want(n):
                    trace(n, switches)
            spread()
    rest = set(strong()) | set(first)
    for n in strong():
        if n not in first:
            guess(n)
            spread()

    after, out = {}, {}
    for m, (_, _, up, _) in first.items():
        after.setdefault(up, []).append(m)

    def judge(n):
        out[n] = None                                      # keeps its place before the supplies it feeds
        got, (pad, why, up, ref) = list(own[n]), first.get(n, (None, "no source was recognised", None, None))
        add = lambda text, kind: got.append((text, CLUES[kind]))
        feeds = [r for r, x in f.regs.items() if x["in"] == n] + [m for m in after.get(n, []) if judge(m)]
        if up:
            add(f"fed from {up} through {ref}", "fed")
        if n in first and (p := socket(f, n)):
            add(f"comes in at {pad}" if why == f"connector {p.ref}" else f"goes to connector {p.ref}", "connector")
        if feeds:
            add(f"feeds {' and '.join(feeds[:2])}" + (f" and {len(feeds) - 2} more" if len(feeds) > 2 else ""), "feeds")
        points, parts = sum(w for _, w in got), {p.ref for p in f.by_net[n] if f.fitted(p.ref) and not is_("C|TP|H|MH", p.ref)}
        if points >= ENOUGH and (len(parts) > 1 or f.named(n) == "name"):      # current that stays at one chip needs no copper across the board
            out[n] = {"clues": [t for t, _ in got], "sure": "sure" if points >= SURE else "likely", "source": pad, "source_why": why, "up": up, "through": ref}
        else:
            del out[n]
        return n in out

    for n in own:
        if n not in first or first[n][2] is None:
            judge(n)
    return out
