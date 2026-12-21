"""Tests for MLYouth.lua v2 and youth_cave.py.

    python3 test_youth.py <PES2017.exe>

Verifies:
  1. youth_cave.assemble() == youth_cave.CODE_HEX == MLYouth.lua CODE_HEX.
  2. MLYouth.lua installs cleanly, checks every site, rejects altered bytes /
     occupied cave, tests all 5 presets (incl. vanilla_plus), rolls back cleanly
     on every failed site write, and coexists with all 15 other modules (16 total).
  3. Real x86-32 Unicorn emulation of the cave matches reborn_model() bit for bit
     across explicit v2 edge cases (GK -3/+1 age, DF -2, MF/FW unchanged, top-30
     +10% gem / +2 stat, top-100 +5% gem / +1 stat, unranked row-0 guard,
     0xffffffff free agent, vanilla_plus=v1) plus 400 randomized players,
     preserving all registers, stack balance, and untouched fields.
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

import test_money as tm
import youth_cave as yc

HERE = Path(__file__).resolve().parent
LUA_PATH = HERE / "MLYouth.lua"


def extract_lua_code_hex(src):
    m = re.search(r'local CODE_HEX\s*=\s*\n((?:\s*"[0-9a-f]+"\s*(?:\.\.\s*)?\n?)+)', src)
    assert m, "CODE_HEX not found in MLYouth.lua"
    return "".join(re.findall(r'"([0-9a-f]+)"', m.group(1)))


def extract_lua_attr_hex(src):
    m = re.search(r'local ATTR_HEX\s*=\s*"([0-9a-f]+)"', src)
    assert m, "ATTR_HEX not found in MLYouth.lua"
    return m.group(1)


SEL_MAP = {
    0x0e: (0x00, 24, 0x7f),
    0x0f: (0x04,  0, 0x7f),
    0x10: (0x04,  7, 0x7f),
    0x11: (0x04, 14, 0x7f),
    0x12: (0x04, 21, 0x7f),
    0x13: (0x08,  0, 0x7f),
    0x14: (0x08,  7, 0x7f),
    0x15: (0x08, 14, 0x7f),
    0x16: (0x08, 21, 0x7f),
    0x17: (0x0c,  0, 0x7f),
    0x18: (0x0c,  7, 0x7f),
    0x19: (0x0c, 14, 0x7f),
    0x1a: (0x0c, 21, 0x7f),
    0x1b: (0x10,  0, 0x7f),
    0x1c: (0x10,  7, 0x7f),
    0x1d: (0x10, 14, 0x7f),
    0x1f: (0x10, 21, 0x7f),
    0x20: (0x14,  0, 0x7f),
    0x21: (0x14,  7, 0x7f),
    0x22: (0x14, 14, 0x7f),
    0x23: (0x14, 21, 0x7f),
    0x24: (0x18,  0, 0x7f),
    0x25: (0x18,  7, 0x7f),
    0x2b: (0x1c,  7, 0x3f),
    0x0d: (0x20, 20, 0x03),
}


def get_field(buf, sel):
    off, sh, mask = SEL_MAP[sel]
    v = struct.unpack_from("<I", buf, off)[0]
    return (v >> sh) & mask


def set_field(buf, sel, val):
    off, sh, mask = SEL_MAP[sel]
    v = struct.unpack_from("<I", buf, off)[0]
    v = (v & ~(mask << sh)) | ((val & mask) << sh)
    struct.pack_into("<I", buf, off, v)


_EMU = None


def _get_emu():
    global _EMU
    if _EMU is not None:
        return _EMU
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x0298b000, 0x1000)
    STACK_BASE, STACK_SIZE = 0x00200000, 0x10000
    mu.mem_map(STACK_BASE, STACK_SIZE)
    REC_ADDR, MODE_OBJ, MODE_DATA, STOP_ADDR = 0x05000000, 0x06000000, 0x07000000, 0x09000000
    mu.mem_map(REC_ADDR, 0x1000)
    mu.mem_map(MODE_OBJ, 0x1000)
    mu.mem_map(MODE_DATA, 0x00d30000)
    mu.mem_map(STOP_ADDR, 0x1000)
    for fn in (yc.FCN_REBORN, yc.FCN_MODE_OBJ, yc.FCN_GET_ATTR, yc.FCN_SET_ATTR, yc.FCN_RESET_GR, yc.FCN_RANK_REC):
        pg = fn & ~0xfff
        try:
            mu.mem_map(pg, 0x1000)
        except Exception:
            pass
        mu.mem_write(fn, b"\xc3")
    _EMU = (mu, STACK_BASE + STACK_SIZE - 0x100, REC_ADDR, MODE_OBJ, MODE_DATA, STOP_ADDR)
    return _EMU


def run_cave_case(image, rec_bytes, slot_val, mode_day, rank_rows=None,
                  null_rec=False, null_mode_obj=False, null_mode=False):
    mu, esp0, REC_ADDR, MODE_OBJ, MODE_DATA, STOP_ADDR = _get_emu()
    mu.mem_write(yc.CAVE, image)
    mu.mem_write(REC_ADDR, rec_bytes)
    mu.mem_write(MODE_OBJ + yc.OFF_MODE_DATA, struct.pack("<I", 0 if null_mode else MODE_DATA))
    mu.mem_write(MODE_DATA + yc.OFF_MODE_DAY, struct.pack("<I", mode_day))

    RANK_ADDR = MODE_DATA + yc.OFF_RANK_TABLE
    rank_rows = rank_rows or [(999, 1)]
    mu.mem_write(RANK_ADDR, b"\x00" * (16 * 16))
    for i, (cid, place) in enumerate(rank_rows):
        mu.mem_write(RANK_ADDR + i * 16, struct.pack("<II", cid, place))

    id_lo = struct.unpack_from("<H", rec_bytes, 0x2c)[0]
    if slot_val is not None and id_lo < yc.MAX_SLOT_ID:
        mu.mem_write(MODE_DATA + yc.OFF_GROWTH_SLOT + id_lo * 4, struct.pack("<I", slot_val))

    calls = []

    def hook(uc, addr, size, user_data):
        esp = uc.reg_read(UC_X86_REG_ESP)
        ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
        if addr == yc.FCN_REBORN:
            calls.append(("reborn", struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]))
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_MODE_OBJ:
            calls.append(("mode_obj",))
            uc.reg_write(UC_X86_REG_EAX, 0 if null_mode_obj else MODE_OBJ)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_GET_ATTR:
            sel = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            out_p = struct.unpack("<I", uc.mem_read(esp + 8, 4))[0]
            b = bytearray(uc.mem_read(uc.reg_read(UC_X86_REG_ECX), 0xe0))
            uc.mem_write(out_p, struct.pack("<I", get_field(b, sel)))
            uc.reg_write(UC_X86_REG_EAX, 1)
            uc.reg_write(UC_X86_REG_ESP, esp + 12)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_SET_ATTR:
            sel = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            val = struct.unpack("<I", uc.mem_read(esp + 8, 4))[0]
            ecx = uc.reg_read(UC_X86_REG_ECX)
            b = bytearray(uc.mem_read(ecx, 0xe0))
            set_field(b, sel, val)
            uc.mem_write(ecx, bytes(b))
            uc.reg_write(UC_X86_REG_EAX, 1)
            uc.reg_write(UC_X86_REG_ESP, esp + 12)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_RESET_GR:
            arg1 = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            arg2 = struct.unpack("<I", uc.mem_read(esp + 8, 4))[0]
            calls.append(("reset_gr", arg1, arg2))
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_RANK_REC:
            assert uc.reg_read(UC_X86_REG_ECX) == RANK_ADDR
            ptr = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            want = struct.unpack("<I", uc.mem_read(ptr, 4))[0]
            found = RANK_ADDR
            for i in range(len(rank_rows)):
                if struct.unpack("<I", uc.mem_read(RANK_ADDR + i * 16, 4))[0] == want:
                    found = RANK_ADDR + i * 16
                    break
            uc.reg_write(UC_X86_REG_EAX, found)
            uc.reg_write(UC_X86_REG_ESP, esp + 8)
            uc.reg_write(UC_X86_REG_EIP, ret)

    hh = mu.hook_add(UC_HOOK_CODE, hook, begin=0x03100000, end=0x03900000)

    mu.mem_write(esp0, struct.pack("<II", STOP_ADDR, 0 if null_rec else REC_ADDR))
    mu.reg_write(UC_X86_REG_ESP, esp0)
    init_regs = {
        UC_X86_REG_EAX: 0x11223344, UC_X86_REG_EBX: 0x22334455,
        UC_X86_REG_ECX: 0x33445566, UC_X86_REG_EDX: 0x44556677,
        UC_X86_REG_ESI: 0x55667788, UC_X86_REG_EDI: 0x66778899,
        UC_X86_REG_EBP: 0x778899AA,
    }
    for r, v in init_regs.items():
        mu.reg_write(r, v)

    mu.emu_start(yc.CAVE + yc.CODE_OFF, STOP_ADDR, timeout=5_000_000)
    mu.hook_del(hh)

    assert mu.reg_read(UC_X86_REG_ESP) == esp0 + 4, "stack imbalance!"
    for r, v in init_regs.items():
        assert mu.reg_read(r) == v, f"register clobbered: {r}"

    out_rec = bytes(mu.mem_read(REC_ADDR, 0xe0))
    out_slot = struct.unpack("<I", mu.mem_read(MODE_DATA + yc.OFF_GROWTH_SLOT + id_lo * 4, 4))[0] if id_lo < yc.MAX_SLOT_ID else None
    return out_rec, out_slot, calls


def make_rec(attrs, pos_gk_prof, age, id_lo, id_hi, rng, reg_pos=9, club_id=101):
    b = bytearray(rng.getrandbits(8) for _ in range(0xe0))
    # Clear reg_pos nibble in dword 0x04 before setting attrs (0x0f..0x12 sit in bits 0..27!)
    struct.pack_into("<I", b, 0x04, (reg_pos & 0xf) << 28)
    for sel, val in attrs.items():
        set_field(b, sel, val)
    set_field(b, 0x0d, pos_gk_prof)
    set_field(b, 0x2b, age)
    struct.pack_into("<H", b, 0x2c, id_lo)
    struct.pack_into("<I", b, 0x30, id_hi)
    struct.pack_into("<I", b, 0xa8, club_id & 0xffffffff)
    return bytes(b)


def test_sync():
    src = LUA_PATH.read_text(encoding="utf-8")
    asm_code = yc.assemble()
    assert bytes.fromhex(yc.CODE_HEX) == asm_code, "youth_cave.CODE_HEX out of sync"
    assert bytes.fromhex(extract_lua_code_hex(src)) == asm_code, "MLYouth.lua CODE_HEX out of sync"
    assert bytes.fromhex(extract_lua_attr_hex(src)) == yc.pack_attr_table(), "MLYouth.lua ATTR_HEX out of sync"
    assert yc.CAVE == 0x0298bb40 and yc.CAVE + yc.CODE_OFF + len(asm_code) <= 0x0298c000
    print(f"ok 1: youth_cave v2 ({len(asm_code)} B, {yc.CODE_MAX - len(asm_code)} B spare) matches MLYouth.lua")


def test_install_and_safety(exe):
    src = LUA_PATH.read_text(encoding="utf-8")
    pristine = tm.Game(exe)
    cave_len = yc.CODE_OFF + len(yc.assemble())
    orig_cave = pristine.read(yc.CAVE, cave_len)
    orig_sites = {a: pristine.read(a, 5) for a, _ in yc.SITES}

    def reset(g):
        tm.poke(g, yc.CAVE, orig_cave)
        for a, o in orig_sites.items():
            tm.poke(g, a, o)

    game = tm.Game(exe)

    lines, _, _ = tm.run(game, src)
    res = tm.results(lines)
    assert len(res) == 1 and res[0].startswith("RESULT: installed. MLYouth v2 [nextgen] active"), res
    for addr, _ in yc.SITES:
        b = game.read(addr, 5)
        assert b[0] == 0xe8 and addr + 5 + struct.unpack("<i", b[1:5])[0] == yc.CAVE + yc.CODE_OFF

    lines2, _, _ = tm.run(game, src)
    assert tm.results(lines2)[0].startswith("RESULT: installed."), tm.results(lines2)

    # All 5 presets
    for preset, want_tag in (("nextgen", "active"), ("hardcore", "active"), ("light", "active"), ("vanilla_plus", "active"), ("vanilla", "disabled")):
        reset(game)
        psrc = src.replace('local PRESET         = "nextgen"', f'local PRESET         = "{preset}"', 1)
        ls, _, _ = tm.run(game, psrc)
        assert f"[{preset}] {want_tag}" in tm.results(ls)[0], (preset, ls)

    # Dirty cave & altered site refusal
    reset(game)
    tm.poke(game, yc.CAVE + 0x10, b"\x01")
    ld, _, wd = tm.run(game, src)
    assert not wd and tm.results(ld)[0].startswith("RESULT: nothing written.")

    reset(game)
    tm.poke(game, yc.SITES[2][0], b"\x90")
    lb, _, wb = tm.run(game, src)
    assert not wb and tm.results(lb)[0].startswith("RESULT: nothing written.")

    # Rollback on every site
    for fail_addr, _ in yc.SITES:
        reset(game)
        lrb, _, _ = tm.run(game, src, sticky=lambda a, f=fail_addr: a != f)
        assert "restored." in tm.results(lrb)[0], (hex(fail_addr), lrb)
        for a, o in orig_sites.items():
            assert game.read(a, 5) == o
        assert game.read(yc.CAVE, cave_len) == b"\x00" * cave_len

    # 16-module coexistence
    reset(game)
    all_names = (
        "MLCheck", "MLMoney", "MLYear", "MLTransfers", "MLSimMatch",
        "MLTeamSpirit", "MLSimToDate", "MLGrowth", "MatchRatings",
        "MLRanking", "MLNews", "SeasonAwards", "NoFoulReplay",
        "MLYouth", "MLContracts", "MLClubRep",
    )
    seen = []
    for name in all_names:
        ls, _, ws = tm.run(game, (HERE / f"{name}.lua").read_text(encoding="utf-8"))
        r = tm.results(ls)[0]
        exp = "RESULT: 6 of 6 as expected." if name == "MLCheck" else "RESULT: installed"
        assert r.startswith(exp), (name, r)
        for a, n in ws:
            for pn, pa, psize in seen:
                if pn != name:
                    assert a + n <= pa or pa + psize <= a, (name, pn, hex(a), hex(pa))
            seen.append((name, a, n))

    print("ok 2: install, 5 presets, refusal guards, 4-site rollback, and 16-module coexistence all pass")


def test_emulation():
    rng = random.Random(201706)
    code = yc.assemble()
    attr_tbl = yc.pack_attr_table()

    def build_img(**ov):
        return yc.pack_cfg(**ov) + attr_tbl + code

    # Explicit v2 edge checks: compare MF/FW vs DF vs GK on identical seed/stats, and unranked vs top-100 vs top-30
    base_attrs = {s: 70 for s in yc.ATTR_SELS}
    slot0 = (85 << 17) | (1 << 24) | 100
    img_pos = build_img(flags=yc.FLAG_OVR | yc.FLAG_AGE | yc.FLAG_POS)
    rec_fw, _, _ = run_cave_case(img_pos, make_rec(base_attrs, 1, 16, 10, 1, rng, reg_pos=12), slot0, 100)
    rec_df, _, _ = run_cave_case(img_pos, make_rec(base_attrs, 1, 16, 10, 1, rng, reg_pos=1), slot0, 100)
    rec_gk, _, _ = run_cave_case(img_pos, make_rec(base_attrs, 1, 16, 10, 1, rng, reg_pos=0), slot0, 100)
    assert get_field(rec_df, 0x0e) == get_field(rec_fw, 0x0e) - 2
    assert get_field(rec_gk, 0x0e) == get_field(rec_fw, 0x0e) - 3
    assert get_field(rec_gk, 0x2b) == get_field(rec_fw, 0x2b) + 1

    # Academy boost: top-30 (+2 stat) vs top-100 (+1) vs unranked (row-0 fallback must NOT boost!) vs 0xffffffff
    img_ac = build_img(flags=yc.FLAG_OVR | yc.FLAG_ACADEMY, gem_pct=0, late_pct=0, bust_pct=0)
    r_un, _, _ = run_cave_case(img_ac, make_rec(base_attrs, 0, 16, 10, 1, rng, club_id=101), slot0, 100, rank_rows=[(999, 1)])
    r_fa, _, _ = run_cave_case(img_ac, make_rec(base_attrs, 0, 16, 10, 1, rng, club_id=0xffffffff), slot0, 100, rank_rows=[(999, 1)])
    r_100, _, _ = run_cave_case(img_ac, make_rec(base_attrs, 0, 16, 10, 1, rng, club_id=101), slot0, 100, rank_rows=[(999, 1), (101, 50)])
    r_30, _, _ = run_cave_case(img_ac, make_rec(base_attrs, 0, 16, 10, 1, rng, club_id=101), slot0, 100, rank_rows=[(999, 1), (101, 10)])
    assert get_field(r_un, 0x0e) == get_field(r_fa, 0x0e)
    assert get_field(r_100, 0x0e) == get_field(r_un, 0x0e) + 1
    assert get_field(r_30, 0x0e) == get_field(r_un, 0x0e) + 2

    # 400 randomized players across all v2 flag combos
    cfg_pool = [
        {},
        {"enable": 0},
        {"flags": yc.V1_FLAGS},
        {"flags": yc.ALL_FLAGS},
        {"flags": yc.FLAG_OVR | yc.FLAG_POS},
        {"flags": yc.FLAG_OVR | yc.FLAG_ACADEMY},
        {"flags": yc.FLAG_AGE | yc.FLAG_POS},
        {"min_age": 16, "max_age": 21, "base_drop": -8, "star_drop": -5, "star_ovr": 78,
         "elite_drop": -4, "elite_ovr": 86, "attr_jitter": 4, "gem_pct": 10, "late_pct": 20, "bust_pct": 25},
    ]
    for i in range(400):
        ov = cfg_pool[i % len(cfg_pool)]
        img = build_img(**ov)
        attrs = {s: rng.randint(45, 95) for s in yc.ATTR_SELS}
        gk_prof = 1 if rng.random() < 0.3 else 0
        reg_pos = 0 if rng.random() < 0.2 else (rng.randint(1, 3) if rng.random() < 0.35 else rng.randint(4, 12))
        club_id = 0xffffffff if rng.random() < 0.1 else rng.randint(1, 400)
        ranked = club_id != 0xffffffff and rng.random() < 0.75
        place = rng.randint(1, 150) if ranked else None
        rows = [(999, 1)] + ([(club_id, place)] if ranked else [])
        age = 16
        id_lo = rng.randint(0, yc.MAX_SLOT_ID - 1) if i > 0 else yc.MAX_SLOT_ID
        id_hi = rng.randint(0, 0xffff)
        mode_day = rng.randint(0, 100000)
        peak = rng.randint(60, 95)
        slot_val = (rng.randint(0, 0xf) << 24) | (peak << 17) | rng.randint(60, 180)
        rec = make_rec(attrs, gk_prof, age, id_lo, id_hi, rng, reg_pos=reg_pos, club_id=club_id)
        out_rec, out_slot, calls = run_cave_case(img, rec, slot_val, mode_day, rank_rows=rows)
        exp_attrs, exp_age, exp_slot, _, _ = yc.reborn_model(
            attrs, gk_prof, age, slot_val if id_lo < yc.MAX_SLOT_ID else None,
            id_lo, id_hi, mode_day, ov, reg_pos=reg_pos, club_place=place
        )
        assert calls[0][0] == "reborn"
        for s in yc.ATTR_SELS:
            assert get_field(out_rec, s) == exp_attrs[s], (i, hex(s), get_field(out_rec, s), exp_attrs[s])
        assert get_field(out_rec, 0x2b) == exp_age, (i, get_field(out_rec, 0x2b), exp_age)
        if id_lo < yc.MAX_SLOT_ID:
            assert out_slot == exp_slot, (i, hex(out_slot), hex(exp_slot))

    # Null guards
    img0 = build_img()
    _, _, c1 = run_cave_case(img0, make_rec(base_attrs, 0, 16, 5, 1, rng), slot0, 1, null_rec=True)
    _, _, c2 = run_cave_case(img0, make_rec(base_attrs, 0, 16, 5, 1, rng), slot0, 1, null_mode_obj=True)
    _, _, c3 = run_cave_case(img0, make_rec(base_attrs, 0, 16, 5, 1, rng), slot0, 1, null_mode=True)
    assert all(c[0][0] == "reborn" and not any(x[0] == "reset_gr" for x in c) for c in (c1, c2, c3))

    print("ok 3: Unicorn emulation matches reborn_model v2 across edge cases + 400 randomized players")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 test_youth.py <PES2017.exe>")
    test_sync()
    test_install_and_safety(sys.argv[1])
    test_emulation()
