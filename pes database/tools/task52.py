"""Task 52: the under-21 players re-rated from their real market standing (January 2027), not from a game's cards.

Sources (fetched 2 January 2027, both public and real-world):
  - Transfermarkt / Transfer Tracker's U21 table of 26 November 2026: market value, age, club, and for the top
    three the season's league minutes, goals and assists.
  - the Golden Boy 2026 final list (Tuttosport, 5 October 2026) and the award (Pau Cubarsí, 9 November 2026),
    used to check that nobody who matters is missing from the shortlist and to name the ranking in the report.

Rule. Market value is the market's own judgement of a young player - but it is a transfer price, not ability: it
pays for what the player is today *and* for the resale ceiling of what he may become, which PES 2017 cannot store
(it has no potential field). Read as ability it over-rates every teenager, so the ladder is only a ceiling on how
far a raise may go, never the rating itself. The ladder is anchored on the two ends the file agrees with - Lamine
Yamal at EUR 331m is its best young player (94), Xavi Espart at EUR 20m a fringe Barcelona debutant (76):

    ceiling = 76 + 18 * ln(value / 20) / ln(331 / 20)

and it is then clamped twice: an under-21 is never put above 85 (only 237 of the file's 20,157 players, 1.2%, sit
there or higher, and almost all of them are established internationals), and no single pass raises a player by more
than 3. A player already at or above his ceiling is not touched, and nothing is ever lowered - so Cubarsí (86, the
Golden Boy), Diomande (84) and the players tasks 43-49 rated above the ladder (Doué 91, João Neves 88, Güler 87,
Yamal 94) keep their rating. A record whose age is more than a year away from the player's real age is not touched - the
name belongs to somebody else (Endrick: the file's record is a 31-year-old); those are listed in the report.

Abilities are moved with rate.retarget, which shifts the ones that count at the registered position until the
game's overall formula gives the target. Skills are not touched: neither source carries the per-90 figures
task48's skill rules need, and inventing skills from a price tag is not evidence.

Usage: python3 task52.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import sys, math, collections
from lib import P17, pack17, norm, POS
import rate

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players
d = bytearray(pes.d); log = collections.Counter(); rep = collections.Counter()

# name, market value (EUR m, Transfermarkt 26.11.2026), real age then, club then, Golden Boy 2026 rank
U21 = [
    ('Lamine Yamal', 331, 19, 'Barcelona', 2), ('Yan Diomande', 154, 20, 'Real Madrid', 5),
    ('João Neves', 140, 22, 'Paris Saint-Germain', None), ('Pau Cubarsí', 134, 19, 'Barcelona', 1),
    ('Désiré Doué', 120, 21, 'Paris Saint-Germain', None), ('Estêvão', 101, 19, 'Chelsea', 12),
    ('Ayyoub Bouaddi', 93, 19, 'Manchester City', 3), ('Warren Zaïre-Emery', 91, 20, 'Paris Saint-Germain', 4),
    ('Arda Güler', 90, 21, 'Real Madrid', None), ('Rio Ngumoha', 84, 18, 'Liverpool', None),
    ('Franco Mastantuono', 84, 19, 'Real Madrid', 23), ('Eli Junior Kroupi', 78, 20, 'Bournemouth', 14),
    ('Kenan Yıldız', 75, 21, 'Juventus', None), ('Myles Lewis-Skelly', 74, 20, 'Arsenal', 8),
    ('Lennart Karl', 73, 18, 'Bayern Munich', 11), ('Lewis Miley', 70, 20, 'Newcastle United', None),
    ('Ibrahim Mbaye', 70, 18, 'Aston Villa', None), ('Rayan', 70, 20, 'Bournemouth', 9),
    ('Kobbie Mainoo', 70, 21, 'Manchester United', None), ("Nico O'Reilly", 70, 21, 'Manchester City', None),
    ('Luka Vušković', 69, 19, 'Brighton', 6), ('Victor Froholdt', 68, 20, 'Porto', 7),
    ('Endrick', 65, 20, 'Real Madrid', 13), ('Dean Huijsen', 65, 21, 'Real Madrid', None),
    ('Bazoumana Touré', 60, 20, 'Newcastle United', None), ('Archie Gray', 59, 20, 'Tottenham Hotspur', None),
    ('Gianluca Prestianni', 58, 20, 'Benfica', 15), ('Lucas Bergvall', 57, 20, 'Tottenham Hotspur', None),
    ('Geovany Quenda', 56, 19, 'Chelsea', None), ('Harrison Armstrong', 53, 19, 'Everton', None),
    ('Senny Mayulu', 52, 20, 'Paris Saint-Germain', None), ('Saïd El Mala', 50, 20, '1. FC Köln', 17),
    ('Rodrigo Mora', 50, 19, 'Roma', 24), ('C. Kostoulas', 50, 19, 'Brighton', 21),
    ('Keny Arroyo', 49, 20, 'Cruzeiro', None), ('Honest Ahanor', 49, 18, 'Atalanta', None),
    ('Marc Bernal', 48, 19, 'Barcelona', 19), ('Christian Kofane', 44, 20, 'Bayer Leverkusen', None),
    ('Jorrel Hato', 44, 20, 'Chelsea', 10), ('Josh King', 44, 19, 'Fulham', None),
    ('Mateus Mané', 41, 19, 'Wolverhampton', None), ('Davide Bartesaghi', 41, 20, 'AC Milan', None),
    ('Ethan Nwaneri', 40, 19, 'Arsenal', None), ('Kerim Alajbegović', 40, 19, 'Juventus', 20),
    ('Jaydee Canvot', 40, 20, 'Crystal Palace', None), ('Assan Ouédraogo', 38, 20, 'RB Leipzig', None),
    ('K. Karetsas', 38, 19, 'Borussia Dortmund', 16), ('Jon Martín', 35, 20, 'Real Sociedad', 18),
    ('F. Pio Esposito', 70, 21, 'Inter', None), ('Joane Gadou', 30, 19, 'Borussia Dortmund', 22), ('Xavi Espart', 20, 19, 'Barcelona', 25),
]
def ladder(v):                                        # EUR m -> overall, anchored Yamal 331 -> 94, Espart 20 -> 76
    return 76 + 18 * math.log(v / 20.0) / math.log(331 / 20.0)
CAP, STEP = 85, 3                                     # no under-21 above 85 (237 players of 20,157 sit there or higher), +3 at most

by = {norm(p['name']): p for p in P.values() if p['name']}
def off(i): return pes.P0 + P[i]['i'] * pes.PSZ
done, skip = {}, collections.Counter()
for name, v, age, club, gb in U21:
    p = by.get(norm(name))
    if p is None:
        skip['no record of that name in the file'] += 1; rep['missing'] += 1; continue
    if abs(p['age'] - age) > 1:
        skip['age %d, the real player is %d: another person' % (p['age'], age)] += 1; rep['age'] += 1; continue
    cur = rate.overall(p, p['reg_pos']); want = max(40, min(CAP, int(round(ladder(v)))))
    if want < cur + 2:
        skip['already at or above the target (%d vs %.1f, cap %d)' % (cur, ladder(v), CAP)] += 1; rep['ok'] += 1; continue
    new = min(cur + STEP, want)                                             # never more than +3 in one pass
    q = dict(p)
    if not rate.retarget(q, new): skip['retarget failed'] += 1; continue
    done[p['id']] = (cur, rate.overall(q, q['reg_pos']), name, v, gb)
    d[off(p['id']) + 16:off(p['id']) + 51] = pack17(q)
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ report
new = P17(OUT); N = new.players
print('under-21 players checked:', len(U21), '| raised:', len(done), '| left alone:', sum(skip.values()))
for k, v in sorted(skip.items()): print('   left: %-52s %d' % (k, v))
print('-- raises (name, value, Golden Boy 2026 rank, overall before -> after)')
for pid, (a, b, name, v, gb) in sorted(done.items(), key=lambda x: -x[1][3]):
    print('   %-24s %6.0fm  GB %-4s %3d -> %3d  (+%d)' % (name, v, gb if gb else '-', a, b, b - a))
print('mean raise %.2f, largest %d' % (sum(b - a for a, b, *_ in done.values()) / max(1, len(done)), max([b - a for a, b, *_ in done.values()] or [0])))

# ------------------------------------------------------------------ self-check
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or players changed'
lo, hi = pes.P0, pes.P0 + pes.np * pes.PSZ
assert new.d[:lo] == pes.d[:lo] and new.d[hi:] == pes.d[hi:], 'something outside the player records changed'
for i in P:
    a, b = pes.d[off(i):off(i) + pes.PSZ], new.d[off(i):off(i) + pes.PSZ]
    if i not in done: assert a == b, ('an untouched record changed', P[i]['name']); continue
    assert a[:16] == b[:16] and a[51:] == b[51:], ('identity, age or appearance changed', P[i]['name'])
    assert N[i]['reg_pos'] == P[i]['reg_pos'] and all(N[i]['pp_' + n] == P[i]['pp_' + n] for n in POS)
    assert rate.overall(N[i], N[i]['reg_pos']) == done[i][1] and N[i]['age'] == P[i]['age']
    assert all(40 <= N[i][k] <= 99 for k in ('atk', 'ball_ctrl', 'drib', 'lowpass', 'loftpass', 'finish', 'place_kick', 'swerve', 'header',
                                             'def', 'ball_win', 'kick_pwr', 'speed', 'exp_pwr', 'body_ctrl', 'phys', 'jump', 'stamina'))
    for k in P[i]:
        if k in ('raw', 'i', 'id', 'u4', 'name', 'shirt', 'app_id', 'nation', 'height', 'weight', 'gc1', 'gc2', 'base_copy') or k in ('atk', 'ball_ctrl', 'drib', 'lowpass', 'loftpass', 'finish', 'place_kick', 'swerve', 'header', 'def', 'ball_win',
                 'kick_pwr', 'speed', 'exp_pwr', 'body_ctrl', 'phys', 'jump', 'gk', 'catching', 'clearing', 'reflex', 'cover', 'stamina'): continue
        assert N[i][k] == P[i][k], ('something other than an ability changed', P[i]['name'], k)
assert all(new.rosters[t] == pes.rosters[t] for t in pes.teams), 'a squad changed'
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
