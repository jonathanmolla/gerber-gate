"""Reads the stackup and design rules out of an Altium .PcbDoc, which KiCad's importer leaves behind."""
import re
import struct
from pathlib import Path

END, FREE = 0xFFFFFFFE, 0xFFFFFFFF


class AltiumError(ValueError):
    pass


def streams(path):
    """{'Folder/Name': bytes} for an OLE compound file. Damaged chains are refused, never followed forever."""
    raw = Path(path).read_bytes()
    if raw[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise AltiumError("not an Altium binary file")
    u32 = lambda o, n=1: struct.unpack_from(f"<{n}I", raw, o)
    size, mini = 1 << struct.unpack_from("<H", raw, 30)[0], 1 << struct.unpack_from("<H", raw, 32)[0]
    root_start, cutoff, mini_fat, dif = u32(48)[0], u32(56)[0], u32(60)[0], u32(68)[0]
    per = size // 4
    if size not in (512, 4096):
        raise AltiumError("unknown sector size")
    sector = lambda n: raw[(n + 1) * size:(n + 2) * size]
    limit = len(raw) // size + 1
    fat_at, seen = list(u32(76, 109)), 0
    while dif not in (END, FREE):
        seen += 1
        if seen > limit:
            raise AltiumError("damaged file")
        block = struct.unpack(f"<{per}I", sector(dif))
        fat_at += block[:-1]
        dif = block[-1]
    fat = [x for n in fat_at if n < 0xFFFFFFFC for x in struct.unpack(f"<{per}I", sector(n))]

    def chain(n, table, get):
        out, k = [], 0
        while n not in (END, FREE):
            k += 1
            if n >= len(table) or k > len(table):
                raise AltiumError("damaged file")
            out.append(get(n))
            n = table[n]
        return b"".join(out)

    d = chain(root_start, fat, sector)
    nodes = []
    for o in range(0, len(d), 128):
        n = struct.unpack_from("<H", d, o + 64)[0]
        nodes.append((d[o:o + max(0, n - 2)].decode("utf-16-le", "replace"), d[o + 66], *struct.unpack_from("<3I", d, o + 68), *struct.unpack_from("<2I", d, o + 116)))
    small = chain(nodes[0][5], fat, sector)
    m = chain(mini_fat, fat, sector)
    mfat = struct.unpack(f"<{len(m) // 4}I", m)
    out, todo, done = {}, [(nodes[0][4], "")], set()
    while todo:
        n, at = todo.pop()
        if n == FREE or n in done or n >= len(nodes):
            continue
        done.add(n)
        name, kind, left, right, child, start, length = nodes[n]
        todo += [(left, at), (right, at)]
        if kind == 1:
            todo.append((child, f"{at}{name}/"))
        elif kind == 2 and length:
            data = chain(start, mfat, lambda k: small[k * mini:(k + 1) * mini]) if length < cutoff else chain(start, fat, sector)
            out[at + name] = data[:length]
    return out


def fields(record):
    """|KEY=value|KEY=value| as a dict."""
    return {k.upper(): re.sub(r"[\x00-\x1f]", "", v).strip() for k, _, v in (p.partition("=") for p in record.split("|")) if k}


def records(data, prefix=0):
    """Text records, each with its length in front. Rule records have two extra bytes before that."""
    out, i = [], 0
    while i + prefix + 4 <= len(data):
        n = struct.unpack_from("<I", data, i + prefix)[0] & 0xFFFFFF
        i += prefix + 4
        out.append(fields(data[i:i + n].split(b"\0")[0].decode("cp1252", "replace")))
        i += n
    return out


def mm(text):
    m = re.fullmatch(r"\s*([-+\d.Ee]+)\s*(mil|mm)?\s*", text or "")
    return float(m[1]) * (1 if m[2] == "mm" else 0.0254) if m else None


class Design:
    """Stackup, rules, net classes and object counts of one .PcbDoc."""

    def __init__(self, path):
        s = streams(path)
        if "Board6/Data" not in s:
            raise AltiumError("no board record inside")
        self.board = {}
        for r in records(s["Board6/Data"]):
            self.board.update(r)
        self.rules = records(s.get("Rules6/Data", b""), 2)
        self.classes = {}
        for r in records(s.get("Classes6/Data", b"")):
            if r.get("KIND", "0") == "0":
                self.classes[r.get("NAME", "")] = [v for k, v in r.items() if re.fullmatch(r"M\d+", k)]
        n = lambda k: struct.unpack_from("<I", s[k])[0] if len(s.get(k, b"")) >= 4 else None
        self.count = {"parts": n("Components6/Header"), "nets": n("Nets6/Header"), "vias": n("Vias6/Header")}

    def stackup(self):
        """[(name, copper mm, {thickness, epsilon_r, loss_tangent, kind, material} below it or None)] from top to bottom."""
        b, out, n, seen = self.board, [], "1", set()
        loss = {}
        for k, v in b.items():
            if m := re.fullmatch(r"V9_STACK_LAYER(\d+)_NAME", k):
                loss[v] = b.get(f"V9_STACK_LAYER{m[1]}_DIELLOSSTANGENT")
        order = [b[k] for k in sorted((k for k in b if re.fullmatch(r"V9_STACK_LAYER\d+_NAME", k)), key=lambda k: int(re.findall(r"\d+", k)[1]))]
        while n != "0" and n not in seen and f"LAYER{n}NAME" in b:
            seen.add(n)
            g = lambda k: b.get(f"LAYER{n}{k}", "")
            name, below = g("NAME"), None
            if g("DIELTYPE") in ("1", "2") and mm(g("DIELHEIGHT")):
                under = order[order.index(name) + 1] if name in order[:-1] else None
                below = {"thickness": mm(g("DIELHEIGHT")), "epsilon_r": float(g("DIELCONST") or 0), "kind": "core" if g("DIELTYPE") == "1" else "prepreg",
                         "material": g("DIELMATERIAL"), "loss_tangent": float(loss.get(under) or 0),
                         "default": g("DIELCONST") == "4.800" and g("DIELHEIGHT") == "12.6mil"}
            out.append((name, mm(g("COPTHICK")), below))
            n = g("NEXT") or "0"
        return out

    def _scope(self, text):
        """An Altium query as a KiCad condition on A. None if any part of it is not understood."""
        text, out, i = text.strip(), [], 0
        if not text or text.lower() == "all":
            return ""
        token = re.compile(r"\s*(?:(InNetClass|InNet)\s*\(\s*'([^']*)'\s*\)|(\(|\)|\bor\b|\band\b))", re.I)
        while i < len(text):
            m = token.match(text, i)
            if not m:
                return None
            i = m.end()
            if m[1]:
                nets = [m[2]] if m[1].lower() == "innet" else self.classes.get(m[2])
                if not nets or any(re.search(r"[\"'*?\\\n]", n) for n in nets):
                    return None
                out.append("(" + " || ".join(f"A.NetName == '{n}'" for n in nets) + ")")
            else:
                out.append({"or": "||", "and": "&&"}.get(m[3].lower(), m[3]))
        return " ".join(out)

    def kicad_rules(self):
        """(KiCad rule file, names of carried rules, names left behind). KiCad lets the last match win, so priority 1 goes last."""
        make = {"Clearance": [("clearance", "GAP", None)], "Width": [("track_width", "MINLIMIT", "MAXLIMIT")], "HoleSize": [("hole_size", "MINLIMIT", "MAXLIMIT")],
                "HoleToHoleClearance": [("hole_to_hole", "GAP", None)], "MinimumAnnularRing": [("annular_width", "MINIMUMRING", None)],
                "BoardOutlineClearance": [("edge_clearance", "GAP", None)], "RoutingVias": [("via_diameter", "MINWIDTH", None), ("hole_size", "MINHOLEWIDTH", None)]}
        out, took, left, partial = ["(version 1)"], [], [], set()
        for r in sorted((r for r in self.rules if r.get("RULEKIND") in make and r.get("ENABLED") == "TRUE"), key=lambda r: (r["RULEKIND"], -int(r.get("PRIORITY") or 1))):
            name = re.sub(r'["\\]', "", r.get("NAME", r["RULEKIND"]))
            a, b = (self._scope(r.get(f"SCOPE{k}EXPRESSION", "All")) for k in (1, 2))
            if a is None or b or b is None or (r["RULEKIND"] == "HoleSize" and r.get("ABSOLUTEVALUES") != "TRUE"):
                left.append(name)
                partial.add(r["RULEKIND"])
                continue
            for kind, low, high in make[r["RULEKIND"]]:
                lo, hi = mm(r.get(low)), mm(r.get(high)) if high else None
                if lo is None:
                    left.append(name)
                    continue
                cond = " && ".join(x for x in (a and f"({a})", r["RULEKIND"] == "RoutingVias" and "A.Type == 'Via'") if x)
                out.append((r["RULEKIND"], f'(rule "Altium {name}" ' + (f'(condition "{cond}") ' if cond else "") + f"(constraint {kind} (min {lo:.4f}mm)" + (f" (max {hi:.4f}mm)" if hi else "") + "))"))
                took.append(name)
        # a rule whose exceptions are missing says so in its name, which KiCad repeats in every finding
        out = [out[0]] + [t.replace('" (con', ' (exceptions left behind)" (con', 1) if k in partial else t for k, t in out[1:]]
        return "\n".join(out) + "\n", list(dict.fromkeys(took)), list(dict.fromkeys(left))


def stackup_text(rows, copper):
    """KiCad's stackup block for copper layers listed top to bottom."""
    q = lambda s: '"' + re.sub(r'["\\]', "", s) + '"'
    out = []
    for k, ((_, cu, below), layer) in enumerate(zip(rows, copper)):
        out.append(f'(layer "{layer}" (type "copper") (thickness {cu:.5g}))')
        if below:
            tan = f' (loss_tangent {below["loss_tangent"]:g})' if below["loss_tangent"] else ""
            out.append(f'(layer "dielectric {k + 1}" (type "{below["kind"]}") (thickness {below["thickness"]:.5g}) (material {q(below["material"] or "unknown")}) (epsilon_r {below["epsilon_r"]:g}){tan})')
    return "(stackup " + " ".join(out) + ")"
