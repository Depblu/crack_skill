import gdb
gdb.execute("set pagination off")
gdb.execute("starti")
maps = gdb.execute("info proc mappings", to_string=True)
base=None
for ln in maps.splitlines():
    if '/home/lius/tmp/tmp1/tmp3/agy-exp' in ln:
        base=int(ln.split()[0],16); break
gdb.execute("break *%d"%(base+0xba57e40))
gdb.execute("continue")
inf=gdb.selected_inferior()
def rq(a): return int.from_bytes(inf.read_memory(a,8).tobytes(),'little')
def rd(a): return int.from_bytes(inf.read_memory(a,4).tobytes(),'little')
rdi=int(gdb.parse_and_eval("$rdi"))&0xffffffffffffffff
print("rdi", hex(rdi))
st=base+0x130c1660
print("static 0x3fd obj @", hex(st))
for off in (0x8,0x14,0x30,0x38,0x40,0x68,0x70):
    print("  off %#x: rdi=%d static=%d"%(off, rd(rdi+off) if off not in (0x38,) else rq(rdi+off), rd(st+off) if off not in (0x38,) else rq(st+off)))
p=rq(rdi+0x38); l=rq(rdi+0x40)
try: print("  rdi name:", inf.read_memory(p,min(l,64)).tobytes())
except Exception as e: print(e)
sp=rq(st+0x38); sl=rq(st+0x40)
try: print("  static name:", inf.read_memory(sp,min(sl,64)).tobytes())
except Exception as e: print(e)
gdb.execute("bt 4")
print("caller pc", hex(int(gdb.parse_and_eval("$rip"))))
gdb.execute("quit")
