"""Console text and a single-file HTML report."""
import html
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS

ORDER = {FAIL: 0, INCONCLUSIVE: 1, PASS: 2, NOT_CHECKED: 3}
SUITES = {"parts": "Parts", "import": "Conversion", "schematic": "Schematic", "rules": "Layout rules", "ir": "Connections and stackup", "jlcpcb": "Manufacturing limits",
          "circuit": "Circuit and parts", "layers": "Layers", "highspeed": "High speed", "rf": "Radio and antennas", "pdn": "Power delivery", "power": "Voltage drop", "current": "Current flow", "thermal": "Temperature", "bom": "Parts", "person": "Needs a person", "files": "Manufacturing files"}


def overall(checks):
    v = {c.verdict for c in checks}
    return FAIL if FAIL in v else INCONCLUSIVE if INCONCLUSIVE in v or PASS not in v else PASS


def numbers(c):
    if c.value is None:
        return ""
    s = f"{c.value:.1f}" + (f" ± {c.u:.1f}" if c.u else "") + f" {c.unit}"
    return s + (f" (limit {c.limit:g})" if c.limit is not None else "")


def text(board, checks):
    skipped = sum(c.verdict == NOT_CHECKED for c in checks)
    out = [f"{board.path.name}: {overall(checks)}" + (f" ({skipped} items not checked, listed last)" if skipped else "")]
    for c in sorted(checks, key=lambda c: ORDER[c.verdict]):
        out.append(f"  {c.verdict:<12} {c.name}" + (f": {numbers(c)}" if c.value is not None else ""))
        for label, v in (("where", c.where), ("", c.note), ("fix", c.fix)):
            if v and (c.verdict != PASS):
                out.append(" " * 15 + (label + ": " if label else "") + v)
    return "\n".join(out)


def _svg(board, checks, maps):
    e = [p for edge in board.outline for p in edge] or [p.at for p in board.pads]
    if not e:
        return ""
    x0, y0 = min(p[0] for p in e) - 2, min(p[1] for p in e) - 2
    x1, y1 = max(p[0] for p in e) + 2, max(p[1] for p in e) + 2
    nets = set(maps.get("res", {}))
    s = [f'<svg viewBox="{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f}" role="img" aria-label="Board map">']
    if "plate" in maps:
        p, t = maps["plate"]
        lo, hi = float(t[p.mask].min()), float(t.max())
        n = max(1, round(max(p.nx, p.ny) / 90))
        for i in range(0, p.nx, n):
            for j in range(0, p.ny, n):
                if p.mask[i, j] and hi > lo:
                    a = (float(t[i, j]) - lo) / (hi - lo)
                    if a > 0.05:
                        s.append(f'<rect class="heat" x="{p.x0 + i * p.h:.2f}" y="{p.y0 + j * p.h:.2f}" '
                                 f'width="{n * p.h:.2f}" height="{n * p.h:.2f}" fill-opacity="{0.6 * a:.2f}"/>')
    for a, b in board.outline:
        s.append(f'<line class="edge" x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}"/>')
    for t in board.tracks:
        cls = "net" if t.net in nets else "other"
        s.append(f'<line class="{cls}" x1="{t.a[0]:.2f}" y1="{t.a[1]:.2f}" x2="{t.b[0]:.2f}" y2="{t.b[1]:.2f}" stroke-width="{t.width}"/>')
    for p in board.pads:
        s.append(f'<circle class="pad" cx="{p.at[0]:.2f}" cy="{p.at[1]:.2f}" r=".35"/>')
    r = max(x1 - x0, y1 - y0) / 60
    for k, c in enumerate([c for c in checks if c.verdict == FAIL and c.xy], 1):
        s.append(f'<circle class="mark" cx="{c.xy[0]:.2f}" cy="{c.xy[1]:.2f}" r="{r:.2f}"><title>{html.escape(c.name)}</title></circle>')
    return "".join(s) + "</svg>"


CSS = """
:root{--bg:#fbfbf9;--fg:#1c2321;--dim:#5d6965;--line:#d9ddd8;--fail:#b3261e;--inc:#8a5a00;--pass:#1b6e4b;--no:#5d6965}
@media(prefers-color-scheme:dark){:root{--bg:#141a18;--fg:#e6ebe8;--dim:#9aa7a2;--line:#2e3834;--fail:#ff8a80;--inc:#f0bd5b;--pass:#7bd3a6;--no:#9aa7a2}}
body{background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:0 auto;padding:2rem 1rem}
h1{font-size:1.5rem;margin:0}h2{font-size:1.1rem;margin:2rem 0 .5rem}p{margin:.2rem 0}.dim{color:var(--dim)}
.v{font-weight:650;white-space:nowrap}.FAIL{color:var(--fail)}.INCONCLUSIVE{color:var(--inc)}.PASS{color:var(--pass)}.NOT{color:var(--no)}
article{border-top:1px solid var(--line);padding:.7rem 0;display:grid;grid-template-columns:8.5rem 1fr;gap:.2rem 1rem;overflow-wrap:anywhere}
@media(max-width:36rem){article{grid-template-columns:1fr}}
b.n{font-variant-numeric:tabular-nums}svg{width:100%;max-height:70vh;margin-top:1rem}
.edge{stroke:var(--fg);stroke-width:.25}.net{stroke:var(--pass);stroke-linecap:round}.other{stroke:var(--dim);opacity:.3;stroke-linecap:round}
.pad{fill:var(--dim)}.heat{fill:#e2622b}.mark{fill:none;stroke:var(--fail);stroke-width:.6}
"""


def write_html(path, board, checks, maps, setup_path):
    h, res = html.escape, overall(checks)
    cls = lambda v: v.split()[0]
    count = {v: sum(c.verdict == v for c in checks) for v in ORDER}
    o = [f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f"<title>{h(board.path.name)} check</title><style>{CSS}</style>",
         f'<h1>{h(board.path.name)}: <span class="{cls(res)}">{res}</span></h1>',
         f'<p>{count[FAIL]} failed, {count[INCONCLUSIVE]} inconclusive, {count[PASS]} passed, {count[NOT_CHECKED]} not checked.</p>',
         f'<p class="dim">Setup: {h(setup_path.name if setup_path else "none")}. Board SHA-256 {board.sha256[:16]}.</p>',
         _svg(board, checks, maps),
         '<p class="dim">Green: rails that were solved. Orange: warmer areas. Red circles: failures. Positions are in mm, as in KiCad.</p>']
    for s, title in {**SUITES, **{c.suite: c.suite.capitalize() for c in checks if c.suite not in SUITES}}.items():
        rows = sorted((c for c in checks if c.suite == s), key=lambda c: ORDER[c.verdict])
        if rows:
            o.append(f"<h2>{title}</h2>")
        for c in rows:
            o.append(f'<article><div class="v {cls(c.verdict)}">{c.verdict}</div><div><p><strong>{h(c.name)}</strong> <b class="n">{h(numbers(c))}</b></p>'
                     + "".join(f"<p>{l}{h(v)}</p>" for l, v in (("", c.where), ("", c.note), ("<strong>Fix:</strong> ", c.fix)) if v) + "</div></article>")
    path.write_text("\n".join(o) + "</html>\n", encoding="utf-8")
