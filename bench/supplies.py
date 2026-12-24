"""Which supplies the app finds by itself on the visible boards, beside the ones their makers document.

    python -m bench.supplies [--all]

--all lists every supply of every board, to look for false ones. It runs no solver and never opens a hidden board.
"""
import sys

from pcbverify.auto import Facts
from pcbverify.kicad import read_board
from pcbverify.supplies import words

from . import boards
from .run import LIST


def line(net, rail):
    volts = f"{rail['volts']:g} V ({rail['grade']}, {rail['why']})" if rail["volts"] else "voltage not known"
    loads = ", ".join(f"{k} {1000 * l['amps']:.3g} mA {l['grade']}" for k, l in rail["loads"].items()) or "none"
    return f"  {net}: {volts}\n    from {rail['source']}, {rail['source_why']}\n    to {loads}\n    {words(rail)}"


def documented(facts, given):
    """What the app found of one documented supply: its source and load are the same parts, or what it says instead."""
    rail, ref = facts.rails.get(given["net"]), lambda pads: {p.rsplit(".", 1)[0] for p in pads}
    if not rail:
        return f"  {given['net']}: NOT FOUND"
    source = "right" if rail["source"] and ref([rail["source"]]) == ref(given["source"]) else f"not {', '.join(given['source'])}"
    load = "right" if ref(given["load"]) <= set(rail["loads"]) else f"without {', '.join(given['load'])}"
    return f"{line(given['net'], rail)}\n    source {source}, load {load}, documented voltage {given.get('volts', '?')} V"


def main(argv=None):
    everything = "--all" in (sys.argv[1:] if argv is None else argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for base in boards.load(LIST, frozen=True):
        if base.hidden:
            continue
        facts = Facts(read_board(boards.fetch(base)))
        print(f"{base.id}: {len(facts.rails)} supplies found")
        print("\n".join([line(n, r) for n, r in facts.rails.items()] if everything else [documented(facts, r) for r in base.rails]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
