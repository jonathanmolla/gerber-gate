"""Accepts a part only when its facts are quoted from a datasheet that is on disk.

  bom check board.kicad_pcb --parts parts.toml        bom find datasheet.pdf "Thermal Resistance"

parts.toml:
  [[part]]
  refs = ["U1"]
  mpn = "ABC1234-33XY"
  family = "ABC1234"              # as printed in the datasheet, if the full number is not
  kind = "ic"                     # ic, passive, connector, other
  datasheet = "abc1234.pdf"       # relative to this file
  pins = { "1" = "VDD", "2" = "GND" }
  spice = "none"                  # a file, a URL, or "none" after looking
  ibis = "none"
  [[part.fact]]
  name = "theta_ja"               # an ic needs abs_max_supply, theta_ja and max_tj
  value = 113
  unit = "C/W"
  page = 6
  quote = "Thermal Resistance, SOT-23"
"""
import argparse
import re
import shutil
import subprocess
from pathlib import Path

from ..kicad import read_board
from ..sexpr import parse
from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, main, fields, part_number, read_toml

FACTS = {"ic": {"abs_max_supply", "theta_ja", "max_tj"}, "passive": {"rating"}, "connector": {"current_rating"}, "other": set()}


def pages(pdf):
    tool = shutil.which("pdftotext")
    if not tool:
        raise Refused("pdftotext was not found, so quotes cannot be checked. Install poppler")
    p = subprocess.run([tool, "-layout", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, timeout=120)
    if p.returncode:
        raise Refused(f"{Path(pdf).name} could not be read as a PDF")
    return p.stdout.decode("utf-8", errors="replace").split("\f")


squash = lambda s: re.sub(r"[^a-z0-9.+\-/%]", "", s.lower())


def said_by_number(mpn):
    """(kind, value) a part number states, for a few common families. None if unknown."""
    if m := re.match(r"GR[MT]\w{3}\w{2}\w{2}(\d\d)(\d)[A-Z]", mpn):
        return "F", int(m[1]) * 10 ** int(m[2]) * 1e-12
    if m := re.match(r"R[CT]\d{4}[A-Z]{2}-\d\d(\d*)([RKM])(\d*)L?$", mpn):
        return "ohm", float(f"{m[1] or 0}.{m[3] or 0}") * {"R": 1, "K": 1e3, "M": 1e6}[m[2]]
    if m := re.match(r"ERJ-\w{4,5}?(\d{3})(\d)V$", mpn):
        return "ohm", int(m[1]) * 10 ** int(m[2])
    return None


def said_by_value(v):
    m = re.fullmatch(r"\s*(\d*\.?\d+)\s*([pnuµmkKMR]?)(\d*)\s*(F|Ω|ohm|R)?.*", v)
    if not m or not m[1]:
        return None
    x = float(m[1] + ("." + m[3] if m[3] and "." not in m[1] else ""))
    return x * {"": 1, "R": 1, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6}[m[2]]


def board_parts(pcb):
    b, out = read_board(pcb), {}
    for f in parse(b.text).all("footprint"):
        pr = {k.upper(): v for k, v in fields(f).items()}
        attr = f.get("attr")
        if attr is not None and ("exclude_from_bom" in attr or "dnp" in attr):
            continue
        pads = {p[1]: p.value("pinfunction", "") for p in f.all("pad") if p[1]}
        out[pr.get("REFERENCE", "?")] = {"value": pr.get("VALUE", ""), "mpn": part_number(f),
                                         "footprint": f[1], "pads": pads}
    return out


def check(pcb, parts_file):
    have, out = board_parts(pcb), []
    add = lambda name, v, where="", note="", fix="": out.append(Check("bom", name, v, where=where, note=note, fix=fix))
    by, nameless = {}, []
    for ref, p in have.items():
        if p["mpn"]:
            by.setdefault(p["mpn"], {}).setdefault(p["value"], []).append(ref)
        else:
            nameless.append(ref)
    if nameless:
        add(f"{len(nameless)} of {len(have)} parts have no maker's part number", INCONCLUSIVE, ", ".join(sorted(nameless)[:12]) + (" ..." if len(nameless) > 12 else ""),
            "They cannot be checked or ordered with certainty.", "Add an MPN field to each symbol.")
    for mpn, vals in by.items():
        want = said_by_number(mpn)
        for v, refs in vals.items():
            got = said_by_value(v)
            if want and got and abs(got / want[1] - 1) > 0.02:
                add("Value and part number disagree", FAIL, ", ".join(refs), f"The value says {v}, but {mpn} is {want[1]:.4g} {want[0]}.", "Correct whichever one is wrong.")
        # names such as "USB1" and "USB2" on one connector type are labels, not values
        if len({said_by_value(v) for v in vals} - {None}) > 1 and not want:
            add("One part number, several values", FAIL, "; ".join(f"{v}: {', '.join(r)}" for v, r in vals.items()), mpn)
    book = read_toml(parts_file).get("part", []) if parts_file else []
    covered = set()
    for rec in book:
        if {"refs", "mpn", "kind", "datasheet"} - set(rec) or rec["kind"] not in FACTS:
            raise Refused(f"{rec.get('mpn', 'a part')}: needs refs, mpn, kind ({', '.join(FACTS)}) and datasheet")
        name, before = rec["mpn"], len(out)
        for r in rec["refs"]:
            covered.add(r)
            if r not in have:
                add(f"{name}: not on the board", FAIL, r)
            elif have[r]["mpn"] != rec["mpn"]:
                add(f"{name}: the board says something else", FAIL, r, f"Board part number: {have[r]['mpn'] or 'none'}.")
            elif rec["kind"] == "ic":
                pads = {k for k in have[r]["pads"]}
                if set(rec.get("pins", {})) != pads:
                    add(f"{name}: pinout does not cover the footprint", FAIL, r, f"Footprint pads {', '.join(sorted(pads))}; record has {', '.join(sorted(rec.get('pins', {}))) or 'none'}.")
                for k, fn in rec.get("pins", {}).items():
                    sym = re.sub(r"_\w+$", "", have[r]["pads"].get(k, ""))
                    if sym and squash(sym).strip("~") != squash(fn).strip("~"):
                        add(f"{name}: pin {k} name differs", INCONCLUSIVE, r, f"Symbol says {sym}, datasheet record says {fn}.")
        pdf = Path(parts_file).parent / rec["datasheet"]
        if not pdf.exists():
            add(f"{name}: datasheet missing", FAIL, note=f"{rec['datasheet']} is not on disk.")
            continue
        text = pages(pdf)
        tag = rec.get("family", name)
        if not name.upper().startswith(tag.upper()) or len(tag) < 4:
            add(f"{name}: family {tag} is not part of the part number", FAIL)
        if squash(tag) not in squash(" ".join(text)):
            add(f"{name}: wrong datasheet", FAIL, note=f"{tag} does not appear anywhere in {rec['datasheet']}.")
        facts = {f.get("name"): f for f in rec.get("fact", [])}
        for miss in sorted(FACTS[rec["kind"]] - set(facts)):
            add(f"{name}: {miss} not given", FAIL, fix="Quote it from the datasheet, or leave the part unaccepted.")
        for n, f in facts.items():
            if {"value", "page", "quote"} - set(f):
                add(f"{name}: {n} has no source", FAIL, note="Each fact needs value, page and quote.")
                continue
            pg = text[f["page"] - 1] if 0 < f["page"] <= len(text) else ""
            lines = pg.splitlines()
            q = squash(f["quote"])
            at = [i for i in range(len(lines)) if len(q) >= 6 and q in squash(" ".join(lines[i:i + 3]))]
            if not at:
                add(f"{name}: {n} is not on page {f['page']}", FAIL, note=f"The quote \"{f['quote']}\" was not found there.")
                continue
            # the value must share the row with the quote, or a neighbouring row would do
            near = " ".join(" ".join(lines[i:i + 1] if q in squash(lines[i]) else lines[i:i + 3]) for i in at if i + 1 not in at)
            v = str(f["value"])
            shown = v.lower() in near.lower() if isinstance(f["value"], str) else any(float(x) == float(f["value"]) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", near))
            if not shown:
                add(f"{name}: {n} = {v} is not beside that quote", FAIL, note=f"Page {f['page']}.")
        for m in ("spice", "ibis"):
            s = rec.get(m)
            if s is None and rec["kind"] == "ic":
                add(f"{name}: {m.upper()} model not looked for", NOT_CHECKED)
            elif s and s != "none" and "://" not in s and not (Path(parts_file).parent / s).exists():
                add(f"{name}: {m.upper()} model file missing", FAIL, note=s)
        if not any(c.verdict in (FAIL, INCONCLUSIVE) for c in out[before:]):
            add(f"{name}: accepted", PASS, ", ".join(rec["refs"]), f"{len(facts)} facts found in {rec['datasheet']}.")
    left = [r for r in have if r not in covered]
    if left:
        add("Parts with no datasheet record", NOT_CHECKED, ", ".join(sorted(left)), "Not accepted yet.")
    return out


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="bom", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check"); p.add_argument("board"); p.add_argument("--parts"); p.add_argument("--json")
    p = sub.add_parser("find"); p.add_argument("pdf"); p.add_argument("words")
    a = ap.parse_args(argv)
    if a.cmd == "find":
        n = 0
        for k, t in enumerate(pages(a.pdf), 1):
            for l in t.splitlines():
                if squash(a.words) in squash(l):
                    print(f"page {k}:", " ".join(l.split())[:200])
                    n += 1
        return 0 if n else 1
    return finish(check(a.board, a.parts), f"Parts on {Path(a.board).name}", a.json)


if __name__ == "__main__":
    raise SystemExit(main(cli))
