"""Runs MatchRatings.lua outside the game and then runs its cave in the Unicorn
CPU emulator.

    python3 test_ratings.py <PES2017.exe>    needs: pip install lupa unicorn keystone-engine

Tests:
  1. The cave code: ratings_cave.py assemble() matches its own CODE_HEX and the
     CODE_HEX that MatchRatings.lua ships, and the cave ends inside the .trace
     run of zeros (after MLMoney.lua's keys, before SeasonAwards.lua's cave at
     0x03fc9780 and the function at 0x03fc9da0).
  2. The module's init on the emulator: with default settings the written cave
     is ratings_cave.build_image() byte for byte (the fifteen config floats are
     the settings), both call sites hold the computed rel32 to the cave, and the
     log ends in RESULT: installed. WRITE = false, a tampered site and a non-empty
     cave each write nothing.
  3. The cave itself: the original fcn_03064aa1 is replaced by a stub that only
     counts, synthetic match player objects are laid out the way fcn_02f7dee2
     puts them, and after one run the float at +0x1034 of every played player
     equals ratings_cave.reference_rating() - goals, assists, yellow and red
     cases, cases for shots on target, through balls, tackles, interceptions,
     clearances, saves, dribbles, fouls and a goalkeeper's goals conceded
     (in-frame faced minus saves), both clamps, a did-not-play player
     (+0xfec == -1), a zeroed slot and a missing session left alone - with the
     stack balanced and the run back at the caller's return address. A second
     run with one weight changed drives the delta from the config floats.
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
from emu import Game, RETURN, STACK, STACK_SIZE                      # noqa: E402
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP         # noqa: E402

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
    assert rc.CAVE + rc.DATA_SIZE + len(rc.CODE_HEX) // 2 == rc.cave_end() < 0x03FC9DA0
    assert rc.cave_end() > 0x03FC943F, "cave must stay after MLMoney.lua's keys"
    assert rc.cave_end() <= 0x03FC9780, "cave must stay clear of SeasonAwards.lua"
    for site, want in ((SITE1, rc.SITE1_BYTES), (SITE2, rc.SITE2_BYTES)):
        assert rc.patched_site(site, want)[3] == 0xE8
    print("ok 1: cave code matches the generator and the module, cave inside the zero run")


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
    exe = sys.argv[1]
    g = Game(exe)
    clean = clean_bytes(g)
    source = open(MODULE, encoding="utf-8").read()
    image = rc.build_image()

    # default settings: cave and both sites, log says installed
    lines, reads, writes = install(g, source)
    assert g.read(rc.CAVE, len(image)) == image, "cave image differs from ratings_cave"
    config = struct.unpack("<15f", g.read(rc.CAVE + rc.OFF_GOAL, 60))
    assert all(abs(a - b) < 1e-6 for a, b in zip(config, rc.DEFAULTS)), config
    assert g.read(SITE1, 8) == rc.patched_site(SITE1, rc.SITE1_BYTES), "site 1"
    assert g.read(SITE2, 8) == rc.patched_site(SITE2, rc.SITE2_BYTES), "site 2"
    assert len(writes) == 3, writes
    assert lines[-1].startswith("RESULT: installed."), lines[-1]
    restore(g, clean)

    # WRITE = false: checks only
    lines, reads, writes = install(g, set_setting(source, "WRITE", "false"))
    assert writes == [] and "WRITE = false" in lines[-1], lines
    restore(g, clean)

    # an out-of-range weight is refused
    lines, reads, writes = install(g, set_setting(source, "FOUL_PENALTY", "9"))
    assert writes == [] and "FOUL_PENALTY must be between" in lines[-1], lines
    restore(g, clean)

    # a tampered site (still starting with 57 89 f1 e8): already modified
    tm.poke(g, SITE1, bytes.fromhex("5789f1e8deadbeef"))
    lines, reads, writes = install(g, source)
    assert writes == [] and "already modified" in lines[-1], lines
    restore(g, clean)

    # foreign code at a site: the plain mismatch message, still nothing written
    tm.poke(g, SITE2, b"\x90" * 8)
    lines, reads, writes = install(g, source)
    assert writes == [] and "does not hold what the module expects" in lines[-1], lines
    restore(g, clean)

    # a non-empty cave: nothing written
    tm.poke(g, rc.CAVE, b"\x01" * len(image))
    lines, reads, writes = install(g, source)
    assert writes == [] and "NOT EMPTY" in "\n".join(lines), lines
    restore(g, clean)

    assert all(g.read(a, len(d)) == d for a, d in clean), "state not restored"
    print("ok 2: install writes the cave and both sites, and refuses every bad state")


def player_addr(ms, team, slot):
    return ms + 0x3804 + team * 0x28E30 + slot * 0x12B0


def set_stat(g, p, stat_id, value, period=0):
    g.write(p + 8 + stat_id * 0x24 + period * 4, struct.pack("<i", value))


def test_cave():
    exe = sys.argv[1]
    g = Game(exe)
    clean = clean_bytes(g)
    source = open(MODULE, encoding="utf-8").read()
    lines, reads, writes = install(g, source)
    assert writes, "the install must patch the cave before it runs"

    # analysis object -> session -> match_state = session + 0x317fc
    ms_size = 0x3804 + 2 * 0x28E30 + 32 * 0x12B0 + 0x100
    ms = g.alloc(size=ms_size)
    session = ms - 0x317FC                       # only the arithmetic is used
    this = g.alloc(size=0xA244)
    g.write(this + 0xA240, struct.pack("<I", session & 0xFFFFFFFF))
    for team in (0, 1):
        for slot in range(32):
            g.write(player_addr(ms, team, slot) + 0xFEC, b"\xff")

    cases = []
    # played, 2 goals + 1 assist + 1 yellow + stats across the new criteria
    p = player_addr(ms, 0, 0)
    g.write(p + 0xFEC, b"\x00")
    set_stat(g, p, 0x00, 2)
    set_stat(g, p, 0x04, 1)
    set_stat(g, p, 0x09, 3)                        # shots on target
    set_stat(g, p, 0x12, 1)                        # completed through balls
    set_stat(g, p, 0x2B, 2)                        # fouls committed
    set_stat(g, p, 0x2D, 1)
    g.write(p + 0x1034, struct.pack("<f", 7.5))
    cases.append((p, rc.reference_rating(7.5, 2, 1, 1, 0,
                                         shots=3, through=1, foul=2)))
    # a defender/keeper mix: tackles, interceptions, clearances, saves, dribbles
    p = player_addr(ms, 1, 5)
    g.write(p + 0xFEC, b"\x2d")
    set_stat(g, p, 0x26, 4)                        # tackles won
    set_stat(g, p, 0x3E, 2)                        # passes cut
    set_stat(g, p, 0x2A, 5)                        # clearances
    set_stat(g, p, 0x6F, 3)                        # saves
    set_stat(g, p, 0x36, 1)                        # dribble beaten
    g.write(p + 0x1034, struct.pack("<f", 4.0))
    cases.append((p, rc.reference_rating(4.0, tackle=4, intercept=2, clear=5,
                                         save=3, dribble=1)))
    # a goalkeeper: five on frame, three saved -> two goals conceded
    p = player_addr(ms, 0, 9)
    g.write(p + 0xFEC, b"\x10")
    set_stat(g, p, 0x6E, 5)                        # in-frame shots faced
    set_stat(g, p, 0x6F, 3)                        # saves
    g.write(p + 0x1034, struct.pack("<f", 6.5))
    cases.append((p, rc.reference_rating(6.5, save=3, inframe=5)))
    # played, no stats: unchanged
    p = player_addr(ms, 1, 6)
    g.write(p + 0xFEC, b"\x2d")
    g.write(p + 0x1034, struct.pack("<f", 3.0))
    cases.append((p, rc.reference_rating(3.0)))
    # did not play: stats and rating stay as they are
    p = player_addr(ms, 0, 1)
    set_stat(g, p, 0x00, 5)
    g.write(p + 0x1034, struct.pack("<f", 9.9))
    cases.append((p, 9.9))
    # clamped at the top: 9.9 + 3 * 0.6 + 4 * 0.2 -> 10.0
    p = player_addr(ms, 1, 10)
    g.write(p + 0xFEC, b"\x5a")
    set_stat(g, p, 0x00, 3)
    set_stat(g, p, 0x09, 4)
    g.write(p + 0x1034, struct.pack("<f", 9.9))
    cases.append((p, rc.reference_rating(9.9, 3, 0, 0, 0, shots=4)))
    # clamped at the bottom: 0.2 - 0.3 - 1.0 - 0.1 -> 0.0
    p = player_addr(ms, 0, 31)
    g.write(p + 0xFEC, b"\x10")
    set_stat(g, p, 0x2B, 1)
    set_stat(g, p, 0x2D, 1)
    set_stat(g, p, 0x2E, 1)
    g.write(p + 0x1034, struct.pack("<f", 0.2))
    cases.append((p, rc.reference_rating(0.2, 0, 0, 1, 1, foul=1)))
    # a zeroed slot: played (start minute 0), no stats, rating 0 -> still 0
    p = player_addr(ms, 1, 20)
    g.write(p + 0xFEC, b"\x00")
    cases.append((p, 0.0))
    # a red card on a second yellow, goals over both halves (period 1)
    p = player_addr(ms, 1, 31)
    g.write(p + 0xFEC, b"\x00")
    set_stat(g, p, 0x00, 1, period=1)
    set_stat(g, p, 0x2D, 2)
    set_stat(g, p, 0x2E, 1)
    g.write(p + 0x1034, struct.pack("<f", 5.0))
    cases.append((p, rc.reference_rating(5.0, 1, 0, 2, 1)))

    calls = []
    g.replace(CALL_FCN, lambda gm, arg: (calls.append(arg(0)), 0)[1])
    assert g.replaced[CALL_FCN][1] == 4, "the stub must clean the stack like ret 4"

    esp0 = STACK + STACK_SIZE - 0x1000
    eax = g.call(rc.CAVE + rc.CODE_OFF, args=(0x12345678,), ecx=this)
    assert g.mu.reg_read(UC_X86_REG_ESP) == esp0, "the cave must consume exactly ret+arg"
    assert calls == [0x12345678], "vanilla fcn_03064aa1 must run first, once"
    for p, want in cases:
        got = struct.unpack("<f", g.read(p + 0x1034, 4))[0]
        assert abs(got - want) < 1e-5, (hex(p), got, want)

    # without a session nothing is touched
    restore(g, clean)
    lines, reads, writes = install(g, source)
    this2 = g.alloc(size=0xA244)
    g.write(this2 + 0xA240, struct.pack("<I", 0))
    p = player_addr(ms, 0, 0)
    g.write(p + 0xFEC, b"\x00")
    set_stat(g, p, 0x00, 2)
    g.write(p + 0x1034, struct.pack("<f", 7.5))
    g.replace(CALL_FCN, lambda gm, arg: 0)
    g.call(rc.CAVE + rc.CODE_OFF, args=(1,), ecx=this2)
    got = struct.unpack("<f", g.read(p + 0x1034, 4))[0]
    assert abs(got - 7.5) < 1e-6, got

    # a changed weight drives the delta: SHOT_BONUS = 0.5 for a fresh player
    restore(g, clean)
    lines, reads, writes = install(g, set_setting(source, "SHOT_BONUS", "0.5"))
    assert writes, "the changed setting must still install"
    cfg = list(rc.DEFAULTS)
    cfg[rc.SETTINGS.index("SHOT_BONUS")] = 0.5
    p = player_addr(ms, 0, 7)
    g.write(p + 0xFEC, b"\x00")
    set_stat(g, p, 0x09, 4)
    set_stat(g, p, 0x2B, 2)
    g.write(p + 0x1034, struct.pack("<f", 6.0))
    g.replace(CALL_FCN, lambda gm, arg: 0)
    g.call(rc.CAVE + rc.CODE_OFF, args=(2,), ecx=this)
    want = rc.reference_rating(6.0, shots=4, foul=2, cfg=cfg)
    got = struct.unpack("<f", g.read(p + 0x1034, 4))[0]
    assert abs(got - want) < 1e-5, (got, want)

    restore(g, clean)
    print("ok 3: the cave adjusts the played players only, clamped, vanilla first")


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
