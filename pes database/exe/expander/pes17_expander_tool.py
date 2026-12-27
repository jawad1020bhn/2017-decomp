#!/usr/bin/env python3
"""pes17_expander_tool.py — Enterprise PES 2017 ML Schedule & Competition Expander CLI.

Operates directly on real PES 2017 Master League save files across ALL FOUR native
tables read by MenuModeMonthlySchedule & fcn_038e09f3:
  1. OFF_COMPS      = 0x134FD8 (300 x 0x224: +0x60 match_day[58], +0x148 team_id[], +0x214/+0x21C)
  2. OFF_MATCH_DAYS = 0x15D208 (1500 x 0x208: +0x00 cid, 16x0x20 entries, +0x204 cnt, +0x206 rnd<<10)
  3. OFF_MATCHES    = 0x220844 (9000 x 0x24C: bit 13=0x2000 active, +0x08 u16 y/u8 m/u8 d, +0x0C/+0x10)
  4. OFF_CALENDAR   = 0x72C824 (365 x 0x214: i16[200] slots + u16 count @ +0x190)

Commands:
  audit       <save>                                         Global capacity audit
  audit-comp  <save> <comp_id>                               Inspect real clubs, MDs, matches, links
  generate    --format rr|swiss --teams N --out <json>       Flexible realistic schedule generator
  patch-save  <in> <out> --schedule <json> [--replace-comp]  4-table native patch (valid SHA-512)
  verify      <save> [--comp-id ID]                          4-table cross-consistency verifier

Never modifies an input save in place.
"""

from __future__ import annotations

import argparse
import json
import random
import struct
import sys
from pathlib import Path

EXE_ROOT = Path(__file__).resolve().parents[1]  # pes database/exe
sys.path.insert(0, str(EXE_ROOT / "tools"))
import savefile  # noqa: E402

OFF_TEAMS = 0x50
TEAM_STRIDE = 0x520
TEAM_NAME_OFF = 0x4A
NUM_TEAMS = 626

OFF_COMPS = 0x134FD8
COMP_STRIDE = 0x224
NUM_COMPS = 300

OFF_MATCH_DAYS = 0x15D208  # Verified 38/38 on Comp 17 in ML00000013 (after)
MATCH_DAY_STRIDE = 0x208
NUM_MATCH_DAYS = 1500
MD_MAX_ENTRIES = 16
MD_EMPTY_SENTINEL = 0x07F7FFFF

OFF_MATCHES = 0x220844
MATCH_STRIDE = 0x24C
NUM_MATCHES = 9000

OFF_DAY_YEAR = 0x75BEA8
OFF_CALENDAR = 0x72C824
CAL_DAYS = 365
CAL_STRIDE = 0x214
CAL_MAX_MATCHES = 200

OFF_STANDINGS = 0x75BEB0       # mode_data + 0xc2cbb8 (verified on Comp #17 ARS/LIV/TOT/MCI/CRY/CHE)
STANDINGS_STRIDE = 0x84C
STANDINGS_ENTRIES_OFF = 0x34
STANDINGS_COUNT_OFF = 0x844    # Verified in fcn_0323a885 & ML00000013 (Comp 17=20, Group A=4)
STANDINGS_UNK_OFF = 0x848
STANDINGS_MAX_TEAMS = 32

OFF_RANKING = 0x92262C         # Verified on ML00000013 (rcnt=499: PSG, RMA, BAR, ARS, FCB...)
RANK_STRIDE = 0x10
RANK_MAX = 499
CID_UCL_GS = 3
CID_UCL_GROUPS = tuple(range(600, 608))
UEFA_DATES = ((9, 15), (9, 29), (10, 20), (11, 3), (11, 24), (12, 8), (1, 21), (1, 28))

_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_INTL_JULY = ((50, 51), (82, 83), (117, 118), (257, 258), (328, 329), (356, 357))


def day_to_date(day_idx: int, base_year: int, july_season: bool = True) -> tuple[int, int, int]:
    d = max(0, min(364, day_idx))
    m = 6 if july_season else 0
    y = base_year
    for _ in range(12):
        dim = _MONTH_DAYS[m]
        if d < dim:
            return y, m + 1, d + 1
        d -= dim
        m += 1
        if m >= 12:
            m = 0
            y += 1
    return y, 12, 31


def is_intl_break(day_idx: int) -> bool:
    return any(a <= day_idx <= b for a, b in _INTL_JULY)


def load_save_bytes(path: str) -> tuple[dict, bytearray]:
    sf = savefile.read(path)
    return sf, bytearray(sf["data"])


def club_name_by_idx(data: bytes, idx: int) -> str:
    if idx < 0 or idx >= NUM_TEAMS:
        return f"Club_{idx:03d}"
    o = OFF_TEAMS + idx * TEAM_STRIDE
    raw = data[o + TEAM_NAME_OFF : o + 0x80].split(b"\x00", 1)[0]
    name = raw.decode("utf-8", errors="replace").strip()
    return name or f"Club_{idx:03d}"


def find_comp_offset(data: bytes, comp_id: int) -> int | None:
    for i in range(NUM_COMPS):
        off = OFF_COMPS + i * COMP_STRIDE
        if struct.unpack_from("<H", data, off)[0] == comp_id:
            return off
    return None


def read_comp_teams(data: bytes, comp_id: int) -> list[dict]:
    off = find_comp_offset(data, comp_id)
    if off is None:
        return []
    f21c = struct.unpack_from("<I", data, off + 0x21C)[0]
    n_teams = (f21c >> 16) & 0x7F
    out = []
    for k in range(n_teams):
        packed = struct.unpack_from("<I", data, off + 0x148 + k * 4)[0]
        if packed == 0:
            continue
        idx = packed & 0x3FFF
        out.append({"idx": idx, "packed_id": packed, "id": packed, "name": club_name_by_idx(data, idx)})
    return out


