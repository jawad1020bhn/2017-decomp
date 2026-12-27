#!/usr/bin/env python3
"""pes17_swiss_tool.py — Real PES 2017 Master League UCL Swiss Format Tool.

Works directly on real PES 2017 Master League save files (via tools/savefile.py):
  inspect     <save>                 Show UCL 32 clubs, top 4 expansion clubs, free match slots
  simulate    <save> --out <dir>     Build & simulate full 36-team Swiss season + Arabic/RTL HTML table
  patch-save  <in_save> <out_save>   Offline binary patch a COPY of a save with 144 Swiss fixtures + valid SHA-512 hashes
  verify      <save>                 Verify all 144 Swiss matches & save container hashes

NOTE: Never modifies an input save in place. Always writes to a new output path.
"""

from __future__ import annotations

import argparse
import csv
import html
import os
import random
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]  # pes database/exe
TOOLS_DIR = REPO_ROOT / "tools"
sys.path.insert(0, str(TOOLS_DIR))
import savefile  # noqa: E402

# Verified ML00000013 data.dat layout (from MASTER_LEAGUE.md & real save inspection)
OFF_TEAMS = 0x50
TEAM_STRIDE = 0x520
NUM_TEAMS = 626

OFF_COMPS = 0x134FD8
COMP_STRIDE = 0x224
NUM_COMPS = 300

OFF_MATCHES = 0x220844
MATCH_STRIDE = 0x24C
NUM_MATCHES = 9000

OFF_DAY_YEAR = 0x75BEA8
OFF_CALENDAR = 0x72C824   # 365 x 0x214 (mode_data + 0xbfd52c, verified 6/6 on ML00000013)
CAL_DAYS = 365
CAL_STRIDE = 0x214
CAL_MAX_MATCHES = 200
_MONTH_START = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def date_to_day(month: int, day: int) -> int:
    day = max(1, min(_MONTH_DAYS[month - 1], day))
    return _MONTH_START[month - 1] + (day - 1)


def cal_remove_slots(buf: bytearray, removed: set[int]) -> int:
    total_rm = 0
    for d in range(CAL_DAYS):
        co = OFF_CALENDAR + d * CAL_STRIDE
        cnt = struct.unpack_from("<H", buf, co + 0x190)[0]
        if cnt > CAL_MAX_MATCHES:
            continue
        slots = list(struct.unpack_from(f"<{cnt}h", buf, co))
        kept = [s for s in slots if s not in removed]
        if len(kept) != len(slots):
            total_rm += len(slots) - len(kept)
            padded = kept + [-1] * (CAL_MAX_MATCHES - len(kept))
            struct.pack_into(f"<{CAL_MAX_MATCHES}h", buf, co, *padded)
            struct.pack_into("<H", buf, co + 0x190, len(kept))
    return total_rm


def cal_add_slot(buf: bytearray, pref_day: int, slot: int) -> bool:
    for off in (0, 1, -1, 2, -2, 3, -3):
        d = pref_day + off
        if not (0 <= d < CAL_DAYS):
            continue
        co = OFF_CALENDAR + d * CAL_STRIDE
        cnt = struct.unpack_from("<H", buf, co + 0x190)[0]
        if cnt > CAL_MAX_MATCHES:
            continue
        slots = list(struct.unpack_from(f"<{cnt}h", buf, co))
        if slot in slots:
            return True
        if cnt < CAL_MAX_MATCHES:
            struct.pack_into("<h", buf, co + cnt * 2, slot)
            struct.pack_into("<H", buf, co + 0x190, cnt + 1)
            return True
    return False


OFF_RANKING = 0x92262C
RANK_STRIDE = 0x10
NUM_RANKS = 499

CID_UCL_GS = 3
CID_UCL_KO = 4
CID_UCL_GROUP_A = 600
CID_UCL_GROUP_H = 607

