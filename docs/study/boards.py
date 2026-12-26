# Board-file tests on edited copies of servo and robot. First argument: the pivot folder.
import re,sys,os,json,subprocess,shutil
from concurrent.futures import ThreadPoolExecutor
P=sys.argv[1]; S=P+"/dl/kicad-happy/skills/"; CLI="C:/Users/Jonathan/AppData/Local/Programs/KiCad/10.0/bin/kicad-cli.exe"
N={"servo":"servo_manager","robot":"motor-driver"}
def val(t,ref,v):
    for m in re.finditer(r'\(footprint "',t):
        j=t.find('(footprint "',m.end()); b=t[m.start():j if j>0 else len(t)]
        if re.search(r'\((?:property "Reference"|fp_text reference) "%s"'%ref,b):
            n,c=re.subn(r'(\((?:property "Value"|fp_text value) )"[^"]*"',lambda q:q[1]+'"%s"'%v,b,count=1); assert c; return t[:m.start()]+n+t[m.start()+len(b):]
    raise SystemExit(ref)
def refs(t): return re.sub(r'(\((?:property "Reference"|fp_text reference) ")(C|IC|U)(\d+)"',r'\1\2_A_\3"',t)
def mask(t):
    z='(zone (net 0) (net_name "") (layer "B.Mask") (uuid "11111111-2222-3333-4444-555555555555") (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts %s)) (filled_polygon (layer "B.Mask") (pts %s)))'
    xs=[(float(a),float(b)) for a,b in re.findall(r'\(gr_line \(start ([-\d.]+) ([-\d.]+)\)',t)] or [(float(a),float(b)) for a,b in re.findall(r'\(start ([-\d.]+) ([-\d.]+)\)',t)]
    x0,x1,y0,y1=min(a for a,_ in xs),max(a for a,_ in xs),min(b for _,b in xs),max(b for _,b in xs)
    q=" ".join("(xy %g %g)"%c for c in((x0,y0),(x1,y0),(x1,y1),(x0,y1))); k=t.rstrip().rindex(")"); return t[:k]+z%(q,q)+")\n"
C=[("servo","same (control)",lambda t:t),("servo","refs renamed C5 to C_A_5, IC1 to IC_A_1 (#72)",refs),("servo","ground net named <GND> (#72)",lambda t:t.replace('"GND"','"<GND>"')),
("servo","whole bottom side bare of solder mask (#85)",mask),("robot","same (control)",lambda t:t),
("robot","PESD5V part beside J14 (control)",lambda t:val(val(t,"R6","PESD5V0"),"R5","PESD5V0")),("robot","SMAJ part beside J14 (#80)",lambda t:val(val(t,"R6","SMAJ6.0A"),"R5","SMAJ6.0A"))]
def run(a):
    i,(b,k,f)=a; d=f"{P}/mini/board{i}"; shutil.rmtree(d,ignore_errors=True); os.makedirs(d); n=N[b]; t=open(f"{P}/orig/{b}/{n}.kicad_pcb",encoding="utf-8").read(); u=f(t)
    open(f"{d}/{n}.kicad_pcb","w",encoding="utf-8",newline="\n").write(u); shutil.copy(f"{P}/orig/{b}/{n}.kicad_pro",d)
    r=subprocess.run([sys.executable,S+"kicad/scripts/analyze_pcb.py",f"{d}/{n}.kicad_pcb","--full","--output",d+"/pcb.json"],capture_output=True,text=True)
    subprocess.run([sys.executable,S+"emc/scripts/analyze_emc.py","--pcb",d+"/pcb.json","--schematic",f"{P}/before/{b}/sch.json","--output",d+"/emc.json"],capture_output=True)
    c={}; J=[json.load(open(d+x,encoding="utf-8")) for x in("/pcb.json","/emc.json")]
    for x in J[0]["findings"]+J[1]["findings"]:
        if x["severity"]!="info": c[x["rule_id"]+" "+x["severity"]]=c.get(x["rule_id"]+" "+x["severity"],0)+1
    io=[x["components"] for x in J[1]["findings"] if x["rule_id"]=="IO-001" and x["severity"]!="info"]; m=[x.get("summary") for x in J[0]["findings"]+J[1]["findings"] if "mask" in json.dumps(x).lower()][:4]
    v=subprocess.run([CLI,"pcb","drc","--format","json","--severity-all","-o",d+"/drc.json",f"{d}/{n}.kicad_pcb"],capture_output=True,text=True) if i==3 else None
    e=""
    if v and os.path.exists(d+"/drc.json"):
        D=json.load(open(d+"/drc.json",encoding="utf-8")); e=" KiCad DRC:"+str({y:sum(1 for w in D["violations"] if w["type"]==y) for y in {w["type"] for w in D["violations"]}})
    return b,k,u!=t,c,"decoupling entries %d"%len(J[0].get("decoupling_placement") or []),io,m,e
with ThreadPoolExecutor(3) as ex:
    for r in ex.map(run,enumerate(C)): print("##",*r,sep="  ")
for b in N:
    d=f"{P}/mini/gerb_{b}"; shutil.rmtree(d,ignore_errors=True); os.makedirs(d)
    subprocess.run([CLI,"pcb","export","gerbers","-o",d+"/",f"{P}/orig/{b}/{N[b]}.kicad_pcb"],capture_output=True); subprocess.run([CLI,"pcb","export","drill","-o",d+"/",f"{P}/orig/{b}/{N[b]}.kicad_pcb"],capture_output=True)
    subprocess.run([sys.executable,S+"kicad/scripts/analyze_gerbers.py",d,"--output",d+"/g.json"],capture_output=True)
    print("## gerbers",b,[(x["rule_id"],x["severity"],x.get("summary")) for x in json.load(open(d+"/g.json",encoding="utf-8"))["findings"]])
