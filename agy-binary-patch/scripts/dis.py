import subprocess, re, sys, bisect, struct

BIN='/home/lius/tmp/tmp1/tmp3/agy'
funcs=[]
with open('/tmp/agy_funcs.txt') as f:
    for line in f:
        a,s,name=line.rstrip('\n').split(' ',2)
        funcs.append((int(a,16),int(s),name))
funcs.sort()
addrs=[x[0] for x in funcs]

data=open(BIN,'rb').read()
# segments from readelf -l
segs=[(0x0,0x0,0x104b7fe0),(0x104b7fe0,0x106b7fe0,0x2495680),(0x1294d660,0x12d4d660,0xbb0a4),(0x12a08740,0x13008740,0x159608),(0x12be1b10,0x133e1b10,0x3b71c40),(0x1679de80,0x1739de80,0x46c8),(0x167e4d00,0x175e4d00,0x13cd8),(0x167fa000,0x175f9000,0x53e8)]
def va2off(va):
    for off,vaddr,sz in segs:
        if vaddr <= va < vaddr+sz:
            return off + (va-vaddr)
    return None
def rd_str(va, n=120):
    o=va2off(va)
    if o is None: return None
    end=data.find(b'\0', o, o+n)
    if end<0: end=o+n
    try: return data[o:end].decode('utf8','replace')
    except: return None
def fname(addr):
    i=bisect.bisect_right(addrs, addr)-1
    if i>=0 and funcs[i][0]<=addr<funcs[i][0]+funcs[i][1]:
        return funcs[i][2]+('+0x%x'%(addr-funcs[i][0]) if addr!=funcs[i][0] else '')
    return None

def dis(name_or_addr, extra=0):
    if isinstance(name_or_addr,str):
        hits=[x for x in funcs if name_or_addr in x[2]]
        if not hits:
            print('no func', name_or_addr); return
        for h in hits:
            print('=== %x %s (%d)'%(h[0],h[2],h[1]))
    else:
        addr=name_or_addr
        i=bisect.bisect_right(addrs, addr)-1
        a,s,nm=funcs[i]
        end=a+s+extra
        out=subprocess.run(['objdump','-d','--no-show-raw-insn','--start-address=%d'%a,'--stop-address=%d'%end,BIN],capture_output=True,text=True).stdout
        lines=out.splitlines()
        for ln in lines:
            m=re.search(r'call\s+([0-9a-f]+)', ln)
            if m:
                t=int(m.group(1),16)
                nm2=fname(t)
                if nm2: ln=ln+'  <<'+nm2
            m2=re.search(r'#\s+([0-9a-f]+)', ln)
            if m2:
                va=int(m2.group(1),16)
                s=rd_str(va)
                if s and len(s)>0 and all(32<=ord(c)<127 or c in '\n\t' for c in s):
                    ln=ln+'  ; "'+s.replace('\n','\\n')[:100]+'"'
            print(ln)
        return
    for h in hits[:20]:
        dis(h[0], extra)

if __name__=='__main__':
    arg=sys.argv[1]
    if arg.startswith('0x'): dis(int(arg,16))
    else: dis(arg)
