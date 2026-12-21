#!/usr/bin/env python3
"""Full verification suite for MatchAI.lua on PES2017.exe (1.04 & 1.05).

Usage:
    PYTHONPATH=/tmp/pydeps python3 "pes database/exe/sider/test_match_ai.py" /tmp/check_v5/PES2017.exe
"""

import os
import re
import struct
import sys

from capstone import CS_ARCH_X86, CS_MODE_32, Cs
from lupa import LuaRuntime
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EBP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

HERE = os.path.dirname(os.path.abspath(__file__))
LUA_PATH = os.path.join(HERE, "MatchAI.lua")

# All 16 other modules installed in sider/ for coexistence verification.
OTHER_MODULES = [
    "MLCheck.lua",
    "MLClubRep.lua",
    "MLContracts.lua",
    "MLGrowth.lua",
    "MLMoney.lua",
    "MLNews.lua",
    "MLRanking.lua",
    "MLSimMatch.lua",
    "MLSimToDate.lua",
    "MLTeamSpirit.lua",
    "MLTransfers.lua",
    "MLYear.lua",
    "MLYouth.lua",
    "MatchRatings.lua",
    "NoFoulReplay.lua",
    "SeasonAwards.lua",
]

MAX_SUBS_READ_ADDRS = [0x02d47e16, 0x02d47e36, 0x02d47e47, 0x02d47e66, 0x02d47e82]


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
        for va_lo, va_hi, raw_hi, rptr in self.secs:
            if va_lo <= va < raw_hi:
                off = rptr + (va - va_lo)
                if va + n <= raw_hi:
                    return bytes(self.data[off : off + n])
                # zero-filled tail up to va_hi
                avail = raw_hi - va
                out = bytearray(self.data[off : off + avail])
                out.extend(b"\x00" * (n - avail))
                return bytes(out)
            if raw_hi <= va < va_hi and va + n <= va_hi:
                return b"\x00" * n
        return None


def make_lua(pe, source_overrides=None, fail_write_at=None, track_writes=None):
    src = open(LUA_PATH, "r", encoding="utf-8").read()
    if source_overrides:
        for pat, repl in source_overrides:
            src2, cnt = re.subn(pat, repl, src, count=1, flags=re.M)
            assert cnt == 1, f"override failed: {pat}"
            src = src2

    mem = {}
    logs = []
    writes = []

    def mem_read(addr, n):
        out = bytearray()
        for i in range(n):
            a = addr + i
            if a in mem:
                out.append(mem[a])
            else:
                b = pe.read(a, 1)
                if b is None:
                    return None
                out.append(b[0])
        return bytes(out)

    def mem_write(addr, data):
        if isinstance(data, str):
            data = data.encode("latin1")
        if fail_write_at is not None and addr == fail_write_at:
            # Simulate failed write (drop it without storing)
            return
        for i, b in enumerate(data):
            mem[addr + i] = b
        writes.append((addr, len(data), bytes(data)))
        if track_writes is not None:
            track_writes.append((addr, len(data)))

    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    g = lua.globals()
    g.log = lambda msg: logs.append(msg.decode("latin1") if isinstance(msg, bytes) else str(msg))
    m_tbl = lua.table()
    m_tbl[b"read"] = mem_read
    m_tbl[b"write"] = mem_write
    g.memory = m_tbl

    mod = lua.execute(src.encode("utf-8"))
    ctx = lua.table()
    mod[b"init"](ctx)
    return mem, writes, [s for s in logs], mem_read


def test_presets_and_disasm(pe):
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    for preset in ("vanilla", "realistic", "proactive"):
        mem, writes, logs, mread = make_lua(pe, [(r'^local PRESET = "realistic"$', f'local PRESET = "{preset}"')])
        if preset == "vanilla":
            assert len(writes) == 0, f"vanilla wrote {len(writes)} times: {logs}"
            assert any("already active" in l for l in logs), logs
        else:
            exp_changed = 27 if preset == "realistic" else 29
            exp_unch = 29 - exp_changed
            exp_subs = exp_changed - 5
            assert len(writes) == exp_changed, f"{preset} wrote {len(writes)} != {exp_changed}: {logs}"
            assert any(f"installed preset={preset} (5 tactics, {exp_subs} subs patched, {exp_unch} unchanged, 0 cave bytes)" in l for l in logs), logs
            # Verify every write stays on exact instruction boundary & valid decode.
            for addr, ln, data in writes:
                ins = list(md.disasm(data, addr))
                assert sum(i.size for i in ins) == ln and len(ins) >= 1, f"bad insn(s) at {addr:#x}: {data.hex()}"
                if addr != 0x02d47e1f:
                    assert len(ins) == 1, f"expected single insn at {addr:#x}: {data.hex()}"
            # Verify paired stamina clamp matches!
            cmp_b = mread(0x02d48305, 3)
            mov_b = mread(0x02d4830a, 5)
            assert cmp_b[2] == struct.unpack_from("<I", mov_b, 1)[0], f"clamp mismatch: {cmp_b.hex()} vs {mov_b.hex()}"
            # Verify NO 5-sub rule: max_subs reads are untouched!
            for a in MAX_SUBS_READ_ADDRS:
                assert a not in mem, f"max_subs read modified at {a:#x}"
    print("ok 1 - presets, disasm boundaries, paired stamina clamp, no 5-sub rule")


