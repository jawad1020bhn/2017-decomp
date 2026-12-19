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
  3. The cave itself: the any-day (batch I), Master League, not-event-31,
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
    out, n = re.subn(r"^local %s\s*=\s*[^\n]+$" % name,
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
    assembled = nc.build_code().hex()
    assert assembled == nc.CODE_HEX, "news_cave build_code() != CODE_HEX"
    assert nc.assemble().hex() == nc.CODE_HEX[:2 * nc.SITE1_LEN], \
        "the day-begin block moved"
    source = open(MODULE, encoding="utf-8").read()
    assert lua_code_hex(source) == nc.CODE_HEX, "MLNews.lua CODE_HEX != news_cave"
    m = re.search(r"local AM_OFF = (0x[0-9a-fA-F]+)", source)
    assert m, "MLNews.lua has no AM_OFF"
    assert int(m.group(1), 16) == nc.AM_ADDR - nc.CAVE - nc.CODE_OFF, \
        "MLNews.lua AM_OFF != news_cave AM_ADDR"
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
    assert nc.patched_site2()[0] == 0xE8
    rel2 = struct.unpack("<i", nc.patched_site2()[1:5])[0]
    assert nc.SITE2 + 5 + rel2 == nc.AM_ADDR, hex(nc.SITE2 + 5 + rel2)
    config = nc.config_image()
    assert struct.unpack("<I", config[:4])[0] == 1, "ENABLE defaults on"
    assert struct.unpack("<I", config[4:8])[0] == nc.DEFAULT_THRESHOLD
    # the site in the real exe is the game's own call to fcn_0381c0e5
    import layout
    off = layout.off(SITE)
    assert blob[off:off + 5] == SITE6, blob[off:off + 5].hex()
    rel = struct.unpack("<i", SITE6[1:5])[0]
    assert SITE + 5 + rel == nc.FCN_REPLAY, hex(SITE + 5 + rel)
    # the After-match entry must still hold its own call to fcn_0381c0e5
    off2 = layout.off(nc.SITE2)
    assert blob[off2:off2 + 5] == nc.SITE2_BYTES, blob[off2:off2 + 5].hex()
    rel = struct.unpack("<i", nc.SITE2_BYTES[1:5])[0]
    assert nc.SITE2 + 5 + rel == nc.FCN_REPLAY, hex(nc.SITE2 + 5 + rel)
    print("ok 1: generator, Lua CODE_HEX and both real sites all agree")


def fresh_game():
    return Game(sys.argv[1])


def test_module():
    source = open(MODULE, encoding="utf-8").read()
    game, clean = fresh_game(), []
    image = nc.build_image()
    pristine_site = game.read(SITE, 5)
    pristine_site2 = game.read(nc.SITE2, 5)
    clean.append((SITE, pristine_site))
    clean.append((nc.SITE2, pristine_site2))
    clean.append((nc.CAVE, game.read(nc.CAVE, len(image))))

    def restore():
        for address, data in clean:
            game.write(address, data)

    # 1. The default settings install: cave first, then the site.
    lines, _, writes = tm.run(game, source)
    result = installed(lines)
    assert "gap %d" % nc.DEFAULT_THRESHOLD in result, result
    assert "digest %d/%dd" % (nc.DEFAULT_DIGEST_MAX, nc.DEFAULT_DIGEST_DAYS) in result, result
    assert "flags 0x%04x" % nc.DEFAULT_FLAGS in result, result
    assert writes == [(nc.CAVE, len(image)), (SITE, 5), (nc.SITE2, 5)], writes
    assert game.read(nc.CAVE, len(image)) == image
    assert game.read(SITE, 5) == nc.patched_site(), game.read(SITE, 5).hex()
    assert game.read(nc.SITE2, 5) == nc.patched_site2(), \
        game.read(nc.SITE2, 5).hex()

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

    # 4b. A tampered After-match site writes nothing either.
    restore()
    game.write(nc.SITE2, b"\xe8\x00\x00\x00\x00")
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

    # 6c. v4 caps, preset, reserve, OVR, boost & non-boolean toggles: no writes.
    for sname, sbad in (("PRESET", '"bogus"'),
                        ("DIGEST_MAX", "-1"), ("DIGEST_MAX", "61"),
                        ("DIGEST_DAYS", "0"), ("DIGEST_DAYS", "8"),
                        ("RESERVE_SLOTS", "101"), ("STAR_MIN_OVR", "100"),
                        ("MAX_SIGNINGS", "41"), ("MAX_BIDS", "31"),
                        ("MAX_BUZZ", "-1"), ("MAX_WATCH", "31"),
                        ("MAX_SURGE", "11"), ("MAX_BREAK", "11"),
                        ("MAX_STARS", "41"),
                        ("BOOST_WINDOW", "6"), ("BOOST_DEADLINE", "7"),
                        ("WORLD_HEADLINE", '"yes"'), ("TRANSFER_BOOST", "1")):
        restore()
        lines, _, writes = tm.run(game, set_setting(source, sname, sbad))
        assert not writes, (sname, sbad, writes)
        assert tm.results(lines)[0].startswith(
            "RESULT: nothing written. Settings:"), (sname, sbad, lines[-1])

    # 7. The correct patch already in place: already installed, no writes.
    restore()
    game.write(SITE, nc.patched_site())
    lines, _, writes = tm.run(game, source)
    assert not writes, writes
    assert "already installed" in tm.results(lines)[0], lines[-1]
    restore()

    # 7b. The same through the After-match site alone.
    restore()
    game.write(nc.SITE2, nc.patched_site2())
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

    # 8b. A failed After-match site write puts both sites back to vanilla.
    restore()
    patched2 = nc.patched_site2()
    failed = [False]

    def sticky2(address):
        if address != nc.SITE2:
            return True
        if not failed[0]:
            failed[0] = True
            game.write(nc.SITE2, patched2[:-1] + bytes([patched2[-1] ^ 0x80]))
            return False
        return True

    lines, _, writes = tm.run(game, source, sticky=sticky2)
    assert tm.results(lines)[-1].startswith("RESULT: a change did not go in."), lines[-1]
    assert "Both sites restored." in lines[-1], lines[-1]
    assert game.read(nc.SITE2, 5) == pristine_site2, game.read(nc.SITE2, 5).hex()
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
        self.member_ok = True
        self.rumor_step_calls = []
        self.formats = []
        self.feed = []
        self.mode_obj = g.alloc(size=0x40)
        # v1's size: the cave scans all 9000 fixtures, but reads past this
        # block land in the emulator's mapped heap (zeros -> no match), and
        # the test fixtures themselves sit inside the block
        self.mode = g.alloc(size=0xF50000)
        self.club_rec = g.alloc(size=0x100)
        g.write(self.mode_obj + MODE_OFF, struct.pack("<I", self.mode))
        # batch B v2: vanilla's channel writer reads the slot config from
        # *(mode_obj + 0x34) + 0x53bc0 + ctx*0x520 (>>7 = the slot);
        # zeroed fields map both contexts to slot0 like the game's default
        self.slot_cfg = g.alloc(size=0x54100)
        g.write(self.mode_obj + 0x34, struct.pack("<I", self.slot_cfg))
        g.write(self.slot_cfg + nc.SLOT_CFG, struct.pack("<I", 0))
        g.write(self.slot_cfg + nc.SLOT_CFG + nc.SLOT_STRIDE,
                struct.pack("<I", 0))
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
        # the match in focus: day-begin has cleared it
        g.write(self.mode + nc.AM_CHANNEL, struct.pack("<H", 0xFFFF))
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

    def add_fixture(self, cid, rnd=nc.ROUND_DECISIVE, date=(2026, 4, 1),
                    own=None, home=0, away=0, played=False):
        """A fixture: own number at +0, comp at +4, round at +6, date at +8,
        teams at +0xc / +0x10; played sets round bit 14 (has a result)."""
        off = self.mode + nc.OFF_FIXTURES + self.fix_n * nc.FIXTURE_REC
        if own is None:
            own = self.fix_n
        if played:
            rnd |= nc.PLAYED_BIT
        self.g.write(off + 0, struct.pack("<H", own))
        self.g.write(off + 4, struct.pack("<H", cid))
        self.g.write(off + 6, struct.pack("<H", rnd))
        self.g.write(off + 8, struct.pack("<HBB", *date))
        self.g.write(off + 0xC, struct.pack("<H", home))
        self.g.write(off + 0x10, struct.pack("<H", away))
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
        # the member test runs inside fcn_0385d79a, whose internals
        # reach the game's mode object through fcn_0381c0e5 -- replaced
        # for the replay check -- so the cave's call is answered here
        # (the real function is the game's own; it works in-game)
        g.replace(nc.FCN_MEMBER, lambda gm, arg: 1 if self.member_ok else 0)
        # the rumor step walks live candidate lists the synthetic world
        # does not have; the call itself is what the cave must make
        def rumor_step(gm, arg):
            from unicorn.x86_const import UC_X86_REG_ECX
            assert gm.mu.reg_read(UC_X86_REG_ECX) == self.mode, "FCN_RUMOR_STEP ecx"
            self.rumor_step_calls.append(1)
            return 0
        g.replace(nc.FCN_RUMOR_STEP, rumor_step)

        def club_rec(gm, arg):
            from unicorn.x86_const import UC_X86_REG_ECX
            assert gm.mu.reg_read(UC_X86_REG_ECX) == self.mode, "FCN_CLUB_REC ecx"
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

    def run_am(self):
        """Run the After-match block (site2's cave block) directly."""
        self.stubs()
        return self.g.call(nc.AM_ADDR, args=(), ecx=0)

    def rollover(self, day):
        """Advance the simulated day the way the game's day-begin does:
        the stubbed FCN_TODAY follows self.day, and the date globals the
        rank, leader and window posts stamp into +0x1c move with it --
        the record table itself is never cleared, exactly as shipped."""
        self.day = day
        packed = struct.pack("<HBB", *day)
        self.g.write(nc.POST_ARG10, packed)
        self.g.write(nc.WINDOW_ARG4, packed)

    def channel(self):
        return struct.unpack("<H", self.g.read(
            self.mode + nc.AM_CHANNEL, 2))[0]


def golden_record(world, kind=None):
    """The record vanilla's armer writes, field for field from the poster's
    own code: pointer args dereference the game's constants (read back from
    the emulator), the locals are the zeros fcn_03676016 sets. The 0x44
    and 0x45 posts share every argument, so only the kind differs."""
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00,
                     nc.KIND_RANK if kind is None else kind)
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
    # batch E's leader card arms alongside on any day -- its own test
    # covers the record, here it must not displace v1's
    assert kinds[1] == nc.KIND_LEADER, kinds[:3]
    # batch H's daily staff card takes the next free slot
    assert kinds[2] == nc.KIND_STAFF, kinds[:4]
    assert kinds[3:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 3), "three records"

    # 2. Every gate, on its own, stops the rank arm (replay ran). The
    #    leader card has its own gates and may arm here; nothing else
    #    may change.  Batch J: a gap below THRESHOLD and a missing
    #    reference no longer stop the arm -- they select the standing
    #    card -- so they moved out of this list.
    gates = [
        ("disabled", dict(enable=0)),
        ("not ML", dict(ml_kind=0xb)),
        ("event 31 today", dict(event31=True)),
        ("0x44 already pending", dict(has_kind=True)),
        ("user club unranked", dict(user_id=9999)),         # club_rank misses
        ("mode object missing", dict(mode_null=True)),
    ]
    for name, kw in gates:
        w = World(fresh_game(), **kw)
        before = w.read_kinds()
        w.run()
        after = w.read_kinds()
        # v1's arm stayed stopped: no rank record may appear
        assert after.count(nc.KIND_RANK) == before.count(nc.KIND_RANK), name
        # and the only change any of these worlds may show is the
        # batch-E leader card and the batch-H staff card filling free
        # slots (their own gates)
        diff = [(i, b, a) for i, (b, a) in enumerate(zip(before, after))
                if b != a]
        assert all(b == nc.KIND_FREE and a in (nc.KIND_LEADER,
 nc.KIND_STAFF)
                   for _, b, a in diff), (name, diff)
        assert "replay" in w.events, (name, w.events)

    # 3. The boundary: a gap of exactly THRESHOLD arms the movement
    #    card, at slot0, and stores the place back into the reference.
    w = World(fresh_game(), place=9, ref=12)                # gap 3 == 3
    w.run()
    assert w.read_kinds()[0] == nc.KIND_RANK, "gap == THRESHOLD must arm"
    assert struct.unpack("<I", w.g.read(w.mode + nc.OFF_REF, 4))[0] == 9, \
        "the movement card stores the reference"

    # 4. THRESHOLD = 0 makes every gap a movement (never below 0).
    w = World(fresh_game(), place=7, ref=7, threshold=0)
    w.run()
    assert w.read_kinds()[0] == nc.KIND_RANK, "THRESHOLD = 0 must arm"

    # 4b. Batch J's standing card: a gap below THRESHOLD posts too --
    #     at the end of the run (the movement arm stayed quiet), and
    #     the reference is left alone so the reader renders the live
    #     gap from state.
    w = World(fresh_game(), place=11, ref=12)               # gap 1 < 3
    w.run()
    kinds = w.read_kinds()
    assert kinds[0] == nc.KIND_LEADER and kinds[1] == nc.KIND_STAFF, kinds[:4]
    assert kinds[2] == nc.KIND_RANK, kinds[:4]              # the backfill
    assert struct.unpack("<I", w.g.read(w.mode + nc.OFF_REF, 4))[0] == 12, \
        "the standing card never writes the reference"

    # 4c. No reference yet: the run initializes it with the place (the
    #     write vanilla's event-31 armer would have done) and the
    #     standing card arms with a zero gap.
    w = World(fresh_game(), ref=0)
    w.run()
    kinds = w.read_kinds()
    assert nc.KIND_RANK in kinds, kinds[:4]
    place = w.ids.index(w.user_id) + 1
    assert struct.unpack("<I", w.g.read(w.mode + nc.OFF_REF, 4))[0] == place, \
        "a zero reference is initialized with the place"

    # 4d. The mirrors agree with the cave on both cards.
    assert nc.should_arm(1, 0xC, False, 9, 12, 3, False) is True
    assert nc.should_arm(1, 0xC, False, 11, 12, 3, False) is False
    assert nc.should_arm(1, 0xC, False, 7, 0, 3, False) is False   # gap 0
    assert nc.should_arm(1, 0xC, False, 7, 7, 0, False) is True    # T=0
    assert nc.should_arm_standing(1, 0xC, False, 11, 12, 3, False) is True
    assert nc.should_arm_standing(1, 0xC, False, 9, 12, 3, False) is False
    assert nc.should_arm_standing(1, 0xC, False, 7, 0, 3, False) is True
    assert nc.should_arm_standing(1, 0xC, True, 11, 12, 3, False) is False
    assert nc.should_arm_standing(1, 0xD, False, 11, 12, 3, False) is False
    assert nc.should_arm_standing(1, 0xC, False, 11, 12, 3, True) is False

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
    fixture; the reference equals the place so batch I's any-day
    ranking arm stays quiet and only the story can post."""
    kw.setdefault("day", (2026, 3, 2))
    kw.setdefault("ref", 7)                     # place 7 -> gap 0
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
    # batch E's leader card arms alongside (its own test covers it)
    assert kinds[1] == nc.KIND_LEADER, kinds[:3]
    assert kinds[2] == nc.KIND_STAFF, kinds[:4]
    # batch J's standing card backfills the day's fifth slot: this
    # world's reference equals the place, so only the end-of-run
    # standing arm can post the ranking record
    assert kinds[3] == nc.KIND_RANK, kinds[:5]
    assert kinds[4:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 4), "four records"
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
        after = w.read_kinds()
        # the story arm stayed stopped; the only change these worlds may
        # show is the batch-E leader card, the batch-H staff card and
        # batch J's standing ranking card filling free slots
        assert after.count(nc.KIND_STORY) == before.count(nc.KIND_STORY), \
            name
        diff = [(i, b, a) for i, (b, a) in enumerate(zip(before, after))
                if b != a]
        assert all(b == nc.KIND_FREE and a in (nc.KIND_LEADER,
 nc.KIND_STAFF,
                                               nc.KIND_RANK)
                   for _, b, a in diff), (name, diff)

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
    # batch E's leader card takes the next free slot, batch H's staff
    # card the one after, batch J's standing card the one after that
    assert kinds[2] == nc.KIND_LEADER, kinds[:4]
    assert kinds[3] == nc.KIND_STAFF, kinds[:4]
    assert kinds[4] == nc.KIND_RANK, kinds[:5]
    assert kinds[5:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 5)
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
    # batch E's leader card takes the next free slot, batch H's staff
    # card the one after
    assert kinds[2] == nc.KIND_LEADER, kinds[:4]
    assert kinds[3] == nc.KIND_STAFF, kinds[:4]
    assert kinds[4:] == [nc.KIND_FREE] * (nc.NEWS_SLOTS - 4)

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


def test_cave_am():
    # batch B: the After-match block fills the empty match-in-focus
    # channel with yesterday's finished world match, and with nothing else
    YDAY, TODAY_D = (2026, 3, 2), (2026, 3, 3)

    def packed(day):
        return day[0] | (day[1] << 16) | (day[2] << 24)

    def world(**kw):
        kw.setdefault("day", TODAY_D)
        return World(fresh_game(), **kw)

    cases = []

    def case(name, make, want_channel, ref_fixtures=None, ref_enable=1,
             ref_channel=0xFFFF):
        cases.append((name, make, want_channel, ref_fixtures, ref_enable,
                      ref_channel))

    case("yesterday's finished world match fills the channel",
         lambda: (lambda w: (w.add_fixture(100, date=YDAY, own=7,
                                           home=2000, away=3000,
                                           played=True), w)[1])(world()),
         0xFFFF if False else 7,
         [(7, 100, nc.PLAYED_BIT, packed(YDAY), 2000, 3000)])

    def disabled():
        w = world(enable=0)
        w.add_fixture(100, date=YDAY, own=7, home=2000, away=3000,
                      played=True)
        return w
    case("ENABLE = 0 leaves the channel alone", disabled, 0xFFFF,
         [(7, 100, nc.PLAYED_BIT, packed(YDAY), 2000, 3000)], ref_enable=0)

    def claimed():
        w = world()
        w.add_fixture(100, date=YDAY, own=7, home=2000, away=3000,
                      played=True)
        w.g.write(w.mode + nc.AM_CHANNEL, struct.pack("<H", 0x1234))
        return w
    case("a claimed channel is left alone", claimed, 0x1234,
         [(7, 100, nc.PLAYED_BIT, packed(YDAY), 2000, 3000)],
         ref_channel=0x1234)

    def today_fixture():
        w = world()
        w.add_fixture(100, date=TODAY_D, own=7, home=2000, away=3000,
                      played=True)
        return w
    case("today's match is not yesterday's story", today_fixture, 0xFFFF)

    def unplayed():
        w = world()
        w.add_fixture(100, date=YDAY, own=7, home=2000, away=3000,
                      played=False)
        return w
    case("an unplayed fixture has no result to show", unplayed, 0xFFFF)

    def own_match():
        w = world()
        w.add_fixture(100, date=YDAY, own=7, home=w.user_id, away=3000,
                      played=True)
        w.add_fixture(100, date=YDAY, own=8, home=2000, away=3000,
                      played=True)
        return w
    case("the user's own match is skipped, the next world match wins",
         own_match, 8,
         [(7, 100, nc.PLAYED_BIT, packed(YDAY), w_user, 3000)
          for w_user in (0,)] and
         [(8, 100, nc.PLAYED_BIT, packed(YDAY), 2000, 3000)])

    def special():
        w = world()
        w.add_fixture(0x67, date=YDAY, own=7, home=2000, away=3000,
                      played=True)
        return w
    case("the special competitions are never the story", special, 0xFFFF)

    def rollover():
        w = world(day=(2026, 1, 1))
        w.add_fixture(100, date=(2025, 12, 31), own=9, home=2000,
                      away=3000, played=True)
        return w
    case("new year's eve rolls back to the 31st of December",
         rollover, 9,
         [(9, 100, nc.PLAYED_BIT, packed((2025, 12, 31)), 2000, 3000)],
         ref_enable=1)

    for name, make, want_channel, ref_fixtures, ref_enable, ref_channel in cases:
        w = make()
        w.run_am()
        got = w.channel()
        assert got == want_channel, "%s: channel %#x != %#x" % (
            name, got, want_channel)
        ref = nc.should_am_fill(ref_enable, ref_channel,
                                ref_fixtures or [],
                                packed(w.day), w.user_id)
        # the reference must agree with the cave: it picks the same id on
        # the positive paths and stays quiet on every gate
        want_ref = None if want_channel in (0xFFFF, 0x1234) else want_channel
        if ref is None:
            assert want_ref is None, "%s: reference stayed quiet" % name
        else:
            assert ref == want_ref, "%s: reference %#x != expected %#x" % (
                name, ref, want_ref)
        print("   am: %s" % name)

    # batch B v2: the writer fills every slot the config maps, the way
    # fcn_036101d9 does -- ctx0 -> slot1, ctx1 disabled: slot1 only
    w = world()
    w.add_fixture(100, date=YDAY, own=7, home=2000, away=3000, played=True)
    w.g.write(w.slot_cfg + nc.SLOT_CFG, struct.pack("<I", 0x80))
    w.g.write(w.slot_cfg + nc.SLOT_CFG + nc.SLOT_STRIDE,
              struct.pack("<I", 0xFF << 7))
    w.run_am()
    slot0 = w.channel()
    slot1 = struct.unpack("<H", w.g.read(w.mode + nc.AM_CHANNEL + 2, 2))[0]
    assert (slot0, slot1) == (0xFFFF, 7), (hex(slot0), hex(slot1))
    print("   am: the channel fills every configured slot (v2)")

    # the replay happened: the entry must continue with fcn_0381c0e5's result
    w = world()
    w.add_fixture(100, date=YDAY, own=7, home=2000, away=3000, played=True)
    w.run_am()
    assert "replay" in w.events, w.events
    assert w.channel() == 7
    print("ok 6: the After-match block fills only yesterday's world match")


def test_reader_am():
    # The game's own After-match builder (fcn_036bad39) formats the world
    # match the block put in the channel: the AM text family comes out and
    # the lines reach the feed. The sentence helper is answered with an
    # empty sentence so the game's string pools are not needed; everything
    # before it -- the channel read, fcn_03822b3f's id lookup, the gates,
    # the sides -- runs for real.
    from unicorn import UC_HOOK_CODE
    YDAY, TODAY_D = (2026, 3, 2), (2026, 3, 3)
    w = World(fresh_game(), day=TODAY_D)
    w.add_fixture(100, date=YDAY, own=7, home=2000, away=3000, played=True)
    w.stubs()
    w.run_am()
    assert w.channel() == 7, hex(w.channel())
    g = w.g
    g.replace(nc.FCN_REPLAY, lambda gm, arg: w.mode_obj)

    formats, feeds = [], []
    g.replace(0x033A3637, lambda gm, arg: (formats.append(
        (gm.read(arg(0), 0x40), arg(1))), 0)[1])
    g.replace(0x02BCC1C9, lambda gm, arg: (feeds.append(
        gm.read(arg(0), 0x40)), 0)[1])
    g.replace(0x03807EE4, lambda gm, arg: 0)
    g.replace(0x03855998, lambda gm, arg: 0)
    g.replace(0x03822969, lambda gm, arg: w.club_rec)
    g.replace(0x03857DFB, lambda gm, arg: 1)
    g.replace(0x03863000, lambda gm, arg: 0)
    g.replace(0x0383826A, lambda gm, arg: 0)
    sent = g.alloc(size=16)
    g.replace(0x036C31F1, lambda gm, arg: sent)
    g.replace(0x02BDDABE, lambda gm, arg: 0)

    # a runaway walk fails loudly instead of hanging the suite
    steps = [0]

    def watch(uc, address, size, user_data):
        steps[0] += 1
        if steps[0] > 4_000_000:
            uc.emu_stop()
    g.mu.hook_add(UC_HOOK_CODE, watch)

    g.call(0x036BAD39, args=(), ecx=w.mode_obj)
    assert steps[0] < 4_000_000, "the builder walked past four million steps"
    texts = [t for _, t in formats]
    assert texts, "the After-match builder formatted nothing"
    for t in texts:
        assert t in (0x11400E7, 0x11400E8, 0x11400E9), hex(t)
    assert len(feeds) >= 1, "no line reached the feed"
    print("ok 7: fcn_036bad39 formats the cave's world match "
          "(texts %s, %d feeds)" % (",".join(hex(t) for t in texts),
                                    len(feeds)))


def test_cave_queue():
    # batch D: the day-begin path re-arms the rumor poster's once-bit only
    # while the queue is empty, and never touches the training step's bit
    def qworld(count=0, flag=1, **kw):
        w = World(fresh_game(), **kw)
        w.g.write(w.mode + nc.OFF_QUEUE_COUNT, struct.pack("<i", count))
        w.g.write(w.mode + nc.OFF_RUMOR_FLAG, struct.pack("<I", flag))
        return w

    def flag_of(w):
        return struct.unpack("<I", w.g.read(w.mode + nc.OFF_RUMOR_FLAG, 4))[0]

    cases = [
        ("empty queue re-arms the poster", dict(count=0, flag=1), 0),
        ("both bits: only bit 0 is cleared", dict(count=0, flag=3), 2),
        ("a pending queue is left alone", dict(count=5, flag=1), 1),
        ("an already-clear bit stays clear", dict(count=0, flag=0), 0),
        ("only the training bit stays untouched", dict(count=0, flag=2), 2),
        ("ENABLE = 0 writes nothing", dict(count=0, flag=1, enable=0), 1),
    ]
    for name, kw, want in cases:
        count, flag = kw.get("count", 0), kw.get("flag", 1)
        enable = kw.get("enable", 1)
        w = qworld(count=count, flag=flag,
                   enable=enable, day=(2026, 3, 5))
        w.run()
        got = flag_of(w)
        assert got == want, "%s: flag %#x != %#x" % (name, got, want)
        ref = nc.should_retune_rumor_queue(enable, count, flag)
        if enable and count == 0 and (flag & 1):
            assert ref is True, name
        else:
            assert ref is False, name
        print("   queue: %s" % name)

    # the Python reference, directly
    assert nc.should_retune_rumor_queue(1, 0, 1) is True
    assert nc.should_retune_rumor_queue(1, 1, 1) is False
    assert nc.should_retune_rumor_queue(1, 0, 0) is False
    assert nc.should_retune_rumor_queue(0, 0, 1) is False

    # batch J: the block also runs the game's own rumor step while the
    # queue is empty -- the wrapper fcn_036250cf the after-match
    # day-end step calls -- and never while something is pending
    for count, want in ((0, True), (3, False)):
        w = qworld(count=count, flag=1, day=(2026, 3, 5))
        w.run()
        assert bool(w.rumor_step_calls) is want, \
            "queue count %d: %r" % (count, w.rumor_step_calls)
        assert nc.should_run_rumor_step(1, count) is want
    w = qworld(count=0, flag=1, enable=0, day=(2026, 3, 5))
    w.run()
    assert not w.rumor_step_calls, "ENABLE = 0 must not run the rumor step"
    assert nc.should_run_rumor_step(0, 0) is False
    assert nc.should_run_rumor_step(1, 0) is True
    print("ok 8: the queue block re-arms the rumor poster only when empty "
          "and runs the game's rumor step")


def test_cave_leader():
    # batch E: the day-begin block arms the leader card (kind 0x45) with
    # fcn_03676016's own second post -- byte for byte the same arguments
    # as the 0x44 post, only the kind local differs -- and only while the
    # record is missing: the readers treat it as a trigger and name the
    # live leader from mode state on every render, so one arm is enough.
    w = story_world()
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    kinds = w.read_kinds()
    assert kinds.count(nc.KIND_LEADER) == 1, kinds[:4]
    slot = kinds.index(nc.KIND_LEADER)
    got = w.read_record(slot)
    want = golden_record(w, kind=nc.KIND_LEADER)
    assert got == want, (got.hex(), want.hex())
    assert kinds.count(nc.KIND_STORY) == 1, "the story still arms"

    # a second run finds the record pending and writes nothing
    w.run()
    kinds = w.read_kinds()
    assert kinds.count(nc.KIND_LEADER) == 1, "one leader record"
    assert kinds.count(nc.KIND_STORY) == 1, "one story record"

    # ENABLE = 0: no leader record
    w2 = story_world(enable=0)
    w2.add_comp(0x40)
    w2.add_fixture(0x40)
    w2.run()
    assert w2.read_kinds().count(nc.KIND_LEADER) == 0, "disabled"

    # the Python reference agrees on every case
    assert nc.should_arm_leader(1, False) is True
    assert nc.should_arm_leader(1, True) is False
    assert nc.should_arm_leader(0, False) is False
    assert nc.should_arm_leader(0, True) is False
    print("ok 9: the leader card arms once with vanilla's own pushes and "
          "never twice")


def test_reader_general():
    """The General board's own readers against the cave's records.

    fcn_03685f6c formats the ranking card from the kind-0x44 record
    (header 0x11601bb, then the improved line 0x11401c4/c5 -- place 7
    against the stored reference 12), and fcn_036866a1 / fcn_03686a42
    format the leader card from the kind-0x45 record the batch-E block
    posts (0x11601bd and 0x11601be + 0x11401cc/cd). These three
    builders alone put four cards on the daily feed; the state builders
    and the match-in-focus card add the rest.
    """
    w = story_world(day=(2026, 3, 1), ref=12)  # gap 5: the rank block
    w.add_comp(0x40)                           # arms as well
    w.add_fixture(0x40)
    w.run()
    kinds = w.read_kinds()
    assert nc.KIND_RANK in kinds, kinds[:4]
    assert nc.KIND_LEADER in kinds, kinds[:4]

    g = w.g
    mode = w.mode
    place = w.ids.index(w.user_id) + 1

    # the screen's parameter block: table start, table end, today's day
    param = g.alloc(size=0x40)
    start = mode + nc.OFF_NEWS
    g.write(param + 0x10, struct.pack("<I", start))
    g.write(param + 0x14, struct.pack("<I", start + nc.NEWS_SLOTS * nc.NEWS_REC))
    g.write(param + 0x20, struct.pack("<I", 500))

    formats, posts = [], []

    def capture_text(gm, arg):
        formats.append(arg(1))
        return 0

    g.replace(nc.FCN_REPLAY, lambda gm, arg: mode_obj_block(g, mode))
    g.replace(0x03676372,
              lambda gm, arg: (gm.write(arg(0), struct.pack("<I", w.user_id)),
                               arg(0))[1])
    g.replace(0x03138333, lambda gm, arg: place)      # the ranking query
    g.replace(0x031383C1, lambda gm, arg: 1)          # the id is valid
    g.replace(0x03822969, lambda gm, arg: w.club_rec)

    def id_pair(gm, arg):
        gm.write(arg(0), struct.pack("<II", 0x1234, 0))
        return arg(0)

    g.replace(0x02B15B9E, id_pair)                    # leader != user club
    g.replace(0x033A3637, capture_text)

    def post_70(gm, arg):
        posts.append(0x035D5070)
        return 0

    def post_a0(gm, arg):
        posts.append(0x035D50A0)
        return 0

    g.replace(0x035D5070, post_70)
    g.replace(0x035D50A0, post_a0)
    for addr in (0x02BCC1C9, 0x03554793, 0x038E6C48, 0x0329E604,
                 0x0329E510, 0x02BC5B9A, 0x02BCC2B9):
        g.replace(addr, lambda gm, arg: 0)

    # the ranking reader: header + the improved line, two feed posts.
    # Batch J's movement arm stored the place back into the reference
    # during the run; the render test keeps vanilla's pre-run number so
    # the reader formats the improved line.
    g.write(mode + nc.OFF_REF, struct.pack("<I", 12))
    g.call(0x03685F6C, args=(), ecx=param)
    assert formats == [0x11601BB, 0x11401C4, 0x11401C5], \
        [hex(x) for x in formats]
    assert posts == [0x035D5070, 0x035D50A0], [hex(x) for x in posts]

    # the first leader reader: one card naming the live leader
    formats, posts = [], []
    g.call(0x036866A1, args=(), ecx=param)
    assert formats == [0x11601BD], [hex(x) for x in formats]
    assert posts == [0x035D5070], [hex(x) for x in posts]

    # the second leader reader: two more cards from the same record
    formats, posts = [], []
    g.call(0x03686A42, args=(), ecx=param)
    assert formats == [0x11601BE, 0x11401CC, 0x11401CD], \
        [hex(x) for x in formats]
    assert posts == [0x035D5070, 0x035D50A0], [hex(x) for x in posts]

    print("ok 10: the General board's own builders format the cave's "
          "records -- four cards from two records")


def golden_deal_record(world, pair_lo, pair_hi, buyer, date=None):
    """The kind-0x2c record fcn_03652df0 posts, field for field from the
    poster's own writes: the pair and buyer through the cave's pointers,
    DEAL_ARG5/ARG6 read back from the emulator, the packed date from
    FCN_TODAY (the same value the cave's arg4 points at)."""
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    if date is None:
        out = g.alloc(size=4)
        g.call(nc.FCN_TODAY, args=(out,))
        date = struct.unpack("<I", g.read(out, 4))[0]

    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00, nc.KIND_DEAL)
    struct.pack_into("<I", rec, 0x04, pair_lo)
    struct.pack_into("<I", rec, 0x08, pair_hi)
    struct.pack_into("<I", rec, 0x0c, buyer)
    struct.pack_into("<H", rec, 0x10, u16(nc.DEAL_ARG6))
    struct.pack_into("<I", rec, 0x14, u32(nc.DEAL_ARG6 + 4))
    struct.pack_into("<H", rec, 0x18, 0)          # arg3 local: zero
    struct.pack_into("<H", rec, 0x1a, 0)          # arg8 local: zero
    struct.pack_into("<I", rec, 0x1c, date)
    struct.pack_into("<H", rec, 0x20, u16(nc.DEAL_ARG5))
    return rec


