"""Tests for MLClubRep.lua v2 and clubrep_cave.py.

    python3 test_clubrep.py <PES2017.exe>

Verifies:
  1. clubrep_cave.assemble() matches ENTRY_HEX / FORM_HEX / WEIGHT_HEX / addresses in MLClubRep.lua.
  2. MLClubRep.lua installs cleanly, handles duplicate load, WRITE=false, all 5 presets,
     invalid settings, dirty cave slots (all 4), cave-write rollback, and site-write rollback.
  3. Coexists with all 15 other modules (16 total, zero overlapping writes, every byte intact).
  4. Real x86-32 Unicorn emulation matches clubrep_cave.ref_rep() bit for bit across all
     edge cases (vanilla==0, enable==0, null mode, unranked != row 0, GD_CAP==0, HARD_MAX,
     zero-form fast path, slot 8999, away bonus positive-only, KO R16/QF/SF/Final,
     anniversary-exact date decay, decay=0 flat v1, shift clamp 16) plus 600 randomized cases,
     preserving callee-saved registers and stack balance.
"""
from pathlib import Path
import random
import re
import struct
import sys

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
    UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP, UC_X86_REG_ESP,
    UC_X86_REG_EIP,
)

import clubrep_cave as cc
import test_money as tm

HERE = Path(__file__).resolve().parent
LUA_PATH = HERE / "MLClubRep.lua"

ALL_OTHERS = (
    "MLCheck", "MLMoney", "MLYear", "MLTransfers", "MLSimMatch",
    "MLTeamSpirit", "MLSimToDate", "MLGrowth", "MatchRatings",
    "MLRanking", "MLNews", "SeasonAwards", "NoFoulReplay",
    "MLYouth", "MLContracts",
)


def extract_hex(src, name):
    m = re.search(rf'local {name}\s*=\s*\n((?:\s*"[0-9a-f]+"\s*(?:\.\.\s*)?\n?)+)', src)
    assert m, f"{name} not found in MLClubRep.lua"
    return "".join(re.findall(r'"([0-9a-f]+)"', m.group(1)))


def check_lua_constants(src):
    entry, form, weight = cc.assemble()
    assert extract_hex(src, "ENTRY_HEX") == entry.hex(), "ENTRY_HEX mismatch"
    assert extract_hex(src, "FORM_HEX") == form.hex(), "FORM_HEX mismatch"
    assert extract_hex(src, "WEIGHT_HEX") == weight.hex(), "WEIGHT_HEX mismatch"
    for sym, expected in (
        ("CAVE", cc.CAVE),
        ("CFG_SIZE", cc.CFG_SIZE),
        ("ENTRY_ADDR", cc.ENTRY_ADDR),
        ("FORM_ADDR", cc.FORM_ADDR),
        ("WEIGHT_ADDR", cc.WEIGHT_ADDR),
        ("SITE", cc.SITE),
        ("HARD_MAX", cc.HARD_MAX),
    ):
        m = re.search(rf"local {sym}\s*=\s*(0x[0-9a-fA-F]+)", src)
        assert m and int(m.group(1), 16) == expected, f"{sym} mismatch"
    m = re.search(r'local SITE_BYTES\s*=\s*"([0-9a-f]+)"', src)
    assert m and m.group(1) == cc.SITE_BYTES.hex(), "SITE_BYTES mismatch"
    assert cc.CAVE + cc.CFG_SIZE == cc.ENTRY_ADDR
    assert cc.ENTRY_ADDR + len(entry) <= cc.ENTRY_END
    assert cc.FORM_ADDR + len(form) <= cc.FORM_END
    assert cc.WEIGHT_ADDR + len(weight) <= cc.WEIGHT_END
    print(f"ok 1: lua matches clubrep_cave.py v2 (cfg={cc.CFG_SIZE}B, entry={len(entry)}B, form={len(form)}B, weight={len(weight)}B)")


