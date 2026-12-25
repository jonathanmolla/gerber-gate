# independent reference-plane coverage: samples each track every 0.25 mm, asks KiCad's saved fill on the neighbouring layer(s)
import pcbnew,sys,math,collections,json
b=pcbnew.LoadBoard(sys.argv[1]); kh={x["signal_net"]:x["coverage_pct"] for x in json.load(open(sys.argv[2],encoding="utf-8"))["findings"] if x["rule_id"]=="GP-001" and "signal_net" in x and "coverage_pct" in x}
cu=[l for l in b.GetEnabledLayers().CuStack()]; z=[(q,[l for l in cu if q.IsOnLayer(l)]) for q in b.Zones() if not q.GetIsRuleArea()]
pl=lambda n:not(n.startswith("/") or n.startswith("Net-"))
def hit(l,p,names): return any(l in L and pl(q.GetNetname()) and (not names or q.GetNetname() in names) and q.HitTestFilledArea(l,p,0) for q,L in z)
R=collections.defaultdict(lambda:[0,0,0,0,collections.Counter()])
for t in b.GetTracks():
    if t.GetClass()=="PCB_VIA" or t.GetNetname() not in kh: continue
    i=cu.index(t.GetLayer()); adj=[cu[j] for j in(i-1,i+1) if 0<=j<len(cu)]; a,c=t.GetStart(),t.GetEnd(); n=max(1,int(t.GetLength()/250000))
    for k in range(n+1):
        p=pcbnew.VECTOR2I(int(a.x+(c.x-a.x)*k/n),int(a.y+(c.y-a.y)*k/n)); r=R[t.GetNetname()]
        r[0]+=1; r[4][b.GetLayerName(t.GetLayer())]+=1
        r[1]+=any(hit(l,p,None) for l in adj); r[2]+=any(hit(l,p,("GND",)) for l in adj); r[3]+=any(hit(l,p,("GND",)) for l in cu if l!=t.GetLayer())
for n,r in sorted(R.items(),key=lambda x:kh[x[0]]): print(f"{n:22} tool {kh[n]:5}%  next layer any plane {100*r[1]//r[0]}%  next layer GND {100*r[2]//r[0]}%  GND on any layer {100*r[3]//r[0]}%",dict(r[4]))
