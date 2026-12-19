"""Unicorn differential tests for MLTransfers v11 extension cave (transfers_v11.py).

Usage: python3 test_transfers_v11.py ../../../PES2017.exe
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))

import money_cave as mc
import transfers_v11 as v11
from emu import Game

USER_CLUB = 101
TOP5_ID = 17
OTHER_LEAGUE_ID = 99


def setup_mode(g, rankings, comps, day_num=0):
    """Build synthetic mode_data with competitions, club rankings, and day_num."""
    mode = g.alloc(size=0xd10000)
    holder = g.alloc(size=0x40)
    g.write(holder + 0x30, struct.pack('<I', mode))
    g.write(v11.MODE_OBJECT, struct.pack('<I', holder))
    g.write(v11.CURRENT_CLUB_AT, struct.pack('<I', USER_CLUB))
    g.write(mode + v11.DAY_NUM_OFF, struct.pack('<H', day_num))

    # rankings
    g.write(mode + v11.RANK_COUNT_OFF, struct.pack('<I', len(rankings)))
    for i, (cid, place, pts, lvl) in enumerate(rankings):
        off = mode + v11.RANK_TABLE_OFF + i * 0x10
        g.write(off, struct.pack('<IIHBBBH', cid, place, pts, 0, 0, 0, lvl))
        g.write(off + 0x0e, struct.pack('<B', lvl))

    # competitions
    g.write(mode + v11.COMP_COUNT_OFF, struct.pack('<I', len(comps)))
    for i, (comp_id, kind, teams) in enumerate(comps):
        off = mode + v11.COMP_TABLE_OFF + i * v11.COMP_STRIDE
        g.write(off + 0x00, struct.pack('<H', comp_id))
        g.write(off + 0x5c, struct.pack('<I', kind))
        for j, tid in enumerate(teams[:24]):
            g.write(off + v11.COMP_TEAMS_OFF + j * 4, struct.pack('<I', tid))
    return mode


def test_bounds_and_patch_sites():
    blob, entries = v11.build_code()
    assert v11.V11_CFG + v11.V11_CFG_SIZE == v11.V11_CACHE
    assert v11.V11_CACHE + v11.V11_CACHE_SIZE <= v11.V11_CODE
    assert v11.V11_CODE + len(blob) <= v11.V11_CODE_END

    # Verify original bytes at all 3 patch sites inside money_cave outputs
    c_bytes = mc.CEILING_BYTES
    i_bytes = mc.INCOMING_BYTES
    o1 = v11.LIMIT_HOOK_SITE - mc.CEILING_CODE
    o2 = v11.INCOMING_SAVE_SITE - mc.INCOMING_CODE
    o3 = v11.INCOMING_HOOK_SITE - mc.INCOMING_CODE
    assert c_bytes[o1:o1 + 5] == bytes.fromhex('a134427d04'), c_bytes[o1:o1 + 5].hex()
    assert i_bytes[o2:o2 + 8] == bytes.fromhex('8b028b155cf85102'), i_bytes[o2:o2 + 8].hex()
    assert i_bytes[o3:o3 + 5] == bytes.fromhex('a134427d04'), i_bytes[o3:o3 + 5].hex()
    print(f"ok 1: bounds ({len(blob)}/{v11.V11_CODE_END - v11.V11_CODE} B) & exact 3 patch sites verified")


def run_stub(g, stub_addr, init_regs):
    """Run a small wrapper that loads regs, calls hook, saves regs to out buffer."""
    from unicorn.x86_const import (
        UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
        UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_EDI,
        UC_X86_REG_EBP, UC_X86_REG_ESP,
    )
    uc = g.mu
    reg_map = {
        'eax': UC_X86_REG_EAX, 'ebx': UC_X86_REG_EBX, 'ecx': UC_X86_REG_ECX,
        'edx': UC_X86_REG_EDX, 'esi': UC_X86_REG_ESI, 'edi': UC_X86_REG_EDI,
        'ebp': UC_X86_REG_EBP, 'esp': UC_X86_REG_ESP,
    }
    stack = g.alloc(size=0x4000)
    uc.reg_write(UC_X86_REG_ESP, stack + 0x3800)
    # push return stop address
    stop = g.alloc(b'\x90')
    uc.mem_write(stack + 0x3800, struct.pack('<I', stop))
    for k, val in init_regs.items():
        uc.reg_write(reg_map[k], val & 0xffffffff)
    uc.emu_start(stub_addr, stop)
    return {k: uc.reg_read(r) for k, r in reg_map.items()}


def test_projects_and_limit_hook(exe):
    blob, entries = v11.build_code()
    g = Game(exe)
    g.write(v11.V11_CODE, blob)
    g.write(v11.V11_CACHE, b'\x00' * v11.V11_CACHE_SIZE)
    g.write(v11.STRETCH_AT, struct.pack('<I', 25))
    g.write(v11.V11_CFG, v11.cfg_image(
        flags=v11.DEFAULT_FLAGS, proj_count=3, proj_boost=20,
        proj_rank_max=10, winter_panic=25, winter_month=9,
        incoming_fit_max=20, top5=(17, 18, 19, 20, 50), outgrown_disc=15,
    ))

    # Build 12 ranked clubs: USER_CLUB at #1, club 900 in OTHER_LEAGUE at #2, rest in TOP5
    rankings = [
        (USER_CLUB, 1, 1000, 9),
        (900, 2, 950, 9),
        (201, 3, 900, 8),
        (202, 4, 880, 8),
        (203, 5, 860, 8),
        (204, 6, 840, 7),
        (205, 7, 820, 7),
        (206, 8, 800, 7),
        (207, 9, 780, 7),
        (208, 10, 760, 6),
        (209, 11, 740, 6),   # outside rank_max=10
    ]
    top5_teams = [USER_CLUB, 201, 202, 203, 204, 205, 206, 207, 208, 209]
    comps = [
        (TOP5_ID, 1, top5_teams),
        (OTHER_LEAGUE_ID, 1, [900]),
    ]
    setup_mode(g, rankings, comps, day_num=250)  # September (month 9)

    exp_seed, exp_projs = v11.compute_projects(
        USER_CLUB, rankings, set(top5_teams), count=3, rank_max=10
    )
    assert USER_CLUB not in exp_projs and 900 not in exp_projs and 209 not in exp_projs

    # Setup CEILING frame & caller frame
    frame = g.alloc(size=0x100)
    caller = g.alloc(size=0x100)
    player = g.alloc(size=0x100)
    ebp = frame + 0xc0
    caller_ebp = caller + 0x80
    g.write(ebp - 0x38, struct.pack('<I', caller_ebp))

    def call_limit(limit, need, buyer, month, channel, listed_flag):
        g.write(ebp - 0x04, struct.pack('<I', limit))
        g.write(ebp - 0x1c, struct.pack('<I', 1 if need else 0))
        g.write(ebp - 0x10, struct.pack('<I', 0))
        g.write(ebp - 0x18, struct.pack('<I', buyer))
        g.write(ebp - 0x30, struct.pack('<I', channel))
        g.write(caller_ebp - 0x22, struct.pack('<B', month))
        g.write(player + 0xb8, struct.pack('<I', 0x40000000 if listed_flag else 0))
        regs = run_stub(g, entries['limit_hook'], {'ebp': ebp, 'ebx': player})
        assert regs['eax'] == 25, regs['eax']   # replaced mov eax, [STRETCH_AT]
        return struct.unpack('<I', g.read(ebp - 0x04, 4))[0]

    # Case 1: non-project club, non-winter, no need, not listed -> unchanged
    got = call_limit(10_000_000, False, 209, 3, 2, False)
    assert got == 10_000_000, got

    # Verify cache matches Python compute_projects() bit-for-bit!
    got_seed = struct.unpack('<I', g.read(v11.C_SEED, 4))[0]
    got_cnt = struct.unpack('<I', g.read(v11.C_COUNT, 4))[0]
    got_clubs = [struct.unpack('<I', g.read(v11.C_CLUBS + i * 4, 4))[0] for i in range(got_cnt)]
    assert got_seed == exp_seed, (hex(got_seed), hex(exp_seed))
    assert got_clubs == exp_projs, (got_clubs, exp_projs)
    print(f"ok 2: v11_ensure_projects exact parity (seed=0x{got_seed:08x}, clubs={got_clubs})")

    proj_club = exp_projs[0]
    non_proj = [c for c in (201, 202, 203, 204, 205, 206, 207, 208) if c not in exp_projs][0]

    # Case 2: winter panic only (need=True, month=9, non-project) -> +25%
    got = call_limit(10_000_000, True, non_proj, 9, 2, False)
    exp = v11.apply_limit_v11(10_000_000, True, 9, False, False, winter_panic=25, proj_boost=20, outgrown_disc=15)
    assert got == exp == 12_500_000, (got, exp)

    # Case 3: project boost only (need=True, month=3, project) -> +20%
    got = call_limit(10_000_000, True, proj_club, 3, 2, False)
    exp = v11.apply_limit_v11(10_000_000, True, 3, True, False, winter_panic=25, proj_boost=20, outgrown_disc=15)
    assert got == exp == 12_000_000, (got, exp)

    # Case 4: winter + project stack (need=True, month=9, project) -> 10M * 1.25 * 1.20 = 15M
    got = call_limit(10_000_000, True, proj_club, 9, 2, False)
    assert got == 15_000_000, got

    # Case 5: outgrown/listed discount without need (channel=1) -> +15%
    got = call_limit(10_000_000, False, non_proj, 3, 1, False)
    assert got == 11_500_000, got
    got = call_limit(10_000_000, False, non_proj, 3, 2, True)
    assert got == 11_500_000, got

    # Case 6: vanilla_plus (flags=0) -> exact no-op even when everything matches
    g.write(v11.V11_CFG, v11.cfg_image(flags=0))
    got = call_limit(10_000_000, True, proj_club, 9, 1, True)
    assert got == 10_000_000, got
    print("ok 3: v11_limit_hook verified (winter, project, stack, outgrown/listed, vanilla no-op)")


def test_incoming_hooks(exe):
    blob, entries = v11.build_code()
    g = Game(exe)
    g.write(v11.V11_CODE, blob)
    g.write(v11.V11_CACHE, b'\x00' * v11.V11_CACHE_SIZE)
    g.write(v11.STRETCH_AT, struct.pack('<I', 25))
    # STRENGTH[0..1] linear mapping: xi = (pts * 100 + 70*65536) >> 16 = 70 + pts*100//65536
    # Actually simpler: pts = rating (e.g. 85), STRENGTH_A = 65536, STRENGTH_B = 0 -> xi = pts!
    g.write(v11.STRENGTH_A_AT, struct.pack('<I', 65536))
    g.write(v11.STRENGTH_B_AT, struct.pack('<I', 0))
    g.write(v11.RANGE_LOW_AT, bytes([60] * 10))
    g.write(v11.RANGE_TOP_AT, bytes([95] * 10))
    g.write(v11.V11_CFG, v11.cfg_image(
        flags=v11.DEFAULT_FLAGS, proj_count=2, proj_boost=20,
        proj_rank_max=10, winter_panic=20, winter_month=9,
        incoming_fit_max=20, top5=(17,), outgrown_disc=15,
    ))

    # User seller club (101) is strong (XI=88), weak buyer (301) is XI=70 (gap 18 -> excess 14 -> max 20% reject!)
    # Strong buyer (302) is XI=85 (gap 3 <= tol 4 -> always accept)
    rankings = [
        (USER_CLUB, 1, 88, 9),
        (301, 5, 70, 5),
        (302, 2, 85, 9),
    ]
    comps = [(17, 1, [USER_CLUB, 301, 302])]
    mode = setup_mode(g, rankings, comps, day_num=250)  # month 9 (winter)

    frame = g.alloc(size=0x100)
    ebp = frame + 0xc0
    in_ctx = g.alloc(size=0x40)
    player = g.alloc(size=0x80)
    g.write(in_ctx + 0x00, struct.pack('<I', player))
    g.write(in_ctx + 0x1c, struct.pack('<I', 2))  # contracted & unlisted
    g.write(ebp - 0x6c, struct.pack('<I', in_ctx))
    buyer_ptr = g.alloc(size=4)

    def run_incoming(buyer, esi_in, edi_in, age=24, pid=1, where=2):
        g.write(buyer_ptr, struct.pack('<I', buyer))
        g.write(in_ctx + 0x1c, struct.pack('<I', where))
        g.write(player + 0x1c, struct.pack('<I', age << 7))
        g.write(player + 0x2c, struct.pack('<H', pid))
        r1 = run_stub(g, entries['incoming_save'], {'eax': mode, 'edx': buyer_ptr})
        assert r1['eax'] == buyer and r1['edx'] == USER_CLUB
        r2 = run_stub(g, entries['incoming_hook'], {'ebp': ebp, 'esi': esi_in, 'edi': edi_in})
        assert r2['eax'] == 25
        return r2['esi']

    # Need=2 in winter by project club 301: 10M * 1.20 (winter) * 1.20 (project) = 14.4M
    got = run_incoming(301, 10_000_000, 2)
    assert got == 14_400_000, got

    # Non-need: strong buyer 302 (gap 3 <= tol 4) always accepted across 50 player IDs
    for pid in range(1, 51):
        assert run_incoming(302, 10_000_000, 1, age=24, pid=pid) == 10_000_000

    # Non-need: weak buyer 301 (gap 18, capped 20% reject at age 24 vs 10% at age 32)
    rej_young = sum(1 for pid in range(1, 201) if run_incoming(301, 10_000_000, 1, age=24, pid=pid) == 0)
    rej_old = sum(1 for pid in range(1, 201) if run_incoming(301, 10_000_000, 1, age=32, pid=pid) == 0)
    assert 20 <= rej_young <= 65, rej_young
    assert 8 <= rej_old <= 35 and rej_old < rej_young, (rej_old, rej_young)

    # Free / listed player (where != 2) never rejected by incoming fit
    for pid in range(1, 51):
        assert run_incoming(301, 10_000_000, 1, age=24, pid=pid, where=1) == 10_000_000

    # vanilla_plus (flags=0): exact no-op
    g.write(v11.V11_CFG, v11.cfg_image(flags=0))
    assert run_incoming(301, 10_000_000, 2) == 10_000_000
    assert all(run_incoming(301, 10_000_000, 1, age=24, pid=pid) == 10_000_000 for pid in range(1, 51))
    print(f"ok 4: v11_incoming_hook verified (winter+project=14.4M, fit rejects young={rej_young}/200, old={rej_old}/200, vanilla no-op)")


def test_lua_module(exe):
    """Execute real MLTransfers.lua v11 in lupa across all presets, guards & faults."""
    import re
    from lupa import LuaRuntime

    src_m = open(os.path.join(HERE, 'MLMoney.lua'), encoding='utf-8').read()
    src = open(os.path.join(HERE, 'MLTransfers.lua'), encoding='utf-8').read()
    # Explicitly confirm Wonderkid Protection is excluded from executable code
    code_only = '\n'.join(l for l in src.splitlines() if not l.lstrip().startswith('--'))
    for forbidden in ('YOUTH_PROTECT', 'WONDERKID', 'wonderkid'):
        assert forbidden not in code_only, forbidden

    blob, entries = v11.build_code()
    patch_map = {at: data for at, data in v11.patches(entries)}
    g = Game(exe)

    def run_lua(overrides=None):
        text = src
        for k, val in (overrides or {}).items():
            pat = rf'(local {re.escape(k)} = )([^\n]+)'
            text, n = re.subn(pat, rf'\g<1>{val}', text, count=1)
            assert n == 1, f'override failed for {k}'
        lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        mem = {}
        logs = []
        lua.globals().log = lambda s: logs.append(s.decode('utf-8', 'replace') if isinstance(s, bytes) else str(s))

        def mem_read(addr, size):
            addr, size = int(addr), int(size)
            out = bytearray()
            for i in range(size):
                a = addr + i
                if a in mem:
                    out.append(mem[a])
                else:
                    try:
                        out.append(g.read(a, 1)[0])
                    except Exception:
                        out.append(0)
            return bytes(out)

        def mem_write(addr, data):
            addr = int(addr)
            for i, b in enumerate(data):
                mem[addr + i] = b

        lua.globals().memory = lua.table_from({b'read': mem_read, b'write': mem_write})
        # Install real MLMoney.lua first so MLTransfers passes every integrity check
        lua.execute(src_m).init(lua.table())
        logs.clear()
        mod = lua.execute(text)
        mod.init(lua.table())
        return mem, logs

    # Verify all 5 named presets + custom
    expected = {
        'nextgen':        (0x0f, 5, 20, 15, 20, 9, 20, 15),
        'realistic':      (0x0f, 4, 15, 15, 15, 9, 25, 20),
        'dynamic_market': (0x0f, 8, 30, 20, 35, 9, 10, 25),
        'strict_loyalty': (0x06, 0,  0, 15, 10, 9, 35,  0),
        'vanilla_plus':   (0x00, 0,  0, 15,  0, 9,  0,  0),
    }
    for pname, exp in expected.items():
        mem, logs = run_lua({'PRESET': f'"{pname}"'})
        res = [l for l in logs if l.startswith('RESULT:')]
        assert res and res[-1].startswith(f'RESULT: installed (v11, preset={pname},'), (pname, logs)
        cfg_bytes = bytes(mem[v11.V11_CFG + i] for i in range(64))
        got = struct.unpack('<IIIIIII', cfg_bytes[:28]) + (struct.unpack('<I', cfg_bytes[0x30:0x34])[0],)
        assert got == exp, (pname, got, exp)
        code_bytes = bytes(mem[v11.V11_CODE + i] for i in range(len(blob)))
        assert code_bytes == blob, f'V11_CODE mismatch for {pname}'
        for at, pbytes in patch_map.items():
            got_p = bytes(mem[at + i] for i in range(len(pbytes)))
            assert got_p == pbytes, (pname, hex(at), got_p.hex(), pbytes.hex())

    # Custom preset
    mem, logs = run_lua({
        'PRESET': '"custom"',
        'SPORTING_PROJECTS': 'false',
        'WINTER_PANIC': 'true',
        'WINTER_PANIC_PCT': '33',
        'INCOMING_FIT': 'false',
        'OUTGROWN_DISC': 'true',
        'OUTGROWN_DISC_PCT': '22',
    })
    cfg_bytes = bytes(mem[v11.V11_CFG + i] for i in range(64))
    assert struct.unpack('<I', cfg_bytes[0:4])[0] == 0x0a
    assert struct.unpack('<I', cfg_bytes[0x10:0x14])[0] == 33
    assert struct.unpack('<I', cfg_bytes[0x30:0x34])[0] == 22

    # PERSONA = false still writes MOOD_CAVE so hooks never jump to zeros
    mem, logs = run_lua({'PERSONA': 'false'})
    assert any(l.startswith('RESULT: installed (v11,') for l in logs), logs
    assert bytes(mem[v11.V11_CODE + i] for i in range(len(blob))) == blob

    # Fault rejections
    for ov in (
        {'PRESET': '"bogus"'},
        {'WINTER_PANIC_PCT': '101'},
        {'INCOMING_FIT_MAX': '51'},
        {'OUTGROWN_DISC_PCT': '-1'},
        {'TOP_FIVE_LEAGUES': '{ 1, 2, 3, 4, 5, 6, 7, 8, 9 }'},
    ):
        _, logs = run_lua(ov)
        assert any(l.startswith('RESULT: nothing written. Settings:') for l in logs), (ov, logs)

    print("ok 5: MLTransfers.lua v11 verified in lupa (all 6 presets, PERSONA=false guard, 5 fault rejections, 0 wonderkid code)")


if __name__ == '__main__':
    exe = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', '..', 'PES2017.exe')
    test_bounds_and_patch_sites()
    test_projects_and_limit_hook(exe)
    test_incoming_hooks(exe)
    test_lua_module(exe)
    print("all ok")