def check_install_and_safety(exe, src):
    pristine = tm.Game(exe)
    game = tm.Game(exe)
    entry, form, weight = cc.assemble()

    lines, _, _ = tm.run(game, src)
    res = tm.results(lines)
    assert len(res) == 1 and res[0].startswith("RESULT: installed. MLClubRep v2 [nextgen]"), res
    assert game.read(cc.SITE, 5) == cc.patch_bytes()
    assert game.read(cc.CAVE, cc.CFG_SIZE) == cc.pack_config()
    assert game.read(cc.ENTRY_ADDR, len(entry)) == entry
    assert game.read(cc.FORM_ADDR, len(form)) == form
    assert game.read(cc.WEIGHT_ADDR, len(weight)) == weight

    lines2, _, writes2 = tm.run(game, src)
    assert not writes2 and "listed twice" in tm.results(lines2)[0], lines2

    slots = (
        (cc.CAVE, cc.CFG_SIZE),
        (cc.ENTRY_ADDR, len(entry)),
        (cc.FORM_ADDR, len(form)),
        (cc.WEIGHT_ADDR, len(weight)),
    )

    def reset():
        tm.poke(game, cc.SITE, pristine.read(cc.SITE, 5))
        for a, n in slots:
            tm.poke(game, a, pristine.read(a, n))

    # WRITE = false
    reset()
    dl, _, dw = tm.run(game, src.replace("local WRITE = true", "local WRITE = false", 1))
    assert not dw and "WRITE = false" in tm.results(dl)[0], dl

    # All 5 presets
    for preset in ("nextgen", "dynamic", "balanced", "vanilla_plus", "vanilla"):
        reset()
        pl, _, _ = tm.run(game, src.replace('local PRESET = "nextgen"', f'local PRESET = "{preset}"', 1))
        assert tm.results(pl)[0].startswith(f"RESULT: installed. MLClubRep v2 [{preset}]"), (preset, pl)

    # Invalid settings refused
    for bad_edits in (
        [('local PRESET = "nextgen"', 'local PRESET = "bogus"')],
        [('local PRESET = "nextgen"', 'local PRESET = "custom"'), ('local FULL_YEARS   = 2', 'local FULL_YEARS   = 99')],
        [('local PRESET = "nextgen"', 'local PRESET = "custom"'), ('local AWAY_BONUS   = 15', 'local AWAY_BONUS   = 150')],
        [('local PRESET = "nextgen"', 'local PRESET = "custom"'), ('local KO_FINAL     = 200', 'local KO_FINAL     = 10')],
        [('local PRESET = "nextgen"', 'local PRESET = "custom"'), ('local MIN_REP      = 10000', 'local MIN_REP      = 600000')],
    ):
        reset()
        bsrc = src
        for old, new in bad_edits:
            assert old in bsrc, old
            bsrc = bsrc.replace(old, new, 1)
        bl, _, bw = tm.run(game, bsrc)
        assert not bw and "Settings:" in tm.results(bl)[0], (bad_edits, bl)

    # Dirty cave slot refused
    for addr, _ in slots:
        reset()
        tm.poke(game, addr, b"\x01")
        cl, _, cw = tm.run(game, src)
        assert not cw and "NOT EMPTY" in "\n".join(cl), (hex(addr), cl)

    # Cave write failure rolls back all 4 slots, leaves site untouched
    for fail_addr, _ in slots:
        reset()
        fl, _, _ = tm.run(game, src, sticky=lambda a, fa=fail_addr: a != fa)
        assert "could not be written" in tm.results(fl)[0], (hex(fail_addr), fl)
        assert game.read(cc.SITE, 5) == cc.SITE_BYTES
        for a, n in slots:
            assert game.read(a, n) == b"\x00" * n

    # Site write failure restores site and zeroes all 4 slots
    reset()
    sl, _, _ = tm.run(game, src, sticky=lambda a: a != cc.SITE)
    assert "restored" in tm.results(sl)[0], sl
    assert game.read(cc.SITE, 5) == cc.SITE_BYTES
    for a, n in slots:
        assert game.read(a, n) == b"\x00" * n

    # Altered site bytes refused
    reset()
    tm.poke(game, cc.SITE, b"\x90" * 5)
    al, _, aw = tm.run(game, src)
    assert not aw and "nothing written" in tm.results(al)[0], al

    print("ok 2: install, duplicate-load, dry-run, 5 presets, settings, dirty-cave, and 4-slot rollbacks passed")