DEFAULT_MD_DATES = [
    (9, 15), (9, 29), (10, 20), (11, 3),
    (11, 24), (12, 8), (1, 21), (1, 28),
]
PO_LEG1_DATE = (2, 12)
PO_LEG2_DATE = (2, 19)


# ---------------- Real Save Readers ----------------

def read_teams(data: bytes) -> dict[int, str]:
    out: dict[int, str] = {}
    for i in range(NUM_TEAMS):
        o = OFF_TEAMS + i * TEAM_STRIDE
        if o + 0x80 > len(data):
            break
        raw = data[o + 0x4A:o + 0x80].split(b"\x00", 1)[0]
        name = raw.decode("utf-8", errors="replace").strip()
        out[i] = name or f"Club_{i:03d}"
    return out


def find_comp_offset(data: bytes, cid: int) -> int | None:
    for i in range(NUM_COMPS):
        o = OFF_COMPS + i * COMP_STRIDE
        if o + COMP_STRIDE > len(data):
            break
        if struct.unpack_from("<H", data, o)[0] == cid:
            return o
    return None


def read_rankings(data: bytes) -> list[tuple[int, int, int]]:
    """Return list of (rank_pos, packed_id, table_idx) sorted by rank_pos."""
    rows = []
    for i in range(NUM_RANKS):
        o = OFF_RANKING + i * RANK_STRIDE
        if o + RANK_STRIDE > len(data):
            break
        pid, rank, _p1, _p2, _z, _lvl = struct.unpack_from("<IHHHHH", data, o)
        if pid in (0, 0xFFFFFFFF):
            continue
        rows.append((rank, pid, pid & 0x3FFF))
    rows.sort(key=lambda x: x[0])
    return rows


def collect_ucl_36(data: bytes) -> list[dict]:
    team_names = read_teams(data)
    ranks = read_rankings(data)
    rank_by_idx = {idx: rk for rk, _pid, idx in ranks}

    c3 = find_comp_offset(data, CID_UCL_GS)
    if c3 is None:
        raise ValueError("Competition id=3 (UEFA Champions League Group Stage) not found in save")

    f21c = struct.unpack_from("<I", data, c3 + 0x21C)[0]
    nt = (f21c >> 16) & 0x7F
    if nt < 24:
        raise ValueError(f"UCL comp 3 has only {nt} teams (save is likely before group draw)")

    clubs: list[dict] = []
    used: set[int] = set()
    for k in range(min(nt, 32)):
        pid = struct.unpack_from("<I", data, c3 + 0x148 + 4 * k)[0]
        idx = pid & 0x3FFF
        if pid == 0xFFFFFFFF or idx in used:
            continue
        used.add(idx)
        clubs.append({
            "packed_id": pid,
            "table_idx": idx,
            "rank_pos": rank_by_idx.get(idx, 999),
            "name": team_names.get(idx, f"Club_{idx:03d}"),
            "is_expansion": False,
        })

    # Expand 32 -> 36 using top-ranked non-UCL European clubs
    for rk, pid, idx in ranks:
        if len(clubs) >= 36:
            break
        if idx in used:
            continue
        used.add(idx)
        clubs.append({
            "packed_id": pid,
            "table_idx": idx,
            "rank_pos": rk,
            "name": team_names.get(idx, f"Club_{idx:03d}"),
            "is_expansion": True,
        })

    if len(clubs) != 36:
        raise ValueError(f"Expected 36 UCL clubs, got {len(clubs)}")

    clubs.sort(key=lambda c: (c["rank_pos"], c["packed_id"]))
    for i, c in enumerate(clubs):
        c["slot"] = i
        c["pot"] = i // 9
    return clubs


