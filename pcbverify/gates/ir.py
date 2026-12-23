"""A small, diffable description of a board, and typed patches to it.

  ir read board.kicad_pcb -o board.ir.json      ir check board.ir.json
  ir apply board.ir.json patch.json -o new.ir.json

A patch is {"base": <sha256 of the IR>, "why": "...", "ops": [...]}. It is applied whole or not at all.
"""
import argparse
import copy
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from ..kicad import read_board
from ..kicad_cli import copy_project, find_cli
from ..sexpr import parse
from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, main, fields, part_number

NUM, STR, LIST = (int, float), str, list
CLASS_FIELDS = {"track_width": NUM, "clearance": NUM, "via_diameter": NUM, "via_drill": NUM, "diff_pair_width": NUM,
                "diff_pair_gap": NUM, "impedance_ohm": NUM, "reference_layer": STR}
STACK_FIELDS = {"thickness": NUM, "epsilon_r": NUM, "loss_tangent": NUM, "material": STR}
OPS = {   # op -> (required fields, optional fields)
    "set_net_class": ({"name": STR, "fields": dict}, {}),
    "assign_net_class": ({"class": STR, "nets": LIST}, {}),
    "set_stackup_layer": ({"layer": STR, "fields": dict}, {}),
    "set_reference_plane": ({"layer": STR, "net": STR}, {}),
    "add_keepout": ({"name": STR, "layers": LIST, "polygon": LIST, "forbid": LIST}, {}),
    "connect_pin": ({"pin": STR, "net": STR}, {}),
    "disconnect_pin": ({"pin": STR, "no_connect": bool}, {}),
    "set_footprint": ({"ref": STR, "footprint": STR, "pads": LIST}, {}),
}


def digest(ir):
    return hashlib.sha256(json.dumps(ir, sort_keys=True).encode()).hexdigest()


def schematic_pins(pcb):
    """{ref: {pin: net}} from the schematic, or None if there is no schematic or no kicad-cli."""
    cli, sch = find_cli(), Path(pcb).with_suffix(".kicad_sch")
    if not cli or not sch.exists():
        return None
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        s = copy_project(pcb, d).with_suffix(".kicad_sch")
        out = Path(d, "n.net")
        p = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(s)],
                           capture_output=True, text=True, timeout=120)
        if not out.exists():
            raise Refused(f"KiCad could not export the netlist: {p.stderr[-200:]}")
        pins = {}
        for n in parse(out.read_text(encoding="utf-8")).get("nets").all("net"):
            for x in n.all("node"):
                pins.setdefault(x.value("ref"), {})[x.value("pin")] = n.value("name")
        return pins


def build(pcb):
    b = read_board(pcb)
    root = parse(b.text)
    setup = root.get("setup")
    stack = setup.get("stackup") if setup is not None else None
    layers = []
    for l in (stack.all("layer") if stack is not None else []):
        row = {"name": l[1], "type": l.value("type", "")}
        for k in ("thickness", "epsilon_r", "loss_tangent"):
            if l.get(k) is not None:
                row[k] = float(l.value(k))
        if l.get("material") is not None:
            row["material"] = l.value("material")
        layers.append(row)
    pins, parts = {}, {}
    for f in root.all("footprint"):
        ref = fields(f).get("Reference", "?")
        pads = []
        for p in f.all("pad"):
            if p[2] == "np_thru_hole" or not p[1]:
                continue
            pads.append(p[1])
            net = p.get("net")
            pins[f"{ref}.{p[1]}"] = {"net": net[-1] if net is not None and len(net) > 1 else "", "type": p.value("pintype", "")}
        parts[ref] = {"value": b.parts.get(ref, ""), "footprint": f[1], "pads": sorted(set(pads)),
                      "mpn": part_number(f)}
    classes, assigned = {}, {}
    pro = Path(pcb).with_suffix(".kicad_pro")
    if pro.exists():
        ns = json.loads(pro.read_text(encoding="utf-8")).get("net_settings", {})
        for c in ns.get("classes", []):
            classes[c["name"]] = {k: c[k] for k in CLASS_FIELDS if k in c}
        assigned = {n: (c if isinstance(c, str) else c[0]) for n, c in (ns.get("netclass_assignments") or {}).items() if c}
    keepouts = [{"name": z.value("name", ""), "layers": [x for x in (z.get("layers") or z.get("layer") or [])[1:]],
                 "polygon": [[float(q[1]), float(q[2])] for q in z.get("polygon").get("pts").all("xy")],
                 "forbid": [k.name for k in z.get("keepout")[1:] if len(k) > 1 and k[1] == "not_allowed"]}
                for z in root.all("zone") if z.get("keepout") is not None]
    planes = {}
    for f in b.fills:
        a = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(f.pts, f.pts[1:] + f.pts[:1])) / 2)
        planes.setdefault(f.layer, {}).setdefault(f.net, 0)
        planes[f.layer][f.net] += a
    return {"schema": 1, "board": b.path.name, "board_sha256": b.sha256, "stackup": layers, "copper": b.copper,
            "net_classes": classes, "assignments": assigned,
            "reference_planes": {l: max(n, key=n.get) for l, n in planes.items()},
            "poured": {l: sorted(n) for l, n in planes.items()}, "keepouts": keepouts, "parts": parts, "pins": pins,
            "schematic": schematic_pins(pcb)}


