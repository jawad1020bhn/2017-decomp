#!/usr/bin/env python3
"""Verification suite for NoReplayLogo.lua v2 (smart max-2 limiter) on PES2017.exe 1.04 & 1.05."""

import os
import re
import struct
import sys

from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import replaylogo_cave as rc  # noqa: E402

LUA_PATH = os.path.join(HERE, "NoReplayLogo.lua")
ALL_OTHER_MODULES = sorted(
    f for f in os.listdir(HERE) if f.endswith(".lua") and f != "NoReplayLogo.lua"
)

IS_IDLE_OR_COVERED = 0x04105B03
SENTINEL_IN = rc.SITE_IN_RESUME
SENTINEL_OUT = rc.SITE_OUT_RESUME
SENTINEL_UPD = rc.SITE_UPD_RESUME
SENTINEL_RET = 0x10001F00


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
    writes, logs, events = [], [], {}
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

    def reg(ev, cb):
        name = ev.decode("latin1") if isinstance(ev, bytes) else str(ev)
        events[name] = cb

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
    ctx[b"register"] = reg
    mod[b"init"](ctx)
    return mem, writes, logs, events


class Emu:
    def __init__(self, pe, patched_mem):
        self.uc = Uc(UC_ARCH_X86, UC_MODE_32)
        for base, sz in (
            (0x0298C000, 0x1000),
            (0x02E8B000, 0x1000),
            (0x03EEB000, 0x1000),
            (0x04105000, 0x3000),
        ):
            self.uc.mem_map(base, sz)
            raw = bytearray(pe.read(base, sz))
            for a, b in patched_mem.items():
                if base <= a < base + sz:
                    raw[a - base] = b
            self.uc.mem_write(base, bytes(raw))

        # Match global pointer -> match status struct
        self.uc.mem_map(0x025A9000, 0x1000)
        self.match_obj = 0x30000000
        self.status_obj = 0x30001000
        self.uc.mem_map(0x30000000, 0x4000)
        self.uc.mem_write(rc.MATCH_PTR, struct.pack("<I", self.match_obj))
        self.uc.mem_write(self.match_obj + rc.OFF_STATUS, struct.pack("<I", self.status_obj))

        # fade::Wipe object
        self.wipe = 0x20000000
        self.uc.mem_map(self.wipe, 0x1000)
        self.uc.mem_write(self.wipe, struct.pack("<II", 0x02267F04, 0))

        # Stack
        self.uc.mem_map(0x10000000, 0x2000)
        self.esp0 = 0x10001000
        self.uc.mem_write(SENTINEL_RET, b"\x90\x90\x90\x90")

        # Stop cleanly as soon as any sentinel EIP is reached
        self._stop_at = set()

        def on_code(uc, addr, size, _user):
            if addr in self._stop_at:
                uc.emu_stop()

        self.uc.hook_add(UC_HOOK_CODE, on_code)

    def _run_until(self, start, stops):
        self._stop_at = set(stops)
        try:
            self.uc.emu_start(start, 0xFFFFFFFF, count=120)
        except Exception:
            if self.uc.reg_read(UC_X86_REG_EIP) not in self._stop_at:
                raise
        return self.uc.reg_read(UC_X86_REG_EIP)

    def set_match_state(self, period=1, restart=0, pen1=0, pen2=0, null_match=False):
        self.uc.mem_write(rc.MATCH_PTR, struct.pack("<I", 0 if null_match else self.match_obj))
        self.uc.mem_write(self.status_obj + rc.OFF_PERIOD, struct.pack("<I", period))
        self.uc.mem_write(self.status_obj + rc.OFF_RESTART, struct.pack("<I", restart))
        self.uc.mem_write(self.status_obj + rc.OFF_PEN_FLAG1, struct.pack("<I", pen1))
        self.uc.mem_write(self.status_obj + rc.OFF_PEN_FLAG2, bytes([pen2]))

    def set_wipe_state(self, state):
        self.uc.mem_write(self.wipe + 4, struct.pack("<I", state))

    def data(self):
        return struct.unpack("<IIIII", self.uc.mem_read(rc.DATA, 20))

    def set_data(self, count=None, active=None, max_c=None, smart=None, lastp=None):
        vals = list(self.data())
        for i, v in enumerate((count, active, max_c, smart, lastp)):
            if v is not None:
                vals[i] = v
        self.uc.mem_write(rc.DATA, struct.pack("<IIIII", *vals))

    def call_in(self):
        self.uc.mem_write(self.esp0, struct.pack("<III", SENTINEL_RET, 0x3F000000, 0xFFFFFFFF))
        self.uc.reg_write(UC_X86_REG_ESP, self.esp0)
        self.uc.reg_write(UC_X86_REG_ECX, self.wipe)
        self.uc.reg_write(UC_X86_REG_EBX, 0x55667788)
        self.uc.reg_write(UC_X86_REG_EAX, 0xAAAAAAAA)
        eip = self._run_until(rc.SITE_IN, {SENTINEL_IN, SENTINEL_RET})
        assert self.uc.reg_read(UC_X86_REG_EBX) == 0x55667788, "EBX clobbered!"
        assert self.uc.reg_read(UC_X86_REG_ECX) == self.wipe, "ECX clobbered!"
        if eip == SENTINEL_IN:
            assert self.uc.reg_read(UC_X86_REG_ESP) == self.esp0 - 8
            return "vanilla"
        if eip == SENTINEL_RET:
            assert self.uc.reg_read(UC_X86_REG_ESP) == self.esp0 + 12  # ret 8
            assert (self.uc.reg_read(UC_X86_REG_EAX) & 0xFF) == 1
            assert struct.unpack("<I", self.uc.mem_read(self.wipe + 4, 4))[0] == 2
            return "skip"
        raise AssertionError(f"unexpected EIP {eip:#x}")

    def call_out(self):
        self.uc.mem_write(self.esp0, struct.pack("<II", SENTINEL_RET, 0x3F000000))
        self.uc.reg_write(UC_X86_REG_ESP, self.esp0)
        self.uc.reg_write(UC_X86_REG_ECX, self.wipe)
        eip = self._run_until(rc.SITE_OUT, {SENTINEL_OUT, SENTINEL_RET})
        if eip == SENTINEL_OUT:
            assert self.uc.reg_read(UC_X86_REG_ESP) == self.esp0 - 8
            return "vanilla"
        if eip == SENTINEL_RET:
            assert self.uc.reg_read(UC_X86_REG_ESP) == self.esp0 + 8  # ret 4
            assert (self.uc.reg_read(UC_X86_REG_EAX) & 0xFF) == 1
            assert struct.unpack("<I", self.uc.mem_read(self.wipe + 4, 4))[0] == 0
            return "skip"
        raise AssertionError(f"unexpected EIP {eip:#x}")

    def call_upd(self):
        self.uc.mem_write(self.esp0, struct.pack("<II", SENTINEL_RET, 0x3C888889))
        self.uc.reg_write(UC_X86_REG_ESP, self.esp0)
        self.uc.reg_write(UC_X86_REG_ECX, self.wipe)
        eip = self._run_until(rc.SITE_UPD, {SENTINEL_UPD, SENTINEL_RET})
        if eip == SENTINEL_UPD:
            assert self.uc.reg_read(UC_X86_REG_ESP) == self.esp0 - 4 - 0x68
            return "vanilla"
        if eip == SENTINEL_RET:
            assert self.uc.reg_read(UC_X86_REG_ESP) == self.esp0 + 8  # ret 4
            return "skip"
        raise AssertionError(f"unexpected EIP {eip:#x}")

    def full_wipe(self):
        self.set_wipe_state(0)
        r_in = self.call_in()
        if r_in == "skip":
            self.uc.mem_write(self.esp0, struct.pack("<I", SENTINEL_RET))
            self.uc.reg_write(UC_X86_REG_ESP, self.esp0)
            self.uc.reg_write(UC_X86_REG_ECX, self.wipe)
            self._run_until(IS_IDLE_OR_COVERED, {SENTINEL_RET})
            assert (self.uc.reg_read(UC_X86_REG_EAX) & 0xFF) == 1
        r_upd = self.call_upd()
        r_out = self.call_out()
        assert r_in == r_upd == r_out, (r_in, r_upd, r_out)
        if r_out == "skip":
            self.uc.mem_write(self.esp0, struct.pack("<I", SENTINEL_RET))
            self.uc.reg_write(UC_X86_REG_ESP, self.esp0)
            self.uc.reg_write(UC_X86_REG_ECX, self.wipe)
            self._run_until(IS_IDLE_OR_COVERED, {SENTINEL_RET})
            assert (self.uc.reg_read(UC_X86_REG_EAX) & 0xFF) == 1
        return r_in


