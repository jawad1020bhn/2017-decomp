#!/usr/bin/env python3
"""Verification suite for LowSpecBoost.lua v2 on PES2017.exe (1.04 & 1.05)."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
)

HERE = os.path.dirname(os.path.abspath(__file__))
LUA_PATH = os.path.join(HERE, "LowSpecBoost.lua")
ALL_OTHER_MODULES = sorted(
    f for f in os.listdir(HERE) if f.endswith(".lua") and f != "LowSpecBoost.lua"
)

MOB_MAIN = 0x02F7F411
MOB_PROP = 0x02F7F677
DOF_RENDER = 0x03E1E93E
AUD_RENDER = 0x03E1C819
TURF_RENDER = 0x03E30AB5
SH_MED = 0x03E2DA26
SH_HIGH = 0x03E2DA3E
SH_INIT = 0x03E2DA0E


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


def emu_ret_site(pe, addr, patch_bytes, nargs):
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
    uc.mem_write(ret_addr, b"\x90\x90")
    esp0 = stk + 0x1000
    uc.mem_write(esp0, struct.pack("<I" + "I" * nargs, ret_addr, *([0x11111111] * nargs)))
    uc.reg_write(UC_X86_REG_ESP, esp0)
    uc.reg_write(UC_X86_REG_ECX, 0x12345678)
    uc.emu_start(addr, ret_addr, count=4)
    assert uc.reg_read(UC_X86_REG_EIP) == ret_addr
    assert uc.reg_read(UC_X86_REG_ESP) == esp0 + 4 + 4 * nargs


def emu_shadow_res(pe, patched_mem, res_expected):
    """Execute the patched mov ebx, res instructions inside Shadowmap::Init (med & high paths)."""
    for site in (SH_MED, SH_HIGH):
        uc = Uc(UC_ARCH_X86, UC_MODE_32)
        base = SH_INIT & ~0xFFF
        uc.mem_map(base, 0x2000)
        raw = bytearray(pe.read(base, 0x2000))
        for a, b in patched_mem.items():
            if base <= a < base + 0x2000:
                raw[a - base] = b
        uc.mem_write(base, bytes(raw))
        stop = site + 5
        uc.emu_start(site, stop, count=2)
        assert uc.reg_read(UC_X86_REG_EBX) == res_expected, (
            hex(site),
            uc.reg_read(UC_X86_REG_EBX),
            res_expected,
        )


def main():
    if len(sys.argv) != 2:
        print("usage: test_lowspec.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])

    # 1. Default install (6 sites, 22 B inline — keeps crowd visible!) & idempotency + SHADOW_RES refresh
    shared = {}
    mem, writes, logs = run_mod(pe, shared=shared)
    assert len(writes) == 6, (len(writes), writes, logs)
    assert AUD_RENDER not in {a for a, _ in writes}, "default must NOT remove crowd!"
    total_b = sum(len(d) for _, d in writes)
    assert total_b == 22, total_b
    assert any("installed LowSpecBoost v2 (6 site(s), 0 already active, 22 B inline" in l for l in logs), logs
    assert any("aud_draw=false" in l and "shadows=512px" in l for l in logs), logs
    _, writes2, logs2 = run_mod(pe, shared=shared)
    assert len(writes2) == 0 and any("already active (6 site(s) match)" in l for l in logs2), logs2

    # Opt-in SKIP_AUDIENCE_RENDER = true enables all 7 sites (25 B)
    _, w_aud, l_aud = run_mod(
        pe,
        shared={},
        overrides=[(r"^local SKIP_AUDIENCE_RENDER\s*=\s*false", "local SKIP_AUDIENCE_RENDER = true")],
    )
    assert len(w_aud) == 7 and sum(len(d) for _, d in w_aud) == 25, (w_aud, l_aud)
    assert AUD_RENDER in {a for a, _ in w_aud}

    # Changing SHADOW_RES from 512 -> 256 refreshes cleanly (2 writes only)
    _, w_ref, l_ref = run_mod(
        pe, shared=shared, overrides=[(r"^local SHADOW_RES\s*=\s*512", "local SHADOW_RES = 256")]
    )
    assert len(w_ref) == 2 and all(d == b"\xbb\x00\x01\x00\x00" for _, d in w_ref), (w_ref, l_ref)
    assert any("4 already active" in l for l in l_ref), l_ref

    # Reject SHADOW_RES = 0 (shadows may only be reduced, never disabled!)
    _, w0, l0 = run_mod(pe, overrides=[(r"^local SHADOW_RES\s*=\s*512", "local SHADOW_RES = 0")])
    assert len(w0) == 0 and any("INVALID SHADOW_RES" in l for l in l0), l0

    # Toggles & WRITE=false
    _, w, l = run_mod(pe, overrides=[(r"^local WRITE\s*=\s*true", "local WRITE = false")])
    assert len(w) == 0 and any("WRITE = false" in x for x in l), l
    _, w, l = run_mod(pe, overrides=[(r"^local ENABLED\s*=\s*true", "local ENABLED = false")])
    assert len(w) == 0 and any("disabled" in x for x in l), l
    _, w, _ = run_mod(
        pe,
        overrides=[
            (r"^local SKIP_CROWD_UPDATE\s*=\s*true", "local SKIP_CROWD_UPDATE = false"),
            (r"^local SKIP_SIDELINE_PROPS\s*=\s*true", "local SKIP_SIDELINE_PROPS = false"),
            (r"^local SKIP_DEPTH_OF_FIELD\s*=\s*true", "local SKIP_DEPTH_OF_FIELD = false"),
            (r"^local SKIP_3D_TURF\s*=\s*true", "local SKIP_3D_TURF = false"),
        ],
    )
    assert len(w) == 2 and {a for a, _ in w} == {SH_MED, SH_HIGH}, w
    print("ok 1 - default install (6 sites, 22B, crowd visible), opt-in aud_draw, idempotency, SHADOW_RES refresh & guard")

    # 2. Foreign-byte abort & atomic rollback (restores ALL earlier writes incl. shadows)
    pe_bad = PEImage(sys.argv[1])
    for lo, _, rhi, rptr in pe_bad.secs:
        if lo <= DOF_RENDER < rhi:
            pe_bad.data[rptr + (DOF_RENDER - lo)] ^= 0xFF
            break
    _, w, l = run_mod(pe_bad)
    assert len(w) == 0 and any("unexpected bytes at DOF_RENDER" in x for x in l), l

    rb_mem, _, l = run_mod(
        pe,
        fail_at=SH_HIGH,
        overrides=[(r"^local SKIP_AUDIENCE_RENDER\s*=\s*false", "local SKIP_AUDIENCE_RENDER = true")],
    )
    assert any("rolled back 7 write(s)" in x for x in l), l
    for addr, orig in (
        (MOB_MAIN, b"\x55\x89\xe5"),
        (MOB_PROP, b"\x55\x89\xe5"),
        (DOF_RENDER, b"\x53\x89\xe3"),
        (AUD_RENDER, b"\x55\x89\xe5"),
        (TURF_RENDER, b"\x53\x89\xe3"),
        (SH_MED, b"\xbb\x00\x04\x00\x00"),
    ):
        assert bytes(rb_mem[addr + i] for i in range(len(orig))) == orig, hex(addr)
    print("ok 2 - foreign-byte abort & atomic rollback (all 7 sites restored)")

    # 3. Unicorn emulation: ret 8 / ret 4 stack cleanup + shadowmap resolution reduction (512 & 256)
    emu_ret_site(pe, MOB_MAIN, b"\xc2\x08\x00", 2)
    emu_ret_site(pe, MOB_PROP, b"\xc2\x08\x00", 2)
    emu_ret_site(pe, DOF_RENDER, b"\xc2\x04\x00", 1)
    emu_ret_site(pe, AUD_RENDER, b"\xc2\x04\x00", 1)
    emu_ret_site(pe, TURF_RENDER, b"\xc2\x04\x00", 1)
    mem512, _, _ = run_mod(pe)
    emu_shadow_res(pe, mem512, 512)
    mem256, _, _ = run_mod(pe, overrides=[(r"^local SHADOW_RES\s*=\s*512", "local SHADOW_RES = 256")])
    emu_shadow_res(pe, mem256, 256)
    print("ok 3 - Unicorn emulation: ret 8/ret 4 cleanup (5 sites) + shadowmap 512px/256px verified")

    # 4. Recommended HDD/stutter triad (LowSpecBoost v2 + NoReplayLogo v2 + NoFoulReplay)
    triad_owners, triad_mem = {}, {}
    for fn in ("LowSpecBoost.lua", "NoReplayLogo.lua", "NoFoulReplay.lua"):
        _, w, _ = run_mod(pe, src_path=os.path.join(HERE, fn), shared=triad_mem)
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in triad_owners or triad_owners[x] == fn, (hex(x), triad_owners[x], fn)
                triad_owners[x] = fn

    # 5. Full 19-module coexistence
    owners, shared = {}, {}
    for fn in ALL_OTHER_MODULES + ["LowSpecBoost.lua"]:
        _, w, l = run_mod(pe, src_path=os.path.join(HERE, fn), shared=shared)
        if fn == "LowSpecBoost.lua":
            assert len(w) == 6, l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - low-spec triad ({len(triad_owners)} B) & {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all LowSpecBoost v2 tests passed")


if __name__ == "__main__":
    main()
