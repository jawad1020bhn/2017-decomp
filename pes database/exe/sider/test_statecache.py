#!/usr/bin/env python3
"""Verification suite for StateCache.lua v2 on PES2017.exe (1.04 & 1.05)."""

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
import statecache_cave as sc  # noqa: E402

LUA_PATH = os.path.join(HERE, "StateCache.lua")
ALL_OTHER_MODULES = sorted(
    f for f in os.listdir(HERE) if f.endswith(".lua") and f != "StateCache.lua"
)
CS_SPIN_SAMPLE = 0x03D62356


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
    stk = 0x10000000
    uc.mem_map(stk, 0x2000)
    ret_page = 0x30000000
    uc.mem_map(ret_page, 0x1000)
    uc.mem_write(ret_page, b"\xeb\xfe")
    return uc, stk + 0x1000


def emu_sampler_entry(uc, esp0, stage, desc_ptr):
    """Returns 'apply' if dedup fell through to 0x0419a5a4, or 'skip' if it returned directly."""
    ret_addr = 0x30000000
    uc.mem_write(esp0, struct.pack("<IIII", ret_addr, 0xCAFE0000, stage, desc_ptr))
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.reg_write(UC_X86_REG_EBP, 0x12345678)
    uc.reg_write(UC_X86_REG_EBX, 0x87654321)
    uc.emu_start(sc.SAMPLER_ENTRY_HOOK, sc.SAMPLER_ENTRY_HOOK + 7, count=30)
    eip = uc.reg_read(UC_X86_REG_EIP)
    if eip == sc.SAMPLER_ENTRY_HOOK + 7:
        assert uc.reg_read(UC_X86_REG_EBP) == esp0 - 4
        assert uc.reg_read(UC_X86_REG_EBX) == stage
        assert uc.reg_read(UC_X86_REG_ESP) == esp0 - 8
        return "apply"
    assert eip == ret_addr, hex(eip)
    assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 4
    return "skip"


