import sys,re
sys.path.insert(0,"C:/Users/Jonathan/OneDrive/Documents/GitHub/pcb-verify")
def sx(t):
    out=[[]]
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)',t):
        if m[2]=="(": out.append([])
        elif m[2]==")":
            x=out.pop(); out[-1].append(x)
        else: out[-1].append(m[1] if m[1] is not None else m[3])
    return out[0][0]
n=sx(open(sys.argv[1],encoding="utf-8").read())
g=lambda l,k:[x for x in l if isinstance(x,list) and x and x[0]==k]
v=lambda l,k:(g(l,k) or [[k,""]])[0][1]
pins={}
for net in g(g(n,"nets")[0],"net"):
    for q in g(net,"node"): pins.setdefault(v(q,"ref"),[]).append((v(q,"pin"),v(q,"pinfunction"),v(net,"name")))
for c in g(g(n,"components")[0],"comp"):
    r=v(c,"ref"); f=v(c,"footprint").split(":")[-1][:34]
    print(r,"|",v(c,"value"),"|",f,"|"," ".join(f"{a}{'='+b if b and b!=a else ''}>{d}" for a,b,d in pins.get(r,[])))
