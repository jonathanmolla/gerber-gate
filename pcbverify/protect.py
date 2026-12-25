"""The transistor that guards the way in: which way round it sits, and whether its gate survives the input. references/rules.md has the sources."""
import math
import re

from . import parts, supplies
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .parts import KNOWN

JACK = r"jack|barrel|usb|batt|battery|xt\d\d|power_?in|dc_?in"      # connectors that bring power in, by their name or footprint
KNOWN_KIND = "C|R|RN|RV|RT|D|CR|LED|L|FB|F|FL|Q|U|IC|VR|REG|Y|X|SW|S|K|NT|FID"      # letters of parts through which nothing enters the board
USB_MOST = 5.5            # V: the most a USB port may give without a chip that asks it for more


def ends(f, ref):
    """{"g": net, "d": net, "s": net}, or None if the names of its pads do not say which is which."""
    on = {k[0]: {net for net, name in f.pins(ref).values() if net and re.fullmatch(rf"({k[0]}|{k})\d*", name, re.I)} for k in ("gate", "drain", "source")}
    return {k: min(v) for k, v in on.items()} if all(len(v) == 1 for v in on.values()) and on["d"] != on["s"] else None


def socket(f, net):
    """The connector that a supply comes in through, however many parts in series lie between. None behind a regulator."""
    seen = set()
    while net in f.rails and f.rails[net]["up"] and net not in seen:
        seen.add(net)
        net = f.rails[net]["up"]
    r = f.rails.get(net)
    return r["source"].rsplit(".", 1)[0] if r and r["source"] and r["source_why"].startswith("connector") else None


def reach(f, net, ref):
    """The nets joined to one by anything in series, either way round, except ref, what lies across it and a converter's own switch. An open jumper may be closed."""
    side, stop = [net], f.back | {x["sw"] for x in f.regs.values()}
    pairs = [{a, b} for a, x in supplies.links(f).items() for r, b, _ in x if r != ref and supplies.nets_of(f, r) != supplies.channel(f, ref)]
    for r in f.b.info:
        ohm = parts.readable(r, f.b.parts.get(r, "")) if supplies.is_("R", r) else None
        if f.fitted(r) and (supplies.is_("JP|SW|S|K", r) or ohm is not None and ohm < parts.OPEN_FEED) and len(n := supplies.nets_of(f, r) - f.back) == 2:
            pairs.append(n)
    for n in side:
        side += [m for x in pairs if n in x for m in x - {n} if m not in side and m not in stop]
    return side


def entries(f, nets, ref):
    """What could bring power in on some nets: (sources known by what they are or by the name of their net, everything else that could: other connectors, test points, holes, pads and jumpers).

    A name can make something a source, but never rules it out: MOTOR may be the motor's output or the motor's supply. Pads of parts that are not fitted count too, because a wire can go there."""
    sure, maybe = [r for r, x in f.regs.items() if x["out"] in nets], []
    for r in dict.fromkeys(p.ref for n in nets for p in f.by_net.get(n, []) if p.ref != ref):
        if supplies.is_(KNOWN_KIND, r) and not supplies.connector(f, r) or supplies.channel(f, r) is not None:
            if f.fitted(r) and r not in sure and any(net in nets and supplies.role(f, r, n) == "power_out" for n, (net, _) in f.pins(r).items()):
                maybe.append(r)
        elif supplies.connector(f, r) and (supplies.is_("BT|BAT", r) or re.search(JACK, f'{f.b.info[r]["lib"]} {f.b.parts.get(r, "")}', re.I) or any(re.search(supplies.INPUT, n, re.I) for n, _ in f.pins(r).values() if n in nets)):
            sure.append(r)
        elif not (supplies.is_("JP", r) and supplies.nets_of(f, r) == supplies.channel(f, ref)):      # a jumper across the transistor is a bypass
            maybe.append(r)
    return sure, maybe