def check_coexistence(exe, src):
    game = tm.Game(exe)
    snapshots = []
    for name in (*ALL_OTHERS, "MLClubRep"):
        s = src if name == "MLClubRep" else (HERE / f"{name}.lua").read_text(encoding="utf-8")
        lines, _, writes = tm.run(game, s)
        res = tm.results(lines)
        expected = "RESULT: 6 of 6 as expected." if name == "MLCheck" else "RESULT: installed"
        assert len(res) == 1 and res[0].startswith(expected), (name, res)
        for addr, cnt in writes:
            for owner, start, data in snapshots:
                if owner != name:
                    assert addr + cnt <= start or start + len(data) <= addr, (
                        f"overlap {name}@{addr:#x}+{cnt} vs {owner}@{start:#x}+{len(data)}"
                    )
            snapshots.append((name, addr, game.read(addr, cnt)))
    for name, addr, data in snapshots:
        assert game.read(addr, len(data)) == data, (name, hex(addr))
    print(f"ok 3: all {len(ALL_OTHERS) + 1} modules coexist with zero overlap and every byte intact")


# ------------------------------------------------------------ unicorn emu ---
def make_emu():
    entry, form, weight = cc.assemble()
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x03fc7000, 0x2000)
    mu.mem_map(0x03fc9000, 0x2000)
    mu.mem_map(0x047d3000, 0x1000)
    mu.mem_write(cc.ENTRY_ADDR, entry)
    mu.mem_write(cc.FORM_ADDR, form)
    mu.mem_write(cc.WEIGHT_ADDR, weight)

    for fn in (cc.RESUME, cc.FCN_RANK_REC, cc.FCN_TODAY):
        pg = fn & ~0xfff
        try:
            mu.mem_map(pg, 0x1000)
        except Exception:
            pass
        mu.mem_write(fn, b"\xc3")

    mu.mem_map(0x02650000, 0x1000)
    MODE_DATA = 0x10000000
    mu.mem_map(MODE_DATA, 0x00d00000)

    STACK_BASE, STACK_SIZE = 0x00200000, 0x10000
    mu.mem_map(STACK_BASE, STACK_SIZE)
    STOP = 0x09000000
    mu.mem_map(STOP, 0x1000)
    mu.mem_write(STOP, b"\xf4")
    return mu, MODE_DATA, STACK_BASE + STACK_SIZE - 0x100, STOP