def count_matches(data: bytes) -> tuple[int, int, int]:
    used = 0
    free = 0
    ucl_gs = 0
    for i in range(NUM_MATCHES):
        o = OFF_MATCHES + i * MATCH_STRIDE
        num = struct.unpack_from("<H", data, o)[0]
        if num == 0xFFFF:
            free += 1
        else:
            used += 1
            cid = struct.unpack_from("<H", data, o + 4)[0]
            if CID_UCL_GROUP_A <= cid <= CID_UCL_GROUP_H:
                ucl_gs += 1
    return used, free, ucl_gs


# ---------------- Swiss Draw Engine (exact match to swiss_core.c) ----------------

def generate_swiss_draw(clubs: list[dict], seed: int = 20262027) -> list[dict]:
    """Generate 144 matches across 8 matchdays: 2 opps/pot (1H+1A) = 4H+4A per team."""
    rng = random.Random(seed)
    edges: list[tuple[int, int]] = []

    # 6 cross-pot pairs (108 edges)
    for p in range(4):
        for q in range(p + 1, 4):
            h_map = list(range(9))
            rng.shuffle(h_map)
            while True:
                a_map = list(range(9))
                rng.shuffle(a_map)
                if all(a_map[i] != h_map[i] for i in range(9)):
                    break
            for i in range(9):
                edges.append((p * 9 + i, q * 9 + h_map[i]))
                edges.append((q * 9 + a_map[i], p * 9 + i))

    # 4 within-pot 9-cycles (36 edges)
    for p in range(4):
        cyc = list(range(9))
        rng.shuffle(cyc)
        for i in range(9):
            edges.append((p * 9 + cyc[i], p * 9 + cyc[(i + 1) % 9]))

    assert len(edges) == 144

    # 8-edge-coloring with Kempe chain repair
    for _ in range(40):
        adj = [[-1] * 8 for _ in range(36)]
        round_of = [-1] * 144
        order = list(range(144))
        rng.shuffle(order)
        ok = True
        for e in order:
            u, v = edges[e]
            free = [c for c in range(8) if adj[u][c] == -1 and adj[v][c] == -1]
            if free:
                c = free[0]
                adj[u][c] = adj[v][c] = e
                round_of[e] = c
                continue
            placed = False
            for c1 in range(8):
                if adj[u][c1] != -1:
                    continue
                for c2 in range(8):
                    if c2 == c1 or adj[v][c2] != -1:
                        continue
                    cur, cur_c = v, c1
                    chain, seen, bad = [], set(), False
                    while True:
                        ne = adj[cur][cur_c]
                        if ne == -1:
                            break
                        seen.add(cur)
                        chain.append(ne)
                        nxt = edges[ne][1] if edges[ne][0] == cur else edges[ne][0]
                        if nxt == u or nxt in seen:
                            bad = True
                            break
                        cur = nxt
                        cur_c = c2 if cur_c == c1 else c1
                    if not bad and chain:
                        for ce in chain:
                            cc = round_of[ce]
                            adj[edges[ce][0]][cc] = -1
                            adj[edges[ce][1]][cc] = -1
                        for ce in chain:
                            nc = c2 if round_of[ce] == c1 else c1
                            round_of[ce] = nc
                            adj[edges[ce][0]][nc] = ce
                            adj[edges[ce][1]][nc] = ce
                        adj[u][c1] = adj[v][c1] = e
                        round_of[e] = c1
                        placed = True
                        break
                if placed:
                    break
            if not placed:
                ok = False
                break
        if ok and all(sum(1 for r in round_of if r == md) == 18 for md in range(8)):
            fixtures = []
            for md in range(8):
                for e in range(144):
                    if round_of[e] == md:
                        fixtures.append({
                            "round": md,
                            "home": edges[e][0],
                            "away": edges[e][1],
                            "played": False,
                            "home_goals": 0,
                            "away_goals": 0,
                        })
            verify_fixtures(clubs, fixtures)
            return fixtures
    raise RuntimeError("Failed to color Swiss draw after 40 retries")