def seed_deal(w, slot, lo, hi, step, buyer=0x10002):
    """One of the70 deal records the way negotiation_step walks them."""
    off = w.mode + nc.OFF_DEALS + slot * nc.DEAL_REC
    w.g.write(off + nc.OFF_DEAL_PAIR_LO, struct.pack("<I", lo))
    w.g.write(off + nc.OFF_DEAL_PAIR_HI, struct.pack("<I", hi))
    w.g.write(off + nc.OFF_DEAL_BUYER, struct.pack("<I", buyer))
    w.g.write(off + nc.OFF_DEAL_STEP, struct.pack("<I", step))
    # the reader only formats the card when the record's state nibble
    # (*(u32*)(rec + 0x14) & 0xf) reads6
    w.g.write(off + 0x14, struct.pack("<I", 6))
    return off


def test_cave_deal():
    # batch F: after the leader block the cave walks the70 deal records
    # and posts the Transfer board's signing card (kind 0x2c) with
    # fcn_03652df0's own arguments -- the pair, the buyer, the two
    # constants and the packed date -- for every deal at one of the three
    # steps fcn_03655628 posts on (1, 0x18, 0x19), never for an empty or
    # configured-user pair, and never while a record with the same player
    # pair is pending.
    w = story_world()
    seed_deal(w, 0, 0x1234, 0, 1)                 # empty pair: no post
    seed_deal(w, 1, 0x2345, 1, 2)                 # another step: no post
    seed_deal(w, 2, 0x3456, 2, 1)                 # posts
    w.run()
    kinds = w.read_kinds()
    assert kinds.count(nc.KIND_DEAL) == 1, kinds[:6]
    got = w.read_record(kinds.index(nc.KIND_DEAL))
    want = golden_deal_record(w, 0x3456, 2, 0x10002)
    assert got == want, (got.hex(), want.hex())
    assert kinds.count(nc.KIND_LEADER) == 1, "the leader arms alongside"

    # steps 0x18 and 0x19 post too, and a second run finds the pair
    # pending instead of stacking a copy
    w2 = story_world()
    seed_deal(w2, 0, 0x4567, 3, 0x18)
    w2.run()
    assert w2.read_kinds().count(nc.KIND_DEAL) == 1, "step 0x18"
    w2.run()
    assert w2.read_kinds().count(nc.KIND_DEAL) == 1, "same pair pending"

    w3 = story_world()
    seed_deal(w3, 0, 0x5678, 4, 0x19)
    w3.run()
    assert w3.read_kinds().count(nc.KIND_DEAL) == 1, "step 0x19"

    # two different pairs -> two records (the board picks one card)
    w4 = story_world()
    seed_deal(w4, 0, 0x6789, 5, 1)
    seed_deal(w4, 1, 0x789a, 6, 1)
    w4.run()
    assert w4.read_kinds().count(nc.KIND_DEAL) == 2, "two signings"

    # the configured user pair is never posted (fcn_03652df0's return);
    # each World carries its own emulator, so the globals go on w5's
    w5 = story_world()
    g5 = w5.g
    g5.write(nc.USER_PAIR_LO, struct.pack("<H", 0x6789) + b"\x00\x00")
    g5.write(nc.USER_PAIR_HI, struct.pack("<I", 5))
    seed_deal(w5, 0, 0x6789, 5, 1)                # the configured pair
    seed_deal(w5, 1, 0x9abc, 7, 1)                # another pair
    w5.run()
    kinds = w5.read_kinds()
    assert kinds.count(nc.KIND_DEAL) == 1, "user pair skipped"
    rec = w5.read_record(kinds.index(nc.KIND_DEAL))
    assert struct.unpack("<I", rec[4:8])[0] == 0x9abc, rec[4:8].hex()

    # ENABLE = 0: no deal record
    w6 = story_world(enable=0)
    seed_deal(w6, 0, 0xabcd, 8, 1)
    w6.run()
    assert w6.read_kinds().count(nc.KIND_DEAL) == 0, "disabled"

    # the Python reference agrees on every case
    assert nc.should_arm_deal(1, 1, 1, 2, 0xffff, 0, False) is True
    assert nc.should_arm_deal(1, 0x18, 1, 2, 0xffff, 0, False) is True
    assert nc.should_arm_deal(1, 2, 1, 2, 0xffff, 0, False) is False
    assert nc.should_arm_deal(1, 1, 1, 0, 0xffff, 0, False) is False
    assert nc.should_arm_deal(1, 1, 0x6789, 5, 0x6789, 5, False) is False
    assert nc.should_arm_deal(1, 1, 1, 2, 0xffff, 0, True) is False
    assert nc.should_arm_deal(0, 1, 1, 2, 0xffff, 0, False) is False
    print("ok 11: the deal walk posts the signing card vanilla's way, "
          "once per pair, never for the user")


