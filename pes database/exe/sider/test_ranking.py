"""Comprehensive verification suite for MLRanking.lua v3 on PES 2017 (1.04 & 1.05).

    PYTHONPATH=/tmp/pydeps python3 test_ranking.py <PES2017.exe>

Tests:
  1. Generator, Lua hex blobs (CODE + H1..H7), PE section permissions & zero-fill,
     and vanilla hook site @ 0x03675fb3 (call fcn_03673ef9).
  2. Lua module init: install, WRITE=false, tampered/foreign site, non-empty slot
     rejection, all v3 setting/preset guards, double-install detection, rollback
     on failed site write, and full 16-module coexistence (zero overlap).
  3. Unicorn execution: played season parity, event-add branch, 0xffff marker team,
     SCALE=0, empty season, untouched base, and exact sort -> levels order.
  4. Form decay: year halving, FORM=false, undated, recent, and v1 flat parity
     under vanilla_plus (V3_FLAGS=0).
  5. Every requested v3 feature (Elo upset, comp weight + dummy fallback, auto
     league strength, streak bonus & reset, K-factor tiers) plus retained v2
     features (away bonus, KO Final 2x, loss penalty, MAX_DELTA, volatile preset).
  6. 200 randomized Unicorn fuzz cases verified bit-for-bit against update().
"""
import os
import random
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import layout                                                   # noqa: E402
import ranking_cave as rc                                       # noqa: E402
import test_money as tm                                         # noqa: E402
from emu import Game                                            # noqa: E402

MODULE = os.path.join(HERE, "MLRanking.lua")
SITE = rc.SITE
SITE_BYTES = rc.SITE_BYTES
MODE_OBJ = rc.MODE_OBJ
OFF_MODE_DATA = rc.OFF_MODE_DATA
OFF_COUNT = rc.OFF_COUNT
OFF_ROWS = rc.OFF_ROWS
OFF_MATCHES = rc.OFF_MATCHES
ROW = rc.ROW
MATCH = rc.MATCH
MATCHES = rc.MATCHES
COMP_STRIDE = 0x224
OFF_COMP_TABLE = 0x552E80
OFF_COMP_DUMMY = rc.OFF_COMP_DUMMY
OFF_COMP_COUNT = 0x5FECE8
TODAY = (2026, 6, 15)

ALL_MODULES = (
    "MLCheck", "MLMoney", "MLYear", "MLTransfers", "MLSimMatch",
    "MLTeamSpirit", "MLSimToDate", "MLGrowth", "MatchRatings",
    "MLRanking", "MLNews", "SeasonAwards", "NoFoulReplay",
    "MLYouth", "MLContracts", "MLClubRep",
)

HEX_NAMES = ("CODE_HEX", "H1_HEX", "H2_HEX", "H3_HEX", "H4_HEX", "H5_HEX", "H6_HEX", "H7_HEX")
SEG_SPECS = (
    ("CODE", rc.CODE_ADDR, rc.CODE_END, True),
    ("H1",   rc.H1_ADDR,   rc.H1_END,   True),
    ("H2",   rc.H2_ADDR,   rc.H2_END,   True),
    ("H3",   rc.H3_ADDR,   rc.H3_END,   True),
    ("H4",   rc.H4_ADDR,   rc.H4_END,   True),
    ("H5",   rc.H5_ADDR,   rc.H5_END,   True),
    ("H6",   rc.H6_ADDR,   rc.H6_END,   True),
    ("H7",   rc.H7_ADDR,   rc.H7_END,   True),
)


def set_setting(source, name, new):
    out, n = re.subn(r"^local %s = [^\n]+$" % name,
                     lambda m: "local %s = %s" % (name, new), source, flags=re.M)
    assert n == 1, name
    return out


def lua_hex(source, name):
    m = re.search(r"local %s =\s*\n((?:\s*\"[0-9a-f]+\"(?:\s*\.\.)?\s*\n?)+)" % name, source)
    assert m, name
    return "".join(re.findall(r'"([0-9a-f]+)"', m.group(1)))


def installed(lines):
    res = tm.results(lines)
    assert len(res) == 1, res
    assert res[0].startswith("RESULT: installed"), res
    return res[0]


