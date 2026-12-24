"""The app window: a small server on this computer only, shown in a browser window without tabs.

Design files stay on this computer. The server listens on 127.0.0.1 and answers only requests that carry this run's secret key.
"""
import argparse
import html
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, analyse, makers, parts
from .auto import read_bom
from .checks import FAIL
from .gates import convert, gate
from .kicad import read_board
from .kicad_cli import find_cli
from .report import SUITES, overall, write_html

PAGE = Path(__file__).with_name("app.html")
FOREIGN = {".pcbdoc", ".brd", ".asc", ".pcb", ".cpa"}
BOMS = {".csv", ".tsv", ".xlsx"}
KEEP = {".kicad_pcb", ".kicad_pro", ".kicad_sch", ".kicad_dru", ".kicad_mod", ".kicad_sym", ".kicad_wks", ""} | FOREIGN | BOMS
MAX_UPLOAD = 300_000_000


class Problem(ValueError):
    """Something the person can put right. Shown as it is."""


class Session:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pcbverify-app-")
        self.lock = threading.Lock()
        self.uploads = self.board = self.source = self.result = None
        self.imported, self.maps, self.bom, self.bom_name = [], {}, None, ""
        self.job = {"state": "idle"}

    def start(self, what, *args):
        with self.lock:
            if self.job["state"] == "running":
                raise Problem("A check is already running.")
            self.job = {"state": "running", "step": "Starting", "since": time.time()}
        threading.Thread(target=self._run, args=(what, *args), daemon=True).start()

    def _run(self, what, *args):
        try:
            self.job = {"state": "done", "data": what(*args)}
        except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as e:
            self.job = {"state": "error", "message": str(e) or type(e).__name__}
        except Exception as e:
            traceback.print_exc()
            self.job = {"state": "error", "message": f"The app hit an unexpected error: {type(e).__name__}: {e}"}

    def step(self, text):
        self.job = {**self.job, "step": text}

    # ------------------------------------------------------------ open a board

    def open(self, path):
        path = Path(path)
        if not path.is_file():
            raise Problem(f"{path.name} was not found.")
        self.board = self.result = None
        self.imported, self.source, self.bom, self.bom_name = [], path, None, ""
        if path.suffix.lower() in FOREIGN:
            self.step(f"Converting {path.name}")
            out = Path(tempfile.mkdtemp(dir=self.tmp.name), path.stem + ".kicad_pcb")
            self.imported = convert.convert(path, out)
            path = out
        self.step(f"Reading {path.name}")
        self.board = read_board(path)
        near = self.uploads.rglob("*") if self.uploads and self.uploads in self.source.parents else self.source.parent.iterdir()
        for p in sorted((p for p in near if p.suffix.lower() in BOMS and "bom" in p.stem.lower() and p.stat().st_size < 20_000_000), key=lambda p: len(p.name))[:3]:
            try:
                self.use_bom(p.name, p.read_bytes())
                break
            except (ValueError, OSError, KeyError, IndexError):
                continue
        return self.describe()

    def use_bom(self, name, raw):
        """A parts list, if it names parts of this board."""
        try:
            rows = read_bom(name, raw)
        except (KeyError, IndexError, zipfile.BadZipFile, SyntaxError) as e:
            raise Problem(f"{name} could not be read as a parts list.") from e
        hit = sum(r in self.board.parts for r in rows)
        if not hit:
            raise Problem(f"{name} names no part of this board. Is it for another design?")
        self.bom, self.bom_name = rows, name
        return {"name": name, "parts": hit}

    def labels(self):
        return parts.labels(self.board, self.source.name)

    def label(self, rows):
        """Part numbers and currents typed in the app, kept for the next time this board is opened."""
        if not isinstance(rows, dict) or not all(isinstance(x, dict) for x in rows.values()):
            raise Problem("Those labels could not be read.")
        return {"labels": parts.save(self.board, self.source.name, rows)}

    def describe(self):
        b = self.board
        nets = {p.net for p in b.pads if p.net}
        xs, ys = self._box()
        return {"name": self.source.name, "folder": str(self.source.parent) if self.uploads is None or self.uploads not in self.source.parents else "",
                "converted": bool(self.imported), "layers": len(b.copper), "parts": len(b.parts), "nets": len(nets), "size": [round(xs[1] - xs[0], 1), round(ys[1] - ys[0], 1)],
                "stackup": bool(b.thickness), "schematic": b.path.with_suffix(".kicad_sch").exists(), "kicad": bool(find_cli()),
                "bom": self.bom_name,
                "picture": picture(b, xs, ys), "import": [row(c) for c in self.imported]}

    def _box(self):
        b = self.board
        pts = [p for e in b.outline for p in e] or [p.at for p in b.pads] or [(0, 0), (10, 10)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), max(xs)), (min(ys), max(ys))

    # ------------------------------------------------------------ check it

    def check(self, form):
        if self.board is None:
            raise Problem("Open a board first.")
        ambient = number(form.get("ambient"), "Air temperature", -60)
        maker = str(form.get("maker") or "JLCPCB")
        if maker not in makers.BUILT_IN and maker not in makers.custom():
            raise Problem(f"No manufacturer called {maker} is saved.")
        self.result = analyse.run(self.board, self.bom, maker, 25.0 if ambient is None else ambient, self.imported, self.step, self.labels())
        return self.report()

    def report(self):
        r = self.result
        return {"verdict": overall(r["checks"]), "groups": SUITES, "checks": [row(c) for c in r["checks"]], "facts": r["facts"], "data": r["data"], "maker": r["maker"], "bom": self.bom_name, "blocked": r["blocked"]}

    def makers(self):
        n = len(self.board.copper) if self.board else 2
        heavy = bool(self.board) and max([self.board.thickness.get(c, 0.035) for c in (self.board.copper[0], self.board.copper[-1])]) > 0.05
        return {"fields": makers.FIELDS, "layers": n, "makers": [{"name": m, "own": m not in makers.BUILT_IN, "limits": (l := makers.limits(m, n, heavy))[0], "source": l[1]} for m in [*makers.BUILT_IN, *makers.custom()]]}

    def save_report(self, dest):
        write_html(Path(dest), self.board, self.result["checks"], self.result["maps"], None)
        return {"saved": str(dest)}

    def export(self, dest):
        if self.result.get("blocked"):
            raise Problem("The board was not checked, because some parts are not known. No manufacturing files were made.")
        if any(c.verdict == FAIL for c in self.result["checks"]):
            raise Problem("Something failed, so no manufacturing files were made.")
        if self.imported or gate.from_altium(self.board):
            raise Problem("Export from the program the board was made in. A converted copy is for checking only.")
        self.step("Exporting Gerbers, drills, IPC-2581 and ODB++")
        out = gate.export(self.board, find_cli(), dest)
        return {"saved": str(dest), "checks": [row(c) for c in out]}


