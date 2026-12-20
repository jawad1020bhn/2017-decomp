"""Tests for MLYouth.lua v1 and youth_cave.py.

    python3 test_youth.py <PES2017.exe>

Verifies:
  1. youth_cave.assemble() == youth_cave.CODE_HEX == MLYouth.lua CODE_HEX.
  2. MLYouth.lua installs cleanly, checks every site, rejects altered bytes /
     occupied cave, and rolls back completely on a failed patch write.
  3. Coexists with all 13 existing Sider modules (zero overlapping writes).
  4. Real x86-32 Unicorn emulation of the cave matches reborn_model() bit for
     bit across 500+ randomized players (GKs, outfielders, legends, edge IDs,
     null guards, enable=0, and all flag combinations), preserving registers
     and untouched fields.
  5. Prints a quick nextgen distribution summary (before vs after).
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
    UC_X86_REG_EFLAGS, UC_X86_REG_EIP,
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


# Bitfield packing helpers matching fcn_038278b0 / fcn_038281b0 (verified from exe).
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


def run_cave_case(image, rec_bytes, slot_val, mode_day,
                  null_rec=False, null_mode_obj=False, null_mode=False):
    """Run the actual assembled cave in Unicorn with stubbed game helpers."""
    mu = Uc(UC_ARCH_X86, UC_MODE_32)

    # Map cave page, stack, fake player_rec, fake mode_obj, fake mode_data, return sentinel
    mu.mem_map(0x0298b000, 0x1000)
    mu.mem_write(yc.CAVE, image)

    STACK_BASE = 0x00200000
    STACK_SIZE = 0x10000
    mu.mem_map(STACK_BASE, STACK_SIZE)
    esp0 = STACK_BASE + STACK_SIZE - 0x100

    REC_ADDR = 0x05000000
    mu.mem_map(REC_ADDR, 0x1000)
    mu.mem_write(REC_ADDR, rec_bytes)

    MODE_OBJ = 0x06000000
    mu.mem_map(MODE_OBJ, 0x1000)

    # Map mode_data up past OFF_GROWTH_SLOT + 0x61a9 * 4 (~0xd28800 bytes -> 0xd30000)
    MODE_DATA = 0x07000000
    mu.mem_map(MODE_DATA, 0x00d30000)
    struct.pack_into("<I", mu_tmp := bytearray(4), 0, 0 if null_mode else MODE_DATA)
    mu.mem_write(MODE_OBJ + yc.OFF_MODE_DATA, bytes(mu_tmp))
    mu.mem_write(MODE_DATA + yc.OFF_MODE_DAY, struct.pack("<I", mode_day))

    id_lo = struct.unpack_from("<H", rec_bytes, 0x2c)[0]
    if slot_val is not None and id_lo < yc.MAX_SLOT_ID:
        mu.mem_write(MODE_DATA + yc.OFF_GROWTH_SLOT + id_lo * 4, struct.pack("<I", slot_val))

    # Map stub pages covering all 5 external helper calls + sentinel return address
    STOP_ADDR = 0x09000000
    mu.mem_map(STOP_ADDR, 0x1000)
    for fn in (yc.FCN_REBORN, yc.FCN_MODE_OBJ, yc.FCN_GET_ATTR, yc.FCN_SET_ATTR, yc.FCN_RESET_GR):
        pg = fn & ~0xfff
        try:
            mu.mem_map(pg, 0x1000)
        except Exception:
            pass
        mu.mem_write(fn, b"\xc3")  # ret placeholder; handled by hook

    calls = []

    def hook(uc, addr, size, user_data):
        if addr == yc.FCN_REBORN:
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            arg = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            calls.append(("reborn", arg))
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_MODE_OBJ:
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            calls.append(("mode_obj",))
            uc.reg_write(UC_X86_REG_EAX, 0 if null_mode_obj else MODE_OBJ)
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_GET_ATTR:
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            sel = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            out_p = struct.unpack("<I", uc.mem_read(esp + 8, 4))[0]
            ecx = uc.reg_read(UC_X86_REG_ECX)
            b = bytearray(uc.mem_read(ecx, 0xe0))
            val = get_field(b, sel)
            uc.mem_write(out_p, struct.pack("<I", val))
            uc.reg_write(UC_X86_REG_EAX, 1)
            uc.reg_write(UC_X86_REG_ESP, esp + 12)  # ret 8
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_SET_ATTR:
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            sel = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            val = struct.unpack("<I", uc.mem_read(esp + 8, 4))[0]
            ecx = uc.reg_read(UC_X86_REG_ECX)
            b = bytearray(uc.mem_read(ecx, 0xe0))
            set_field(b, sel, val)
            uc.mem_write(ecx, bytes(b))
            uc.reg_write(UC_X86_REG_EAX, 1)
            uc.reg_write(UC_X86_REG_ESP, esp + 12)  # ret 8
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif addr == yc.FCN_RESET_GR:
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
            arg1 = struct.unpack("<I", uc.mem_read(esp + 4, 4))[0]
            arg2 = struct.unpack("<I", uc.mem_read(esp + 8, 4))[0]
            calls.append(("reset_gr", arg1, arg2))
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EIP, ret)

    mu.hook_add(UC_HOOK_CODE, hook, begin=0x03800000, end=0x03900000)

    # Set sentinel caller frame: [esp0] = STOP_ADDR, [esp0 + 4] = player_rec
    arg_ptr = 0 if null_rec else REC_ADDR
    mu.mem_write(esp0, struct.pack("<II", STOP_ADDR, arg_ptr))
    mu.reg_write(UC_X86_REG_ESP, esp0)

    # Seed recognizable caller registers to assert full preservation
    init_regs = {
        UC_X86_REG_EAX: 0x11223344,
        UC_X86_REG_EBX: 0x22334455,
        UC_X86_REG_ECX: 0x33445566,
        UC_X86_REG_EDX: 0x44556677,
        UC_X86_REG_ESI: 0x55667788,
        UC_X86_REG_EDI: 0x66778899,
        UC_X86_REG_EBP: 0x778899AA,
    }
    for r, v in init_regs.items():
        mu.reg_write(r, v)
    eflags0 = mu.reg_read(UC_X86_REG_EFLAGS)

    mu.emu_start(yc.CAVE + yc.CODE_OFF, STOP_ADDR, timeout=5_000_000)

    assert mu.reg_read(UC_X86_REG_ESP) == esp0 + 4, "stack imbalance!"
    for r, v in init_regs.items():
        assert mu.reg_read(r) == v, f"register clobbered: {r} got {mu.reg_read(r):#x} want {v:#x}"

    out_rec = bytes(mu.mem_read(REC_ADDR, 0xe0))
    out_slot = None
    if id_lo < yc.MAX_SLOT_ID:
        out_slot = struct.unpack("<I", mu.mem_read(MODE_DATA + yc.OFF_GROWTH_SLOT + id_lo * 4, 4))[0]
    return out_rec, out_slot, calls


def make_rec(attrs, pos_gk_prof, age, id_lo, id_hi, rng):
    b = bytearray(rng.getrandbits(8) for _ in range(0xe0))
    for sel, val in attrs.items():
        set_field(b, sel, val)
    set_field(b, 0x0d, pos_gk_prof)
    set_field(b, 0x2b, age)
    struct.pack_into("<H", b, 0x2c, id_lo)
    struct.pack_into("<I", b, 0x30, id_hi)
    return bytes(b)


def test_sync():
    src = LUA_PATH.read_text(encoding="utf-8")
    asm_code = yc.assemble()
    assert bytes.fromhex(yc.CODE_HEX) == asm_code, "youth_cave.CODE_HEX out of sync"
    assert bytes.fromhex(extract_lua_code_hex(src)) == asm_code, "MLYouth.lua CODE_HEX out of sync"
    assert bytes.fromhex(extract_lua_attr_hex(src)) == yc.pack_attr_table(), "MLYouth.lua ATTR_HEX out of sync"
    assert yc.CAVE == 0x0298bb40
    assert yc.cave_end() <= 0x0298c000
    print(f"ok 1: youth_cave ({len(asm_code)} B, {yc.CAVE:#010x}..{yc.cave_end()-1:#010x}) matches MLYouth.lua byte for byte")


def test_install_and_safety(exe):
    src = LUA_PATH.read_text(encoding="utf-8")
    pristine, game = tm.Game(exe), tm.Game(exe)

    # Normal install
    lines, _, writes = tm.run(game, src)
    res = tm.results(lines)
    assert len(res) == 1 and res[0].startswith("RESULT: installed. MLYouth v1 [nextgen] active"), res
    # Check all 4 call sites jump cleanly to CAVE + CODE_OFF
    for addr, _ in yc.SITES:
        b = game.read(addr, 5)
        assert b[0] == 0xe8, (hex(addr), b.hex())
        rel = struct.unpack("<i", b[1:5])[0]
        assert addr + 5 + rel == yc.CAVE + yc.CODE_OFF, hex(addr)
    # Re-install idempotence
    lines2, _, _ = tm.run(game, src)
    assert tm.results(lines2)[0].startswith("RESULT: installed."), tm.results(lines2)

    # Restore pristine, test dirty cave refusal
    game_dirty = tm.Game(exe)
    tm.poke(game_dirty, yc.CAVE + 0x10, b"\x01")
    lines_d, _, w_d = tm.run(game_dirty, src)
    assert not w_d and tm.results(lines_d)[0].startswith("RESULT: nothing written."), tm.results(lines_d)

    # Test altered call site refusal
    game_bad = tm.Game(exe)
    tm.poke(game_bad, yc.SITES[2][0], b"\x90")
    lines_b, _, w_b = tm.run(game_bad, src)
    assert not w_b and tm.results(lines_b)[0].startswith("RESULT: nothing written."), tm.results(lines_b)

    # Test write failure + rollback on each of the 4 call sites
    for fail_addr, _ in yc.SITES:
        g_rb = tm.Game(exe)
        orig_sites = {a: g_rb.read(a, 5) for a, _ in yc.SITES}
        lines_rb, _, _ = tm.run(g_rb, src, sticky=lambda a, f=fail_addr: a != f)
        assert "restored." in tm.results(lines_rb)[0], tm.results(lines_rb)
        for a, o in orig_sites.items():
            assert g_rb.read(a, 5) == o, hex(a)
        assert g_rb.read(yc.CAVE, yc.CODE_OFF + len(yc.assemble())) == b"\x00" * (yc.CODE_OFF + len(yc.assemble()))

    # Coexistence with all 13 existing modules (zero overlaps)
    all_names = (
        "MLCheck", "MLMoney", "MLYear", "MLTransfers", "MLSimMatch",
        "MLTeamSpirit", "MLSimToDate", "MLGrowth", "MatchRatings",
        "MLRanking", "MLNews", "SeasonAwards", "NoFoulReplay", "MLYouth",
    )
    g_co = tm.Game(exe)
    seen = []
    for name in all_names:
        ls, _, ws = tm.run(g_co, (HERE / f"{name}.lua").read_text(encoding="utf-8"))
        r = tm.results(ls)[0]
        exp = "RESULT: 6 of 6 as expected." if name == "MLCheck" else "RESULT: installed"
        assert r.startswith(exp), (name, r)
        for a, n in ws:
            for prev_name, pa, pn in seen:
                if prev_name != name:
                    assert a + n <= pa or pa + pn <= a, (name, prev_name, hex(a), hex(pa))
            seen.append((name, a, n))

    # Keep pristine unused warning quiet
    assert pristine.read(yc.CAVE, 4) == b"\x00\x00\x00\x00"
    print("ok 2: install, idempotence, refusal guards, 4-site rollback, and 14-module coexistence all pass")


def test_emulation():
    rng = random.Random(201705)
    code = yc.assemble()
    attr_tbl = yc.pack_attr_table()

    # 1. Null & bounds guards + enable=0
    base_cfg = yc.pack_cfg()
    base_img = base_cfg + attr_tbl + code
    dummy_rec = make_rec({s: 70 for s in yc.ATTR_SELS}, 0, 16, 123, 0, rng)
    for kw in ({"null_rec": True}, {"null_mode_obj": True}, {"null_mode": True}):
        out_r, out_s, calls = run_cave_case(base_img, dummy_rec, 0x05aa8d00, 100, **kw)
        assert out_r == dummy_rec, kw
        assert calls[0][0] == "reborn" and all(c[0] != "reset_gr" for c in calls), (kw, calls)

    # id_lo >= MAX_SLOT_ID (0x61a9) skips cleanly
    hi_rec = make_rec({s: 70 for s in yc.ATTR_SELS}, 0, 16, yc.MAX_SLOT_ID, 0, rng)
    out_r, _, calls = run_cave_case(base_img, hi_rec, None, 100)
    assert out_r == hi_rec and len(calls) == 1

    # enable = 0 skips cleanly
    dis_img = yc.pack_cfg(enable=0) + attr_tbl + code
    out_r, out_s, calls = run_cave_case(dis_img, dummy_rec, 0x05aa8d00, 100)
    assert out_r == dummy_rec and out_s == 0x05aa8d00 and len(calls) == 1

    # 2. 500 randomized players matching reborn_model() bit for bit
    cfg_pool = [
        {},
        {"flags": yc.FLAG_OVR},
        {"flags": yc.FLAG_AGE},
        {"flags": yc.FLAG_JITTER, "attr_jitter": 4},
        {"flags": yc.FLAG_CURVE | yc.FLAG_PEAK},
        {"min_age": 15, "max_age": 22, "base_drop": -8, "star_drop": -5, "elite_drop": -4,
         "gem_pct": 10, "late_pct": 20, "bust_pct": 25, "attr_jitter": 5},
    ]
    checked = 0
    for i in range(500):
        ov = cfg_pool[i % len(cfg_pool)]
        img = yc.pack_cfg(**ov) + attr_tbl + code
        pos_gk = 0 if rng.random() < 0.85 else rng.choice((1, 2))
        peak = rng.randint(55, 96)
        # Keep vanilla GK stats at 40 for non-GKs
        attrs = {}
        for sel in yc.ATTR_SELS:
            if pos_gk == 0 and (sel == 0x10 or 0x1a <= sel <= 0x1d):
                attrs[sel] = 40
            else:
                attrs[sel] = rng.randint(45, 92)
        age = 16
        id_lo = rng.choice((0, 1, rng.randint(2, yc.MAX_SLOT_ID - 2), yc.MAX_SLOT_ID - 1))
        id_hi = rng.randint(0, 5)
        day = rng.randint(0, 4000)
        slot_val = (rng.randint(0, 0xf) << 28) | (rng.randint(0, 0xf) << 24) | (peak << 17) | (0x46 << 9) | rng.randint(50, 200)
        rec = make_rec(attrs, pos_gk, age, id_lo, id_hi, rng)

        out_r, out_s, calls = run_cave_case(img, rec, slot_val, day)
        want_attrs, want_age, want_slot, _, _ = yc.reborn_model(attrs, pos_gk, age, slot_val, id_lo, id_hi, day, ov)

        assert calls[0][0] == "reborn" and calls[-1] == ("reset_gr", 0x05000000, 1), calls
        for sel in yc.ATTR_SELS:
            got_v = get_field(out_r, sel)
            assert got_v == want_attrs[sel], (i, hex(sel), got_v, want_attrs[sel])
            if pos_gk == 0 and (sel == 0x10 or 0x1a <= sel <= 0x1d):
                assert got_v == 40, "non-GK stat modified!"
        assert get_field(out_r, 0x2b) == want_age, (i, get_field(out_r, 0x2b), want_age)
        assert out_s == want_slot, (i, hex(out_s), hex(want_slot))
        # Untouched fields check (+0x2c..+0xdf)
        assert out_rec_tail(out_r) == out_rec_tail(rec), "non-target bytes modified!"
        checked += 1

    print(f"ok 3: Unicorn x86-32 cave matches reborn_model() bit for bit across {checked} randomized players + all guards")


def out_rec_tail(b):
    return b[0x2c:0xe0]


def print_distribution():
    counts = {0: 0, 1: 0, 2: 0, 3: 0}
    for label, peak, base_stat in (("92 OVR legend", 92, 75), ("84 OVR star", 84, 72), ("75 OVR regular", 75, 65)):
        attrs = {s: base_stat for s in yc.ATTR_SELS}
        ages, deltas, peaks, rates = [], [], [], []
        c = {0: 0, 1: 0, 2: 0, 3: 0}
        for i in range(1000):
            slot = (peak << 17) | (0x46 << 9) | 120
            na, nage, ns, arch, _ = yc.reborn_model(attrs, 0, 16, slot, i + 1, 0, 365)
            c[arch] += 1
            ages.append(nage)
            mean_new = sum(na[s] for s in yc.ATTR_SELS if s != 0x10 and not (0x1a <= s <= 0x1d)) / 18.0
            deltas.append(mean_new)
            peaks.append((ns >> 17) & 0x7f)
            rates.append(ns & 0x1ff)
        print(
            f"  {label:15s}: vanilla 16yo ~{base_stat} -> nextgen mean {sum(deltas)/1000:.1f} "
            f"(min {min(deltas):.0f}, max {max(deltas):.0f}), age {min(ages)}-{max(ages)} "
            f"(mean {sum(ages)/1000:.1f}), peak {sum(peaks)/1000:.1f} ({min(peaks)}-{max(peaks)}), "
            f"G{c[0]}/N{c[1]}/L{c[2]}/B{c[3]}"
        )


def main():
    test_sync()
    if len(sys.argv) > 1:
        test_install_and_safety(sys.argv[1])
    test_emulation()
    print("nextgen 1,000-player distribution preview:")
    print_distribution()
    print("all ok")


if __name__ == "__main__":
    main()