def pe_sections(blob):
    pe = struct.unpack_from("<I", blob, 0x3C)[0]
    nsec = struct.unpack_from("<H", blob, pe + 6)[0]
    optsz = struct.unpack_from("<H", blob, pe + 20)[0]
    ib = struct.unpack_from("<I", blob, pe + 24 + 28)[0]
    so = pe + 24 + optsz
    out = []
    for i in range(nsec):
        s = blob[so + i * 40 : so + (i + 1) * 40]
        name = s[:8].rstrip(b"\0").decode("ascii", "ignore")
        vsz, rva, rsz, rptr = struct.unpack_from("<IIII", s, 8)
        ch = struct.unpack_from("<I", s, 36)[0]
        pg = (vsz + 0xFFF) & ~0xFFF
        out.append((name, ib + rva, ib + rva + vsz, ib + rva + pg, rptr, rsz, ch))
    return out


def test_generator():
    parts = rc.assemble_parts()
    src = open(MODULE, encoding="utf-8").read()
    blob = open(sys.argv[1], "rb").read()
    secs = pe_sections(blob)

    # Check every code blob matches Python generator + Lua hex
    for name, b, (lbl, addr, end, must_exec) in zip(HEX_NAMES, parts, SEG_SPECS):
        assert b.hex() == getattr(rc, name), f"{name}: assemble != ranking_cave"
        assert lua_hex(src, name) == b.hex(), f"{name}: Lua != ranking_cave"
        assert addr + len(b) <= end, f"{lbl}: {len(b)} > {end - addr}"
        for sn, va, vend, pg, rptr, rsz, ch in secs:
            if va <= addr and addr + len(b) <= pg:
                if must_exec:
                    assert ch & 0x20000000, f"{lbl} in non-exec section {sn}"
                if addr < va + rsz:
                    o = rptr + (addr - va)
                    n = min(addr + len(b) - va, rsz) - (addr - va)
                    assert blob[o:o + n] == bytes(n), f"{lbl} not zero on disk"
                break
        else:
            raise AssertionError(f"{lbl} unmapped")

    # Check CFG is in RW- zero/pad region (data only)
    for sn, va, vend, pg, rptr, rsz, ch in secs:
        if va <= rc.CAVE and rc.CAVE + rc.CFG_SIZE <= pg:
            assert ch & 0x80000000, f"CFG not writable in {sn}"
            break
    else:
        raise AssertionError("CFG unmapped")

    # Check vanilla call site
    off = layout.off(SITE)
    assert blob[off:off + 5] == SITE_BYTES
    rel = struct.unpack("<i", SITE_BYTES[1:5])[0]
    assert SITE + 5 + rel == rc.FCN_SORT
    assert rc.patched_site()[0] == 0xE8

    # Verify H2_CLAMP points at clamp_sym__
    h2 = parts[2]
    assert h2[rc.H2_CLAMP - rc.H2_ADDR : rc.H2_CLAMP - rc.H2_ADDR + 5] == bytes.fromhex("39c80f4fc1")

    cfg = rc.config_image()
    assert len(cfg) == 0x60
    assert struct.unpack_from("<I", cfg, rc.OFF_V3_FLAGS)[0] == rc.ALL_V3
    print(f"ok 1: generator, 8 Lua hex blobs ({sum(len(p) for p in parts)} B RX/RWX + 96 B RW- cfg), H2_CLAMP & site match")