def run_case(emu, cfg_overrides, club_id, vanilla_rep, rank_rows, match_records,
             today=(2027, 6, 28), null_mode_obj=False, null_mode=False):
    mu, MODE_DATA, esp0, STOP = emu
    mu.mem_write(cc.CAVE, cc.pack_config(**cfg_overrides))

    if null_mode_obj:
        mu.mem_write(cc.MODE_OBJ, struct.pack("<I", 0))
    else:
        MODE_OBJ_PTR = 0x02650800
        mu.mem_write(cc.MODE_OBJ, struct.pack("<I", MODE_OBJ_PTR))
        mu.mem_write(MODE_OBJ_PTR + cc.OFF_MODE_DATA, struct.pack("<I", 0 if null_mode else MODE_DATA))

    rt = MODE_DATA + cc.OFF_RANK_TABLE
    mu.mem_write(rt, b"\x00" * (16 * 16))
    for i, (cid, place) in enumerate(rank_rows):
        mu.mem_write(rt + i * 16, struct.pack("<II", cid, place))

    touched = []
    for idx, played, home_id, away_id, hg, ag, rnd, mdate in match_records:
        addr = MODE_DATA + cc.OFF_MATCHES + idx * cc.MATCH_STRIDE
        flags = (cc.FLAGS_PLAYED if played else 0) | (rnd & 0xfff)
        mu.mem_write(addr + 0x06, struct.pack("<H", flags))
        mu.mem_write(addr + 0x08, struct.pack("<HBB", mdate[0], mdate[1], mdate[2]))
        mu.mem_write(addr + 0x0c, struct.pack("<II", home_id, away_id))
        mu.mem_write(addr + 0x14, struct.pack("<B", hg))
        mu.mem_write(addr + 0x17, struct.pack("<B", ag))
        touched.append(addr)

    today_calls = [0]

    def hook(uc, addr, size, ud):
        if addr == cc.RESUME:
            ebp = uc.reg_read(UC_X86_REG_EBP)
            orig_ret = struct.unpack("<I", uc.mem_read(ebp + 4, 4))[0]
            orig_ebp = struct.unpack("<I", uc.mem_read(ebp, 4))[0]
            uc.reg_write(UC_X86_REG_EAX, vanilla_rep & 0xffffffff)
            uc.reg_write(UC_X86_REG_EBP, orig_ebp)
            uc.reg_write(UC_X86_REG_ESP, ebp + 8)
            uc.reg_write(UC_X86_REG_EIP, orig_ret)
        elif addr == cc.FCN_RANK_REC:
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            ptr = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            want = struct.unpack("<I", uc.mem_read(ptr, 4))[0]
            tbl = uc.reg_read(UC_X86_REG_ECX)
            found = tbl
            for i in range(len(rank_rows)):
                rcid = struct.unpack("<I", uc.mem_read(tbl + i * 16, 4))[0]
                if rcid == want:
                    found = tbl + i * 16
                    break
            uc.reg_write(UC_X86_REG_EAX, found)
            uc.reg_write(UC_X86_REG_ESP, esp + 8)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_TODAY:
            today_calls[0] += 1
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            ptr = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            uc.mem_write(ptr, struct.pack("<HBB", today[0], today[1], today[2]))
            uc.reg_write(UC_X86_REG_EAX, ptr)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)

    hh = mu.hook_add(UC_HOOK_CODE, hook, begin=cc.FCN_RANK_REC, end=cc.FCN_RANK_REC)
    hr = mu.hook_add(UC_HOOK_CODE, hook, begin=cc.RESUME, end=cc.RESUME)
    ht = mu.hook_add(UC_HOOK_CODE, hook, begin=cc.FCN_TODAY, end=cc.FCN_TODAY)

    sentinels = (0x11223344, 0x22334455, 0x33445566, 0x44556677)
    mu.reg_write(UC_X86_REG_EBX, sentinels[0])
    mu.reg_write(UC_X86_REG_ESI, sentinels[1])
    mu.reg_write(UC_X86_REG_EDI, sentinels[2])
    mu.reg_write(UC_X86_REG_EBP, sentinels[3])
    mu.mem_write(esp0, struct.pack("<II", STOP, club_id))
    mu.reg_write(UC_X86_REG_ESP, esp0)

    mu.emu_start(cc.ENTRY_ADDR, STOP)

    mu.hook_del(hh)
    mu.hook_del(hr)
    mu.hook_del(ht)

    eax = mu.reg_read(UC_X86_REG_EAX)
    assert mu.reg_read(UC_X86_REG_ESP) == esp0 + 4, "stack imbalance"
    assert (
        mu.reg_read(UC_X86_REG_EBX),
        mu.reg_read(UC_X86_REG_ESI),
        mu.reg_read(UC_X86_REG_EDI),
        mu.reg_read(UC_X86_REG_EBP),
    ) == sentinels, "callee-saved register clobbered"

    for addr in touched:
        mu.mem_write(addr + 0x06, b"\x00" * 6)
        mu.mem_write(addr + 0x0c, b"\x00" * 8)
        mu.mem_write(addr + 0x14, b"\x00")
        mu.mem_write(addr + 0x17, b"\x00")
    return eax, today_calls[0]


