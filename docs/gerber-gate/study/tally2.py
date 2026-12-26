# Verdicts for the second set of boards.   tally2.py <pivot folder> [tag]   Everything not named here is "judgement", judged by group.
import collections, json, os, re, sys
P, TAG = sys.argv[1], (sys.argv[2:] or ["new"])[0]
V = {}
def put(verdict, rule, board, *parts):
    for p in parts or ("",):
        V[rule, board, p] = verdict
put("real", "RT-001", "sf-adc"); put("real", "RT-001", "stm32dev")
put("real", "DC-002", "dmxio", "U1"); put("real", "DC-002", "echoguard"); put("real", "DC-002", "gem", "D12", "U1"); put("real", "DC-002", "gnssclock", "U13")
put("real", "DC-002", "stmlora", "U2"); put("real", "DC-002", "sf-redboard", "U7"); put("real", "DC-010", "espatx")
put("false", "DC-002", "openfc"); put("false", "DC-002", "solarmesh"); put("false", "VM-001", "openfc")
put("real", "PU-001", "pedal")
for b in ("espatx", "orbit", "stm32dev", "tokay", "sf-redboard"): put("false", "PU-001", b)
for b, r in (("diva", "J2"), ("gnssclock", "J1"), ("mitayi", "J2"), ("rpmicro", "J1"), ("orbit", "USB1"), ("openfc", "USB1")): put("real", "IO-001", b, r)
put("real", "XV-002", "gem"); put("real", "XV-004", "gem")
for b in ("sf-adc", "sf-diode", "sf-dvi", "sf-redboard", "sf-rfid", "sf-veml"): put("false", "XV-001", b)
put("false", "GP-005", "dmxio"); put("false", "PM-002", "mitayi"); put("not settled", "UC-003", "analog")
for b in ("espatx", "reflow", "ups"): put("false", "RS-001", b)
T, by, rules = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
for d in sorted(os.listdir(f"{P}/score/{TAG}")):
    b = d[5:]
    nets = json.load(open(f"{P}/score/{TAG}/{d}/sch.json", encoding="utf-8"))["nets"]
    for f in ("sch", "pcb", "cross", "thermal", "emc"):
        for x in json.load(open(f"{P}/score/{TAG}/{d}/{f}.json", encoding="utf-8"))["findings"]:
            if x["severity"] == "info": continue
            r = x["rule_id"]
            v = V.get((r, b, ""))
            for c in x["components"]: v = v or V.get((r, b, c))
            if r == "CK-003" and set(x["components"]) & {p["component"] for p in nets.get(x["nets"][0], {}).get("pins", [])}: v = "false"
            if r == "KD-001" and x["severity"] == "error" and b == "openfc": v = "real"
            v = v or "judgement"
            T[v] += 1; by[b][v] += 1; rules[r][v] += 1
print(sum(T.values()), dict(T))
for b, c in by.items(): print(f"| {b} | {sum(c.values())} | {c['real']} | {c['false']} | {c['judgement']} | {c['not settled']} |")
print({r: dict(c) for r, c in rules.items() if set(c) - {"judgement"}})