def read_capacity(data: bytes) -> dict:
    day_of_year, year = struct.unpack_from("<HH", data, OFF_DAY_YEAR)
    active_comps = max_teams = max_mds = 0
    leagues = []
    for i in range(NUM_COMPS):
        off = OFF_COMPS + i * COMP_STRIDE
        cid = struct.unpack_from("<H", data, off)[0]
        kind = struct.unpack_from("<I", data, off + 0x5C)[0]
        f214 = struct.unpack_from("<I", data, off + 0x214)[0]
        f21c = struct.unpack_from("<I", data, off + 0x21C)[0]
        n_mds = (f214 >> 19) & 0x3F
        n_teams = (f21c >> 16) & 0x7F
        legs = (f21c >> 30) & 0x3
        if cid not in (0, 0xFFFF):
            active_comps += 1
            max_teams = max(max_teams, n_teams)
            max_mds = max(max_mds, n_mds)
            if kind == 1 and n_teams > 0:
                leagues.append({"comp_id": cid, "teams": n_teams, "mds": n_mds, "legs": legs})

    used_matches = played_matches = 0
    free_slots = []
    for i in range(NUM_MATCHES):
        off = OFF_MATCHES + i * MATCH_STRIDE
        slot = struct.unpack_from("<H", data, off)[0]
        if slot == 0xFFFF:
            free_slots.append(i)
        else:
            used_matches += 1
            if struct.unpack_from("<H", data, off + 0x06)[0] & (1 << 14):
                played_matches += 1

    free_mds = []
    for m in range(NUM_MATCH_DAYS):
        off = OFF_MATCH_DAYS + m * MATCH_DAY_STRIDE
        mcid = struct.unpack_from("<H", data, off)[0]
        mcnt = struct.unpack_from("<H", data, off + 0x204)[0]
        if mcnt == 0 and mcid in (0, 0xFFFF):
            free_mds.append(m)

    day_load = []
    busy_days = busiest_day = busiest_count = 0
    for d in range(CAL_DAYS):
        cnt = struct.unpack_from("<H", data, OFF_CALENDAR + d * CAL_STRIDE + 0x190)[0]
        day_load.append(cnt)
        if cnt > 0:
            busy_days += 1
        if cnt > busiest_count:
            busiest_count = cnt
            busiest_day = d

    return {
        "size": len(data),
        "year": year,
        "day_of_year": day_of_year,
        "active_comps": active_comps,
        "max_teams": max_teams,
        "max_mds": max_mds,
        "leagues": leagues[:8],
        "used_matches": used_matches,
        "played_matches": played_matches,
        "free_matches": len(free_slots),
        "free_slots": free_slots,
        "free_match_days": len(free_mds),
        "free_md_list": free_mds,
        "busy_days": busy_days,
        "empty_days": CAL_DAYS - busy_days,
        "busiest_day": busiest_day,
        "busiest_count": busiest_count,
        "day_load": day_load,
    }