def test_reader_deal():
    """The Transfer board's own builder against the cave's record.

    fcn_036a06b0 (InfoNewsTransfer) finds the kind-0x2c record, walks
    the deal table for the pair (state nibble 6 at +0x14), builds the
    card through the buyer and club gates, and formats the signing
    sentence: header 0x114023c plus one of two line pairs chosen by
    mode_random's bucket (0x114023d, or 0x114023e/0x114023f).
    """
    w = story_world()
    seed_deal(w, 0, 0x2abc, 9, 1, buyer=0x10002)
    w.run()
    kinds = w.read_kinds()
    assert nc.KIND_DEAL in kinds, kinds[:6]

    g, mode = w.g, w.mode
    # the user's club must not read as the player's (the exe default is
    # 0xffffffff, which player_club also returns for a player in no squad)
    g.write(0x24FF384, struct.pack("<I", 0x10001))
    # 0x24ff358 = 0 makes the reader return before formatting anything
    # (the vanilla transfer flow sets it for the deal it is reading)
    g.write(0x24FF358, struct.pack("<I", 1))

    param = g.alloc(size=0x40)
    start = mode + nc.OFF_NEWS
    g.write(param + 0x10, struct.pack("<I", start))
    g.write(param + 0x14,
            struct.pack("<I", start + nc.NEWS_SLOTS * nc.NEWS_REC))
    g.write(param + 0x20, struct.pack("<I", 500))

    formats = []

    def capture_text(gm, arg):
        formats.append(arg(1))
        return 0

    g.replace(nc.FCN_REPLAY, lambda gm, arg: mode_obj_block(g, mode))
    g.replace(0x033A3637, capture_text)
    # fcn_036c3939 gates the rest of the reader on a count <= 10
    g.replace(0x036C3939, lambda gm, arg: 1)
    # mode_random seeds from CRT srand/rand, which do not survive the
    # emulator; bucket 0 picks the first line pair
    bucket = [0]
    g.replace(0x03855998, lambda gm, arg: bucket[0])
    # team_record: a block whose +4 holds the club name the card prints
    trec = g.alloc(size=0x400)
    g.write(trec + 4, b"Test FC\x00")
    g.replace(0x03822969, lambda gm, arg: trec)
    # the string builders on the reader's path
    for addr in (0x02BCC1C9, 0x03554793, 0x038E6C48, 0x0329E604,
                 0x0329E510, 0x02BC5B9A, 0x02BCC2B9, 0x036C2E05):
        g.replace(addr, lambda gm, arg: 0)

    g.call(0x036A06B0, args=(), ecx=param)
    assert formats == [0x114023C, 0x114023D], [hex(t) for t in formats]

    # the other bucket: header plus the second line pair
    formats[:] = []
    bucket[0] = 0x1A
    g.call(0x036A06B0, args=(), ecx=param)
    assert formats == [0x114023C, 0x114023E, 0x114023F], \
        [hex(t) for t in formats]
    print("ok 12: the Transfer board's builder formats the cave's "
          "signing record -- texts 0x114023c+d / 0x114023c+e+f")


