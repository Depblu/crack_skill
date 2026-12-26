import subprocess, re, sys
sys.path.insert(0,'/tmp')
import dis as D
def run(start, end):
    out=subprocess.run(['objdump','-d','--no-show-raw-insn','--start-address=%d'%start,'--stop-address=%d'%end,D.BIN],capture_output=True,text=True).stdout
    for ln in out.splitlines():
        m=re.search(r'call\s+([0-9a-f]+)', ln)
        if m:
            t=int(m.group(1),16); nm=D.fname(t)
            if nm: ln=ln+'  <<'+nm
        m2=re.search(r'#\s+([0-9a-f]+)', ln)
        if m2:
            va=int(m2.group(1),16); s=D.rd_str(va)
            if s and all(32<=ord(c)<127 for c in s): ln=ln+'  ; "'+s[:90]+'"'
        print(ln)
start=int(sys.argv[1],16); end=int(sys.argv[2],16)
run(start,end)