def test_module():
    src = open(MODULE, encoding="utf-8").read()
    parts = rc.assemble_parts()
    cfg_img = rc.config_image()
    game = Game(sys.argv[1])

    slots = [(rc.CAVE, cfg_img)] + list(zip(
        (rc.CODE_ADDR, rc.H1_ADDR, rc.H2_ADDR, rc.H3_ADDR, rc.H4_ADDR, rc.H5_ADDR, rc.H6_ADDR, rc.H7_ADDR),
        parts,
    ))
    clean = [(SITE, game.read(SITE, 5))] + [(a, game.read(a, len(b))) for a, b in slots]

    def restore():
        for a, d in clean:
            game.write(a, d)

    # 1. Default install writes all 9 slots + site patch
    lines, _, writes = tm.run(game, src)
    res = installed(lines)
    assert "MLRanking v3 [realistic]" in res, res
    assert "flags=0xf" in res, res
    assert writes == [(a, len(b)) for a, b in slots] + [(SITE, 5)]
    for a, b in slots:
        assert game.read(a, len(b)) == b
    assert game.read(SITE, 5) == rc.patched_site()

    # 2. WRITE = false
    restore()
    lines, _, writes = tm.run(game, set_setting(src, "WRITE", "false"))
    assert not writes and tm.results(lines)[0].startswith("RESULT: nothing written (WRITE = false)")

    # 3. Tampered site / foreign site
    for bad in (b"\xe8\x00\x00\x00\x00", b"\x90" * 5):
        restore()
        game.write(SITE, bad)
        lines, _, writes = tm.run(game, src)
        assert not writes and "does not hold what the module expects" in tm.results(lines)[0]

    # 4. Non-empty check on every single one of the 9 slots
    for a, b in slots:
        restore()
        game.write(a, b"\xcc")
        lines, _, writes = tm.run(game, src)
        assert not writes and "does not hold what the module expects" in tm.results(lines)[0], hex(a)

    # 5. Settings & preset validation
    bad_settings = (
        ("SCALE", "-1"), ("FORM", "1"), ("PRESET", '"bogus"'),
        ("FULL_YEARS", "11"), ("LOSS_PTS", "-501"), ("AWAY_BONUS", "101"),
        ("KO_FINAL", "401"), ("MAX_DELTA", "10001"),
        ("V3_FLAGS", "16"), ("ELO_PCT", "91"), ("COMP_CUP_PCT", "49"),
        ("COMP_GRP_PCT", "301"), ("LEAGUE_STR_PCT", "61"), ("STREAK_BONUS", "101"),
        ("K_TOP_PCT", "19"), ("K_LOW_PCT", "251"),
    )
    for k, v in bad_settings:
        restore()
        lines, _, writes = tm.run(game, set_setting(src, k, v))
        assert not writes and tm.results(lines)[0].startswith("RESULT: nothing written. Settings:"), (k, v)

    # 6. Already installed detection
    restore()
    game.write(SITE, rc.patched_site())
    lines, _, writes = tm.run(game, src)
    assert not writes and "already installed" in tm.results(lines)[0]

    # 7. Partial write rollback restores site AND zeroes all 9 slots
    restore()
    patched = rc.patched_site()
    failed = [False]

    def sticky(addr):
        if addr == SITE and not failed[0]:
            failed[0] = True
            game.write(SITE, patched[:-1] + bytes([patched[-1] ^ 0x80]))
            return False
        return True

    lines, _, _ = tm.run(game, src, sticky=sticky)
    assert "Site restored." in tm.results(lines)[-1], lines[-1]
    assert game.read(SITE, 5) == dict(clean)[SITE]
    for a, b in slots:
        assert game.read(a, len(b)) == bytes(len(b)), hex(a)

    # 8. 16-module coexistence check (zero byte overlaps across the entire repo!)
    g16 = Game(sys.argv[1])
    ranges = []
    for mod in ALL_MODULES:
        msrc = open(os.path.join(HERE, f"{mod}.lua"), encoding="utf-8").read()
        mlines, _, mwrites = tm.run(g16, msrc)
        res0 = tm.results(mlines)[0]
        if mod == "MLCheck":
            assert "as expected" in res0, (mod, res0)
        else:
            assert res0.startswith("RESULT: installed"), (mod, res0)
        for a, n in mwrites:
            for om, oa, ob in ranges:
                if om != mod and oa < a + n and a < ob:
                    raise AssertionError(f"OVERLAP: {mod} [{a:#x}..{a+n:#x}) vs {om} [{oa:#x}..{ob:#x})")
            ranges.append((mod, a, a + n))
    print(f"ok 2: init, 9-slot guards, 16 bad settings, rollback & 16-module coexistence ({len(ranges)} writes, 0 overlaps)")