def natural(s):
    """R2 before R10."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s) if x]


def row(c):
    d = {k: getattr(c, k) for k in ("suite", "name", "verdict", "unit", "where", "note", "fix")}
    d["value"], d["u"], d["limit"] = (float(v) if v is not None and math.isfinite(v) else None for v in (c.value, c.u, c.limit))
    xy = c.xy or next(((float(m[1]), float(m[2])) for m in [re.search(r"\((-?\d+\.\d+), (-?\d+\.\d+)\)", c.where or "")] if m), None)
    d["xy"] = [float(xy[0]), float(xy[1])] if xy else None
    return d


def number(v, name, low=0.0, needed=False):
    if v in (None, ""):
        if needed:
            raise Problem(f"{name} is empty.")
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise Problem(f"{name} must be a number.") from None
    if not math.isfinite(x) or x < low:
        raise Problem(f"{name} must be {low:g} or more.")
    return x


def shape(outline, xs, ys):
    """The outline's loose edges joined into closed shapes, or the box around them if they do not close."""
    box = f"M{xs[0]:.2f} {ys[0]:.2f}H{xs[1]:.2f}V{ys[1]:.2f}H{xs[0]:.2f}Z"
    key = lambda p: (round(p[0] * 50), round(p[1] * 50))
    at, left, out = {}, set(range(len(outline))), []
    for i, e in enumerate(outline):
        for p in e:
            at.setdefault(key(p), []).append(i)
    while left:
        i = left.pop()
        pts, here = [outline[i][0], outline[i][1]], outline[i][1]
        while key(here) != key(pts[0]):
            j = next((j for j in at[key(here)] if j in left), None)
            if j is None:
                return box
            left.discard(j)
            a, c = outline[j]
            here = c if key(a) == key(here) else a
            pts.append(here)
        out.append("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z")
    return "".join(out) or box


