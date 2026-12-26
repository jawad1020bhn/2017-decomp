#!/usr/bin/env python3
"""Verification suite for EngineOpt.lua v2 on PES2017.exe (1.04 & 1.05)."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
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

LIGHTFX_RT_IDS = [
    # LightEffect (Init + OnReset HDR/bloom/depth RTs) — MUST stay full-size while LightEffect::Render runs!
    0x80000020, 0x80000030, 0x80000031, 0x80000032, 0x80000040, 0x80000060, 0x8000006F,
]

DEAD_RT_IDS = [
    # Mirror (2 RTs incl. depth stencil)
    0x80000005, 0x80000006,
    # DoF blur chain (6 RTs — EXCLUDES 0x80000070!)
    0x80000071, 0x80000072, 0x80000073, 0x80000074, 0x80000075, 0x80000076,
]

ACTIVE_RT_IDS = [
    0x00000000,  # Audience 128x128 & general
    0x80000000,  # Main scene RT
    0x80000001,  # Boundary below ModelShadow
    0x80000002,  # ModelShadow (kept full-size by default; bound with Scene DS in fcn_03e2cad9!)
    0x80000003,  # Boundary between ModelShadow & PlaneTurf
    0x80000004,  # PlaneTurf (kept full-size by default; Dx9PluginPlaneTurf is active!)
    0x80000007,  # Boundary above Mirror
    0x8000000A,  # Active (fcn_03e2c041)
    0x80000010,  # Active (7 callers)
    0x8000001F,  # Boundary below LightEffect
    0x80000070,  # SHARED RT: MRT1 + sampler 3 in fcn_03e270b7 ("AudienceBillboard")! MUST stay full-size!
    0x80000077,  # Boundary above DoF
    0x80000100,  # Active (AvgLum/Mirror/etc.)
    0x80000101,  # Active
]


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


def emu_rt_budget_hook(pe, patched_mem, rt_id, width, height, flags=1):
    """Emulate hook entry at 0x03e1944c through RT_BUDGET_CAVE back to 0x03e19452."""
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    for page in {ec.RT_FACTORY_HOOK & ~0xFFF, ec.RT_BUDGET_CAVE & ~0xFFF}:
        uc.mem_map(page, 0x2000)
        raw = bytearray(pe.read(page, 0x2000))
        for a, b in patched_mem.items():
            if page <= a < page + 0x2000:
                raw[a - page] = b
        uc.mem_write(page, bytes(raw))
    stk = 0x10000000
    uc.mem_map(stk, 0x2000)
    esp0 = stk + 0x1000
    # Fake caller stack: ret, arg1, arg2, rt_id, width, height, flags, a ([ebp+0x20]), b ([ebp+0x24])
    uc.mem_write(esp0, struct.pack("<IIIIIIIII", 0xCAFEBABE, 1, 0x21, rt_id, width, height, flags, 0x55AA, 0x77BB))
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.reg_write(UC_X86_REG_EBP, 0x12345678)
    uc.reg_write(UC_X86_REG_EDX, 0)
    uc.emu_start(ec.RT_FACTORY_HOOK, ec.RT_FACTORY_HOOK + 6, count=40)
    assert uc.reg_read(UC_X86_REG_EIP) == ec.RT_FACTORY_HOOK + 6
    assert uc.reg_read(UC_X86_REG_EBP) == esp0 - 4
    assert uc.reg_read(UC_X86_REG_ESP) == esp0 - 4
    assert uc.reg_read(UC_X86_REG_EDX) == 0x55AA  # [ebp + 0x20] = a!
    got_id, got_w, got_h, got_f = struct.unpack("<IIII", uc.mem_read(esp0 + 0x0C, 16))
    assert got_id == rt_id and got_f == flags
    return got_w, got_h


def emu_lut_init(pe, patched_mem):
    """Emulate fcn_04199b0a's filter LUT store instructions (0x04199bd0..0x04199c1a)."""
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    code_page = 0x04199000
    uc.mem_map(code_page, 0x1000)
    raw = bytearray(pe.read(code_page, 0x1000))
    for a, b in patched_mem.items():
        if code_page <= a < code_page + 0x1000:
            raw[a - code_page] = b
    uc.mem_write(code_page, bytes(raw))
    data_page = 0x026C9000
    uc.mem_map(data_page, 0x1000)
    uc.reg_write(UC_X86_REG_EAX, 1)
    uc.reg_write(UC_X86_REG_EDX, 2)
    uc.reg_write(UC_X86_REG_ECX, 3)
    uc.emu_start(0x04199BD0, 0x04199C1A, count=30)
    min_lut = struct.unpack("<6I", uc.mem_read(0x026C9CEC, 24))
    mip_lut = struct.unpack("<6I", uc.mem_read(0x026C9CB4, 24))
    return min_lut, mip_lut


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

    # 1. Exact cave byte match vs engineopt_cave.py (all 4 caves, opting into sampler hooks for cave check!)
    mem_all, _, _ = run_mod(
        pe,
        overrides=[
            (r"^local FORCE_MIP_LOD_BIAS\s*=\s*false", "local FORCE_MIP_LOD_BIAS = true"),
            (r"^local CLAMP_ANISOTROPY\s*=\s*false", "local CLAMP_ANISOTROPY = true"),
            (r"^local MAX_MIP_LEVEL\s*=\s*0", "local MAX_MIP_LEVEL = 1"),
        ],
    )
    rt_def = ec.build_rt_budget_cave(half_shadow=False, shrink_turf=False, shrink_lightfx=False)
    for nm, addr, exp in [
        ("MIPBIAS", ec.MIPBIAS_CAVE, ec.build_mipbias_cave(0x3F800000)),
        ("MAXMIP", ec.MAXMIP_CAVE, ec.build_maxmip_cave(1)),
        ("MAXANISO", ec.MAXANISO_CAVE, ec.build_maxaniso_cave(1)),
        ("RT_BUDGET", ec.RT_BUDGET_CAVE, rt_def),
    ]:
        got = bytes(mem_all[addr + i] for i in range(len(exp)))
        assert got == exp, f"{nm} mismatch:\n  got={got.hex()}\n  exp={exp.hex()}"
    print(f"ok 1 - all 4 caves match engineopt_cave.py byte-for-byte ({33+24+18+len(rt_def)} B)")

    # 2. Default install (9 ops), idempotency, live refresh, guards & rollback
    shared = {}
    mem, writes, logs = run_mod(pe, shared=shared)
    # 6 LUT (3 code + 3 live data) + 1 postFX (Mirror only) + RT cave + RT hook = 9 ops (TUNE_SPINLOCKS=false!)
    assert len(writes) == 9, (len(writes), logs)
    assert any("installed EngineOpt v5 (9 op(s), 0 already active" in l for l in logs), logs
    assert any("mip_bias=off" in l and "max_aniso=off" in l and "bilinear=true" in l and "rt_budget=true(ms=false,m=true,lfx=false,dof=true,turf=false)" in l and "lightfx_skip=false" in l and "spin=4000" in l for l in logs), logs
    assert bytes(mem.get(LIGHTEFFECT_RENDER + i, pe.read(LIGHTEFFECT_RENDER + i, 1)[0]) for i in range(3)) == b"\x55\x89\xe5"
    assert bytes(mem.get(ec.MIPBIAS_HOOK + i, pe.read(ec.MIPBIAS_HOOK + i, 1)[0]) for i in range(5)) == b"\x8b\x4f\x1c\x8b\x06"
    assert bytes(mem.get(ec.MAXANISO_HOOK + i, pe.read(ec.MAXANISO_HOOK + i, 1)[0]) for i in range(5)) == b"\x8b\x4f\x24\x8b\x06"
    _, w2, l2 = run_mod(pe, shared=shared)
    assert len(w2) == 0 and any("already active (9 op(s) match)" in l for l in l2), l2

    # Verify trailing padding after default shorter RT cave is pure 0xcc (before refresh extends it!)
    tail = bytes(mem[ec.RT_BUDGET_CAVE + i] for i in range(len(rt_def), ec.RT_BUDGET_CAVE_MAX))
    assert tail == b"\xcc" * (ec.RT_BUDGET_CAVE_MAX - len(rt_def))

    # Refresh HALF_MODELSHADOW_RT false -> true (opt-in TUNE_SPINLOCKS still off!)
    _, w_ref, l_ref = run_mod(
        pe,
        shared=shared,
        overrides=[
            (r"^local HALF_MODELSHADOW_RT\s*=\s*false", "local HALF_MODELSHADOW_RT = true"),
        ],
    )
    assert len(w_ref) == 1, (len(w_ref), l_ref)  # 1 rt_budget cave

    # Auto-guard check: SKIP_MIRROR = false disables Mirror RT shrinking automatically
    _, _, l_mg = run_mod(pe, overrides=[(r"^local SKIP_MIRROR\s*=\s*true", "local SKIP_MIRROR = false")])
    assert any("m=false" in l and "mirror_skip=false" in l for l in l_mg), l_mg

    # Invalid configs
    for pat, repl in [
        (r"^local FORCE_MIP_LOD_BIAS\s*=\s*false", 'local FORCE_MIP_LOD_BIAS = true\nlocal MIP_LOD_BIAS = "9.9"'),
        (r"^local CLAMP_ANISOTROPY\s*=\s*false", "local CLAMP_ANISOTROPY = true\nlocal MAX_ANISOTROPY = 8"),
        (r"^local MAX_MIP_LEVEL\s*=\s*0", "local MAX_MIP_LEVEL = 5"),
        (r"^local TUNE_SPINLOCKS\s*=\s*false", "local TUNE_SPINLOCKS = true\nlocal SPINLOCK_LIMIT = 1"),
        (r"^local BILINEAR_FILTER\s*=\s*true", "local BILINEAR_FILTER = 1"),
    ]:
        _, w_bad, _ = run_mod(pe, overrides=[(pat, repl)])
        assert len(w_bad) == 0, (pat, w_bad)

    # Dirty-byte abort on RT_FACTORY & LUT
    for bad_addr, tag in [(ec.RT_FACTORY_HOOK, "RT_FACTORY_HOOK"), (ec.LUT_MIP_LINEAR_CODE, "LUT_MIP_LINEAR_CODE")]:
        pe_bad = PEImage(sys.argv[1])
        for lo, _, rhi, rptr in pe_bad.secs:
            if lo <= bad_addr < rhi:
                pe_bad.data[rptr + (bad_addr - lo)] ^= 0xFF
                break
        _, w_dirty, l_dirty = run_mod(pe_bad)
        assert len(w_dirty) == 0 and any(f"unexpected bytes at {tag}" in x for x in l_dirty), l_dirty

    # Atomic rollback across LUT, post-FX, RT budgeter & opt-in spinlocks
    rb_mem, _, l_rb = run_mod(
        pe,
        fail_at=SPIN_SAMPLE + 2,
        overrides=[(r"^local TUNE_SPINLOCKS\s*=\s*false", "local TUNE_SPINLOCKS = true")],
    )
    assert any("rolled back" in x for x in l_rb), l_rb
    assert bytes(rb_mem[MIRROR_RENDER + i] for i in range(3)) == b"\x53\x89\xe3"
    assert bytes(rb_mem[ec.RT_FACTORY_HOOK + i] for i in range(6)) == b"\x55\x89\xe5\x8b\x55\x20"
    assert bytes(rb_mem[ec.RT_BUDGET_CAVE + i] for i in range(ec.RT_BUDGET_CAVE_MAX)) == b"\xcc" * ec.RT_BUDGET_CAVE_MAX
    assert bytes(rb_mem[ec.LUT_MIP_LINEAR_CODE + i] for i in range(6)) == b"\x89\x15\xbc\x9c\x6c\x02"
    assert bytes(rb_mem.get(SPIN_SAMPLE + 2 + i, pe.read(SPIN_SAMPLE + 2 + i, 1)[0]) for i in range(4)) == struct.pack("<I", 4000)
    print("ok 2 - default install (9 ops), idempotency, refresh, auto-guards, dirty abort & atomic rollback")

    # 3. Unicorn emulation: sampler hooks, bilinear LUT, RT budgeter (18 dead + ModelShadow + 11 active), post-FX & spinlocks
    # MIPMAPLODBIAS (+1.0f = 0x3f800000)
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0x00000000, 0, 16) == 0x3F800000
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0xBF800000, 0, 16) == 0x3F800000
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0x3F000000, 0, 16) == 0x3F800000
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 2, 0x40000000, 0, 16) == 0x40000000
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 0, 0x00000000, 0, 16) == 0x00000000
    assert emu_sampler_hook(pe, mem_all, ec.MIPBIAS_HOOK, ec.MIPBIAS_CAVE, 0, 0xBF000000, 0, 16) == 0xBF000000

    # MAXMIPLEVEL & MAXANISOTROPY
    assert emu_sampler_hook(pe, mem_all, ec.MAXMIP_HOOK, ec.MAXMIP_CAVE, 2, 0, 0, 1) == 1
    assert emu_sampler_hook(pe, mem_all, ec.MAXMIP_HOOK, ec.MAXMIP_CAVE, 2, 0, 2, 1) == 2
    assert emu_sampler_hook(pe, mem_all, ec.MAXMIP_HOOK, ec.MAXMIP_CAVE, 0, 0, 0, 1) == 0
    assert emu_sampler_hook(pe, mem_all, ec.MAXANISO_HOOK, ec.MAXANISO_CAVE, 2, 0, 0, 16) == 1
    assert emu_sampler_hook(pe, mem_all, ec.MAXANISO_HOOK, ec.MAXANISO_CAVE, 2, 0, 0, 4) == 1
    assert emu_sampler_hook(pe, mem_all, ec.MAXANISO_HOOK, ec.MAXANISO_CAVE, 2, 0, 0, 0) == 0

    # Bilinear LUT initializer emulation
    min_lut, mip_lut = emu_lut_init(pe, mem_all)
    assert min_lut == (0, 1, 2, 2, 1, 1), min_lut
    assert mip_lut == (0, 1, 1, 1, 1, 1), mip_lut

    # RT budgeter emulation: 8 dead RTs -> 4x4; PlaneTurf (0x80000004), 0x80000070, ModelShadow, LightEffect + active RTs -> untouched!
    for rt_id in DEAD_RT_IDS:
        assert emu_rt_budget_hook(pe, mem_all, rt_id, 1280, 720) == (4, 4), hex(rt_id)
    for rt_id in LIGHTFX_RT_IDS:
        assert emu_rt_budget_hook(pe, mem_all, rt_id, 1280, 720) == (1280, 720), hex(rt_id)
    for rt_id in ACTIVE_RT_IDS:
        assert emu_rt_budget_hook(pe, mem_all, rt_id, 1280, 720) == (1280, 720), hex(rt_id)
    # Opt-in HALF_MODELSHADOW_RT = true still halves 0x80000002 cleanly while keeping 0x80000004 & 0x80000070 full-size!
    mem_ms, _, _ = run_mod(pe, overrides=[(r"^local HALF_MODELSHADOW_RT\s*=\s*false", "local HALF_MODELSHADOW_RT = true")])
    assert emu_rt_budget_hook(pe, mem_ms, 0x80000002, 1280, 720) == (640, 360)
    assert emu_rt_budget_hook(pe, mem_ms, 0x80000004, 1280, 720) == (1280, 720)
    assert emu_rt_budget_hook(pe, mem_ms, 0x80000070, 1280, 720) == (1280, 720)
    assert emu_rt_budget_hook(pe, mem_ms, 0x80000071, 1280, 720) == (4, 4)

    emu_ret4(pe, MIRROR_RENDER, b"\xc2\x04\x00")
    emu_ret4(pe, LIGHTEFFECT_RENDER, b"\xc2\x04\x00")
    emu_ret4(pe, AVGLUM_RENDER, b"\xc2\x04\x00")
    mem64, _, _ = run_mod(pe, overrides=[(r"^local TUNE_SPINLOCKS\s*=\s*false", "local TUNE_SPINLOCKS = true")])
    assert struct.unpack("<I", bytes(mem64[SPIN_SAMPLE + 2 + i] for i in range(4)))[0] == 64
    assert struct.unpack("<I", bytes(mem64[ec.LUT_MIN_ANISO_DATA + i] for i in range(4)))[0] == 2
    assert struct.unpack("<I", bytes(mem64[ec.LUT_MIP_LINEAR_DATA + i] for i in range(4)))[0] == 1
    assert struct.unpack("<I", bytes(mem64[ec.LUT_MIP_ANISO_DATA + i] for i in range(4)))[0] == 1
    print("ok 3 - Unicorn emulation: mip bias, max_mip, aniso=1, bilinear LUT, RT budgeter (8 dead -> 4x4; PlaneTurf, 0x80000070, ModelShadow, LightFX & active kept!), post-FX & spin=64")

    # 4. Full 21-module coexistence + low-spec quad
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
            assert len(w) == 9, l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - low-spec quad ({len(quad_owners)} B) & {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all EngineOpt v5 tests passed")


if __name__ == "__main__":
    main()