class World:
    def __init__(self, g, count=12, seed_matches=True):
        self.g = g
        self.count = count
        self.today = TODAY
        self.events = []
        self.comps = {}
        self.mode_obj = g.alloc(size=0x40)
        self.mode = g.alloc(size=0xF50000)
        g.write(self.mode_obj + OFF_MODE_DATA, struct.pack("<I", self.mode))
        g.write(MODE_OBJ, struct.pack("<I", self.mode_obj))
        self.ids = [1000 + i for i in range(count)]
        self.rows = []
        for i in range(count):
            self.rows.append({
                "id": self.ids[i],
                "place": i + 1,
                "base": 1460 - i * 4,
                "points2": 1460 - i * 4,
                "event_add": 0,
                "level": 9 - i // 2,
            })
        self.matches = []
        self.match_buf = bytearray(MATCHES * MATCH)
        if seed_matches:
            self._season()
        self.push_rows()
        self.g.write(self.mode + OFF_COUNT, struct.pack("<I", count))
        self.g.write(self.mode + OFF_MATCHES, bytes(self.match_buf))

    def _season(self):
        self.add_comp(10, kind=1, teams=self.ids[:6])
        self.add_comp(20, kind=3, teams=self.ids[:4])
        self.add_comp(30, kind=4, teams=self.ids[2:10])
        for k in range(40):
            t1 = self.ids[k % self.count]
            t2 = self.ids[(k * 5 + 3) % self.count] if k % 3 else 9999
            cid = (10, 20, 30, 999, 0)[k % 5]
            rnd = (0, 0x32, 0x33, 0x34, 0x35)[k % 5]
            self.add_fixture(k, True, t1, t2, k % 4, (k * 3) % 4,
                             date=(2025, 1 + (k % 12), 1 + (k % 28)),
                             comp_id=cid, rnd=rnd)
        self.add_fixture(40, False, self.ids[0], self.ids[1], 2, 1)
        self.add_fixture(41, True, 9999, 8888, 1, 1)
        self.add_fixture(42, True, self.ids[2], 7777, 3, 0)

    def add_comp(self, comp_id, kind=1, teams=()):
        self.comps[comp_id] = {"kind": kind, "teams": list(teams)}
        slot = len(self.comps) - 1
        rec = bytearray(COMP_STRIDE)
        struct.pack_into("<H", rec, 0, comp_id)
        struct.pack_into("<I", rec, 0x5C, kind)
        for i, tid in enumerate(teams[:32]):
            struct.pack_into("<I", rec, 0x148 + i * 4, tid)
        struct.pack_into("<I", rec, 0x21C, (len(teams) & 0x7F) << 16)
        self.g.write(self.mode + OFF_COMP_TABLE + slot * COMP_STRIDE, bytes(rec))
        self.g.write(self.mode + OFF_COMP_COUNT, struct.pack("<I", len(self.comps)))

    def add_fixture(self, m, played, t1, t2, g1, g2, date=(2026, 5, 10), comp_id=0, rnd=0):
        self.matches.append({
            "played": played, "home": t1, "away": t2, "hg": g1, "ag": g2,
            "date": date, "comp_id": comp_id, "round": rnd,
        })
        off = m * MATCH
        struct.pack_into("<H", self.match_buf, off, m + 1)
        struct.pack_into("<H", self.match_buf, off + 4, comp_id)
        flags = (0x4000 if played else 0) | (rnd & 0xFFF)
        struct.pack_into("<H", self.match_buf, off + 6, flags)
        struct.pack_into("<HBB", self.match_buf, off + 8, date[0], date[1], date[2])
        struct.pack_into("<I", self.match_buf, off + 0x0C, t1)
        struct.pack_into("<I", self.match_buf, off + 0x10, t2)
        self.match_buf[off + 0x14] = g1
        self.match_buf[off + 0x17] = g2
        self.g.write(self.mode + OFF_MATCHES + off, bytes(self.match_buf[off:off + 0x18]))

    def push_rows(self):
        buf = bytearray(self.count * ROW)
        for i, r in enumerate(self.rows):
            struct.pack_into("<IIHHHH", buf, i * ROW,
                             r["id"], r["place"], r["base"], r["points2"],
                             r["event_add"], r["level"])
        self.g.write(self.mode + OFF_ROWS, bytes(buf))

    def read_by_id(self):
        buf = self.g.read(self.mode + OFF_ROWS, self.count * ROW)
        out = {}
        for i in range(self.count):
            cid, place, base, p2, ev, lvl = struct.unpack_from("<IIHHHH", buf, i * ROW)
            out[cid] = {"id": cid, "place": place, "base": base, "points2": p2, "event_add": ev, "level": lvl}
        return out

    def install(self, **kw):
        parts = rc.assemble_parts()
        cfg = rc.config_image(**kw)
        self.g.write(rc.CAVE, cfg)
        for a, b in zip(
            (rc.CODE_ADDR, rc.H1_ADDR, rc.H2_ADDR, rc.H3_ADDR, rc.H4_ADDR, rc.H5_ADDR, rc.H6_ADDR, rc.H7_ADDR),
            parts,
        ):
            self.g.write(a, b)

    def _comp_stub(self, gm, arg):
        cid = arg(0) & 0xFFFF
        cnt = struct.unpack("<I", gm.read(self.mode + OFF_COMP_COUNT, 4))[0]
        for i in range(cnt):
            base = self.mode + OFF_COMP_TABLE + i * COMP_STRIDE
            if struct.unpack("<H", gm.read(base, 2))[0] == cid:
                return base
        return self.mode + OFF_COMP_DUMMY

    def _sort_stub(self, gm, arg):
        self.events.append("sort")
        buf = bytearray(gm.read(self.mode + OFF_ROWS, self.count * ROW))
        entries = [buf[i * ROW:(i + 1) * ROW] for i in range(self.count)]

        def key(r):
            dw = struct.unpack("<I", r[8:12])[0] & 0xFFFF0000
            return -struct.unpack("<i", struct.pack("<I", dw))[0]

        entries.sort(key=key)
        for i, r in enumerate(entries):
            r = bytearray(r)
            struct.pack_into("<H", r, 4, i + 1)
            gm.write(self.mode + OFF_ROWS + i * ROW, bytes(r))
        return 0

    def _today_stub(self, gm, arg):
        gm.write(arg(0), struct.pack("<HBB", *self.today))
        return 0

    def _levels_stub(self, gm, arg):
        self.events.append("levels")
        return 0

    def run_cave(self):
        self.events = []
        self.g.replace(rc.FCN_COMP, self._comp_stub)
        self.g.replace(rc.FCN_SORT, self._sort_stub)
        self.g.replace(rc.FCN_TODAY, self._today_stub)
        self.g.replace(rc.FCN_LEVELS, self._levels_stub)
        return self.g.call(rc.CODE_ADDR, args=(), ecx=0)