def golden_window_record(world):
    """The deadline-day card's field map (poster fcn_031538bf).

    kind <- *arg2 -> +0; pair <- *arg1 -> +4/+8; buyer <- *arg7 -> +0xc;
    *arg6 -> +0x10(u16)/+0x14(u32); *arg3 -> +0x18(u16); *arg8 -> +0x1a;
    *arg4 -> +0x1c(u32); *arg5 -> +0x20(u16).  The armer reads its
    arguments from day_end's globals, so seeding them seeds the record.
    Returns the expected record built from those seeds.
    """
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    g.write(nc.WINDOW_ARG1, struct.pack("<I", 0x0BADF00D))  # +4/+8
    g.write(nc.WINDOW_ARG7, struct.pack("<I", 0x77))        # +0xc
    g.write(nc.WINDOW_ARG6, struct.pack("<I", 0x1234))      # +0x10/+0x14
    g.write(nc.WINDOW_ARG4, struct.pack("<I", 0x55AA))      # +0x1c
    g.write(nc.WINDOW_ARG5, struct.pack("<I", 0x66))        # +0x20
    world.run()
    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00, nc.KIND_WINDOW)
    struct.pack_into("<I", rec, 0x04, u32(nc.WINDOW_ARG1))
    struct.pack_into("<I", rec, 0x08, u32(nc.WINDOW_ARG1 + 4))
    struct.pack_into("<I", rec, 0x0c, u32(nc.WINDOW_ARG7))
    struct.pack_into("<H", rec, 0x10, u16(nc.WINDOW_ARG6))
    struct.pack_into("<I", rec, 0x14, u32(nc.WINDOW_ARG6 + 4))
    struct.pack_into("<H", rec, 0x18, 0)          # arg3 local: zero
    struct.pack_into("<H", rec, 0x1a, 0)          # arg8 local: zero
    struct.pack_into("<I", rec, 0x1c, u32(nc.WINDOW_ARG4))
    struct.pack_into("<H", rec, 0x20, u16(nc.WINDOW_ARG5))
    return rec


def golden_staff_record(world):
    """The kind-0x27 staff card, field for field from the poster's writes.

    The cave mirrors fcn_036365e6's arguments: the day-end pair and
    text globals read back from the emulator, and arg4 pointing at the
    packed date FCN_TODAY writes -- the same value the cave's [ebp+0]
    holds, so the record's +0x1c date field carries today.  That date
    plus the kind is all fcn_0367c341's dispatch reads.
    """
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    world.run()
    out = g.alloc(size=4)
    g.call(nc.FCN_TODAY, args=(out,))
    date = struct.unpack("<I", g.read(out, 4))[0]

    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00, nc.KIND_STAFF)
    struct.pack_into("<I", rec, 0x04, u32(nc.STAFF_ARG1))
    struct.pack_into("<I", rec, 0x08, u32(nc.STAFF_ARG1 + 4))
    struct.pack_into("<I", rec, 0x0c, u32(nc.STAFF_ARG7))
    struct.pack_into("<H", rec, 0x10, u16(nc.STAFF_ARG6))
    struct.pack_into("<I", rec, 0x14, u32(nc.STAFF_ARG6 + 4))
    struct.pack_into("<H", rec, 0x18, 0)          # arg3 local: zero
    struct.pack_into("<H", rec, 0x1a, 0)          # arg8 local: zero
    struct.pack_into("<I", rec, 0x1c, date)
    struct.pack_into("<H", rec, 0x20, u16(nc.STAFF_ARG5))
    return rec


def test_cave_window():
    """Batch G: the deadline-day match card (kind 0x36).

    Armed only on 31 Jan / 31 Aug (the window's last day), only while
    no kind-0x36 record is pending and the day's news skip flag
    (mode+0xddcf04) is clear; the mode-id gate keeps it off the boards
    that never show it.
    """
    w = story_world(day=(2026, 1, 31))
    want = golden_window_record(w)
    kinds = w.read_kinds()
    assert nc.KIND_WINDOW in kinds, kinds[:6]
    got = w.read_record(kinds.index(nc.KIND_WINDOW))
    assert got == want, (got.hex(), want.hex())

    # the window's other half, and the day before / after
    for day, armed in (((2026, 8, 31), True),
                       ((2026, 1, 30), False),
                       ((2026, 8, 30), False),
                       ((2026, 2, 1), False)):
        ww = story_world(day=day)
        ww.run()
        assert (nc.KIND_WINDOW in ww.read_kinds()) is armed, day

    # the mode-id gate (0xc = Master League, 0xd = Business League)
    for mode_kind, armed in ((0xC, True), (0xD, True), (0x1, False),
                             (0x7, False)):
        ww = story_world(day=(2026, 1, 31), ml_kind=mode_kind)
        ww.run()
        assert (nc.KIND_WINDOW in ww.read_kinds()) is armed, mode_kind

    # the day's skip flag stops an armed day
    ww = story_world(day=(2026, 1, 31))
    ww.run()
    ww.g.write(ww.mode + nc.OFF_SKIP_FLAG, struct.pack("<I", 1))
    before = ww.read_kinds().count(nc.KIND_WINDOW)
    ww.run()
    assert ww.read_kinds().count(nc.KIND_WINDOW) == before, \
        "the skip flag must stop the armer"

    # same-day dedup: a kind-0x36 record stamped with the window post's
    # own +0x1c source disarms it -- an older year's card must not
    # (the deadline day comes round again)
    ww = story_world(day=(2026, 1, 31))
    rec = ww.mode + nc.OFF_NEWS
    ww.g.write(rec, struct.pack("<I", nc.KIND_WINDOW))
    ww.g.write(rec + 0x1c, ww.g.read(nc.WINDOW_ARG4, 4))
    ww.run()
    assert ww.read_kinds().count(nc.KIND_WINDOW) == 1, \
        "a pending kind-0x36 record must disarm the armer"
    ww = story_world(day=(2026, 1, 31))
    rec = ww.mode + nc.OFF_NEWS
    ww.g.write(rec, struct.pack("<I", nc.KIND_WINDOW))
    ww.g.write(rec + 0x1c, struct.pack("<I", 2025 | 1 << 16 | 31 << 24))
    ww.run()
    assert ww.read_kinds().count(nc.KIND_WINDOW) == 2, \
        "last year's kind-0x36 record must not disarm the armer"

    # the ENABLE gate mirrors the writer (packed: year|month<<16|day<<24)
    assert nc.should_arm_window(1, 0xC, 0x1F012026, 0, 0) is True
    assert nc.should_arm_window(1, 0xD, 0x1F082026, 0, 0) is True
    assert nc.should_arm_window(1, 0xC, 0x1E012026, 0, 0) is False
    assert nc.should_arm_window(1, 0xC, 0x01022026, 0, 0) is False
    assert nc.should_arm_window(1, 0xC, 0x1E082026, 0, 0) is False
    assert nc.should_arm_window(1, 0x7, 0x1F012026, 0, 0) is False
    assert nc.should_arm_window(1, 0xC, 0x1F012026, 1, 0) is False
    assert nc.should_arm_window(1, 0xC, 0x1F012026, 0, 1) is False
    assert nc.should_arm_window(0, 0xC, 0x1F012026, 0, 0) is False
    print("ok 13: the deadline-day card arms on 31 Jan/Aug only -- "
          "window, mode id, skip flag, pending dedup, ENABLE")