def direction(f, ref, before, after, supply, drain):
    """(before, after, the doubt that is left, whether anything was found). It is certain only if one side reaches a recognised source and nothing at all on the other side, up to the first converter, could bring power in."""
    high = before == supply
    a, b = (entries(f, reach(f, n, ref), ref) for n in ((before, after) if high else (supply, after)))
    if not high:                                           # what hangs on both wires of the input lies on the input's side
        on = lambda r: before in supplies.nets_of(f, r)
        others = sorted({j for n in f.rails if (j := socket(f, n)) and j not in a[0] + a[1]})
        a, b = [[r for r in v if on(r)] for v in a], [[r for r in a[0] if r not in f.regs and not on(r)], [r for r in a[1] if not on(r)] + others]
    if a[0] and not b[0] + b[1]:
        return before, after, "", True
    if high and b[0] and not a[0] + a[1]:
        return after, before, "", True
    say = lambda v: " or ".join(sorted(v, key=parts.natural)[:4]) + (f" or {len(v) - 4} more" if len(v) > 4 else "")
    a, b, turned = a[0] + a[1], b[0] + b[1], drain != before
    word = lambda right: f"{ref} is right" if right else f"{ref} is backwards"
    if a and b:
        return before, after, f"Power could come in on both sides of it. If it enters at {say(a)}, {word(not turned)}; if it enters at {say(b)}, {word(turned)}.", True
    return before, after, f"Nothing in the design says whether power comes in at {say(a or b)} or leaves there. If it enters there, {word(turned == bool(b))}.", bool(a or b)


def bypass(f, ref, before, after, forward):
    """Fitted parts that lead around a transistor: links, fuses, coils and small resistors, and diodes that conduct the way a reversed supply drives the current. forward: (anode, cathode) of that way."""
    seen, todo, links = {before: []}, [before], supplies.links(f)
    for n in todo:
        for r in dict.fromkeys(p.ref for p in f.by_net.get(n, []) if p.ref != ref and f.fitted(p.ref)):
            d, on = supplies.diode(f, r), supplies.nets_of(f, r)
            through = d == forward if d else supplies.channel(f, r) is None and any(x == r for x, _, _ in links.get(n, []))
            for m in on - {n} - f.back if through and len(on) == 2 else ():
                if m not in seen:
                    seen[m] = seen[n] + [r]
                    todo.append(m)
    return seen.get(after, [])


def way(f, ref):
    """(net on the input's side, net on the board's side, the supply that comes in) if what enters at a connector passes through this transistor, in the supply or in the ground wire."""
    nets = supplies.channel(f, ref) or set()
    for n in sorted(nets):
        r = f.rails.get(n)
        if r and r["through"] == ref and r["up"] in nets and socket(f, n):
            return r["up"], n, r["up"]
    if len(nets) == 2 and all(f.rails.get(n, {}).get("up", "") is None and socket(f, n) for n in nets):      # a connector on both sides
        before, after = sorted(nets, key=lambda n: (not re.search(supplies.INPUT, n, re.I), n))
        return before, after, before
    for n, r in f.rails.items():
        if n not in nets and not r["up"] and (j := socket(f, n)):
            held = nets & supplies.nets_of(f, j)
            if len(held) == len(nets - held) == 1 and nets - held <= f.ground:
                return *held, *(nets - held), n
    return None


def lone(f, ref, t, e):
    """The same as way() for a transistor that is always on in a supply whose input was not recognised. None for all others, and behind a regulator, where nothing can be reversed."""
    nets = supplies.channel(f, ref) or set()
    if not t or not e or t["type"] != "P" or len(nets) != 2 or nets & f.back or not nets & set(f.rails):
        return None
    g = drive(f, ref, e, f.back)
    if g["signal"] or g["odd"] or not g["pull"] or any(r in f.regs for n in nets for r in entries(f, reach(f, n, ref), ref)[0]):
        return None
    before, after = sorted(nets, key=lambda n: (f.rails.get(n, {}).get("through") == ref, n))
    return before, after, before


