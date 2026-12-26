import re,sys,os,json,subprocess,shutil
from concurrent.futures import ThreadPoolExecutor
P=sys.argv[1]; PY=sys.executable; CLI="C:/Users/Jonathan/AppData/Local/Programs/KiCad/10.0/bin/kicad-cli.exe"
SRC={"servo":"servo_manager","robot":"motor-driver"}
def end(t,i):
    d=0;q=False
    while True:
        c=t[i]
        if q:
            if c=="\\": i+=1
            elif c=='"': q=False
        elif c=='"': q=True
        elif c=="(": d+=1
        elif c==")":
            d-=1
            if d==0: return i+1
        i+=1
def inst(t,ref):
    for m in re.finditer(r'\(symbol\s*\((?:lib_name|lib_id)',t):
        e=end(t,m.start()); b=t[m.start():e]
        if re.search(r'\(property "Reference" "%s"'%re.escape(ref),b): return m.start(),e
    raise SystemExit("no "+ref)
def value(t,ref,v):
    a,e=inst(t,ref); b=re.sub(r'(\(property "Value" )"[^"]*"',lambda m:m[1]+'"%s"'%v,t[a:e],count=1); return t[:a]+b+t[e:]
def drop(t,ref):
    a,e=inst(t,ref); return t[:a]+t[e:]
def swap(t,ref,mp):
    a,e=inst(t,ref); b=t[a:e]; n=(re.search(r'\(lib_name "([^"]+)"',b) or re.search(r'\(lib_id "([^"]+)"',b))[1]
    new=n+"_X"; i=t.index('(symbol "%s"'%n); j=end(t,i); L=t[i:j]; short=n.split(":")[-1]
    M=L.replace('(symbol "%s"'%n,'(symbol "%s"'%("X_"+short),1).replace('(symbol "%s_'%short,'(symbol "X_%s_'%short)
    M=re.sub(r'\(number "([^"]+)"',lambda m:'(number "%s"'%mp.get(m[1],m[1]),M)
    if '(lib_name' in b: b=re.sub(r'\(lib_name "[^"]+"','(lib_name "X_%s"'%short,b)
    else: b=re.sub(r'\(lib_id ',r'(lib_name "X_%s") (lib_id '%short,b,count=1)
    t=t[:a]+b+t[e:]; return t[:i]+L+"\n"+M+t[j:]
def label(t,old,new):
    i=t.index('(label "%s"'%old); return t[:i]+'(label "%s"'%new+t[i+len('(label "%s"'%old):]
two={"1":"2","2":"1"}
C=[("servo","divider","R4 makes the 5 V supply 3.3 V",lambda t:value(t,"R4","2.2k")),
("servo","boot","IC1 bootstrap capacitor C2 missing",lambda t:drop(t,"C2")),
("servo","polar","C1 (tantalum) backwards",lambda t:swap(t,"C1",two)),
("servo","rating","C5 is a 6.3 V part on the 12 V supply",lambda t:value(t,"C5","10uF 6.3V")),
("robot","fet","reverse-protection FET Q1 backwards",lambda t:swap(t,"Q1",{"1":"5","2":"6","3":"7","5":"1","6":"2","7":"3"})),
("robot","zener","zener D5 backwards",lambda t:swap(t,"D5",two)),
("robot","led","LED D1 backwards",lambda t:swap(t,"D1",two)),
("robot","flash","flash data in and out swapped at U6",lambda t:swap(t,"U6",{"5":"2","2":"5"})),
("robot","sleep","U1's sleep input not connected to the processor",lambda t:label(t,"M1_ENABLE","M1_EN")),
("robot","crystal","crystal capacitor C21 is 300 pF",lambda t:value(t,"C21","300pF")),
("robot","fault","pull-up R9 on U1's open-drain fault output missing",lambda t:drop(t,"R9")),
("robot","reglow","U3's bootstrap capacitor C8 missing",lambda t:drop(t,"C8"))]
def run(c):
    b,k,what,f=c; d=f"{P}/planted/{k}"; shutil.rmtree(d,ignore_errors=True); os.makedirs(d); n=SRC[b]
    t=open(f"{P}/orig/{b}/{n}.kicad_sch",encoding="utf-8").read(); open(f"{d}/{n}.kicad_sch","w",encoding="utf-8",newline="\n").write(f(t)); shutil.copy(f"{P}/orig/{b}/{n}.kicad_pro",d)
    r=subprocess.run([CLI,"sch","export","netlist","-o",f"{d}/n.net",f"{d}/{n}.kicad_sch"],capture_output=True,text=True)
    if not os.path.exists(f"{d}/n.net"): return c,None,r.stderr[-200:],[]
    g=lambda x:set(subprocess.run([PY,"-I",f"{P}/nets.py",x],capture_output=True,text=True,encoding="utf-8").stdout.splitlines())
    diff=sorted(g(f"{d}/n.net")-g(f"{P}/{b}.net"))
    subprocess.run([PY,f"{P}/dl/kicad-happy/skills/kicad/scripts/analyze_schematic.py",f"{d}/{n}.kicad_sch","--output",f"{d}/sch.json"],capture_output=True)
    key=lambda x:(x.get("rule_id"),re.sub(r"__unnamed_\d+","_",x.get("summary") or ""),x.get("severity"))
    F=lambda p:[x for x in json.load(open(p,encoding="utf-8"))["findings"]]
    old={key(x) for x in F(f"{P}/before/{b}/sch.json")}; new=[key(x) for x in F(f"{d}/sch.json") if key(x) not in old]
    return c,diff,"",new
with ThreadPoolExecutor(3) as ex:
    for c,diff,err,new in ex.map(run,C):
        print(f"\n### {c[0]}/{c[1]}: {c[2]}"); 
        if diff is None: print("  BROKEN",err); continue
        print("  changed:",len(diff),"parts:",[x[:110] for x in diff[:3]])
        for x in new: print("  NEW",x[2],x[0],x[1][:210])
        if not new: print("  nothing new reported")
