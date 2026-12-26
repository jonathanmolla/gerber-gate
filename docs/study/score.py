# Runs the checks of one copy of the code on every board and planted mistake.
#   score.py <pivot folder> <skills folder> <name of the result> [board ...] (add --sch for the schematic check alone)    then    score.py <pivot folder> diff <old> <new> [board ...]
import collections, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
P = sys.argv[1]
SCH = "--sch" in sys.argv and not sys.argv.remove("--sch")
BOARDS = {b: f"{P}/orig/{b}" for b in ("servo", "robot", "h753")}
BOARDS |= {"demo-" + d: f"{P}/demos/{d}" for d in sorted(os.listdir(P + "/demos"))}
BOARDS |= {"bad-" + d: f"{P}/planted/{d}" for d in sorted(os.listdir(P + "/planted"))}
BIG = ("demo-jetson", "demo-vme", "demo-cm5", "demo-tiny")     # schematic only: their board files take minutes


def find(d, ext):
    for top, dirs, files in os.walk(d):
        dirs.sort()
        pro = sorted(f[:-10] for f in files if f.endswith(".kicad_pro"))
        for n in pro + sorted(f[:-len(ext)] for f in files if f.endswith(ext)):
            if os.path.exists(f"{top}/{n}{ext}"):
                return f"{top}/{n}{ext}"


def run(name, S, tag):
    out = f"{P}/score/{tag}/{name}"
    os.makedirs(out, exist_ok=True)
    K = S + "/kicad/scripts/"
    def go(f, *a):
        if os.path.exists(f"{out}/{f}.json"):
            os.remove(f"{out}/{f}.json")
        r = subprocess.run([sys.executable, "-B", *a, "--output", f"{out}/{f}.json"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return "" if os.path.exists(f"{out}/{f}.json") else f"{f}: {r.stderr[-300:]}"
    sch, pcb = find(BOARDS[name], ".kicad_sch"), find(BOARDS[name], ".kicad_pcb")
    bad = [go("sch", K + "analyze_schematic.py", sch) if sch else "no schematic"]
    if pcb and not SCH and not name.startswith(BIG):
        bad.append(go("pcb", K + "analyze_pcb.py", pcb, "--full"))
        if not sch:
            return name, bad
        both = ["--schematic", out + "/sch.json", "--pcb", out + "/pcb.json"]
        bad += [go("cross", K + "cross_analysis.py", *both), go("thermal", K + "analyze_thermal.py", *both), go("emc", S + "/emc/scripts/analyze_emc.py", *both)]
    return name, [b for b in bad if b]


def load(tag, b):
    out = []
    for f in ("sch", "pcb", "cross", "thermal", "emc"):
        p = f"{P}/score/{tag}/{b}/{f}.json"
        if os.path.exists(p):
            out += json.load(open(p, encoding="utf-8")).get("findings", [])
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[2] == "diff":
        a, b, only = sys.argv[3], sys.argv[4], sys.argv[5:]
        key = lambda x: (x.get("severity"), x.get("rule_id"), re.sub(r"__unnamed_\d+", "_", x.get("summary") or "")[:230])
        for n in BOARDS:
            if only and not any(o in n for o in only) or not os.path.isdir(f"{P}/score/{b}/{n}"):
                continue
            A, B = load(a, n), load(b, n)
            c = lambda F: " ".join(f"{s[0]}{sum(1 for x in F if x.get('severity') == s)}" for s in ("error", "warning", "info"))
            ka, kb = collections.Counter(map(key, A)), collections.Counter(map(key, B))
            print(f"## {n}: {c(A)} -> {c(B)}")
            for sign, d in (("-", ka - kb), ("+", kb - ka)):
                for k, m in sorted(d.items(), key=lambda v: (str(v[0][1]), str(v[0]))):
                    if k[0] != "info" or "-DET" not in str(k[1]):
                        print("  ", sign, *k, f"x{m}" if m > 1 else "")
    else:
        S, tag, only = sys.argv[2], sys.argv[3], sys.argv[4:]
        todo = [b for b in BOARDS if not only or any(o in b for o in only)]
        with ThreadPoolExecutor(3) as ex:
            for n, bad in ex.map(lambda b: run(b, S, tag), todo):
                if bad:
                    print(n, bad)
        print(len(todo), "boards done")