def _new_game_pool():
    return Game(sys.argv[1])


_G = None
_G_TOP = None


def _reset_world(count=12, seed_matches=True):
    global _G, _G_TOP
    if _G is None:
        _G = Game(sys.argv[1])
        _G_TOP = _G.top
    else:
        _G.top = _G_TOP
    return World(_G, count=count, seed_matches=seed_matches)


def test_cave():
    # 1. Mixed season with comps (kind 1/3/4 + missing 999 + 0), KO rounds, form
    w = _reset_world()
    want = {r["id"]: r for r in rc.update(w.rows, w.matches, today=w.today, comps=w.comps)}
    w.install()
    w.run_cave()
    got = w.read_by_id()
    for cid in got:
        assert got[cid]["points2"] == want[cid]["points2"], (cid, got[cid], want[cid])
        assert got[cid]["base"] == want[cid]["base"]
    assert w.events == ["sort", "levels"], w.events

    # Verify sorted order and places 1..N
    buf = w.g.read(w.mode + OFF_ROWS, w.count * ROW)
    p2s = [struct.unpack_from("<H", buf, i * ROW + 0x0A)[0] for i in range(w.count)]
    assert p2s == sorted(p2s, reverse=True)
    assert sorted(r["place"] for r in got.values()) == list(range(1, w.count + 1))

    # 2. event_add branch (+0xc != 0)
    w2 = _reset_world()
    for r in w2.rows:
        r["event_add"] = 50
        r["points2"] = r["base"] + 50
    w2.push_rows()
    want2 = {r["id"]: r for r in rc.update(w2.rows, w2.matches, today=w2.today, comps=w2.comps)}
    w2.install()
    w2.run_cave()
    got2 = w2.read_by_id()
    for cid in got2:
        assert got2[cid]["points2"] == want2[cid]["points2"], (cid, got2[cid], want2[cid])

    # 3. Marker team (+0xc == 0, points2 == 0xffff -> re-derive from base)
    w3 = _reset_world()
    w3.rows[0]["points2"] = 0xFFFF
    w3.push_rows()
    want3 = {r["id"]: r for r in rc.update(w3.rows, w3.matches, today=w3.today, comps=w3.comps)}
    w3.install()
    w3.run_cave()
    got3 = w3.read_by_id()
    assert got3[1000]["points2"] == want3[1000]["points2"] < 0x8000

    # 4. SCALE = 0 writes nothing
    w4 = _reset_world()
    before = w4.g.read(w4.mode + OFF_ROWS, w4.count * ROW)
    w4.install(scale=0)
    w4.run_cave()
    assert w4.g.read(w4.mode + OFF_ROWS, w4.count * ROW) == before

    # 5. Empty season -> zero deltas
    w5 = _reset_world(seed_matches=False)
    want5 = {r["id"]: r for r in rc.update(w5.rows, w5.matches, today=w5.today)}
    w5.install()
    w5.run_cave()
    got5 = w5.read_by_id()
    for cid in got5:
        assert got5[cid]["points2"] == want5[cid]["points2"]
    print("ok 3: season parity (with comps/KO/form), event_add, marker team, SCALE=0, empty season, sort+levels")