def drive(f, ref, e, far):
    """What holds the gate. far: the nets that turn the transistor on. pull and hold: ohms from there and from the source, soft: capacitors, signal: something switches it, odd: what is not understood."""
    x, node, seen = {"pull": [], "hold": [], "clamps": [], "soft": [], "signal": False, "odd": []}, e["g"], {ref}
    while node not in far:
        near = sorted({p.ref for p in f.by_net[node] if f.fitted(p.ref) and not supplies.is_("TP", p.ref)} - seen)
        x["soft"] += [r for r in near if supplies.is_("C", r)]
        near = [r for r in near if not supplies.is_("C", r)]
        onward = supplies.nets_of(f, near[0]) - {node} if len(near) == 1 and supplies.is_("R", near[0]) else ()
        if len(onward) != 1 or onward & (far | set(e.values())):
            break
        seen.add(near[0])                                  # a resistor right at the gate changes nothing, because no current flows there
        node, = onward
    if node in far:
        return {**x, "pull": [0.0]}
    busy = lambda net, but: any(p.ref not in (ref, but) and f.fitted(p.ref) and (parts.active(p.ref, f.b.info[p.ref]) or supplies.is_(f"{supplies.CONNECTOR}|SW|S|JP|K", p.ref)) for p in f.by_net[net])
    for r in near:
        if supplies.channel(f, r) is not None and (ends(f, r) or {}).get("g") == node:      # the other one of a pair hangs on the same gate wire and drives nothing
            continue
        other, ohm = {n for n in supplies.nets_of(f, r) - {node} if any(p.ref != r for p in f.by_net[n])}, parts.readable(r, f.b.parts.get(r, "")) if supplies.is_("R", r) else None
        if ohm is not None and len(other) == 1 and (other <= far or other == {e["s"]}):
            x["pull" if other <= far else "hold"].append(ohm)
        elif supplies.is_("D", r) and other == {e["s"]}:
            x["clamps"].append((r, supplies.diode(f, r) and supplies.diode(f, r)[0] == (node if far == f.back else e["s"])))      # whether its cathode is on the positive side
        elif supplies.is_("R", r) and any(busy(n, r) for n in other - set(e.values())) or parts.active(r, f.b.info[r]) and not supplies.is_("D", r) or supplies.is_(f"{supplies.CONNECTOR}|SW|S|JP|K", r):
            x["signal"] = True
        else:
            x["odd"].append(r)
    return x


def blockers(f, ref, net):
    """Other parts in series with a supply that may already keep a reversed one out: diodes, and transistors that are the right way round or not understood."""
    out, n = [], net
    good = lambda r, up: r != ref and (supplies.diode(f, r) or supplies.channel(f, r) is not None and (not (e := ends(f, r)) or e["d"] == up))
    while n in f.rails and f.rails[n]["through"] and f.rails[n]["through"] not in out:
        out.append(f.rails[n]["through"])
        n = f.rails[n]["up"]
    path = [(f.rails[m]["through"], f.rails[m]["up"]) for m in f.rails if f.rails[m]["through"] in out or f.rails[m]["up"] in (net, *(m for m, r in f.rails.items() if r["through"] == ref))]
    return sorted({r for r, up in path if good(r, up)}, key=parts.natural)


def review(f):
    """Every transistor by itself, so that one that breaks hides no other."""
    return [c for ref in sorted(f.b.info, key=parts.natural) for c in parts.alone(f"{ref}: transistor in the supply", one, f, ref)]


