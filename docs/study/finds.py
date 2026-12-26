import json,sys,collections
P=sys.argv[1]; mode=sys.argv[2]
def load(b):
    out=[]
    for f in ("sch","pcb","cross","thermal","emc"):
        d=json.load(open(f"{P}/before/{b}/{f}.json",encoding="utf-8"))
        for x in d.get("findings",[]): x["_f"]=f; out.append(x)
    return out
if mode=="sum":
    for b in ("servo","robot","h753"):
        F=load(b); c=collections.Counter(x.get("severity") for x in F); print(b,len(F),dict(c))
        for s in ("critical","high","error","warning"):
            k=collections.Counter(x.get("rule_id") for x in F if x.get("severity")==s)
            if k: print("  ",s,dict(k))
else:
    for x in load(mode):
        if x.get("severity") in ("critical","high","error","warning"):
            print(f"[{x['_f']}/{x.get('severity')}/{x.get('confidence')}] {x.get('rule_id')} {x.get('summary') or x.get('title')} || {str(x.get('description') or '')[:230]}".replace("\n"," "))