def main():
    if len(sys.argv) != 2:
        print("usage: test_statecache.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])

    # 1. Exact byte match vs statecache_cave.py
    mem, writes, logs = run_mod(pe)
    exp_dedup = sc.build_dedup_cave()
    exp_inval, entry_b_off = sc.build_inval_cave()
    assert bytes(mem[sc.DEDUP_CAVE + i] for i in range(len(exp_dedup))) == exp_dedup
    assert bytes(mem[sc.INVAL_CAVE + i] for i in range(len(exp_inval))) == exp_inval
    assert bytes(mem[sc.CACHE_PS + i] for i in range(sc.CACHE_BYTES)) == b"\x00" * sc.CACHE_BYTES
    print(f"ok 1 - caves match statecache_cave.py byte-for-byte ({len(exp_dedup)}+{len(exp_inval)} B + {sc.CACHE_BYTES} B cache)")

    # 2. Default install (6 ops), idempotency, refresh, dirty abort & atomic rollback
    shared = {}
    _, w1, l1 = run_mod(pe, shared=shared)
    assert len(w1) == 6, (len(w1), l1)
    assert any("installed StateCache v2 (6 op(s), 0 already active" in l for l in l1), l1
    # Simulate runtime cache dirtiness before re-running init (should stay idempotent & preserve CACHE_PS!)
    shared[sc.CACHE_PS] = 0xAA
    _, w2, l2 = run_mod(pe, shared=shared)
    assert len(w2) == 0 and any("already active (6 op(s) match)" in l for l in l2), l2
    assert shared[sc.CACHE_PS] == 0xAA

    # Opt-in CS_SPIN_COUNT refresh (64 -> 128)
    _, w_ref, _ = run_mod(
        pe,
        shared=shared,
        overrides=[
            (r"^local TUNE_CS_SPINCOUNT\s*=\s*false", "local TUNE_CS_SPINCOUNT = true"),
            (r"^local CS_SPIN_COUNT\s*=\s*64", "local CS_SPIN_COUNT = 128"),
        ],
    )
    assert len(w_ref) == 5, len(w_ref)

    # Invalid configs
    for pat, repl in [
        (r"^local TUNE_CS_SPINCOUNT\s*=\s*false", "local TUNE_CS_SPINCOUNT = true\nlocal CS_SPIN_COUNT = 1"),
        (r"^local DEDUP_SAMPLER_STATES\s*=\s*true", "local DEDUP_SAMPLER_STATES = 1"),
    ]:
        _, w_bad, _ = run_mod(pe, overrides=[(pat, repl)])
        assert len(w_bad) == 0

    # Dirty-byte abort
    pe_bad = PEImage(sys.argv[1])
    for lo, _, rhi, rptr in pe_bad.secs:
        if lo <= sc.SAMPLER_ENTRY_HOOK < rhi:
            pe_bad.data[rptr + (sc.SAMPLER_ENTRY_HOOK - lo)] ^= 0xFF
            break
    _, w_dirty, l_dirty = run_mod(pe_bad)
    assert len(w_dirty) == 0 and any("unexpected bytes at SAMPLER_ENTRY_HOOK" in x for x in l_dirty), l_dirty

    # Atomic rollback (with opt-in CS spin enabled)
    rb_mem, _, l_rb = run_mod(
        pe,
        fail_at=CS_SPIN_SAMPLE + 1,
        overrides=[(r"^local TUNE_CS_SPINCOUNT\s*=\s*false", "local TUNE_CS_SPINCOUNT = true")],
    )
    assert any("rolled back" in x for x in l_rb), l_rb
    assert bytes(rb_mem[sc.SAMPLER_ENTRY_HOOK + i] for i in range(7)) == b"\x55\x89\xe5\x53\x8b\x5d\x0c"
    assert bytes(rb_mem[sc.FLUSH_CALL_HOOK + i] for i in range(5)) == b"\xe8\xd9\xea\xff\xff"
    assert bytes(rb_mem[sc.CASE28_HOOK + i] for i in range(6)) == b"\x8b\x8a\x14\x01\x00\x00"
    assert bytes(rb_mem[sc.CACHE_PS + i] for i in range(sc.CACHE_BYTES)) == b"\x00" * sc.CACHE_BYTES
    print("ok 2 - default install (6 ops), idempotency, refresh, guards, dirty abort & atomic rollback")

    # 3. Unicorn emulation: dedup hit/miss, stage isolation, OOB stages, case 0x28 & flush reset
    uc, esp0 = make_uc(
        pe, mem,
        [sc.CACHE_PS, sc.DEDUP_CAVE, sc.INVAL_CAVE, sc.SAMPLER_ENTRY_HOOK, sc.FLUSH_CALL_HOOK, sc.CASE28_HOOK],
    )
    assert emu_sampler_entry(uc, esp0, 0, 0x20001000) == "apply"  # first bind stage 0
    assert emu_sampler_entry(uc, esp0, 0, 0x20001000) == "skip"   # exact repeat -> SKIPPED!
    assert emu_sampler_entry(uc, esp0, 1, 0x20001000) == "apply"  # stage 1 independent
    assert emu_sampler_entry(uc, esp0, 1, 0x20001000) == "skip"   # stage 1 repeat -> SKIPPED!
    assert emu_sampler_entry(uc, esp0, 0, 0x20002000) == "apply"  # new desc on stage 0 -> APPLY
    assert emu_sampler_entry(uc, esp0, 0, 0x20002000) == "skip"   # repeat -> SKIPPED!
    assert emu_sampler_entry(uc, esp0, 13, 0x20003000) == "apply" # max cached stage 13
    assert emu_sampler_entry(uc, esp0, 13, 0x20003000) == "skip"
    # Out-of-range stages (14, 15, vertex 0x101) always pass through without touching cache!
    for st in (14, 15, 0x101):
        assert emu_sampler_entry(uc, esp0, st, 0x20004000) == "apply"
        assert emu_sampler_entry(uc, esp0, st, 0x20004000) == "apply"

    # case 0x28 on stage 0 invalidates ONLY stage 0 (stage 1 stays cached!)
    vtable = 0x20000000
    uc.mem_map(vtable, 0x1000)
    uc.mem_write(vtable + 0x114, struct.pack("<I", 0xDEADBEEF))
    uc.reg_write(UC_X86_REG_EAX, 0)
    uc.reg_write(UC_X86_REG_EDX, vtable)
    uc.reg_write(UC_X86_REG_ECX, 0)
    uc.emu_start(sc.CASE28_HOOK, sc.CASE28_HOOK + 6, count=15)
    assert uc.reg_read(UC_X86_REG_EIP) == sc.CASE28_HOOK + 6
    assert uc.reg_read(UC_X86_REG_ECX) == 0xDEADBEEF
    assert emu_sampler_entry(uc, esp0, 0, 0x20002000) == "apply"  # invalidated!
    assert emu_sampler_entry(uc, esp0, 1, 0x20001000) == "skip"   # still cached!

    # case 0x28 on stage 0x101 -> safe pass-through
    uc.reg_write(UC_X86_REG_EAX, 0x101)
    uc.reg_write(UC_X86_REG_EDX, vtable)
    uc.reg_write(UC_X86_REG_ECX, 0)
    uc.emu_start(sc.CASE28_HOOK, sc.CASE28_HOOK + 6, count=15)
    assert uc.reg_read(UC_X86_REG_ECX) == 0xDEADBEEF

    # Flush hook (0x04197163 -> INVAL_CAVE Entry A -> 0x04195c41): zeros ALL 14 slots & preserves regs!
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.reg_write(UC_X86_REG_EAX, 0x11111111)
    uc.reg_write(UC_X86_REG_ECX, 0x22222222)
    uc.reg_write(UC_X86_REG_EDI, 0x33333333)
    uc.emu_start(sc.FLUSH_CALL_HOOK, sc.FLUSH_TARGET, count=30)
    assert uc.reg_read(UC_X86_REG_EIP) == sc.FLUSH_TARGET
    assert uc.reg_read(UC_X86_REG_EAX) == 0x11111111
    assert uc.reg_read(UC_X86_REG_ECX) == 0x22222222
    assert uc.reg_read(UC_X86_REG_EDI) == 0x33333333
    assert uc.mem_read(sc.CACHE_PS, sc.CACHE_BYTES) == b"\x00" * sc.CACHE_BYTES
    assert emu_sampler_entry(uc, esp0, 1, 0x20001000) == "apply"  # cleared by flush!
    assert struct.unpack("<I", bytes(mem.get(CS_SPIN_SAMPLE + 1 + i, pe.read(CS_SPIN_SAMPLE + 1 + i, 1)[0]) for i in range(4)))[0] == 4000
    print("ok 3 - Unicorn emulation: dedup hit/miss, stage isolation, OOB stages, case 0x28, flush reset & CS spin=4000 (vanilla)")

    # 4. Full coexistence (incl. EngineOpt v5, LowSpecBoost v2, NoReplayLogo v2, NoFoulReplay)
    owners, shared = {}, {}
    for fn in ALL_OTHER_MODULES + ["StateCache.lua"]:
        _, w, l = run_mod(pe, src_path=os.path.join(HERE, fn), shared=shared)
        if fn == "StateCache.lua":
            assert len(w) == 6, l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all StateCache v2 tests passed")


if __name__ == "__main__":
    main()
