"""Draws the charts of the README into docs/images, each for a light and a dark page: python docs/study/charts.py

The figures come from docs/real-faults.md and docs/study/review_test.md. What the other tools do was read on their own pages on 2026-12-29:
https://docs.kicad.org/9.0/en/  https://jlcpcb.com/blog/free-dfm-tool  https://traceformer.io/  https://pcbsignoff.com/"""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "images"
LOOKS = {"light": dict(page="#ffffff", ink="#191919", soft="#666666", line="#e4e4e4", main="#257de0", second="#f47230", rest="#c4c4c4"),
         "dark": dict(page="#0d1117", ink="#efefef", soft="#9c9c9c", line="#30363d", main="#338ced", second="#e76624", rest="#5a5f66")}

TESTS = [("First test", 11, 18), ("Second test", 14, 21), ("Third test", 12, 17)]
TOOLS = [("Gerber Gate",), ("KiCad's", "own checks"), ("JLCPCB's", "DFM check"), ("Traceformer",), ("PCBSignoff",)]
YES, PART, NO = 2, 1, 0
CHECKS = [("Wiring rules in the schematic", (YES, YES, NO, NO, YES)), ("Parts compared with their datasheets", (YES, NO, NO, YES, PART)),
          ("Layout of the board", (YES, YES, YES, NO, PART)), ("Schematic compared with the board", (YES, YES, NO, NO, NO)), ("Radio interference (EMC)", (YES, NO, NO, NO, NO)),
          ("Open source", (YES, YES, NO, PART, NO)), ("Published test on unseen boards", (YES, NO, NO, NO, NO))]


def text(x, y, words, colour, size=14, anchor="start", weight=400):
    return f'<text x="{x:g}" y="{y:g}" fill="{colour}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}">{escape(words)}</text>'


def column(x, y, wide, base, colour):
    return f'<path d="M{x:g} {base}V{y + 4:.1f}q0-4 4-4h{wide - 8:g}q4 0 4 4V{base}z" fill="{colour}"/>'


def picture(name, wide, high, title, draw, heading=True):
    for look, c in LOOKS.items():
        body, head = "\n".join(draw(c)), text(24, 34, title, c["ink"], 17, weight=600) if heading else ""
        (OUT / f"{name}-{look}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide} {high}" width="{wide}" height="{high}" role="img" aria-label="{escape(title)}" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">\n'
            f'<rect width="{wide}" height="{high}" rx="8" fill="{c["page"]}"/>\n{head}\n{body}\n</svg>\n', encoding="utf-8", newline="\n")


def columns(c, values, labels, top, ticks, unit="", goal=None):
    left, right, base, high = 64, 736, 270, 190
    at = lambda v: base - v / top * high
    for t in ticks:
        yield f'<line x1="{left}" x2="{right}" y1="{at(t):.1f}" y2="{at(t):.1f}" stroke="{c["line"]}"/>'
        yield text(left - 10, at(t) + 4, f"{t}{unit}", c["soft"], 12, "end")
    step = (right - left - (120 if goal else 0)) / len(values)
    for i, (v, (one, two)) in enumerate(zip(values, labels)):
        x = left + step * (i + 0.5)
        yield column(x - 12, at(v), 24, base, c["main"])
        yield text(x, base + 22, one, c["ink"], 13, "middle")
        if two:
            yield text(x, base + 40, two, c["soft"], 12, "middle")
    if goal:
        yield f'<line x1="{left}" x2="{right}" y1="{at(goal):.1f}" y2="{at(goal):.1f}" stroke="{c["soft"]}" stroke-width="1.5" stroke-dasharray="6 4"/>'
        yield text(right, at(goal) - 10, f"Our goal: {goal}{unit}", c["soft"], 12, "end")
    for i, v in enumerate(values):                                      # last, on a rim of the page's colour, so that no line runs through a number
        yield text(left + step * (i + 0.5), at(v) - 9, f"{v}{unit}", c["ink"], 16, "middle", 600).replace("<text ", f'<text stroke="{c["page"]}" stroke-width="6" paint-order="stroke" ')


def progress(c):
    yield text(24, 56, "Mistakes that the makers fixed later. Ten new boards in each test.", c["soft"], 13)
    yield from columns(c, [round(100 * a / b) for _, a, b in TESTS], [(n, f"{a} of {b}") for n, a, b in TESTS], 100, (0, 25, 50, 75, 100), " %", 70)


