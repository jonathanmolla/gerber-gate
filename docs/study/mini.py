# Builds small test schematics from KiCad's own symbols, checks the wiring with KiCad's netlist,
# then runs the open source engine's schematic script on each. First argument: the pivot folder.
import re,sys,os,json,subprocess,shutil,uuid
from concurrent.futures import ThreadPoolExecutor
P=sys.argv[1]; ONLY=sys.argv[2:]; K="C:/Users/Jonathan/AppData/Local/Programs/KiCad/10.0"; CLI=K+"/bin/kicad-cli.exe"; LIB=K+"/share/kicad/symbols/"
SC=(os.environ.get("SKILLS") or P+"/dl/engine/skills")+"/kicad/scripts/"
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
T={}
def sym(lib,name):
    t=T.setdefault(lib,open(LIB+lib+".kicad_sym",encoding="utf-8").read()); i=t.index('(symbol "%s"\n'%name); s=t[i:end(t,i)]
    e=re.search(r'\(extends "([^"]+)"\)',s)
    if e:
        p=sym(lib,e[1]); s=p.replace('(symbol "%s'%e[1],'(symbol "%s'%name)
    return s
def pins(s,name):
    out=[]
    for m in re.finditer(r'\(symbol "%s_(\d+)_(\d+)"'%re.escape(name),s):
        b=s[m.start():end(s,m.start())]
        if int(m[2])>1: continue
        for q in re.finditer(r'\(pin \w+ \w+',b):
            z=b[q.start():end(b,q.start())]; a=re.search(r'\(at ([-\d.]+) ([-\d.]+)',z); out.append((int(m[1]),re.search(r'\(number "([^"]+)"',z)[1],float(a[1]),float(a[2])))
    return out
U=lambda:str(uuid.uuid4())
def build(parts,d,n="t"):
    root=U(); libs={}; body=[]; X=50.8
    for ref,lib,name,val,fp,net in parts:
        s=sym(lib,name); libs[lib+":"+name]=s.replace('(symbol "%s"'%name,'(symbol "%s:%s"'%(lib,name),1); ps=pins(s,name); units=sorted({u for u,*_ in ps if u}) or [1]
        for k in units:
            Y=76.2; prop=lambda a,v,h="":'(property "%s" "%s" (at %g %g 0) (effects (font (size 1.27 1.27)) %s))'%(a,v,X,Y,h)
            use=[p for p in ps if p[0] in (0,k)] if k==units[0] else [p for p in ps if p[0]==k]
            body.append('(symbol (lib_id "%s:%s") (at %g %g 0) (unit %d) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "%s") %s %s %s %s %s (instances (project "%s" (path "/%s" (reference "%s") (unit %d)))))'%(lib,name,X,Y,k,U(),prop("Reference",ref),prop("Value",val),prop("Footprint",fp,"(hide yes)"),prop("Datasheet","","(hide yes)")," ".join('(pin "%s" (uuid "%s"))'%(p[1],U()) for p in use),n,root,ref,k))
            for u,num,x,y in use:
                w=net.get(num); at="%g %g"%(round(X+x,4),round(Y-y,4))
                if w: body.append('(global_label "%s" (shape passive) (at %s 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid "%s"))'%(w,at,U()))
                else: body.append('(no_connect (at %s) (uuid "%s"))'%(at,U()))
            X+=60.96
    shutil.rmtree(d,ignore_errors=True); os.makedirs(d)
    open(f"{d}/{n}.kicad_sch","w",encoding="utf-8").write('(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0") (uuid "%s") (paper "A0") (lib_symbols %s) %s (sheet_instances (path "/" (page "1"))))'%(root,"\n".join(libs.values()),"\n".join(body)))
    open(f"{d}/{n}.kicad_pro","w").write('{"meta":{"filename":"%s.kicad_pro","version":1}}'%n)
