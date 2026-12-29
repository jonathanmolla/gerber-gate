"""Draws the charts of the README into docs/images, each for a light and a dark page: python docs/study/charts.py

The figures come from docs/real-faults.md and docs/study/review_test.md. What the other tools do was read on their own pages on 2026-12-29:
https://docs.kicad.org/9.0/en/  https://jlcpcb.com/blog/free-dfm-tool  https://traceformer.io/  https://pcbsignoff.com/"""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "images"
LOOKS = {"light": dict(page="#ffffff", ink="#191919", soft="#666666", line="#e4e4e4", main="#257de0", second="#f47230", rest="#c4c4c4"),
         "dark": dict(page="#0d1117", ink="#efefef", soft="#9c9c9c", line="#30363d", main="#338ced", second="#e76624", rest="#5a5f66")}

TESTS = [("First test", 11, 18), ("Second test", 14, 21), ("Third test", 12, 17)]
LEARNED = [17, 62, 204, 307, 352, 389]
FINDINGS = [("confirmed by hand", 280, "main"), ("could not be settled from the files", 25, "rest"), ("false", 1, "second")]
TOOLS = [("Gerber Gate",), ("KiCad's", "own checks"), ("JLCPCB's", "DFM check"), ("Traceformer",), ("PCBSignoff",)]
YES, PART, NO = 2, 1, 0
CHECKS = [("Wiring rules in the schematic", (YES, YES, NO, NO, YES)), ("Parts compared with their datasheets", (YES, NO, NO, YES, PART)),
          ("Layout of the board", (YES, YES, YES, NO, PART)), ("Schematic compared with the board", (YES, YES, NO, NO, NO)), ("Radio interference (EMC)", (YES, NO, NO, NO, NO)),
          ("Open source", (YES, YES, NO, PART, NO)), ("Published test on unseen boards", (YES, NO, NO, NO, NO))]


def text(x, y, words, colour, size=14, anchor="start", weight=400):
    return f'<text x="{x:g}" y="{y:g}" fill="{colour}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}">{escape(words)}</text>'


def column(x, y, wide, base, colour):
    return f'<path d="M{x:g} {base}V{y + 4:.1f}q0-4 4-4h{wide - 8:g}q4 0 4 4V{base}z" fill="{colour}"/>'


def picture(name, wide, high, title, draw):
    for look, c in LOOKS.items():
        body = "\n".join(draw(c))
        (OUT / f"{name}-{look}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide} {high}" width="{wide}" height="{high}" role="img" aria-label="{escape(title)}" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">\n'
            f'<rect width="{wide}" height="{high}" rx="8" fill="{c["page"]}"/>\n{text(24, 34, title, c["ink"], 17, weight=600)}\n{body}\n</svg>\n', encoding="utf-8", newline="\n")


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


def learned(c):
    yield text(24, 56, "Mistakes that makers found in their own boards, after each of six rounds.", c["soft"], 13)
    yield from columns(c, LEARNED, [(f"Round {i}", "") for i in range(1, 7)], 400, (0, 100, 200, 300, 400))


def findings(c):
    whole, x, wide = sum(n for _, n, _ in FINDINGS), 24.0, 712 - 4
    yield text(24, 56, f"All {whole} findings of the three tests, checked one by one.", c["soft"], 13)
    for i, (_, n, colour) in enumerate(FINDINGS):
        w = n / whole * wide
        yield f'<rect x="{x:.1f}" y="76" width="{w:.1f}" height="24" fill="{c[colour]}"/>'
        x += w + 2
    x = 24
    for (words, n, colour), room in zip(FINDINGS, (210, 320, 0)):
        yield f'<rect x="{x}" y="120" width="12" height="12" rx="3" fill="{c[colour]}"/>'
        yield text(x + 20, 131, f"{n} {words}", c["ink"], 14)
        x += room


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


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    picture("progress", 760, 326, "Better with every test on boards it had never seen", progress)
    picture("learned", 760, 306, "What it has learned from: 389 real mistakes", learned)
    picture("findings", 760, 152, "When it speaks up, it has a reason", findings)
    picture("compare", 800, 420, "What each tool looks at", compare)
