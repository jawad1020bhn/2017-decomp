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
        self.mode_obj = g.alloc(size=0x40)
        self.mode = g.alloc(size=0xF50000)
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


def main():
    test_generator()
    test_module()
    test_cave()
    print("all MLNews tests passed")


if __name__ == "__main__":
    main()
