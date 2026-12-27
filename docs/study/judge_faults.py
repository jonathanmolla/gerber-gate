# each listed fault with the errors and warnings of the "before" version that name its parts or nets.
# "*" = only before the fix, "=" = also after it.   judge_faults.py <folder> <list> <tag> [names...]
import json, os, re, sys
sys.stdout.reconfigure(encoding="utf-8")
B, LIST, TAG, ONLY = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../skills/kicad/scripts"))
from repeats import by_place
KINDS = ("sch", "pcb", "cross", "thermal", "emc")


def load(d):
    out = []
    for f in KINDS:
        p = f"{B}/score/{TAG}/demo-{d}/{f}.json"
        if os.path.exists(p):
            for x in by_place(json.load(open(p, encoding="utf-8")).get("findings", [])):
                if x.get("severity") in ("error", "warning"):
                    out.append((x["severity"][0].upper(), x["rule_id"], re.sub(r"__unnamed_\d+", "_", x["summary"]), tuple(x.get("components") or [])))
    return out


for l in open(LIST, encoding="utf-8"):
    if not l.strip() or l[0] == "#":
        continue
    n, *_, faults = [x.strip() for x in l.split("|", 4)]
    if ONLY and n not in ONLY:
        continue
    b, a = load(n + "-before"), {x[1:3] for x in load(n + "-after")}
    print(f"## {n}: {len(b)} before, {len(a)} after")
    for f in re.split(r"; (?=\d+ )", faults):
        print("  >>", f)
        keys = set(re.findall(r"\b[A-Z]{1,4}\d{1,4}\b|\b[A-Z0-9]+_[A-Z0-9_]+\b", f))
        for m in re.finditer(r"\b([A-Z]+)(\d+) to \1(\d+)\b", f):
            keys |= {m[1] + str(i) for i in range(int(m[2]), int(m[3]) + 1)}
        for x in b:
            if keys & set(x[3]) or any(re.search(rf"(?<![A-Za-z0-9]){re.escape(k)}(?![A-Za-z0-9])", x[2]) for k in keys):
                print("     ", "=" if x[1:3] in a else "*", *x[:2], x[2][:190])
    only = [x for x in b if x[1:3] not in a]
    print("   only before:", len(only))
    for x in only[:14]:
        print("      *", *x[:2], x[2][:170])