def test_guards_and_rollback(pe):
    # WRITE = false
    mem, writes, logs, _ = make_lua(pe, [(r"^local WRITE = true$", "local WRITE = false")])
    assert len(writes) == 0 and any("WRITE = false" in l for l in logs), logs

    # ENABLED = false
    mem, writes, logs, _ = make_lua(pe, [(r"^local ENABLED = true$", "local ENABLED = false")])
    assert len(writes) == 0 and any("ENABLED = false" in l for l in logs), logs

    # ENABLE_TACTICS = false -> only 22 subs changed (2 HT deficits stay vanilla in realistic)
    mem, writes, logs, _ = make_lua(pe, [(r"^local ENABLE_TACTICS = true$", "local ENABLE_TACTICS = false")])
    assert len(writes) == 22, (len(writes), logs)

    # ENABLE_SUBS = false -> only 5 tactics
    mem, writes, logs, _ = make_lua(pe, [(r"^local ENABLE_SUBS = true$", "local ENABLE_SUBS = false")])
    assert len(writes) == 5, (len(writes), logs)

    # Idempotency (second init sees all 29 sites matching)
    src = open(LUA_PATH, "r", encoding="utf-8").read()
    shared = {}
    logs = []
    writes = []
    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    g = lua.globals()
    g.log = lambda msg: logs.append(msg.decode("latin1") if isinstance(msg, bytes) else str(msg))
    m_tbl = lua.table()
    m_tbl[b"read"] = lambda a, n: bytes(shared[a + i] if (a + i) in shared else pe.read(a + i, 1)[0] for i in range(n))
    def sw(a, d):
        if isinstance(d, str): d = d.encode("latin1")
        for i, b in enumerate(d): shared[a + i] = b
        writes.append((a, len(d)))
    m_tbl[b"write"] = sw
    g.memory = m_tbl
    mod = lua.execute(src.encode("utf-8"))
    mod[b"init"](lua.table())
    assert len(writes) == 27
    writes.clear()
    logs.clear()
    mod[b"init"](lua.table())
    assert len(writes) == 0 and any("already active (29 sites match)" in l for l in logs), logs

    # Foreign byte abort
    orig_byte = pe.data
    pe_copy = PEImage(sys.argv[1])
    for va_lo, va_hi, raw_hi, rptr in pe_copy.secs:
        if va_lo <= 0x02d42361 < raw_hi:
            pe_copy.data[rptr + (0x02d42361 - va_lo)] ^= 0xFF
            break
    _, writes, logs, _ = make_lua(pe_copy)
    assert len(writes) == 0 and any("unexpected bytes at CB_DRIB_MIN" in l for l in logs), logs

    # Atomic rollback on failed write mid-way (SA_STAM_CAP_MOV)
    mem, writes, logs, mread = make_lua(pe, fail_write_at=0x02d4830a)
    assert any("rolled back" in l for l in logs), logs
    # Verify every single touched address is restored to vanilla bytes!
    for a, _ in [(w[0], w[1]) for w in writes]:
        assert mread(a, 1) == pe.read(a, 1), f"rollback missed byte at {a:#x}"

    # Invalid configs
    bad_cases = [
        [(r'^local PRESET = "realistic"$', 'local PRESET = "bogus"')],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"sa_bal_one3\s*=\s*11,", "sa_bal_one3 = 25,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"sa_stam_cap\s*=\s*60,", "sa_stam_cap = 150,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"ams_min_shots_et\s*=\s*2,", "ams_min_shots_et = 9,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"sc_second_min\s*=\s*11,", "sc_second_min = 30,")],
    ]
    for ov in bad_cases:
        _, writes, logs, _ = make_lua(pe, ov)
        assert len(writes) == 0 and any("INVALID CONFIG" in l for l in logs), (ov, logs)

    print("ok 2 - guards, toggles, idempotency, foreign-byte abort, atomic rollback, config validation")


