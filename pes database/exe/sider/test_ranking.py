"""Runs MLRanking.lua outside the game and then runs its cave in the Unicorn
CPU emulator.

    python3 test_ranking.py <PES2017.exe>    needs: pip install lupa unicorn keystone-engine

Tests:
  1. The cave code: ranking_cave.assemble() matches its own CODE_HEX and the
     CODE_HEX that MLRanking.lua ships, the cave ends inside the .trace run of
     zeros (after SeasonAwards.lua's cave at 0x03fc9b6c, before the function
     at 0x03fc9da0), the site still holds the game's call to fcn_03673ef9 and
     the patched five bytes jump to the cave.
  2. The module's init on the emulator: with default settings the written cave
     is ranking_cave.build_image() byte for byte (WRITE and SCALE are the
     settings), the site holds the computed rel32 to the cave, and the log ends
     in RESULT: installed. WRITE = false, a tampered site, a foreign site, a
     non-empty cave and an out-of-range SCALE each write nothing; a correct
     patch already in place is reported as already installed.
  3. The cave itself: a synthetic ranking table and season match table run
     through the cave; every club's points2 matches ranking_cave.update()
     (the reference model), the event-add branch at +0xc re-derives from
     points2 when the game has already added its credit, points2 = base when
     it has not (including the 0xffff marker team), SCALE = 0 changes nothing,
     the base at +8 is never written, and the vanilla sorter (stubbed with its
     own documented behaviour) rewrites the places in points2 order.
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
SEA_END = 0x03FC9B6D          # one byte after SeasonAwards.lua's last byte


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
    assert rc.CAVE >= SEA_END, "cave must stay after SeasonAwards.lua's cave"
    assert rc.cave_end() <= rc.CAVE_END, "cave must end before the function at 0x03fc9da0"
    assert rc.patched_site()[0] == 0xE8
    config = rc.config_image()
    assert struct.unpack("<I", config[:4])[0] == rc.DEFAULT_SCALE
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
    clean.append((rc.CAVE, game.read(rc.CAVE, len(image))))

    def restore():
        for address, data in clean:
            game.write(address, data)

    # 1. The default settings install: cave first, then the site.
    lines, _, writes = tm.run(game, source)
    result = installed(lines)
    assert "SCALE = %d" % rc.DEFAULT_SCALE in result, result
    assert writes == [(rc.CAVE, len(image)), (SITE, 5)], writes
    assert game.read(rc.CAVE, len(image)) == image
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

    def _fixture(self, m, played, t1, t2, g1, g2):
        off = m * MATCH
        struct.pack_into("<H", self.matches, off + 0, m + 1)
        struct.pack_into("<H", self.matches, off + 4, 10)
        struct.pack_into("<H", self.matches, off + 6, 0x4000 if played else 0)
        struct.pack_into("<I", self.matches, off + 0x0c, t1)
        struct.pack_into("<I", self.matches, off + 0x10, t2)
        self.matches[off + 0x14] = g1
        self.matches[off + 0x17] = g2

    def _season(self):
        m = 0
        for k in range(40):                       # mixed results, some vs outsiders
            t1 = self.ids[k % self.count]
            t2 = self.ids[(k * 5 + 3) % self.count] if k % 3 else 9999
            self._fixture(m, True, t1, t2, k % 4, (k * 3) % 4)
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

    def set_scale(self, scale):
        self.g.write(rc.CAVE, struct.pack("<I", scale))

    def install(self, scale=rc.DEFAULT_SCALE):
        self.g.write(rc.CAVE, rc.build_image(scale))

    def sort_stub(self, gm, arg):
        # what vanilla fcn_03673ef9 does: sort the rows by points2 (signed high
        # word of the dword at +8) descending and rewrite place = index + 1.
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

    def run_cave(self):
        self.g.replace(0x0381C0E5, lambda gm, arg: self.mode_obj)
        self.g.replace(0x03673EF9, self.sort_stub)
        return self.g.call(rc.CAVE + rc.CODE_OFF, args=(), ecx=0)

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
    want = rc.update(world.count, bytearray(world.rows), bytes(world.matches))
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
    want2 = rc.update(world2.count, bytearray(world2.rows), bytes(world2.matches))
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
    want3 = rc.update(world3.count, bytearray(world3.rows), bytes(world3.matches))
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
    want5 = rc.update(world5.count, bytearray(world5.rows), bytes(world5.matches))
    world5.install()
    world5.run_cave()
    got5 = world5.read_rows()
    assert got5 == want5, "an empty season must equal the reference (no deltas)"

    # 6. Base points are never written.
    for cid, row in world.by_id(world.read_rows()).items():
        assert row["base"] == 1460 - (cid - 1000) * 4, (cid, row)
    print("ok 3: cave deltas, event-add branch, marker team and SCALE = 0 match the model")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    test_generator()
    test_module()
    test_cave()
    print("RESULT: all MLRanking tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