def test_reader_window():
    """The Competition board's builder against the cave's card.

    fcn_036acbc2 reads the focus channel, resolves the match (the World
    has no mode sub-object, so the resolution stub answers with the id
    the side pointer holds), checks the round, and formats the
    deadline-day card: header 0x11402c7 (team, goals, team), the
    names line 0x114035d, and a bucket-chosen tail.
    """
    w = story_world(day=(2026, 1, 31))
    # the reader's card is keyed on the focus match's round (+6 & 0xfff)
    w.add_fixture(100, rnd=0x36, date=(2026, 1, 30), own=7,
                  home=1002, away=1003, played=True)
    w.run()
    assert nc.KIND_WINDOW in w.read_kinds()

    g, mode = w.g, w.mode
    g.write(mode + nc.AM_CHANNEL, struct.pack("<h", 100))
    obj = mode_obj_block(g, mode)
    # fcn_036c22a0 refuses a zeroed sub-object
    g.write(obj + 8, struct.pack("<I", 1))
    g.replace(nc.FCN_REPLAY, lambda gm, arg: obj)

    formats = []

    def capture_text(gm, arg):
        formats.append((arg(1), arg(3)))
        return 0

    g.replace(0x033A3637, capture_text)
    g.replace(0x03807EE4, lambda gm, arg: 0)
    # mode_random's bucket: 0 picks the first tail line
    g.replace(0x03855998, lambda gm, arg: 0)
    trec = g.alloc(size=0x400)
    g.write(trec + 4, b"Test FC\x00")
    g.replace(0x03822969, lambda gm, arg: trec)
    g.replace(0x03857DFB, lambda gm, arg: 1)
    g.replace(0x03863000, lambda gm, arg: 0)
    g.replace(0x0383826A, lambda gm, arg: 0)
    sent = g.alloc(size=16)
    g.replace(0x036C31F1, lambda gm, arg: sent)
    g.replace(0x02BDDABE, lambda gm, arg: 0)

    def resolve(gm, arg):
        # the real fcn_03676372 resolves the match's side through the
        # mode sub-object; the emulator has no such object, so the
        # resolution answers with the id the side pointer (edi) holds
        edi = gm.reg("edi") & 0xffffffff
        gm.write(arg(0), gm.read(edi, 4))
        return arg(0)

    g.replace(0x03676372, resolve)
    for addr in (0x02BCC1C9, 0x03554793, 0x038E6C48, 0x0329E604,
                 0x0329E510, 0x02BC5B9A, 0x02BCC2B9, 0x036C2E05):
        g.replace(addr, lambda gm, arg: 0)

    g.call(0x036ACBC2, args=(), ecx=obj)
    texts = [t for t, _ in formats]
    assert texts == [0x11402C7, 0x114035D, 0x114035E], \
        [hex(t) for t in texts]
    # the header line carries the goal sums at arg(3)
    goals = formats[0][1]
    assert isinstance(goals, int)
    print("ok 14: the Competition board's builder formats the cave's "
          "deadline-day card -- texts 0x11402c7+35d+35e")


def test_cave_staff():
    """Batch H: the staff board's daily card (kind 0x27).

    Armed every day in Master League only (vanilla's reader
    fcn_0367c341 lives on the ML staff board), with the day's news
    skip flag clear and no kind-0x27 record pending.  The record is
    date-stamped with today at +0x1c, so the reader shows it only on
    the day it was armed.
    """
    w = story_world(day=(2026, 7, 15))
    want = golden_staff_record(w)
    kinds = w.read_kinds()
    assert nc.KIND_STAFF in kinds, kinds[:6]
    got = w.read_record(kinds.index(nc.KIND_STAFF))
    assert got == want, (got.hex(), want.hex())
    date = struct.unpack("<I", got[0x1c:0x20])[0]
    assert date == (2026 | 7 << 16 | 15 << 24), hex(date)

    # the mode-id gate: Master League only, unlike the window card
    for mode_kind, armed in ((0xC, True), (0xD, False),
                             (0x1, False), (0x7, False)):
        ww = story_world(day=(2026, 7, 15), ml_kind=mode_kind)
        ww.run()
        assert (nc.KIND_STAFF in ww.read_kinds()) is armed, mode_kind

    # the day's skip flag stops an ordinary day
    ww = story_world(day=(2026, 7, 15))
    ww.run()
    ww.g.write(ww.mode + nc.OFF_SKIP_FLAG, struct.pack("<I", 1))
    before = ww.read_kinds().count(nc.KIND_STAFF)
    ww.run()
    assert ww.read_kinds().count(nc.KIND_STAFF) == before, \
        "the skip flag must stop the armer"

    # same-day dedup: a kind-0x27 record stamped with TODAY disarms the
    # armer (an old one must not -- the table is never cleared)
    ww = story_world(day=(2026, 7, 15))
    rec = ww.mode + nc.OFF_NEWS
    ww.g.write(rec, struct.pack("<I", nc.KIND_STAFF))
    ww.g.write(rec + 0x1c, struct.pack("<I", 2026 | 7 << 16 | 15 << 24))
    ww.run()
    assert ww.read_kinds().count(nc.KIND_STAFF) == 1, \
        "a pending kind-0x27 record must disarm the armer"
    # while yesterday's card (any other date) lets it post again
    ww = story_world(day=(2026, 7, 15))
    rec = ww.mode + nc.OFF_NEWS
    ww.g.write(rec, struct.pack("<I", nc.KIND_STAFF))
    ww.g.write(rec + 0x1c, struct.pack("<I", 2026 | 7 << 16 | 14 << 24))
    ww.run()
    assert ww.read_kinds().count(nc.KIND_STAFF) == 2, \
        "an older kind-0x27 record must not disarm the armer"

    # the pure gate mirrors the writer
    assert nc.should_arm_staff(1, 0xC, 0, 0) is True
    assert nc.should_arm_staff(1, 0xD, 0, 0) is False
    assert nc.should_arm_staff(1, 0xC, 1, 0) is False
    assert nc.should_arm_staff(1, 0xC, 0, 1) is False
    assert nc.should_arm_staff(0, 0xC, 0, 0) is False
    print("ok 15: the staff card arms daily in Master League -- "
          "mode id, skip flag, pending dedup, ENABLE")


def test_reader_staff():
    """The ML staff board's builder against the cave's card.

    fcn_0367c341 takes today's date, walks the news vector, and
    formats every record whose +0x1c date field equals today.  The
    kind-0x27 card renders as body text 0x1d020b inside wrapper
    0x1120382 and lands in the staff feed.
    """
    w = story_world(day=(2026, 7, 15))
    w.run()
    assert nc.KIND_STAFF in w.read_kinds()
    g, mode = w.g, w.mode

    # the reader's pre-walk gates: fcn_0382b2c8's id resolves to a
    # record that is not the special +0x208 == 1 case, and
    # fcn_038af111 clears the reader to walk
    g.replace(0x0382B2C8, lambda gm, arg: 0)
    rec = g.alloc(size=0x400)
    g.write(rec, b"\x00" * 0x400)      # +0x208 must not read as 1
    g.replace(0x03822AB9, lambda gm, arg: rec)
    g.replace(0x038AF111, lambda gm, arg: 0)
    obj = mode_obj_block(g, mode)
    g.replace(nc.FCN_REPLAY, lambda gm, arg: obj)

    formats = []

    def capture_text(gm, arg):
        formats.append(arg(1))
        return 0

    g.replace(0x033A3637, capture_text)
    for addr in (0x02BCC1C9, 0x035D5060, 0x02BC5B9A, 0x038E6C48):
        g.replace(addr, lambda gm, arg: 0)

    # the vector the board hands the reader: begin/end over the staff
    # record's own slot (the leader card takes slot 0 on this world)
    vec = g.alloc(size=0x20)
    g.write(vec, b"\x00" * 0x20)
    slot = w.read_kinds().index(nc.KIND_STAFF)
    begin = mode + nc.OFF_NEWS + slot * nc.NEWS_REC
    g.write(vec + 0x10, struct.pack("<I", begin))
    g.write(vec + 0x14, struct.pack("<I", begin + nc.NEWS_REC))

    g.call(0x0367C341, args=(), ecx=vec)
    assert formats[:2] == [0x1D020B, 0x1120382], \
        [hex(t) for t in formats]
    print("ok 16: the staff board's builder formats the cave's daily "
          "card -- texts 0x1d020b+1120382")


def digest_world(**kw):
    """A world on a mid-season day with the career counter at 100 (so
    yesterday is calendar slot 99) and the reference at the place, so
    only the digest can add records."""
    kw.setdefault("day", (2026, 3, 15))
    kw.setdefault("ref", 7)
    w = World(fresh_game(), **kw)
    w.g.write(w.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 100))
    return w


def digest_slot(w, cid=0x40, rnd=0x33, played=True, cls=3, host=0xFFFF,
                flag214=0, member=True):
    """A qualifying competition, one fixture of it, and yesterday's
    calendar slot pointing at that fixture (the counter is 100)."""
    w.add_comp(cid, host=host)
    comp = w.mode + nc.OFF_COMP + (w.comp_n - 1) * nc.COMP_REC
    w.g.write(comp + 0x5C, struct.pack("<I", cls))
    w.g.write(comp + 0x214, struct.pack("<I", flag214))
    if member:
        w.g.write(comp + 0x148, struct.pack("<I", w.user_id))
        w.g.write(comp + 0x21E, struct.pack("<H", 1))
    w.add_fixture(cid, rnd=rnd, date=(2026, 3, 14), played=played)
    fid = w.fix_n - 1
    day_rec = w.mode + nc.OFF_CAL + 99 * nc.CAL_STRIDE
    n = struct.unpack("<H", w.g.read(day_rec + nc.CAL_COUNT, 2))[0]
    w.g.write(day_rec + n * 2, struct.pack("<h", fid))
    w.g.write(day_rec + nc.CAL_COUNT, struct.pack("<H", n + 1))
    return fid


def golden_digest_record(world, kind, subject, day=100):
    """The matchday card's field map (day_end's post at 0x0360c871):
    pair <- *arg1 -> +4/+8; buyer <- *arg7 -> +0xc; *arg6 ->
    +0x10(u16)/+0x14(u32); *arg3 -> +0x18 = the career-day counter;
    *arg8 -> +0x1a; *arg4 -> +0x1c = packed today; *arg5 -> +0x20 =
    the competition."""
    g = world.g

    def u32(va):
        return struct.unpack("<I", g.read(va, 4))[0]

    def u16(va):
        return struct.unpack("<H", g.read(va, 2))[0]

    rec = bytearray(nc.NEWS_REC)
    struct.pack_into("<I", rec, 0x00, kind)
    struct.pack_into("<I", rec, 0x04, u32(nc.DIGEST_ARG1))
    struct.pack_into("<I", rec, 0x08, u32(nc.DIGEST_ARG1 + 4))
    struct.pack_into("<I", rec, 0x0c, u32(nc.DIGEST_ARG7))
    struct.pack_into("<H", rec, 0x10, u16(nc.DIGEST_ARG6))
    struct.pack_into("<I", rec, 0x14, u32(nc.DIGEST_ARG6 + 4))
    struct.pack_into("<H", rec, 0x18, day)
    struct.pack_into("<H", rec, 0x1a, 0)
    struct.pack_into("<I", rec, 0x1c,
                     struct.unpack("<I", struct.pack("<HBB", *world.day))[0])
    struct.pack_into("<H", rec, 0x20, subject)
    return rec