def test_coexistence(pe):
    # Track every written byte span from all 16 existing modules + MatchAI.lua
    owners = {}
    all_modules = OTHER_MODULES + ["MatchAI.lua"]
    shared = {}

    for fn in all_modules:
        path = os.path.join(HERE, fn)
        assert os.path.exists(path), f"missing {fn}"
        src = open(path, "r", encoding="utf-8").read()
        mod_writes = []
        lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        g = lua.globals()
        logs = []
        g.log = lambda msg, _l=logs: _l.append(msg.decode("latin1") if isinstance(msg, bytes) else str(msg))
        m_tbl = lua.table()
        def mr(addr, n, _sh=shared):
            addr, n = int(addr), int(n)
            out = bytearray()
            for i in range(n):
                a = addr + i
                if a in _sh:
                    out.append(_sh[a])
                else:
                    b = pe.read(a, 1)
                    if b is None:
                        return None
                    out.append(b[0])
            return bytes(out)
        def mw(addr, data, _sh=shared, _mw=mod_writes):
            addr = int(addr)
            if isinstance(data, str):
                data = data.encode("latin1")
            for i, b in enumerate(data):
                _sh[addr + i] = b
            _mw.append((addr, len(data)))
        m_tbl[b"read"] = mr
        m_tbl[b"write"] = mw
        g.memory = m_tbl
        # Provide minimal Sider stub globals used by MLCheck / etc.
        g.bit = lua.execute(b"return { band=function(a,b) return a&b end, bor=function(a,b) return a|b end, bxor=function(a,b) return a~b end, lshift=function(a,b) return a<<b end, rshift=function(a,b) return a>>b end }")
        mod = lua.execute(src.encode("utf-8"))
        ctx = lua.table()
        ctx[b"sider_dir"] = (HERE + "/").encode("latin1")
        ctx[b"register"] = lambda *a: None
        mod[b"init"](ctx)

        if fn == "MatchAI.lua":
            assert len(mod_writes) == 27, f"MatchAI failed to coexist: {logs}"
        for addr, ln in mod_writes:
            for a in range(addr, addr + ln):
                if a in owners:
                    # Ignore same-module self-overwrites (e.g., MLSimToDate).
                    if owners[a] != fn:
                        raise AssertionError(f"OVERLAP at {a:#010x}: {owners[a]} vs {fn}")
                owners[a] = fn

    print(f"ok 3 - 17-module coexistence (incl. MLRanking v3 + MatchRatings v4 + NoFoulReplay): {len(owners)} bytes, 0 overlaps")


def emu_sub_clamp(pe, patch_mem, raw_val):
    code_base = 0x02d48000
    code_size = 0x1000
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    uc.mem_map(code_base, code_size)
    raw = bytearray(pe.read(code_base, code_size))
    for a, b in patch_mem.items():
        if code_base <= a < code_base + code_size:
            raw[a - code_base] = b
    uc.mem_write(code_base, bytes(raw))
    uc.reg_write(UC_X86_REG_ESI, raw_val & 0xFFFFFFFF)
    uc.emu_start(0x02d48305, 0x02d48317, count=20)
    return uc.reg_read(UC_X86_REG_ESI)


def emu_cb_dribble(pe, patch_mem, period, minute):
    code_base = 0x02d42000
    code_size = 0x1000
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    uc.mem_map(code_base, code_size)
    raw = bytearray(pe.read(code_base, code_size))
    for a, b in patch_mem.items():
        if code_base <= a < code_base + code_size:
            raw[a - code_base] = b
    uc.mem_write(code_base, bytes(raw))
    uc.reg_write(UC_X86_REG_ECX, period)
    uc.reg_write(UC_X86_REG_EAX, minute)
    # Execute just the 2nd-half check [0x02d4235c..0x02d4236f] -> stop at either allow (0x02d4236f) or deny (0x02d42549)
    # Redirect the jae/jl? Easy: map 0x02d4236f check via pc after count or small loop.
    uc.emu_start(0x02d4235c, 0x02d4236f, count=4)
    # Actually check EFLAGS/EIP: if EIP == 0x02d4236f -> allowed!
    from unicorn.x86_const import UC_X86_REG_EIP
    return uc.reg_read(UC_X86_REG_EIP) == 0x02d4236f


