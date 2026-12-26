"""Cuts random tracks and vias out of board copies and compares the nets it calls unrouted with KiCad's own check.
cuts.py <pivot> <skills folder> <work folder> [copies per board]"""
import json, os, random, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

P, S, W, N = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 3
KICAD = os.path.expandvars("%LOCALAPPDATA%/Programs/KiCad/10.0/bin/kicad-cli.exe")
BOARDS = {"servo": "orig/servo", "robot": "orig/robot", "openair": "demos/openair-max", "stickhub": "demos/stickhub"}


def blocks(t):
    for m in re.finditer(r"^[ \t]+(?=\((?:segment|via|arc)\s)", t, re.M):
        i, depth = m.end(), 0
        for j in range(i, len(t)):
            depth += {"(": 1, ")": -1}.get(t[j], 0)
            if not depth:
                yield m.start(), j + 1
                break


def one(job):
    name, k = job
    src = f"{P}/{BOARDS[name]}"
    top, f = next((d, f) for d, _, fs in os.walk(src) for f in sorted(fs) if f.endswith(".kicad_pcb"))
    d = f"{W}/{name}{k}"
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    t = open(f"{top}/{f}", encoding="utf-8").read()
    cut = sorted(random.Random(f"{name}{k}").sample(list(blocks(t)), 12), reverse=True)
    for a, b in cut:
        t = t[:a] + t[b:]
    board = f"{d}/b.kicad_pcb"
    open(board, "w", encoding="utf-8", newline="\n").write(t)
    subprocess.run([KICAD, "pcb", "drc", "--format", "json", "-o", d + "/drc.json", board], capture_output=True)
    subprocess.run([sys.executable, "-B", S + "/kicad/scripts/analyze_pcb.py", board, "--full", "--output", d + "/pcb.json"], capture_output=True)
    kicad = {re.search(r"\[(.*?)\]", i["description"]).group(1) for u in json.load(open(d + "/drc.json", encoding="utf-8"))["unconnected_items"] for i in u["items"][:1]}
    ours = {x["nets"][0] for x in json.load(open(d + "/pcb.json", encoding="utf-8"))["findings"] if x["rule_id"] == "RT-001"}
    return f"{name}{k}: both {len(kicad & ours)}, only KiCad {sorted(kicad - ours)}, only ours {sorted(ours - kicad)}"


with ThreadPoolExecutor(3) as ex:
    for line in ex.map(one, [(b, k) for b in BOARDS for k in range(N)]):
        print(line, flush=True)