def verify_fixtures(clubs: list[dict], fixtures: list[dict]) -> None:
    assert len(fixtures) == 144, f"Expected 144 fixtures, got {len(fixtures)}"
    opps = [[0] * 36 for _ in range(36)]
    pot_h = [[0] * 4 for _ in range(36)]
    pot_a = [[0] * 4 for _ in range(36)]
    th = [0] * 36
    ta = [0] * 36
    md_cnt = [[0] * 8 for _ in range(36)]
    for m in fixtures:
        h, a, r = m["home"], m["away"], m["round"]
        assert h != a
        opps[h][a] += 1
        opps[a][h] += 1
        pot_h[h][clubs[a]["pot"]] += 1
        pot_a[a][clubs[h]["pot"]] += 1
        th[h] += 1
        ta[a] += 1
        md_cnt[h][r] += 1
        md_cnt[a][r] += 1
    for t in range(36):
        assert th[t] == 4 and ta[t] == 4, f"team {t} home/away={th[t]}/{ta[t]}"
        for p in range(4):
            assert pot_h[t][p] == 1 and pot_a[t][p] == 1
        for u in range(t + 1, 36):
            assert opps[t][u] <= 1
        for r in range(8):
            assert md_cnt[t][r] == 1


def compute_standings(clubs: list[dict], fixtures: list[dict]) -> list[dict]:
    rows = [{
        "slot": c["slot"], "name": c["name"], "pot": c["pot"] + 1,
        "rank_pos": c["rank_pos"], "is_expansion": c["is_expansion"],
        "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "gd": 0,
        "away_gf": 0, "away_w": 0, "pts": 0,
    } for c in clubs]
    for m in fixtures:
        if not m["played"]:
            continue
        h, a = rows[m["home"]], rows[m["away"]]
        hg, ag = m["home_goals"], m["away_goals"]
        h["p"] += 1; a["p"] += 1
        h["gf"] += hg; h["ga"] += ag
        a["gf"] += ag; a["ga"] += hg; a["away_gf"] += ag
        if hg > ag:
            h["w"] += 1; h["pts"] += 3; a["l"] += 1
        elif hg < ag:
            a["w"] += 1; a["away_w"] += 1; a["pts"] += 3; h["l"] += 1
        else:
            h["d"] += 1; a["d"] += 1; h["pts"] += 1; a["pts"] += 1
    for r in rows:
        r["gd"] = r["gf"] - r["ga"]
    rows.sort(key=lambda r: (-r["pts"], -r["gd"], -r["gf"], -r["away_gf"], -r["w"], -r["away_w"], r["rank_pos"]))
    for i, r in enumerate(rows):
        r["pos"] = i + 1
        if i < 8:
            r["status"] = "R16"
        elif i < 16:
            r["status"] = "PO-S"
        elif i < 24:
            r["status"] = "PO-U"
        else:
            r["status"] = "OUT"
    return rows


def build_playoffs(standings: list[dict], seed: int) -> list[dict]:
    rng = random.Random(seed)
    hi_pairs = [(8, 9), (10, 11), (12, 13), (14, 15)]
    lo_pairs = [(22, 23), (20, 21), (18, 19), (16, 17)]
    ties = []
    for b in range(4):
        flip = rng.randint(0, 1)
        for k in range(2):
            hi = standings[hi_pairs[b][k]]
            lo = standings[lo_pairs[b][k ^ flip]]
            ties.append({"hi": hi, "lo": lo})
    return ties


