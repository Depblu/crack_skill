import subprocess, sys, bisect
BIN='/home/lius/tmp/tmp1/tmp3/agy'
funcs=[]
with open('/tmp/agy_funcs.txt') as f:
    for line in f:
        a,s,name=line.rstrip('\n').split(' ',2)
        funcs.append((int(a,16),int(s),name))
funcs.sort()
target=int(sys.argv[1],16)
pkgfilter=sys.argv[2] if len(sys.argv)>2 else None
# group contiguous ranges for functions matching pkgfilter
sel=[x for x in funcs if (pkgfilter is None or pkgfilter in x[2])]
ranges=[]
for a,s,n in sel:
    if ranges and ranges[-1][1]>=a:
        ranges[-1][1]=max(ranges[-1][1], a+s)
    else:
        ranges.append([a,a+s])
import re
for r0,r1 in ranges:
    out=subprocess.run(['objdump','-d','--no-show-raw-insn','--start-address=%d'%r0,'--stop-address=%d'%r1,BIN],capture_output=True,text=True).stdout
    for ln in out.splitlines():
        if re.search(r'#\s*%x\b'%target, ln):
            print(ln.strip())
