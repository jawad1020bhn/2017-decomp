"""Runs MLRanking.lua outside the game and then runs its cave in the Unicorn
CPU emulator.

    python3 test_ranking.py <PES2017.exe>    needs: pip install lupa unicorn keystone-engine

Tests:
  1. The cave code: ranking_cave.assemble() matches its own CODE_HEX and the
     CODE_HEX that MLRanking.lua ships, the cave sits inside the .xcode run of
     zeros at [0x047d3a43, 0x047d3e00), the site still holds the game's call
     to fcn_03673ef9 and the patched five bytes jump to the cave, and the
     config image is SCALE + FORM + a zeroed TODAY scratch.
  2. The module's init on the emulator: with default settings the written cave
     is ranking_cave.build_image() byte for byte (WRITE, SCALE and FORM are
     the settings), the site holds the computed rel32 to the cave, and the log
     ends in RESULT: installed. WRITE = false, a tampered site, a foreign site,
     a non-empty cave, an out-of-range SCALE and a non-boolean FORM each write
     nothing; a correct patch already in place is reported as already
     installed.
  3. The cave itself: a synthetic ranking table and season match table run
     through the cave; every club's points2 matches ranking_cave.update()
     (the reference model), the event-add branch at +0xc re-derives from
     points2 when the game has already added its credit, points2 = base when
     it has not (including the 0xffff marker team), SCALE = 0 changes nothing,
     the base at +8 is never written, and the vanilla sorter (stubbed with its
     own documented behaviour) rewrites the places in points2 order.
  4. Form: fixtures dated two-plus years before today contribute their points
     halved per year (hand-computed with SCALE = 100, and against the
     reference), FORM = false keeps full weight, and a fixture with no date
     or a zeroed today counts full weight. The cave reads today's date from
     fcn_038ae451 (stubbed to a fixed day) into its TODAY scratch.
  5. Levels: the cave calls the game's own band pass fcn_036720d7 exactly
     once per run, after the sorter - the order the career-setup builder
     uses - so the levels follow the new places.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import ranking_cave as rc                                      # noqa: E402
import test_money as tm                                         # noqa: E402
import emu as emu_mod                                           # noqa: E402
from emu import Game                                            # noqa: E402

MODULE = os.path.join(HERE, "MLRanking.lua")
SITE = rc.SITE
SITE6 = rc.SITE_BYTES
MODE_OBJ = rc.MODE_OBJ
MODE_OFF = rc.MODE_OFF
OFF_COUNT = rc.OFF_COUNT
OFF_ROWS = rc.OFF_ROWS
OFF_MATCHES = rc.OFF_MATCHES
ROW = rc.ROW
MATCH = rc.MATCH
MATCHES = rc.MATCHES
TODAY = (2026, 6, 15)            # the fixed day the today stub returns


def set_setting(source, name, new):
    out, n = re.subn(r"^local %s = [^\n]+$" % name,
                     lambda m: "local %s = %s" % (name, new), source, flags=re.M)
    assert n == 1, name
    return out


def lua_code_hex(source):
    block = source.split("local CODE_HEX", 1)[1].split("local function hex", 1)[0]
    return "".join(re.findall(r'"([0-9a-f]+)"', block))


def installed(lines):
    results = tm.results(lines)
    assert len(results) == 1, results
    assert results[0].startswith("RESULT: installed"), results
    return results[0]


def test_generator():
    assembled = rc.assemble().hex()
    assert assembled == rc.CODE_HEX, "ranking_cave assemble() != CODE_HEX"
    source = open(MODULE, encoding="utf-8").read()
    assert lua_code_hex(source) == rc.CODE_HEX, "MLRanking.lua CODE_HEX != ranking_cave"
    # The cave must sit in zeros of an executable section of the real file --
    # checked here because only the file says which runs are still free. The
    # emulator's section table carries the image base the game loads at, so
    # its virtual addresses are the ones the cave constants use.
    assert rc.cave_end() <= rc.CAVE_END, "cave does not fit its zero run"
    image = rc.config_image() + bytes(rc.build_code())
    with open(sys.argv[1], "rb") as fh:
        blob = fh.read()
    for name, v, f, s in emu_mod.SECTIONS:
        if v <= rc.CAVE and rc.CAVE + len(image) <= v + s:
            assert name in (".code", ".trace", ".xcode", ".xtext"), name
            foff = f + (rc.CAVE - v)
            assert blob[foff:foff + len(image)] == b"\0" * len(image), \
                "cave must still be zeros in the file"
            break
    else:
        raise AssertionError("cave outside every section of the file")
    assert rc.patched_site()[0] == 0xE8
    config = rc.config_image()
    assert struct.unpack("<I", config[:4])[0] == rc.DEFAULT_SCALE
    assert struct.unpack("<I", config[4:8])[0] == 1, "FORM defaults on"
    assert config[8:12] == b"\0" * 4, "TODAY scratch starts zeroed"
    # the site in the real exe is the game's own call to fcn_03673ef9
    exe = sys.argv[1]
    data = open(exe, "rb").read()
    sys.path.insert(0, os.path.join(HERE, "..", "tools"))
    import layout
    off = layout.off(SITE)
    assert data[off:off + 5] == SITE6, data[off:off + 5].hex()
    rel = struct.unpack("<i", SITE6[1:5])[0]
    assert SITE + 5 + rel == rc.FCN_SORT, hex(SITE + 5 + rel)
    print("ok 1: generator, Lua CODE_HEX and the real site all agree")


def fresh_game():
    return Game(sys.argv[1])


def test_module():
    exe = sys.argv[1]
    source = open(MODULE, encoding="utf-8").read()
    game, clean = fresh_game(), []
    image = rc.build_image()
    pristine_site = game.read(SITE, 5)
    clean.append((SITE, pristine_site))
    clean.append((rc.CAVE, game.read(rc.CAVE, rc.CODE_OFF)))
    clean.append((rc.CODE_ADDR, game.read(rc.CODE_ADDR, len(image) - rc.CODE_OFF)))

    def restore():
        for address, data in clean:
            game.write(address, data)

    # 1. The default settings install: cave first, then the site.
    lines, _, writes = tm.run(game, source)
    result = installed(lines)
    assert "SCALE=%d" % rc.DEFAULT_SCALE in result, result
    assert "FORM=true" in result, result
    assert "MLRanking v2 [realistic]" in result, result
    assert writes == [(rc.CAVE, rc.CODE_OFF), (rc.CODE_ADDR, len(image) - rc.CODE_OFF), (SITE, 5)], writes
    assert game.read(rc.CAVE, rc.CODE_OFF) == image[:rc.CODE_OFF]
    assert game.read(rc.CODE_ADDR, len(image) - rc.CODE_OFF) == image[rc.CODE_OFF:]
    assert game.read(SITE, 5) == rc.patched_site(), game.read(SITE, 5).hex()

    # 2. WRITE = false: every check, no writes.
    restore()
    lines, _, writes = tm.run(game, set_setting(source, "WRITE", "false"))
    assert not writes, writes
    assert tm.results(lines)[0].startswith("RESULT: nothing written (WRITE = false)"), lines[-1]

    # 3. A tampered site writes nothing.
    restore()
    game.write(SITE, b"\xe8\x00\x00\x00\x00")
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "does not hold what the module expects" in tm.results(lines)[0]
    restore()

    # 4. A foreign site (not a call) writes nothing.
    restore()
    game.write(SITE, b"\x90\x90\x90\x90\x90")
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "does not hold what the module expects" in tm.results(lines)[0]
    restore()

    # 5. A non-empty cave writes nothing.
    restore()
    game.write(rc.CAVE, b"\xcc" * len(image))
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "does not hold what the module expects" in tm.results(lines)[0]
    restore()

    # 6. SCALE out of range: settings fault, no writes.
    restore()
    lines, _, writes = tm.run(game, set_setting(source, "SCALE", "-1"))
    assert not writes, writes
    assert tm.results(lines)[0].startswith("RESULT: nothing written. Settings:"), lines[-1]

    # 6b. FORM not a boolean + v2 preset/range validation: no writes.
    for sname, sbad in (("FORM", "1"), ("PRESET", '"bogus"'),
                        ("FULL_YEARS", "11"), ("LOSS_PTS", "-501"),
                        ("AWAY_BONUS", "101"), ("KO_FINAL", "401"),
                        ("MAX_DELTA", "10001")):
        restore()
        lines, _, writes = tm.run(game, set_setting(source, sname, sbad))
        assert not writes, (sname, sbad, writes)
        assert tm.results(lines)[0].startswith("RESULT: nothing written. Settings:"), (sname, sbad, lines[-1])

    # 7. The correct patch already in place: already installed, no writes.
    restore()
    game.write(SITE, rc.patched_site())
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "already installed" in tm.results(lines)[0], lines[-1]
    restore()

    # 8. A failed site write restores the original bytes.
    restore()
    patched = rc.patched_site()
    failed = [False]

    def sticky(address):
        if address != SITE:
            return True
        if not failed[0]:
            failed[0] = True
            game.write(SITE, patched[:-1] + bytes([patched[-1] ^ 0x80]))
            return False
        return True

    lines, _, writes = tm.run(game, source, sticky=sticky)
    assert tm.results(lines)[-1].startswith("RESULT: a change did not go in."), lines[-1]
    assert "restored." in tm.results(lines)[-1]
    assert game.read(SITE, 5) == pristine_site, game.read(SITE, 5).hex()
    restore()
    print("ok 2: install, settings, damaged site and rollback all behave")


class World(object):
    """A synthetic mode object with a ranking table and a season of fixtures."""

    def __init__(self, g, count=12, seed_matches=True):
        self.g = g
        self.count = count
        self.today = TODAY
        self.events = []
        self.mode_obj = g.alloc(size=0x40)
        self.mode = g.alloc(size=0xF50000)
        g.write(self.mode_obj + MODE_OFF, struct.pack("<I", self.mode))
        g.write(MODE_OBJ, struct.pack("<I", self.mode_obj))
        self.ids = [1000 + i for i in range(count)]
        self.rows = bytearray(count * ROW)
        for i in range(count):
            struct.pack_into("<I", self.rows, i * ROW, self.ids[i])
            struct.pack_into("<H", self.rows, i * ROW + 4, i + 1)
            base = 1460 - i * 4
            struct.pack_into("<H", self.rows, i * ROW + 8, base)
            struct.pack_into("<H", self.rows, i * ROW + 0xa, base)
            struct.pack_into("<H", self.rows, i * ROW + 0xc, 0)
            struct.pack_into("<H", self.rows, i * ROW + 0xe, 9 - i // 2)
        self.matches = bytearray(MATCHES * MATCH)
        if seed_matches:
            self._season()
        g.write(self.mode + OFF_COUNT, struct.pack("<I", count))
        g.write(self.mode + OFF_ROWS, bytes(self.rows))
        g.write(self.mode + OFF_MATCHES, bytes(self.matches))

    def _fixture(self, m, played, t1, t2, g1, g2, date=(2025, 9, 1)):
        off = m * MATCH
        struct.pack_into("<H", self.matches, off + 0, m + 1)
        struct.pack_into("<H", self.matches, off + 4, 10)
        struct.pack_into("<H", self.matches, off + 6, 0x4000 if played else 0)
        struct.pack_into("<HBB", self.matches, off + 8, date[0], date[1], date[2])
        struct.pack_into("<I", self.matches, off + 0x0c, t1)
        struct.pack_into("<I", self.matches, off + 0x10, t2)
        self.matches[off + 0x14] = g1
        self.matches[off + 0x17] = g2
        # the tests build fixtures after World() has already written the
        # match table, so push the record through to the emulator too
        self.g.write(self.mode + OFF_MATCHES, bytes(self.matches))

    def _season(self):
        m = 0
        for k in range(40):                       # mixed results, some vs outsiders
            t1 = self.ids[k % self.count]
            t2 = self.ids[(k * 5 + 3) % self.count] if k % 3 else 9999
            # dates inside the last two seasons of TODAY -> full weight
            date = (2025, 1 + (k % 12), 1 + (k % 28))
            self._fixture(m, True, t1, t2, k % 4, (k * 3) % 4, date)
            m += 1
        self._fixture(m, False, self.ids[0], self.ids[1], 2, 1)   # not played
        m += 1
        self._fixture(m, True, 9999, 8888, 1, 1)                  # neither ranked
        m += 1
        self._fixture(m, True, self.ids[2], 7777, 3, 0)           # one ranked
        self.used = m + 1

    def write_rows(self, rows):
        self.rows = bytearray(rows)
        self.g.write(self.mode + OFF_ROWS, bytes(self.rows))

    def read_rows(self):
        return bytearray(self.g.read(self.mode + OFF_ROWS, self.count * ROW))

    def install(self, scale=rc.DEFAULT_SCALE, form=1, **kw):
        img = rc.build_image(scale, form, **kw)
        self.g.write(rc.CAVE, img[:rc.CODE_OFF])
        self.g.write(rc.CODE_ADDR, img[rc.CODE_OFF:])

    def sort_stub(self, gm, arg):
        # what vanilla fcn_03673ef9 does: sort the rows by points2 (signed high
        # word of the dword at +8) descending and rewrite place = index + 1.
        self.events.append("sort")
        buf = bytearray(gm.read(self.mode + OFF_ROWS, self.count * ROW))
        entries = [buf[i * ROW:(i + 1) * ROW] for i in range(self.count)]

        def key(r):
            dword = struct.unpack("<I", r[8:12])[0] & 0xffff0000
            return -struct.unpack("<i", struct.pack("<I", dword))[0]

        entries.sort(key=key)
        for i, r in enumerate(entries):
            r = bytearray(r)
            struct.pack_into("<H", r, 4, i + 1)
            gm.write(self.mode + OFF_ROWS + i * ROW, bytes(r))
        return 0

    def today_stub(self, gm, arg):
        # fcn_038ae451: fills a packed u16 year / u8 month / u8 day.
        y, mo, d = self.today
        gm.write(arg(0), struct.pack("<HBB", y, mo, d))
        return 0

    def levels_stub(self, gm, arg):
        self.events.append("levels")
        return 0

    def run_cave(self):
        self.events = []
        self.g.replace(0x0381C0E5, lambda gm, arg: self.mode_obj)
        self.g.replace(rc.FCN_SORT, self.sort_stub)
        self.g.replace(rc.FCN_TODAY, self.today_stub)
        self.g.replace(rc.FCN_LEVELS, self.levels_stub)
        return self.g.call(rc.CODE_ADDR, args=(), ecx=0)

    def by_id(self, rows):
        out = {}
        for i in range(self.count):
            cid = struct.unpack_from("<I", rows, i * ROW)[0]
            out[cid] = {
                "base": struct.unpack_from("<H", rows, i * ROW + 8)[0],
                "p2": struct.unpack_from("<H", rows, i * ROW + 0xa)[0],
                "last": struct.unpack_from("<H", rows, i * ROW + 0xc)[0],
                "place": struct.unpack_from("<H", rows, i * ROW + 4)[0],
            }
        return out


def test_cave():
    # 1. A played season: points2 matches the reference model, by club id.
    world = World(fresh_game())
    want = rc.update(world.count, bytearray(world.rows), bytes(world.matches),
                     today=world.today)
    world.install()
    world.run_cave()
    got = world.by_id(world.read_rows())
    expect = world.by_id(want)
    for cid in got:
        assert got[cid]["p2"] == expect[cid]["p2"], (cid, got[cid], expect[cid])
        assert got[cid]["base"] == expect[cid]["base"], (cid, got[cid], expect[cid])
    row_order = world.read_rows()
    p2s = [struct.unpack_from("<H", row_order, i * ROW + 0xa)[0]
           for i in range(world.count)]
    assert p2s == sorted(p2s, reverse=True), p2s
    places = sorted(got[cid]["place"] for cid in got)
    assert places == list(range(1, world.count + 1)), places
    assert got[1006]["p2"] == 1436, got[1006]   # no movement beats a bad season
    assert got[1007]["p2"] > 1436, got[1007]    # id1007 overtakes id1006

    # 2. The event-add branch: +0xc set -> points2 = points2 + delta.
    world2 = World(fresh_game())
    for i in range(world2.count):
        struct.pack_into("<H", world2.rows, i * ROW + 0xc, 50)
        struct.pack_into("<H", world2.rows, i * ROW + 0xa,
                         1460 - i * 4 + 50)
    world2.write_rows(world2.rows)
    want2 = rc.update(world2.count, bytearray(world2.rows), bytes(world2.matches),
                      today=world2.today)
    world2.install()
    world2.run_cave()
    got2 = world2.by_id(world2.read_rows())
    expect2 = world2.by_id(want2)
    for cid in got2:
        assert got2[cid]["p2"] == expect2[cid]["p2"], (cid, got2[cid], expect2[cid])
        assert got2[cid]["p2"] >= 1460, got2[cid]      # never below the credit
    # the reference itself: p2 (base+50) + delta, not base + delta
    assert expect2[1000]["p2"] >= 1460 + 50, expect2[1000]

    # 3. The marker team: +0xc = 0 and points2 = 0xffff re-derives from base.
    world3 = World(fresh_game())
    struct.pack_into("<H", world3.rows, 0 * ROW + 0xa, 0xffff)
    world3.write_rows(world3.rows)
    want3 = rc.update(world3.count, bytearray(world3.rows), bytes(world3.matches),
                      today=world3.today)
    world3.install()
    world3.run_cave()
    got3 = world3.by_id(world3.read_rows())
    expect3 = world3.by_id(want3)
    for cid in got3:
        assert got3[cid]["p2"] == expect3[cid]["p2"], (cid, got3[cid], expect3[cid])
    assert got3[1000]["p2"] < 0x8000, got3[1000]

    # 4. SCALE = 0: the cave writes nothing.
    world4 = World(fresh_game())
    world4.install(scale=0)
    before = world4.read_rows()
    world4.run_cave()
    assert world4.read_rows() == before, "SCALE = 0 must not move points2"

    # 5. An empty match table: no movement, no crash.
    world5 = World(fresh_game(), seed_matches=False)
    want5 = rc.update(world5.count, bytearray(world5.rows), bytes(world5.matches),
                      today=world5.today)
    world5.install()
    world5.run_cave()
    got5 = world5.read_rows()
    assert got5 == want5, "an empty season must equal the reference (no deltas)"

    # 6. Base points are never written.
    for cid, row in world.by_id(world.read_rows()).items():
        assert row["base"] == 1460 - (cid - 1000) * 4, (cid, row)
    print("ok 3: cave deltas, event-add branch, marker team and SCALE = 0 match the model")


def test_form():
    # 1. Exact v1-math compatibility check using vanilla_plus parameters:
    #    club0 beats club1 2:0 on 10 May 2023; today is 15 Jun 2026.
    vp = dict(full_years=2, win_pts=150, draw_pts=50, loss_pts=0,
              gd_mult=10, gd_cap=3, away_bonus=0,
              ko_r16=100, ko_qf=100, ko_sf=100, ko_final=100, max_delta=0)
    world = World(fresh_game(), count=2, seed_matches=False)
    world._fixture(0, True, world.ids[0], world.ids[1], 2, 0,
                   date=(2023, 5, 10))
    world.install(scale=100, form=1, **vp)
    world.run_cave()
    got = world.by_id(world.read_rows())
    assert got[1000]["p2"] == 1460 + 254, got[1000]
    assert got[1001]["p2"] == 1456 - 29, got[1001]

    world_b = World(fresh_game(), count=2, seed_matches=False)
    world_b._fixture(0, True, world_b.ids[0], world_b.ids[1], 2, 0,
                     date=(2023, 5, 10))
    world_b.install(scale=100, form=0, **vp)
    world_b.run_cave()
    got_b = world_b.by_id(world_b.read_rows())
    assert got_b[1000]["p2"] == 1460 + 1016, got_b[1000]
    assert got_b[1001]["p2"] == 1456 - 119, got_b[1001]

    def mp2(buf, i):
        return struct.unpack_from("<H", buf, i * ROW + 0x0A)[0]

    # 2. The reference model agrees with both, and a recent fixture never fades.
    want_f = rc.update(2, bytearray(world_b.rows), bytes(world_b.matches),
                       scale=100, today=TODAY, form=True, **vp)
    want_n = rc.update(2, bytearray(world_b.rows), bytes(world_b.matches),
                       scale=100, today=TODAY, form=False, **vp)
    assert mp2(want_f, 0) == 1460 + 254 and mp2(want_f, 1) == 1456 - 29, want_f
    assert mp2(want_n, 0) == 1460 + 1016 and mp2(want_n, 1) == 1456 - 119, want_n

    recent = World(fresh_game(), count=2, seed_matches=False)
    recent._fixture(0, True, recent.ids[0], recent.ids[1], 2, 0,
                    date=(2026, 5, 10))          # a month before today
    want_r = rc.update(2, bytearray(recent.rows), bytes(recent.matches),
                       scale=100, today=TODAY, form=True, **vp)
    assert mp2(want_r, 0) == 1460 + 1016 and mp2(want_r, 1) == 1456 - 119, want_r
    recent.install(scale=100, form=1, **vp)
    recent.run_cave()
    got_r = recent.by_id(recent.read_rows())
    assert got_r[1000]["p2"] == 1460 + 1016, got_r[1000]

    # 3. A fixture with no date (year 0) counts full weight even with FORM on.
    nodate = World(fresh_game(), count=2, seed_matches=False)
    nodate._fixture(0, True, nodate.ids[0], nodate.ids[1], 2, 0, date=(0, 0, 0))
    want_d = rc.update(2, bytearray(nodate.rows), bytes(nodate.matches),
                       scale=100, today=TODAY, form=True, **vp)
    assert mp2(want_d, 0) == 1460 + 1016, want_d
    nodate.install(scale=100, form=1, **vp)
    nodate.run_cave()
    got_d = nodate.by_id(nodate.read_rows())
    assert got_d[1000]["p2"] == 1460 + 1016, got_d[1000]
    print("ok 4: old fixtures halve per year, FORM = false and undated ones do not")


def test_v2_features():
    # 1. Realistic mode: away win beats identical home win (+15%), Final (0x35) doubles points!
    def run_one(home_id, away_id, gf, ga, rnd=0, scale=100, max_delta=0):
        w = World(fresh_game(), count=2, seed_matches=False)
        w._fixture(0, True, home_id, away_id, gf, ga, date=(2026, 5, 10))
        if rnd:
            w.g.write(w.mode + OFF_MATCHES + 6,
                      struct.pack("<H", rc.FLAGS_PLAYED | rnd))
        w.install(scale=scale, form=1, max_delta=max_delta)
        w.run_cave()
        return w.by_id(w.read_rows())

    # Home win: club0 beats club1 2-0 at home (league)
    r_home = run_one(1000, 1001, 2, 0, rnd=0, scale=100)
    # Away win: club0 beats club1 2-0 away (league)
    r_away = run_one(1001, 1000, 0, 2, rnd=0, scale=100)
    # Final home win: club0 beats club1 2-0 in round 0x35 (200%)
    r_fin = run_one(1000, 1001, 2, 0, rnd=0x35, scale=100)

    d_home = r_home[1000]["p2"] - 1460
    d_away = r_away[1000]["p2"] - 1460
    d_fin = r_fin[1000]["p2"] - 1460
    l_home = r_home[1001]["p2"] - 1456
    assert d_away > d_home, (d_away, d_home)
    assert d_fin == (174 * 2 * 598) // 100, (d_fin, d_home)
    assert l_home < -200, l_home  # real loss penalty (-20 + -24 = -44) bites harder

    # 2. MAX_DELTA clamp
    r_clamp = run_one(1000, 1001, 4, 0, rnd=0x35, scale=100, max_delta=120)
    assert r_clamp[1000]["p2"] == 1460 + 120, r_clamp[1000]
    assert r_clamp[1001]["p2"] == 1456 - 120, r_clamp[1001]

    # 3. Lua PRESET = "volatile" writes expected cave header
    g = fresh_game()
    src = open(MODULE, encoding="utf-8").read()
    lines, _, writes = tm.run(g, set_setting(src, "PRESET", '"volatile"'))
    assert writes and "MLRanking v2 [volatile]" in tm.results(lines)[0], lines[-1]
    assert struct.unpack("<I", g.read(rc.CAVE + rc.OFF_SCALE, 4))[0] == 30000
    assert struct.unpack("<i", g.read(rc.CAVE + rc.OFF_LOSS_PTS, 4))[0] == -40
    assert struct.unpack("<I", g.read(rc.CAVE + rc.OFF_KO_FINAL, 4))[0] == 250
    print("ok 6: v2 away bonus (+15%%: %d vs %d), KO Final 2x (%d), loss penalty (%d), "
          "MAX_DELTA clamp, and volatile preset" % (d_away, d_home, d_fin, l_home))


def test_levels():
    world = World(fresh_game())
    world.install()
    world.run_cave()
    assert world.events == ["sort", "levels"], world.events
    # and it stays exactly one band pass per run on a second day
    world.run_cave()
    assert world.events == ["sort", "levels"], world.events
    print("ok 5: the band pass runs once per cave run, right after the sorter")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    test_generator()
    test_module()
    test_cave()
    test_form()
    test_levels()
    test_v2_features()
    print("RESULT: all MLRanking tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
