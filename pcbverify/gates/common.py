"""Verdicts, exit codes and locked limits shared by every gate."""
import hashlib
import json
import sys
import tomllib
from pathlib import Path

from ..checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, judge

__all__ = ["FAIL", "INCONCLUSIVE", "NOT_CHECKED", "PASS", "Check", "judge", "Refused", "read_toml", "lock_limits",
           "finish", "main"]
ORDER = {FAIL: 0, INCONCLUSIVE: 1, NOT_CHECKED: 2, PASS: 3}


class Refused(ValueError):
    """The input cannot be used. Exit code 3: not a pass and not a finding about the design."""


def read_toml(path):
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise Refused(f"{Path(path).name}: {e}") from None


PART_NUMBER = {"mpn", "mpn1", "mp", "mfrpn", "mfgpn", "mfrpartnumber", "mfgpartnumber", "mfrno", "mfrpart", "manufacturerpn", "manufacturerpart", "partnumber",
               "manufacturerpartnumber", "manufacturer1partnumber", "manufacturerpartnumber1", "manfpartnumber", "manfpart", "manufacturernumber"}


def fields(footprint):
    """Name and text of every field. Files from KiCad 7 and older keep the reference and value as drawn text."""
    out = {p[1]: p[2] for p in footprint.all("property") if len(p) > 2 and isinstance(p[2], str)}
    for t in footprint.all("fp_text"):
        if t[1] in ("reference", "value"):
            out.setdefault(t[1].capitalize(), t[2])
    return out


def part_number(footprint):
    """The maker's part number, under any of the names designers commonly use. Shop codes such as LCSC do not count."""
    named = {"".join(ch for ch in p[1].lower() if ch.isalnum()): p[2] for p in footprint.all("property") if len(p) > 2 and isinstance(p[2], str)}
    return next((v.strip() for k, v in named.items() if k in PART_NUMBER and v.strip()), "")


def _flat(d, at=""):
    if isinstance(d, dict):
        return {k2: v2 for k, v in d.items() for k2, v2 in _flat(v, f"{at}.{k}" if at else k).items()}
    if isinstance(d, list) and any(isinstance(x, dict) for x in d):
        return {k2: v2 for i, v in enumerate(d) for k2, v2 in _flat(v, f"{at}[{v.get('name', i)}]").items()}
    return {at: d}


def lock_limits(path, accept=None):
    """Limits are fixed on first use. Any later change stops the gate until a person accepts it with a reason."""
    path, limits = Path(path), read_toml(path)
    sha = hashlib.sha256(json.dumps(limits, sort_keys=True).encode()).hexdigest()
    lock = path.with_name(path.name + ".lock")
    old = json.loads(lock.read_text(encoding="utf-8")) if lock.exists() else None
    if old and old["sha256"] != sha:
        a, b = _flat(old["limits"]), _flat(limits)
        diff = [f"{k}: {a.get(k, 'absent')} -> {b.get(k, 'absent')}" for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
        if not accept:
            raise Refused("the limits changed since they were locked. Fix the design, not the limit.\n  " + "\n  ".join(diff)
                          + "\n  If the design owner agreed to this change, run again with --accept-limits \"their reason\".")
        old["history"].append({"reason": accept, "changes": diff})
    if not old or old["sha256"] != sha:
        lock.write_text(json.dumps({"sha256": sha, "limits": limits, "history": old["history"] if old else []}, indent=1),
                        encoding="utf-8")
    return limits, sha


def finish(checks, title, json_path=None, extra=None):
    """Prints findings, worst first, and returns the exit code."""
    checks = sorted(checks, key=lambda c: ORDER[c.verdict])
    v = {c.verdict for c in checks}
    code = 1 if FAIL in v else 2 if INCONCLUSIVE in v or PASS not in v else 0
    left = sum(c.verdict == NOT_CHECKED for c in checks)
    print(f"{title}: {[PASS, FAIL, INCONCLUSIVE][code]}" + (f" ({left} not checked)" if left else ""))
    for c in checks:
        num = "" if c.value is None else f": {c.value:.4g} {c.unit}".rstrip() + (f" (limit {c.limit:g})" if c.limit is not None else "")
        print(f"  {c.verdict:<12} {c.name}{num}")
        for t in (c.where and f"where: {c.where}", c.note, c.fix and f"fix: {c.fix}"):
            if t:
                print(f"               {t}")
    if json_path:
        rows = [{k: getattr(c, k) for k in ("verdict", "suite", "name", "value", "limit", "unit", "where", "note", "fix")} for c in checks]
        Path(json_path).write_text(json.dumps({"verdict": [PASS, FAIL, INCONCLUSIVE][code], "checks": rows, **(extra or {})}, indent=1),
                                   encoding="utf-8")
    return code


def main(run, argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    try:
        return run(argv)
    except (Refused, ValueError, OSError, RuntimeError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