def one(f, ref):
    from .analyse import ERRORS
    out = []
    if f.fitted(ref) and (wrong := f.odd_pads.get(ref)):
        pads, usual = parts.library(f.name[ref], parts.FETS)[1]["pads"], f.b.info[ref]["lib"].startswith("Package_")
        out.append(Check("circuit", f"{ref}: pads of the transistor", FAIL if usual else INCONCLUSIVE, xy=tuple(f.b.info[ref]["at"]), where=f"{ref} ({f.name[ref]})",
                         note=f"Its symbol calls {', '.join(f'pad {n} {name}' for n, name in wrong.items())}, but by its datasheet {', '.join(f'pad {n} is {pads[n]}' for n in wrong)}, so it is not connected as drawn." + ("" if usual else " That holds unless its footprint numbers the pads in its own way."),
                         fix="Use a symbol whose pad numbers match the datasheet, then update the board and its tracks."))
        return out
    names = {name.lower() for _, name in f.pins(ref).values()}
    if not f.fitted(ref) or supplies.channel(f, ref) is None or names & {"b", "base", "e", "emitter", "k", "a"}:
        return out
    t, e, mpn, at = parts.library(f.name[ref], parts.FETS)[1], ends(f, ref), f.name[ref] or "a transistor without a part number", tuple(f.b.info[ref]["at"])
    if not (w := way(f, ref) or lone(f, ref, t, e)):
        return out
    before, after, supply = w
    high, short = before == supply, lambda n: n.rsplit("/", 1)[-1]
    broken = None
    try:
        before, after, doubt, found = direction(f, ref, before, after, supply, e["d"] if e else None)
    except ERRORS as x:                                    # the gate can still be judged
        broken, doubt, found = x, "On which side power comes in could not be worked out.", True
    supply = before if high else supply
    g = drive(f, ref, e, f.back if high else set(f.rails) - set(e.values())) if e else None
    if g and g["signal"]:                              # a load switch, or a controller that acts as a diode: made to be the other way round, or judged by its controller
        return out
    where = f"{ref} ({mpn}), from {short(before)} to {short(after)}"
    add = lambda name, v, note, fix="", **k: out.append(Check("circuit", f"{ref}: {name}", v, xy=at, where=where, note=note, fix=fix, **k))
    TURN, GATE = "protection against a reversed supply", "gate voltage"
    if not t or not e:
        what = "whether it is P- or N-channel, which pads are gate, drain and source, and its highest gate-to-source voltage" if not t else "which pads are gate, drain and source"
        add(TURN, NOT_CHECKED, f"{mpn} passes on the whole input, but {'it is not in the library' if not t else 'its pads have no clear names'}. Needed from its datasheet: {what}.", f"Compare with its datasheet: its body diode must conduct from {short(before)} to {short(after)}." if high else f"Compare with its datasheet: its body diode must conduct from {short(after)} to {short(before)}.")
        return out
    pads = lambda k: ", ".join(n for n, (net, name) in f.pins(ref).items() if net == e[k] and re.fullmatch(rf"{k}\w*", name, re.I))
    on, off = "ground" if high else short(supply), "the supply" if high else "ground"
    if (t["type"] == "P") != high or g["odd"] or not g["pull"]:
        why = f"A {t['type']}-channel transistor is unusual in the {'supply' if high else 'ground wire'}" if (t["type"] == "P") != high else f"What drives its gate is not clear{' (' + ', '.join(g['odd']) + ')' if g['odd'] else ''}"
        add(TURN, INCONCLUSIVE, f"{why}, so whether it guards against a reversed supply or switches a load cannot be told.", f"If it is meant as protection, connect its gate to {on} through a resistor, and its drain to {short(before)}.")
        return out
    sure = "pads" in t

    def way_round():
        if broken:
            raise broken
        others = blockers(f, ref, supply)
        flow = f"Its body diode conducts from {'drain to source' if t['type'] == 'P' else 'source to drain'}"
        wrong = f"{flow}, here from {short(e['d'] if high else e['s'])} to {short(e['s'] if high else e['d'])}, against the normal current. With the supply connected backwards that diode conducts, so the board gets the reversed voltage"
        swap = f"Swap drain and source: drain (pad {pads('d')}) to {short(before)}, source (pad {pads('s')}) to {short(after)}."
        around = bypass(f, ref, before, after, (after, before) if high else (before, after))
        if around:
            add(TURN, INCONCLUSIVE, f"It is bypassed: {', '.join(around)} leads around it, so a reversed supply gets past it whichever way round it sits.", f"Leave out {around[0]} if {ref} should protect the board.")
        elif doubt:
            if not found:
                add(TURN, NOT_CHECKED, "No input found: nothing on either side of it, no connector, battery, test point or hole, could bring power in.", f"Look up where power enters. Its drain (pad {pads('d')}, on {short(e['d'])}) belongs on that side.")
                return []
            add(TURN, INCONCLUSIVE, doubt, "Look at what is connected there on the real board.")
        elif e["d"] == before:
            add(TURN, PASS, f"{flow}, the way the current normally flows, so a reversed supply is kept out.")
        elif others:
            add(TURN, INCONCLUSIVE, f"{wrong}. {', '.join(others)} in series may block that already, and together they may be a back-to-back pair, which is right.", f"If {ref} alone should protect the board: {swap[0].lower() + swap[1:]}")
        elif g["soft"]:
            add(TURN, INCONCLUSIVE, f"{wrong}. {', '.join(g['soft'])} at its gate may mean that it is only there to switch on slowly, which works this way round, but then nothing here protects against a reversed supply.", f"If it should protect the board: {swap[0].lower() + swap[1:]}")
        elif not sure:
            add(TURN, INCONCLUSIVE, f"By the names of its pads it is the wrong way round. {wrong}. But the pad numbers of {mpn} are not in the library.", f"Compare the pads with its datasheet. If the names are right: {swap[0].lower() + swap[1:]}")
        else:
            add(TURN, FAIL, f"It is the wrong way round and protects nothing. {wrong}.", swap)
        return []

    def at_gate():
        rail, top, j = f.rails.get(supply, {"volts": None, "grade": ""}), t["vgs"], socket(f, supply)
        par = lambda xs: 1 / sum(1 / x for x in xs) if all(xs) else 0.0
        pull = par(g["pull"])
        share = par(g["hold"]) / (par(g["hold"]) + pull) if g["hold"] and pull else 1.0
        volts = rail["volts"] * share if rail["volts"] and rail["grade"] == KNOWN else None
        cc = {net for net, name in (f.pins(j).values() if j else ()) if net and re.fullmatch(r"CC[12]?", name, re.I)}
        cc |= {n for c in cc for p in f.by_net[c] if supplies.is_("R", p.ref) for n in supplies.nets_of(f, p.ref) - f.back}      # a chip behind small resistors asks just as well
        usb = j and rail["volts"] == 5 and rail["grade"] == KNOWN and re.search(r"usb", f.b.info[j]["lib"] + f.name[j] + f.b.parts.get(j, ""), re.I) and not any(re.match(r"(U|IC)\d", p.ref) for n in cc for p in f.by_net[n])
        clamps = [(r, right, parts.library(f.name[r], parts.ZENERS)[1]) for r, right in g["clamps"]] if pull else []
        unsure = doubt or ("" if sure else f"The pad numbers of {mpn} are not in the library.")

        def put(name, v, note, fix="", **k):      # the same certainty as above: about the side, and to fail also about the pads
            held = doubt if v == PASS else unsure if v == FAIL else ""
            add(name, INCONCLUSIVE if held else v, f"{note} {held}".strip(), fix or ("Find out where power comes in." if held else ""), **k)

        limit = f"{mpn} takes at most {top:g} V between gate and source"
        cure = f"Fit a Zener diode for less than {top:g} V between gate and source, cathode on the side of {off if high else 'the gate'}" + ("" if pull else f", and a resistor between gate and {on}") + "."
        if best := min((z["most"] for _, right, z in clamps if right and z and z["most"] <= top), default=None):
            put(GATE, PASS, f"{limit}, and {', '.join(r for r, *_ in clamps)} holds it at {best:g} V or less, whatever the input.", value=best, limit=top, unit="V")
        elif bad := [r for r, right, _ in clamps if not right]:
            put(GATE, INCONCLUSIVE, f"{limit}. {', '.join(bad)} between them does not clearly have its cathode on the positive side; turned round it conducts at under 1 V and the transistor stays off.", f"Turn {bad[0]} so that its cathode is on the side of {off if high else 'the gate'}.", limit=top, unit="V")
        elif blank := [r for r, _, z in clamps if not z]:
            put(GATE, NOT_CHECKED, f"{limit}. {', '.join(f'{r} ({f.name[r] or f.b.parts.get(r, chr(63))})' for r in blank)} may limit it, but is not in the library. Needed from its datasheet: its highest Zener voltage.", f"Compare that with {top:g} V.", limit=top, unit="V")
        elif volts and volts > top:
            put(GATE, FAIL, f"{limit}, but gets {volts:.3g} V from {short(supply)}{', after the divider at its gate' if share < 1 else ''}. That destroys its gate, and then it no longer protects or no longer conducts.", cure, value=volts, limit=top, unit="V")
        elif usb and USB_MOST * share <= top:
            put(GATE, PASS, f"{limit}, and a USB port gives at most {USB_MOST:g} V.", value=USB_MOST * share, limit=top, unit="V")
        else:
            put(GATE, INCONCLUSIVE if clamps else NOT_CHECKED, f"{limit}" + (f", and {clamps[0][0]} may let through {clamps[0][2]['most']:g} V" if clamps else "") + (f". {short(supply)} has {rail['volts']:g} V by its name" if volts else "") + f". The highest voltage that {short(supply)} can get is not in the design{'' if j else ', because no connector or battery was recognised as its input'}. It must stay below {math.floor(10 * top / share) / 10:g} V, also for a moment.", f"Compare the highest input voltage with that. If it can be higher: {cure[0].lower() + cure[1:]}", value=volts, limit=top, unit="V")
        return []

    out += parts.alone(f"{ref}: {TURN}", way_round)
    return out + parts.alone(f"{ref}: {GATE}", at_gate) if found else out