def main():
    if len(sys.argv) != 2:
        print("usage: test_replaylogo.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])

    # 1. Byte-for-byte match between replaylogo_cave.py and NoReplayLogo.lua
    code_in, code_out, _, patches = rc.assemble()
    src = open(LUA_PATH, "r", encoding="utf-8").read()
    m_in = re.search(r"local CODE_IN_HEX\s*=\s*(.*?)\n\n", src, re.S)
    m_out = re.search(r"local CODE_OUT_HEX\s*=\s*(.*?)\n\n", src, re.S)
    assert bytes.fromhex("".join(re.findall(r'"([0-9a-fA-F]+)"', m_in.group(1)))) == code_in
    assert bytes.fromhex("".join(re.findall(r'"([0-9a-fA-F]+)"', m_out.group(1)))) == code_out
    for k in ("in", "out", "upd"):
        assert patches[k].hex() in src, f"patch {k} mismatch"
    print(f"ok 1 - caves match replaylogo_cave.py byte-for-byte ({rc.DATA_SIZE}+{len(code_in)}+{len(code_out)} B)")

    # 2. Install, idempotency, event reset, toggles, dirty-cave abort & atomic rollback
    shared = {}
    mem, _, logs, events = run_mod(pe, shared=shared)
    assert any("installed NoReplayLogo v2" in l for l in logs), logs
    assert {"set_teams", "set_conditions", "after_set_conditions", "enter_replay_gallery"} <= set(events)
    _, _, l2, _ = run_mod(pe, shared=shared, overrides=[(r"^local MAX_PER_MATCH\s*=\s*2", "local MAX_PER_MATCH = 3")])
    assert any("already active" in l for l in l2)
    assert struct.unpack("<I", bytes(shared[rc.D_MAX + i] for i in range(4)))[0] == 3

    shared[rc.D_COUNT] = 2
    shared[rc.D_ACTIVE] = 1
    shared[rc.D_LASTP] = 3
    events["set_teams"](None, None)
    assert shared[rc.D_COUNT] == 0 and shared[rc.D_ACTIVE] == 0 and shared[rc.D_LASTP] == 0
    assert struct.unpack("<I", bytes(shared[rc.D_MAX + i] for i in range(4)))[0] == 3

    _, w, l, _ = run_mod(pe, overrides=[(r"^local WRITE\s*=\s*true", "local WRITE = false")])
    assert len(w) == 0 and any("WRITE = false" in x for x in l)
    _, w, l, _ = run_mod(pe, overrides=[(r"^local ENABLED\s*=\s*true", "local ENABLED = false")])
    assert len(w) == 0 and any("disabled" in x for x in l)

    for dirty_addr in (rc.DATA, rc.CODE_IN, rc.CODE_OUT):
        _, w, l, _ = run_mod(pe, shared={dirty_addr: 0xCC})
        assert len(w) == 0 and any("cave not empty" in x for x in l), (hex(dirty_addr), l)

    rb, _, l, _ = run_mod(pe, fail_at=rc.SITE_UPD)
    assert any("rolled back" in x for x in l), l
    assert bytes(rb[rc.SITE_IN + i] for i in range(7)) == rc.SITE_IN_ORIG
    assert bytes(rb[rc.SITE_OUT + i] for i in range(7)) == rc.SITE_OUT_ORIG
    assert bytes(rb[rc.DATA + i] for i in range(rc.DATA_SIZE)) == b"\x00" * rc.DATA_SIZE
    assert bytes(rb[rc.CODE_IN + i] for i in range(len(code_in))) == b"\x00" * len(code_in)
    assert bytes(rb[rc.CODE_OUT + i] for i in range(len(code_out))) == b"\x00" * len(code_out)
    print("ok 2 - install, idempotency, event reset, toggles, dirty-cave abort & atomic rollback")

    # 3. Unicorn smart scenario A: 1H shot -> 1H foul -> 1H corner -> 2H shot -> 2H goal
    emu_mem, _, _, _ = run_mod(pe)  # fresh default config (max_count=2, smart_split=1)
    emu = Emu(pe, emu_mem)
    emu.set_match_state(period=1, restart=3)
    assert emu.full_wipe() == "vanilla"
    assert emu.data()[0] == 1 and emu.data()[4] == 1
    emu.set_match_state(period=1, restart=5)   # 1H foul -> skip
    assert emu.full_wipe() == "skip"
    emu.set_match_state(period=1, restart=4)   # 1H corner -> skip
    assert emu.full_wipe() == "skip"
    emu.set_match_state(period=3, restart=3)   # 2H shot -> show #2 (crossed into 2H!)
    assert emu.full_wipe() == "vanilla"
    assert emu.data()[0] == 2 and emu.data()[4] == 3
    emu.set_match_state(period=3, restart=1)   # 2H goal -> skip (hard max 2!)
    assert emu.full_wipe() == "skip"

    # Rematch auto-reset (period drops from 3 -> 1)
    emu.set_match_state(period=1, restart=3)
    assert emu.full_wipe() == "vanilla"
    assert emu.data()[0] == 1 and emu.data()[4] == 1

    # Scenario B: 1H goal -> 1H foul (skip) -> 1H flagged penalty (#2) -> 2H goal (skip)
    emu.set_data(count=0, active=0, max_c=2, smart=1, lastp=0)
    emu.set_match_state(period=1, restart=1)
    assert emu.full_wipe() == "vanilla"
    emu.set_match_state(period=1, restart=5)
    assert emu.full_wipe() == "skip"
    emu.set_match_state(period=1, restart=5, pen1=1, pen2=1)
    assert emu.full_wipe() == "vanilla"
    emu.set_match_state(period=3, restart=1)
    assert emu.full_wipe() == "skip"

    # Scenario C: MAX_PER_MATCH=0 (disable all) & smart_split=0 (first 2 unconditionally)
    emu.set_data(count=0, active=0, max_c=0, smart=1, lastp=0)
    emu.set_match_state(period=1, restart=1)
    assert emu.full_wipe() == "skip"

    emu.set_data(count=0, active=0, max_c=2, smart=0, lastp=0)
    emu.set_match_state(period=1, restart=5)
    assert emu.full_wipe() == "vanilla"
    emu.set_match_state(period=1, restart=5)
    assert emu.full_wipe() == "vanilla"
    emu.set_match_state(period=3, restart=1)
    assert emu.full_wipe() == "skip"

    # Scenario D: null match pointer (menu/gallery) still obeys max_count & active pairing
    emu.set_data(count=0, active=0, max_c=2, smart=1, lastp=0)
    emu.set_match_state(null_match=True)
    assert emu.full_wipe() == "vanilla"
    assert emu.full_wipe() == "vanilla"
    assert emu.full_wipe() == "skip"

    # Scenario E: active wipe + non-idle StartIn passes through to vanilla (never interrupts)
    emu.set_data(count=2, active=1, max_c=2, smart=1, lastp=1)
    emu.set_wipe_state(4)
    assert emu.call_in() == "vanilla"
    print("ok 3 - Unicorn emulation: smart half-split, goal/penalty override, rematch reset, max=0, null-ptr, EBX/ECX & active pairing")

    # 4. Full 19-module coexistence
    owners, shared = {}, {}
    for fn in ALL_OTHER_MODULES + ["NoReplayLogo.lua"]:
        _, w, l, _ = run_mod(pe, src_path=os.path.join(HERE, fn), shared=shared)
        if fn == "NoReplayLogo.lua":
            assert any("installed NoReplayLogo v2" in x for x in l), l
        for a, d in w:
            for x in range(a, a + len(d)):
                assert x not in owners or owners[x] == fn, f"OVERLAP at {x:#x}: {owners[x]} vs {fn}"
                owners[x] = fn
    print(f"ok 4 - {len(ALL_OTHER_MODULES) + 1}-module coexistence: {len(owners)} bytes, 0 overlaps")
    print("\nRESULT: all NoReplayLogo v2 tests passed")


if __name__ == "__main__":
    main()
