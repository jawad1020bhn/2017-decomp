"""Runs MLNews.lua outside the game and then runs its cave in the Unicorn
CPU emulator.

    python3 test_news.py <PES2017.exe>    needs: pip install lupa unicorn keystone-engine

Tests:
  1. The cave code: news_cave.assemble() matches its own CODE_HEX and the
     CODE_HEX that MLNews.lua ships, the cave sits in zeros of the .code
     run after MLRanking's cave, the site still holds the game's call to
     fcn_0381c0e5 and the patched five bytes jump to the cave, and the
     config image is ENABLE + THRESHOLD.
  2. The module's init on the emulator: with default settings the written
     cave is news_cave.build_image() byte for byte (WRITE, ENABLE and
     THRESHOLD are the settings), the site holds the computed rel32 to the
     cave, and the log ends in RESULT: installed. WRITE = false, a tampered
     site, a foreign site, a non-empty cave, an out-of-range THRESHOLD and
     a non-boolean ENABLE each write nothing; a correct patch already in
     place is reported as already installed.
  3. The cave itself: the first-of-month, Master League, not-event-31,
     set-reference, gap-at-least-THRESHOLD and no-pending-0x44 checks each
     gate the arm, the cave posts only when all of them pass, and the record
     it posts is byte for byte the record vanilla's own armer writes --
     every field read back from the game's own constants, so the builders
     in InfoNewsGeneral and the staff report see vanilla's record.
  4. The replay: every path, arm or not, returns through the site's own
     call fcn_0381c0e5, so fcn_03676016's day-begin step always runs.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import news_cave as nc                                      # noqa: E402
import test_money as tm                                     # noqa: E402
import emu as emu_mod                                       # noqa: E402
from emu import Game                                        # noqa: E402

MODULE = os.path.join(HERE, "MLNews.lua")
SITE = nc.SITE
SITE6 = nc.SITE_BYTES
MODE_OBJ = nc.MODE_OBJ
MODE_OFF = nc.OFF_MODE_DATA
OFF_COUNT = nc.OFF_COUNT
OFF_ROWS = nc.OFF_ROWS
ROW = 16
TODAY = (2026, 3, 1)                # the fixed day the today stub returns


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
    assembled = nc.assemble().hex()
    assert assembled == nc.CODE_HEX, "news_cave assemble() != CODE_HEX"
    source = open(MODULE, encoding="utf-8").read()
    assert lua_code_hex(source) == nc.CODE_HEX, "MLNews.lua CODE_HEX != news_cave"
    # The cave must sit in zeros of an executable section of the real file,
    # in the .code tail after MLRanking's cave (same verified run).
    assert nc.cave_end() <= nc.CAVE_END, "cave does not fit its zero run"
    assert nc.CAVE >= 0x0259769D, "must not touch MLRanking's cave"
    image = nc.build_image()
    with open(sys.argv[1], "rb") as fh:
        blob = fh.read()
    for name, v, f, s in emu_mod.SECTIONS:
        if v <= nc.CAVE and nc.CAVE + len(image) <= v + s:
            assert name in (".code", ".trace", ".xcode", ".xtext"), name
            foff = f + (nc.CAVE - v)
            assert blob[foff:foff + len(image)] == b"\0" * len(image), \
                "cave must still be zeros in the file"
            break
    else:
        raise AssertionError("cave outside every section of the file")
    assert nc.patched_site()[0] == 0xE8
    config = nc.config_image()
    assert struct.unpack("<I", config[:4])[0] == 1, "ENABLE defaults on"
    assert struct.unpack("<I", config[4:8])[0] == nc.DEFAULT_THRESHOLD
    # the site in the real exe is the game's own call to fcn_0381c0e5
    import layout
    off = layout.off(SITE)
    assert blob[off:off + 5] == SITE6, blob[off:off + 5].hex()
    rel = struct.unpack("<i", SITE6[1:5])[0]
    assert SITE + 5 + rel == nc.FCN_REPLAY, hex(SITE + 5 + rel)
    print("ok 1: generator, Lua CODE_HEX and the real site all agree")


def fresh_game():
    return Game(sys.argv[1])


def test_module():
    source = open(MODULE, encoding="utf-8").read()
    game, clean = fresh_game(), []
    image = nc.build_image()
    pristine_site = game.read(SITE, 5)
    clean.append((SITE, pristine_site))
    clean.append((nc.CAVE, game.read(nc.CAVE, len(image))))

    def restore():
        for address, data in clean:
            game.write(address, data)

    # 1. The default settings install: cave first, then the site.
    lines, _, writes = tm.run(game, source)
    result = installed(lines)
    assert "ENABLE = true" in result or "gap of %d" % nc.DEFAULT_THRESHOLD in result, result
    assert writes == [(nc.CAVE, len(image)), (SITE, 5)], writes
    assert game.read(nc.CAVE, len(image)) == image
    assert game.read(SITE, 5) == nc.patched_site(), game.read(SITE, 5).hex()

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
    game.write(nc.CAVE, b"\xcc" * len(image))
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "does not hold what the module expects" in tm.results(lines)[0]
    restore()

    # 6. THRESHOLD out of range: settings fault, no writes.
    restore()
    lines, _, writes = tm.run(game, set_setting(source, "THRESHOLD", "-1"))
    assert not writes, writes
    assert tm.results(lines)[0].startswith("RESULT: nothing written. Settings:"), lines[-1]

    # 6b. ENABLE not a boolean: settings fault, no writes.
    restore()
    lines, _, writes = tm.run(game, set_setting(source, "ENABLE", "1"))
    assert not writes, writes
    assert tm.results(lines)[0].startswith("RESULT: nothing written. Settings:"), lines[-1]

    # 7. The correct patch already in place: already installed, no writes.
    restore()
    game.write(SITE, nc.patched_site())
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "already installed" in tm.results(lines)[0], lines[-1]
    restore()

    # 8. A failed site write restores the original bytes.
    restore()
    patched = nc.patched_site()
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
    assert "restored." in lines[-1]
    assert game.read(SITE, 5) == pristine_site, game.read(SITE, 5).hex()
    restore()
    print("ok 2: install, settings, damaged site and rollback all behave")


class World(object):
    """A synthetic mode object with ranking rows and a fresh news table."""

    def __init__(self, g, place=7, ref=12, day=TODAY, ml_kind=nc.MODE_KIND_ML,
                 event31=False, has_kind=False, enable=1, threshold=None,
                 user_id=None, mode_null=False):
        self.g = g
        self.day = day
        self.ml_kind = ml_kind
        self.event31 = event31
        self.events = []
        self.count = 12
        self.comp_n = 0
        self.fix_n = 0
        self.comp_valid = 1
        self.club_grade = nc.HOST_GRADE
        self.formats = []
        self.feed = []
        self.mode_obj = g.alloc(size=0x40)
        # v1's size: the cave scans all 9000 fixtures, but reads past this
        # block land in the emulator's mapped heap (zeros -> no match), and
        # the test fixtures themselves sit inside the block
        self.mode = g.alloc(size=0xF50000)
        self.club_rec = g.alloc(size=0x100)
        g.write(self.mode_obj + MODE_OFF, struct.pack("<I", self.mode))
        g.write(MODE_OBJ, struct.pack("<I", 0 if mode_null else self.mode_obj))
        self.ids = [1000 + i for i in range(self.count)]
        rows = bytearray(self.count * ROW)
        for i in range(self.count):
            struct.pack_into("<I", rows, i * ROW, self.ids[i])
            struct.pack_into("<H", rows, i * ROW + 4, i + 1)   # place = index + 1
        g.write(self.mode + OFF_COUNT, struct.pack("<I", self.count))
        g.write(self.mode + OFF_ROWS, bytes(rows))
        # the user club sits at the requested place
        self.user_id = user_id if user_id is not None else self.ids[place - 1]
        # a fresh news table: kinds 0xff, everything else zero
        table = bytearray(nc.NEWS_SLOTS * nc.NEWS_REC)
        for i in range(nc.NEWS_SLOTS):
            struct.pack_into("<I", table, i * nc.NEWS_REC, nc.KIND_FREE)
        if has_kind:
            struct.pack_into("<I", table, 0, nc.KIND_RANK)
        g.write(self.mode + nc.OFF_NEWS, bytes(table))
        g.write(self.mode + nc.OFF_REF, struct.pack("<I", ref))
        g.write(self.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 500))
        if threshold is None:
            threshold = nc.DEFAULT_THRESHOLD
        g.write(nc.CAVE, nc.build_image(enable, threshold))

    def read_record(self, slot=0):
        off = self.mode + nc.OFF_NEWS + slot * nc.NEWS_REC
        return bytearray(self.g.read(off, nc.NEWS_REC))

    def read_kinds(self):
        out = []
        for i in range(nc.NEWS_SLOTS):
            off = self.mode + nc.OFF_NEWS + i * nc.NEWS_REC
            out.append(struct.unpack("<I", self.g.read(off, 4))[0])
        return out

    def add_comp(self, cid, host=0xFFFF, flag=1):
        """A competition record the way the mode data holds one."""
        off = (self.mode + nc.OFF_COMP + self.comp_n * nc.COMP_REC)
        self.g.write(off, struct.pack("<H", cid))
        self.g.write(off + nc.HOST_OFF, struct.pack("<H", host))
        self.g.write(off + nc.FLAG_OFF, struct.pack("<I", flag))
        self.comp_n += 1
        self.g.write(self.mode + nc.OFF_COMP_COUNT,
                     struct.pack("<I", self.comp_n))

    def add_fixture(self, cid, rnd=nc.ROUND_DECISIVE, date=(2026, 4, 1)):
        """A fixture: comp id at +4, round at +6, packed date at +8."""
        off = self.mode + nc.OFF_FIXTURES + self.fix_n * nc.FIXTURE_REC
        self.g.write(off + 4, struct.pack("<H", cid))
        self.g.write(off + 6, struct.pack("<H", rnd))
        self.g.write(off + 8, struct.pack("<HBB", *date))
        self.fix_n += 1

    def seed_record(self, slot, kind, subject):
        off = self.mode + nc.OFF_NEWS + slot * nc.NEWS_REC
        self.g.write(off, struct.pack("<I", kind))
        self.g.write(off + 0x20, struct.pack("<H", subject))

    def stubs(self):
        g = self.g
        g.replace(0x03808865, lambda gm, arg: 0x1000)
        g.replace(nc.FCN_MODEKIND, lambda gm, arg: self.ml_kind)
        g.replace(nc.FCN_REPLAY, self.replay_stub)

        def today(gm, arg):
            gm.write(arg(0), struct.pack("<HBB", *self.day))
            return 0

        g.replace(nc.FCN_TODAY, today)

        def event(gm, arg):
            # the cave passes &event and &day; record that it asked
            ev = struct.unpack("<I", gm.read(arg(0), 4))[0]
            self.events.append(("event", ev))
            return 1 if self.event31 else 0

        g.replace(nc.FCN_EVENT_ON_DAY, event)

        def lookup(gm, arg):
            # fcn_0381e2eb(&out, key, &flag): write the user club id, like
            # the game's key lookup resolves it
            gm.write(arg(0), struct.pack("<I", self.user_id))
            return 0

        g.replace(nc.FCN_LOOKUP, lookup)

        # batch A's helpers: the competition counts, the host club's grade
        # and the id normalizer fcn_0385662c (identity in these tests --
        # the fixture's comp id and the record's comp id are written equal)
        g.replace(nc.FCN_COMP_VALID, lambda gm, arg: self.comp_valid)

        def club_rec(gm, arg):
            gm.write(self.club_rec + 0x5C, struct.pack("<h", self.club_grade))
            return self.club_rec

        g.replace(nc.FCN_CLUB_REC, club_rec)
        g.replace(nc.FCN_NORM_ID,
                  lambda gm, arg: struct.unpack("<H", gm.read(arg(0), 2))[0])
        # fcn_0381c0e5 (the replayed site call), fcn_03138333 (club_rank),
        # fcn_0313844f (has-kind) and fcn_031538bf (the poster) run for real

    def replay_stub(self, gm, arg):
        self.events.append("replay")
        return 0x1234

    def run(self):
        self.stubs()
        return self.g.call(nc.CAVE + nc.CODE_OFF, args=(), ecx=0)


def golden_record(world):
    """The record vanilla's armer writes, field for field from the poster's
    own code: pointer args dereference the game's constants (read back from
    the emulator), the locals are the zeros fcn_03676016 sets."""
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00, nc.KIND_RANK)
    struct.pack_into("<I", rec, 0x04, u32(nc.POST_ARG4))
    struct.pack_into("<I", rec, 0x08, u32(nc.POST_ARG4 + 4))
    struct.pack_into("<I", rec, 0x0c, u32(nc.POST_ARG1C))
    struct.pack_into("<H", rec, 0x10, u16(nc.POST_ARG18))
    struct.pack_into("<I", rec, 0x14, u32(nc.POST_ARG18 + 4))
    struct.pack_into("<H", rec, 0x18, 0)          # arg_ch local: zero
    struct.pack_into("<H", rec, 0x1a, 0)          # arg20 local: zero
    struct.pack_into("<I", rec, 0x1c, u32(nc.POST_ARG10))
    struct.pack_into("<H", rec, 0x20, u16(nc.POST_ARG14))
    return rec


def golden_story_record(world, subject, day=None, today=None):
    """The kind-0x19 record fcn_0360a350 writes, field for field from its
    own post at 0x0360ac35: the id pair and globals dereferenced from the
    emulator, the day from the career counter, the subject from the
    competition, +0x1c the packed today the cave holds at [ebp+0]."""
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    if day is None:
        day = struct.unpack("<H", g.read(world.mode + nc.OFF_EVENT_DAY, 2))[0]
    if today is None:
        today = struct.pack("<HBB", *world.day)

    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00, nc.KIND_STORY)
    struct.pack_into("<I", rec, 0x04, u32(nc.POST_A_ARG4))
    struct.pack_into("<I", rec, 0x08, u32(nc.POST_A_ARG4 + 4))
    struct.pack_into("<I", rec, 0x0c, u32(nc.POST_A_ARG1C))
    struct.pack_into("<H", rec, 0x10, u16(nc.POST_A_ARG18))
    struct.pack_into("<I", rec, 0x14, u32(nc.POST_A_ARG18 + 4))
    struct.pack_into("<H", rec, 0x18, day)        # arg_ch: the day counter
    struct.pack_into("<H", rec, 0x1a, 0)          # arg20 local: zero
    struct.pack_into("<I", rec, 0x1c, struct.unpack("<I", today)[0])
    struct.pack_into("<H", rec, 0x20, subject)    # arg14: the competition
    return rec


def test_cave():
    # 1. The arm: every check passes -> the record is posted and is byte
    #    for byte vanilla's record (read from the game's own constants).
    world = World(fresh_game())
    want = golden_record(world)
    world.run()
    got = world.read_record(0)
    assert got == want, (got.hex(), want.hex())
    assert "replay" in world.events, world.events
    kinds = world.read_kinds()
    assert kinds[0] == nc.KIND_RANK, kinds[:3]
    assert kinds[1:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 1), "one record only"

    # 2. Every gate, on its own, stops the arm (table untouched, replay ran).
    gates = [
        ("disabled", dict(enable=0)),
        ("not ML", dict(ml_kind=0xb)),
        ("second of month", dict(day=(2026, 3, 2))),
        ("event 31 today", dict(event31=True)),
        ("gap below threshold", dict(place=11, ref=12)),     # gap 1 < 3
        ("reference unset", dict(ref=0)),
        ("0x44 already pending", dict(has_kind=True)),
        ("user club unranked", dict(user_id=9999)),         # club_rank misses
        ("threshold 5, gap 4", dict(place=8, ref=12, threshold=5)),
        ("mode object missing", dict(mode_null=True)),
    ]
    for name, kw in gates:
        w = World(fresh_game(), **kw)
        before = w.read_kinds()
        w.run()
        assert w.read_kinds() == before, name
        assert "replay" in w.events, (name, w.events)

    # 3. The boundary: a gap of exactly THRESHOLD arms.
    w = World(fresh_game(), place=9, ref=12)                # gap 3 == 3
    w.run()
    assert w.read_kinds()[0] == nc.KIND_RANK, "gap == THRESHOLD must arm"

    # 4. THRESHOLD = 0 arms every first-of-month (a gap is never below 0).
    w = World(fresh_game(), place=7, ref=7, threshold=0)
    w.run()
    assert w.read_kinds()[0] == nc.KIND_RANK, "THRESHOLD = 0 must arm"

    # 5. The replayed site call always runs, arm or not, and its return
    #    value travels back to fcn_03676016.
    w = World(fresh_game(), enable=0)
    ret = w.run()
    assert w.events == ["replay"], w.events
    assert ret == 0x1234, hex(ret)
    print("ok 3: the gates each stop the arm, the record is vanilla's, "
          "and every path replays the site call")


def story_world(**kw):
    """A world with one flagged competition owning one future decisive
    fixture; the day is the second of the month so the ranking block
    stays quiet and only the story can post."""
    kw.setdefault("day", (2026, 3, 2))
    w = World(fresh_game(), **kw)
    return w


def test_cave_story():
    # 1. The arm: a competition with a future round-0x35 fixture -> the
    #    kind-0x19 record, byte for byte fcn_0360a350's recipe, on a day
    #    that is not the first of the month (the story arms daily).
    w = story_world()
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    want = golden_story_record(w, subject=0x40)
    got = w.read_record(0)
    assert got == want, (got.hex(), want.hex())
    kinds = w.read_kinds()
    assert kinds[0] == nc.KIND_STORY, kinds[:3]
    assert kinds[1:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 1), "one record"
    # the reader's own filters: day tag == the day counter the screen
    # passes, subject a real id (never 0xffff)
    assert got[0x18:0x1a] == struct.pack("<H", 500), got[0x18:0x1a].hex()
    assert got[0x20:0x22] != b"\xff\xff"

    # 2. Every gate, on its own, stops the story (table untouched). Each
    #    world still holds a qualifying competition and fixture, so only
    #    the gate itself can be what stopped the arm.
    setups = {
        "disabled": lambda w: (w.add_comp(0x40), w.add_fixture(0x40)),
        "mode object missing": lambda w: (w.add_comp(0x40),
                                          w.add_fixture(0x40)),
        "flag unset": lambda w: (w.add_comp(0x40, flag=0),
                                 w.add_fixture(0x40)),
        "excluded id": lambda w: (w.add_comp(0x38), w.add_fixture(0x38)),
        "host grade": lambda w: (w.add_comp(0x40, host=0x1234),
                                 w.add_fixture(0x40),
                                 setattr(w, "club_grade", 9)),
        "competition does not count": lambda w: (
            setattr(w, "comp_valid", 0),
            w.add_comp(0x40), w.add_fixture(0x40)),
        "wrong round": lambda w: (w.add_comp(0x40),
                                  w.add_fixture(0x40, rnd=0x2E)),
        "fixture in the past": lambda w: (w.add_comp(0x40),
                                          w.add_fixture(0x40,
                                                        date=(2026, 2, 1))),
        "fixture of another competition": lambda w: (
            w.add_comp(0x40), w.add_fixture(0x41)),
        "already armed": lambda w: (w.add_comp(0x40), w.add_fixture(0x40),
                                    w.seed_record(0, nc.KIND_STORY, 0x40)),
    }
    import gc
    for name in setups:
        gc.collect()
        kw = {}
        if name == "disabled":
            kw = dict(enable=0)
        elif name == "mode object missing":
            kw = dict(mode_null=True)
        w = story_world(**kw)
        setups[name](w)
        before = w.read_kinds()
        w.run()
        assert w.read_kinds() == before, name

    # the host path itself: a host club with grade 5 passes
    w = story_world()
    w.add_comp(0x40, host=0x1234)
    w.add_fixture(0x40)
    w.club_grade = 5
    w.run()
    assert w.read_kinds()[0] == nc.KIND_STORY, "grade-5 host must pass"

    # a fixture dated exactly today is not ahead of today
    w = story_world()
    w.add_comp(0x40)
    w.add_fixture(0x40, date=(2026, 3, 2))
    w.run()
    assert nc.KIND_STORY not in w.read_kinds(), "today is not ahead"

    # 3. Two competitions -> two records, in competition order.
    w = story_world()
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.add_comp(0x41)
    w.add_fixture(0x41, date=(2026, 5, 1))
    w.run()
    kinds = w.read_kinds()
    assert kinds[:2] == [nc.KIND_STORY, nc.KIND_STORY], kinds[:3]
    assert kinds[2:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 2)
    assert w.read_record(1)[0x20:0x22] == struct.pack("<H", 0x41)

    # 4. The story runs where vanilla's armer runs: Master League and
    #    Business League alike (no mode-kind gate on this block).
    w = story_world(ml_kind=0xB)
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    assert w.read_kinds()[0] == nc.KIND_STORY, "BL must arm too"

    # 5. Both stories on the first of the month: the ranking record and
    #    the story record coexist, ranking first (the cave's order).
    w = World(fresh_game(), day=(2026, 3, 1))          # rank can arm
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    kinds = w.read_kinds()
    assert kinds[:2] == [nc.KIND_RANK, nc.KIND_STORY], kinds[:3]
    assert kinds[2:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 2)

    # 6. ENABLE = false silences the story too.
    w = story_world(enable=0)
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    assert nc.KIND_STORY not in w.read_kinds()
    assert w.events == ["replay"], w.events

    # 7. The Python reference agrees with the cave on the arm decision.
    assert nc.should_arm_story(True, 0x40, None, True, 1, False,
                               [(0x40, 0x35, 0x07EA0401)], 0x07EA0301)
    assert not nc.should_arm_story(True, 0x40, None, True, 1, False,
                                   [(0x40, 0x35, 0x07EA0301)], 0x07EA0301)
    assert not nc.should_arm_story(True, 0x38, None, True, 1, False,
                                   [(0x38, 0x35, 0x07EA0401)], 0x07EA0301)
    assert not nc.should_arm_story(True, 0x40, 9, True, 1, False,
                                   [(0x40, 0x35, 0x07EA0401)], 0x07EA0301)
    assert not nc.should_arm_story(True, 0x40, None, True, 1, True,
                                   [(0x40, 0x35, 0x07EA0401)], 0x07EA0301)
    print("ok 4: the story arms on its own gates, writes fcn_0360a350's "
          "record, and coexists with the ranking item")


def test_reader():
    """The screen guarantee: the game's own InfoNewsCompe builder
    fcn_036a91cc runs against the record this cave posted and formats
    its line (text 0x11601cd), with the record's own fields feeding the
    builder's day and subject filters."""
    w = story_world()
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    assert w.read_kinds()[0] == nc.KIND_STORY

    g = w.g
    mode = w.mode

    # the screen's parameter block: table start, table end, today's day
    param = g.alloc(size=0x40)
    start = mode + nc.OFF_NEWS
    g.write(param + 0x10, struct.pack("<I", start))
    g.write(param + 0x14, struct.pack("<I", start + nc.NEWS_SLOTS * nc.NEWS_REC))
    g.write(param + 0x20, struct.pack("<I", 500))

    # what the builder's helpers answer in a running career
    g.replace(nc.FCN_REPLAY, lambda gm, arg: mode_obj_block(g, mode))

    def fill_nothing(gm, arg):
        return 0

    g.replace(0x03676372, lambda gm, arg: (gm.write(arg(0), b"\0" * 4),
                                           arg(0))[1])
    g.replace(0x0385D79A, lambda gm, arg: 1)          # subject is in season
    # the hash gate: any value different from the stored global passes
    g.replace(0x0386317F,
              lambda gm, arg: (gm.write(arg(0), struct.pack(
                  "<I", struct.unpack("<I", gm.read(0x24FF414, 4))[0] ^ 1)),
                  0)[1])
    comp_rec = g.alloc(size=0x100)
    g.write(comp_rec + 0x50, struct.pack("<h", -1))    # the +0x50 == -1 gate
    g.replace(0x03822AB9, lambda gm, arg: comp_rec)
    g.replace(0x03825A9B, fill_nothing)                # names: not needed
    g.replace(0x038A5FBF, lambda gm, arg: 0)           # text variant A
    g.replace(0x03822969, lambda gm, arg: g.alloc(size=0x100))
    g.replace(0x03807EE4, fill_nothing)
    def capture_text(gm, arg):
        w.formats.append(arg(1))
        return 0
    g.replace(0x033A3637, capture_text)
    def capture_feed(gm, arg):
        w.feed.append(1)
        return 0
    g.replace(0x02BCC1C9, capture_feed)
    for addr in (0x035D5070, 0x04424648, 0x03554793, 0x038E6C48):
        g.replace(addr, fill_nothing)

    g.call(0x036A91CC, args=(), ecx=param)
    assert w.formats == [0x11601CD], [hex(x) for x in w.formats]
    assert w.feed == [1], w.feed
    print("ok 5: InfoNewsCompe's own builder formats the cave's record "
          "(text 0x11601cd) -- the item lands on the Competition board")


def mode_obj_block(g, mode):
    blk = g.alloc(size=0x40)
    g.write(blk + 0x30, struct.pack("<I", mode))
    return blk


def main():
    import gc
    test_generator()
    test_module()
    test_cave()
    gc.collect()
    test_cave_story()
    gc.collect()
    test_reader()
    print("all MLNews tests passed")


if __name__ == "__main__":
    main()
