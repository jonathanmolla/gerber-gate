"""Compare the copper solver with published results: python tests/check_references.py [board id ...]

A pin agrees when the published value lies inside our own stated uncertainty plus the rounding of
the published value. Exit code: 0 all agree, 1 any disagree, 2 a board could not be fetched.
"""
import hashlib
import sys
import tempfile
import tomllib
import urllib.request
from pathlib import Path

from pcbverify.copper import NetModel
from pcbverify.kicad import read_board

ROOT = Path(__file__).resolve().parent.parent
COPPER_TOLERANCE = 0.10            # the default the checker states for finished copper


def fetch(case):
    path = Path(tempfile.gettempdir(), "pcbverify-references", case["sha256"][:16] + ".kicad_pcb")
    if not path.exists():
        with urllib.request.urlopen(case["url"], timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != case["sha256"]:
            raise OSError("the downloaded file does not match its recorded hash")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    elif hashlib.sha256(path.read_bytes()).hexdigest() != case["sha256"]:
        raise OSError(f"{path} was changed; delete it and run again")
    return path


def check(case):
    b = read_board(fetch(case))
    copper = {l: case["copper_mm"] for l in b.copper} if "copper_mm" in case else b.thickness
    for p in b.pads:
        if p.name in case.get("contacts", {}):
            x0, y0, x1, y1 = case["contacts"][p.name]
            p.polys = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
    ok = True
    for rail in case["rail"]:
        net = rail["net"]
        pads = lambda name: [p for p in b.pads if p.name == name and p.net == net]
        m = NetModel(b, net, case["temp_c"], copper, case["plating_mm"], case.get("grid_scale", 1.0))
        r = m.solve([p for n in rail["source"] for p in pads(n)],
                    {n: (pads(n), amps) for n, amps in rail["loads"].items()})
        volts = lambda n: r.volts[id(pads(n)[0])] * 1e3
        zero, worst = volts(rail["relative_to"]), None
        for pin, want in rail["drop_mv"].items():
            got = volts(pin) - zero
            allowed = COPPER_TOLERANCE * abs(got) + case["reading_error"]
            row = (abs(got - want) / allowed, pin, got, want, allowed)
            worst = max(worst or row, row)
        used, pin, got, want, allowed = worst
        ok &= used <= 1
        print(f"  {'agrees  ' if used <= 1 else 'DISAGREES'} {net}: {len(rail['drop_mv'])} pins; closest to the "
              f"limit is {pin}, ours {got:.2f} mV, published {want:.2f} mV, allowed ±{allowed:.2f}")
    return ok


def main(only):
    cases = tomllib.loads((ROOT / "references/cases.toml").read_text(encoding="utf-8"))["board"]
    code = 0
    for case in cases:
        if only and case["id"] not in only:
            continue
        print(f"{case['title']} ({case['evidence']}: {case['reference']})")
        try:
            code = max(code, 0 if check(case) else 1)
        except OSError as e:
            print(f"  NOT CHECKED: {e}")
            code = code or 2
    measured = sum(c["evidence"] == "measured" for c in cases)
    print(f"{len(cases)} boards in the library, {measured} with bench measurements.")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