def compare(c):
    first, step, top = 372, 88, 112
    yield text(24, 56, "Read on each tool's own website on 29 December 2026.", c["soft"], 13)
    yield f'<rect x="{first - 42}" y="66" width="84" height="{top + 38 * len(CHECKS) - 66}" rx="8" fill="{c["main"]}" opacity="0.1"/>'
    for i, lines in enumerate(TOOLS):
        for k, word in enumerate(lines):
            yield text(first + step * i, 98 - 15 * (len(lines) - 1 - k), word, c["ink"], 12, "middle", 600)
    for r, (words, marks) in enumerate(CHECKS):
        y = top + 38 * r
        yield f'<line x1="24" x2="776" y1="{y}" y2="{y}" stroke="{c["line"]}"/>'
        yield text(24, y + 24, words, c["ink"], 14)
        for i, m in enumerate(marks):
            yield from mark(first + step * i, y + 19, m, c)
    y, x = top + 38 * len(CHECKS) + 28, 32
    for m, words, room in ((YES, "yes", 66), (PART, "in part, or in the paid version", 226), (NO, "no, or not mentioned", 0)):
        yield from mark(x, y - 5, m, c)
        yield text(x + 16, y, words, c["soft"], 13)
        x += room


def mark(x, y, how, c):
    if how == YES:
        yield f'<circle cx="{x}" cy="{y}" r="8" fill="{c["main"]}"/>'
    elif how == PART:
        yield f'<circle cx="{x}" cy="{y}" r="7" fill="none" stroke="{c["main"]}" stroke-width="2"/><path d="M{x} {y - 7}a7 7 0 0 0 0 14z" fill="{c["main"]}"/>'
    else:
        yield f'<line x1="{x - 5}" x2="{x + 5}" y1="{y}" y2="{y}" stroke="{c["soft"]}" stroke-width="2"/>'


# (headline, what follows from it, where it is on the drawing, side, height of the label); each was found on a real board, see docs/study/review_test.md and docs/fixes.md
CAUGHT = [("Battery shorted", "by a track at the plug", (282, 96), "left", 96), ("MOSFET backwards", "charges with no control", (300, 186), "left", 186),
          ("Clock too strong", "3.3 V on a 2.45 V pin", (352, 268), "left", 276), ("Module mirrored", "every pin on the wrong side", (500, 100), "right", 96),
          ("Chip without ground", "its only ground pad is missing", (424, 186), "right", 186), ("Display stays dark", "wrong type for its driver", (478, 276), "right", 276)]