def test_cave_digest():
    """Batch I: the matchday digest (kinds 0x16/0x17/0x18).

    Yesterday's played fixture of a stage-0x33/0x34/0x35 round in a
    competition passing day_end's three tests posts day_end's own
    record at day-begin: kind by stage word, subject the competition,
    day tag the career counter, +0x1c packed today. The member check
    (the two key-0x20e6fe6 lookups through fcn_0385d79a against the
    comp's +0x148 list), the played bit, the skip flag, the mode id,
    the pending kind+subject dedup, the calendar bound and ENABLE
    each stop it; the walk posts at most DIGEST_MAX cards.
    """
    # seed the shared focus globals so the record's pair is known
    w = digest_world()
    w.g.write(nc.DIGEST_ARG1, struct.pack("<I", 0x0BADF00D))
    w.g.write(nc.DIGEST_ARG7, struct.pack("<I", 0x77))
    w.g.write(nc.DIGEST_ARG6, struct.pack("<I", 0x1234))
    digest_slot(w, 0x40)
    want = golden_digest_record(w, nc.KIND_DAY16, 0x40)
    w.run()
    kinds = w.read_kinds()
    assert nc.KIND_DAY16 in kinds, kinds[:6]
    got = w.read_record(kinds.index(nc.KIND_DAY16))
    assert got == want, (got.hex(), want.hex())
    assert kinds.count(nc.KIND_DAY16) == 1, kinds[:8]

    # the stage word picks the kind
    for rnd, kind in ((0x34, nc.KIND_DAY17), (0x35, nc.KIND_DAY18)):
        ww = digest_world()
        digest_slot(ww, 0x40, rnd=rnd)
        ww.run()
        assert kind in ww.read_kinds(), (hex(rnd), ww.read_kinds()[:6])

    # Master League and Business League arm, other modes do not
    for mode_kind, armed in ((0xD, True), (0x1, False), (0x7, False)):
        ww = digest_world(ml_kind=mode_kind)
        digest_slot(ww, 0x40)
        ww.run()
        assert (nc.KIND_DAY16 in ww.read_kinds()) is armed, mode_kind

    # every gate, on its own, stops the digest
    setups = {
        "disabled": None,                       # enable=0, handled below
        "skip flag": lambda ww: (
            digest_slot(ww, 0x40),
            ww.g.write(ww.mode + nc.OFF_SKIP_FLAG, struct.pack("<I", 1))),
        "not played": lambda ww: digest_slot(ww, 0x40, played=False),
        "wrong stage": lambda ww: digest_slot(ww, 0x40, rnd=0x2E),
        "competition class": lambda ww: digest_slot(ww, 0x40, cls=0),
        "host set": lambda ww: digest_slot(ww, 0x40, host=0x1234),
        "comp flag word": lambda ww: digest_slot(ww, 0x40, flag214=0x80000),
        "member says no": lambda ww: (digest_slot(ww, 0x40),
                                      setattr(ww, "member_ok", False)),
        "empty calendar": lambda ww: (
            ww.add_comp(0x40),
            ww.add_fixture(0x40, rnd=0x33, date=(2026, 3, 14), played=True)),
        "counter zero": lambda ww: (
            digest_slot(ww, 0x40),
            ww.g.write(ww.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 0))),
        "counter past year": lambda ww: (
            digest_slot(ww, 0x40),
            ww.g.write(ww.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 400))),
    }
    for name, setup in setups.items():
        ww = digest_world(enable=0) if setup is None else digest_world()
        if setup is not None:
            setup(ww)
        ww.run()
        assert nc.KIND_DAY16 not in ww.read_kinds(), name

    # pending kind+subject dedup: a seeded kind-0x16/subject-0x40
    # record must stay the only one (the seed is the record)
    ww = digest_world()
    digest_slot(ww, 0x40)
    ww.seed_record(0, nc.KIND_DAY16, 0x40)
    ww.run()
    assert ww.read_kinds().count(nc.KIND_DAY16) == 1, \
        "a pending kind+subject record must disarm the armer"

    # a second run never doubles the card
    ww = digest_world()
    digest_slot(ww, 0x40)
    ww.run()
    ww.run()
    assert ww.read_kinds().count(nc.KIND_DAY16) == 1, "dedup across runs"

    # DEFAULT_DIGEST_MAX + 2 qualifying fixtures -> the configured cap holds
    ww = digest_world()
    for cid in range(0x41, 0x41 + nc.DEFAULT_DIGEST_MAX + 2):
        digest_slot(ww, cid)
    ww.run()
    assert ww.read_kinds().count(nc.KIND_DAY16) == nc.DEFAULT_DIGEST_MAX, \
        ww.read_kinds()[:15]

    # lowering OFF_DIGEST_MAX at runtime clamps cleanly to 6
    ww = digest_world()
    ww.g.write(nc.CAVE + nc.OFF_DIGEST_MAX, struct.pack("<I", 6))
    for cid in range(0x41, 0x48):
        digest_slot(ww, cid)
    ww.run()
    assert ww.read_kinds().count(nc.KIND_DAY16) == 6, \
        ww.read_kinds()[:10]

    # the Python reference agrees with the cave
    fixtures = {0: (0x40, 0x33, True)}
    comp = (3, -1, 0)
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0], fixtures, comp,
                                True, set()) is True
    assert nc.should_arm_digest(1, 0xD, 0, 100, [0],
                                {0: (0x40, 0x35, True)}, comp,
                                True, set()) is True
    assert nc.should_arm_digest(0, 0xC, 0, 100, [0], fixtures, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0x1, 0, 100, [0], fixtures, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 1, 100, [0], fixtures, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 0, [0], fixtures, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 366, [0], fixtures, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [-1], fixtures, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0],
                                {0: (0x40, 0x33, False)}, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0],
                                {0: (0x40, 0x2E, True)}, comp,
                                True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0], fixtures,
                                (0, -1, 0), True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0], fixtures,
                                (3, 0x1234, 0), True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0], fixtures,
                                (3, -1, 0x80000), True, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0], fixtures, comp,
                                False, set()) is False
    assert nc.should_arm_digest(1, 0xC, 0, 100, [0], fixtures, comp,
                                True, {(nc.KIND_DAY16, 0x40)}) is False
    print("ok 17: the matchday digest posts yesterday's results with "
          "day_end's recipe -- stage word, member check, every gate, cap")


def test_cave_floor():
    """The daily floor the user asked for: at least five cards a day.

    On a day with results the cave itself posts five records -- the
    story, the leader, the staff card, the digest and the standing
    ranking card (batch J) -- and on a quiet day with nothing to
    report it still posts three and runs the game's own rumor step
    for the fourth; the General board's state builders and the game's
    native training/rumor cards fill the rest of the feed in-game.
    """
    # a day with results: yesterday's played fixture plus a future
    # decisive fixture for the story
    w = digest_world()
    digest_slot(w, 0x40)                  # league result -> kind 0x16
    w.add_fixture(0x40)                   # future round-0x35 -> 0x19
    w.run()
    kinds = w.read_kinds()
    posted = [k for k in kinds if k != nc.KIND_FREE]
    for k in (nc.KIND_STORY, nc.KIND_LEADER, nc.KIND_STAFF,
              nc.KIND_DAY16, nc.KIND_RANK):
        assert k in kinds, (hex(k), [hex(x) for x in posted])
    assert len(posted) >= 5, [hex(x) for x in posted]
    # the ranking record here is the standing backfill (gap 0): it
    # must sit at the end, never ahead of the story
    assert kinds.index(nc.KIND_RANK) == len(posted) - 1, \
        [hex(x) for x in posted]

    # a quiet day: no fixture anywhere -- staff, leader and the
    # standing card, plus the game's rumor step called for the
    # Growth board's rumor card
    w = story_world()
    w.run()
    kinds = w.read_kinds()
    posted = [k for k in kinds if k != nc.KIND_FREE]
    assert nc.KIND_STAFF in kinds and nc.KIND_LEADER in kinds \
        and nc.KIND_RANK in kinds, [hex(x) for x in posted]
    assert len(posted) >= 3, [hex(x) for x in posted]
    assert w.rumor_step_calls, "the rumor step must run while the queue is empty"
    quiet_day1 = len(posted)

    # batch K: the floor must survive the calendar.  The news table is
    # never cleared (the poster only fills 0xff slots), so every daily
    # block dedups against its OWN date source: when the day moves,
    # the staff, leader and ranking cards must post again -- the staff
    # reader compares +0x1c against today, and without the repost its
    # card would vanish from the board after the first day.
    w.rollover((2026, 3, 16))
    w.run()
    kinds = w.read_kinds()
    posted = [k for k in kinds if k != nc.KIND_FREE]
    for k in (nc.KIND_STAFF, nc.KIND_LEADER, nc.KIND_RANK):
        assert kinds.count(k) == 2, (hex(k), [hex(x) for x in posted])
    assert len(posted) >= quiet_day1 + 3, [hex(x) for x in posted]
    assert len(posted) >= 6, [hex(x) for x in posted]
    assert w.rumor_step_calls, "the rumor step runs on the second day too"

    # and the match day repeats as well: the digest and the story are
    # deduped by subject (that fixture's card is already out), but the
    # three daily cards stamp a new date and post again
    wm = digest_world()
    digest_slot(wm, 0x40)
    wm.add_fixture(0x40)
    wm.run()
    wm.rollover((2026, 3, 16))
    wm.run()
    kinds = wm.read_kinds()
    posted = [k for k in kinds if k != nc.KIND_FREE]
    assert kinds.count(nc.KIND_DAY16) == 1, [hex(x) for x in posted]
    assert kinds.count(nc.KIND_STORY) == 1, [hex(x) for x in posted]
    for k in (nc.KIND_STAFF, nc.KIND_LEADER, nc.KIND_RANK):
        assert kinds.count(k) == 2, (hex(k), [hex(x) for x in posted])
    assert len(posted) >= 8, [hex(x) for x in posted]
    print("ok 18: five cards on a day with results, three plus the "
          "rumor step on a quiet day, and every daily card back the "
          "next day")


def test_am_priority():
    YDAY, TODAY_D = (2026, 3, 2), (2026, 3, 3)

    def packed(day):
        return day[0] | (day[1] << 16) | (day[2] << 24)

    def add_derby(w, idx, club_a, club_b, kind):
        d0 = (club_a & 0x3FFFF) | ((kind & 0xF) << 27)
        d1 = club_b & 0x3FFFF
        w.g.write(w.mode + nc.OFF_DERBIES + idx * nc.DERBY_REC,
                  struct.pack("<II", d0, d1))
        w.g.write(w.mode + nc.OFF_DERBY_COUNT, struct.pack("<I", idx + 1))

    # 1. Stage priority: league (slot 0) < R16 (slot 1) < QF (slot 2) < SF (slot 3) < Final (slot 4)
    w = World(fresh_game(), day=TODAY_D)
    w.add_fixture(100, rnd=0x05, date=YDAY, own=10, home=2000, away=3000, played=True)
    w.add_fixture(100, rnd=0x30, date=YDAY, own=11, home=2001, away=3001, played=True)
    w.add_fixture(100, rnd=0x33, date=YDAY, own=12, home=2002, away=3002, played=True)
    w.add_fixture(100, rnd=0x34, date=YDAY, own=13, home=2003, away=3003, played=True)
    w.add_fixture(100, rnd=0x35, date=YDAY, own=14, home=2004, away=3004, played=True)
    w.run_am()
    assert w.channel() == 14, hex(w.channel())

    # 2. Rivalry (kind=1) beats Final; pack club IDs in bits 14..31 like PES 2017 handles.
    w = World(fresh_game(), day=TODAY_D)
    h_riv, a_riv = (501 << 14) | 1, (502 << 14) | 2
    w.add_fixture(100, rnd=0x35, date=YDAY, own=20, home=2004, away=3004, played=True)
    w.add_fixture(100, rnd=0x05, date=YDAY, own=21, home=2001, away=3001, played=True)
    # Write full 32-bit team handles (add_fixture writes 16-bit).
    off21 = w.mode + nc.OFF_FIXTURES + 1 * nc.FIXTURE_REC
    w.g.write(off21 + nc.FX_HOME, struct.pack("<I", h_riv))
    w.g.write(off21 + nc.FX_AWAY, struct.pack("<I", a_riv))
    add_derby(w, 0, 501, 502, 1)
    w.run_am()
    assert w.channel() == 21, hex(w.channel())

    # 3. Classic derby (kind=0, swapped order) beats rivalry (kind=1)
    w = World(fresh_game(), day=TODAY_D)
    h_der, a_der = (601 << 14) | 3, (602 << 14) | 4
    w.add_fixture(100, rnd=0x05, date=YDAY, own=30, home=2000, away=3000, played=True)
    w.add_fixture(100, rnd=0x05, date=YDAY, own=31, home=2001, away=3001, played=True)
    off30 = w.mode + nc.OFF_FIXTURES + 0 * nc.FIXTURE_REC
    w.g.write(off30 + nc.FX_HOME, struct.pack("<I", h_riv))
    w.g.write(off30 + nc.FX_AWAY, struct.pack("<I", a_riv))
    off31 = w.mode + nc.OFF_FIXTURES + 1 * nc.FIXTURE_REC
    w.g.write(off31 + nc.FX_HOME, struct.pack("<I", h_der))
    w.g.write(off31 + nc.FX_AWAY, struct.pack("<I", a_der))
    add_derby(w, 0, 501, 502, 1)
    add_derby(w, 1, 602, 601, 0)  # intentionally swapped
    w.run_am()
    assert w.channel() == 31, hex(w.channel())

    # 4. Zeroed dummy derby entry does not falsely boost low-bit-only dummy fixtures
    w = World(fresh_game(), day=TODAY_D)
    w.add_fixture(100, rnd=0x05, date=YDAY, own=40, home=2000, away=3000, played=True)
    w.add_fixture(100, rnd=0x33, date=YDAY, own=41, home=2001, away=3001, played=True)
    add_derby(w, 0, 0, 0, 0)
    w.run_am()
    assert w.channel() == 41, hex(w.channel())

    # 5. FLAG_WORLD_HEADLINE off skips filling entirely
    w = World(fresh_game(), day=TODAY_D)
    w.g.write(nc.CAVE + nc.OFF_FLAGS,
              struct.pack("<I", nc.DEFAULT_FLAGS & ~nc.FLAG_WORLD_HEADLINE))
    w.add_fixture(100, rnd=0x35, date=YDAY, own=50, home=2000, away=3000, played=True)
    w.run_am()
    assert w.channel() == 0xFFFF, hex(w.channel())

    # Python mirror agrees
    fx = [(20, 100, 0x35 | nc.PLAYED_BIT, packed(YDAY), 2004, 3004),
          (21, 100, 0x05 | nc.PLAYED_BIT, packed(YDAY), h_riv, a_riv),
          (31, 100, 0x05 | nc.PLAYED_BIT, packed(YDAY), h_der, a_der)]
    assert nc.should_am_fill(1, 0xFFFF, fx, packed(TODAY_D), 999,
                             derbies=[(501, 502, 1), (602, 601, 0)]) == 31
    assert nc.should_am_fill(1, 0xFFFF, fx, packed(TODAY_D), 999,
                             derbies=[(501, 502, 1)], world_headline=False) is None
    print("ok 19: After-match headline picker ranks derby > rivalry > final > SF > QF > R16 > league")