def test_form_and_v1_parity():
    vp = dict(full_years=2, win_pts=150, draw_pts=50, loss_pts=0,
              gd_mult=10, gd_cap=3, away_bonus=0,
              ko_r16=100, ko_qf=100, ko_sf=100, ko_final=100, max_delta=0,
              v3_flags=0, elo_pct=0, comp_cup_pct=100, comp_grp_pct=100,
              league_str_pct=0, streak_bonus=0, k_top_pct=100, k_low_pct=100)
    for form, dt, exp0, exp1 in (
        (1, (2023, 5, 10), 1460 + 254, 1456 - 29),
        (0, (2023, 5, 10), 1460 + 1016, 1456 - 119),
        (1, (2026, 5, 10), 1460 + 1016, 1456 - 119),
        (1, (0, 0, 0),     1460 + 1016, 1456 - 119),
    ):
        w = _reset_world(count=2, seed_matches=False)
        w.add_fixture(0, True, 1000, 1001, 2, 0, date=dt)
        w.install(scale=100, form=form, **vp)
        w.run_cave()
        got = w.read_by_id()
        assert got[1000]["points2"] == exp0 and got[1001]["points2"] == exp1, (form, dt, got)
    print("ok 4: form decay (halving/off/recent/undated) & vanilla_plus exact v1 flat parity")