G="GND"
RR=lambda r,v,a,b:(r,"Device","R",v,"Resistor_SMD:R_0603_1608Metric",{"1":a,"2":b})
CC=lambda r,v,a,b=G:(r,"Device","C",v,"Capacitor_SMD:C_0603_1608Metric",{"1":a,"2":b})
FLAG=lambda r,n:(r,"power","PWR_FLAG","PWR_FLAG","",{"1":n})
def J(r,*n,name="Conn_01x%02d_Pin",val=None): return (r,"Connector",name%len(n),val or name%len(n),"Connector_PinHeader_2.54mm:PinHeader_1x%02d_P2.54mm_Vertical"%len(n),{str(i+1):x for i,x in enumerate(n)})
EE=lambda sda,scl:("U1","Memory_EEPROM","24LC02","24LC02","Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",{"1":G,"2":G,"3":G,"4":G,"5":sda,"6":scl,"7":G,"8":"+3V3"})
PW=[J("J1","+3V3",G),FLAG("#FLG1","+3V3"),FLAG("#FLG2",G),CC("C1","100nF","+3V3")]
CAN=lambda *x:[("U1","Interface_CAN_LIN","SN65HVD230","SN65HVD230","Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",{"1":"TXD","2":G,"3":"+3V3","4":"RXD","5":None,"6":"CANL","7":"CANH","8":G}),J("J2","CANH","CANL"),J("J3","TXD","RXD"),*x,*PW]
OR=lambda a,k:[J("J1","+5V",G),FLAG("#FLG1","+5V"),FLAG("#FLG2",G),FLAG("#FLG3","OR_5V"),("D1","Device","D_Schottky","SS14","Diode_SMD:D_SMA",{"1":k,"2":a}),CC("C1","10uF","OR_5V"),CC("C2","22uF","+3V3"),("U1","Regulator_Switching","TLV62569DBV","TLV62569DBV","Package_TO_SOT_SMD:SOT-23-5",{"1":"OR_5V","2":G,"3":"SW","4":"OR_5V","5":"FB"}),("L1","Device","L","2.2uH","Inductor_SMD:L_1210_3225Metric",{"1":"SW","2":"+3V3"}),RR("R1","453k","+3V3","FB"),RR("R2","100k","FB",G)]
INV=lambda v:("U2","74xx","74HC04","74HC04","Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",{"1":"SIG","2":"OUT1","3":G,"5":G,"9":G,"11":G,"13":G,"7":G,"14":v})
MCU=lambda net:("U1","74xx","74HC04","74HC04","Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",{"1":"IN","2":net,"3":G,"5":G,"9":G,"11":G,"13":G,"7":G,"14":"+3V3"})
C5=[J("J4","+5V",G),FLAG("#FLG3","+5V"),CC("C2","100nF","+5V"),J("J5","IN","OUT1")]
USB=lambda *x:[("J1","Connector","USB_B","USB_B","Connector_USB:USB_B_OST_USB-B1HSxx_Horizontal",{"1":"VBUS","2":"USB_DM","3":"USB_DP","4":G}),("U1","Interface_USB","CP2102N-Axx-xQFN24","CP2102N","Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm",{"3":"USB_DP","4":"USB_DM","2":G,"25":G,"5":"+3V3","6":"+3V3","7":"+3V3","8":"VBUS"}),CC("C2","4.7uF","VBUS"),CC("C1","1uF","+3V3"),FLAG("#FLG1","VBUS"),FLAG("#FLG2",G),*x]
Q={
"i2c_ok (control)":[EE("SDA","SCL"),RR("R1","4.7k","+3V3","SDA"),RR("R2","4.7k","+3V3","SCL"),*PW],
"i2c_none (control, fault)":[EE("SDA","SCL"),J("J2","SDX","SCX"),*PW],
"i2c_0ohm: pull-ups behind 0 ohm links":[EE("SDA","SCL"),RR("R3","0R","SDA","BSDA"),RR("R4","0R","SCL","BSCL"),RR("R1","4.7k","+3V3","BSDA"),RR("R2","4.7k","+3V3","BSCL"),*PW],
"i2c_33ohm: pull-ups behind 33 ohm":[EE("SDA","SCL"),RR("R3","33","SDA","BSDA"),RR("R4","33","SCL","BSCL"),RR("R1","4.7k","+3V3","BSDA"),RR("R2","4.7k","+3V3","BSCL"),*PW],
"i2c_offboard #84":[EE("SDA","SCL"),J("J2","SDA","SCL"),*PW],
"can_term (control)":CAN(RR("R1","120","CANH","CANL")),
"can_none (control, fault)":CAN(),
"can_jumper #78":CAN(RR("R1","120","CANH","TERM"),J("JP1","TERM","CANL")),
"or_ok #77":OR("+5V","OR_5V"),
"or_reversed #77 (fault)":OR("OR_5V","+5V"),
"uln_3v3 #76":[MCU("SIG"),("U2","Transistor_Array","ULN2003A","ULN2003A","Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",{"1":"SIG","16":"COIL","8":G,"9":"+5V","2":G,"3":G,"4":G,"5":G,"6":G,"7":G}),J("J2","+5V","COIL"),*C5[:3],J("J5","IN"),*PW],
"3v3_into_5v #76":[MCU("SIG"),INV("+5V"),*C5,*PW],
"hct_3v3 #76":[MCU("SIG"),(*INV("+5V")[:3],"74HCT04",*INV("+5V")[4:]),*C5,*PW],
"txs0108 #84":[("U1","Logic_LevelTranslator","TXS0108EPW","TXS0108EPW","Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",{"1":"A1","2":"+3V3","3":"A2","18":"B2","19":"+5V","20":"B1","10":"+3V3","11":G}),J("J2","A1","A2"),J("J3","B1","B2"),*C5[:3],*PW],
"usb_b #61":USB(),
"nettie #50":[("NT1","Device","NetTie_2","NetTie_2","NetTie:NetTie-2_SMD_Pad0.5mm",{"1":"AVDD","2":"+3V3"}),("U1","Memory_EEPROM","24LC02","24LC02","Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",{"1":G,"2":G,"3":G,"4":G,"5":"SDA","6":"SCL","7":G,"8":"AVDD"}),RR("R1","4.7k","+3V3","SDA"),RR("R2","4.7k","+3V3","SCL"),*PW],
}
def nets(d):
    t=subprocess.run([sys.executable,"-I",P+"/nets.py",d+"/n.net"],capture_output=True,text=True,encoding="utf-8").stdout
    return t
