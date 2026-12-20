"""Tests for MLContracts.lua v1 and contracts_cave.py.

    python3 test_contracts.py <PES2017.exe>

Verifies:
  1. contracts_cave.assemble_with_offsets() == contracts_cave.CODE_HEX == MLContracts.lua.
  2. MLContracts.lua installs cleanly, checks all 3 entries + 16 call sites,
     rejects dirty cave / altered bytes, and rolls back all 16 sites on failure.
  3. All 4 presets (nextgen, realistic, protective, vanilla) produce valid cfg bytes.
  4. Coexists with all 13 existing modules + MLYouth.lua (15 modules, zero overlap).
  5. Real x86-32 Unicorn emulation of all 3 hooks matches the Python reference
     models bit for bit across 600 randomized cases (ML vs BAL, retiring flag,
     deal states 9/10 vs 0/7, youth/prime/vet/33+, MLMoney max_yr=5 vs 3,
     huge salaries without overflow, null guards, enable=0, all flag combos),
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

import contracts_cave as cc
import test_money as tm

HERE = Path(__file__).resolve().parent
LUA_PATH = HERE / "MLContracts.lua"


def extract_lua_code_hex(src):
    m = re.search(r'local CODE_HEX\s*=\s*\n((?:\s*"[0-9a-f]+"\s*(?:\.\.\s*)?\n?)+)', src)
    assert m, "CODE_HEX not found in MLContracts.lua"
    return "".join(re.findall(r'"([0-9a-f]+)"', m.group(1)))


def make_player_rec(age, val, retiring=False):
    b = bytearray(0xe0)
    struct.pack_into("<I", b, 0x1c, (age & 0x3f) << 7)
    b4 = ((val & 0x7f) << 23) | (0x80000000 if retiring else 0)
    struct.pack_into("<I", b, 0x04 if False else 0xb4, b4)
    return bytes(b)


def run_hook(image, entry_off, args, is_stdcall=False,
             mode_kind=0x0c, rec_bytes=None, deal_state=None,
             vanilla_ret=0, max_yr=5, null_mode_obj=False, null_mode=False, null_rec=False):
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x029ff000, 0x1000)
    mu.mem_write(cc.CAVE, image)

    STACK_BASE, STACK_SIZE = 0x00200000, 0x10000
    mu.mem_map(STACK_BASE, STACK_SIZE)
    esp0 = STACK_BASE + STACK_SIZE - 0x100

    MODE_OBJ, MODE_DATA, REC_ADDR, DEAL_ADDR, PID_ADDR, STOP = 0x06000000, 0x07000000, 0x05000000, 0x05100000, 0x05200000, 0x09000000
    for a, sz in ((MODE_OBJ, 0x1000), (MODE_DATA, 0x1000), (REC_ADDR, 0x1000), (DEAL_ADDR, 0x1000), (PID_ADDR, 0x1000), (STOP, 0x1000)):
        mu.mem_map(a, sz)
    mu.mem_write(PID_ADDR, struct.pack("<II", 0x00012345, 0x00000001))
    mu.mem_write(MODE_OBJ + cc.OFF_MODE_DATA, struct.pack("<I", 0 if null_mode else MODE_DATA))
    if rec_bytes is not None:
        mu.mem_write(REC_ADDR, rec_bytes)
    if deal_state is not None:
        struct.pack_into("<I", d := bytearray(0x20), 0x14, deal_state)
        mu.mem_write(DEAL_ADDR, bytes(d))

    stubs = (
        cc.FCN_MODE_OBJ, cc.FCN_MODE_SEL, cc.FCN_MODE_KIND, cc.FCN_PLAYER_REC,
        cc.FCN_MAX_YEARS, cc.FCN_IN_DEAL, cc.FCN_GET_DEAL,
        cc.FCN_DEAL_YEARS, cc.FCN_RENEW_CAND, cc.FCN_RENEW_WAGE,
    )
    for fn in stubs:
        pg = fn & ~0xfff
        try:
            mu.mem_map(pg, 0x1000)
        except Exception:
            pass
        mu.mem_write(fn, b"\xc3")

    def hook(uc, addr, size, ud):
        esp = uc.reg_read(UC_X86_REG_ESP)
        ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
        if addr in (cc.FCN_DEAL_YEARS, cc.FCN_RENEW_WAGE):
            uc.reg_write(UC_X86_REG_EAX, vanilla_ret)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_RENEW_CAND:
            uc.reg_write(UC_X86_REG_EAX, vanilla_ret)
            uc.reg_write(UC_X86_REG_ESP, esp + 8)   # ret 4
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_MODE_SEL:
            uc.reg_write(UC_X86_REG_EAX, 0x1234)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_MODE_KIND:
            uc.reg_write(UC_X86_REG_EAX, mode_kind)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_MODE_OBJ:
            uc.reg_write(UC_X86_REG_EAX, 0 if null_mode_obj else MODE_OBJ)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_PLAYER_REC:
            uc.reg_write(UC_X86_REG_EAX, 0 if null_rec else REC_ADDR)
            uc.reg_write(UC_X86_REG_ESP, esp + 12)  # ret 8
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_MAX_YEARS:
            uc.reg_write(UC_X86_REG_EAX, max_yr)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_IN_DEAL:
            assert uc.reg_read(UC_X86_REG_ECX) == MODE_DATA + cc.OFF_DEALS
            uc.reg_write(UC_X86_REG_EAX, 1 if deal_state is not None else 0)
            uc.reg_write(UC_X86_REG_ESP, esp + 8)   # ret 4
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == cc.FCN_GET_DEAL:
            assert uc.reg_read(UC_X86_REG_ECX) == MODE_DATA + cc.OFF_DEALS
            uc.reg_write(UC_X86_REG_EAX, DEAL_ADDR if deal_state is not None else 0)
            uc.reg_write(UC_X86_REG_ESP, esp + 8)   # ret 4
            uc.reg_write(UC_X86_REG_EIP, ret)

    mu.hook_add(UC_HOOK_CODE, hook, begin=0x03100000, end=0x03900000)

    # Push args right-to-left + return sentinel
    frame = struct.pack("<I", STOP) + b"".join(struct.pack("<I", a) for a in args)
    mu.mem_write(esp0, frame)
    mu.reg_write(UC_X86_REG_ESP, esp0)

    saved = {UC_X86_REG_EBX: 0x11112222, UC_X86_REG_ESI: 0x33334444,
             UC_X86_REG_EDI: 0x55556666, UC_X86_REG_EBP: 0x77778888}
    for r, v in saved.items():
        mu.reg_write(r, v)

    mu.emu_start(cc.CAVE + cc.CODE_OFF + entry_off, STOP, timeout=2_000_000)

    want_esp = esp0 + 4 + (4 * len(args) if is_stdcall else 0)
    assert mu.reg_read(UC_X86_REG_ESP) == want_esp, (mu.reg_read(UC_X86_REG_ESP), want_esp)
    for r, v in saved.items():
        assert mu.reg_read(r) == v, f"callee-saved reg clobbered: {r}"
    return mu.reg_read(UC_X86_REG_EAX)


def test_sync():
    src = LUA_PATH.read_text(encoding="utf-8")
    code, (oy, oc, ow) = cc.assemble_with_offsets()
    assert oy == 0 and oc == cc.CAND_OFF and ow == cc.WAGE_OFF
    assert bytes.fromhex(cc.CODE_HEX) == code
    assert bytes.fromhex(extract_lua_code_hex(src)) == code
    assert cc.CAVE == 0x029ffa00 and cc.CAVE + cc.CODE_OFF + len(code) <= 0x02a00000
    print(f"ok 1: contracts_cave ({len(code)} B, {cc.CAVE:#010x}..{cc.CAVE+cc.CODE_OFF+len(code)-1:#010x}) matches MLContracts.lua")


def test_install_presets_and_coexist(exe):
    src = LUA_PATH.read_text(encoding="utf-8")
    game = tm.Game(exe)

    # Normal install + all 16 call site target checks
    lines, _, _ = tm.run(game, src)
    res = tm.results(lines)
    assert len(res) == 1 and res[0].startswith("RESULT: installed. MLContracts v1 [nextgen] active"), res
    for tbl, tgt in ((cc.YEARS_SITES, cc.CAVE + cc.CODE_OFF),
                     (cc.CAND_SITES,  cc.CAVE + cc.CODE_OFF + cc.CAND_OFF),
                     (cc.WAGE_SITES,  cc.CAVE + cc.CODE_OFF + cc.WAGE_OFF)):
        for addr, _ in tbl:
            b = game.read(addr, 5)
            assert b[0] == 0xe8 and addr + 5 + struct.unpack("<i", b[1:5])[0] == tgt, hex(addr)

    # Idempotence
    lines2, _, _ = tm.run(game, src)
    assert tm.results(lines2)[0].startswith("RESULT: installed."), tm.results(lines2)

    # Check all 4 presets build and match expected enable/flags
    for preset, want_en, want_tag in (
        ("nextgen", 1, "active"),
        ("realistic", 1, "active"),
        ("protective", 1, "active"),
        ("vanilla", 0, "disabled"),
    ):
        g_p = tm.Game(exe)
        psrc = src.replace('local PRESET           = "nextgen"', f'local PRESET           = "{preset}"', 1)
        ls, _, _ = tm.run(g_p, psrc)
        r = tm.results(ls)[0]
        assert f"[{preset}] {want_tag}" in r, r
        assert struct.unpack("<I", g_p.read(cc.CAVE, 4))[0] == want_en
        if preset == "nextgen":
            assert g_p.read(cc.CAVE, cc.CFG_SIZE) == cc.pack_cfg()

    # Dirty cave refusal & altered entry refusal
    g_d = tm.Game(exe)
    tm.poke(g_d, cc.CAVE + 4, b"\x01")
    ls_d, _, w_d = tm.run(g_d, src)
    assert not w_d and tm.results(ls_d)[0].startswith("RESULT: nothing written."), tm.results(ls_d)

    g_b = tm.Game(exe)
    tm.poke(g_b, cc.FCN_RENEW_CAND, b"\x90")
    ls_b, _, w_b = tm.run(g_b, src)
    assert not w_b and tm.results(ls_b)[0].startswith("RESULT: nothing written."), tm.results(ls_b)

    # Rollback on every one of the 16 call sites
    all_sites = [a for a, _ in cc.YEARS_SITES] + [a for a, _ in cc.CAND_SITES] + [a for a, _ in cc.WAGE_SITES]
    for fail_addr in all_sites:
        g_rb = tm.Game(exe)
        orig = {a: g_rb.read(a, 5) for a in all_sites}
        ls_rb, _, _ = tm.run(g_rb, src, sticky=lambda a, f=fail_addr: a != f)
        assert "restored." in tm.results(ls_rb)[0], (hex(fail_addr), tm.results(ls_rb))
        for a, o in orig.items():
            assert g_rb.read(a, 5) == o, hex(a)
        assert g_rb.read(cc.CAVE, cc.CODE_OFF + len(cc.assemble())) == b"\x00" * (cc.CODE_OFF + len(cc.assemble()))

    # 15-module coexistence (all 13 existing + MLYouth + MLContracts)
    all_names = (
        "MLCheck", "MLMoney", "MLYear", "MLTransfers", "MLSimMatch",
        "MLTeamSpirit", "MLSimToDate", "MLGrowth", "MatchRatings",
        "MLRanking", "MLNews", "SeasonAwards", "NoFoulReplay",
        "MLYouth", "MLContracts",
    )
    g_co = tm.Game(exe)
    seen = []
    for name in all_names:
        ls, _, ws = tm.run(g_co, (HERE / f"{name}.lua").read_text(encoding="utf-8"))
        r = tm.results(ls)[0]
        exp = "RESULT: 6 of 6 as expected." if name == "MLCheck" else "RESULT: installed"
        assert r.startswith(exp), (name, r)
        for a, n in ws:
            for pn, pa, psize in seen:
                if pn != name:
                    assert a + n <= pa or pa + psize <= a, (name, pn, hex(a), hex(pa))
            seen.append((name, a, n))

    print("ok 2: install, 4 presets, refusal guards, 16-site rollback, and 15-module coexistence all pass")


def test_emulation():
    rng = random.Random(201706)
    code = cc.assemble()
    cfg_pool = [
        {},
        {"enable": 0},
        {"flags": cc.FLAG_YEARS},
        {"flags": cc.FLAG_CAND},
        {"flags": cc.FLAG_WAGE},
        {"youth_min_yr": 4, "prime_min_yr": 3, "renew_min_val": 5, "renew_youth_val": 0,
         "wage_cap_pct": 5, "vet_disc_pct": 10, "loyalty_disc_pct": 8},
    ]

    # 1. deal_years (200 cases)
    for i in range(200):
        ov = cfg_pool[i % len(cfg_pool)]
        img = cc.pack_cfg(**ov) + code
        age = rng.randint(16, 39)
        val = rng.randint(0, 100)
        van_yr = rng.randint(1, 5)
        max_yr = rng.choice((1, 2, 3, 4, 5))
        mk = 0x0c if rng.random() < 0.85 else 0x0d
        rec = make_player_rec(age, val)
        got = run_hook(img, 0, (0x05200000, 0x10, 0x05200100), is_stdcall=False,
                       mode_kind=mk, rec_bytes=rec, vanilla_ret=van_yr, max_yr=max_yr)
        want = cc.deal_years_model(van_yr, age, val, max_yr, mk, ov)
        assert got == want, ("years", i, age, val, van_yr, max_yr, mk, got, want)

    # Null guards on deal_years
    img0 = cc.pack_cfg() + code
    assert run_hook(img0, 0, (0, 0x10, 0x100), vanilla_ret=2) == 2
    assert run_hook(img0, 0, (0x05200000, 0x10, 0x100), null_mode_obj=True, vanilla_ret=2) == 2
    assert run_hook(img0, 0, (0x05200000, 0x10, 0x100), null_mode=True, vanilla_ret=2) == 2
    assert run_hook(img0, 0, (0x05200000, 0x10, 0x100), null_rec=True, vanilla_ret=2) == 2

    # 2. renew_cand (200 cases)
    for i in range(200):
        ov = cfg_pool[i % len(cfg_pool)]
        img = cc.pack_cfg(**ov) + code
        age = rng.randint(16, 38)
        val = rng.randint(0, 100)
        retiring = rng.random() < 0.15
        ds = rng.choice((None, 0, 7, 8, 9, 10))
        van_ok = 1 if rng.random() < 0.25 else 0
        mk = 0x0c if rng.random() < 0.85 else 0x0d
        rec = make_player_rec(age, val, retiring=retiring)
        rec_b4 = struct.unpack_from("<I", rec, 0xb4)[0]
        got = run_hook(img, cc.CAND_OFF, (0x05200000,), is_stdcall=True,
                       mode_kind=mk, rec_bytes=rec, deal_state=ds, vanilla_ret=van_ok)
        want = cc.renew_cand_model(van_ok, rec_b4, ds, age, mk, ov)
        assert (got & 0xff) == want, ("cand", i, age, val, retiring, ds, van_ok, mk, got, want)

    # 3. renew_wage (200 cases incl. large salaries up to 500M)
    for i in range(200):
        ov = cfg_pool[i % len(cfg_pool)]
        img = cc.pack_cfg(**ov) + code
        age = rng.randint(16, 38)
        val = rng.randint(0, 100)
        van_w = rng.choice((0, 50_000, 500_000, 15_000_000, 500_000_000, rng.randint(100_000, 80_000_000)))
        mk = 0x0c if rng.random() < 0.85 else 0x0d
        rec = make_player_rec(age, val)
        got = run_hook(img, cc.WAGE_OFF, (0x05200000,), is_stdcall=False,
                       mode_kind=mk, rec_bytes=rec, vanilla_ret=van_w)
        want = cc.wage_ask_model(van_w, age, val, mk, ov)
        assert got == want, ("wage", i, age, val, van_w, mk, got, want)

    print("ok 3: Unicorn x86-32 emulation matches all 3 reference models bit for bit across 600 cases + null guards")


def main():
    test_sync()
    if len(sys.argv) > 1:
        test_install_presets_and_coexist(sys.argv[1])
    test_emulation()
    print("all ok")


if __name__ == "__main__":
    main()
