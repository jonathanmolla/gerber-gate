# text-only pad positions from the board file, no KiCad load: prints nearest parts on a net
import sys,re,math
def pads(path):
    t=open(path,encoding="utf-8").read(); out=[]
    for blk in re.split(r'\n\s*\(footprint ',t)[1:]:
        m=re.search(r'\(property "Reference" "([^"]*)"|\(fp_text reference "([^"]*)"',blk); a=re.search(r'\n?\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)',blk)
        if not m or not a: continue
        x,y,r=float(a[1]),float(a[2]),math.radians(float(a[3] or 0))
        v=re.search(r'\(property "Value" "([^"]*)"|\(fp_text value "([^"]*)"',blk)
        for p in re.split(r'\(pad ',blk)[1:]:
            n=re.search(r'\(net (?:\d+ )?"([^"]*)"\)',p); q=re.search(r'\(at ([-\d.]+) ([-\d.]+)',p)
            if n and q:
                u,w=float(q[1]),float(q[2]); out.append((m[1] or m[2],(v[1] or v[2]) if v else "",p.split('"')[1],n[1],x+u*math.cos(r)+w*math.sin(r),y-u*math.sin(r)+w*math.cos(r)))
    return out
A=pads(sys.argv[1])
for s in sys.argv[2:]:
    r,net,pre=s.split("::"); S=[p for p in A if p[0]==r and p[3]==net]; best={}
    for p in A:
        if p[3]==net and p[0]!=r and p[0].startswith(pre):
            d=min((math.hypot(p[4]-q[4],p[5]-q[5]) for q in S),default=9e9); best[p[0]]=min(best.get(p[0],(9e9,))  ,(round(d,2),p[1]))
    print(s,sorted((v[0],k,v[1]) for k,v in best.items())[:5])
