"""Task 49: potentials from real-world open data, on the output of task48.py. PES 2017 stores no
potential or growth field (checked again: lib.py's record layout, the exe notes, 4ccEditor's
player_entry all have none), so - as task43 did with EA potentials - potential is encoded as a bounded
bonus on the overall target via rate.retarget. Two differences from task43: the bonus is computed from
real data only, and task43's SoFIFA-table bonus is first stripped (recomputed from its POT/POT_ID
tables; only players its matching rated can have received it) so the two never stack.

The real-data bonus, for players with 450+ Wyscout minutes in 2026-27 and age at most peak-2, where
peak ages by position follow the published curves (Macro-Football's top-5-league GAM: overall peak
27.4, wingers 26.1, centre-backs 27.5, strikers 28.5; the Swedish hierarchical study: forwards 25.1,
midfielders 25.4, defenders 25.6, goalkeepers 26.6 - rounded here to GK 28, CB 27, FB 26, DMF/CMF 27,
wide/AMF/SS 26, CF 28):
  - trajectory: the player's per-90 output index (xG+xA for attackers/midfielders, successful
    defensive actions for DMF/defenders, prevented goals for goalkeepers) in 2026-27 minus 2025-26
    (both seasons 450+ minutes), ranked within his group: top 5% +2, top 15% +1;
  - age peers: his 2026-27 index percentile among players of his group within his age band
    (≤21 / 22-23 / 24+): 97th percentile +2, 90th +1.
Total capped at +4 (task43's bound). No figures, no bonus: youth alone earns nothing.
Usage: python3 task49.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import os, sys, csv, collections, pickle, bisect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, pack17, norm
import rate, fldb, wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; d = bytearray(pes.d)
WORK = os.environ.get('PES_WORK', '/home/user/pes-work/')
def num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0

PEAK = {'GK': 28, 'CB': 27, 'LB': 26, 'RB': 26, 'DMF': 27, 'CMF': 27, 'LMF': 26, 'RMF': 26, 'AMF': 26,
        'LWF': 26, 'RWF': 26, 'SS': 26, 'CF': 28}
def grp3(p):
    if p == 'GK': return 'GK'
    if p in ('CB', 'LB', 'RB', 'DMF'): return 'DEF'
    if p == 'CF': return 'CF'
    return 'AM'

# ------------------------------------------------------------------ players, clubs, positions, tiers
def names(i): return [P[i]['name']] + ([P[i]['name'].split()[0], P[i]['name'].split()[-1]] if ' ' in P[i]['name'] else [])
clubs = [t for t in pes.teams if pes.isclub(t)]
clubof = {}; clubname = {}
for t in clubs:
    clubname[t] = pes.teams[t]['name']
    for pid, _ in pes.squad(t): clubof[pid] = t
innational = {pid for t in pes.teams if not pes.isclub(t) for pid, _ in pes.squad(t)}
def fake(i): return not P[i]['name'] or P[i]['name'] == P[i]['name'].lower()
fielded = {}
for t in clubs:
    g = pes.plans[t]; r = pes.rosters[t]; pos = g['presets'][0]['forms'][0]['pos']
    for k in range(11):
        if r[g['xi'][k]][0] and pos[k] < len(POS): fielded[r[g['xi'][k]][0]] = POS[pos[k]]
def plays(i): return fielded.get(i, POS[P[i]['reg_pos']])
def tname(t): return clubname.get(t, '')
scope = [i for i in P if (i in clubof or i not in innational) and not fake(i)]
players = [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i in scope]

W = wyscout.load(seasons=('25-26', '26-27', '2026'))
mw = wyscout.link(W, [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                            club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i, p in P.items() if not fake(i)])
BIG5C = ('Premier League 26-27', 'La Liga 26-27', 'Serie A 26-27', 'Bundesliga 26-27', 'Ligue 1 26-27')
wmap = wyscout.clubs({t: [pid for pid, _ in pes.squad(t)] for t in clubs}, mw)
comp_of = collections.defaultdict(set)
for w in W.values():
    for x in w['rows']: comp_of[x['team']].add(x['comp'])
TOP5CLUBS = {t for t, wn in wmap.items() if comp_of.get(wn, set()) & set(BIG5C)}
def tierof(i):
    t = clubof.get(i)
    return 'top5' if t in TOP5CLUBS else ('club' if t is not None else 'free agent')

# ------------------------------------------------------------------ task43's bonus, recomputed for the strip
_t43 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'task43.py'), encoding='utf-8').read()
_ns = {'norm': norm}
exec(compile(_t43[_t43.index('POT_ID = {'):_t43.index('POTN = ')], 'task43 POT tables', 'exec'), _ns)
POT_ID, POT = _ns['POT_ID'], _ns['POT']
POTN = {norm(k): v for k, v in POT.items()}
ea27 = {}
for r in csv.DictReader(open(os.path.join(WORK, 'src/mouhbnms_football-player-scouting/Data/players.csv'), encoding='utf-8-sig')):
    if r.get('gender') in (None, "Men's Football", 'male', 'Male'): ea27[r['player_id']] = r
id2norm = {}
for pid_, (ovr_, pot_) in POT_ID.items():
    r = ea27.get(str(pid_)) or ea27.get(pid_)
    if r: id2norm[norm(r.get('common_name') or ((r.get('first_name') or '') + ' ' + (r.get('last_name') or '')).strip())] = (ovr_, pot_)
FD, FA, FT = fldb.load()
flteam = {}
for tid_, sq in FA.items():
    for pid, _ in sq: flteam.setdefault(pid, []).append(FT.get(tid_, ''))
FLF = [dict(id=pid, name=q['name'], short=q['name'], ovr=rate.overall(fldb.to17(q, fixed=True)), club=(flteam.get(pid) or [''])[0],
            age=q['age'], height=q['height'], pos='', nation=q['nation']) for pid, q in FD.items()]
mFL = rate.match_cards(FLF, players)
EAFL = [dict(id=r['player_id'], name=r.get('common_name') or ((r.get('first_name') or '') + ' ' + (r.get('last_name') or '')).strip(),
             short=(r.get('first_name') or '') + ' ' + (r.get('last_name') or ''), ovr=num(r.get('overall_rating')),
             club=r.get('club') or '', age=2026 - int(float(r['birthdate'][:4])) if r.get('birthdate') else 0,
             height=num(r.get('height_cm')), pos='', nation=r.get('nationality') or '') for r in ea27.values()]
mEA = rate.match_cards(EAFL, players)
def bonus43(i):
    if P[i]['age'] > 23 or (i not in mFL and i not in mEA): return 0
    pot = id2norm.get(norm(P[i]['name'])) or POTN.get(norm(P[i]['name']))
    if pot and pot[1] > pot[0]: return min(4, (pot[1] - pot[0]) // 3)
    return 0

# ------------------------------------------------------------------ two-season Wyscout indices, slopes, age-peer percentiles
def season_idx(i):
    w = mw.get(i)
    if not w: return {}
    out = {}
    for sname, keys in (('prev', ('25-26',)), ('curr', ('26-27', '2026'))):
        rows_ = [x for x in w['rows'] if x['comp'].split(' Fall')[0].split()[-1] in keys]
        mins = sum(x['min'] for x in rows_)
        if mins <= 0: continue
        per = lambda c: sum(num(x['r'].get(c)) * x['min'] for x in rows_) / mins
        out[sname] = dict(min=mins, xga=per('xG per 90') + per('xA per 90'),
                          def90=per('Successful defensive actions per 90'),
                          pg=sum(num(x['r'].get('Prevented goals')) for x in rows_) * 90 / mins)
    return out
S = {i: season_idx(i) for i in scope}
def metric(i, sn):
    s = S[i].get(sn)
    if not s: return None
    g = grp3(plays(i))
    return s['pg'] if g == 'GK' else (s['def90'] if g == 'DEF' else s['xga'])
both = [i for i in scope if S[i].get('curr', {}).get('min', 0) >= 450 and S[i].get('prev', {}).get('min', 0) >= 450]
bothset = set(both)
slopes = collections.defaultdict(list)
for i in both: slopes[grp3(plays(i))].append(metric(i, 'curr') - metric(i, 'prev'))
for g in slopes: slopes[g].sort()
def band(a): return '<=21' if a <= 21 else ('22-23' if a <= 23 else '24+')
peertab = collections.defaultdict(list)
for i in scope:
    if S[i].get('curr', {}).get('min', 0) >= 450: peertab[(grp3(plays(i)), band(P[i]['age']))].append(metric(i, 'curr'))
for k in peertab: peertab[k].sort()
def real_bonus(i):
    pos = plays(i)
    if S[i].get('curr', {}).get('min', 0) < 450 or P[i]['age'] > PEAK[pos] - 2: return 0, []
    b = 0; why = []
    if i in bothset:
        sl = slopes[grp3(pos)]; x = metric(i, 'curr') - metric(i, 'prev')
        if bisect.bisect_right(sl, x) / len(sl) >= 0.95: b += 2; why.append('trajectory top5%')
        elif bisect.bisect_right(sl, x) / len(sl) >= 0.85: b += 1; why.append('trajectory top15%')
    t = peertab.get((grp3(pos), band(P[i]['age'])), [])
    if t:
        pc = bisect.bisect_right(t, metric(i, 'curr')) / len(t)
        if pc >= 0.97: b += 2; why.append('age-peer %.0fth pct' % (100 * pc))
        elif pc >= 0.90: b += 1; why.append('age-peer %.0fth pct' % (100 * pc))
    return min(4, b), why

# ------------------------------------------------------------------ strip task43's bonus, apply the real one
log = collections.Counter(); changed = {}; rep = []; failures = []
for i in scope:
    p = P[i]; old = dict(p); b43 = bonus43(i); bnew, why = real_bonus(i)
    tg = rate.overall(p) - b43 + bnew
    if tg == rate.overall(p): continue
    q = dict(p)
    if not rate.retarget(q, tg):
        failures.append(P[i]['name']); log['retarget failed (left unchanged)'] += 1; continue
    assert rate.overall(q) == tg, (P[i]['name'], rate.overall(q), tg)
    for k in q:
        if k != 'raw' and q[k] != old[k]: p[k] = q[k]
    o = pes.P0 + p['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(p); changed[i] = old
    if b43: log['stripped task43 bonus %d' % b43] += 1
    if bnew: log['real-data bonus +%d' % bnew] += 1
    rep.append((tierof(i), tname(clubof.get(i)), P[i]['name'], P[i]['age'], plays(i), 'overall %d %+d -> %d' % (rate.overall(old), bnew - b43, tg), '; '.join(why) + (' [task43 -%d]' % b43 if b43 else '')))
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); N = new.players
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or player ids changed'
lo = pes.P0 + pes.np * pes.PSZ
assert new.d[:pes.P0] == pes.d[:pes.P0] and new.d[lo:] == pes.d[lo:], 'something outside the player records changed'
NONABILITY = {'play_style', 'reg_pos', 'age', 'height', 'weight', 'nation', 'name', 'shirt', 'id', 'i', 'raw', 'u4', 'gc1', 'gc2', 'app_id', 'form', 'weak_use', 'weak_acc', 'injury', 'foot'} | {'sk%d' % k for k in range(28)} | {'com%d' % k for k in range(7)} | {'pp_%s' % n for n in POS}
for i, p in N.items():
    if i in changed:
        diff = {k for k in p if k != 'raw' and p[k] != changed[i][k]}
        assert diff and not (diff & NONABILITY), ('non-ability field changed', p['name'], diff & NONABILITY)
    else:
        assert p['raw'] == pes.players[i]['raw'], ('a record outside the rule changed', p['name'])
pickle.dump(dict(rep=rep, log=dict(log)), open(OUT + '.log.pkl', 'wb'))
print('stripped task43 bonuses:', sum(1 for x in rep if 'task43' in x[6]), '| real-data bonuses applied:', sum(1 for x in rep if 'trajectory' in x[6] or 'age-peer' in x[6]), '| players changed:', len(changed), '| retarget failures:', len(failures))
for k, v in sorted(log.items()): print('%-58s %d' % (k, v))
print('bonus recipients by tier:', dict(collections.Counter(x[0] for x in rep)))
rank = {'top5': 0, 'club': 1, 'free agent': 2}
for x in sorted(rep, key=lambda x: rank[x[0]])[:50]: print('  ', x)
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
