#!/usr/bin/env python3
"""Verification suite for NoReplayLogo.lua on PES2017.exe (1.04 & 1.05)."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_ECX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
)

HERE = os.path.dirname(os.path.abspath(__file__))
LUA_PATH = os.path.join(HERE, "NoReplayLogo.lua")
ALL_OTHER_MODULES = sorted(
    f for f in os.listdir(HERE) if f.endswith(".lua") and f != "NoReplayLogo.lua"
)

START_IN = 0x0410617E
START_OUT = 0x041061DE
UPDATE = 0x04106A16
IS_IDLE_OR_COVERED = 0x04105B03

PATCH_IN = b"\xc7\x41\x04\x02\x00\x00\x00\xb0\x01\xc2\x08\x00"
PATCH_OUT = b"\xc7\x41\x04\x00\x00\x00\x00\xb0\x01\xc2\x04\x00"
PATCH_UPD = b"\xc2\x04\x00"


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


def emulate_cycle(pe, patched_mem):
    """Run StartIn -> IsIdleOrCovered -> Update -> StartOut -> IsIdleOrCovered in Unicorn."""
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    base = 0x04105000
    size = 0x3000
    uc.mem_map(base, size)
    raw = bytearray(pe.read(base, size))
    for addr, val in patched_mem.items():
        if base <= addr < base + size:
            raw[addr - base] = val
    uc.mem_write(base, bytes(raw))

    obj = 0x20000000
    uc.mem_map(obj, 0x1000)
    uc.mem_write(obj, struct.pack("<II", 0x02267F04, 0))  # vtable, state=0

    stk = 0x10000000
    uc.mem_map(stk, 0x2000)
    ret_addr = 0xDEADBEEF
    esp0 = stk + 0x1000

    def call_this(fn, args):
        data = struct.pack("<I" + "I" * len(args), ret_addr, *args)
        uc.mem_write(esp0, data)
        uc.reg_write(UC_X86_REG_ESP, esp0)
        uc.reg_write(UC_X86_REG_ECX, obj)
        uc.reg_write(UC_X86_REG_EAX, 0xAAAAAAAA)
        uc.emu_start(fn, ret_addr, count=20)
        assert uc.reg_read(UC_X86_REG_EIP) == ret_addr, hex(fn)
        assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 4 + 4 * len(args), (
            hex(fn),
            hex(uc.reg_read(UC_X86_REG_ESP) - esp0),
        )
        return (
            uc.reg_read(UC_X86_REG_EAX) & 0xFF,
            struct.unpack("<I", uc.mem_read(obj + 4, 4))[0],
        )

    # StartIn(duration=0.5f, type=-1) -> ret 8, al=1, state=2
    al, st = call_this(START_IN, [0x3F000000, 0xFFFFFFFF])
    assert al == 1 and st == 2, (al, st)

    # Real FadeManager IsIdleOrCovered() must report ready (al=1) at state=2
    al, st = call_this(IS_IDLE_OR_COVERED, [])
    assert al == 1 and st == 2, (al, st)

    # Update(dt=1/60f) -> ret 4, leaves state=2 untouched
    _, st = call_this(UPDATE, [0x3C888889])
    assert st == 2, st

    # StartOut(duration=0.5f) -> ret 4, al=1, state=0
    al, st = call_this(START_OUT, [0x3F000000])
    assert al == 1 and st == 0, (al, st)

    # Real FadeManager IsIdleOrCovered() must report idle (al=1) at state=0
    al, st = call_this(IS_IDLE_OR_COVERED, [])
    assert al == 1 and st == 0, (al, st)


def main():
    if len(sys.argv) != 2:
        print("usage: test_replaylogo.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])

    # 1. Default install & idempotency
    shared = {}
    mem, writes, logs = run_mod(pe, shared=shared)
    assert writes == [
        (START_IN, PATCH_IN),
        (START_OUT, PATCH_OUT),
        (UPDATE, PATCH_UPD),
    ], (writes, logs)
    assert any("installed NoReplayLogo v1 (3 site(s), 27 bytes inline" in l for l in logs), logs
    _, writes2, logs2 = run_mod(pe, shared=shared)
    assert len(writes2) == 0 and any("already active (3 site(s) match)" in l for l in logs2), logs2

    # 2. WRITE=false & ENABLED=false
    _, w, l = run_mod(pe, overrides=[(r"^local WRITE\s*=\s*true", "local WRITE = false")])
    assert len(w) == 0 and any("WRITE = false" in x for x in l), l
    _, w, l = run_mod(pe, overrides=[(r"^local ENABLED\s*=\s*true", "local ENABLED = false")])
    assert len(w) == 0 and any("disabled" in x for x in l), l
    print("ok 1 - default install (27B inline), idempotency, WRITE/ENABLED toggles")

    # 3. Foreign-byte abort, partial-state abort & atomic rollback
    pe_bad = PEImage(sys.argv[1])
    for lo, _, rhi, rptr in pe_bad.secs:
        if lo <= START_OUT < rhi:
            pe_bad.data[rptr + (START_OUT - lo)] ^= 0xFF
            break
    _, w, l = run_mod(pe_bad)
    assert len(w) == 0 and any("unexpected bytes at WIPE_START_OUT" in x for x in l), l

    partial = {START_IN + i: b for i, b in enumerate(PATCH_IN)}
    _, w, l = run_mod(pe, shared=partial)
    assert len(w) == 0 and any("partial state detected" in x for x in l), l

    rb_mem, w, l = run_mod(pe, fail_at=UPDATE)
    assert any("rolled back 3 write(s)" in x for x in l), l
    assert bytes(rb_mem[START_IN + i] for i in range(12)) == pe.read(START_IN, 12)
    assert bytes(rb_mem[START_OUT + i] for i in range(12)) == pe.read(START_OUT, 12)
    print("ok 2 - foreign-byte abort, partial-state abort & atomic rollback")

    # 4. Unicorn emulation of full StartIn -> IsIdleOrCovered -> Update -> StartOut -> IsIdleOrCovered cycle
    emulate_cycle(pe, mem)
    print("ok 3 - Unicorn emulation: ret 8 / ret 4 / ret 4 & FadeManager state machine (0->2->0)")

    # 5. Full coexistence with all other Sider Lua modules (incl. LowSpecBoost & NoFoulReplay)
    owners, shared = {}, {}
    for fn in ALL_OTHER_MODULES + ["NoReplayLogo.lua"]:
        _, w, l = run_mod(pe, src_path=os.path.join(HERE, fn), shared=shared)
        if fn == "NoReplayLogo.lua":
            assert len(w) == 3, l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all NoReplayLogo v1 tests passed")


if __name__ == "__main__":
    main()