def test_digest_priority():
    def setup_busy(digest_max):
        w = digest_world()
        w.g.write(nc.CAVE + nc.OFF_DIGEST_MAX, struct.pack("<I", digest_max))
        w.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", 0))
        # 2 QFs first (0x41, 0x42), then SF (0x43), then Final (0x44)
        for cid, stage in ((0x41, 0x33), (0x42, 0x33), (0x43, 0x34), (0x44, 0x35)):
            digest_slot(w, cid, rnd=stage)
        return w

    w = setup_busy(2)
    w.run()
    posted = [k for k in w.read_kinds() if k != nc.KIND_FREE]
    assert posted == [nc.KIND_DAY18, nc.KIND_DAY17], [hex(x) for x in posted]

    w = setup_busy(0)
    w.run()
    posted = [k for k in w.read_kinds() if k != nc.KIND_FREE]
    assert posted == [], [hex(x) for x in posted]
    print("ok 20: matchday digest prioritizes Finals > Semi-finals > Quarter-finals and respects DIGEST_MAX")


def test_feature_flags():
    # With all flags cleared (0), day-begin posts nothing and does not run rumor step
    w = World(fresh_game(), day=(2026, 3, 15))
    w.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", 0))
    w.g.write(nc.CAVE + nc.OFF_DIGEST_MAX, struct.pack("<I", 0))
    w.g.write(w.mode + nc.OFF_QUEUE_COUNT, struct.pack("<i", 0))
    w.g.write(w.mode + nc.OFF_RUMOR_FLAG, struct.pack("<I", 1))
    w.add_comp(0x40)
    w.add_fixture(0x40)
    w.run()
    posted = [k for k in w.read_kinds() if k != nc.KIND_FREE]
    assert posted == [], [hex(x) for x in posted]
    assert not w.rumor_step_calls
    assert struct.unpack("<I", w.g.read(w.mode + nc.OFF_RUMOR_FLAG, 4))[0] == 1

    # Enabling only FLAG_STAFF_DAILY posts only 0x27
    w = World(fresh_game(), day=(2026, 3, 15))
    w.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", nc.FLAG_STAFF_DAILY))
    w.g.write(nc.CAVE + nc.OFF_DIGEST_MAX, struct.pack("<I", 0))
    w.run()
    posted = [k for k in w.read_kinds() if k != nc.KIND_FREE]
    assert posted == [nc.KIND_STAFF], [hex(x) for x in posted]

    # Enabling only FLAG_LEADER_CARD posts only 0x45
    w = World(fresh_game(), day=(2026, 3, 15))
    w.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", nc.FLAG_LEADER_CARD))
    w.g.write(nc.CAVE + nc.OFF_DIGEST_MAX, struct.pack("<I", 0))
    w.run()
    posted = [k for k in w.read_kinds() if k != nc.KIND_FREE]
    assert posted == [nc.KIND_LEADER], [hex(x) for x in posted]
    print("ok 21: OFF_FLAGS cleanly gates every individual story family")


def _put_deal(w, idx, pair_lo, pair_hi, buyer, step):
    off = w.mode + nc.OFF_DEALS + idx * nc.DEAL_REC
    w.g.write(off + nc.OFF_DEAL_PAIR_LO, struct.pack("<I", pair_lo))
    w.g.write(off + nc.OFF_DEAL_PAIR_HI, struct.pack("<I", pair_hi))
    w.g.write(off + nc.OFF_DEAL_BUYER, struct.pack("<H", buyer))
    w.g.write(off + nc.OFF_DEAL_STEP, struct.pack("<I", step))


def test_v3_cards():
    w = World(fresh_game(), day=(2026, 3, 15))
    # Configure a user pair so we prove it is skipped across all v3 cards
    w.g.write(nc.USER_PAIR_LO, struct.pack("<H", 0x9999))
    w.g.write(nc.USER_PAIR_HI, struct.pack("<I", 0x5555))
    w.g.write(w.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 10))
    # Isolate the 6 new v3 families + signings
    v3_only = (nc.FLAG_SIGNINGS | nc.FLAG_TRANSFER_BIDS | nc.FLAG_MARKET_BUZZ
               | nc.FLAG_DEPART_WATCH | nc.FLAG_PLAYER_SURGE
               | nc.FLAG_BREAKOUT_WATCH | nc.FLAG_RISING_STAR)
    w.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", v3_only))

    # Populate diverse deals: active negotiations, completed signings, user pair, zero buyer
    _put_deal(w, 0, 0x9999, 0x5555, 2001, 2)    # user pair -> MUST be skipped
    _put_deal(w, 1, 0x1001, 0x2001, 2002, 1)    # completed signing -> 0x2c only, NOT 0x2b
    _put_deal(w, 2, 0x1002, 0x2002, 0,    2)    # zero buyer -> skipped by 0x2b/0x2e/0x2f
    for k in range(3, 18):
        _put_deal(w, k, 0x1000 + k, 0x2000 + k, 2010 + k, 2)
    w.run()

    kinds = w.read_kinds()
    assert kinds.count(nc.KIND_DEAL) == 1, kinds.count(nc.KIND_DEAL)
    assert kinds.count(nc.KIND_BID) == nc.DEFAULT_MAX_BIDS, kinds.count(nc.KIND_BID)
    assert kinds.count(nc.KIND_BUZZ) == nc.DEFAULT_MAX_BUZZ, kinds.count(nc.KIND_BUZZ)
    assert kinds.count(nc.KIND_WATCH) == nc.DEFAULT_MAX_WATCH, kinds.count(nc.KIND_WATCH)
    assert kinds.count(nc.KIND_SURGE) == nc.DEFAULT_MAX_SURGE, kinds.count(nc.KIND_SURGE)
    assert kinds.count(nc.KIND_BREAK) == nc.DEFAULT_MAX_BREAK, kinds.count(nc.KIND_BREAK)
    assert kinds.count(nc.KIND_STAR) == nc.DEFAULT_MAX_STARS, kinds.count(nc.KIND_STAR)

    # Verify user pair never appears, 0x2b skips step=1 and buyer=0, no dup pairs per kind
    seen = {}
    for slot in range(nc.NEWS_SLOTS):
        rec = w.read_record(slot)
        k = struct.unpack_from("<I", rec, 0)[0]
        if k == nc.KIND_FREE:
            continue
        plo, phi = struct.unpack_from("<II", rec, 4)
        buyer = struct.unpack_from("<H", rec, 0xC)[0] & 0x3FFF
        assert not ((plo & 0xFFFF) == 0x9999 and phi == 0x5555), hex(k)
        if k in (nc.KIND_BID, nc.KIND_BUZZ, nc.KIND_WATCH):
            assert buyer != 0, (hex(k), buyer)
        if k == nc.KIND_BID:
            assert phi != 0x2001, "0x2b must skip completed signing step 1"
        if k in (nc.KIND_BID, nc.KIND_BUZZ, nc.KIND_WATCH, nc.KIND_STAR):
            key = (k, plo, phi)
            assert key not in seen, f"duplicate pair for {hex(k)}: {key}"
            seen[key] = True

    # Same-day second run: 0x30 and 0x31 do NOT double-post; next day posts fresh pair!
    w.run()
    assert w.read_kinds().count(nc.KIND_SURGE) == nc.DEFAULT_MAX_SURGE
    assert w.read_kinds().count(nc.KIND_BREAK) == nc.DEFAULT_MAX_BREAK
    w.rollover((2026, 3, 16))
    w.run()
    assert w.read_kinds().count(nc.KIND_SURGE) == nc.DEFAULT_MAX_SURGE * 2
    assert w.read_kinds().count(nc.KIND_BREAK) == nc.DEFAULT_MAX_BREAK * 2

    # Per-family caps & flags cleanly suppress individually
    w2 = World(fresh_game(), day=(2026, 3, 15))
    w2.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", nc.FLAG_TRANSFER_BIDS))
    w2.g.write(nc.CAVE + nc.OFF_MAX_BIDS, struct.pack("<I", 0))
    _put_deal(w2, 0, 0x1010, 0x2010, 2005, 2)
    w2.run()
    assert [k for k in w2.read_kinds() if k != nc.KIND_FREE] == []

    print("ok 22: v3 cards (0x2b, 0x2e, 0x2f, 0x30, 0x31, 0x37) arm with exact caps, "
          "rotation, dedup, user-pair skip, and buyer/step gates")


