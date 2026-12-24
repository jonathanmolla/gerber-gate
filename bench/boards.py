"""The base boards of the answer key: the list in boards.toml, fetching them, and which ones stay hidden."""
import hashlib
import json
import math
import os
import re
import tempfile
import tomllib
from dataclasses import asdict, dataclass
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from urllib.request import urlopen

CACHE = Path(tempfile.gettempdir(), "pcbverify-bench")
MAX_BYTES = 100_000_000


@dataclass(frozen=True)
class Base:
    id: str
    family: str          # the design; all its versions share one
    licence: str
    commit: str
    files: list
    pcb: str
    rails: list
    regulators: list
    hidden: bool
    copper_mm: float | None = None
    copper_basis: str | None = None


# A rule is (what the value must be, a function giving the value to keep, or None to refuse it).
def _rule(must, ok):
    return must, lambda v: v if ok(v) else None


def _match(must, pattern):
    return _rule(must, lambda v: isinstance(v, str) and re.fullmatch(pattern, v))


def _number(must, ok):
    def keep(v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            try:
                x = float(v)
            except OverflowError:
                return None
            if math.isfinite(x) and ok(x):
                return x
    return must, keep


TEXT = _rule("text", lambda v: isinstance(v, str) and v.strip())
NAME = _match("1 to 40 of a-z, 0-9 and -, not starting with -", r"[a-z0-9][a-z0-9-]{0,39}")
BOOL = _rule("true or false", lambda v: isinstance(v, bool))
POSITIVE = _number("a number above 0", lambda x: x > 0)
BASIS = _match("a link, a space, then the place", r"https://\S+ \S.*")
PADS = _rule('a list of pad names such as "U1.3"', lambda v: isinstance(v, list) and v and all(
    isinstance(p, str) and re.fullmatch(r"[^\s.]+\.\S+", p) for p in v))
TABLES = _rule("a list of tables", lambda v: isinstance(v, list) and all(isinstance(t, dict) for t in v))

BOARD = {"id": NAME, "family": NAME, "licence": TEXT, "commit": _match("40 lowercase hex digits", "[0-9a-f]{40}"),
         "files": TABLES, "pcb": _rule("a path ending in .kicad_pcb", lambda v: isinstance(v, str) and v.endswith(".kicad_pcb")),
         "rails": TABLES, "regulators": TABLES, "hidden": BOOL,
         "copper_mm": _number("a number from 0.015 to 0.105", lambda x: 0.015 <= x <= 0.105), "copper_basis": BASIS}
RAIL = {"net": TEXT, "source": PADS, "load": PADS, "amps": _number("a number above 0 and at most 35", lambda x: 0 < x <= 35),
        "outer": BOOL, "volts": POSITIVE, "volts_min": POSITIVE, "volts_min_basis": BASIS, "basis": BASIS}
REGULATOR = {"ref": TEXT, "watts": POSITIVE, "theta_ja": POSITIVE, "tj_max": _number("a number above 25", lambda x: x > 25),
             "basis": BASIS}


def _table(data, rules, at, optional=()):
    """The checked values of one table. `at` is what precedes a key in messages, such as 'rails[1].'."""
    for key in data:
        if key not in rules:
            raise ValueError(f"unknown key '{at}{key}'")
    out = {}
    for key, (must, keep) in rules.items():
        if key in data:
            out[key] = keep(data[key])
            if out[key] is None:
                raise ValueError(f"{at}{key} must be {must}, got {data[key]!r}")
        elif key not in optional:
            raise ValueError(f"{at}{key} is missing")
    return out


def _safe(path):
    """A relative path that means the same plain file on every system."""
    def part(p):
        return (re.fullmatch(r"[A-Za-z0-9_+()-][A-Za-z0-9_+() .-]*", p) and p[-1] not in ". "
                and not re.fullmatch("CON|PRN|AUX|NUL|(COM|LPT)[1-9]", p.split(".")[0].upper()))
    return len(path) <= 120 and all(part(p) for p in path.split("/"))


def _base(data, healthy=False):
    b = _table(data, BOARD, "", optional=("rails", "regulators", "copper_mm", "copper_basis"))
    if ("copper_mm" in b) != ("copper_basis" in b):
        raise ValueError(f"{'copper_basis' if 'copper_mm' in b else 'copper_mm'} is missing")
    if not b["files"]:
        raise ValueError("files must be at least one file, got []")
    file = {"path": TEXT,
            "url": _rule("a https:// link that contains the commit",
                         lambda v: isinstance(v, str) and v.startswith("https://") and b["commit"] in v),
            "sha256": _match("64 lowercase hex digits", "[0-9a-f]{64}")}
    seen = set()
    for i, f in enumerate(b["files"], 1):
        at = f"files[{i}]."
        path = f.get("path")
        if isinstance(path, str) and not _safe(path):
            raise ValueError(f"{at}path leaves the board's folder or is not a safe name: {path!r}")
        b["files"][i - 1] = _table(f, file, at)
        if path.lower() in seen:
            raise ValueError(f"{at}path is used twice: {path!r}")
        seen.add(path.lower())
    if b["pcb"] not in [f["path"] for f in b["files"]]:
        raise ValueError(f"pcb is not one of the files: {b['pcb']!r}")
    b["rails"] = [_table(r, RAIL, f"rails[{i}].", optional=("volts_min", "volts_min_basis"))
                  for i, r in enumerate(b.get("rails", []), 1)]
    for i, r in enumerate(b["rails"], 1):
        if ("volts_min" in r) != ("volts_min_basis" in r):
            missing = "volts_min_basis" if "volts_min" in r else "volts_min"
            raise ValueError(f"rails[{i}].{missing} is missing (net {r['net']!r})")
        if "volts_min" in r and r["volts_min"] > r["volts"]:
            raise ValueError(f"rails[{i}].volts_min must be at most volts, got {r['volts_min']!r}")
    b["regulators"] = [_table(r, REGULATOR, f"regulators[{i}].") for i, r in enumerate(b.get("regulators", []), 1)]
    if not b["rails"] and not b["regulators"] and not healthy:
        raise ValueError("needs at least one rail or regulator")
    return Base(**b)


def hidden(families):
    """The third of the designs that stay unseen: those whose hashed names sort first."""
    names = sorted(set(families), key=lambda n: hashlib.sha256(n.encode()).hexdigest())
    return set(names[:len(names) // 3])


def fingerprint(bases):
    """One hash of everything in the list, to show whether it changed after it was frozen."""
    rows = [asdict(b) for b in sorted(bases, key=lambda b: b.id)]
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def load(path, frozen=False):
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    for key in data:
        if key not in ("board", "frozen"):
            raise ValueError(f"boards.toml: unknown key '{key}'")
    tables = data.get("board", [])
    if TABLES[1](tables) is None:
        raise ValueError(f"boards.toml: board must be {TABLES[0]}, got {tables!r}")
    bases, ids = [], set()
    for n, t in enumerate(tables, 1):
        name = repr(t["id"]) if NAME[1](t.get("id")) else n
        try:
            bases.append(_base(t))
            if bases[-1].id in ids:
                raise ValueError("this id is used twice")
        except ValueError as e:
            raise ValueError(f"board {name}: {e}") from e
        ids.add(bases[-1].id)
    secret = hidden(b.family for b in bases)
    for b in bases:
        if b.hidden != (b.family in secret):
            raise ValueError(f"board '{b.id}': hidden must be {str(not b.hidden).lower()}, by the rule in hidden()")
    if "frozen" in data or frozen:
        seal = fingerprint(bases)
        if "frozen" not in data:
            raise ValueError(f'boards.toml is not frozen; add frozen = "{seal}" before scoring')
        if data["frozen"] != seal:
            raise ValueError(f"boards.toml changed after it was frozen: it says {data['frozen']}, the boards give {seal}")
    return bases


def healthy(path):
    """Boards that are kept as they are. A failure reported on one of them is a false alarm unless it is explained. They are never planted in and never hidden."""
    out = []
    for t in tomllib.loads(Path(path).read_text(encoding="utf-8")).get("board", []):
        try:
            if "hidden" in t or t.get("id") in [b.id for b in out]:
                raise ValueError("a healthy board has no 'hidden', and its id is used once")
            out.append(_base({**t, "hidden": False}, healthy=True))
        except ValueError as e:
            raise ValueError(f"healthy board {t.get('id')!r}: {e}") from e
    return out


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _get(folder, file):
    """Puts one checked file in the board's folder. Returns what is wrong with it, or None."""
    name, dest = file["path"], folder / file["path"]
    if not (dest.resolve().is_relative_to(folder.resolve()) and folder.resolve().is_relative_to(CACHE.resolve())):
        return f"{name} leaves the board's folder"   # a link planted in the temp folder
    if dest.exists():
        return None if _sha256(dest) == file["sha256"] else f"{dest} was changed; delete it and run again"
    handle, part = tempfile.mkstemp(dir=CACHE, prefix="part-")
    part = Path(part)
    try:
        h, size = hashlib.sha256(), 0
        with os.fdopen(handle, "wb") as out, urlopen(file["url"], timeout=60) as r:
            while piece := r.read(1 << 20):
                size += len(piece)
                if size > MAX_BYTES:
                    return f"{name} is larger than 100 MB"
                h.update(piece)
                out.write(piece)
            if left := getattr(r, "length", None):   # bytes announced but never sent; read() does not complain
                raise IncompleteRead(b"", left)
        if h.hexdigest() != file["sha256"]:
            return f"{name} does not match its recorded hash"
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(part, dest)   # not replace: a file in use is never swapped on Windows
        except (FileExistsError, PermissionError):
            if not dest.exists():
                raise
            if _sha256(dest) != file["sha256"]:   # another process finished first
                return f"{dest} was changed; delete it and run again"
    finally:
        part.unlink(missing_ok=True)


def fetch(base):
    """The board file, downloaded once. A file with its real name is always complete and checked."""
    lines = sorted(f"{f['path']} {f['sha256']}\n" for f in base.files)
    folder = CACHE / f"{base.id}-{hashlib.sha256(''.join(lines).encode()).hexdigest()[:16]}"
    for file in base.files:
        try:
            CACHE.mkdir(parents=True, exist_ok=True)
            wrong = _get(folder, file)
        except (OSError, HTTPException, ValueError, RuntimeError) as e:   # a link urlopen cannot read, a link loop
            raise OSError(f"board '{base.id}': could not download {file['path']} from {file['url']}: {e}") from e
        if wrong:
            raise OSError(f"board '{base.id}': {wrong}")
    return folder / base.pcb