def write_html_report(path: Path, season_year: int, standings: list[dict], ties: list[dict], fixtures: list[dict]) -> None:
    rows_html = []
    for r in standings:
        cls = {
            "R16": "r16", "PO-S": "pos", "PO-U": "pou", "OUT": "out"
        }[r["status"]]
        badge = {
            "R16": "تأهل مباشر لدور 16",
            "PO-S": "ملحق (مُصنّف)",
            "PO-U": "ملحق (غير مُصنّف)",
            "OUT": "إقصاء",
        }[r["status"]]
        star = ' <span class="exp">*</span>' if r["is_expansion"] else ""
        rows_html.append(
            f'<tr class="{cls}">'
            f'<td>{r["pos"]}</td>'
            f'<td class="club">{html.escape(r["name"])}{star}</td>'
            f'<td>P{r["pot"]}</td>'
            f'<td>{r["p"]}</td><td>{r["w"]}</td><td>{r["d"]}</td><td>{r["l"]}</td>'
            f'<td>{r["gf"]}:{r["ga"]}</td>'
            f'<td>{r["gd"]:+d}</td>'
            f'<td class="pts">{r["pts"]}</td>'
            f'<td><span class="badge {cls}">{badge}</span></td>'
            f'</tr>'
        )
    po_html = []
    for idx, t in enumerate(ties, 1):
        res = ""
        if "winner" in t:
            res = f' &mdash; <b>{t["l1"]} | {t["l2"]}</b> &rarr; الفائز: <b>{html.escape(t["winner"])}</b>'
        po_html.append(
            f'<li>المباراة {idx}: ({t["hi"]["pos"]}) <b>{html.escape(t["hi"]["name"])}</b> '
            f'ضد ({t["lo"]["pos"]}) <b>{html.escape(t["lo"]["name"])}</b>{res}</li>'
        )

    doc = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<title>دوري أبطال أوروبا (النظام السويسري) — {season_year}/{season_year+1}</title>
