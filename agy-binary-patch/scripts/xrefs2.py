import sys, numpy as np
path=sys.argv[1]
targets=[int(x,16) for x in sys.argv[2:]]
size=0x104b7fe0
mm=np.memmap(path, dtype=np.uint8, mode='r')
CH=4*1024*1024
res={t:[] for t in targets}
for base in range(0, size-8, CH):
    end=min(base+CH+8, size)
    b=np.asarray(mm[base:end])
    n=len(b)-7
    v=(b[0:n].astype(np.int64) | (b[1:n+1].astype(np.int64)<<8) | (b[2:n+2].astype(np.int64)<<16) | (b[3:n+3].astype(np.int64)<<24))
    v=np.where(v>=2**31, v-2**32, v)
    pos=np.arange(base, base+n, dtype=np.int64)
    for t in targets:
        for e in (4,5,6,7):
            h=np.nonzero(pos+e+v==t)[0]
            if len(h): res[t].extend([int(base+int(x)) for x in h])
for t in targets:
    print(hex(t), [hex(x) for x in sorted(set(res[t]))][:40])
