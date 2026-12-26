import struct
data=open('agy','rb').read()
start=0xa380; size=0x1feda70; n=size//24
rel={}
for i in range(n):
    off,info,add=struct.unpack_from('<QQq', data, start+i*24)
    rel[off]=add
segs=[(0x0,0x0,0x104b7fe0),(0x104b7fe0,0x106b7fe0,0x2495680),(0x1294d660,0x12d4d660,0xbb0a4),(0x12a08740,0x13008740,0x159608),(0x12be1b10,0x133e1b10,0x3b71c40),(0x1679de80,0x1739de80,0x46c8),(0x167e4d00,0x175e4d00,0x13cd8),(0x167fa000,0x175f9000,0x53e8)]
def va2off(va):
    for off,vaddr,sz in segs:
        if vaddr <= va < vaddr+sz:
            return off + (va-vaddr)
    return None
def rv(va):
    raw=struct.unpack_from('<Q',data,va2off(va))[0]
    if raw==0 and va in rel: return rel[va]
    return raw
TYPES=0x10c6f210
ETY=0x12b128d0
def read_varint(va):
    o=va2off(va); v=0; s=0
    while True:
        b=data[o]; o+=1
        v |= (b & 0x7f) << s
        if b < 0x80: break
        s+=7
    return v, o-va2off(va)
def name_at(off):
    if off==0: return '', ''
    va=TYPES+off
    o=va2off(va)
    flags=data[o]
    l,c=read_varint(va+1)
    nva=va+1+c
    nm=data[va2off(nva):va2off(nva)+l].decode('utf8','replace')
    tag=''
    if flags & 2:
        tva=nva+l
        tl,tc=read_varint(tva+1)
        tag=data[va2off(tva+1+tc):va2off(tva+1+tc)+tl].decode('utf8','replace')
    return nm, tag

def type_info(va):
    o=va2off(va)
    size,ptrbytes=struct.unpack_from('<QQ',data,o)
    tflag=data[o+20]; kind=data[o+23]
    str_off=struct.unpack_from('<i',data,o+40)[0]
    ptrto=struct.unpack_from('<i',data,o+44)[0]
    return size, tflag, kind, str_off, ptrto

def desc_size(va):
    size,tflag,kind,_,_=type_info(va)
    if kind==17: base=72; add=0
    elif kind==18: base=64; add=0
    elif kind==19:
        o=va2off(va+48)
        inc,outc=struct.unpack_from('<HH',data,o)
        base=56; add=(inc + (outc & 0x7fff))*8
    elif kind==20:
        o=va2off(va+56)
        mptr=rv(va+56); mlen=struct.unpack_from('<Q',data,o+8)[0]
        base=80; add=mlen*8
    elif kind==21: base=136; add=0
    elif kind==22: base=56; add=0
    elif kind==23: base=56; add=0
    elif kind==25:
        o=va2off(va+56)
        flen=struct.unpack_from('<Q',data,o+8)[0]
        base=80; add=flen*24
    else: base=48; add=0
    ret=base
    mcount=0
    if tflag & 1:
        # UncommonType offset depends on kind
        off_unc={25:80,22:56,19:56,23:56,17:72,18:64,21:136,20:80}.get(kind,48)
        uo=va2off(va+off_unc)
        mcount=struct.unpack_from('<H',data,uo+4)[0]
        ret+=16
    ret+=add
    ret+=mcount*16
    return ret

def iter_types():
    va=TYPES+8
    va=(va+7)//8*8
    out=[]
    while va < ETY:
        va=(va+7)//8*8
        if va>=ETY: break
        try:
            size,tflag,kind,str_off,ptrto=type_info(va)
        except Exception as e:
            break
        nm,tag=name_at(str_off)
        out.append((va,kind,tflag,size,nm,tag))
        try:
            ds=desc_size(va)
        except Exception as e:
            print('BREAK at',hex(va),e); break
        if ds<=0:
            print('bad desc size',hex(va),kind); break
        va+=ds
    return out

if __name__=='__main__':
    ts=iter_types()
    print('n types',len(ts))
    for t in ts[:20]:
        print(hex(t[0]), t[1], t[2], t[3], t[4][:80])
    with open('/tmp/agy_gotypes.txt','w') as f:
        for va,kind,tflag,size,nm,tag in ts:
            f.write('%x %d %d %d %s\t%s\n'%(va,kind,tflag,size,nm,tag))