def check(ir):
    out = []
    bad = lambda name, where, note: out.append(Check("ir", name, FAIL, where=where, note=note))
    users = {}
    for pin, p in ir["pins"].items():
        if p["net"]:
            users.setdefault(p["net"], set()).add(pin)
    spare = []
    for pin, p in sorted(ir["pins"].items()):
        if "no_connect" in p["type"]:
            continue
        ref, num = pin.split(".", 1)
        if not p["net"] and not p["type"] and num not in (ir["schematic"] or {}).get(ref, {}):
            spare.append(pin)              # for example mounting pads: the symbol has no such pin
        elif not p["net"]:
            bad("Floating pin", pin, "It has no net and is not marked no-connect.")
        elif len(users[p["net"]]) == 1:
            bad("Floating pin", pin, f"It is the only pin on net {p['net']}.")
    if spare:
        out.append(Check("ir", f"{len(spare)} pads with no net and no matching symbol pin", INCONCLUSIVE, where=", ".join(spare[:8]) + (" ..." if len(spare) > 8 else ""),
                         note="Usually mounting or shield pads. Confirm that they may stay unconnected."))
    names = [l["name"] for l in ir["stackup"]]
    missing = []
    for l in ir["stackup"]:
        if l["name"] in ir["copper"]:
            missing += [f"{l['name']} copper thickness"] if not l.get("thickness") else []
        elif l["type"] in ("core", "prepreg"):
            missing += [f"{l['name']} {k}" for k in ("thickness", "epsilon_r", "loss_tangent") if not l.get(k)]
    missing += [f"{c} is not in the stackup" for c in ir["copper"] if c not in names]
    if not missing and len(ir["copper"]) > 1:
        order = ["C" if l["name"] in ir["copper"] else "D" for l in ir["stackup"] if l["name"] in ir["copper"] or l["type"] in ("core", "prepreg")]
        if "CC" in "".join(order):
            missing.append("no dielectric between two copper layers")
    if missing:
        bad("Stackup incomplete", "", "Missing: " + "; ".join(missing) + ".")
    if ir["schematic"] is None:
        out.append(Check("ir", "Footprints against the schematic", NOT_CHECKED, note="No schematic, or kicad-cli was not found."))
    else:
        for ref, pins in sorted(ir["schematic"].items()):
            if ref not in ir["parts"]:
                bad("Part missing from the board", ref, "")
                continue
            lost = sorted(set(pins) - set(ir["parts"][ref]["pads"]))
            if lost:
                bad("Footprint does not match the symbol", ref, f"Pins {', '.join(lost)} have no pad in {ir['parts'][ref]['footprint']}.")
            for n, net in sorted(pins.items()):
                got = ir["pins"].get(f"{ref}.{n}")
                if got and got["net"] != net and not net.startswith("unconnected-"):
                    bad("Board and schematic disagree", f"{ref}.{n}", f"Schematic says {net}, board says {got['net'] or 'no net'}.")
    for name, c in ir["net_classes"].items():
        ref = c.get("reference_layer")
        if c.get("impedance_ohm") and not ref:
            bad("Impedance without a reference plane", name, "A controlled-impedance class needs reference_layer.")
        if ref and ref not in ir["reference_planes"]:
            bad("Reference plane missing", name, f"{ref} has no poured plane.")
    for net, c in ir["assignments"].items():
        if c not in ir["net_classes"]:
            bad("Unknown net class", net, c)
    if not any(c.verdict == FAIL for c in out):
        out.append(Check("ir", "Pins, footprints, stackup and references", PASS))
    return out


def _typed(op):
    if not isinstance(op, dict) or op.get("op") not in OPS:
        raise Refused(f"unknown operation {op.get('op') if isinstance(op, dict) else op!r}. Allowed: {', '.join(OPS)}")
    need, may = OPS[op["op"]]
    for k, t in need.items():
        if k not in op:
            raise Refused(f"{op['op']} needs '{k}'")
        if not isinstance(op[k], t) or (t is NUM and isinstance(op[k], bool)):
            raise Refused(f"{op['op']}: '{k}' has the wrong type")
    extra = set(op) - set(need) - set(may) - {"op"}
    if extra:
        raise Refused(f"{op['op']} does not take {', '.join(sorted(extra))}")
    allowed = {"set_net_class": CLASS_FIELDS, "set_stackup_layer": STACK_FIELDS}.get(op["op"])
    for k, v in (op.get("fields") or {}).items():
        if allowed is not None and k not in allowed:
            raise Refused(f"{op['op']}: unknown field {k}")
        if not isinstance(v, allowed[k]) or isinstance(v, bool) or (allowed[k] is NUM and v <= 0):
            raise Refused(f"{op['op']}: {k} must be a positive number" if allowed[k] is NUM else f"{op['op']}: {k} must be text")