def picture(b, xs, ys):
    """The board as SVG in mm: both sides, so that a finding can be shown where it is."""
    m = max(xs[1] - xs[0], ys[1] - ys[0]) * 0.04 + 0.5
    box = [xs[0] - m, ys[0] - m, xs[1] - xs[0] + 2 * m, ys[1] - ys[0] + 2 * m]
    side = {"F.Cu": "f", "B.Cu": "b"}
    f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")
    layers = {l: [] for l in b.copper}
    pts = lambda ps: "M" + "L".join(f"{f(x)} {f(y)}" for x, y in ps) + "Z"
    for z in b.fills:
        ps = z.pts if len(z.pts) < 1500 else z.pts[::len(z.pts) // 1500 + 1]
        layers.get(z.layer, []).append(f'<path class="pour" d="{pts(ps)}"/>')
    runs = {}
    for t in b.tracks:
        runs.setdefault((t.layer, t.width), []).append(f"M{f(t.a[0])} {f(t.a[1])}L{f(t.b[0])} {f(t.b[1])}")
    for (s, w), d in runs.items():
        layers.get(s, []).append(f'<path class="track" stroke-width="{f(w)}" d="{"".join(d)}"/>')
    for p in b.pads:
        for l in {b.copper[0], b.copper[-1]}:
            if l in p.layers:
                for poly in p.polys:
                    layers[l].append(f'<path class="pad" d="{pts(poly)}"><title>{html.escape(p.name + "  " + p.net)}</title></path>')
    holes = "".join(f'<circle cx="{f(v.at[0])}" cy="{f(v.at[1])}" r="{f(v.drill / 2)}"/>' for v in b.vias)
    edge = "".join(f"M{f(p[0])} {f(p[1])}L{f(q[0])} {f(q[1])}" for p, q in b.outline)
    return {"box": [round(v, 2) for v in box], "svg": f'<path class="base" fill-rule="evenodd" d="{shape(b.outline, xs, ys)}"/>'
            + "".join(f'<g class="cu side-{side.get(l, "i")}" data-l="{b.copper.index(l)}">{"".join(layers[l])}</g>' for l in [b.copper[-1], *b.copper[1:-1], b.copper[0]][-len(b.copper):]) + f'<g class="holes">{holes}</g><path class="edge" d="{edge}"/>'}


# ---------------------------------------------------------------- native file windows

def ask(kind, title, name=""):
    """Opens the system's own file window. Returns a path, or '' if the person cancelled."""
    if os.name == "nt":
        head = "Add-Type -AssemblyName System.Windows.Forms;[Console]::OutputEncoding=[Text.Encoding]::UTF8;$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true};"
        body = {"open": "$d=New-Object System.Windows.Forms.OpenFileDialog;$d.Filter='Circuit boards|*.kicad_pcb;*.PcbDoc;*.brd;*.asc;*.pcb|All files|*.*';",
                "bom": "$d=New-Object System.Windows.Forms.OpenFileDialog;$d.Filter='Parts list|*.csv;*.tsv;*.xlsx|All files|*.*';",
                "save": "$d=New-Object System.Windows.Forms.SaveFileDialog;$d.Filter='Web page|*.html';$d.FileName=$env:PCBV_NAME;",
                "folder": "$d=New-Object System.Windows.Forms.FolderBrowserDialog;$d.Description=$env:PCBV_TITLE;"}[kind]
        tail = ("" if kind == "folder" else "$d.Title=$env:PCBV_TITLE;") + "if($d.ShowDialog($o) -eq 'OK'){" + ("$d.SelectedPath" if kind == "folder" else "$d.FileName") + "}"
        p = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", head + body + tail], capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "PCBV_TITLE": title, "PCBV_NAME": name}, creationflags=0x08000000)
        return p.stdout.strip()
    code = ("import sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();"
            "print({'bom':lambda:f.askopenfilename(title=sys.argv[2]),'open':lambda:f.askopenfilename(title=sys.argv[2]),'save':lambda:f.asksaveasfilename(title=sys.argv[2],initialfile=sys.argv[3]),"
            "'folder':lambda:f.askdirectory(title=sys.argv[2])}[sys.argv[1]]())")
    return subprocess.run([sys.executable, "-c", code, kind, title, name], capture_output=True, text=True).stdout.strip()


# ---------------------------------------------------------------- server

class Handler(BaseHTTPRequestHandler):
    server_version = "pcbverify"

    def log_message(self, *a):
        pass

    def reply(self, data, code=200, kind="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, query=None):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        return secrets.compare_digest((query or self.headers.get("X-Key") or "").encode(), self.server.key.encode())

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/" and self.allowed(parse_qs(u.query).get("key", [""])[0]):
            return self.reply(PAGE.read_bytes(), kind="text/html")
        if not self.allowed():
            return self.reply({"message": "Open the app from its shortcut."}, 403)
        self.server.seen = time.time()
        if u.path == "/api/job":
            return self.reply(self.server.session.job)
        if u.path == "/api/makers":
            return self.reply(self.server.session.makers())
        self.reply({"message": "Not found"}, 404)

    def do_POST(self):
        if not self.allowed():
            return self.reply({"message": "Open the app from its shortcut."}, 403)
        s, path, self.server.seen = self.server.session, urlparse(self.path).path, time.time()
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > MAX_UPLOAD:
                raise Problem("That file is too large (over 300 MB).")
            raw = self.rfile.read(n)
            if path == "/api/upload/start":
                if s.job["state"] == "running":
                    raise Problem("A check is already running.")
                s.uploads = Path(tempfile.mkdtemp(dir=s.tmp.name))
                return self.reply({})
            if path == "/api/upload/file":
                return self.reply({"kept": self.keep(s, unquote(self.headers.get("X-Name", "")), raw)})
            if path == "/api/bom" and raw and self.headers.get("X-Name"):
                self.idle(s)
                return self.reply(s.use_bom(Path(unquote(self.headers["X-Name"])).name, raw))
            form = json.loads(raw or b"{}")
            if path == "/api/bom":
                self.idle(s)
                p = ask("bom", "Choose a parts list")
                return self.reply(s.use_bom(Path(p).name, Path(p).read_bytes()) if p else {"cancelled": True})
            if path == "/api/labels":
                self.idle(s)
                return self.reply(s.label(form.get("rows")))
            if path == "/api/makers":
                name = str(form.get("name", "")).strip()
                if form.get("remove"):
                    makers.remove(name)
                else:
                    makers.save(name, form.get("limits") or {})
                return self.reply(s.makers())
            if path == "/api/upload/open":
                found = sorted((p for p in s.uploads.rglob("*") if p.suffix.lower() == ".kicad_pcb" or p.suffix.lower() in FOREIGN), key=lambda p: (len(p.parts), p.name)) if s.uploads else []
                if not found:
                    raise Problem("No board was found in what you dropped. Use a .kicad_pcb, .PcbDoc or .brd file.")
                if len(found) > 1 and not form.get("name"):
                    return self.reply({"choose": [str(p.relative_to(s.uploads)) for p in found]})
                s.start(s.open, next((p for p in found if str(p.relative_to(s.uploads)) == form.get("name")), found[0]))
            elif path == "/api/pick":
                p = ask("open", "Choose a circuit board")
                if not p:
                    return self.reply({"cancelled": True})
                s.uploads = None
                s.start(s.open, p)
            elif path == "/api/check":
                s.start(s.check, form)
            elif path in ("/api/report", "/api/export"):
                if s.result is None:
                    raise Problem("Check the board first.")
                if path == "/api/report":
                    p = ask("save", "Save the report", f"{s.source.stem} report.html")
                    return self.reply(s.save_report(p) if p else {"cancelled": True})
                p = ask("folder", "Choose where to put the manufacturing files")
                if not p:
                    return self.reply({"cancelled": True})
                base = Path(p, f"{s.source.stem} manufacturing")
                dest, k = base, 2
                while dest.exists():
                    dest, k = base.with_name(f"{base.name} {k}"), k + 1
                s.start(s.export, dest)
            else:
                return self.reply({"message": "Not found"}, 404)
            self.reply({})
        except (ValueError, OSError, RuntimeError) as e:
            self.reply({"message": str(e)}, 400)

    @staticmethod
    def idle(s):
        if s.board is None or s.job["state"] == "running":
            raise Problem("Wait until the board is open and its check has finished.")

    @staticmethod
    def keep(s, name, raw):
        """Stores one dropped file. The name comes from outside, so it must stay inside the upload folder."""
        parts = [p for p in re.split(r"[\\/]+", name) if p]
        if s.uploads is None or not parts or any(p in (".", "..") or re.search(r'[<>:"|?*\x00-\x1f]', p) for p in parts):
            raise Problem("That file name cannot be used.")
        if Path(parts[-1]).suffix.lower() not in KEEP or (Path(parts[-1]).suffix == "" and not parts[-1].endswith("-table")) or any(p.startswith(".") for p in parts):
            return False
        to = s.uploads.joinpath(*parts)
        if s.uploads.resolve() not in to.resolve().parents:
            raise Problem("That file name cannot be used.")
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(raw)
        return True


def serve(port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.key, srv.session, srv.seen = secrets.token_urlsafe(24), Session(), time.time()
    return srv


def window(url):
    """A plain window from Edge or Chrome; otherwise a normal browser tab."""
    roots = [os.environ.get(k, "") for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    names = [Path(r, *p) for p in (("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe")) for r in roots if r]
    exe = next((str(p) for p in names if p.exists()), None) or shutil.which("google-chrome") or shutil.which("chromium")
    if exe:
        subprocess.Popen([exe, f"--app={url}", "--window-size=1360,900"])
    else:
        webbrowser.open(url)


class Quiet(subprocess.Popen):
    """Started from a shortcut there is no console, and each KiCad call would flash one open."""
    def __init__(self, *a, **k):
        if "creationflags" not in k:
            k["creationflags"] = 0x08000000
        super().__init__(*a, **k)


def main(argv=None):
    if os.name == "nt" and sys.stdout is None:
        subprocess.Popen = Quiet
    ap = argparse.ArgumentParser(prog="app", description="Opens the board checker in its own window.")
    ap.add_argument("--no-window", action="store_true", help="print the address instead")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)
    srv = serve(a.port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?key={srv.key}"
    if a.no_window:
        print(url, flush=True)
    else:
        window(url)

    def watch():                    # the page asks for news every few seconds; when it stops, the window was closed
        quiet, last = 0, srv.seen
        while quiet < 12:           # counted in turns, so that a sleeping computer does not end the app
            time.sleep(15)
            quiet = quiet + 1 if srv.seen == last and srv.session.job["state"] != "running" else 0
            last = srv.seen
        srv.shutdown()
    threading.Thread(target=watch, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.session.tmp.cleanup()
    return 0
