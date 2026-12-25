"""The transistor that guards the way in: which way round it sits, and whether its gate survives the input. references/rules.md has the sources."""
import math
import re

from . import parts, supplies
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .parts import KNOWN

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


def behind(f, net):
    """A supply and those it feeds through parts in series, but not through a regulator."""
    out = [net]
    for n in out:
        out += [m for m, r in f.rails.items() if r["up"] == n and m not in out]
    return set(out)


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
        other, ohm = supplies.nets_of(f, r) - {node}, parts.readable(r, f.b.parts.get(r, "")) if supplies.is_("R", r) else None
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
    out, links = [], supplies.links(f)
    for ref in sorted(f.b.info, key=parts.natural):
        names = {name.lower() for _, name in f.pins(ref).values()}
        if not f.fitted(ref) or supplies.channel(f, ref) is None or names & {"b", "base", "e", "emitter", "k", "a"} or not (w := way(f, ref)):
            continue
        t, e, mpn, at = parts.library(f.name[ref], parts.FETS)[1], ends(f, ref), f.name[ref] or "a transistor without a part number", tuple(f.b.info[ref]["at"])
        before, after, supply = w
        high, short = before == supply, lambda n: n.rsplit("/", 1)[-1]
        g = drive(f, ref, e, f.back if high else set(f.rails) - set(e.values())) if e else None
        if g and g["signal"]:                              # a load switch, or a controller that acts as a diode: made to be the other way round, or judged by its controller
            continue
        where = f"{ref} ({mpn}), from {short(before)} to {short(after)}"
        add = lambda name, v, note, fix="", **k: out.append(Check("circuit", f"{ref}: {name}", v, xy=at, where=where, note=note, fix=fix, **k))
        TURN, GATE = "protection against a reversed supply", "gate voltage"
        if not t or not e:
            what = "whether it is P- or N-channel, which pads are gate, drain and source, and its highest gate-to-source voltage" if not t else "which pads are gate, drain and source"
            add(TURN, NOT_CHECKED, f"{mpn} passes on the whole input, but {'it is not in the library' if not t else 'its pads have no clear names'}. Needed from its datasheet: {what}.", f"Compare with its datasheet: its body diode must conduct from {short(before)} to {short(after)}." if high else f"Compare with its datasheet: its body diode must conduct from {short(after)} to {short(before)}.")
            continue
        pads = lambda k: ", ".join(n for n, (net, name) in f.pins(ref).items() if net == e[k] and re.fullmatch(rf"{k}\w*", name, re.I))
        on, off = "ground" if high else short(supply), "the supply" if high else "ground"
        if (t["type"] == "P") != high or g["odd"] or not g["pull"]:
            why = f"A {t['type']}-channel transistor is unusual in the {'supply' if high else 'ground wire'}" if (t["type"] == "P") != high else f"What drives its gate is not clear{' (' + ', '.join(g['odd']) + ')' if g['odd'] else ''}"
            add(TURN, INCONCLUSIVE, f"{why}, so whether it guards against a reversed supply or switches a load cannot be told.", f"If it is meant as protection, connect its gate to {on} through a resistor, and its drain to {short(before)}.")
            continue
        # which way round
        others, inputs = blockers(f, ref, supply), {j for n in f.rails if (j := socket(f, n))}
        doubt = parts.elsewhere(f, after, behind(f, after), links) if high else len(inputs) > 1
        flow = f"Its body diode conducts from {'drain to source' if t['type'] == 'P' else 'source to drain'}"
        wrong = f"{flow}, here from {short(e['d'] if high else e['s'])} to {short(e['s'] if high else e['d'])}, against the normal current. With the supply connected backwards that diode conducts, so the board gets the reversed voltage"
        swap = f"Swap drain and source: drain (pad {pads('d')}) to {short(before)}, source (pad {pads('s')}) to {short(after)}."
        if e["d"] == before:
            add(TURN, PASS, f"{flow}, the way the current normally flows, so a reversed supply is kept out." + (f" That holds for what comes in at {short(before)}, not for power that may enter on the side of {short(after)}." if doubt else ""))
        elif others:
            add(TURN, INCONCLUSIVE, f"{wrong}. {', '.join(others)} in series may block that already, and together they may be a back-to-back pair, which is right.", f"If {ref} alone should protect the board: {swap[0].lower() + swap[1:]}")
        elif g["soft"]:
            add(TURN, INCONCLUSIVE, f"{wrong}. {', '.join(g['soft'])} at its gate may mean that it is only there to switch on slowly, which works this way round, but then nothing here protects against a reversed supply.", f"If it should protect the board: {swap[0].lower() + swap[1:]}")
        elif doubt:
            add(TURN, INCONCLUSIVE, f"{wrong}. But power may also come in on the side of {short(after)}, and for that it would be right.", f"If power comes in at {short(before)}: {swap[0].lower() + swap[1:]}")
        else:
            add(TURN, FAIL, f"It is the wrong way round and protects nothing. {wrong}.", swap)
        # the gate
        rail, top, j = f.rails[supply], t["vgs"], socket(f, supply)
        par = lambda xs: 1 / sum(1 / x for x in xs) if all(xs) else 0.0
        pull = par(g["pull"])
        share = par(g["hold"]) / (par(g["hold"]) + pull) if g["hold"] and pull else 1.0
        volts = rail["volts"] * share if rail["volts"] and rail["grade"] == KNOWN else None
        cc = {net for net, name in f.pins(j).values() if net and re.fullmatch(r"CC[12]?", name, re.I)}
        usb = rail["volts"] == 5 and rail["grade"] == KNOWN and re.search(r"usb", f.b.info[j]["lib"] + f.name[j] + f.b.parts.get(j, ""), re.I) and not any(re.match(r"(U|IC)\d", p.ref) for n in cc for p in f.by_net[n])
        clamps = [(r, right, parts.library(f.name[r], parts.ZENERS)[1]) for r, right in g["clamps"]] if pull else []
        limit = f"{mpn} takes at most {top:g} V between gate and source"
        cure = f"Fit a Zener diode for less than {top:g} V between gate and source, cathode on the side of {off if high else 'the gate'}" + ("" if pull else f", and a resistor between gate and {on}") + "."
        if best := min((z["most"] for _, right, z in clamps if right and z and z["most"] <= top), default=None):
            add(GATE, PASS, f"{limit}, and {', '.join(r for r, *_ in clamps)} holds it at {best:g} V or less, whatever the input.", value=best, limit=top, unit="V")
        elif bad := [r for r, right, _ in clamps if not right]:
            add(GATE, INCONCLUSIVE, f"{limit}. {', '.join(bad)} between them does not clearly have its cathode on the positive side; turned round it conducts at under 1 V and the transistor stays off.", f"Turn {bad[0]} so that its cathode is on the side of {off if high else 'the gate'}.", limit=top, unit="V")
        elif blank := [r for r, _, z in clamps if not z]:
            add(GATE, NOT_CHECKED, f"{limit}. {', '.join(f'{r} ({f.name[r] or f.b.parts.get(r, chr(63))})' for r in blank)} may limit it, but is not in the library. Needed from its datasheet: its highest Zener voltage.", f"Compare that with {top:g} V.", limit=top, unit="V")
        elif volts and volts > top:
            add(GATE, FAIL, f"{limit}, but gets {volts:.3g} V from {short(supply)}{', after the divider at its gate' if share < 1 else ''}. That destroys its gate, and then it no longer protects or no longer conducts.", cure, value=volts, limit=top, unit="V")
        elif usb and USB_MOST * share <= top:
            add(GATE, PASS, f"{limit}, and a USB port gives at most {USB_MOST:g} V.", value=USB_MOST * share, limit=top, unit="V")
        else:
            add(GATE, INCONCLUSIVE if clamps else NOT_CHECKED, f"{limit}" + (f", and {clamps[0][0]} may let through {clamps[0][2]['most']:g} V" if clamps else "") + (f". {short(supply)} has {rail['volts']:g} V by its name" if volts else "") + f". The highest voltage that {short(supply)} can get is not in the design. It must stay below {math.floor(10 * top / share) / 10:g} V, also for a moment.", f"Compare the highest input voltage with that. If it can be higher: {cure[0].lower() + cure[1:]}", value=volts, limit=top, unit="V")
    return out
