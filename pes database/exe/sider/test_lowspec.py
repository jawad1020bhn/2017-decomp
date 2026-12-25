#!/usr/bin/env python3
"""Verification suite for LowSpecBoost.lua on PES2017.exe (1.04 & 1.05)."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

HERE = os.path.dirname(os.path.abspath(__file__))
LUA_PATH = os.path.join(HERE, "LowSpecBoost.lua")
ALL_OTHER_MODULES = sorted(f for f in os.listdir(HERE) if f.endswith(".lua") and f != "LowSpecBoost.lua")


class PEImage:
    def __init__(self, path):
        self.data = bytearray(open(path, "rb").read())
        pe = struct.unpack_from("<I", self.data, 0x3C)[0]
        nsec = struct.unpack_from("<H", self.data, pe + 6)[0]
        optsz = struct.unpack_from("<H", self.data, pe + 20)[0]
        self.ib = struct.unpack_from("<I", self.data, pe + 24 + 28)[0]
        so = pe + 24 + optsz
        self.secs = []
        for i in range(nsec):
            s = self.data[so + i * 40 : so + (i + 1) * 40]
            vsz, rva, rsz, rptr = struct.unpack_from("<IIII", s, 8)
            self.secs.append((self.ib + rva, self.ib + rva + vsz, self.ib + rva + rsz, rptr))

    def read(self, va, n):
        out = bytearray()
        for i in range(n):
            a = va + i
            for lo, vhi, rhi, rptr in self.secs:
                phi = (max(vhi, rhi) + 0xFFF) & ~0xFFF
                if lo <= a < rhi:
                    out.append(self.data[rptr + (a - lo)])
                    break
                if rhi <= a < phi:
                    out.append(0)
                    break
            else:
                return None
        return bytes(out)


def run_mod(pe, src_path=LUA_PATH, overrides=None, fail_at=None, shared=None):
    src = open(src_path, "r", encoding="utf-8").read()
    if overrides:
        for pat, repl in overrides:
            src, cnt = re.subn(pat, repl, src, count=1, flags=re.M)
            assert cnt == 1, f"override failed: {pat}"
    mem = shared if shared is not None else {}
    writes, logs = [], []
    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    g = lua.globals()
    g.log = lambda m: logs.append(m.decode("latin1") if isinstance(m, bytes) else str(m))
    mt = lua.table()

    def mr(a, n):
        a, n = int(a), int(n)
        out = bytearray()
        for i in range(n):
            x = a + i
            if x in mem:
                out.append(mem[x])
            else:
                b = pe.read(x, 1)
                if b is None:
                    return None
                out.append(b[0])
        return bytes(out)

    def mw(a, d):
        a = int(a)
        if isinstance(d, str):
            d = d.encode("latin1")
        if fail_at is not None and a == fail_at:
            return
        for i, b in enumerate(d):
            mem[a + i] = b
        writes.append((a, bytes(d)))

    mt[b"read"] = mr
    mt[b"write"] = mw
    g.memory = mt
    g.bit = lua.execute(
        b"return { band=function(a,b) return a&b end, bor=function(a,b) return a|b end, "
        b"bxor=function(a,b) return a~b end, lshift=function(a,b) return a<<b end, rshift=function(a,b) return a>>b end }"
    )
    mod = lua.execute(src.encode("utf-8"))
    ctx = lua.table()
    ctx[b"sider_dir"] = (HERE + "/").encode("latin1")
    ctx[b"register"] = lambda *a: None
    mod[b"init"](ctx)
    return mem, writes, logs


def main():
    if len(sys.argv) != 2:
        print("usage: test_lowspec.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])

    # 1. Default install & idempotency
    shared = {}
    mem, writes, logs = run_mod(pe, shared=shared)
    assert len(writes) == 2 and all(d == b"\xc2\x08\x00" for _, d in writes), (writes, logs)
    assert any("installed LowSpecBoost v1 (2 site(s)" in l for l in logs), logs
    _, writes2, logs2 = run_mod(pe, shared=shared)
    assert len(writes2) == 0 and any("already active (2 site(s) match)" in l for l in logs2), logs2

    # 2. Toggles & WRITE=false
    _, w, l = run_mod(pe, overrides=[(r"^local WRITE\s*=\s*true", "local WRITE = false")])
    assert len(w) == 0 and any("WRITE = false" in x for x in l), l
    _, w, l = run_mod(pe, overrides=[(r"^local ENABLED\s*=\s*true", "local ENABLED = false")])
    assert len(w) == 0 and any("disabled" in x for x in l), l
    _, w, _ = run_mod(pe, overrides=[(r"^local SKIP_SIDELINE_PROPS\s*=\s*true", "local SKIP_SIDELINE_PROPS = false")])
    assert len(w) == 1 and w[0][0] == 0x02f7f411, w
    _, w, _ = run_mod(pe, overrides=[(r"^local SKIP_CROWD_UPDATE\s*=\s*true", "local SKIP_CROWD_UPDATE = false")])
    assert len(w) == 1 and w[0][0] == 0x02f7f677, w
    print("ok 1 - default install, idempotency, WRITE/ENABLED/per-site toggles")

    # 3. Foreign-byte abort & atomic rollback
    pe_bad = PEImage(sys.argv[1])
    for lo, _, rhi, rptr in pe_bad.secs:
        if lo <= 0x02f7f411 < rhi:
            pe_bad.data[rptr + (0x02f7f411 - lo)] ^= 0xFF
            break
    _, w, l = run_mod(pe_bad)
    assert len(w) == 0 and any("unexpected bytes at MOB_MAIN_UPDATE" in x for x in l), l

    rb_mem, w, l = run_mod(pe, fail_at=0x02f7f677)
    assert any("rolled back" in x for x in l), l
    assert bytes(rb_mem[0x02f7f411 + i] for i in range(3)) == b"\x55\x89\xe5"
    print("ok 2 - foreign-byte abort & atomic rollback")

    # 4. Unicorn emulation: verify exact __thiscall ret 8 stack cleanup on both sites
    for addr in (0x02f7f411, 0x02f7f677):
        uc = Uc(UC_ARCH_X86, UC_MODE_32)
        base = addr & ~0xFFF
        uc.mem_map(base, 0x2000)
        raw = bytearray(pe.read(base, 0x2000))
        for i, b in enumerate(b"\xc2\x08\x00"):
            raw[addr - base + i] = b
        uc.mem_write(base, bytes(raw))
        stk = 0x10000000
        uc.mem_map(stk, 0x2000)
        ret_addr = 0xDEADBEEF
        esp0 = stk + 0x1000
        uc.mem_write(esp0, struct.pack("<III", ret_addr, 0x11111111, 0x22222222))
        uc.reg_write(UC_X86_REG_ESP, esp0)
        uc.reg_write(UC_X86_REG_ECX, 0x12345678)
        uc.emu_start(addr, ret_addr, count=2)
        assert uc.reg_read(UC_X86_REG_EIP) == ret_addr
        assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 12  # 4 (ret) + 8 (2 args)
    print("ok 3 - Unicorn emulation: ret 8 stack cleanup verified on both sites")

    # 5. 18-module coexistence (all sider/*.lua incl. MatchAI v5 + MLSimMatch v10 + LowSpecBoost v1)
    owners, shared = {}, {}
    for fn in ALL_OTHER_MODULES + ["LowSpecBoost.lua"]:
        _, w, l = run_mod(pe, src_path=os.path.join(HERE, fn), shared=shared)
        if fn == "LowSpecBoost.lua":
            assert len(w) == 2, l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all LowSpecBoost v1 tests passed")


if __name__ == "__main__":
    main()
