import sys,re,collections
# usage: net.py file regex : members of matching nets, with part values
N=collections.defaultdict(list)
for l in open(sys.argv[1],encoding="utf-8"):
    r,v,f,p=[x.strip() for x in l.split(" | ")] if l.count(" | ")==3 else (l.split(" | ")+[""]*4)[:4]
    for q in p.split(" "):
        m=re.match(r"([^=>]+)(?:=[^>]*)?>(.*)",q)
        if m: N[m[2]].append(f"{r}.{m[1]}[{v}]")
for k in sorted(N):
    if re.search(sys.argv[2],k): print(k,"::"," ".join(N[k][:16]),"" if len(N[k])<17 else f"+{len(N[k])-16}")