def board(c):
    green, copper, gold, black, red = "#0e6b4d", "#2f9c77", "#e0b04c", "#1d2321", "#e5383b"
    yield f'<rect x="250" y="24" width="300" height="312" rx="14" fill="{green}"/>'
    for x, y in ((266, 40), (534, 40), (266, 320), (534, 320)):
        yield f'<circle cx="{x}" cy="{y}" r="6" fill="{c["page"]}" stroke="{gold}" stroke-width="3"/>'
    for d in ("M282 104V146H300V170", "M316 186H372", "M352 254V216", "M396 160V120H456", "M424 216V246H440", "M448 186H520V148", "M400 216V262H424", "M372 200H340V240", "M380 160V60H456", "M282 120H330V160H372"):
        yield f'<path d="{d}" fill="none" stroke="{copper}" stroke-width="4" stroke-linejoin="round"/>'
    # battery plug, MOSFET, oscillator
    yield f'<rect x="262" y="78" width="40" height="36" rx="3" fill="#f3f0e6"/><circle cx="273" cy="96" r="5" fill="{gold}"/><circle cx="291" cy="96" r="5" fill="{gold}"/>'
    yield f'<rect x="286" y="174" width="28" height="22" rx="2" fill="{black}"/>' + "".join(f'<rect x="{x}" y="{y}" width="6" height="7" fill="{gold}"/>' for x, y in ((288, 196), (306, 196), (297, 167)))
    yield f'<rect x="334" y="254" width="36" height="28" rx="4" fill="#c9ced1"/><rect x="339" y="259" width="26" height="18" rx="3" fill="#aab1b5"/>'
    # chip with pins on four sides
    yield "".join(f'<rect x="{378 + 12 * i}" y="{y}" width="5" height="9" fill="{gold}"/><rect x="{x}" y="{164 + 12 * i}" width="9" height="5" fill="{gold}"/>' for i in range(5) for x, y in ((364, 151), (443, 210)))
    yield f'<rect x="372" y="159" width="72" height="54" rx="4" fill="{black}"/><circle cx="381" cy="168" r="3" fill="#59635f"/>'
    # processor module with its two pin rows
    yield f'<rect x="456" y="46" width="78" height="106" rx="5" fill="#25408f"/><rect x="474" y="52" width="42" height="42" rx="3" fill="#c9ced1"/>'
    yield "".join(f'<circle cx="{x}" cy="{58 + 14 * i}" r="3.6" fill="{gold}"/>' for i in range(7) for x in (463, 527))
    # four-digit display
    yield f'<rect x="416" y="246" width="118" height="58" rx="4" fill="{black}"/>'
    yield "".join(f'<path d="M{427 + 26 * i} 256h14M{427 + 26 * i} 275h14M{427 + 26 * i} 294h14M{425 + 26 * i} 258v15M{443 + 26 * i} 258v15M{425 + 26 * i} 277v15M{443 + 26 * i} 277v15" stroke="#4a2326" stroke-width="3" stroke-linecap="round"/>' for i in range(4))
    for i, (head, more, (x, y), side, line) in enumerate(CAUGHT, 1):
        out, edge = (236, "end") if side == "left" else (564, "start")
        yield f'<path d="M{x} {y}L{250 if side == "left" else 550} {line}H{out + (4 if side == "left" else -4)}" fill="none" stroke="{red}" stroke-width="2"/>'
        yield f'<circle cx="{x}" cy="{y}" r="11" fill="{red}" stroke="#ffffff" stroke-width="2"/>' + text(x, y + 4.5, str(i), "#ffffff", 13, "middle", 700)
        yield text(out - (4 if side == "left" else -4), line - 1, head, c["ink"], 16, edge, 700) + text(out - (4 if side == "left" else -4), line + 18, more, c["soft"], 13, edge)


# The published test figures of the open source engine (version 3.0.3, run by its author on the original code) plus our own, so the title has to keep naming both.
# Engine + ours (2026-12-29): projects 6,130 + 232, of which 43 are in both lists; parts 1,554,985 + 24,632; nets 2,186,450 + 26,059; schematics 42,100 + 232; boards 21,224 + 210;
# problems solved 1,060 + the gaps in docs/gaps.md. Engine only: Gerber folders 6,067, EMC 42,100, comparisons 3,380,568, guards 176. Ours only: 280 of 306, and the tests of this repository.
# Totals are rounded down, so that a board in both lists is not counted twice. Its circuit simulation runs are left out: Gerber Gate has no such script.
NUMBERS = [("1.57 million", "parts read"), ("2.2 million", "connections traced"), ("3.38 million", "automatic checks passed"), ("6,300+", "KiCad projects"),
           ("42,200+", "schematics checked"), ("21,300+", "board layouts checked"), ("42,000+", "interference checks"), ("6,000+", "Gerber sets checked"),
           ("4,500+", "automated tests passing"), ("280 of 306", "findings confirmed by hand"), ("1,100+", "problems solved"), ("176", "old bugs kept from returning")]


def numbers(c):
    yield text(400, 28, "Gerber Gate and the open source engine it's built on: test figures together", c["soft"], 14, "middle")
    for i, (big, words) in enumerate(NUMBERS):
        x, y = 4 + 200 * (i % 4), 44 + 88 * (i // 4)
        yield f'<rect x="{x}" y="{y}" width="192" height="80" rx="10" fill="{c["main"]}" opacity="0.1"/>'
        yield text(x + 96, y + 39, big, c["main"], 27, "middle", 700) + text(x + 96, y + 62, words, c["ink"], 13, "middle")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    picture("progress", 760, 326, "Better with every test on boards it had never seen", progress)
    picture("board", 800, 360, "Six mistakes it caught on real boards", board, heading=False)
    picture("numbers", 800, 312, "Gerber Gate in numbers", numbers, heading=False)
    picture("compare", 800, 420, "What each tool looks at", compare)