def test_v3_readers():
    """Run real PES 2017 Growth builders (fcn_0368e749 / fcn_0368eb03) on v3 records."""
    from unicorn import UC_HOOK_CODE

    def run_growth_reader(kind, reader_addr, expect_title, expect_tails):
        w = World(fresh_game(), day=(2026, 3, 15))
        w.g.write(nc.CAVE + nc.OFF_FLAGS,
                  struct.pack("<I", nc.FLAG_PLAYER_SURGE | nc.FLAG_BREAKOUT_WATCH))
        w.g.write(w.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 5))
        _put_deal(w, 0, 0x1234, 0x5678, 2050, 2)
        w.run()
        kinds = w.read_kinds()
        assert kind in kinds, [hex(k) for k in kinds if k != nc.KIND_FREE]
        slot = kinds.index(kind)
        rec_addr = w.mode + nc.OFF_NEWS + slot * nc.NEWS_REC

        g = w.g
        g.replace(nc.FCN_REPLAY, lambda gm, arg: w.mode_obj)
        # Non-user club id so builder does not skip the player
        g.write(0x24FF2C0, struct.pack("<II", 0, 0))
        g.write(0x24FF2F0, struct.pack("<I", 0x1111))
        name_buf = g.alloc(size=0x100)
        g.write(name_buf + 4, b"TestClub\0")
        g.write(name_buf + 0x38, b"StarPlayer\0")
        g.replace(0x03822835, lambda gm, arg: name_buf)
        g.replace(0x03822969, lambda gm, arg: name_buf)
        g.replace(0x0382B087, lambda gm, arg: (
            gm.write(arg(0) if arg(0) else w.club_rec, struct.pack("<I", 0x2222)) or 0
        ))
        g.replace(0x036C2E05, lambda gm, arg: 0)
        g.replace(0x03855998, lambda gm, arg: 0)
        g.replace(0x035D5070, lambda gm, arg: 0)
        g.replace(0x03554793, lambda gm, arg: 0)

        # Build minimal reader `this` struct with vector [begin, end) covering the news table
        vec = g.alloc(size=0x40)
        g.write(vec + 0x10, struct.pack("<II", rec_addr, rec_addr + nc.NEWS_REC))

        formats, feeds = [], []
        g.replace(0x033A3637, lambda gm, arg: (formats.append(arg(1)), 0)[1])
        g.replace(0x02BCC1C9, lambda gm, arg: (feeds.append(arg(0)), 0)[1])

        steps = [0]
        def watch(uc, address, size, user_data):
            steps[0] += 1
            if steps[0] > 500_000:
                uc.emu_stop()
        g.mu.hook_add(UC_HOOK_CODE, watch)
        g.call(reader_addr, args=(), ecx=vec)
        assert expect_title in formats, (hex(reader_addr), [hex(t) for t in formats])
        assert any(t in formats for t in expect_tails), [hex(t) for t in formats]
        assert feeds, "expected formatted lines in feed"
        return formats

    f30 = run_growth_reader(nc.KIND_SURGE, 0x0368E749, 0x11601E1,
                            (0x1160220, 0x1160221, 0x1160222))
    f31 = run_growth_reader(nc.KIND_BREAK, 0x0368EB03, 0x11601E2,
                            (0x1160223, 0x1160224, 0x1160225))
    # Also prove native Transfer builder fcn_03696e16 (0x2b) consumes cave records
    w2b = World(fresh_game(), day=(2026, 3, 15))
    w2b.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", nc.FLAG_TRANSFER_BIDS))
    w2b.g.write(w2b.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 0))
    _put_deal(w2b, 0, 0x1234, 0x5678, 2050, 2)
    w2b.run()
    assert nc.KIND_BID in w2b.read_kinds()
    g2 = w2b.g
    g2.replace(nc.FCN_REPLAY, lambda gm, arg: w2b.mode_obj)
    g2.write(0x24FF384, struct.pack("<I", 0x9999))
    g2.write(0x24FF394, struct.pack("<II", 0, 0))
    nb2 = g2.alloc(size=0x100)
    g2.write(nb2 + 4, b"BuyerFC\0")
    g2.write(nb2 + 0x34, b"TargetPlayer\0")
    g2.replace(0x03822A29, lambda gm, arg: nb2)
    g2.replace(0x03822969, lambda gm, arg: nb2)
    g2.replace(0x03676372, lambda gm, arg: (
        gm.write(arg(0), struct.pack("<I", 2050)) or arg(0)
    ))
    g2.replace(0x03117D98, lambda gm, arg: (
        gm.write(arg(0), struct.pack("<II", 0x1234, 0x5678)) or arg(0)
    ))
    g2.replace(0x035D5070, lambda gm, arg: 0)
    g2.replace(0x03554793, lambda gm, arg: 0)
    fmt2b, feed2b = [], []
    g2.replace(0x033A3637, lambda gm, arg: (fmt2b.append(arg(1)), 0)[1])
    g2.replace(0x02BCC1C9, lambda gm, arg: (feed2b.append(arg(0)), 0)[1])
    # fcn_03696e16 takes `this` in ECX (with vector/list target at +8)
    obj2b = g2.alloc(size=0x80)
    str_holder = g2.alloc(size=0x40)
    g2.write(str_holder + 4, b"BuyerFC\0")
    g2.write(obj2b + 8, struct.pack("<I", str_holder))
    steps2 = [0]
    def watch2(uc, address, size, user_data):
        steps2[0] += 1
        if steps2[0] > 300_000:
            uc.emu_stop()
    g2.mu.hook_add(UC_HOOK_CODE, watch2)
    try:
        g2.call(0x03696E16, args=(), ecx=obj2b)
    except Exception:
        pass
    assert 0x11601DE in fmt2b, [hex(x) for x in fmt2b]

    print("ok 23: native Growth & Transfer builders format v3 cards "
          "(0x30 texts %s; 0x31 texts %s; 0x2b texts %s)"
          % (",".join(hex(x) for x in f30), ",".join(hex(x) for x in f31),
             ",".join(hex(x) for x in fmt2b)))


def test_v4_nextgen():
    # 1. Multi-day rolling digest (DIGEST_DAYS=3): Final from day-2 & SF from day-3
    #    beat QF from yesterday (day-1) under DIGEST_MAX=2.
    w = digest_world()
    w.g.write(w.mode + nc.OFF_EVENT_DAY, struct.pack("<H", 10))
    w.g.write(nc.CAVE + nc.OFF_DIGEST_DAYS, struct.pack("<I", 3))
    w.g.write(nc.CAVE + nc.OFF_DIGEST_MAX, struct.pack("<I", 2))
    # Clear cal days 7..9
    for d in (7, 8, 9):
        w.g.write(w.mode + nc.OFF_CAL + d * nc.CAL_STRIDE,
                  struct.pack("<H", 0xFFFF) * nc.CAL_SLOTS + struct.pack("<H", 0))
    def put_cal_fx(day_slot, cid, rnd):
        w.add_comp(cid, flag=0)
        w.g.write(w.mode + nc.OFF_COMP + (w.comp_n - 1) * nc.COMP_REC + 0x5c,
                  struct.pack("<I", 3))
        w.g.write(w.mode + nc.OFF_COMP + (w.comp_n - 1) * nc.COMP_REC + 0x4e,
                  struct.pack("<h", -1))
        w.g.write(w.mode + nc.OFF_COMP + (w.comp_n - 1) * nc.COMP_REC + 0x214,
                  struct.pack("<I", 0))
        w.add_fixture(cid, rnd=rnd, date=(2026, 3, 14), played=True)
        h = w.fix_n - 1
        cal = w.mode + nc.OFF_CAL + day_slot * nc.CAL_STRIDE
        w.g.write(cal, struct.pack("<h", h))
        w.g.write(cal + nc.CAL_COUNT, struct.pack("<H", 1))
    put_cal_fx(9, 0x41, 0x33)  # yesterday: QF (0x16)
    put_cal_fx(8, 0x42, 0x35)  # 2 days ago: Final (0x18)
    put_cal_fx(7, 0x43, 0x34)  # 3 days ago: SF (0x17)
    w.run()
    digest_posted = [k for k in w.read_kinds()
                     if k in (nc.KIND_DAY16, nc.KIND_DAY17, nc.KIND_DAY18)]
    assert digest_posted == [nc.KIND_DAY18, nc.KIND_DAY17], [hex(x) for x in digest_posted]

    # 2. RESERVE_SLOTS guard: with 170 occupied slots & RESERVE=24, at most 6 post!
    wr = World(fresh_game(), day=(2026, 3, 15))
    wr.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", nc.FLAG_TRANSFER_BIDS))
    wr.g.write(nc.CAVE + nc.OFF_MAX_BIDS, struct.pack("<I", 30))
    wr.g.write(nc.CAVE + nc.OFF_RESERVE_SLOTS, struct.pack("<I", 24))
    for s in range(170):
        wr.seed_record(s, 0x77, s)
    for k in range(30):
        _put_deal(wr, k, 0x2000 + k, 0x3000 + k, 2000 + k, 2)
    wr.run()
    free_left = wr.read_kinds().count(nc.KIND_FREE)
    assert free_left == 24, f"expected 24 reserved free slots, got {free_left}"
    assert wr.read_kinds().count(nc.KIND_BID) == 6

    # 3. Transfer-window boost: 1x normal (Mar), 2x window (Jul), 3x deadline (31 Aug)
    counts = []
    for dt in ((2026, 3, 15), (2026, 7, 15), (2026, 8, 31)):
        wb = World(fresh_game(), day=dt)
        wb.g.write(nc.CAVE + nc.OFF_FLAGS,
                   struct.pack("<I", nc.FLAG_TRANSFER_BIDS | nc.FLAG_TRANSFER_BOOST))
        wb.g.write(nc.CAVE + nc.OFF_MAX_BIDS, struct.pack("<I", 4))
        wb.g.write(nc.CAVE + nc.OFF_RESERVE_SLOTS, struct.pack("<I", 0))
        wb.g.write(nc.CAVE + nc.OFF_BOOST_WINDOW, struct.pack("<I", 2))
        wb.g.write(nc.CAVE + nc.OFF_BOOST_DEADLINE, struct.pack("<I", 3))
        for k in range(20):
            _put_deal(wb, k, 0x4000 + k, 0x5000 + k, 2100 + k, 2)
        wb.run()
        counts.append(wb.read_kinds().count(nc.KIND_BID))
    assert counts == [4, 8, 12], counts

    # 4. STAR_MIN_OVR live filter via real fcn_03822835: only >= 82 OVR pass!
    wo = World(fresh_game(), day=(2026, 3, 15))
    wo.g.write(nc.CAVE + nc.OFF_FLAGS, struct.pack("<I", nc.FLAG_RISING_STAR))
    wo.g.write(nc.CAVE + nc.OFF_MAX_STARS, struct.pack("<I", 10))
    wo.g.write(nc.CAVE + nc.OFF_STAR_MIN_OVR, struct.pack("<I", 82))
    p_low = wo.g.alloc(size=0x100)
    p_high = wo.g.alloc(size=0x100)
    wo.g.write(p_low + nc.OFF_PLAYER_OVR, b"\x48")   # 72 OVR
    wo.g.write(p_high + nc.OFF_PLAYER_OVR, b"\x58")  # 88 OVR
    wo.g.replace(nc.FCN_PLAYER_PTR,
                 lambda gm, arg: p_high if (arg(0) & 1) else p_low)
    for k in range(10):
        _put_deal(wo, k, 0x6000 + k, 0x7000 + k, 2200 + k, 2)
    wo.run()
    assert wo.read_kinds().count(nc.KIND_STAR) == 5
    for s in range(nc.NEWS_SLOTS):
        rec = wo.read_record(s)
        if struct.unpack_from("<I", rec, 0)[0] == nc.KIND_STAR:
            assert struct.unpack_from("<I", rec, 4)[0] & 1 == 1

    # 5. Lua PRESET ("ultra") resolves and writes the expanded header cleanly
    game = fresh_game()
    src = open(MODULE, encoding="utf-8").read()
    lines, _, writes = tm.run(game, set_setting(src, "PRESET", '"ultra"'))
    assert writes and "MLNews v4 [ultra]" in tm.results(lines)[0], lines[-1]
    assert struct.unpack("<I", game.read(nc.CAVE + nc.OFF_DIGEST_MAX, 4))[0] == 40
    assert struct.unpack("<I", game.read(nc.CAVE + nc.OFF_DIGEST_DAYS, 4))[0] == 5
    assert struct.unpack("<I", game.read(nc.CAVE + nc.OFF_MAX_STARS, 4))[0] == 25

    print("ok 24: MLNews v4 next-gen (multi-day digest priority, reserve guard, "
          "window/deadline boost 4/8/12, live OVR filter, ultra preset)")


def main():
    import gc
    test_generator()
    test_module()
    test_cave()
    gc.collect()
    test_cave_story()
    gc.collect()
    test_cave_am()
    gc.collect()
    test_cave_queue()
    gc.collect()
    test_cave_leader()
    gc.collect()
    test_reader()
    gc.collect()
    test_reader_am()
    gc.collect()
    test_reader_general()
    gc.collect()
    test_cave_deal()
    gc.collect()
    test_reader_deal()
    gc.collect()
    test_cave_window()
    gc.collect()
    test_reader_window()
    gc.collect()
    test_cave_staff()
    gc.collect()
    test_reader_staff()
    gc.collect()
    test_cave_digest()
    gc.collect()
    test_cave_floor()
    gc.collect()
    test_am_priority()
    gc.collect()
    test_digest_priority()
    gc.collect()
    test_feature_flags()
    gc.collect()
    test_v3_cards()
    gc.collect()
    test_v3_readers()
    gc.collect()
    test_v4_nextgen()
    print("all MLNews tests passed")


if __name__ == "__main__":
    main()