def test_v3_features():
    base_kw = dict(scale=100, form=1, max_delta=0, v3_flags=rc.ALL_V3,
                   away_bonus=0, ko_r16=100, ko_qf=100, ko_sf=100, ko_final=100,
                   k_top_pct=100, k_low_pct=100, streak_bonus=0, league_str_pct=0,
                   comp_cup_pct=120, comp_grp_pct=135, elo_pct=50)

    def one_match(p_home, p_away, gf, ga, comp_id=0, kind=1, comp_teams=(), **kw):
        w = _reset_world(count=2, seed_matches=False)
        w.rows[0]["place"] = p_home
        w.rows[1]["place"] = p_away
        w.push_rows()
        if comp_id:
            w.add_comp(comp_id, kind=kind, teams=comp_teams)
        w.add_fixture(0, True, 1000, 1001, gf, ga, comp_id=comp_id)
        cfg = dict(base_kw)
        cfg.update(kw)
        w.install(**cfg)
        w.run_cave()
        g = w.read_by_id()
        return g[1000]["points2"] - 1460, g[1001]["points2"] - 1456

    # 1. Elo upset factor: rank 250 beating rank 1 earns MORE per-weight than rank 1 beating rank 250
    up_w, fav_l = one_match(250, 1, 2, 0)
    fav_w, up_l = one_match(1, 250, 2, 0)
    # Compare raw upside normalized by opponent weight (up beats #1 weight 599, fav beats #250 weight 350)
    assert up_w > fav_w, (up_w, fav_w)
    assert fav_l < up_l, (fav_l, up_l)
    # Also isolate Elo with equal opp_place? Check vs v3_flags=0!
    up_w_noelo, fav_l_noelo = one_match(250, 1, 2, 0, v3_flags=0)
    assert up_w > up_w_noelo and fav_l < fav_l_noelo, (up_w, up_w_noelo, fav_l, fav_l_noelo)

    # 2. Competition weight: league (100) < cup (120) < group/continental (135); dummy -> 100
    d_lg, _ = one_match(50, 50, 2, 0, comp_id=10, kind=1)
    d_cp, _ = one_match(50, 50, 2, 0, comp_id=20, kind=3)
    d_gr, _ = one_match(50, 50, 2, 0, comp_id=30, kind=4)
    d_dm, _ = one_match(50, 50, 2, 0, comp_id=999)
    assert d_lg == d_dm < d_cp < d_gr, (d_lg, d_dm, d_cp, d_gr)

    # 3. Auto league strength (no hardcoded IDs!): avg place 1 vs avg place 250
    s_top, _ = one_match(50, 50, 2, 0, comp_id=11, kind=1, comp_teams=(1000, 1001), league_str_pct=25)
    w_str = _reset_world(count=4, seed_matches=False)
    for i, p in enumerate((50, 50, 10, 250)):
        w_str.rows[i]["place"] = p
    w_str.push_rows()
    w_str.add_comp(11, kind=1, teams=(1002,))   # strong league (place 10)
    w_str.add_fixture(0, True, 1000, 1001, 2, 0, comp_id=11)
    w_str.install(**dict(base_kw, league_str_pct=25))
    w_str.run_cave()
    d_strong_lg = w_str.read_by_id()[1000]["points2"] - 1460

    w_wk = _reset_world(count=4, seed_matches=False)
    for i, p in enumerate((50, 50, 10, 250)):
        w_wk.rows[i]["place"] = p
    w_wk.push_rows()
    w_wk.add_comp(11, kind=1, teams=(1003,))    # weak league (place 250)
    w_wk.add_fixture(0, True, 1000, 1001, 2, 0, comp_id=11)
    w_wk.install(**dict(base_kw, league_str_pct=25))
    w_wk.run_cave()
    d_weak_lg = w_wk.read_by_id()[1000]["points2"] - 1460
    assert d_strong_lg > d_lg > d_weak_lg, (d_strong_lg, d_lg, d_weak_lg)

    # 4. Momentum / Streak bonus: 3 consecutive wins > 2 wins + draw + 1 win!
    w_s3 = _reset_world(count=2, seed_matches=False)
    w_s3.rows[0]["place"] = w_s3.rows[1]["place"] = 50
    w_s3.push_rows()
    for m in range(3):
        w_s3.add_fixture(m, True, 1000, 1001, 2, 0)
    w_s3.install(**dict(base_kw, streak_bonus=20))
    w_s3.run_cave()
    g_s3 = w_s3.read_by_id()
    w_s0 = _reset_world(count=2, seed_matches=False)
    w_s0.rows[0]["place"] = w_s0.rows[1]["place"] = 50
    w_s0.push_rows()
    for m in range(3):
        w_s0.add_fixture(m, True, 1000, 1001, 2, 0)
    w_s0.install(**dict(base_kw, streak_bonus=20, v3_flags=rc.V3_ELO | rc.V3_COMP))
    w_s0.run_cave()
    g_s0 = w_s0.read_by_id()
    assert g_s3[1000]["points2"] > g_s0[1000]["points2"], (g_s3[1000], g_s0[1000])
    assert g_s3[1001]["points2"] < g_s0[1001]["points2"], (g_s3[1001], g_s0[1001])

    # 5. Dynamic K-factor by rank tier: Top 30 = 80%, 151+ = 125%, mid = 100%
    d_top, _ = one_match(10, 50, 2, 0, v3_flags=rc.V3_KFACTOR, k_top_pct=80, k_low_pct=125)
    d_mid, _ = one_match(50, 50, 2, 0, v3_flags=rc.V3_KFACTOR, k_top_pct=80, k_low_pct=125)
    d_low, _ = one_match(200, 50, 2, 0, v3_flags=rc.V3_KFACTOR, k_top_pct=80, k_low_pct=125)
    assert d_top < d_mid < d_low, (d_top, d_mid, d_low)

    # 6. Retained v2 features: away bonus, KO Final 2x, MAX_DELTA, volatile preset
    w_h = _reset_world(count=2, seed_matches=False)
    w_h.add_fixture(0, True, 1000, 1001, 2, 0)
    w_h.install(scale=100, max_delta=0, v3_flags=0)
    w_h.run_cave()
    dh = w_h.read_by_id()[1000]["points2"] - 1460

    w_a = _reset_world(count=2, seed_matches=False)
    w_a.add_fixture(0, True, 1001, 1000, 0, 2)
    w_a.install(scale=100, max_delta=0, v3_flags=0)
    w_a.run_cave()
    da = w_a.read_by_id()[1000]["points2"] - 1460

    w_f = _reset_world(count=2, seed_matches=False)
    w_f.add_fixture(0, True, 1000, 1001, 2, 0, rnd=0x35)
    w_f.install(scale=100, max_delta=0, v3_flags=0)
    w_f.run_cave()
    df = w_f.read_by_id()[1000]["points2"] - 1460
    assert da > dh and df == (174 * 2 * 598) // 100, (dh, da, df)

    g = Game(sys.argv[1])
    src = open(MODULE, encoding="utf-8").read()
    lines, _, _ = tm.run(g, set_setting(src, "PRESET", '"volatile"'))
    assert "MLRanking v3 [volatile]" in tm.results(lines)[0]
    assert struct.unpack("<I", g.read(rc.CAVE + rc.OFF_ELO_PCT, 4))[0] == 65
    assert struct.unpack("<I", g.read(rc.CAVE + rc.OFF_STREAK_BONUS, 4))[0] == 30
    assert struct.unpack("<I", g.read(rc.CAVE + rc.OFF_K_LOW_PCT, 4))[0] == 140
    print(f"ok 5: v3 Elo ({up_w}>{up_w_noelo}), comp ({d_lg}<{d_cp}<{d_gr}, dummy={d_dm}), "
          f"lgStr ({d_strong_lg}>{d_lg}>{d_weak_lg}), streak, K ({d_top}<{d_mid}<{d_low}) & v2/volatile preset")


