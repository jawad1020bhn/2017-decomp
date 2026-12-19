"""Runs SeasonAwards.lua outside the game and then runs its cave in the Unicorn
CPU emulator.

    python3 test_awards.py <PES2017.exe>    needs: pip install lupa unicorn keystone-engine

Tests:
  1. The cave code: awards_cave.py assemble() matches its own CODE_HEX and the
     CODE_HEX that SeasonAwards.lua ships, the cave ends inside the .trace run
     of zeros (after MatchRatings.lua's cave at 0x03fc9774, before the function
     at 0x03fc9da0), the site still holds the game's prologue and the patched
     five bytes jump to the cave.
  2. The module's init on the emulator: with default settings the written cave
     is awards_cave.build_image() byte for byte (AWARDS and MIN_MATCHES are the
     settings), the site holds the computed rel32 to the cave, and the log ends
     in RESULT: installed. WRITE = false, AWARDS = false, an out-of-range
     MIN_MATCHES, a tampered site, a foreign site and a non-empty cave each
     write nothing.
  3. The cave itself: a synthetic user club, season match table and award
     process run through the cave and the vanilla fcn_03669c92 behind it. The
     squad members who played at least MIN_MATCHES matches are appended with
     the game's own score (mean of the per-match rating field), the merged
     vector is sorted with the game's own fcn_03667182 and vanilla stages the
     top three from the end of it - the added candidates compete exactly like
     the nominated ones. A member below MIN_MATCHES, an empty roster slot, the
     Coach class, AWARDS = false and an already-listed candidate each leave the
     vector alone.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import awards_cave as ac                                             # noqa: E402
import test_money as tm                                              # noqa: E402
from emu import Game                                                 # noqa: E402

MODULE = os.path.join(HERE, "SeasonAwards.lua")
SITE = ac.SITE
SITE6 = ac.SITE_BYTES
MATCH_BASE_OFF = ac.MODE_MATCHES
TODAY = 0x1F0C2017            # packed (u16 0x2017, kind byte 0x0c, byte 0x1f)
CLASS_COACH = 0x02101168


def set_setting(source, name, new):
    out, n = re.subn(r"^local %s = [^\n]+$" % name,
                     lambda m: "local %s = %s" % (name, new), source, flags=re.M)
    assert n == 1, name
    return out


def lua_code_hex(source):
    block = source.split("local CODE_HEX", 1)[1].split("local function hex", 1)[0]
    return "".join(re.findall(r'"([0-9a-f]+)"', block))


def test_generator():
    assembled = ac.assemble().hex()
    assert assembled == ac.CODE_HEX, "awards_cave assemble() != CODE_HEX"
    source = open(MODULE, encoding="utf-8").read()
    assert lua_code_hex(source) == ac.CODE_HEX, "SeasonAwards.lua CODE_HEX != awards_cave"
    assert ac.CAVE >= 0x03FC9774, "cave must stay after MatchRatings.lua's cave"
    assert ac.cave_end() < 0x03FC9DA0, "cave must end before the function at 0x03fc9da0"
    assert ac.GLOBAL_FACTOR == 0x024FEBBC, "v1 typo 0x024FBBC must stay fixed"
    assert ac.patched_site()[0] == 0xE9
    config = ac.config_image()
    assert struct.unpack("<I", config[ac.OFF_ENABLED:ac.OFF_ENABLED + 4])[0] == 1
    assert struct.unpack("<I", config[ac.OFF_MIN:ac.OFF_MIN + 4])[0] == 5
    assert struct.unpack("<I", config[ac.OFF_FLAGS:ac.OFF_FLAGS + 4])[0] == 0x0F
    assert struct.unpack("<I", config[ac.OFF_MIN_MINUTES:ac.OFF_MIN_MINUTES + 4])[0] == 15
    assert struct.unpack("<I", config[ac.OFF_GOAL_BONUS:ac.OFF_GOAL_BONUS + 4])[0] == 3
    assert struct.unpack("<f", config[ac.OFF_HALF:ac.OFF_HALF + 4])[0] == 0.5
    # the score arithmetic the cave runs, in Python
    assert ac.reference_score(400, 5) == 80
    assert ac.reference_score(450, 5) == 90
    assert ac.reference_score(5, 2) == 3                  # (int)(2.5 + 0.5)
    assert ac.reference_score(18, 4, factor=2.0) == 10    # round(4.5)=5 -> 5*2+0.5 -> 10
    # balanced stats: 80 + (10*3 + 5*2 + 1*1 - 2*1 - 1*5)/10 = 80 + 34/10 = 83
    assert ac.reference_score(400, 5, goals=10, assists=5, yellows=2, reds=1,
                              goal_bonus=3, assist_bonus=2, app_bonus=1,
                              yellow_pen=1, red_pen=5, max_bonus=12, max_score=110) == 83
    # bonus clamp + max_score clamp
    assert ac.reference_score(500, 5, goals=100, goal_bonus=5,
                              max_bonus=12, max_score=110) == 110
    assert ac.reference_passes(5, 5) and not ac.reference_passes(4, 5)
    print("ok 1: cave code matches the generator and the module, cave inside the zero run")


def restore(g, clean):
    for addr, data in clean:
        tm.poke(g, addr, data)


def test_install():
    exe = sys.argv[1]
    g = Game(exe)
    image = ac.build_image()
    clean = [(SITE, SITE6), (ac.CAVE, b"\0" * len(image))]
    source = open(MODULE, encoding="utf-8").read()

    # default settings: cave and the site, log says installed
    lines, reads, writes = tm.run(g, source)
    assert g.read(ac.CAVE, len(image)) == image, "cave image differs from awards_cave"
    enabled, minimum = struct.unpack("<II", g.read(ac.CAVE + ac.OFF_ENABLED, 8))
    assert (enabled, minimum) == (1, 5), (enabled, minimum)
    assert g.read(SITE, 6) == ac.patched_site() + b"\x1c", "the sixth prologue byte"
    assert g.read(SITE, 5) == ac.patched_site(), "site patch"
    assert len(writes) == 2, writes
    assert lines[-1].startswith("RESULT: installed."), lines[-1]
    restore(g, clean)

    # WRITE = false: checks only
    lines, reads, writes = tm.run(g, set_setting(source, "WRITE", "false"))
    assert writes == [] and "WRITE = false" in lines[-1], lines
    restore(g, clean)

    # AWARDS = false: nothing written
    lines, reads, writes = tm.run(g, set_setting(source, "AWARDS", "false"))
    assert writes == [] and "AWARDS = false" in lines[-1], lines
    restore(g, clean)

    # an out-of-range MIN_MATCHES or v2 setting / bad preset is refused
    for name, bad in (("MIN_MATCHES", "10000"), ("MIN_MINUTES", "121"),
                      ("GOAL_BONUS", "51"), ("MAX_SCORE", "49"),
                      ("PRESET", '"bogus"'), ("AWARD_UEFA", "1")):
        lines, reads, writes = tm.run(g, set_setting(source, name, bad))
        assert writes == [] and "RESULT: nothing written. Settings:" in lines[-1], (name, bad, lines)
        restore(g, clean)

    # preset "attackers" writes expected weights
    lines, reads, writes = tm.run(g, set_setting(source, "PRESET", '"attackers"'))
    assert writes and "SeasonAwards v2 [attackers]" in lines[-1], lines[-1]
    assert struct.unpack("<I", g.read(ac.CAVE + ac.OFF_GOAL_BONUS, 4))[0] == 5
    assert struct.unpack("<I", g.read(ac.CAVE + ac.OFF_MAX_SCORE, 4))[0] == 120
    restore(g, clean)

    # a tampered site (already a jmp): already modified
    tm.poke(g, SITE, ac.patched_site() + b"\x1c")
    lines, reads, writes = tm.run(g, source)
    assert writes == [] and "already modified" in lines[-1], lines
    restore(g, clean)

    # foreign code at the site: the plain mismatch message, still nothing written
    tm.poke(g, SITE, b"\x90" * 6)
    lines, reads, writes = tm.run(g, source)
    assert writes == [] and "does not hold what the module expects" in lines[-1], lines
    restore(g, clean)

    # a non-empty cave: nothing written
    tm.poke(g, ac.CAVE, b"\x01" * len(image))
    lines, reads, writes = tm.run(g, source)
    assert writes == [] and "NOT EMPTY" in "\n".join(lines), lines
    restore(g, clean)

    assert all(g.read(a, len(d)) == d for a, d in clean), "state not restored"
    print("ok 2: install writes the cave and the site, and refuses every bad state")


class World:
    """The synthetic club, match table, vector and award process of test 3."""

    def __init__(self, g):
        self.g = g
        base = g.alloc(size=0x100)
        self.mode = base + 0x100
        g.alloc(size=0x00F40100 - 0x100)          # the rest of the mode block
        # user club key at mode + 0xe4a528 / + 0xe4a52c
        self.club_key_season, self.club_key_id = 0x07E0, 0x5678
        g.write(self.mode + ac.MODE_CLUB_SEASON, struct.pack("<I", self.club_key_season))
        g.write(self.mode + ac.MODE_CLUB_ID, struct.pack("<I", self.club_key_id))
        # the user club record
        self.club = g.alloc(size=0x400)
        g.write(self.club + ac.CLUB_FLAG, struct.pack("<I", 0x80000000))
        self.roster = [(0x07E0, 1001), (0x07E0, 1002), (0x07E0, 1003), (0x07E0, 0)]
        g.write(self.club + ac.CLUB_SQUAD_N, struct.pack("<I", len(self.roster) << 9))
        for i, (season, pid) in enumerate(self.roster):
            g.write(self.club + ac.CLUB_SQUAD + i * 8, struct.pack("<II", season, pid))
        # five counted matches, bit30 set, kind 9, packed date below today
        for i in range(5):
            rec = self.match(i)
            g.write(rec + ac.MATCH_FLAGS, struct.pack("<I", 0x40000000))
            g.write(rec + ac.MATCH_DATE, struct.pack("<I", 0x05091010 + i))
        # (match index, player) -> the per-match rating field the cave sums
        self.presence = {}
        for i, rating in enumerate((70, 80, 90, 75, 85)):
            self.presence[(i, 1001)] = rating          # mean 80
        for i in range(5):
            self.presence[(i, 1002)] = 90              # mean 90
        for i in range(4):
            self.presence[(i, 1003)] = 60              # only 4 matches: below MIN_MATCHES
        self.slot_buf = g.alloc(size=16)
        # the award record and the process object: the class gate compares the
        # vtable pointer at [this] with the class's real vtable address, and the
        # getter/marker calls go through that vtable's entries
        self.record = g.alloc(size=200)
        self.vtable = ac.CLASS_WORLD
        self.vtable_restore = (self.vtable, g.read(self.vtable, 0x34))
        self.this = g.alloc(size=4)
        g.write(self.this, struct.pack("<I", self.vtable))
        self.getter = g.alloc(size=16)
        g.write(self.getter, b"\xb8" + struct.pack("<I", self.record) + b"\xc3")
        self.marker = g.alloc(size=16)
        g.write(self.marker, b"\xb8\x07\x00\x00\x00\xc2\x08\x00")   # return 7, ret 8
        g.write(self.vtable + 0x30, struct.pack("<I", self.getter))
        g.write(self.vtable + 0x14, struct.pack("<I", self.marker))
        g.write(self.vtable + 0x18, struct.pack("<I", self.marker))
        g.write(self.vtable + 0x2C, struct.pack("<I", self.getter))
        # the Coach class runs the same vanilla stager behind the cave, so its
        # vtable needs the same stubs
        self.coach_vtable_restore = (CLASS_COACH, g.read(CLASS_COACH, 0x34))
        g.write(CLASS_COACH + 0x30, struct.pack("<I", self.getter))
        g.write(CLASS_COACH + 0x14, struct.pack("<I", self.marker))
        g.write(CLASS_COACH + 0x18, struct.pack("<I", self.marker))
        g.write(CLASS_COACH + 0x2C, struct.pack("<I", self.getter))
        self.resolve_args = []
        self.mode_cell = g.alloc(size=0x40)       # the fake mode object of fcn_0381c0e5
        self._stubs()

    def match(self, i):
        return self.mode + MATCH_BASE_OFF + i * ac.MATCH_STRIDE

    def vector(self, elements, capacity=None):
        """elements: [(season, pid, score)]; a fresh std::vector of 16-byte entries."""
        n = len(elements)
        cap = n if capacity is None else capacity
        buf = self.g.alloc(size=max(cap, 1) * 16)
        for i, (season, pid, score) in enumerate(elements):
            self.g.write(buf + i * 16, struct.pack("<IiIi", season, pid, score, -1))
        vec = self.g.alloc(size=12)
        self.g.write(vec, struct.pack("<III", buf, buf + n * 16, buf + cap * 16))
        return vec, buf

    def contents(self, vec):
        begin, end, cap = struct.unpack("<III", self.g.read(vec, 12))
        return [struct.unpack("<IiIi", self.g.read(begin + i * 16, 16))
                for i in range((end - begin) // 16)], cap - begin

    def staged(self):
        out = []
        for off in (0x38, 0x48, 0x58):
            season, pid = struct.unpack("<Ii", self.g.read(self.record + off, 8))
            out.append((season, pid))
        return out

    def clear_record(self):
        tm.poke(self.g, self.record, b"\0" * 200)

    def _stubs(self):
        g = self.g
        mode, club, world = self.mode, self.club, self
        mode_cell = self.mode_cell

        def fcn_mode(gm, arg):
            # the real function returns an object whose +0x30 field is the mode
            gm.write(mode_cell + 0x30, struct.pack("<I", mode))
            return mode_cell

        def fcn_resolve(gm, arg):
            world.resolve_args.append((arg(0), arg(1)))
            return club

        def fcn_today(gm, arg):
            gm.write(arg(0), struct.pack("<I", TODAY))
            return 0

        def fcn_config(gm, arg):
            gm.write(arg(1), struct.pack("<I", 4))  # >= 4 -> factor 1.0
            return 0

        def fcn_in_match(gm, arg):
            season, pid = struct.unpack("<Ii", gm.read(arg(0), 8))
            rec = gm.reg("ecx")
            idx = (rec - (mode + MATCH_BASE_OFF)) // ac.MATCH_STRIDE
            return 1 if (idx, pid) in world.presence else 0

        def fcn_slot(gm, arg):
            season, pid = struct.unpack("<Ii", gm.read(arg(0), 8))
            rec = gm.reg("ecx")
            idx = (rec - (mode + MATCH_BASE_OFF)) // ac.MATCH_STRIDE
            entry = world.presence[(idx, pid)]
            if isinstance(entry, tuple):
                rating, mins, goals, assists, yellows, reds = entry
            else:
                rating, mins, goals, assists, yellows, reds = entry, 90, 0, 0, 0, 0
            word = (mins & 0x7F) | ((rating & 0x7F) << 7) | ((reds & 1) << 18) | ((yellows & 3) << 19)
            gm.write(world.slot_buf + ac.SLOT_GOALS, struct.pack("<BB", goals & 0xFF, assists & 0xFF))
            gm.write(world.slot_buf + ac.SLOT_RATING, struct.pack("<I", word))
            return world.slot_buf

        def fcn_grow(gm, arg):
            vec = gm.reg("ecx")
            begin, end, cap = struct.unpack("<III", gm.read(vec, 12))
            newcap = arg(0)
            count = (end - begin) // 16
            assert newcap >= count + 1, (newcap, count)
            new = gm.alloc(size=newcap * 16)
            if count:
                gm.write(new, gm.read(begin, end - begin))
            gm.write(vec, struct.pack("<III", new, new + count * 16, new + newcap * 16))
            return 0

        g.replace(ac.FCN_MODE, fcn_mode)
        g.replace(ac.FCN_RESOLVE, fcn_resolve)
        g.replace(ac.FCN_TODAY, fcn_today)
        g.replace(ac.FCN_CONFIG, fcn_config)
        g.replace(ac.FCN_COMPETITION, lambda gm, arg: 0)
        g.replace(ac.FCN_DAYDIFF, lambda gm, arg: 10)
        g.replace(ac.FCN_IN_MATCH, fcn_in_match)
        g.replace(ac.FCN_SLOT, fcn_slot)
        g.replace(ac.FCN_GROW, fcn_grow)
        g.replace(0x035F77E4, lambda gm, arg: 0)    # the stager's record check
        g.replace(0x03808865, lambda gm, arg: 0)    # skips the user-club bonus block
        g.replace(0x03855998, lambda gm, arg: 0)    # the sorter's tie-break


def pipeline_staged(elements):
    """The vanilla rules the test expects: descending selection sort by score,
    then up to three elements popped from the end into the staged slots."""
    a = list(elements)
    for i in range(len(a)):
        for j in range(i + 1, len(a)):
            if a[i][2] < a[j][2]:
                a[i], a[j] = a[j], a[i]
    staged = []
    while a and len(staged) < 3:
        season, pid, _score = a.pop()               # pop from the end
        staged.append((season, pid))
    return staged


def test_cave():
    exe = sys.argv[1]
    g = Game(exe)
    image = ac.build_image()
    clean = [(SITE, SITE6), (ac.CAVE, b"\0" * len(image)),
             (0x24FEBE4, g.read(0x24FEBE4, 4))]
    source = open(MODULE, encoding="utf-8").read()
    lines, reads, writes = tm.run(g, source)
    assert writes, "the install must patch the cave before it runs"
    g.write(0x24FEBE4, b"\0" * 4)                   # the stager's "empty holder" global

    world = World(g)
    clean.append(world.vtable_restore)
    clean.append(world.coach_vtable_restore)

    def run_cave(vec, this):
        world.clear_record()
        return g.call(ac.CAVE + ac.CODE_OFF, args=(vec, 0), ecx=this)

    # --- 1: two nominated candidates + two squad members above MIN_MATCHES ---
    # Default "balanced" preset gives (5 // 5) * APP_BONUS(1) / 10 = 0 bonus on 5 clean 0G/0A games,
    # keeping exact base scores 80 and 90.
    vec, _buf = world.vector([(0x07E0, 7777, 55), (0x07E0, 8888, 50)], capacity=2)
    run_cave(vec, world.this)
    adds = struct.unpack("<I", g.read(ac.CAVE + ac.OFF_ADDS, 4))[0]
    assert adds == 2, adds                       # 1001 (mean 80) and 1002 (90); 1003 too few
    merged, room = world.contents(vec)
    # vanilla staging popped the three worst of the four sorted candidates into
    # the record, so only the best one is left in the vector
    assert [(s, p, sc) for s, p, sc, _t in merged] == [(0x07E0, 1002, 90)], merged
    assert room > 32, "the vector must have grown for the two additions"
    want = pipeline_staged([(0x07E0, 7777, 55), (0x07E0, 8888, 50),
                            (0x07E0, 1001, 80), (0x07E0, 1002, 90)])
    assert world.staged() == want, (world.staged(), want)
    # the marker bytes came from the synthetic vtable (return 7)
    assert g.read(world.record + 0x44, 1) == b"\x07"
    assert g.read(world.record + 0x54, 1) == b"\x07"
    assert g.read(world.record + 0x64, 1) == b"\x07"
    assert world.resolve_args, "the cave must resolve the user club"
    assert world.resolve_args[0] == (world.club_key_season, world.club_key_id)

    # --- 1b: v2 bugfix check (C_ADDS resets per call) + per-award flag gating ---
    uefa_restore = (ac.CLASS_UEFA, g.read(ac.CLASS_UEFA, 0x34))
    clean.append(uefa_restore)
    for off in (0x30, 0x2C):
        g.write(ac.CLASS_UEFA + off, struct.pack("<I", world.getter))
    for off in (0x14, 0x18):
        g.write(ac.CLASS_UEFA + off, struct.pack("<I", world.marker))
    uefa = g.alloc(size=4)
    g.write(uefa, struct.pack("<I", ac.CLASS_UEFA))
    vec_u, _ = world.vector([(0x07E0, 7777, 55), (0x07E0, 8888, 50)], capacity=8)
    run_cave(vec_u, uefa)
    assert struct.unpack("<I", g.read(ac.CAVE + ac.OFF_ADDS, 4))[0] == 2, "C_ADDS must reset for UEFA"
    # Turning off FLAG_UEFA skips UEFA cleanly
    g.write(ac.CAVE + ac.OFF_FLAGS, struct.pack("<I", ac.FLAG_WORLD))
    vec_u2, _ = world.vector([(0x07E0, 7777, 55), (0x07E0, 8888, 50), (0x07E0, 6666, 45)], capacity=8)
    run_cave(vec_u2, uefa)
    assert struct.unpack("<I", g.read(ac.CAVE + ac.OFF_ADDS, 4))[0] == 0
    g.write(ac.CAVE + ac.OFF_FLAGS, struct.pack("<I", ac.DEFAULT_FLAGS))

    # --- 1c: v2 real G/A/card bonuses + MIN_MINUTES cameo exclusion ---
    saved_presence = dict(world.presence)
    for i in range(5):
        # 1001: 90 min, rating 80, 2G 1A per game => 10G 5A (0YC, 0RC) -> 80 + (30+10+1)//10 = 84
        world.presence[(i, 1001)] = (80, 90, 2, 1, 0, 0)
        # 1002: 90 min, rating 90, 0G 0A, 1Y 1R per game => 5Y 5R -> 90 + (1-5-25)/10 = 90 - 2 = 88
        world.presence[(i, 1002)] = (90, 90, 0, 0, 1, 1)
    # 1003: 5 appearances but one is a 5-min cameo -> only 4 counted (< MIN_MATCHES=5)
    world.presence[(4, 1003)] = (99, 5, 5, 5, 0, 0)
    vec_s, _ = world.vector([(0x07E0, 7777, 55)], capacity=8)
    run_cave(vec_s, world.this)
    merged_s, _ = world.contents(vec_s)
    # Wait: 3 candidates popped into staged; top 1 stays? Here 7777 + 1001 + 1002 = 3 total -> staged!
    assert world.staged() == [(0x07E0, 7777), (0x07E0, 1001), (0x07E0, 1002)], world.staged()
    # Now add a 2nd nominee so 1002 (88) stays and check 1001 (84) beats 83 nominee
    vec_s2, _ = world.vector([(0x07E0, 7777, 83), (0x07E0, 8888, 50)], capacity=8)
    run_cave(vec_s2, world.this)
    assert world.staged() == [(0x07E0, 8888), (0x07E0, 7777), (0x07E0, 1001)], world.staged()
    world.presence = saved_presence

    # --- 2: AWARDS = false (cave data switched off): nothing is added ---
    # three nominated candidates so the vanilla count<3 fill path stays out
    g.write(ac.CAVE + ac.OFF_ENABLED, struct.pack("<I", 0))
    g.write(ac.CAVE + ac.OFF_ADDS, struct.pack("<I", 0))
    supplied2 = [(0x07E0, 7777, 55), (0x07E0, 8888, 50), (0x07E0, 6666, 45)]
    vec2, _buf2 = world.vector(supplied2, capacity=8)
    run_cave(vec2, world.this)
    assert struct.unpack("<I", g.read(ac.CAVE + ac.OFF_ADDS, 4))[0] == 0
    assert world.staged() == pipeline_staged(supplied2), world.staged()
    g.write(ac.CAVE + ac.OFF_ENABLED, struct.pack("<I", 1))

    # --- 3: the Coach class passes through ---
    coach = g.alloc(size=4)
    g.write(coach, struct.pack("<I", CLASS_COACH))
    supplied3 = [(0x07E0, 7777, 55), (0x07E0, 8888, 50), (0x07E0, 6666, 45)]
    vec3, _buf3 = world.vector(supplied3, capacity=8)
    g.write(ac.CAVE + ac.OFF_ADDS, struct.pack("<I", 0))
    run_cave(vec3, coach)
    assert struct.unpack("<I", g.read(ac.CAVE + ac.OFF_ADDS, 4))[0] == 0
    assert world.staged() == pipeline_staged(supplied3), world.staged()

    # --- 4: a squad member already nominated is not added twice ---
    vec4, _buf4 = world.vector([(0x07E0, 1001, 70), (0x07E0, 7777, 55)], capacity=8)
    run_cave(vec4, world.this)
    adds4 = struct.unpack("<I", g.read(ac.CAVE + ac.OFF_ADDS, 4))[0]
    assert adds4 == 1, adds4                     # only player 1002
    merged4, _room4 = world.contents(vec4)
    assert merged4 == [], merged4                # staging consumed all three
    assert world.staged() == pipeline_staged(
        [(0x07E0, 1001, 70), (0x07E0, 7777, 55), (0x07E0, 1002, 90)]), world.staged()

    restore(g, clean)
    print("ok 3: the cave widens the player-award candidates only, scores them the vanilla "
          "way and leaves every pass-through case alone")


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