<style>
  body {{ font-family: system-ui, 'Segoe UI', Tahoma, sans-serif; background: #0a1026; color: #eef2ff; margin: 0; padding: 24px; }}
  .wrap {{ max-width: 980px; margin: 0 auto; }}
  h1 {{ margin: 0 0 6px; color: #60a5fa; font-size: 24px; }}
  .sub {{ color: #94a3b8; margin-bottom: 18px; font-size: 14px; }}
  table {{ width: 100%; border-collapse: collapse; background: #111936; border-radius: 10px; overflow: hidden; }}
  th, td {{ padding: 8px 10px; text-align: center; border-bottom: 1px solid #1e2a52; font-size: 14px; }}
  th {{ background: #17234a; color: #93c5fd; }}
  td.club {{ text-align: right; font-weight: 600; }}
  td.pts {{ font-weight: 800; color: #facc15; }}
  tr.r16 {{ border-right: 4px solid #22c55e; }}
  tr.pos {{ border-right: 4px solid #38bdf8; }}
  tr.pou {{ border-right: 4px solid #f59e0b; }}
  tr.out {{ border-right: 4px solid #ef4444; opacity: 0.85; }}
  .badge {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; }}
  .badge.r16 {{ background: #14532d; color: #86efac; }}
  .badge.pos {{ background: #0c4a6e; color: #7dd3fc; }}
  .badge.pou {{ background: #78350f; color: #fde68a; }}
  .badge.out {{ background: #7f1d1d; color: #fca5a5; }}
  .exp {{ color: #facc15; font-size: 12px; }}
  .card {{ background: #111936; border-radius: 10px; padding: 16px; margin-top: 20px; border: 1px solid #1e2a52; }}
  h2 {{ margin-top: 0; font-size: 18px; color: #93c5fd; }}
  li {{ margin: 6px 0; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>دوري أبطال أوروبا — النظام السويسري الحديث ({season_year}/{season_year+1})</h1>
  <div class="sub">36 فريقاً &bull; 8 جولات ({len(fixtures)} مباراة) &bull; * = نادٍ مُضاف من أعلى الأندية تصنيفاً في الماستر ليج لتوسيع البطولة من 32 إلى 36</div>
  <table>
    <thead>
      <tr>
        <th>#</th><th>الفريق</th><th>الوعاء</th><th>لعب</th><th>ف</th><th>ت</th><th>خ</th>
        <th>الأهداف</th><th>الفارق</th><th>نقاط</th><th>الحالة</th>
      </tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
    </tbody>
  </table>
  <div class="card">
    <h2>مباريات الملحق الإقصائي (المراكز 9 إلى 24 — ذهاب وإياب)</h2>
    <ol>{"".join(po_html)}</ol>
  </div>
</div>
</body>
</html>
"""
    path.write_text(doc, encoding="utf-8")


# ---------------- Save Patching ----------------

def write_match_bytes(buf: bytearray, slot: int, comp_id: int, rnd: int, yr: int, mo: int, dy: int, home_id: int, away_id: int) -> None:
    o = OFF_MATCHES + slot * MATCH_STRIDE
    struct.pack_into("<HH", buf, o + 0x00, slot, 0)
    struct.pack_into("<HH", buf, o + 0x04, comp_id, 0x2000 | (rnd & 0x0FFF))
    struct.pack_into("<HBB", buf, o + 0x08, yr, mo, dy)
    struct.pack_into("<II", buf, o + 0x0C, home_id, away_id)
    buf[o + 0x14:o + 0x1A] = b"\x00" * 6
    struct.pack_into("<HHH", buf, o + 0x1A, 0, 0xFFFF, 0)


def free_match_bytes(buf: bytearray, slot: int) -> None:
    o = OFF_MATCHES + slot * MATCH_STRIDE
    struct.pack_into("<H", buf, o + 0x00, 0xFFFF)
    struct.pack_into("<H", buf, o + 0x04, 0xFFFF)


# ---------------- CLI Commands ----------------

def cmd_inspect(args: argparse.Namespace) -> None:
    s = savefile.read(args.save)
    data = s["data"]
    day, year = struct.unpack_from("<HH", data, OFF_DAY_YEAR)
    used, free, ucl_gs = count_matches(data)
    print(f"Save: {args.save}")
    print(f"Date: year={year}, day_of_year={day}")
    print(f"Matches: {used}/{NUM_MATCHES} used, {free} free, {ucl_gs} stock UCL GS matches (600..607)")
    try:
        clubs = collect_ucl_36(data)
    except ValueError as e:
        print(f"UCL 36 expansion: {e}")
        return
    exp = [c for c in clubs if c["is_expansion"]]
    print(f"\nExpanded 32 -> 36 clubs added from ML club ranking:")
    for c in exp:
        print(f"  + rank={c['rank_pos']:3d} idx={c['table_idx']:3d} pid={c['packed_id']:#010x} name={c['name']!r}")
    for p in range(4):
        names = [c["name"] for c in clubs if c["pot"] == p]
        print(f"Pot {p+1}: {', '.join(names)}")


def cmd_simulate(args: argparse.Namespace) -> None:
    s = savefile.read(args.save)
    data = s["data"]
    _day, year = struct.unpack_from("<HH", data, OFF_DAY_YEAR)
    clubs = collect_ucl_36(data)
    fixtures = generate_swiss_draw(clubs, seed=args.seed)

    rng = random.Random(args.seed + 101)
    for m in fixtures:
        sh = 36 - clubs[m["home"]]["slot"]
        sa = 36 - clubs[m["away"]]["slot"]
        m["home_goals"] = max(0, min(6, int(rng.gauss(1.55 + (sh - sa) * 0.025, 1.1))))
        m["away_goals"] = max(0, min(6, int(rng.gauss(1.15 + (sa - sh) * 0.025, 1.0))))
        m["played"] = True

    standings = compute_standings(clubs, fixtures)
    ties = build_playoffs(standings, args.seed + 202)
    for t in ties:
        l1h, l1a = rng.randint(0, 3), rng.randint(0, 3)
        l2h, l2a = rng.randint(0, 3), rng.randint(0, 3)
        agg_hi = l1a + l2h
        agg_lo = l1h + l2a
        t["l1"] = f"{l1h}-{l1a}"
        t["l2"] = f"{l2h}-{l2a}"
        t["winner"] = t["hi"]["name"] if agg_hi >= agg_lo else t["lo"]["name"]

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "swiss_standings.html"
    csv_path = out_dir / "swiss_fixtures.csv"
    st_csv = out_dir / "swiss_standings.csv"

    write_html_report(html_path, year, standings, ties, fixtures)
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["matchday", "month", "day", "home", "home_goals", "away_goals", "away"])
        for m in fixtures:
            mo, dy = DEFAULT_MD_DATES[m["round"]]
            w.writerow([m["round"] + 1, mo, dy, clubs[m["home"]]["name"], m["home_goals"], m["away_goals"], clubs[m["away"]]["name"]])
    with st_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["pos", "club", "pot", "expansion", "p", "w", "d", "l", "gf", "ga", "gd", "pts", "status"])
        for r in standings:
            w.writerow([r["pos"], r["name"], r["pot"], int(r["is_expansion"]), r["p"], r["w"], r["d"], r["l"], r["gf"], r["ga"], r["gd"], r["pts"], r["status"]])

    print(f"[PASS] Simulated 36-club Swiss season {year}/{year+1} from {args.save}")
    print(f"       Wrote: {html_path}")
    print(f"       Wrote: {csv_path}")
    print(f"       Wrote: {st_csv}")


def cmd_patch_save(args: argparse.Namespace) -> None:
    if os.path.abspath(args.in_save) == os.path.abspath(args.out_save):
        raise SystemExit("Refusing to overwrite input save in place; pick a different out_save")

    s = savefile.read(args.in_save)
    buf = bytearray(s["data"])
    _day, year = struct.unpack_from("<HH", buf, OFF_DAY_YEAR)
    used, free, ucl_gs = count_matches(buf)
    if free + ucl_gs < 144:
        raise RuntimeError(f"Not enough match slots: free={free}, ucl_gs={ucl_gs}")

    clubs = collect_ucl_36(buf)
    fixtures = generate_swiss_draw(clubs, seed=args.seed)

    # Free stock UCL GS (600..607) matches AND strip them from the 365-day calendar
    freed_slots: list[int] = []
    for i in range(NUM_MATCHES):
        o = OFF_MATCHES + i * MATCH_STRIDE
        num = struct.unpack_from("<H", buf, o)[0]
        cid = struct.unpack_from("<H", buf, o + 4)[0]
        if num != 0xFFFF and CID_UCL_GROUP_A <= cid <= CID_UCL_GROUP_H:
            free_match_bytes(buf, i)
            freed_slots.append(i)
    cal_rm = cal_remove_slots(buf, set(freed_slots))

    # Write 144 Swiss League Phase matches under cid=600 (reuse freed slots first)
    # AND link every single slot into the 365-day calendar!
    extra_free = [
        i for i in range(NUM_MATCHES)
        if i not in freed_slots and struct.unpack_from("<H", buf, OFF_MATCHES + i * MATCH_STRIDE)[0] == 0xFFFF
    ]
    alloc_pool = freed_slots + extra_free
    assert len(alloc_pool) >= 144
    cal_add = 0
    for idx, m in enumerate(fixtures):
        mo, dy = DEFAULT_MD_DATES[m["round"]]
        yr = year if mo >= 7 else year + 1
        slot = alloc_pool[idx]
        write_match_bytes(
            buf, slot, CID_UCL_GROUP_A, m["round"], yr, mo, dy,
            clubs[m["home"]]["packed_id"], clubs[m["away"]]["packed_id"],
        )
        if cal_add_slot(buf, date_to_day(mo, dy), slot):
            cal_add += 1

    # Repack with recomputed 5 SHA-512 container hashes using savefile.py
    patched_bytes = savefile.write(dict(s, data=bytes(buf)))
    Path(args.out_save).write_bytes(patched_bytes)
    print(
        f"[PASS] Patched copy written: {args.out_save} "
        f"(freed {len(freed_slots)} stock UCL, cal_rm={cal_rm}, wrote 144 Swiss, cal_add={cal_add}/144)"
    )


def cmd_verify(args: argparse.Namespace) -> None:
    s = savefile.read(args.save)
    # Also run savefile's own container integrity check (ML file type)
    checks = savefile.check(s, file_type="ML")
    fails = [t for v, t in checks if v == "FAIL"]
    notes = [t for v, t in checks if v == "note"]
    if fails:
        raise RuntimeError(f"Save container check FAILED: {fails}")
    if notes:
        print(f"Container notes: {notes}")
    data = s["data"]
    swiss_matches = []
    swiss_slots: set[int] = set()
    by_md: dict[int, int] = {}
    teams_seen: set[int] = set()
    for i in range(NUM_MATCHES):
        o = OFF_MATCHES + i * MATCH_STRIDE
        num = struct.unpack_from("<H", data, o)[0]
        if num == 0xFFFF:
            continue
        cid = struct.unpack_from("<H", data, o + 4)[0]
        if cid == CID_UCL_GROUP_A:
            fl = struct.unpack_from("<H", data, o + 6)[0]
            rnd = fl & 0x0FFF
            h = struct.unpack_from("<I", data, o + 0x0C)[0]
            a = struct.unpack_from("<I", data, o + 0x10)[0]
            swiss_matches.append((rnd, h, a))
            swiss_slots.add(i)
            by_md[rnd] = by_md.get(rnd, 0) + 1
            teams_seen.add(h); teams_seen.add(a)
    cal_linked: set[int] = set()
    cal_days_used: dict[int, int] = {}
    for d in range(CAL_DAYS):
        co = OFF_CALENDAR + d * CAL_STRIDE
        cnt = struct.unpack_from("<H", data, co + 0x190)[0]
        if cnt > CAL_MAX_MATCHES:
            continue
        for s_id in struct.unpack_from(f"<{cnt}h", data, co):
            if s_id in swiss_slots:
                cal_linked.add(s_id)
                cal_days_used[d] = cal_days_used.get(d, 0) + 1
    print(
        f"Verified {args.save}: {len(swiss_matches)} cid=600 matches, {len(teams_seen)} unique teams, "
        f"rounds={dict(sorted(by_md.items()))}, cal_linked={len(cal_linked)}/144, "
        f"cal_days={dict(sorted(cal_days_used.items()))}"
    )
    assert len(swiss_matches) == 144, f"Expected 144 Swiss matches, got {len(swiss_matches)}"
    assert len(teams_seen) == 36, f"Expected 36 teams, got {len(teams_seen)}"
    assert all(by_md.get(r, 0) == 18 for r in range(8)), "Each MD 1..8 must have 18 matches"
    assert len(cal_linked) == 144, f"Expected 144 Swiss matches linked in calendar, got {len(cal_linked)}"
    print("[PASS] Save container hashes, 144 Swiss matches, AND 144/144 calendar links verified!")


def main() -> None:
    ap = argparse.ArgumentParser(description="PES 2017 UCL Swiss Format Tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("inspect")
    p1.add_argument("save")
    p1.set_defaults(func=cmd_inspect)

    p2 = sub.add_parser("simulate")
    p2.add_argument("save")
    p2.add_argument("--out", default="/tmp/pes17_swiss_out")
    p2.add_argument("--seed", type=int, default=20262027)
    p2.set_defaults(func=cmd_simulate)

    p3 = sub.add_parser("patch-save")
    p3.add_argument("in_save")
    p3.add_argument("out_save")
    p3.add_argument("--seed", type=int, default=20262027)
    p3.set_defaults(func=cmd_patch_save)

    p4 = sub.add_parser("verify")
    p4.add_argument("save")
    p4.set_defaults(func=cmd_verify)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