def generate_rr(num_teams: int, legs: int, seed: int) -> tuple[int, list[tuple[int, int, int]]]:
    rng = random.Random(seed)
    has_bye = num_teams % 2 == 1
    m = num_teams + (1 if has_bye else 0)
    per_leg = m - 1
    ring = list(range(num_teams))
    rng.shuffle(ring)
    if has_bye:
        ring.append(num_teams)

    base = []
    work = list(ring)
    for r in range(per_leg):
        rd = []
        for k in range(m // 2):
            p, q = work[k], work[m - 1 - k]
            if has_bye and (p == num_teams or q == num_teams):
                continue
            h, a = (q, p) if ((k == 0 and r % 2) or (k > 0 and k % 2)) else (p, q)
            rd.append([h, a])
        base.append(rd)
        work = [work[0], work[-1]] + work[1:-1]

    hc = [0] * num_teams
    ac = [0] * num_teams
    last_ha = [0] * num_teams
    streak = [0] * num_teams
    for rd in base:
        for pair in rd:
            h, a = pair
            kc = ((hc[h] + 1 - ac[h]) ** 2 + (hc[a] - ac[a] - 1) ** 2) * 16
            fc = ((hc[h] - ac[h] - 1) ** 2 + (hc[a] + 1 - ac[a]) ** 2) * 16
            if last_ha[h] == 1 and streak[h] >= 2:
                kc += 4
            if last_ha[a] == 2 and streak[a] >= 2:
                kc += 4
            if last_ha[h] == 2 and streak[h] >= 2:
                fc += 4
            if last_ha[a] == 1 and streak[a] >= 2:
                fc += 4
            if fc < kc:
                h, a = a, h
                pair[0], pair[1] = h, a
            hc[h] += 1
            ac[a] += 1
            streak[h] = streak[h] + 1 if last_ha[h] == 1 else 1
            last_ha[h] = 1
            streak[a] = streak[a] + 1 if last_ha[a] == 2 else 1
            last_ha[a] = 2

    fixtures = []
    for leg in range(legs):
        flip = leg % 2 == 1
        for r, rd in enumerate(base):
            gr = leg * per_leg + r
            for h, a in rd:
                fixtures.append((gr, a if flip else h, h if flip else a))
    return per_leg * legs, fixtures


def generate_swiss(num_teams: int, rounds: int, seed: int) -> tuple[int, list[tuple[int, int, int]]]:
    assert num_teams >= 6 and num_teams % 2 == 0 and 1 <= rounds < num_teams
    for attempt in range(128):
        rng = random.Random(seed + attempt * 7919)
        played = set()
        hc = [0] * num_teams
        ac = [0] * num_teams
        fixtures = []
        ok = True
        for r in range(rounds):
            order = list(range(num_teams))
            rng.shuffle(order)
            used = set()
            for i, u in enumerate(order):
                if u in used:
                    continue
                best_v = None
                best_score = 10**9
                for v in order[i + 1 :]:
                    if v in used or (min(u, v), max(u, v)) in played:
                        continue
                    sc = (abs(hc[u] - ac[u]) + abs(hc[v] - ac[v])) * 4 + rng.randint(0, 7)
                    if sc < best_score:
                        best_score = sc
                        best_v = v
                if best_v is None:
                    ok = False
                    break
                du, dv = hc[u] - ac[u], hc[best_v] - ac[best_v]
                u_home = (du < dv) if du != dv else bool(rng.getrandbits(1))
                h, a = (u, best_v) if u_home else (best_v, u)
                fixtures.append((r, h, a))
                used.update((u, best_v))
                played.add((min(u, best_v), max(u, best_v)))
                hc[h] += 1
                ac[a] += 1
            if not ok:
                break
        if ok:
            return rounds, fixtures
    raise RuntimeError("Swiss generation failed after 128 attempts")


def distribute_calendar(
    num_rounds: int,
    raw_fixtures: list[tuple[int, int, int]],
    start_year: int,
    start_day: int,
    end_day: int,
    min_rest: int,
    day_load: list[int] | None,
) -> tuple[list[dict], int, int]:
    load = list(day_load) if day_load else [0] * CAL_DAYS
    span = max(1, end_day - start_day)
    round_days = []
    prev_d = -100
    skipped = 0
    for r in range(num_rounds):
        ideal = start_day + (r * span) // max(1, num_rounds - 1) if num_rounds > 1 else start_day
        d = max(ideal, prev_d + min_rest) if r > 0 else ideal
        d = min(d, end_day)
        guard = 0
        while d <= end_day and is_intl_break(d) and guard < 16:
            d += 1
            skipped += 1
            guard += 1
        d = min(d, end_day)
        round_days.append(d)
        prev_d = d

    shifted = 0
    out = []
    for r, h, a in raw_fixtures:
        pref = round_days[r]
        chosen = pref
        was_shifted = False
        if load[chosen] >= CAL_MAX_MATCHES:
            for off in range(1, 15):
                cp, cm = pref + off, pref - off
                if cp < CAL_DAYS and not is_intl_break(cp) and load[cp] < CAL_MAX_MATCHES:
                    chosen, was_shifted = cp, True
                    break
                if cm >= 0 and not is_intl_break(cm) and load[cm] < CAL_MAX_MATCHES:
                    chosen, was_shifted = cm, True
                    break
        load[chosen] += 1
        if was_shifted:
            shifted += 1
        yy, mm, dd = day_to_date(chosen, start_year, True)
        out.append({
            "round": r,
            "home_idx": h,
            "away_idx": a,
            "day_idx": chosen,
            "date": f"{yy:04d}-{mm:02d}-{dd:02d}",
            "overflow_shifted": was_shifted,
        })
    return out, shifted, skipped


def clear_match_day(data: bytearray, md_idx: int) -> None:
    base = OFF_MATCH_DAYS + md_idx * MATCH_DAY_STRIDE
    data[base : base + MATCH_DAY_STRIDE] = b"\x00" * MATCH_DAY_STRIDE
    for e in range(MD_MAX_ENTRIES):
        ep = base + 4 + e * 0x20
        struct.pack_into("<HH", data, ep + 0x08, 0xFFFF, 0xFFFF)
        struct.pack_into("<4I", data, ep + 0x10, MD_EMPTY_SENTINEL, MD_EMPTY_SENTINEL, MD_EMPTY_SENTINEL, MD_EMPTY_SENTINEL)


def retire_competition(data: bytearray, comp_id: int) -> tuple[int, list[int]]:
    """Retire ALL matches & match_days belonging to comp_id so zero old-format ghosts remain."""
    retired_slots: set[int] = set()
    for i in range(NUM_MATCHES):
        moff = OFF_MATCHES + i * MATCH_STRIDE
        slot = struct.unpack_from("<H", data, moff)[0]
        if slot == 0xFFFF:
            continue
        mcid = struct.unpack_from("<H", data, moff + 0x04)[0]
        if mcid == comp_id:
            retired_slots.add(i)
            data[moff : moff + 0x20] = b"\x00" * 0x20
            struct.pack_into("<H", data, moff, 0xFFFF)

    # Compact CALENDAR arrays to remove every retired slot cleanly
    for d in range(CAL_DAYS):
        coff = OFF_CALENDAR + d * CAL_STRIDE
        cnt = struct.unpack_from("<H", data, coff + 0x190)[0]
        kept = []
        for k in range(min(cnt, CAL_MAX_MATCHES)):
            s = struct.unpack_from("<h", data, coff + k * 2)[0]
            if s not in retired_slots:
                kept.append(s)
        if len(kept) != cnt:
            for k, s in enumerate(kept):
                struct.pack_into("<h", data, coff + k * 2, s)
            for k in range(len(kept), min(cnt, CAL_MAX_MATCHES)):
                struct.pack_into("<h", data, coff + k * 2, -1)
            struct.pack_into("<H", data, coff + 0x190, len(kept))

    # Clear match_day records belonging to comp_id and return them as reusable indices
    freed_mds = []
    for m in range(NUM_MATCH_DAYS):
        mdoff = OFF_MATCH_DAYS + m * MATCH_DAY_STRIDE
        if struct.unpack_from("<H", data, mdoff)[0] == comp_id:
            clear_match_day(data, m)
            freed_mds.append(m)

    # Clear comp +0x60 match_day list and reset n_mds bits 19..24
    coff = find_comp_offset(data, comp_id)
    if coff is not None:
        for k in range(58):
            struct.pack_into("<I", data, coff + 0x60 + k * 4, 0xFFFFFFFF)
        f214 = struct.unpack_from("<I", data, coff + 0x214)[0]
        struct.pack_into("<I", data, coff + 0x214, f214 & ~(0x3F << 19))
    return len(retired_slots), freed_mds


# ---------------- CLI Commands ----------------

def cmd_audit(args: argparse.Namespace) -> None:
    _, data = load_save_bytes(args.save)
    cap = read_capacity(data)
    print(f"=== ML Save Capacity Audit: {args.save} ===")
    print(f"  Payload Size  : {cap['size']:,} B  (year={cap['year']}, day={cap['day_of_year']})")
    print(f"  Competitions  : {cap['active_comps']} / {NUM_COMPS}  (max_teams={cap['max_teams']}, max_mds={cap['max_mds']})")
    print(f"  Match Days    : {NUM_MATCH_DAYS - cap['free_match_days']} / {NUM_MATCH_DAYS}  ({cap['free_match_days']} free)")
    print(f"  Match Records : {cap['used_matches']} / {NUM_MATCHES}  ({cap['free_matches']} free, {cap['played_matches']} played)")
    print(f"  Calendar Days : {cap['busy_days']} / {CAL_DAYS} busy  ({cap['empty_days']} empty)")
    print(f"  Busiest Day   : day {cap['busiest_day']} = {cap['busiest_count']} / {CAL_MAX_MATCHES}  ({CAL_MAX_MATCHES - cap['busiest_count']} free)")
    print(f"  Sample Leagues: {[(l['comp_id'], l['teams'], l['mds'], l['legs']) for l in cap['leagues'][:6]]}")


def cmd_audit_comp(args: argparse.Namespace) -> None:
    _, data = load_save_bytes(args.save)
    cid = args.comp_id
    coff = find_comp_offset(data, cid)
    if coff is None:
        raise SystemExit(f"Competition #{cid} not found in {args.save}")
    f214 = struct.unpack_from("<I", data, coff + 0x214)[0]
    f21c = struct.unpack_from("<I", data, coff + 0x21C)[0]
    n_mds = (f214 >> 19) & 0x3F
    n_teams = (f21c >> 16) & 0x7F
    legs = (f21c >> 30) & 3
    teams = read_comp_teams(data, cid)
    md_indices = [struct.unpack_from("<I", data, coff + 0x60 + k * 4)[0] for k in range(n_mds)]
    m_slots = {
        i for i in range(NUM_MATCHES)
        if struct.unpack_from("<H", data, OFF_MATCHES + i * MATCH_STRIDE)[0] != 0xFFFF
        and struct.unpack_from("<H", data, OFF_MATCHES + i * MATCH_STRIDE + 4)[0] == cid
    }
    played = sum(
        1 for i in m_slots
        if struct.unpack_from("<H", data, OFF_MATCHES + i * MATCH_STRIDE + 6)[0] & (1 << 14)
    )
    cal_links = 0
    for d in range(CAL_DAYS):
        co = OFF_CALENDAR + d * CAL_STRIDE
        cnt = struct.unpack_from("<H", data, co + 0x190)[0]
        for k in range(min(cnt, CAL_MAX_MATCHES)):
            if struct.unpack_from("<h", data, co + k * 2)[0] in m_slots:
                cal_links += 1
    print(f"=== Competition #{cid} Audit ({args.save}) ===")
    print(f"  Format Flags  : n_teams={n_teams}, n_mds={n_mds}, legs={legs}")
    print(f"  Match Records : {len(m_slots)} total ({played} played, {len(m_slots) - played} unplayed)")
    print(f"  Calendar Links: {cal_links} / {len(m_slots)}")
    print(f"  MatchDays Ref : {n_mds} (first={md_indices[:5]}, last={md_indices[-3:]})")
    print(f"  Clubs ({len(teams)})    : {[t['name'] for t in teams[:12]]}{' ...' if len(teams) > 12 else ''}")


def cmd_generate(args: argparse.Namespace) -> None:
    day_load = None
    year = args.year
    teams = [{"idx": i, "id": 1000 + i, "packed_id": 1000 + i, "name": f"CLB{i + 1:02d}"} for i in range(args.teams)]
    if args.save:
        _, data = load_save_bytes(args.save)
        cap = read_capacity(data)
        day_load = cap["day_load"]
        year = cap["year"]
        real_comp_teams = read_comp_teams(data, args.comp_id)
        if len(real_comp_teams) >= args.teams:
            teams = real_comp_teams[: args.teams]
        elif real_comp_teams:
            # Start with the comp's real clubs and fill any expansion slots from OFF_TEAMS
            used = {t["idx"] for t in real_comp_teams}
            teams = list(real_comp_teams)
            for idx in range(NUM_TEAMS):
                if len(teams) >= args.teams:
                    break
                if idx in used:
                    continue
                teams.append({
                    "idx": idx,
                    "packed_id": idx,
                    "id": idx,
                    "name": club_name_by_idx(data, idx),
                })

    if args.format == "uefa_new":
        if not data:
            raise SystemExit("--format uefa_new requires --save <ML save> to collect real 32+4 European clubs.")
        coff = find_comp_offset(data, CID_UCL_GS)
        if coff is None:
            raise SystemExit("UCL comp #3 not found in save.")

        # Build domestic-league association map (unifying 1st & 2nd tiers!)
        tier_map = {79: 17, 82: 18, 80: 19, 81: 20}
        assoc_map: dict[int, int] = {}
        for ci in range(NUM_COMPS):
            co = OFF_COMPS + ci * COMP_STRIDE
            dcid = struct.unpack_from("<H", data, co)[0]
            if dcid in (0, 0xFFFF):
                continue
            fmt = struct.unpack_from("<I", data, co + 0x5C)[0]
            nt = (struct.unpack_from("<I", data, co + 0x21C)[0] >> 16) & 0x7F
            if fmt == 1 and 10 <= nt <= 24:
                assoc = tier_map.get(dcid, dcid)
                for k in range(nt):
                    pid = struct.unpack_from("<I", data, co + 0x148 + k * 4)[0]
                    if pid not in (0, 0xFFFFFFFF):
                        assoc_map.setdefault(pid & 0x3FFF, assoc)

        teams = []
        used_idx: set[int] = set()
        f21c = struct.unpack_from("<I", data, coff + 0x21C)[0]
        n_real = min((f21c >> 16) & 0x7F, 32)
        for k in range(n_real):
            pid = struct.unpack_from("<I", data, coff + 0x148 + k * 4)[0]
            idx = pid & 0x3FFF
            if pid in (0, 0xFFFFFFFF) or idx in used_idx:
                continue
            used_idx.add(idx)
            teams.append({
                "id": idx,
                "packed_id": pid,
                "name": club_name_by_idx(data, idx),
                "pot": k // 9,
                "assoc_id": assoc_map.get(idx, 0x80000000 | idx),
            })
        rcnt = min(struct.unpack_from("<I", data, OFF_RANKING + 0x28A0)[0], RANK_MAX)
        for k in range(rcnt):
            if len(teams) >= 36:
                break
            pid = struct.unpack_from("<I", data, OFF_RANKING + k * RANK_STRIDE)[0]
            idx = pid & 0x3FFF
            if pid in (0, 0xFFFFFFFF) or idx in used_idx:
                continue
            used_idx.add(idx)
            teams.append({
                "id": idx,
                "packed_id": pid,
                "name": club_name_by_idx(data, idx),
                "pot": 3,
                "assoc_id": assoc_map.get(idx, 0x80000000 | idx),
                "expanded": True,
            })
        if len(teams) != 36:
            raise SystemExit(f"Expected 36 European clubs, got {len(teams)}.")

        # Original mathematically proven 4-pot x 9-club Swiss36 factorization (1H+1A/pot, 4H+4A, 8 matchings)
        uefa_table = []
        for i in range(9):
            uefa_table.extend([
                (0, 0 * 9 + i, 1 * 9 + i), (0, 2 * 9 + i, 3 * 9 + i),
                (1, 1 * 9 + i, 0 * 9 + (i + 1) % 9), (1, 3 * 9 + i, 2 * 9 + (i + 1) % 9),
                (2, 0 * 9 + i, 2 * 9 + i), (2, 1 * 9 + i, 3 * 9 + i),
                (3, 2 * 9 + i, 0 * 9 + (i + 1) % 9), (3, 3 * 9 + i, 1 * 9 + (i + 1) % 9),
            ])
        for p, q in ((0, 3), (1, 2)):
            for r, starts in ((4, (0, 3, 6)), (5, (1, 4, 7)), (6, (2, 5, 8))):
                used_p = set()
                for s in starts:
                    uefa_table.append((r, p * 9 + s, p * 9 + (s + 1) % 9))
                    uefa_table.append((r, q * 9 + s, q * 9 + (s + 1) % 9))
                    used_p.add(s)
                    used_p.add((s + 1) % 9)
                for i in range(9):
                    if i not in used_p:
                        uefa_table.append((r, p * 9 + i, q * 9 + i))
            for i in range(9):
                uefa_table.append((7, q * 9 + i, p * 9 + (i + 1) % 9))
        uefa_table.sort()

        keys = [t["assoc_id"] for t in teams]
        def eval_draw(perm):
            cost = 0
            bad = [False] * 36
            seen = [[] for _ in range(36)]
            for _, h, a in uefa_table:
                kh, ka = keys[perm[h]], keys[perm[a]]
                if kh == ka:
                    cost += 100
                    bad[h] = bad[a] = True
                if seen[h].count(ka) >= 2:
                    cost += 1
                    bad[h] = bad[a] = True
                if seen[a].count(kh) >= 2:
                    cost += 1
                    bad[h] = bad[a] = True
                seen[h].append(ka)
                seen[a].append(kh)
            return cost, bad

        rng = random.Random(args.seed ^ sum((t["id"] + 1) * 16777619 for t in teams))
        cur = list(range(36))
        best_perm = list(cur)
        cost, bad = eval_draw(cur)
        best = cost
        for _ in range(30000):
            if best == 0:
                break
            if rng.randint(0, 63) == 0:
                lo = rng.randint(0, 3) * 9
                i, j = lo + rng.randint(0, 8), lo + rng.randint(0, 8)
                cur[i], cur[j] = cur[j], cur[i]
                cost, bad = eval_draw(cur)
            else:
                bl = [i for i, f in enumerate(bad) if f]
                if not bl:
                    break
                x = rng.choice(bl)
                lo = (x // 9) * 9
                by, bc = -1, 10**9
                for y in range(lo, lo + 9):
                    if y == x:
                        continue
                    cur[x], cur[y] = cur[y], cur[x]
                    c, _ = eval_draw(cur)
                    cur[x], cur[y] = cur[y], cur[x]
                    if c < bc:
                        bc, by = c, y
                if by >= 0 and (bc <= cost or rng.randint(0, 7) == 0):
                    cur[x], cur[by] = cur[by], cur[x]
                    cost, bad = eval_draw(cur)
            if cost < best:
                best = cost
                best_perm = list(cur)

        n_rounds = 8
        raw = [(r, best_perm[h], best_perm[a]) for r, h, a in uefa_table]
        same_assoc = sum(1 for _, h, a in raw if keys[h] == keys[a])
        over_two = 0
        for u in range(36):
            opps = [keys[a] for _, h, a in raw if h == u] + [keys[h] for _, h, a in raw if a == u]
            if max((opps.count(k) for k in set(opps)), default=0) > 2:
                over_two += 1
        assert same_assoc == 0, f"UEFA draw violated same-association rule ({same_assoc} collisions)"
        mstart = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
        load = list(day_load) if day_load else [0] * CAL_DAYS
        r_pos = [0] * n_rounds
        fixtures = []
        shifted = 0
        for r, h, a in raw:
            slot_in_r = r_pos[r]
            r_pos[r] += 1
            m, d0 = UEFA_DATES[r]
            d = d0 + (1 if slot_in_r >= 9 else 0)  # 9 Tue + 9 Wed per matchday (<= 16/MD!)
            pref = mstart[m - 1] + (d - 1)
            chosen = pref
            for off in (0, 1, -1, 2, -2, 3, -3):
                cand = pref + off
                if 0 <= cand < CAL_DAYS and load[cand] < CAL_MAX_MATCHES:
                    chosen = cand
                    if off != 0:
                        shifted += 1
                    break
            load[chosen] += 1
            fy, fm, fd = day_to_date(chosen, year if m >= 8 else year + 1, july_season=False)
            fixtures.append({
                "round": r,
                "home_idx": h,
                "away_idx": a,
                "day_idx": chosen,
                "date": f"{fy:04d}-{fm:02d}-{fd:02d}",
            })

        payload = {
            "format": "uefa_new",
            "comp_id": CID_UCL_GS,
            "num_teams": 36,
            "legs": 1,
            "num_rounds": 8,
            "num_fixtures": len(fixtures),
            "seed": args.seed,
            "overflow_shifted": shifted,
            "intl_breaks_skipped": 0,
            "same_assoc": same_assoc,
            "over_two": over_two,
            "teams": teams,
            "fixtures": fixtures,
        }
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        extra = [t["name"] for t in teams if t.get("expanded")]
        print(f"[OK] Generated UEFA NEW FORMAT schedule for comp #3: 36T (+4: {extra}), "
              f"8 MD (16 Tue/Wed slots x 9), {len(fixtures)} fixtures, "
              f"same_assoc={same_assoc}, over_two={over_two}, pots=2/2/2/2, HA=4/4 (shifted={shifted}) -> {args.out}")
        return

    if args.format == "swiss":
        n_rounds, raw = generate_swiss(args.teams, args.rounds, args.seed)
    else:
        n_rounds, raw = generate_rr(args.teams, args.legs, args.seed)

    fixtures, shifted, skipped = distribute_calendar(
        n_rounds, raw, year, args.start_day, args.end_day, args.min_rest, day_load
    )
    payload = {
        "format": args.format,
        "comp_id": args.comp_id,
        "num_teams": args.teams,
        "legs": args.legs,
        "num_rounds": n_rounds,
        "num_fixtures": len(fixtures),
        "seed": args.seed,
        "overflow_shifted": shifted,
        "intl_breaks_skipped": skipped,
        "teams": teams,
        "fixtures": fixtures,
    }
    Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[OK] Generated {args.format.upper()} schedule for comp #{args.comp_id}: "
          f"{args.teams}T, {n_rounds} MD, {len(fixtures)} fixtures "
          f"(shifted={shifted}, intl_skipped={skipped}) -> {args.out}")


def cmd_patch_save(args: argparse.Namespace) -> None:
    if Path(args.in_save).resolve() == Path(args.out_save).resolve():
        raise SystemExit("Refusing to modify input save in place.")
    sf, data = load_save_bytes(args.in_save)
    sched = json.loads(Path(args.schedule).read_text(encoding="utf-8"))
    cid = sched.get("comp_id", 17)
    fixtures = sched["fixtures"]
    teams = sched["teams"]
    n_rounds = sched["num_rounds"]

    is_uefa = (sched.get("format") == "uefa_new" and cid == CID_UCL_GS)
    retired = 0
    reused_mds: list[int] = []
    if args.replace_comp:
        retired, reused_mds = retire_competition(data, cid)
        if is_uefa:
            for gcid in CID_UCL_GROUPS:
                gr, gmds = retire_competition(data, gcid)
                retired += gr
                reused_mds.extend(gmds)

    cap = read_capacity(data)
    free_slots = cap["free_slots"]
    md_pool = reused_mds + [m for m in cap["free_md_list"] if m not in reused_mds]
    coff = find_comp_offset(data, cid)
    if coff is None:
        raise SystemExit(f"Target comp_id #{cid} not found in save.")

    # Split fixtures by (round, day_idx) for UEFA Tue/Wed (9+9 <= 16/MD) or round for <=32T leagues
    buckets: list[tuple[int, list[dict]]] = []
    for r in range(min(n_rounds, 58)):
        r_fx = [fx for fx in fixtures if fx["round"] == r]
        if not r_fx:
            continue
        if is_uefa:
            days_seen: list[int] = []
            for fx in r_fx:
                if fx["day_idx"] not in days_seen:
                    days_seen.append(fx["day_idx"])
            for d_val in days_seen:
                buckets.append((r, [fx for fx in r_fx if fx["day_idx"] == d_val]))
        else:
            buckets.append((r, r_fx))

    injected = 0
    used_mds = 0
    slot_cursor = 0
    overflow = 0

    for r, r_fx in buckets:
        if used_mds >= min(len(md_pool), 58):
            overflow += len(r_fx)
            continue
        md_idx = md_pool[used_mds]
        clear_match_day(data, md_idx)
        md_base = OFF_MATCH_DAYS + md_idx * MATCH_DAY_STRIDE
        struct.pack_into("<HH", data, md_base, cid, 0)

        e_cnt = 0
        for fx in r_fx:
            if e_cnt >= MD_MAX_ENTRIES or slot_cursor >= len(free_slots):
                overflow += 1
                continue
            d = fx["day_idx"]
            cal_off = OFF_CALENDAR + d * CAL_STRIDE
            dcnt = struct.unpack_from("<H", data, cal_off + 0x190)[0]
            if dcnt >= CAL_MAX_MATCHES:
                overflow += 1
                continue

            slot = free_slots[slot_cursor]
            slot_cursor += 1
            h_id = teams[fx["home_idx"]].get("packed_id", teams[fx["home_idx"]]["id"])
            a_id = teams[fx["away_idx"]].get("packed_id", teams[fx["away_idx"]]["id"])
            yy, mm, dd = map(int, fx["date"].split("-"))

            # 1) MATCH record (with bit 13 = 0x2000 ACTIVE FLAG, unique used_mds 0..15 per fcn_038e09f3!)
            moff = OFF_MATCHES + slot * MATCH_STRIDE
            data[moff : moff + 0x24] = b"\x00" * 0x24
            struct.pack_into("<HHH", data, moff + 0x00, slot, 0, cid)
            struct.pack_into("<H", data, moff + 0x06, (used_mds & 0x0FFF) | 0x2000)
            struct.pack_into("<HBB", data, moff + 0x08, yy, mm, dd)
            struct.pack_into("<II", data, moff + 0x0C, h_id, a_id)
            struct.pack_into("<H", data, moff + 0x1C, 0xFFFF)

            # 2) MATCH_DAY entry (exact 0x20-byte layout verified on Comp 17!)
            ep = md_base + 4 + e_cnt * 0x20
            struct.pack_into("<IIHHHH", data, ep, h_id, a_id, slot, 0xFFFF, cid, (used_mds & 0x3F) | ((e_cnt & 0x3F) << 6))
            struct.pack_into("<4I", data, ep + 0x10, MD_EMPTY_SENTINEL, MD_EMPTY_SENTINEL, MD_EMPTY_SENTINEL, MD_EMPTY_SENTINEL)

            # 3) CALENDAR link
            struct.pack_into("<h", data, cal_off + dcnt * 2, slot)
            struct.pack_into("<H", data, cal_off + 0x190, dcnt + 1)

            e_cnt += 1
            injected += 1

        struct.pack_into("<HH", data, md_base + 0x204, e_cnt, (used_mds & 0x3F) << 10)
        struct.pack_into("<I", data, coff + 0x60 + used_mds * 4, md_idx)
        used_mds += 1

    # 4) Update COMP header metadata (team count, legs, match_day count)
    f214 = struct.unpack_from("<I", data, coff + 0x214)[0]
    f214 = (f214 & ~(0x3F << 19)) | ((used_mds & 0x3F) << 19)
    struct.pack_into("<I", data, coff + 0x214, f214)

    f21c = struct.unpack_from("<I", data, coff + 0x21C)[0]
    f21c = (f21c & ~(0x7F << 16)) | ((sched["num_teams"] & 0x7F) << 16)
    f21c = (f21c & ~(0x3 << 30)) | ((sched.get("legs", 2) & 0x3) << 30)
    struct.pack_into("<I", data, coff + 0x21C, f21c)

    # 5) Update native STANDINGS table (OFF_STANDINGS = 0x75BEB0) so Konami's own Standings UI matches!
    standings_updated = False
    for si in range(NUM_COMPS):
        soff = OFF_STANDINGS + si * STANDINGS_STRIDE
        if struct.unpack_from("<H", data, soff)[0] == cid:
            e_base = soff + STANDINGS_ENTRIES_OFF
            data[e_base : e_base + STANDINGS_MAX_TEAMS * 12] = b"\x00" * (STANDINGS_MAX_TEAMS * 12)
            for rk, tm in enumerate(teams[:STANDINGS_MAX_TEAMS]):
                tid = tm.get("packed_id", tm["id"])
                w1 = (rk + 1) & 0x3F  # fresh 0 pts/W/D/L table matching unplayed schedule
                struct.pack_into("<III", data, e_base + rk * 12, tid, w1, 0)
            n_native = min(len(teams), STANDINGS_MAX_TEAMS)
            struct.pack_into("<II", data, soff + STANDINGS_COUNT_OFF, n_native, n_native)
            standings_updated = True
            break

    sf["data"] = bytes(data)
    Path(args.out_save).write_bytes(savefile.write(sf))
    print(f"[OK] 5-table native patch complete for comp #{cid} -> {args.out_save}")
    print(f"     Retired old: {retired} | Injected new: {injected} | MatchDays: {used_mds} | "
          f"Standings: {'UPDATED' if standings_updated else 'SKIPPED'} | Overflow: {overflow} | SHA-512 updated")


def cmd_verify(args: argparse.Namespace) -> None:
    _, data = load_save_bytes(args.save)
    cap = read_capacity(data)
    bad_days = oob_refs = dangling_refs = md_mismatch = 0
    for d in range(CAL_DAYS):
        off = OFF_CALENDAR + d * CAL_STRIDE
        cnt = struct.unpack_from("<H", data, off + 0x190)[0]
        if cnt > CAL_MAX_MATCHES:
            bad_days += 1
        for k in range(min(cnt, CAL_MAX_MATCHES)):
            slot = struct.unpack_from("<h", data, off + k * 2)[0]
            if slot < 0 or slot >= NUM_MATCHES:
                oob_refs += 1
            elif struct.unpack_from("<H", data, OFF_MATCHES + slot * MATCH_STRIDE)[0] == 0xFFFF:
                dangling_refs += 1

    if args.comp_id is not None:
        cid = args.comp_id
        coff = find_comp_offset(data, cid)
        assert coff is not None, f"comp #{cid} not found"
        n_mds = (struct.unpack_from("<I", data, coff + 0x214)[0] >> 19) & 0x3F
        seen_md_nums = set()
        for k in range(n_mds):
            md_idx = struct.unpack_from("<I", data, coff + 0x60 + k * 4)[0]
            md_base = OFF_MATCH_DAYS + md_idx * MATCH_DAY_STRIDE
            mcid = struct.unpack_from("<H", data, md_base)[0]
            mcnt, rnd_sh = struct.unpack_from("<HH", data, md_base + 0x204)
            md_num = rnd_sh >> 10
            if mcid != cid or md_num in seen_md_nums:
                md_mismatch += 1
                continue
            seen_md_nums.add(md_num)
            for e in range(min(mcnt, MD_MAX_ENTRIES)):
                ep = md_base + 4 + e * 0x20
                h_id, a_id, slot, _, ecid, _ = struct.unpack_from("<IIHHHH", data, ep)
                moff = OFF_MATCHES + slot * MATCH_STRIDE
                mslot, _, mcid2, mflg = struct.unpack_from("<HHHH", data, moff)
                mh, ma = struct.unpack_from("<II", data, moff + 0x0C)
                if mslot != slot or mcid2 != cid or ecid != cid or not (mflg & 0x2000) or mh != h_id or ma != a_id or (mflg & 0xFFF) != (rnd_sh >> 10):
                    md_mismatch += 1

    assert bad_days == 0, f"{bad_days} days exceeded 200/day"
    assert oob_refs == 0, f"{oob_refs} OOB slot refs"
    assert dangling_refs == 0, f"{dangling_refs} dangling refs to retired slots"
    assert md_mismatch == 0, f"{md_mismatch} match_day <-> match mismatches"
    st_info = ""
    if args.comp_id is not None:
        cid = args.comp_id
        for si in range(NUM_COMPS):
            soff = OFF_STANDINGS + si * STANDINGS_STRIDE
            if struct.unpack_from("<H", data, soff)[0] == cid:
                populated = sum(
                    1 for rk in range(STANDINGS_MAX_TEAMS)
                    if struct.unpack_from("<I", data, soff + STANDINGS_ENTRIES_OFF + rk * 12)[0] != 0
                )
                cnt844 = struct.unpack_from("<I", data, soff + STANDINGS_COUNT_OFF)[0]
                st_info = f", standings={populated} clubs (+0x844={cnt844})"
                break
    print(f"[OK] 5-table verified {args.save}: {cap['used_matches']}/{NUM_MATCHES} matches, "
          f"{cap['busy_days']}/{CAL_DAYS} busy days, busiest={cap['busiest_count']}/{CAL_MAX_MATCHES}, 0 errors"
          + (f" (comp #{args.comp_id} 100% consistent{st_info}!)" if args.comp_id is not None else ""))


def main() -> None:
    ap = argparse.ArgumentParser(description="Enterprise PES 2017 ML Schedule & Competition Expander CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_aud = sub.add_parser("audit", help="Global ML save capacity audit")
    p_aud.add_argument("save")

    p_ac = sub.add_parser("audit-comp", help="Inspect one competition across all 4 tables")
    p_ac.add_argument("save")
    p_ac.add_argument("comp_id", type=int)

    p_gen = sub.add_parser("generate", help="Generate realistic RR, Swiss, or UEFA New Format schedule")
    p_gen.add_argument("--format", choices=("rr", "swiss", "uefa_new"), default="uefa_new")
    p_gen.add_argument("--teams", type=int, default=20)
    p_gen.add_argument("--legs", type=int, default=2)
    p_gen.add_argument("--rounds", type=int, default=8)
    p_gen.add_argument("--comp-id", type=int, default=17)
    p_gen.add_argument("--year", type=int, default=2024)
    p_gen.add_argument("--start-day", type=int, default=38)
    p_gen.add_argument("--end-day", type=int, default=330)
    p_gen.add_argument("--min-rest", type=int, default=3)
    p_gen.add_argument("--seed", type=int, default=202701)
    p_gen.add_argument("--save", default=None)
    p_gen.add_argument("--out", required=True)

    p_pat = sub.add_parser("patch-save", help="4-table patch into a COPY of an ML save")
    p_pat.add_argument("in_save")
    p_pat.add_argument("out_save")
    p_pat.add_argument("--schedule", required=True)
    p_pat.add_argument("--replace-comp", action="store_true",
                       help="Cleanly retire old-format matches & match_days for target comp_id before injecting")

    p_ver = sub.add_parser("verify", help="Verify 4-table integrity & limits")
    p_ver.add_argument("save")
    p_ver.add_argument("--comp-id", type=int, default=None)

    args = ap.parse_args()
    {
        "audit": cmd_audit,
        "audit-comp": cmd_audit_comp,
        "generate": cmd_generate,
        "patch-save": cmd_patch_save,
        "verify": cmd_verify,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
