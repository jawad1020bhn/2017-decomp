#!/usr/bin/env python3
"""Verification suite for PerfSuite.lua v1 (LowSpecBoost v2 + EngineOpt v4 + StateCache v1)."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engineopt_cave as ec  # noqa: E402
import statecache_cave as sc  # noqa: E402

LUA_PATH = os.path.join(HERE, "PerfSuite.lua")
LSB_PATH = os.path.join(HERE, "LowSpecBoost.lua")
EO_PATH = os.path.join(HERE, "EngineOpt.lua")
SC_PATH = os.path.join(HERE, "StateCache.lua")

MOB_MAIN = 0x02F7F411
MOB_PROP = 0x02F7F677
DOF_RENDER = 0x03E1E93E
AUD_RENDER = 0x03E1C819
TURF_RENDER = 0x03E30AB5
SHADOW_MED = 0x03E2DA26
SHADOW_HIGH = 0x03E2DA3E
MIRROR_RENDER = 0x03E32848
LIGHTEFFECT_RENDER = 0x03E3977F
AVGLUM_RENDER = 0x03E34E99
CS_SPIN_SAMPLE = 0x03D62356

PS_SRC = open(LUA_PATH, "r", encoding="utf-8").read()
SPIN_ADDRS = [
    int(x, 16)
    for x in re.findall(
        r"0x041[9a][0-9a-f]{4}",
        re.search(r"local SPINLOCK_CMP_ADDRS = \{(.*?)\}", PS_SRC, re.S).group(1),
    )
]
CS_SPIN_ADDRS = [0x02BC9B06, 0x03D62356, 0x03D628B5, 0x03D62A0E, 0x03D64DAF]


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


class SyntheticImage:
    def __init__(self):
        self.mem = {}
        self.put(MOB_MAIN, b"\x55\x89\xe5")
        self.put(MOB_PROP, b"\x55\x89\xe5")
        self.put(DOF_RENDER, b"\x53\x89\xe3")
        self.put(AUD_RENDER, b"\x55\x89\xe5")
        self.put(TURF_RENDER, b"\x53\x89\xe3")
        self.put(SHADOW_MED, b"\xbb\x00\x04\x00\x00")
        self.put(SHADOW_HIGH, b"\xbb\x00\x08\x00\x00")
        self.put(ec.MIPBIAS_CAVE, b"\x00" * 46)
        self.put(ec.MAXMIP_CAVE, b"\xcc" * 28)
        self.put(ec.MAXANISO_CAVE, b"\xcc" * 25)
        self.put(ec.RT_BUDGET_CAVE, b"\xcc" * 60)
        self.put(ec.MIPBIAS_HOOK, b"\x8b\x4f\x1c\x8b\x06")
        self.put(ec.MAXMIP_HOOK, b"\x8b\x4f\x20\x8b\x06")
        self.put(ec.MAXANISO_HOOK, b"\x8b\x4f\x24\x8b\x06")
        self.put(ec.RT_FACTORY_HOOK, b"\x55\x89\xe5\x8b\x55\x20")
        self.put(ec.LUT_MIN_ANISO_CODE, b"\x89\x0d\xf8\x9c\x6c\x02")
        self.put(ec.LUT_MIP_LINEAR_CODE, b"\x89\x15\xbc\x9c\x6c\x02")
        self.put(ec.LUT_MIP_ANISO_CODE, b"\x89\x0d\xc0\x9c\x6c\x02")
        self.put(ec.LUT_MIN_ANISO_DATA, struct.pack("<I", 3))
        self.put(ec.LUT_MIP_LINEAR_DATA, struct.pack("<I", 2))
        self.put(ec.LUT_MIP_ANISO_DATA, struct.pack("<I", 3))
        self.put(0x04199BD0, b"\xc7\x05\xec\x9c\x6c\x02\x00\x00\x00\x00")
        self.put(0x04199BDA, b"\xa3\xf0\x9c\x6c\x02")
        self.put(0x04199BDF, b"\x89\x15\xf4\x9c\x6c\x02")
        self.put(0x04199BEB, b"\xa3\xfc\x9c\x6c\x02")
        self.put(0x04199BF0, b"\xa3\x00\x9d\x6c\x02")
        self.put(0x04199BF5, b"\xc7\x05\xb4\x9c\x6c\x02\x00\x00\x00\x00")
        self.put(0x04199BFF, b"\xa3\xb8\x9c\x6c\x02")
        self.put(0x04199C10, b"\xa3\xc4\x9c\x6c\x02")
        self.put(0x04199C15, b"\xa3\xc8\x9c\x6c\x02")
        self.put(MIRROR_RENDER, b"\x53\x89\xe3")
        self.put(LIGHTEFFECT_RENDER, b"\x55\x89\xe5")
        self.put(AVGLUM_RENDER, b"\x53\x89\xe3")
        for a in SPIN_ADDRS:
            self.put(a, b"\x81\xfe" + struct.pack("<I", 4000))
        self.put(sc.CACHE_PS, b"\xcc" * sc.CACHE_BYTES)
        self.put(sc.DEDUP_CAVE, b"\xcc" * 60)
        self.put(sc.INVAL_CAVE, b"\xcc" * 56)
        self.put(sc.SAMPLER_ENTRY_HOOK, b"\x55\x89\xe5\x53\x8b\x5d\x0c")
        self.put(sc.FLUSH_CALL_HOOK, sc.call_rel32(sc.FLUSH_CALL_HOOK, sc.FLUSH_TARGET))
        self.put(sc.CASE28_HOOK, b"\x8b\x8a\x14\x01\x00\x00")
        for a in CS_SPIN_ADDRS:
            self.put(a, b"\x68" + struct.pack("<I", 4000))

    def put(self, a, b):
        for i, x in enumerate(b):
            self.mem[a + i] = x

    def read(self, va, n):
        return bytes(self.mem.get(va + i, 0) for i in range(n))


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
    mod = lua.execute(src.encode("utf-8"))
    mod[b"init"](lua.table())
    return mem, writes, logs


def make_uc(pe, patched_mem, pages):
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    mapped = set()
    for p in pages:
        pg = p & ~0xFFF
        for off in (0, 0x1000):
            if pg + off not in mapped:
                raw = pe.read(pg + off, 0x1000)
                if raw is None:
                    continue
                buf = bytearray(raw)
                for a, b in patched_mem.items():
                    if pg + off <= a < pg + off + 0x1000:
                        buf[a - (pg + off)] = b
                uc.mem_map(pg + off, 0x1000)
                uc.mem_write(pg + off, bytes(buf))
                mapped.add(pg + off)
    uc.mem_map(0x10000000, 0x2000)
    uc.mem_map(0x30000000, 0x1000)
    uc.mem_write(0x30000000, b"\xeb\xfe")
    return uc, 0x10001000


def main():
    if len(sys.argv) != 2:
        print("usage: test_perfsuite.py [/path/to/PES2017.exe | --synthetic]", file=sys.stderr)
        sys.exit(2)
    is_synth = sys.argv[1] == "--synthetic"
    pe = SyntheticImage() if is_synth else PEImage(sys.argv[1])

    # 1. Default install (68 ops, 473 B), zero internal overlap, exact cave byte match
    shared = {}
    mem, writes, logs = run_mod(pe, shared=shared)
    assert len(writes) == 68, (len(writes), logs)
    assert sum(len(d) for _, d in writes) == 473, sum(len(d) for _, d in writes)
    seen = set()
    for a, d in writes:
        for x in range(a, a + len(d)):
            assert x not in seen, f"INTERNAL OVERLAP at {x:#x}"
            seen.add(x)

    rt_exp = ec.build_rt_budget_cave(half_shadow=False, shrink_turf=False, shrink_lightfx=False)
    dedup_exp = sc.build_dedup_cave()
    inval_exp, _ = sc.build_inval_cave()
    assert bytes(mem[ec.RT_BUDGET_CAVE + i] for i in range(len(rt_exp))) == rt_exp
    assert bytes(mem[ec.RT_BUDGET_CAVE + i] for i in range(len(rt_exp), 60)) == b"\xcc" * (60 - len(rt_exp))
    assert bytes(mem[sc.DEDUP_CAVE + i] for i in range(len(dedup_exp))) == dedup_exp
    assert bytes(mem[sc.INVAL_CAVE + i] for i in range(len(inval_exp))) == inval_exp
    assert bytes(mem[sc.CACHE_PS + i] for i in range(sc.CACHE_BYTES)) == b"\x00" * sc.CACHE_BYTES
    assert bytes(mem.get(AUD_RENDER + i, pe.read(AUD_RENDER + i, 1)[0]) for i in range(3)) == b"\x55\x89\xe5"
    assert bytes(mem.get(LIGHTEFFECT_RENDER + i, pe.read(LIGHTEFFECT_RENDER + i, 1)[0]) for i in range(3)) == b"\x55\x89\xe5"
    assert bytes(mem.get(ec.MIPBIAS_HOOK + i, pe.read(ec.MIPBIAS_HOOK + i, 1)[0]) for i in range(5)) == b"\x8b\x4f\x1c\x8b\x06"
    assert bytes(mem.get(ec.MAXANISO_HOOK + i, pe.read(ec.MAXANISO_HOOK + i, 1)[0]) for i in range(5)) == b"\x8b\x4f\x24\x8b\x06"
    assert any("installed PerfSuite v1.1 (68 op(s), 0 already active, 473 B total)" in l for l in logs), logs
    # 0. LuaJIT 2.0/2.1 & Lua 5.1 hard compile-time limit: <= 60 upvalues in m.init!
    cleaned = re.sub(r"--[^\n]*", "", PS_SRC)
    cleaned = re.sub(r'"(?:\\.|[^"\\])*"', '""', cleaned)
    i0 = cleaned.find("function m.init")
    i1 = cleaned.rfind("\nreturn m")
    top_locals = re.findall(r"^local\s+(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)", cleaned[:i0], re.M)
    upvals = [n for n in dict.fromkeys(top_locals) if re.search(r"\b" + re.escape(n) + r"\b", cleaned[i0 + 15 : i1])]
    assert len(upvals) <= 60, f"m.init has {len(upvals)} upvalues (> 60 LuaJIT/Lua 5.1 limit): {upvals}"
    print(f"ok 0 - LuaJIT/Lua 5.1 upvalue check passed ({len(upvals)} / 60 upvalues in m.init)")
    print("ok 1 - default install (68 ops, 473 B), 0 internal overlaps, caves match engineopt_cave & statecache_cave")

    # 2. Idempotency (CACHE_PS preserved!), live refresh, auto-guards, invalid guards, dirty abort & atomic rollback
    shared[sc.CACHE_PS] = 0xAA
    _, w2, l2 = run_mod(pe, shared=shared)
    assert len(w2) == 0 and any("already active (68 op(s) match)" in l for l in l2), l2
    assert shared[sc.CACHE_PS] == 0xAA

    _, w_ref, _ = run_mod(
        pe,
        shared=shared,
        overrides=[
            (r"^local SHADOW_RES\s*=\s*512", "local SHADOW_RES = 256"),
            (r"^local SPINLOCK_LIMIT\s*=\s*64", "local SPINLOCK_LIMIT = 128"),
            (r"^local CS_SPIN_COUNT\s*=\s*64", "local CS_SPIN_COUNT = 128"),
            (r"^local HALF_MODELSHADOW_RT\s*=\s*false", "local HALF_MODELSHADOW_RT = true"),
        ],
    )
    assert len(w_ref) == 50, len(w_ref)  # 2 shadow + 1 rt_cave + 42 spin + 5 cs_spin

    # Auto-guard: disabling SKIP_DEPTH_OF_FIELD disables DoF RT shrinking automatically!
    _, _, l_dof = run_mod(pe, overrides=[(r"^local SKIP_DEPTH_OF_FIELD\s*=\s*true", "local SKIP_DEPTH_OF_FIELD = false")])
    assert any("dof=false" in l and "rt_budget=true(ms=false,m=true,lfx=false,dof=false,turf=false)" in l for l in l_dof), l_dof
    _, _, l_mir = run_mod(pe, overrides=[(r"^local SKIP_MIRROR\s*=\s*true", "local SKIP_MIRROR = false")])
    assert any("m=false" in l and "mirror_skip=false" in l for l in l_mir), l_mir

    # Invalid configs
    for pat, repl in [
        (r"^local SHADOW_RES\s*=\s*512", "local SHADOW_RES = 0"),
        (r"^local SPINLOCK_LIMIT\s*=\s*64", "local SPINLOCK_LIMIT = 1"),
        (r"^local CS_SPIN_COUNT\s*=\s*64", "local CS_SPIN_COUNT = 1"),
        (r"^local BILINEAR_FILTER\s*=\s*true", "local BILINEAR_FILTER = 1"),
    ]:
        _, wb, _ = run_mod(pe, overrides=[(pat, repl)])
        assert len(wb) == 0, pat

    # Atomic rollback across ALL 3 pillars
    rb_mem, _, l_rb = run_mod(pe, fail_at=CS_SPIN_SAMPLE + 1)
    assert any("rolled back" in l for l in l_rb), l_rb
    assert bytes(rb_mem[MOB_MAIN + i] for i in range(3)) == b"\x55\x89\xe5"
    assert bytes(rb_mem[ec.RT_FACTORY_HOOK + i] for i in range(6)) == b"\x55\x89\xe5\x8b\x55\x20"
    assert bytes(rb_mem[ec.RT_BUDGET_CAVE + i] for i in range(60)) == b"\xcc" * 60
    assert bytes(rb_mem[sc.SAMPLER_ENTRY_HOOK + i] for i in range(7)) == b"\x55\x89\xe5\x53\x8b\x5d\x0c"
    assert bytes(rb_mem[sc.FLUSH_CALL_HOOK + i] for i in range(5)) == sc.call_rel32(sc.FLUSH_CALL_HOOK, sc.FLUSH_TARGET)
    assert bytes(rb_mem[sc.CASE28_HOOK + i] for i in range(6)) == b"\x8b\x8a\x14\x01\x00\x00"
    assert bytes(rb_mem[sc.CACHE_PS + i] for i in range(sc.CACHE_BYTES)) == b"\xcc" * sc.CACHE_BYTES
    print("ok 2 - idempotency (CACHE_PS kept), refresh, auto-guards (DoF & Mirror), invalid guards & atomic rollback")

    # 3. Unicorn emulation across all 3 pillars (fresh default install!)
    mem_def, _, _ = run_mod(pe)
    uc, esp0 = make_uc(
        pe,
        mem_def,
        [
            MOB_MAIN, DOF_RENDER, MIRROR_RENDER,
            ec.RT_FACTORY_HOOK, ec.RT_BUDGET_CAVE, 0x04199BD0,
            sc.CACHE_PS, sc.DEDUP_CAVE, sc.INVAL_CAVE,
            sc.SAMPLER_ENTRY_HOOK, sc.FLUSH_CALL_HOOK, sc.CASE28_HOOK,
        ],
    )
    # LowSpecBoost ret 8 & ret 4
    uc.mem_write(esp0, struct.pack("<II", 0x30000000, 0xCAFE0001))
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.emu_start(MOB_MAIN, 0x30000000, count=4)
    assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 12

    uc.mem_write(esp0, struct.pack("<II", 0x30000000, 0xCAFE0002))
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.emu_start(DOF_RENDER, 0x30000000, count=4)
    assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 8

    # EngineOpt v4 RT budgeter
    def emu_rt(rt_id, w0, h0):
        uc.mem_write(esp0, struct.pack("<IIIIIIIII", 0xCAFEBABE, 1, 0x21, rt_id, w0, h0, 1, 0x55AA, 0x77BB))
        uc.reg_write(UC_X86_REG_ESP, esp0)
        uc.reg_write(UC_X86_REG_EBP, 0x12345678)
        uc.emu_start(ec.RT_FACTORY_HOOK, ec.RT_FACTORY_HOOK + 6, count=40)
        assert uc.reg_read(UC_X86_REG_EDX) == 0x55AA
        return struct.unpack("<II", uc.mem_read(esp0 + 0x10, 8))

    for rid in (0x80000005, 0x80000006, 0x80000071, 0x80000072, 0x80000073, 0x80000074, 0x80000075, 0x80000076):
        assert emu_rt(rid, 1280, 720) == (4, 4), hex(rid)
    for rid in (0, 0x80000000, 0x80000001, 0x80000002, 0x80000004, 0x8000000a, 0x80000010, 0x80000060, 0x80000070):
        assert emu_rt(rid, 1280, 720) == (1280, 720), hex(rid)

    # Bilinear LUT init
    uc.mem_map(0x026C9000, 0x1000)
    uc.reg_write(UC_X86_REG_EAX, 1)
    uc.reg_write(UC_X86_REG_EDX, 2)
    uc.reg_write(UC_X86_REG_ECX, 3)
    uc.emu_start(0x04199BD0, 0x04199C1A, count=30)
    assert struct.unpack("<6I", uc.mem_read(0x026C9CEC, 24)) == (0, 1, 2, 2, 1, 1)
    assert struct.unpack("<6I", uc.mem_read(0x026C9CB4, 24)) == (0, 1, 1, 1, 1, 1)

    # StateCache dedup + case 0x28 + flush reset
    def emu_samp(stage, desc):
        uc.mem_write(esp0, struct.pack("<IIII", 0x30000000, 0xCAFE0000, stage, desc))
        uc.reg_write(UC_X86_REG_ESP, esp0)
        uc.emu_start(sc.SAMPLER_ENTRY_HOOK, sc.SAMPLER_ENTRY_HOOK + 7, count=30)
        return "apply" if uc.reg_read(UC_X86_REG_EIP) == sc.SAMPLER_ENTRY_HOOK + 7 else "skip"

    assert emu_samp(0, 0x20001000) == "apply"
    assert emu_samp(0, 0x20001000) == "skip"
    assert emu_samp(1, 0x20001000) == "apply"
    assert emu_samp(14, 0x20002000) == "apply"
    assert emu_samp(14, 0x20002000) == "apply"
    uc.mem_map(0x20000000, 0x1000)
    uc.mem_write(0x20000114, struct.pack("<I", 0xDEADBEEF))
    uc.reg_write(UC_X86_REG_EAX, 0)
    uc.reg_write(UC_X86_REG_EDX, 0x20000000)
    uc.emu_start(sc.CASE28_HOOK, sc.CASE28_HOOK + 6, count=15)
    assert uc.reg_read(UC_X86_REG_ECX) == 0xDEADBEEF
    assert emu_samp(0, 0x20001000) == "apply"
    assert emu_samp(1, 0x20001000) == "skip"
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.reg_write(UC_X86_REG_EAX, 0x11111111)
    uc.reg_write(UC_X86_REG_ECX, 0x22222222)
    uc.reg_write(UC_X86_REG_EDI, 0x33333333)
    uc.emu_start(sc.FLUSH_CALL_HOOK, sc.FLUSH_TARGET, count=30)
    assert uc.mem_read(sc.CACHE_PS, sc.CACHE_BYTES) == b"\x00" * sc.CACHE_BYTES
    assert uc.reg_read(UC_X86_REG_EAX) == 0x11111111
    assert emu_samp(1, 0x20001000) == "apply"
    print("ok 3 - Unicorn emulation passed across LowSpecBoost + EngineOpt v4 + StateCache v1")

    # 4. Exact equivalence with running standalone LowSpecBoost + EngineOpt v4 + StateCache v1!
    combo_mem = {}
    for p in (LSB_PATH, EO_PATH, SC_PATH):
        run_mod(pe, src_path=p, shared=combo_mem)
    _, w_eq, l_eq = run_mod(pe, src_path=LUA_PATH, shared=combo_mem)
    assert len(w_eq) == 0 and any("already active (68 op(s) match)" in l for l in l_eq), (len(w_eq), l_eq)
    print("ok 4 - 100% byte-identical to LowSpecBoost v2 + EngineOpt v4 + StateCache v1 combined")

    # 5. If real PEImage provided, check full coexistence with ALL other Sider modules (excl. the 3 merged ones)
    if not is_synth:
        excluded = {"PerfSuite.lua", "LowSpecBoost.lua", "EngineOpt.lua", "StateCache.lua"}
        others = sorted(f for f in os.listdir(HERE) if f.endswith(".lua") and f not in excluded)
        owners, co_mem = {}, {}
        for fn in others + ["PerfSuite.lua"]:
            _, w, l = run_mod(pe, src_path=os.path.join(HERE, fn), shared=co_mem)
            if fn == "PerfSuite.lua":
                assert len(w) == 68, l
            for a, d in w:
                for x in range(a, a + len(d)):
                    assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                    owners[x] = fn
        print(f"ok 5 - {len(others) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")

    print("\nRESULT: all PerfSuite v1 tests passed")


if __name__ == "__main__":
    main()
