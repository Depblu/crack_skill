import gdb
gdb.execute("set pagination off")
gdb.execute("starti")
maps = gdb.execute("info proc mappings", to_string=True)
base=None
for ln in maps.splitlines():
    if '/home/lius/tmp/tmp1/tmp3/agy-exp' in ln:
        base=int(ln.split()[0],16); break
print("BASE", hex(base))
for off in (0xe16c740, 0xe16c860):
    gdb.execute("break *%d"%(base+off))
n=0
while n<12:
    try: gdb.execute("continue")
    except gdb.error: break
    n+=1
    try: rip=int(gdb.parse_and_eval("$rip"))
    except Exception: break
    off=rip-base
    inf=gdb.selected_inferior()
    rax=int(gdb.parse_and_eval("$rax")) & 0xffffffffffffffff
    rbx=int(gdb.parse_and_eval("$rbx")) & 0xffffffffffffffff
    rcx=int(gdb.parse_and_eval("$rcx")) & 0xffffffffffffffff
    print("HIT",hex(off),"rax",hex(rax),"rbx",hex(rbx),"rcx",hex(rcx))
    if off==0xe16c740:
        try:
            print("  map hdr:", inf.read_memory(rbx, 32).tobytes().hex())
        except Exception as e: print(e)
        try:
            print("  backend 0x58:", int.from_bytes(inf.read_memory(rax+0x58,1).tobytes(),'little'))
            print("  backend 0xf8:", int.from_bytes(inf.read_memory(rax+0xf8,8).tobytes(),'little'))
            p=int.from_bytes(inf.read_memory(rax+0xf0,8).tobytes(),'little')
            l=int.from_bytes(inf.read_memory(rax+0xf8,8).tobytes(),'little')
            if l<100: print("  backend name:", inf.read_memory(p,l).tobytes())
        except Exception as e: print(e)
gdb.execute("quit")
