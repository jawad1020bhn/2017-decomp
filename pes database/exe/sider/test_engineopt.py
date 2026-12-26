#!/usr/bin/env python3
"""Verification suite for EngineOpt.lua v1 on PES2017.exe (1.04 & 1.05)."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engineopt_cave as ec  # noqa: E402

LUA_PATH = os.path.join(HERE, "EngineOpt.lua")
ALL_OTHER_MODULES = sorted(
    f for f in os.listdir(HERE) if f.endswith(".lua") and f != "EngineOpt.lua"
)

MIRROR_RENDER = 0x03E32848
LIGHTEFFECT_RENDER = 0x03E3977F
AVGLUM_RENDER = 0x03E34E99
SPIN_SAMPLE = 0x041987A7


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


def emu_sampler_hook(pe, patched_mem, hook_va, cave_va, mip_filter, bias_bits, max_mip, max_aniso):
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    for page in {hook_va & ~0xFFF, cave_va & ~0xFFF}:
        uc.mem_map(page, 0x2000)
        raw = bytearray(pe.read(page, 0x2000))
        for a, b in patched_mem.items():
            if page <= a < page + 0x2000:
                raw[a - page] = b
        uc.mem_write(page, bytes(raw))
    data_page = 0x20000000
    uc.mem_map(data_page, 0x1000)
    edi = data_page
    esi = data_page + 0x100
    uc.mem_write(edi + 0x18, struct.pack("<IIII", mip_filter, bias_bits, max_mip, max_aniso))
    uc.mem_write(esi, struct.pack("<I", 0xDEADBEEF))
    stk = 0x10000000
    uc.mem_map(stk, 0x1000)
    esp0 = stk + 0x800
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.reg_write(UC_X86_REG_EDI, edi)
    uc.reg_write(UC_X86_REG_ESI, esi)
    uc.reg_write(UC_X86_REG_EAX, 0x11111111)
    uc.reg_write(UC_X86_REG_ECX, 0x22222222)
    uc.emu_start(hook_va, hook_va + 5, count=20)
    assert uc.reg_read(UC_X86_REG_EIP) == hook_va + 5
    assert uc.reg_read(UC_X86_REG_EAX) == 0xDEADBEEF
    assert uc.reg_read(UC_X86_REG_ESP) == esp0
    return uc.reg_read(UC_X86_REG_ECX)


def emu_ret4(pe, addr, patch_bytes):
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    base = addr & ~0xFFF
    uc.mem_map(base, 0x2000)
    raw = bytearray(pe.read(base, 0x2000))
    for i, b in enumerate(patch_bytes):
        raw[addr - base + i] = b
    uc.mem_write(base, bytes(raw))
    stk = 0x10000000
    uc.mem_map(stk, 0x2000)
    ret_addr = stk + 0x1F00
    esp0 = stk + 0x1000
    uc.mem_write(esp0, struct.pack("<II", ret_addr, 0xCAFEBABE))
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.emu_start(addr, ret_addr, count=4)
    assert uc.reg_read(UC_X86_REG_EIP) == ret_addr
    assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 8


def main():
    if len(sys.argv) != 2:
        print("usage: test_engineopt.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])

    # 1. Exact cave byte match vs engineopt_cave.py (with MAX_MIP_LEVEL=1 so all 3 caves checked)
    mem_all, w_all, l_all = run_mod(
        pe, overrides=[(r"^local MAX_MIP_LEVEL\s*=\s*0", "local MAX_MIP_LEVEL = 1")]
    )
    for nm, addr, exp in [
        ("MIPBIAS", ec.MIPBIAS_CAVE, ec.build_mipbias_cave(0x3F800000)),
        ("MAXMIP", ec.MAXMIP_CAVE, ec.build_maxmip_cave(1)),
        ("MAXANISO", ec.MAXANISO_CAVE, ec.build_maxaniso_cave(1)),
    ]:
        got = bytes(mem_all[addr + i] for i in range(len(exp)))
        assert got == exp, f"{nm} mismatch:\n  got={got.hex()}\n  exp={exp.hex()}"
    print(f"ok 1 - all 3 sampler caves match engineopt_cave.py byte-for-byte ({33+23+17} B)")

    # 2. Default install, idempotency, live refresh, invalid guards & rollback
    shared = {}
    mem, writes, logs = run_mod(pe, shared=shared)
    # 2 caves + 2 hooks + 2 postFX + 42 spinlocks = 48 ops
    assert len(writes) == 48, (len(writes), logs)
    assert any("installed EngineOpt v1 (48 op(s), 0 already active" in l for l in logs), logs
    assert any("avglum_skip=false" in l and "max_mip=0" in l for l in logs), logs
    _, w2, l2 = run_mod(pe, shared=shared)
    assert len(w2) == 0 and any("already active (48 op(s) match)" in l for l in l2), l2

    # Refresh MIP_LOD_BIAS "1.0" -> "1.5" & SPINLOCK_LIMIT 64 -> 128
    _, w_ref, _ = run_mod(
        pe,
        shared=shared,
        overrides=[
            (r'^local MIP_LOD_BIAS\s*=\s*"1\.0"', 'local MIP_LOD_BIAS = "1.5"'),
            (r"^local SPINLOCK_LIMIT\s*=\s*64", "local SPINLOCK_LIMIT = 128"),
        ],
    )
    assert len(w_ref) == 43, len(w_ref)  # 1 cave + 42 spinlocks

    # Invalid configs
    for pat, repl in [
        (r'^local MIP_LOD_BIAS\s*=\s*"1\.0"', 'local MIP_LOD_BIAS = "9.9"'),
        (r"^local MAX_ANISOTROPY\s*=\s*1", "local MAX_ANISOTROPY = 8"),
        (r"^local MAX_MIP_LEVEL\s*=\s*0", "local MAX_MIP_LEVEL = 5"),
        (r"^local SPINLOCK_LIMIT\s*=\s*64", "local SPINLOCK_LIMIT = 1"),
    ]:
        _, w_bad, _ = run_mod(pe, overrides=[(pat, repl)])
        assert len(w_bad) == 0, (pat, w_bad)

    # Foreign-byte abort & atomic rollback
    pe_bad = PEImage(sys.argv[1])
    for lo, _, rhi, rptr in pe_bad.secs:
        if lo <= MIRROR_RENDER < rhi:
            pe_bad.data[rptr + (MIRROR_RENDER - lo)] ^= 0xFF
            break
    _, w_dirty, l_dirty = run_mod(pe_bad)
    assert len(w_dirty) == 0 and any("unexpected bytes at MIRROR_RENDER" in x for x in l_dirty), l_dirty

    rb_mem, _, l_rb = run_mod(pe, fail_at=SPIN_SAMPLE + 2)
    assert any("rolled back" in x for x in l_rb), l_rb
    assert bytes(rb_mem[MIRROR_RENDER + i] for i in range(3)) == b"\x53\x89\xe3"
    assert bytes(rb_mem[ec.MIPBIAS_HOOK + i] for i in range(5)) == b"\x8b\x4f\x1c\x8b\x06"
    assert bytes(rb_mem.get(SPIN_SAMPLE + 2 + i, pe.read(SPIN_SAMPLE + 2 + i, 1)[0]) for i in range(4)) == struct.pack("<I", 4000)
    print("ok 2 - default install (48 ops), idempotency, refresh, guards, dirty abort & atomic rollback")

    # 3. Unicorn emulation: ALL 3 sampler hooks + 3 Dx9Plugin* ret 4 + spinlock imm
    # MIPMAPLODBIAS (+1.0f = 0x3f800000)
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0x00000000, 0, 16) == 0x3F800000  # 3D 0.0 -> +1.0
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0xBF800000, 0, 16) == 0x3F800000  # 3D -1.0 -> +1.0
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0x3F000000, 0, 16) == 0x3F800000  # 3D +0.5 -> +1.0
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0x40000000, 0, 16) == 0x40000000  # 3D +2.0 kept
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 0, 0x00000000, 0, 16) == 0x00000000  # 2D UI untouched!
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 0, 0xBF000000, 0, 16) == 0xBF000000  # 2D UI neg bias untouched!

    # MAXMIPLEVEL (1 on 3D, untouched on 2D UI)
    assert emu_sampler_hook(pe, mem_all, ec.MAXMIP_HOOK, ec.MAXMIP_CAVE, 2, 0, 0, 1) == 1
    assert emu_sampler_hook(pe, mem_all, ec.MAXMIP_HOOK, ec.MAXMIP_CAVE, 2, 0, 2, 1) == 2
    assert emu_sampler_hook(pe, mem_all, ec.MAXMIP_HOOK, ec.MAXMIP_CAVE, 0, 0, 0, 1) == 0

    # MAXANISOTROPY (clamped <= 1)
    assert emu_sampler_hook(pe, mem_all, ec.MAXANISO_HOOK, ec.MAXANISO_CAVE, 2, 0, 0, 16) == 1
    assert emu_sampler_hook(pe, mem_all, ec.MAXANISO_HOOK, ec.MAXANISO_CAVE, 2, 0, 0, 4) == 1
    assert emu_sampler_hook(pe, mem_all, ec.MAXANISO_HOOK, ec.MAXANISO_CAVE, 2, 0, 0, 0) == 0

    emu_ret4(pe, MIRROR_RENDER, b"\xc2\x04\x00")
    emu_ret4(pe, LIGHTEFFECT_RENDER, b"\xc2\x04\x00")
    emu_ret4(pe, AVGLUM_RENDER, b"\xc2\x04\x00")
    mem64, _, _ = run_mod(pe)
    assert struct.unpack("<I", bytes(mem64[SPIN_SAMPLE + 2 + i] for i in range(4)))[0] == 64
    print("ok 3 - Unicorn emulation: mip bias (3D vs 2D UI!), max_mip, aniso=1, post-FX ret 4 & spinlock=64")

    # 4. Full 20-module coexistence + low-spec quad
    quad_owners, quad_mem = {}, {}
    for fn in ("EngineOpt.lua", "LowSpecBoost.lua", "NoReplayLogo.lua", "NoFoulReplay.lua"):
        _, w, _ = run_mod(pe, src_path=os.path.join(HERE, fn), shared=quad_mem)
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in quad_owners or quad_owners[x] == fn, (hex(x), quad_owners[x], fn)
                quad_owners[x] = fn

    owners, shared = {}, {}
    for fn in ALL_OTHER_MODULES + ["EngineOpt.lua"]:
        _, w, l = run_mod(pe, src_path=os.path.join(HERE, fn), shared=shared)
        if fn == "EngineOpt.lua":
            assert len(w) == 48, l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - low-spec quad ({len(quad_owners)} B) & {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all EngineOpt v1 tests passed")


if __name__ == "__main__":
    main()
