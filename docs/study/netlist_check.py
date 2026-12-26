# does our wiring agree with KiCad's own netlist? One line for each board that differs.
# netlist_check.py <folder> <tag> <kicad-cli> [part of 2: 0 or 1]
import concurrent.futures as cf, glob, json, os, re, subprocess, sys
sys.stdout.reconfigure(encoding="utf-8")
B, TAG, K = sys.argv[1:4]
os.makedirs(B + "/nl", exist_ok=True)


def find(d, ext):   # the same choice as score.py
    for top, dirs, files in os.walk(d):
        dirs.sort()
        for n in sorted(f[:-10] for f in files if f.endswith(".kicad_pro")) + sorted(f[:-len(ext)] for f in files if f.endswith(ext)):
            if os.path.exists(f"{top}/{n}{ext}"):
                return f"{top}/{n}{ext}"


def one(d):
    n = os.path.basename(d)
    j = f"{B}/score/{TAG}/demo-{n}/sch.json"
    if not os.path.exists(j):
        return n, "no result"
    D = json.load(open(j, encoding="utf-8"))
    f = find(d, ".kicad_sch")
    o = f"{B}/nl/{n}.net"
    if os.path.exists(o):
        os.remove(o)
    try:
        subprocess.run([K, "sch", "export", "netlist", "-o", o, f], capture_output=True, timeout=80)
    except subprocess.TimeoutExpired:
        return n, "KiCad took too long"
    if not os.path.exists(o):
        return n, "KiCad cannot open it"
    s = open(o, encoding="utf-8").read()
    s = s[s.rfind("(nets"):] if "(nets" in s else ""
    kicad, ours = {}, {}
    for b in re.split(r"\(net\b", s)[1:]:
        p = frozenset(f"{a}.{c}" for a, c in re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', b))
        kicad.update(dict.fromkeys(p, p))
    for v in D["nets"].values():
        p = frozenset(f'{q["component"]}.{q["pin_number"]}' for q in v["pins"] if q["component"][0] != "#")
        ours.update(dict.fromkeys(p, p))
    both = set(kicad) & set(ours)
    bad = [x for x in sorted(both) if kicad[x] & both != ours[x] & both]
    if bad or set(kicad) - set(ours):
        return n, f"{len(both)} pins, {len(set(kicad) - set(ours))} only in KiCad, {len(bad)} connected differently: {bad[:5]}"
    return n, "" if both else "KiCad connects nothing on it either" if not kicad else "no pin in common"


L = sorted(glob.glob(B + "/demos/*-before"))
if len(sys.argv) > 4:
    L = L[int(sys.argv[4])::2]
with cf.ThreadPoolExecutor(2) as e:
    R = list(e.map(one, L))
for n, t in R:
    if t:
        print(n, "|", t)
print(sum(not t for _, t in R), "of", len(R), "agree")
