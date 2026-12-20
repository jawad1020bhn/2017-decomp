"""Runs MatchRatings.lua outside the game and then runs its cave in the Unicorn
CPU emulator.

    python3 test_ratings.py <PES2017.exe>    needs: pip install lupa unicorn keystone-engine

Tests:
  1. The cave code: ratings_cave.py assemble() matches its own CODE_HEX and the
     CODE_HEX that MatchRatings.lua ships, and the cave sits inside the .code
     zero tail (after NoFoulReplay.lua at 0x02598300, well before 0x0298bb3c).
  2. The module's init on the emulator: with default settings the written cave
     is ratings_cave.build_image() byte for byte (35 config floats + 4 pass
     guard constants), both call sites hold the computed rel32 to the cave, and
     the log ends in RESULT: installed. WRITE = false, invalid weights, invalid
     soft-cap bounds, tampered/foreign sites and a non-empty cave write nothing.
  3. The cave itself: fcn_03064aa1 is stubbed to count and reset ratings fresh,
     synthetic match player objects and team scores are laid out as PES 2017
     does, and every played player's +0x1034 equals reference_rating() across
     open-play/PK goals, assists, non-goal SOT, missed shots, missed PKs, own
     goals, offsides, pass accuracy (above/below/clamped/<10), through balls,
     long passes, dribbles, tackles, interceptions, clearances, fouls, cards,
     GK saves/box-saves/conceded/clean-sheet, DF clean-sheet/conceded, win/draw/
     loss (<45 min skipped), soft cap preventing easy 10/10s, bottom clamp,
     <5 min cameo left at 0.0, did-not-play left untouched, missing session
     left untouched, and non-compounding double calls. A second run with
     SOFT_CAP_K = 0 and PK_MISS_PENALTY = 1.5 verifies config-driven execution.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import ratings_cave as rc                                            # noqa: E402
import test_money as tm                                              # noqa: E402
from emu import Game, STACK, STACK_SIZE                              # noqa: E402
from unicorn.x86_const import UC_X86_REG_ESP                         # noqa: E402

MODULE = os.path.join(HERE, "MatchRatings.lua")
SITE1, SITE2 = rc.SITE1, rc.SITE2
CALL_FCN = 0x03064AA1


def set_setting(source, name, new):
    out, n = re.subn(r"^local %s = [^\n]+$" % name,
                     lambda m: "local %s = %s" % (name, new), source, flags=re.M)
    assert n == 1, name
    return out


def lua_code_hex(source):
    block = source.split("local CODE_HEX", 1)[1].split("local function hex", 1)[0]
    return "".join(re.findall(r'"([0-9a-f]+)"', block))


def test_generator():
    assembled = rc.assemble().hex()
    assert assembled == rc.CODE_HEX, "ratings_cave assemble() != CODE_HEX"
    source = open(MODULE, encoding="utf-8").read()
    assert lua_code_hex(source) == rc.CODE_HEX, "MatchRatings.lua CODE_HEX != ratings_cave"
    # Check cave slot fits in .data RWX tail padding (past vsz 0x06cbe9d2)
    assert rc.CAVE >= 0x06CBE9D2, "cave must lie past .data vsz"
    assert rc.CAVE + rc.DATA_SIZE + len(rc.CODE_HEX) // 2 == rc.cave_end() <= 0x06CBF000
    for site, want in ((SITE1, rc.SITE1_BYTES), (SITE2, rc.SITE2_BYTES)):
        assert rc.patched_site(site, want)[3] == 0xE8
    # Verify C1-smooth soft cap defaults and anti-10/10 curve.
    r_great = rc.reference_rating(7.8, goals=2, assists=1, shots=5, sot=4,
                                  passes=24, passes_ok=20, dribbles_att=3, dribbles_ok=2,
                                  pos=12, my_goals=3, opp_goals=0)
    r_legend = rc.reference_rating(9.0, goals=4, assists=2, shots=7, sot=6,
                                   passes=32, passes_ok=30, dribbles_att=5, dribbles_ok=5,
                                   through_att=3, through_ok=3, pos=12, my_goals=6, opp_goals=0)
    assert 8.4 < r_great < 9.0, r_great
    assert 9.2 < r_legend < 9.6, r_legend
    print("ok 1: cave code matches generator and module, cave in .code tail, soft cap calibrated")


def clean_bytes(g):
    image_len = len(rc.build_image())
    return [(SITE1, rc.SITE1_BYTES), (SITE2, rc.SITE2_BYTES),
            (rc.CAVE, b"\0" * image_len), (CALL_FCN, g.read(CALL_FCN, 16))]


def restore(g, clean):
    for addr, data in clean:
        tm.poke(g, addr, data)


def install(g, source):
    return tm.run(g, source)


def test_install():
    g = Game(sys.argv[1])
    clean = clean_bytes(g)
    source = open(MODULE, encoding="utf-8").read()
    image = rc.build_image()

    lines, _, writes = install(g, source)
    assert g.read(rc.CAVE, len(image)) == image, "cave image differs from ratings_cave"
    config = struct.unpack("<%df" % len(rc.SETTINGS),
                           g.read(rc.CAVE + rc.OFF_CFG, 4 * len(rc.SETTINGS)))
    assert all(abs(a - b) < 1e-6 for a, b in zip(config, rc.DEFAULTS)), config
    consts = struct.unpack("<4f", g.read(rc.CAVE + rc.OFF_PASS_MIN, 16))
    assert all(abs(a - b) < 1e-6 for a, b in zip(consts, (rc.PASS_MIN, 1.0, rc.PASS_LO, rc.PASS_HI)))
    assert g.read(SITE1, 8) == rc.patched_site(SITE1, rc.SITE1_BYTES), "site 1"
    assert g.read(SITE2, 8) == rc.patched_site(SITE2, rc.SITE2_BYTES), "site 2"
    assert len(writes) == 3, writes
    assert lines[-1].startswith("RESULT: installed."), lines[-1]
    restore(g, clean)

    lines, _, writes = install(g, set_setting(source, "WRITE", "false"))
    assert writes == [] and "WRITE = false" in lines[-1], lines
    restore(g, clean)

    lines, _, writes = install(g, set_setting(source, "RATINGS", "false"))
    assert writes == [] and "RATINGS = false" in lines[-1], lines
    restore(g, clean)

    lines, _, writes = install(g, set_setting(source, "PK_MISS_PENALTY", "9"))
    assert writes == [] and "PK_MISS_PENALTY must be between" in lines[-1], lines
    restore(g, clean)

    lines, _, writes = install(g, set_setting(source, "SOFT_CAP_START", "10.0"))
    assert writes == [] and "SOFT_CAP_START must be below RATING_MAX" in lines[-1], lines
    restore(g, clean)

    tm.poke(g, SITE1, bytes.fromhex("5789f1e8deadbeef"))
    lines, _, writes = install(g, source)
    assert writes == [] and "already modified" in lines[-1], lines
    restore(g, clean)

    tm.poke(g, SITE2, b"\x90" * 8)
    lines, _, writes = install(g, source)
    assert writes == [] and "does not hold what the module expects" in lines[-1], lines
    restore(g, clean)

    tm.poke(g, rc.CAVE, b"\x01" * len(image))
    lines, _, writes = install(g, source)
    assert writes == [] and "NOT EMPTY" in "\n".join(lines), lines
    restore(g, clean)

    assert all(g.read(a, len(d)) == d for a, d in clean), "state not restored"
    print("ok 2: install writes cave and both sites, refuses every bad state")


def team_addr(ms, team):
    return ms + team * 0x28E30


def player_addr(ms, team, slot):
    return team_addr(ms, team) + 0x3804 + slot * 0x12B0


def set_team_goals(g, ms, team, goals):
    # fcn_02f7c85b(5) -> fcn_02f7c76b(0, 5) sums offsets 0x1f4, 0x1fc, 0x1f8 (period dwords)
    g.write(team_addr(ms, team) + 0x1F4, struct.pack("<i", goals))


def set_stat(g, p, stat_id, value, period=0):
    g.write(p + 8 + stat_id * 0x24 + period * 4, struct.pack("<i", value))


def set_pos(g, p, pos):
    if 0 <= pos < 13:
        g.write(p + 0xFFC + pos * 4, struct.pack("<I", 90))


def set_minutes(g, p, start, end):
    g.write(p + 0xFEC, bytes([start, end]))


def test_cave():
    g = Game(sys.argv[1])
    clean = clean_bytes(g)
    source = open(MODULE, encoding="utf-8").read()
    lines, _, writes = install(g, source)
    assert writes

    ms_size = 0x3804 + 2 * 0x28E30 + 32 * 0x12B0 + 0x100
    ms = g.alloc(size=ms_size)
    session = ms - 0x317FC
    this = g.alloc(size=0xA244)
    g.write(this + 0xA240, struct.pack("<I", session & 0xFFFFFFFF))
    for team in (0, 1):
        for slot in range(32):
            g.write(player_addr(ms, team, slot) + 0xFEC, b"\xff\x00")

    # Team 0 wins 3-0 (clean sheet for Team 0 GK & DF; heavy concession for Team 1)
    set_team_goals(g, ms, 0, 3)
    set_team_goals(g, ms, 1, 0)

    cases = []
    # 1. Team 0 ST: 2G (1 PK) + 1A, 5 shots / 4 SOT, 24/20 pass, 2/3 dribble, 1/2 through, 1 offside, 1 foul
    p = player_addr(ms, 0, 0)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 12)
    set_stat(g, p, 0x00, 2)
    set_stat(g, p, 0x03, 1)
    set_stat(g, p, 0x0C, 1)
    set_stat(g, p, 0x04, 1)
    set_stat(g, p, 0x05, 5)
    set_stat(g, p, 0x09, 4)
    set_stat(g, p, 0x0D, 24)
    set_stat(g, p, 0x0E, 20)
    set_stat(g, p, 0x35, 3)
    set_stat(g, p, 0x36, 2)
    set_stat(g, p, 0x11, 2)
    set_stat(g, p, 0x12, 1)
    set_stat(g, p, 0x2C, 1)
    set_stat(g, p, 0x2B, 1)
    g.write(p + 0x1034, struct.pack("<f", 7.8))
    cases.append((p, rc.reference_rating(
        7.8, goals=2, pk_goals=1, pk_shots=1, assists=1, shots=5, sot=4,
        passes=24, passes_ok=20, dribbles_att=3, dribbles_ok=2,
        through_att=2, through_ok=1, offsides=1, foul=1,
        minutes=90, pos=12, my_goals=3, opp_goals=0)))

    # 2. Team 0 legendary match: 4G + 2A + 6/7 SOT + 30/32 pass + 5/5 dr + 3/3 thr -> soft-capped below 9.6!
    p = player_addr(ms, 0, 1)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 11)
    set_stat(g, p, 0x00, 4)
    set_stat(g, p, 0x04, 2)
    set_stat(g, p, 0x05, 7)
    set_stat(g, p, 0x09, 6)
    set_stat(g, p, 0x0D, 32)
    set_stat(g, p, 0x0E, 30)
    set_stat(g, p, 0x35, 5)
    set_stat(g, p, 0x36, 5)
    set_stat(g, p, 0x11, 3)
    set_stat(g, p, 0x12, 3)
    g.write(p + 0x1034, struct.pack("<f", 9.0))
    want_legend = rc.reference_rating(
        9.0, goals=4, assists=2, shots=7, sot=6, passes=32, passes_ok=30,
        dribbles_att=5, dribbles_ok=5, through_att=3, through_ok=3,
        minutes=90, pos=11, my_goals=3, opp_goals=0)
    assert want_legend < 9.6, want_legend
    cases.append((p, want_legend))

    # 3. Team 0 GK: clean sheet, 5 saves (3 inside box), 6/8 long passes, 18/22 total passes
    p = player_addr(ms, 0, 2)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 0)
    set_stat(g, p, 0x6E, 5)
    set_stat(g, p, 0x6F, 5)
    set_stat(g, p, 0x70, 3)
    set_stat(g, p, 0x0D, 22)
    set_stat(g, p, 0x0E, 18)
    set_stat(g, p, 0x13, 8)
    set_stat(g, p, 0x14, 6)
    g.write(p + 0x1034, struct.pack("<f", 6.8))
    cases.append((p, rc.reference_rating(
        6.8, inframe=5, save=5, save_box=3, passes=22, passes_ok=18,
        long_att=8, long_ok=6, minutes=90, pos=0, my_goals=3, opp_goals=0)))

    # 4. Team 0 CB: clean sheet, 4/5 tackles, 3 cuts, 5 clears, 45/50 pass
    p = player_addr(ms, 0, 3)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 1)
    set_stat(g, p, 0x25, 5)
    set_stat(g, p, 0x26, 4)
    set_stat(g, p, 0x3E, 3)
    set_stat(g, p, 0x2A, 5)
    set_stat(g, p, 0x0D, 50)
    set_stat(g, p, 0x0E, 45)
    g.write(p + 0x1034, struct.pack("<f", 6.5))
    cases.append((p, rc.reference_rating(
        6.5, tackles_att=5, tackles_ok=4, intercept=3, clear=5,
        passes=50, passes_ok=45, minutes=90, pos=1, my_goals=3, opp_goals=0)))

    # 5. Team 0 late cameo (<5 min): left untouched at 0.0 (NOT clamped up to 3.0!)
    p = player_addr(ms, 0, 4)
    set_minutes(g, p, 88, 90)
    set_pos(g, p, 12)
    set_stat(g, p, 0x2B, 1)
    g.write(p + 0x1034, struct.pack("<f", 0.0))
    cases.append((p, 0.0))

    # 6. Team 0 sub (30 min, 10 passes -> <45 min so NO win bonus / NO CS bonus)
    p = player_addr(ms, 0, 5)
    set_minutes(g, p, 60, 90)
    set_pos(g, p, 2)
    set_stat(g, p, 0x0D, 9)
    set_stat(g, p, 0x0E, 2)
    g.write(p + 0x1034, struct.pack("<f", 6.0))
    cases.append((p, rc.reference_rating(
        6.0, passes=9, passes_ok=2, minutes=30, pos=2, my_goals=3, opp_goals=0)))

    # 7. Team 1 LB: lost 0-3 (DF conceded penalty on 3 -> -(3-1)*0.10), own goal, missed PK, terrible passing (clamped -0.45)
    p = player_addr(ms, 1, 0)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 2)
    set_stat(g, p, 0x01, 1)
    set_stat(g, p, 0x0C, 1)
    set_stat(g, p, 0x0D, 20)
    set_stat(g, p, 0x0E, 4)
    set_stat(g, p, 0x2D, 1)
    g.write(p + 0x1034, struct.pack("<f", 5.2))
    cases.append((p, rc.reference_rating(
        5.2, own_goals=1, pk_shots=1, passes=20, passes_ok=4, yellows=1,
        minutes=90, pos=2, my_goals=0, opp_goals=3)))

    # 8. Team 1 GK: 6 in-frame, 3 saves (2 box) -> 3 conceded, loss 0-3
    p = player_addr(ms, 1, 1)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 0)
    set_stat(g, p, 0x6E, 6)
    set_stat(g, p, 0x6F, 3)
    set_stat(g, p, 0x70, 2)
    g.write(p + 0x1034, struct.pack("<f", 5.8))
    cases.append((p, rc.reference_rating(
        5.8, inframe=6, save=3, save_box=2, minutes=90, pos=0, my_goals=0, opp_goals=3)))

    # 9. Team 1 red-card disaster: clamped at RATING_MIN = 3.0
    p = player_addr(ms, 1, 2)
    set_minutes(g, p, 0, 60)
    set_pos(g, p, 4)
    set_stat(g, p, 0x2B, 4)
    set_stat(g, p, 0x2D, 2)
    set_stat(g, p, 0x2E, 1)
    g.write(p + 0x1034, struct.pack("<f", 4.5))
    cases.append((p, rc.reference_rating(
        4.5, foul=4, yellows=2, reds=1, minutes=60, pos=4, my_goals=0, opp_goals=3)))

    # 10. Did not play (+0xfec == 0xff): untouched even with stats
    p = player_addr(ms, 0, 10)
    set_stat(g, p, 0x00, 5)
    g.write(p + 0x1034, struct.pack("<f", 9.9))
    cases.append((p, 9.9))

    # 11. Period-1 (second half) stats summed properly
    p = player_addr(ms, 0, 11)
    set_minutes(g, p, 0, 90)
    set_pos(g, p, 8)
    set_stat(g, p, 0x00, 1, period=1)
    set_stat(g, p, 0x09, 1, period=1)
    set_stat(g, p, 0x05, 1, period=1)
    set_stat(g, p, 0x04, 1, period=0)
    g.write(p + 0x1034, struct.pack("<f", 7.0))
    cases.append((p, rc.reference_rating(
        7.0, goals=1, assists=1, shots=1, sot=1, minutes=90, pos=8, my_goals=3, opp_goals=0)))

    # Record initial vanilla ratings so second call simulates vanilla rewriting fresh.
    saved_vanilla = {p: g.read(p + 0x1034, 4) for p, _ in cases}
    calls = []

    def stub(gm, arg):
        calls.append(arg(0))
        for addr, raw in saved_vanilla.items():
            gm.write(addr + 0x1034, raw)
        return 0

    g.replace(CALL_FCN, stub)
    assert g.replaced[CALL_FCN][1] == 4

    esp0 = STACK + STACK_SIZE - 0x1000
    g.call(rc.CAVE + rc.CODE_OFF, args=(0x12345678,), ecx=this)
    assert g.mu.reg_read(UC_X86_REG_ESP) == esp0
    assert calls == [0x12345678]
    for p, want in cases:
        got = struct.unpack("<f", g.read(p + 0x1034, 4))[0]
        assert abs(got - want) < 1e-4, (hex(p), got, want)

    # Second call (both sites invoke cave): must NOT compound!
    g.call(rc.CAVE + rc.CODE_OFF, args=(0x87654321,), ecx=this)
    assert calls == [0x12345678, 0x87654321]
    for p, want in cases:
        got = struct.unpack("<f", g.read(p + 0x1034, 4))[0]
        assert abs(got - want) < 1e-4, ("second call", hex(p), got, want)

    # Missing session: nothing modified
    restore(g, clean)
    install(g, source)
    this2 = g.alloc(size=0xA244)
    g.write(this2 + 0xA240, struct.pack("<I", 0))
    p = player_addr(ms, 0, 0)
    g.write(p + 0x1034, struct.pack("<f", 7.5))
    g.replace(CALL_FCN, lambda gm, arg: 0)
    g.call(rc.CAVE + rc.CODE_OFF, args=(1,), ecx=this2)
    assert abs(struct.unpack("<f", g.read(p + 0x1034, 4))[0] - 7.5) < 1e-6

    # Changed weights: SOFT_CAP_K = 0 (linear), PK_MISS_PENALTY = 1.5
    restore(g, clean)
    src2 = set_setting(set_setting(source, "SOFT_CAP_K", "0"), "PK_MISS_PENALTY", "1.5")
    _, _, writes2 = install(g, src2)
    assert writes2
    cfg2 = list(rc.DEFAULTS)
    cfg2[rc.SETTINGS.index("SOFT_CAP_K")] = 0.0
    cfg2[rc.SETTINGS.index("PK_MISS_PENALTY")] = 1.5
    p_lin = player_addr(ms, 0, 1)  # monster game -> hits 10.0 without soft cap!
    p_pk = player_addr(ms, 1, 0)   # missed PK + OG
    g.write(p_lin + 0x1034, struct.pack("<f", 9.0))
    g.write(p_pk + 0x1034, struct.pack("<f", 5.2))
    g.replace(CALL_FCN, lambda gm, arg: 0)
    g.call(rc.CAVE + rc.CODE_OFF, args=(2,), ecx=this)
    want_lin = rc.reference_rating(
        9.0, goals=4, assists=2, shots=7, sot=6, passes=32, passes_ok=30,
        dribbles_att=5, dribbles_ok=5, through_att=3, through_ok=3,
        minutes=90, pos=11, my_goals=3, opp_goals=0, cfg=cfg2)
    want_pk = rc.reference_rating(
        5.2, own_goals=1, pk_shots=1, passes=20, passes_ok=4, yellows=1,
        minutes=90, pos=2, my_goals=0, opp_goals=3, cfg=cfg2)
    got_lin = struct.unpack("<f", g.read(p_lin + 0x1034, 4))[0]
    got_pk = struct.unpack("<f", g.read(p_pk + 0x1034, 4))[0]
    assert want_lin == 10.0 and abs(got_lin - 10.0) < 1e-4, (got_lin, want_lin)
    assert abs(got_pk - want_pk) < 1e-4, (got_pk, want_pk)

    restore(g, clean)
    print("ok 3: all v4 pluses/minuses, pass acc, result/CS, soft cap, <5m skip & non-compounding match")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if not os.path.exists(sys.argv[1]):
        sys.exit("no such file: %s" % sys.argv[1])
    test_generator()
    test_install()
    test_cave()
    print("all ok")


if __name__ == "__main__":
    main()