def apply(ir, patch):
    if patch.get("base") != digest(ir):
        raise Refused(f"the patch was made for a different IR. Expected base {digest(ir)}")
    if not patch.get("why") or not patch.get("ops"):
        raise Refused("a patch needs 'why' and at least one entry in 'ops'")
    new = copy.deepcopy(ir)
    for op in patch["ops"]:
        _typed(op)
        k = op["op"]
        if k == "set_net_class":
            new["net_classes"].setdefault(op["name"], {}).update(op["fields"])
        elif k == "assign_net_class":
            nets = {p["net"] for p in new["pins"].values()}
            for n in op["nets"]:
                if n not in nets:
                    raise Refused(f"net {n} does not exist")
                new["assignments"][n] = op["class"]
        elif k == "set_stackup_layer":
            row = next((l for l in new["stackup"] if l["name"] == op["layer"]), None)
            if row is None:
                raise Refused(f"no stackup layer {op['layer']}")
            row.update(op["fields"])
        elif k == "set_reference_plane":
            if op["net"] not in new["poured"].get(op["layer"], []):
                raise Refused(f"{op['net']} is not poured on {op['layer']}")
            new["reference_planes"][op["layer"]] = op["net"]
        elif k == "add_keepout":
            if len(op["polygon"]) < 3 or not set(op["layers"]) <= set(new["copper"]):
                raise Refused("a keepout needs three or more points and existing copper layers")
            new["keepouts"].append({x: op[x] for x in ("name", "layers", "polygon", "forbid")})
        elif k == "set_footprint":
            if op["ref"] not in new["parts"]:
                raise Refused(f"no part {op['ref']}")
            new["parts"][op["ref"]].update(footprint=op["footprint"], pads=sorted(map(str, op["pads"])))
            for pin in [p for p in new["pins"] if p.split(".")[0] == op["ref"] and p.split(".", 1)[1] not in new["parts"][op["ref"]]["pads"]]:
                del new["pins"][pin]
        else:
            if op["pin"] not in new["pins"]:
                raise Refused(f"no pin {op['pin']}")
            pin = new["pins"][op["pin"]]
            if k == "connect_pin":
                pin["net"], pin["type"] = op["net"], pin["type"].replace("+no_connect", "")
                net = op["net"]
            else:
                pin["net"] = net = ""
                pin["type"] = pin["type"] or "disconnected"
                if op["no_connect"] and "no_connect" not in pin["type"]:
                    pin["type"] += "+no_connect"
            ref, num = op["pin"].split(".", 1)
            if new["schematic"] and num in new["schematic"].get(ref, {}):
                new["schematic"][ref][num] = net or f"unconnected-({op['pin']})"
    return new


def compare(a, b, at=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in sorted(set(a) | set(b)) for x in compare(a.get(k), b.get(k), f"{at}/{k}")]
    return [] if a == b else [f"{at}: {json.dumps(a)} -> {json.dumps(b)}"]


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="ir", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("read"); p.add_argument("board"); p.add_argument("-o", required=True)
    p = sub.add_parser("check"); p.add_argument("ir"); p.add_argument("--json")
    p = sub.add_parser("apply"); p.add_argument("ir"); p.add_argument("patch"); p.add_argument("-o", required=True)
    a = ap.parse_args(argv)
    load = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))
    save = lambda ir: Path(a.o).write_text(json.dumps(ir, indent=1, sort_keys=True), encoding="utf-8")
    if a.cmd == "read":
        ir = build(a.board)
        save(ir)
        print(f"Wrote {a.o}. Base for patches: {digest(ir)}")
        return finish(check(ir), "IR")
    ir = load(a.ir)
    if a.cmd == "check":
        return finish(check(ir), "IR", a.json)
    new = apply(ir, load(a.patch))
    was = {(c.name, c.where, c.note) for c in check(ir) if c.verdict == FAIL}
    made = [c for c in check(new) if c.verdict == FAIL and (c.name, c.where, c.note) not in was]
    if made:
        finish(made, "Patch rejected, nothing written")
        return 1
    save(new)
    print(f"Patch applied. New base: {digest(new)}")
    print("\n".join("  " + x for x in compare(ir, new)) or "  no change")
    return finish(check(new), "IR")


if __name__ == "__main__":
    raise SystemExit(main(cli))