def check_emulation():
    emu = make_emu()

    # Basic guards
    assert run_case(emu, {}, 101, 0, [(101, 1)], [])[0] == 0
    assert run_case(emu, {"enable": 0}, 101, 123456, [(101, 1)], [(0, True, 101, 202, 5, 0, 0, (2027, 1, 1))])[0] == 123456
    assert run_case(emu, {}, 101, 88888, [(101, 1)], [], null_mode_obj=True)[0] == 88888
    assert run_case(emu, {}, 101, 88888, [(101, 1)], [], null_mode=True)[0] == 88888
    assert run_case(emu, {}, 999, 50000, [(101, 1)], [])[0] == 50000

    # FULL_YEARS == 0 must NOT call fcn_038ae451
    _, tcalls0 = run_case(emu, {"full_years": 0}, 101, 60000, [(101, 100)], [])
    assert tcalls0 == 0, tcalls0
    # FULL_YEARS > 0 calls fcn_038ae451 once
    _, tcalls2 = run_case(emu, {"full_years": 2}, 101, 60000, [(101, 100)], [])
    assert tcalls2 == 1, tcalls2

    # Away bonus applies only to positive results; KO Final doubles result
    # Away 2-0 win in Final (0x35): base = 1200 + 2*150 = 1500; away+15% = 1725; Final x2 = 3450
    got_awko, _ = run_case(emu, {}, 101, 100000, [(101, 300)], [(0, True, 202, 101, 0, 2, 0x35, (2027, 5, 29))])
    assert got_awko == 100000 + 3450, got_awko
    # Away 0-2 loss in league: base = -600 - 300 = -900 (no away bonus!)
    got_al, _ = run_case(emu, {}, 101, 100000, [(101, 300)], [(0, True, 202, 101, 2, 0, 0, (2027, 5, 29))])
    assert got_al == 100000 - 900, got_al

    # Anniversary-exact time decay (today = 2027-06-28, full_years = 2):
    #   2025-06-29 -> 1 completed year -> shift 0 (full)
    #   2025-06-28 -> 2 completed years -> shift 1 (half)
    #   2023-06-28 -> 4 completed years -> shift 3 (1/8)
    #   1990-01-01 -> 37 completed years -> shift clamped to 16
    got_dec1, _ = run_case(emu, {"away_bonus": 0}, 101, 100000, [(101, 300)], [(0, True, 101, 202, 1, 0, 0, (2025, 6, 29))])
    got_dec2, _ = run_case(emu, {"away_bonus": 0}, 101, 100000, [(101, 300)], [(0, True, 101, 202, 1, 0, 0, (2025, 6, 28))])
    got_dec3, _ = run_case(emu, {"away_bonus": 0}, 101, 100000, [(101, 300)], [(0, True, 101, 202, 1, 0, 0, (2023, 6, 28))])
    got_dec4, _ = run_case(emu, {"away_bonus": 0}, 101, 100000, [(101, 300)], [(0, True, 101, 202, 1, 0, 0, (1990, 1, 1))])
    assert got_dec1 == 100000 + 1350, got_dec1
    assert got_dec2 == 100000 + (1350 >> 1), got_dec2
    assert got_dec3 == 100000 + (1350 >> 3), got_dec3
    assert got_dec4 == 100000 + (1350 >> 16), got_dec4

    # HARD_MAX cap + GD_CAP==0 preserving W/D/L
    got_cap, _ = run_case(emu, {"max_rep": 0xffffffff, "rep_pct": 400}, 101, 10000000, [(101, 1)], [])
    assert got_cap == cc.HARD_MAX, hex(got_cap)
    gd0_cfg = {"gd_cap": 0, "gd_bonus": 500, "win_bonus": 1000, "draw_bonus": 200, "loss_penalty": -700,
               "form_cap": 0, "full_years": 0, "away_bonus": 0, "ko_r16": 100, "ko_qf": 100, "ko_sf": 100, "ko_final": 100}
    gd0_m = [(0, True, 101, 202, 4, 0, 0, (2027, 1, 1)), (1, True, 203, 101, 3, 0, 0, (2027, 1, 1)), (2, True, 101, 204, 1, 1, 0, (2027, 1, 1))]
    assert run_case(emu, gd0_cfg, 101, 100000, [(101, 300)], gd0_m)[0] == 100000 + 1000 - 700 + 200

    # Zero-form fast path & last slot 8999
    assert run_case(emu, {"win_bonus": 0, "draw_bonus": 0, "loss_penalty": 0, "gd_bonus": 0}, 101, 80000, [(101, 10)], [(0, True, 101, 202, 5, 0, 0x35, (2027, 1, 1))])[0] == 80000 + 290 * 250
    m8999 = [(0, False, 101, 202, 9, 0, 0x35, (2027, 1, 1)), (8999, True, 202, 101, 1, 3, 0x33, (2026, 4, 15))]
    assert run_case(emu, {}, 101, 60000, [(101, 100)], m8999)[0] == cc.ref_rep(60000, 100, [(3, 1, True, 0x33, (2026, 4, 15))])

    # 600 randomized cases across all v2 knobs
    rng = random.Random(201706)
    for i in range(600):
        cfg = {
            "enable": 1 if rng.random() > 0.08 else 0,
            "base_pct": rng.randint(0, 250),
            "rank_cap": rng.randint(0, 500),
            "rank_mult": rng.randint(0, 1000),
            "win_bonus": rng.randint(-5000, 5000),
            "draw_bonus": rng.randint(-2000, 2000),
            "loss_penalty": rng.randint(-5000, 2000),
            "gd_bonus": rng.randint(-1000, 1000),
            "gd_cap": rng.randint(0, 8),
            "form_cap": 0 if rng.random() < 0.2 else rng.randint(1000, 100000),
            "rep_pct": rng.randint(10, 250),
            "min_rep": rng.randint(0, 50000),
            "max_rep": rng.randint(50000, 1000000),
            "full_years": rng.randint(0, 5),
            "away_bonus": rng.randint(0, 50),
            "ko_r16": rng.randint(80, 200),
            "ko_qf": rng.randint(80, 220),
            "ko_sf": rng.randint(80, 250),
            "ko_final": rng.randint(80, 300),
        }
        today = (rng.randint(2025, 2035), rng.randint(1, 12), rng.randint(1, 28))
        cid = rng.randint(1, 500)
        vanilla = rng.randint(0, 300000)
        ranked = rng.random() > 0.2
        place = rng.randint(1, 499) if ranked else None
        rank_rows = [(cid + 1000, 1)] + ([(cid, place)] if ranked else [])

        n = rng.randint(0, 12)
        idxs = rng.sample(range(cc.MATCH_COUNT), n)
        records, mine = [], []
        for idx in idxs:
            played = rng.random() > 0.2
            role = rng.choice(("home", "away", "other"))
            hg, ag = rng.randint(0, 7), rng.randint(0, 7)
            rnd = rng.choice((0, 0x10, 0x32, 0x33, 0x34, 0x35, 0x36))
            mdate = (0, 0, 0) if rng.random() < 0.15 else (rng.randint(2016, 2035), rng.randint(1, 12), rng.randint(1, 28))
            if role == "home":
                h, a = cid, cid + 2000
                if played:
                    mine.append((hg, ag, False, rnd, mdate))
            elif role == "away":
                h, a = cid + 2000, cid
                if played:
                    mine.append((ag, hg, True, rnd, mdate))
            else:
                h, a = cid + 2000, cid + 3000
            records.append((idx, played, h, a, hg, ag, rnd, mdate))

        got, _ = run_case(emu, cfg, cid, vanilla, rank_rows, records, today=today)
        exp = cc.ref_rep(vanilla, place, mine, today=today, **cfg)
        assert got == exp, f"case {i}: got={got} exp={exp} cfg={cfg} today={today} place={place} mine={mine}"

    print("ok 4: Unicorn emulation matches ref_rep v2 across all edge cases + 600 randomized cases")


def main(exe):
    src = LUA_PATH.read_text(encoding="utf-8")
    check_lua_constants(src)
    check_install_and_safety(exe, src)
    check_coexistence(exe, src)
    check_emulation()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 test_clubrep.py <PES2017.exe>")
    main(sys.argv[1])