def run(kv):
    k,parts=kv; d=f"{P}/mini/{re.split('[ :]',k)[0]}"
    try: build(parts,d)
    except Exception as e: return k,"BUILD "+repr(e),[],0
    r=subprocess.run([CLI,"sch","export","netlist","-o",d+"/n.net",d+"/t.kicad_sch"],capture_output=True,text=True,timeout=60)
    if not os.path.exists(d+"/n.net"): return k,"NETLIST "+(r.stdout+r.stderr)[-200:],[],0
    N=nets(d); want={(p[0],a,b) for p in parts for a,b in p[5].items() if b and p[0][0]!="#"}
    got={(l.split(" | ")[0],m[1],m[2]) for l in N.splitlines() for m in re.finditer(r'(?:^|\s)([^\s=>]+)(?:=[^>]*)?>(\S+)',l.rsplit(" | ",1)[-1])}
    bad=[w for w in want if (w[0],w[1],w[2]) not in got and (w[0],w[1],"/"+w[2]) not in got]
    subprocess.run([sys.executable,SC+"analyze_schematic.py",d+"/t.kicad_sch","--output",d+"/sch.json"],capture_output=True,timeout=60)
    F=json.load(open(d+"/sch.json",encoding="utf-8"))["findings"]
    return k,"wiring differs: %s"%bad[:4] if bad else "wiring as intended",F,1
NOISE=("DS-","SS-","LC-","RS-","NT-","TE-","XL-","PWR-")
if __name__=="__main__":
    with ThreadPoolExecutor(3) as ex:
        for k,msg,F,ok in ex.map(run,[(k,v) for k,v in Q.items() if not ONLY or any(o in k for o in ONLY)]):
            print(f"\n## {k} -- {msg}")
            for x in F:
                if x["rule_id"].startswith(NOISE): continue
                if x["severity"]!="info" or x["rule_id"][:2] in("LS","VM","PR","UC","US","NT","ES","EP","CN"): print("  ",x["severity"],x["rule_id"],(x.get("summary") or "")[:150])