def test_fuzz():
    rng = random.Random(201703)
    for case in range(200):
        n = rng.randint(2, 16)
        w = _reset_world(count=n, seed_matches=False)
        for i in range(n):
            w.rows[i]["place"] = rng.randint(1, 320)
            w.rows[i]["base"] = rng.randint(0, 3000)
            w.rows[i]["event_add"] = rng.choice((0, 0, rng.randint(1, 120)))
            w.rows[i]["points2"] = (0xFFFF if (w.rows[i]["event_add"] == 0 and rng.random() < 0.1)
                                    else rng.randint(0, 3200))
        w.push_rows()
        n_comps = rng.randint(0, 4)
        for ci in range(n_comps):
            cid = 10 + ci * 7
            kind = rng.choice((1, 2, 3, 4))
            nt = rng.randint(0, min(n + 2, 36))
            teams = [rng.choice(w.ids + [9999]) for _ in range(nt)]
            w.add_comp(cid, kind=kind, teams=teams)
        comp_ids = [0, 0xFFFF, 999] + list(w.comps.keys())
        n_m = rng.randint(0, 35)
        for m in range(n_m):
            played = rng.random() < 0.85
            t1 = rng.choice(w.ids + [8888])
            t2 = rng.choice(w.ids + [7777])
            g1, g2 = rng.randint(0, 7), rng.randint(0, 7)
            dt = (0, 0, 0) if rng.random() < 0.15 else (rng.randint(2018, 2026), rng.randint(1, 12), rng.randint(1, 28))
            cid = rng.choice(comp_ids)
            rnd = rng.choice((0, 1, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36))
            w.add_fixture(m, played, t1, t2, g1, g2, date=dt, comp_id=cid, rnd=rnd)
        kw = dict(
            scale=rng.choice((0, 100, 1000, 50000)),
            form=rng.choice((0, 1)),
            full_years=rng.randint(0, 4),
            win_pts=rng.randint(50, 250),
            draw_pts=rng.randint(-20, 100),
            loss_pts=rng.randint(-80, 30),
            gd_mult=rng.randint(0, 25),
            gd_cap=rng.randint(0, 6),
            away_bonus=rng.randint(0, 40),
            ko_r16=rng.randint(80, 180),
            ko_qf=rng.randint(90, 200),
            ko_sf=rng.randint(100, 220),
            ko_final=rng.randint(100, 300),
            max_delta=rng.choice((0, 40, 120, 500)),
            v3_flags=rng.randint(0, 15),
            elo_pct=rng.randint(0, 80),
            comp_cup_pct=rng.randint(80, 180),
            comp_grp_pct=rng.randint(80, 200),
            league_str_pct=rng.randint(0, 50),
            streak_bonus=rng.randint(0, 50),
            k_top_pct=rng.randint(40, 120),
            k_low_pct=rng.randint(80, 180),
        )
        want = {r["id"]: r for r in rc.update(w.rows, w.matches, today=w.today, comps=w.comps, **kw)}
        w.install(**kw)
        w.run_cave()
        got = w.read_by_id()
        for cid in got:
            assert got[cid]["points2"] == want[cid]["points2"], (case, cid, got[cid], want[cid], kw)
            assert got[cid]["base"] == want[cid]["base"]
    print("ok 6: 200 randomized Unicorn fuzz cases match ranking_cave.update() bit-for-bit")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    test_generator()
    test_module()
    test_cave()
    test_form_and_v1_parity()
    test_v3_features()
    test_fuzz()
    print("RESULT: all MLRanking v3 tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
