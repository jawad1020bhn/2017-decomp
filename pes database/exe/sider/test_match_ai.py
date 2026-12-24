#!/usr/bin/env python3
"""Full verification suite for MatchAI.lua v5 on PES2017.exe (1.04 & 1.05).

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
    UC_X86_REG_EIP,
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
# Unique ref==1 .xtls data sites (all other sites are executable code in .trace).
DATA_SITES = {
    0x01f16010: ("f64", 8),  # SubConceptPassCut
    0x01f142f8: ("f32", 4),  # SubConceptLongPassLayOffAndToSide
}
# Explicitly excluded compact-block classes & COM_MGR difficulty gates (user constraints).
RETREAT_BLOCK_RANGES = [
    (0x02d0d000, 0x02d11000),  # RetreatBlock* / RetreatCrossBlock* neighborhood guard
    (0x0428eb90, 0x0428ecb0),  # Excluded COM_MGR difficulty gates (0x0428ebaf..0x0428ec8e)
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
        for va_lo, va_hi, raw_hi, rptr in self.secs:
            if va_lo <= va < raw_hi:
                off = rptr + (va - va_lo)
                if va + n <= raw_hi:
                    return bytes(self.data[off : off + n])
                avail = raw_hi - va
                out = bytearray(self.data[off : off + avail])
                out.extend(b"\x00" * (n - avail))
                return bytes(out)
            if raw_hi <= va < va_hi and va + n <= va_hi:
                return b"\x00" * n
        return None


def make_lua(pe, source_overrides=None, fail_write_at=None):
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
        addr, n = int(addr), int(n)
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
        addr = int(addr)
        if isinstance(data, str):
            data = data.encode("latin1")
        if fail_write_at is not None and addr == fail_write_at:
            return
        for i, b in enumerate(data):
            mem[addr + i] = b
        writes.append((addr, len(data), bytes(data)))

    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    g = lua.globals()
    g.log = lambda msg: logs.append(msg.decode("latin1") if isinstance(msg, bytes) else str(msg))
    m_tbl = lua.table()
    m_tbl[b"read"] = mem_read
    m_tbl[b"write"] = mem_write
    g.memory = m_tbl

    mod = lua.execute(src.encode("utf-8"))
    mod[b"init"](lua.table())
    return mem, writes, logs, mem_read


def test_presets_and_disasm(pe):
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    # Verify DATA_SITES truly have ref count == 1 in this exe build!
    for da, (_, dn) in DATA_SITES.items():
        rc = pe.data.count(struct.pack("<I", da))
        assert rc == 1, f"data site {da:#x} has refs={rc} (expected 1)"

    for preset in ("vanilla", "realistic", "pro_competitive"):
        mem, writes, logs, mread = make_lua(pe, [(r'^local PRESET = "realistic"$', f'local PRESET = "{preset}"')])
        if preset == "vanilla":
            assert len(writes) == 0, f"vanilla wrote {len(writes)} times: {logs}"
            assert any("already active (103 sites match)" in l for l in logs), logs
        else:
            exp_changed = 101 if preset == "realistic" else 103
            exp_unch = 103 - exp_changed
            exp_subs = 22 if preset == "realistic" else 24
            assert len(writes) == exp_changed, f"{preset} wrote {len(writes)} != {exp_changed}: {logs}"
            assert any(
                f"installed preset={preset} (playbook=14 think=2 runners=15 tactics=6 subs={exp_subs} offball=6 onball_pro=12 passing=7 combos=17, {exp_unch} unchanged, 0 cave bytes)" in l
                for l in logs
            ), logs

            for addr, ln, data in writes:
                # Never touch RetreatBlock* addresses
                for lo, hi in RETREAT_BLOCK_RANGES:
                    assert not (lo <= addr < hi), f"forbidden RetreatBlock write at {addr:#x}"
                if addr in DATA_SITES:
                    kind, exp_ln = DATA_SITES[addr]
                    assert ln == exp_ln
                    val = struct.unpack("<d" if kind == "f64" else "<f", data)[0]
                    assert val > 0
                    continue
                ins = list(md.disasm(data, addr))
                assert sum(i.size for i in ins) == ln and len(ins) >= 1, f"bad insn(s) at {addr:#x}: {data.hex()}"

            # Verify paired stamina clamp matches!
            cmp_b = mread(0x02d48305, 3)
            mov_b = mread(0x02d4830a, 5)
            assert cmp_b[2] == struct.unpack_from("<I", mov_b, 1)[0], f"clamp mismatch: {cmp_b.hex()} vs {mov_b.hex()}"

            # Verify exact ref==1 float/double targets
            pc_val = struct.unpack("<d", mread(0x01f16010, 8))[0]
            lp_val = struct.unpack("<f", mread(0x01f142f8, 4))[0]
            if preset == "realistic":
                assert pc_val == 529.0 and lp_val == 1369.0
            else:
                assert pc_val == 400.0 and lp_val == 1600.0

            # Verify exact Layer 6 RO .xtls double targets via `fmul qword ptr [addr]`
            exp_slsr = 1.5 if preset == "realistic" else 1.0
            exp_abp = 0.75 if preset == "realistic" else 0.5
            for fa, exp_d in [(0x02d6ecf4, exp_slsr), (0x02d6ed59, exp_slsr), (0x0300d7c8, exp_abp)]:
                fb = mread(fa, 6)
                assert fb[:2] == b"\xdc\x0d", f"bad fmul opcode at {fa:#x}: {fb.hex()}"
                ptr = struct.unpack_from("<I", fb, 2)[0]
                got_d = struct.unpack("<d", pe.read(ptr, 8))[0]
                assert got_d == exp_d, f"fmul target at {fa:#x} -> {ptr:#x} = {got_d} != {exp_d}"

            # Verify exact Layer 7 RO .xtls double targets via `fcomp qword ptr [addr]`
            exp_fdist = 12.0 if preset == "realistic" else 14.0
            exp_fsq = 324.0 if preset == "realistic" else 400.0
            for fa, exp_d in [(0x042b78d2, exp_fdist), (0x042a869f, exp_fsq)]:
                fb = mread(fa, 6)
                assert fb[:2] == b"\xdc\x1d", f"bad fcomp opcode at {fa:#x}: {fb.hex()}"
                ptr = struct.unpack_from("<I", fb, 2)[0]
                got_d = struct.unpack("<d", pe.read(ptr, 8))[0]
                assert got_d == exp_d, f"fcomp target at {fa:#x} -> {ptr:#x} = {got_d} != {exp_d}"

            # Verify NO 5-sub rule: max_subs reads are untouched!
            for a in MAX_SUBS_READ_ADDRS:
                assert a not in mem, f"max_subs read modified at {a:#x}"

    # Verify custom preset works (incl. Layer 6 off-the-ball, Layer 7 onball_pro, Layer 8 passing & Layer 9 combos)
    _, writes, logs, mread = make_lua(pe, [
        (r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
        (r"passcut_min_sq\s*=\s*529,", "passcut_min_sq = 484,"),
        (r"lplayoff_max_sq\s*=\s*1369,", "lplayoff_max_sq = 1444,"),
        (r"tu_clear_ticks\s*=\s*60,", "tu_clear_ticks = 72,"),
        (r"csr_chance_cd\s*=\s*24,", "csr_chance_cd = 18,"),
        (r"tasr_react_cd\s*=\s*24,", "tasr_react_cd = 15,"),
        (r"feint_cd\s*=\s*24,", "feint_cd = 16,"),
        (r"feint_dist\s*=\s*12,", "feint_dist = 14,"),
        (r"shoot_e83_dist_sq\s*=\s*324,", "shoot_e83_dist_sq = 400,"),
        (r"onepat2_cd\s*=\s*24,", "onepat2_cd = 16,"),
        (r"pass_fwd_sc_cd\s*=\s*24,", "pass_fwd_sc_cd = 18,"),
        (r"gk_clear_cd\s*=\s*72,", "gk_clear_cd = 96,"),
        (r"side_make_sp_cd\s*=\s*3,", "side_make_sp_cd = 2,"),
    ])
    assert len(writes) == 101, (len(writes), logs)
    assert struct.unpack("<d", mread(0x01f16010, 8))[0] == 484.0
    assert struct.unpack("<f", mread(0x01f142f8, 4))[0] == 1444.0
    assert mread(0x0429fe47, 5) == b"\xb8" + struct.pack("<I", 72)
    assert mread(0x02d6a8fb, 5) == b"\xb8" + struct.pack("<I", 18)
    assert mread(0x0302347a, 5) == b"\xb8" + struct.pack("<I", 15)
    assert mread(0x042b77f0, 5) == b"\xb8" + struct.pack("<I", 16)
    assert mread(0x042bac8e, 5) == b"\xb8" + struct.pack("<I", 16)
    assert mread(0x042b3ef8, 5) == b"\xb8" + struct.pack("<I", 18)
    assert mread(0x042a11e3, 5) == b"\xb8" + struct.pack("<I", 96)
    assert mread(0x02cf1d91, 3) == bytes.fromhex("8d1400")
    assert struct.unpack("<d", pe.read(struct.unpack_from("<I", mread(0x042b78d2, 6), 2)[0], 8))[0] == 14.0
    assert struct.unpack("<d", pe.read(struct.unpack_from("<I", mread(0x042a869f, 6), 2)[0], 8))[0] == 400.0

    print("ok 1 - presets (vanilla/realistic/pro_competitive/custom), disasm boundaries, ref==1 floats, RO .xtls swaps, no 5-sub rule, no RetreatBlock, no COM_MGR gates")


def test_guards_and_rollback(pe):
    # WRITE = false
    _, writes, logs, _ = make_lua(pe, [(r"^local WRITE = true$", "local WRITE = false")])
    assert len(writes) == 0 and any("WRITE = false" in l for l in logs), logs

    # ENABLED = false
    _, writes, logs, _ = make_lua(pe, [(r"^local ENABLED = true$", "local ENABLED = false")])
    assert len(writes) == 0 and any("ENABLED = false" in l for l in logs), logs

    # All 9 layer toggles individually isolated
    toggle_cases = [
        ("ENABLE_PLAYBOOK",    14),
        ("ENABLE_THINK_UNITS",  2),
        ("ENABLE_RUNNERS",     15),
        ("ENABLE_TACTICS",      6),
        ("ENABLE_SUBS",        22),  # 24 sites - 2 unchanged HT deficits in realistic
        ("ENABLE_OFFBALL",      6),
        ("ENABLE_ONBALL_PRO",  12),
        ("ENABLE_PASSING",      7),
        ("ENABLE_COMBOS",      17),
    ]
    all_toggles = [t for t, _ in toggle_cases]
    for keep, exp_n in toggle_cases:
        ovs = [(rf"^local {t}\s*=\s*true", f"local {t} = false") for t in all_toggles if t != keep]
        _, writes, logs, _ = make_lua(pe, ovs)
        assert len(writes) == exp_n, f"only {keep}: wrote {len(writes)} != {exp_n}: {logs}"

    # All toggles false
    ovs = [(rf"^local {t}\s*=\s*true", f"local {t} = false") for t in all_toggles]
    _, writes, logs, _ = make_lua(pe, ovs)
    assert len(writes) == 0 and any("all layer toggles are false" in l for l in logs), logs

    # Idempotency (second init sees all 103 sites matching)
    src = open(LUA_PATH, "r", encoding="utf-8").read()
    shared = {}
    logs = []
    writes = []
    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    g = lua.globals()
    g.log = lambda msg: logs.append(msg.decode("latin1") if isinstance(msg, bytes) else str(msg))
    m_tbl = lua.table()
    m_tbl[b"read"] = lambda a, n: bytes(shared[int(a) + i] if (int(a) + i) in shared else pe.read(int(a) + i, 1)[0] for i in range(int(n)))
    def sw(a, d):
        a = int(a)
        if isinstance(d, str): d = d.encode("latin1")
        for i, b in enumerate(d): shared[a + i] = b
        writes.append((a, len(d)))
    m_tbl[b"write"] = sw
    g.memory = m_tbl
    mod = lua.execute(src.encode("utf-8"))
    mod[b"init"](lua.table())
    assert len(writes) == 101
    writes.clear()
    logs.clear()
    mod[b"init"](lua.table())
    assert len(writes) == 0 and any("already active (103 sites match)" in l for l in logs), logs

    # Foreign byte abort (code site + data site + Layer 6 offball + Layer 7 onball_pro + Layer 8 passing + Layer 9 combos)
    for bad_addr, bad_name in [
        (0x02d42361, "CB_DRIB_MIN"),
        (0x01f16010, "PASSCUT_MIN_SQ"),
        (0x02d70aca, "LB_CD_1"),
        (0x02d6a8fb, "CSR_CHANCE_CD"),
        (0x042b77f0, "FEINT_CD"),
        (0x042a9814, "SHOOT_E83_COM"),
        (0x042b3ef8, "PASS_FWD_SC_CD"),
        (0x02cf1d91, "SIDE_MAKE_SP_CD"),
    ]:
        pe_copy = PEImage(sys.argv[1])
        for va_lo, va_hi, raw_hi, rptr in pe_copy.secs:
            if va_lo <= bad_addr < raw_hi:
                pe_copy.data[rptr + (bad_addr - va_lo)] ^= 0xFF
                break
        _, writes, logs, _ = make_lua(pe_copy)
        assert len(writes) == 0 and any(f"unexpected bytes at {bad_name}" in l for l in logs), (bad_name, logs)

    # Atomic rollback on failed write mid-way (LB_CD_3, SA_STAM_CAP_MOV, TASR_REACT_CD, FEINT_CD, SIDE_MAKE_SP_CD)
    for fail_addr in (0x02d7150f, 0x02d4830a, 0x0302347a, 0x042b77f0, 0x02cf1d91):
        _, writes, logs, mread = make_lua(pe, fail_write_at=fail_addr)
        assert any("rolled back" in l for l in logs), (hex(fail_addr), logs)
        for a, ln, _ in writes:
            assert mread(a, ln) == pe.read(a, ln), f"rollback missed bytes at {a:#x}"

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
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"passcut_min_sq\s*=\s*529,", "passcut_min_sq = 500,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"fcp_duration_1\s*=\s*7,", "fcp_duration_1 = 99,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"lb_cd_1\s*=\s*24,", "lb_cd_1 = 2,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"abp_repos_delay\s*=\s*0\.75,", "abp_repos_delay = 99,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"tasr_react_cd\s*=\s*24,", "tasr_react_cd = 1,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"feint_cd\s*=\s*24,", "feint_cd = 1,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"feint_dist\s*=\s*12,", "feint_dist = 99,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"shoot_e83_dist_sq\s*=\s*324,", "shoot_e83_dist_sq = 999,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"drib_match_com\s*=\s*1,", "drib_match_com = 2,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"pass_fwd_sc_cd\s*=\s*24,", "pass_fwd_sc_cd = 1,")],
        [(r'^local PRESET = "realistic"$', 'local PRESET = "custom"'),
         (r"side_make_sp_cd\s*=\s*3,", "side_make_sp_cd = 9,")],
    ]
    for ov in bad_cases:
        _, writes, logs, _ = make_lua(pe, ov)
        assert len(writes) == 0 and any("INVALID CONFIG" in l for l in logs), (ov, logs)

    print("ok 2 - guards, 9 layer toggles, idempotency, foreign-byte abort, atomic rollback, config validation")


def test_coexistence(pe):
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
        g.bit = lua.execute(b"return { band=function(a,b) return a&b end, bor=function(a,b) return a|b end, bxor=function(a,b) return a~b end, lshift=function(a,b) return a<<b end, rshift=function(a,b) return a>>b end }")
        mod = lua.execute(src.encode("utf-8"))
        ctx = lua.table()
        ctx[b"sider_dir"] = (HERE + "/").encode("latin1")
        ctx[b"register"] = lambda *a: None
        mod[b"init"](ctx)

        if fn == "MatchAI.lua":
            assert len(mod_writes) == 101, f"MatchAI v5 failed to coexist: {logs}"
        for addr, ln in mod_writes:
            for a in range(addr, addr + ln):
                if a in owners and owners[a] != fn:
                    raise AssertionError(f"OVERLAP at {a:#010x}: {owners[a]} vs {fn}")
                owners[a] = fn

    print(f"ok 3 - 17-module coexistence (incl. MLRanking v3 + MatchRatings v4 + NoFoulReplay): {len(owners)} bytes, 0 overlaps")


def emu_snippet(pe, patch_mem, start, end, regs, max_ins=20):
    base = start & ~0xFFF
    size = ((end - base) + 0x1FFF) & ~0xFFF
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    uc.mem_map(base, size)
    raw = bytearray(pe.read(base, size))
    for a, b in patch_mem.items():
        if base <= a < base + size:
            raw[a - base] = b
    uc.mem_write(base, bytes(raw))
    for r, v in regs.items():
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.emu_start(start, end, count=max_ins)
    return uc


def emu_sub_clamp(pe, patch_mem, raw_val):
    uc = emu_snippet(pe, patch_mem, 0x02d48305, 0x02d48317, {UC_X86_REG_ESI: raw_val})
    return uc.reg_read(UC_X86_REG_ESI)


def emu_cb_dribble(pe, patch_mem, period, minute):
    uc = emu_snippet(pe, patch_mem, 0x02d4235c, 0x02d4236f, {UC_X86_REG_ECX: period, UC_X86_REG_EAX: minute}, max_ins=4)
    return uc.reg_read(UC_X86_REG_EIP) == 0x02d4236f


def test_emulation(pe):
    van, _, _, _ = make_lua(pe, [(r'^local PRESET = "realistic"$', 'local PRESET = "vanilla"')])
    real, _, _, _ = make_lua(pe, [(r'^local PRESET = "realistic"$', 'local PRESET = "realistic"')])
    pro, _, _, _ = make_lua(pe, [(r'^local PRESET = "realistic"$', 'local PRESET = "pro_competitive"')])

    # 1) SubCheck_A minute-budget (2nd half, max_subs=3, NEVER exceeds 3!)
    for mem, name, table in [
        (van,  "vanilla",         {3: (10, 20), 2: (15, 25, 35), 1: (25,)}),
        (real, "realistic",       {3: (7, 16),  2: (11, 20, 30), 1: (22,)}),
        (pro,  "pro_competitive", {3: (5, 12),  2: (8, 16, 26),  1: (18,)}),
    ]:
        t2, tf = table[3]
        def run_budget(u, m):
            code_base, code_size = 0x02d47000, 0x2000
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

        assert run_budget(3, t2 - 1) == 0 and run_budget(3, t2) == 2 and run_budget(3, tf) == 3
        t1, t2b, tfb = table[2]
        assert run_budget(2, t1 - 1) == 0 and run_budget(2, t1) == 1 and run_budget(2, t2b) == 2
        assert run_budget(2, tfb) == (2 if name == "vanilla" else 3)
        (tc,) = table[1]
        assert run_budget(1, tc - 1) == 0 and run_budget(1, tc) == 2
        for u in (1, 2, 3):
            assert run_budget(u, 45) <= 3

    # 2) Stamina clamps
    for mem, cap in [(van, 50), (real, 60), (pro, 68)]:
        assert emu_sub_clamp(pe, mem, -5) == 0
        assert emu_sub_clamp(pe, mem, cap - 1) == cap - 1
        assert emu_sub_clamp(pe, mem, cap + 1) == cap
        assert emu_sub_clamp(pe, mem, 99) == cap

    # 3) CBDribble 2H gate
    assert not emu_cb_dribble(pe, van, 3, 25) and emu_cb_dribble(pe, van, 3, 30)
    assert not emu_cb_dribble(pe, real, 3, 19) and emu_cb_dribble(pe, real, 3, 20)
    assert not emu_cb_dribble(pe, pro, 3, 11) and emu_cb_dribble(pe, pro, 3, 12)

    # 4) v2 inline multiplier & tps_mov emulations (TPS = 48)
    TPS = 48
    for mem, exp_ko, exp_ovl, exp_cagk, exp_tri1, exp_tri2, exp_shoot, exp_fcmax, exp_clr, exp_lb, exp_pawin in [
        (van,  5,  6, 10, 8, 4, 5,  8, 48, 48, 192),
        (real, 9,  8,  5, 4, 2, 3, 10, 60, 24, 288),
        (pro,  9,  9,  3, 2, 1, 2, 12, 72, 16, 336),
    ]:
        # KickOffPattern (ecx)
        assert emu_snippet(pe, mem, 0x02d4571d, 0x02d45720, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_ECX) == exp_ko * TPS
        # OverlapCB window (ecx)
        assert emu_snippet(pe, mem, 0x02d64f4d, 0x02d64f52, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_ECX) == exp_ovl * TPS
        # CounterAfterGkCatch cooldown (ecx)
        assert emu_snippet(pe, mem, 0x02cd3d6a, 0x02cd3d6f, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_ECX) == exp_cagk * TPS
        # ChangeTriangle cooldown 1 & 2 (eax)
        assert emu_snippet(pe, mem, 0x02cd1f0c, 0x02cd1f12, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_tri1 * TPS
        assert emu_snippet(pe, mem, 0x02cd1fb2, 0x02cd1fb6, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_tri2 * TPS
        # ThinkUnitShoot cooldown (eax)
        assert emu_snippet(pe, mem, 0x0428e768, 0x0428e76b, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_shoot * TPS
        # FastCounter max ticks (eax)
        assert emu_snippet(pe, mem, 0x02cd8641, 0x02cd8647, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_fcmax * TPS

        # tps_mov sites (only assert exact instruction output when patched; vanilla calls 0x04062429)
        if exp_clr != 48:
            assert emu_snippet(pe, mem, 0x0429fe47, 0x0429fe4c, {}).reg_read(UC_X86_REG_EAX) == exp_clr
            assert emu_snippet(pe, mem, 0x02d70aca, 0x02d70acf, {}).reg_read(UC_X86_REG_EAX) == exp_lb
            assert emu_snippet(pe, mem, 0x02d7150f, 0x02d71516, {}).reg_read(UC_X86_REG_EAX) == exp_lb // 2
            assert emu_snippet(pe, mem, 0x02d73679, 0x02d73682, {}).reg_read(UC_X86_REG_EAX) == exp_pawin

    # 5) Layer 6 off-the-ball & tactical-shape Unicorn emulations (CSR_CHANCE_CD, TASR_REACT_CD, SLSR_UNIT_CD)
    from unicorn.x86_const import UC_X86_REG_EDX
    for mem, exp_csr, exp_tasr, exp_slsr_u in [
        (real, 24, 24, 24),
        (pro,  18, 15, 16),
    ]:
        assert emu_snippet(pe, mem, 0x02d6a8fb, 0x02d6a900, {}).reg_read(UC_X86_REG_EAX) == exp_csr
        assert emu_snippet(pe, mem, 0x0302347a, 0x0302347f, {}).reg_read(UC_X86_REG_EAX) == exp_tasr
        assert emu_snippet(pe, mem, 0x02d6f1ef, 0x02d6f1f4, {}).reg_read(UC_X86_REG_EAX) == exp_slsr_u
        # Verify exact div-by-3 tail ticks (24/3=8, 18/3=6, 15/3=5)
        u_csr = emu_snippet(pe, mem, 0x02d6a903, 0x02d6a90e, {UC_X86_REG_EAX: exp_csr}, max_ins=4)
        u_tas = emu_snippet(pe, mem, 0x03023482, 0x0302348d, {UC_X86_REG_EAX: exp_tasr}, max_ins=4)
        assert u_csr.reg_read(UC_X86_REG_EDX) == exp_csr // 3
        assert u_tas.reg_read(UC_X86_REG_EDX) == exp_tasr // 3

    # 6) Layer 7 on-ball pro intelligence Unicorn emulations
    for mem, exp_feint, exp_onepat in [
        (real, 24, 24),
        (pro,  12, 12),
    ]:
        # ThinkUnitFeint cooldown (eax) & branch polarity: elapsed=24 allows realistic, blocks vanilla(48)
        assert emu_snippet(pe, mem, 0x042b77f0, 0x042b77f5, {}).reg_read(UC_X86_REG_EAX) == exp_feint
        from unicorn.x86_const import UC_X86_REG_EDI
        assert emu_snippet(pe, mem, 0x042b77f0, 0x042b7865, {UC_X86_REG_EDI: exp_feint}, max_ins=3).reg_read(UC_X86_REG_EIP) == 0x042b77f9
        assert emu_snippet(pe, mem, 0x042b77f0, 0x042b7865, {UC_X86_REG_EDI: exp_feint - 1}, max_ins=3).reg_read(UC_X86_REG_EIP) == 0x042b7865

        # ThinkUnitOnePattern combo cooldown (mov eax, imm; mov ecx, [ebp+0x10]; add eax, eax; add eax, eax)
        assert emu_snippet(pe, mem, 0x042bac8e, 0x042bac93, {}).reg_read(UC_X86_REG_EAX) == exp_onepat
        assert emu_snippet(pe, mem, 0x042bac96, 0x042bac9a, {UC_X86_REG_EAX: exp_onepat}, max_ins=2).reg_read(UC_X86_REG_EAX) == exp_onepat * 4

        # Verify all 8 unlocked COM-level / card gates cleanly fall through as NOPs
        for ga, ln in [
            (0x042c6a82, 6),  # DRIB_MATCH_COM
            (0x042c6af0, 2),  # DRIB_MATCH_CARD0
            (0x042c4db7, 6),  # DRIB_BREAK_COM
            (0x042c9c5a, 6),  # DRIB_AIM_COM
            (0x042a9814, 6),  # SHOOT_E83_COM
            (0x042a98c8, 6),  # SHOOT_E67_COM
            (0x042a8489, 6),  # SHOOT_E83_CARD7
            (0x042a7bfd, 6),  # SHOOT_E72_CARD7
        ]:
            assert emu_snippet(pe, mem, ga, ga + ln, {}, max_ins=ln).reg_read(UC_X86_REG_EIP) == ga + ln

    # 7) Layer 8 passing/GK/dribble & Layer 9 SubConcept* combos Unicorn emulations
    for mem, exp_pfwd, exp_gkclr, exp_gksh, exp_ms, exp_cr, exp_il, exp_lp in [
        (real, 24, 72, 24, 3, 2, 4, 2),
        (pro,  16, 96, 12, 2, 1, 2, 1),
    ]:
        assert emu_snippet(pe, mem, 0x042b3ef8, 0x042b3f02, {}).reg_read(UC_X86_REG_EAX) == exp_pfwd * 6
        assert emu_snippet(pe, mem, 0x042a11e3, 0x042a11e8, {}).reg_read(UC_X86_REG_EAX) == exp_gkclr
        assert emu_snippet(pe, mem, 0x042a13e6, 0x042a13eb, {}).reg_read(UC_X86_REG_EAX) == exp_gksh
        assert emu_snippet(pe, mem, 0x042b5439, 0x042b543b, {}, max_ins=2).reg_read(UC_X86_REG_EIP) == 0x042b543b
        assert emu_snippet(pe, mem, 0x042c5eb3, 0x042c5eb5, {}, max_ins=2).reg_read(UC_X86_REG_EIP) == 0x042c5eb5
        assert emu_snippet(pe, mem, 0x02cf1d91, 0x02cf1d94, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EDX) == exp_ms * TPS
        assert emu_snippet(pe, mem, 0x02cf0de5, 0x02cf0de8, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_cr * TPS
        assert emu_snippet(pe, mem, 0x02cfd418, 0x02cfd41e, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_il * TPS
        assert emu_snippet(pe, mem, 0x02cdbad2, 0x02cdbad6, {UC_X86_REG_EAX: TPS}).reg_read(UC_X86_REG_EAX) == exp_lp * TPS
        assert emu_snippet(pe, mem, 0x02ce8a53, 0x02ce8a5d, {}).reg_read(UC_X86_REG_ECX) == exp_pfwd * 6
        assert emu_snippet(pe, mem, 0x02cea619, 0x02cea621, {}).reg_read(UC_X86_REG_EDX) == exp_pfwd * 3

    print("ok 4 - Unicorn CPU emulation: Layers 1-9 (incl. PassForward, GKClear, GKPassShort, EarlyCross, QuickTurn, SideRunMakeSpace, SideCrossRunning, SideInnerlap, LongPassFlick, DecoySide, SpaceRunToCenter)")


def main():
    if len(sys.argv) != 2:
        print("usage: test_match_ai.py /path/to/PES2017.exe", file=sys.stderr)
        sys.exit(2)
    pe = PEImage(sys.argv[1])
    test_presets_and_disasm(pe)
    test_guards_and_rollback(pe)
    test_coexistence(pe)
    test_emulation(pe)
    print("\nRESULT: all MatchAI v5 tests passed")


if __name__ == "__main__":
    main()