def test_emulation(pe):
    van, _, _, _ = make_lua(pe, [(r'^local PRESET = "realistic"$', 'local PRESET = "vanilla"')])
    real, _, _, _ = make_lua(pe, [(r'^local PRESET = "realistic"$', 'local PRESET = "realistic"')])
    pro, _, _, _ = make_lua(pe, [(r'^local PRESET = "realistic"$', 'local PRESET = "proactive"')])

    # SubCheck_A minute-budget (2nd half, max_subs=3, NEVER exceeds 3!)
    for mem, name, table in [
        (van, "vanilla",   {3: (10, 20), 2: (15, 25, 35), 1: (25,)}),
        (real, "realistic", {3: (7, 16),  2: (11, 20, 30), 1: (22,)}),
        (pro, "proactive", {3: (5, 12),  2: (8, 16, 26),  1: (18,)}),
    ]:
        # Urgency 3
        t2, tf = table[3]
        def run_budget(u, m):
            code_base = 0x02d47000
            code_size = 0x2000
            uc = Uc(UC_ARCH_X86, UC_MODE_32)
            uc.mem_map(code_base, code_size)
            raw = bytearray(pe.read(code_base, code_size))
            for a, b in mem.items():
                if code_base <= a < code_base + code_size:
                    raw[a - code_base] = b
            uc.mem_write(code_base, bytes(raw))
            data = 0x10000000
            uc.mem_map(data, 0x4000)
            ebp = data + 0x3800
            status = data + 0x100
            cfg_ptr = data + 0x3000
            uc.mem_write(status + 0x1168, struct.pack("<I", 3))
            uc.mem_write(cfg_ptr + 0x18, bytes([3]))
            uc.mem_write(ebp - 0x8C, struct.pack("<I", status))
            uc.mem_write(ebp - 0x64, struct.pack("<I", cfg_ptr))
            uc.reg_write(UC_X86_REG_EBP, ebp)
            uc.reg_write(UC_X86_REG_ESP, ebp - 0x200)
            uc.reg_write(UC_X86_REG_ECX, m)
            uc.reg_write(UC_X86_REG_ESI, 0)
            uc.reg_write(UC_X86_REG_EBX, u)
            uc.emu_start(0x02d47ddb, 0x02d47e86, count=100)
            return uc.reg_read(UC_X86_REG_ESI)

        assert run_budget(3, t2 - 1) == 0, f"{name} u3 @{t2-1}"
        assert run_budget(3, t2) == 2, f"{name} u3 @{t2}"
        assert run_budget(3, tf) == 3, f"{name} u3 @{tf}"
        t1, t2b, tfb = table[2]
        assert run_budget(2, t1 - 1) == 0
        assert run_budget(2, t1) == 1
        assert run_budget(2, t2b) == 2
        # Vanilla PES 2017 has a real shipped missing-else bug at 0x02d47e1f:
        # it sets esi=3 at 80'+ then falls into cmp ecx, 25 and overwrites esi=2!
        # MatchAI fixes it cleanly (0 cave bytes) in realistic & proactive.
        expected_full = 2 if name == "vanilla" else 3
        assert run_budget(2, tfb) == expected_full, f"{name} u2 @{tfb}: got {run_budget(2, tfb)} != {expected_full}"
        (tc,) = table[1]
        assert run_budget(1, tc - 1) == 0
        assert run_budget(1, tc) == 2
        # Never exceeds max_subs = 3 even at minute 45!
        for u in (1, 2, 3):
            assert run_budget(u, 45) <= 3

    # Stamina clamp checks
    for mem, cap in [(van, 50), (real, 60), (pro, 68)]:
        assert emu_sub_clamp(pe, mem, -5) == 0
        assert emu_sub_clamp(pe, mem, 0) == 0
        assert emu_sub_clamp(pe, mem, cap - 1) == cap - 1
        assert emu_sub_clamp(pe, mem, cap) == cap
        assert emu_sub_clamp(pe, mem, cap + 1) == cap
        assert emu_sub_clamp(pe, mem, 99) == cap

    # CBDribble 2nd-half minute gate (vanilla 30', realistic 20', proactive 12')
    assert not emu_cb_dribble(pe, van, 3, 25)
    assert emu_cb_dribble(pe, van, 3, 30)
    assert not emu_cb_dribble(pe, real, 3, 19)
    assert emu_cb_dribble(pe, real, 3, 20)
    assert not emu_cb_dribble(pe, pro, 3, 11)
    assert emu_cb_dribble(pe, pro, 3, 12)

    print("ok 4 - Unicorn CPU emulation: SubCheck_A budgets, max_subs<=3, stamina clamps, CBDribble gate")


def main():
    if len(sys.argv) != 2:
        print("usage: test_match_ai.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])
    test_presets_and_disasm(pe)
    test_guards_and_rollback(pe)
    test_coexistence(pe)
    test_emulation(pe)
    print("\nRESULT: all MatchAI tests passed")


if __name__ == "__main__":
    main()
