"""Task 48: playing styles and skills from real-world open data only, on the output of task47.py.
No EA or FL database is read here. Sources (cloned under $PES_WORK/src): Wyscout 2026-27 aggregates
(wyscout.py), FBref 2026-27 via optiscout's players_data_light (the defensive-actions scale and the
Super-sub rule), the same scaling task33 fitted and published (tools/README.md). Everything is derived
from per-90 figures over 450+ minutes, within the player's position group (`plays`: starter slot else
registered), top-5 league clubs first in the report.

Playing styles: task23's `style()` rules unchanged, but the substats they read (short/long passing,
interceptions, aggression, vision, crossing, tackling) are now percentile ranks of the player's real
Wyscout per-90 figures among his position group, mapped to a 50-95 scale so the rule thresholds act as
percentile cuts - instead of the file's own abilities (themselves EA/FL ratings) that tasks 44/45 fell
back on. Match figures (goals, shot assists, xG, shots, crosses, defensive actions) are task44's,
scaled as task33 did. A style is changed only when the real figures produce one; centre-backs and
goalkeepers the rules cannot judge keep task45's defaults.

Skills (additive, at most 10; the skill must not already be there), thresholds calibrated on the
2026-27 Wyscout distributions by position group (audit figures in the run's log):
  Cut Behind & Turn  successful dribbles/90 at/above the 90th percentile of his group
  Scissors Feint    successful dribbles/90 at/above the 95th percentile
  Marseille Turn    DMF/CMF/AMF/SS with successful dribbles/90 at/above the 95th percentile
  Scotch Move       dribble attempts/90 at/above the 95th percentile at 50%+ success
  Flip Flap         successful dribbles/90 at/above the 97th percentile
  Weighted Pass     0.5+ accurate through balls/90, or 0.35+ accurate smart passes/90
  Pinpoint Crossing accurate crosses/90 at/above the 75th percentile (full-backs and wide players,
                     1.5+ crosses/90)
  Low Lofted Pass   accurate long passes/90 at/above the 85th percentile (CB/FB/DMF/CMF)
  One-touch Pass    accurate short/medium passes/90 at/above the 85th percentile at 82%+ accuracy
                     (DMF/CMF/AMF) - a proxy: open data has no first-time-pass count
  Malicia           2.5+ fouls suffered/90
  Man Marking       defensive duels/90 at/above the 75th percentile at 62%+ won (CB/FB/DMF)
  Acrobatic Clear   shots blocked/90 at/above the 90th percentile (CB/FB)
  Heading           3+ headed goals (task47), or aerial duels/90 at/above the 90th percentile at
                     55%+ won (CB/CF)
  Fighting Spirit   duels/90 at/above the 95th percentile of his group
  Long Range Drive  0.5+ direct free kicks/90, or 2.2+ shots/90 from DMF/CMF/AMF
  Low Punt Traj.    goalkeepers whose long passes are 50%+ of all their passes
  Super-sub         FBref: 60%+ of appearances from the bench over 900+ minutes with 0.45+ G+A/90
Not updatable from open aggregate data (no stat exists for the move itself): Knuckle Shot, Acrobatic
Finishing, First-time Shot, Outside Curler, Rabona, Sombrero, Heel Trick, Long Throw, GK Long Throw.
Those already in the file (from earlier tasks) stay; nothing is removed anywhere.
Usage: python3 task48.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import os, sys, csv, collections, pickle, bisect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, pack17
import rate, wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; d = bytearray(pes.d)
WORK = os.environ.get('PES_WORK', '/home/user/pes-work/')
def num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0

STYLES = ['None', 'Goal Poacher', 'Dummy Runner', 'Fox in the Box', 'Prolific Winger', 'Classic No. 10', 'Hole Player', 'Box-to-Box', 'Anchor Man',
          'The Destroyer', 'Extra Frontman', 'Offensive Full-back', 'Defensive Full-back', 'Target Man', 'Creative Playmaker', 'Build Up',
          'Offensive Goalkeeper', 'Defensive Goalkeeper']
WORKS = {1: 'CF SS', 2: 'CF SS AMF', 3: 'CF', 13: 'CF', 14: 'LWF RWF SS', 4: 'LWF RWF', 5: 'AMF CMF', 6: 'AMF LMF RMF CMF', 7: 'AMF LMF RMF CMF',
         9: 'DMF CMF', 8: 'DMF', 15: 'DMF LB RB CB', 10: 'CB', 11: 'LB RB', 12: 'LB RB', 16: 'GK', 17: 'GK'}
WORKS = {k: v.split() for k, v in WORKS.items()}
def works(st, pos): return st in WORKS and pos in WORKS[st]
SK = ['Scissors Feint', 'Flip Flap', 'Marseille Turn', 'Sombrero', 'Cut Behind & Turn', 'Scotch Move', 'Heading', 'Long Range Drive', 'Knuckle Shot',
      'Acrobatic Finishing', 'Heel Trick', 'First-time Shot', 'One-touch Pass', 'Weighted Pass', 'Pinpoint Crossing', 'Outside Curler', 'Rabona',
      'Low Lofted Pass', 'Low Punt Trajectory', 'Long Throw', 'GK Long Throw', 'Malicia', 'Man Marking', 'Track Back', 'Acrobatic Clear', 'Captaincy',
      'Super-sub', 'Fighting Spirit']
ATTACK = ('CF', 'SS', 'LWF', 'RWF', 'AMF'); WIDE = ('LWF', 'RWF', 'LMF', 'RMF', 'LB', 'RB')
PASSING = {'Long Ball Pass', 'Pinged Pass', 'Incisive Pass', 'Tiki Taka'}            # EA names; the set is empty here (no EA data), kept for style()

_src23 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'task23_research.py'), encoding='utf-8').read()
def _part(a, b): return _src23[_src23.index(a):_src23.index(b)]
exec(compile(_part('def ge(f, k, x)', 'def extras('), 'task23_research.py style()', 'exec'))           # ge + style, unchanged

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

W = wyscout.load()
mw = wyscout.link(W, [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                            club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i, p in P.items() if not fake(i)])
BIG5C = ('Premier League 26-27', 'La Liga 26-27', 'Serie A 26-27', 'Bundesliga 26-27', 'Ligue 1 26-27')
wmap = wyscout.clubs({t: [pid for pid, _ in pes.squad(t)] for t in clubs}, mw)
comp_of = collections.defaultdict(set)
for w in W.values():
    for x in w['rows']: comp_of[x['team']].add(x['comp'])
TOP5CLUBS = {t for t, wn in wmap.items() if comp_of.get(wn, set()) & set(BIG5C)}
assert 80 <= len(TOP5CLUBS) <= 110, len(TOP5CLUBS)
def tierof(i):
    t = clubof.get(i)
    return 'top5' if t in TOP5CLUBS else ('club' if t is not None else 'free agent')

# ------------------------------------------------------------------ Wyscout per-90 aggregates and FBref/Understat scaling (task33's)
def rows(f): return list(csv.DictReader(open(os.path.join(WORK, 'src', f), encoding='utf-8-sig')))
MID = ('DMF', 'LDMF', 'RDMF', 'LCMF', 'RCMF', 'LCMF3', 'RCMF3', 'AMF', 'LAMF', 'RAMF')
BIG5 = ('Premier League 26-27', 'La Liga 26-27', 'Serie A 26-27', 'Bundesliga 26-27', 'Ligue 1 26-27')
fb = sorted(90 * (num(r['TklW']) + num(r['Int'])) / num(r['Min']) for r in rows('optiscout-football-dss/data/players_data_light-2026_2027.csv') if num(r['Min']) >= 450 and 'MF' in r['Pos'])
wy = sorted(num(x['r']['Successful defensive actions per 90']) for w in W.values() for x in w['rows']
            if x['comp'] in BIG5 and x['min'] >= 450 and x['r']['Position'].split(',')[0].strip() in MID)
assert len(fb) > 300 and len(wy) > 300, (len(fb), len(wy))
def same_share(x): return wy[min(len(wy) - 1, round(sum(v < x for v in fb) / len(fb) * len(wy)))]
T22, T27 = same_share(2.2), same_share(2.7); assert T22 < T27
def fbref(v): return 2.2 + (v - T22) * 0.5 / (T27 - T22)
def npxg(xg, pens, m): return max(0.0, xg - 0.76 * pens) * 90 / m
SCALE = dict(kp90=1.33, xa90=1.30, xg90=1.15, sh90=1.13, g90=1.07, crs90=1.19)            # task33's factors (README)
SCALE_COLS = dict(kp90='Shot assists per 90', xa90='xA per 90', xg90='xG per 90', sh90='Shots per 90', g90='Non-penalty goals per 90', crs90='Crosses per 90')

RAW = {}
def aggregate(i):
    w = mw.get(i)
    if not w: return None
    mins = sum(x['min'] for x in w['rows'])
    if mins < 450: return None
    per = lambda c: sum(num(x['r'].get(c)) * x['min'] for x in w['rows']) / mins
    a = dict(min=mins)
    for k in SCALE: a[k] = per(SCALE_COLS[k]) * SCALE[k]
    a['xg90'] = npxg(per('xG per 90') * mins / 90, sum(num(x['r'].get('Penalties taken')) for x in w['rows']), mins) * SCALE['xg90']
    a['def90'] = fbref(per('Successful defensive actions per 90'))
    a['ashort'] = per('Short / medium passes per 90') * per('Accurate short / medium passes, %') / 100
    a['ashortp'] = per('Accurate short / medium passes, %')
    a['along'] = per('Long passes per 90') * per('Accurate long passes, %') / 100
    a['ic'] = per('Interceptions per 90')
    a['ag'] = per('Duels per 90')
    a['vi'] = per('Shot assists per 90') * SCALE['kp90'] + per('xA per 90') * SCALE['xa90']
    a['accr'] = per('Crosses per 90') * per('Accurate crosses, %') / 100
    a['st'] = per('Sliding tackles per 90')
    a['drib'] = per('Dribbles per 90'); a['dsucc'] = a['drib'] * per('Successful dribbles, %') / 100
    a['thr'] = per('Through passes per 90') * per('Accurate through passes, %') / 100
    a['sma'] = per('Smart passes per 90') * per('Accurate smart passes, %') / 100
    a['crs'] = per('Crosses per 90'); a['fouled'] = per('Fouls suffered per 90')
    a['dduel'] = per('Defensive duels per 90'); a['dduelw'] = per('Defensive duels won, %')
    a['aerial'] = per('Aerial duels per 90'); a['aerialw'] = per('Aerial duels won, %')
    a['blocked'] = per('Shots blocked per 90'); a['fk'] = per('Direct free kicks per 90')
    a['duel'] = per('Duels per 90'); a['shots'] = per('Shots per 90')
    a['longshare'] = per('Long passes per 90') / max(per('Passes per 90'), 0.01)
    a['headgoals'] = sum(num(x['r'].get('Head goals')) for x in w['rows'])
    a['g'] = sum(num(x['r'].get('Goals')) for x in w['rows']); a['a'] = sum(num(x['r'].get('Assists')) for x in w['rows'])
    return a
for i in scope:
    a = aggregate(i)
    if a: RAW[i] = a

# percentile tables by position group (and overall fallback for tiny groups)
groups = collections.defaultdict(list)
for i in RAW: groups[plays(i)].append(i)
PCT = {}
for key in ('ashort', 'along', 'ic', 'ag', 'vi', 'accr', 'st', 'dsucc', 'drib', 'duel', 'blocked', 'aerial', 'dduel'):
    PCT[key] = {g: sorted(RAW[i][key] for i in ids) for g, ids in groups.items()}
    PCT[key]['*'] = sorted(a[key] for a in RAW.values())
def pctof(i, key, q):
    g = plays(i); table = PCT[key].get(g) if len(PCT[key].get(g, ())) >= 30 else PCT[key]['*']
    return bisect.bisect_right(table, RAW[i][key]) / max(len(table), 1) >= q
def score(i, key):
    g = plays(i); table = PCT[key].get(g) if len(PCT[key].get(g, ())) >= 30 else PCT[key]['*']
    return round(50 + 45 * bisect.bisect_right(table, RAW[i][key]) / max(len(table), 1))

# FBref 2026-27 merged per player, for the Super-sub rule
fbm = {}
for r in rows('optiscout-football-dss/data/players_data_light-2026_2027.csv'):
    k = (r['Player'], r.get('Born'))
    o = fbm.setdefault(k, dict(name=r['Player'], born=num(r.get('Born')), sq=set()))
    o['sq'].add(r.get('Squad') or '')
    for a2, b2 in dict(min='Min', mp='MP', st='Starts', g='Gls', ga='G+A').items(): o[a2] = o.get(a2, 0.0) + num(r.get(b2))
FBFB = [dict(id='%s|%s' % (o['name'], o['born']), name=o['name'], short=o['name'], ovr=0, club=';'.join(o['sq']),
             age=2026 - int(o['born']) if o['born'] else 0, height=0, pos='', nation='', o=o) for o in fbm.values()]
mFB = rate.match_cards(FBFB, [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                    club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i in scope])

def evidence(i):
    p = P[i]; a = RAW[i]
    f = {'ps': set(), 'ea': False, 'stats': True, 'min': a['min'], 'g': a['g'], 'a': a['a'], 'mp': 0.0, 'sub': 0.0}
    for k in SCALE: f[k] = a[k]
    f['def90'] = a['def90']
    for dk, rk in ((('sp', 'ashort')), (('lp', 'along')), (('ic', 'ic')), (('ag', 'ag')), (('vi', 'vi')), (('cr', 'accr')), (('st', 'st'))): f[dk] = float(score(i, rk))
    f['height'] = p['height']; f['fin'] = float(f['vi'])
    return f

# ------------------------------------------------------------------ decide, write back
log = collections.Counter(); changed = {}; rep = {'style': [], 'skill': []}
for i in scope:
    p = P[i]; old = dict(p); pos = plays(i); tier = tierof(i)
    if i in RAW:
        a = RAW[i]; f = evidence(i); why = []
        ev = style(pos, f, why) if pos != 'GK' else None
        if ev is not None and ev != p['play_style']:
            assert works(ev, pos), (P[i]['name'], ev, pos)
            rep['style'].append((tier, tname(clubof.get(i)), P[i]['name'], pos, STYLES[p['play_style']], '->', STYLES[ev], '; '.join(why)))
            p['play_style'] = ev; log[tier + ' style: real figures'] += 1
        have = [k for k in range(28) if p['sk%d' % k]]
        def give(sname, rule):
            k = SK.index(sname)
            if k not in have and len(have) < 10:
                p['sk%d' % k] = 1; have.append(k); log[tier + ' skill ' + sname + ': ' + rule] += 1
                rep['skill'].append((tier, tname(clubof.get(i)), P[i]['name'], pos, sname, rule))
        gk = pos == 'GK'
        if not gk:
            if pctof(i, 'dsucc', 0.90): give('Cut Behind & Turn', 'successful dribbles/90 >= p90 of %ss' % pos)
            if pctof(i, 'dsucc', 0.95): give('Scissors Feint', 'successful dribbles/90 >= p95 of %ss' % pos)
            if pos in ('DMF', 'CMF', 'AMF', 'SS') and pctof(i, 'dsucc', 0.95): give('Marseille Turn', 'successful dribbles/90 >= p95 of %ss' % pos)
            if a['drib'] > 0 and 100 * a['dsucc'] / a['drib'] >= 50 and pctof(i, 'drib', 0.95): give('Scotch Move', 'dribble attempts/90 >= p95 at 50%+ success')
            if pctof(i, 'dsucc', 0.97): give('Flip Flap', 'successful dribbles/90 >= p97 of %ss' % pos)
            if a['thr'] >= 0.5 or a['sma'] >= 0.35: give('Weighted Pass', 'accurate through %.2f / smart %.2f per 90' % (a['thr'], a['sma']))
            if pos in ('LB', 'RB', 'LMF', 'RMF', 'LWF', 'RWF') and a['crs'] >= 1.5 and pctof(i, 'accr', 0.75): give('Pinpoint Crossing', 'accurate crosses/90 >= p75 of %ss' % pos)
            if pos in ('CB', 'LB', 'RB', 'DMF', 'CMF') and pctof(i, 'along', 0.85): give('Low Lofted Pass', 'accurate long passes/90 >= p85 of %ss' % pos)
            if pos in ('DMF', 'CMF', 'AMF') and a['ashortp'] >= 82 and pctof(i, 'ashort', 0.85): give('One-touch Pass', 'accurate short passes/90 >= p85 at %.0f%%' % a['ashortp'])
            if a['fouled'] >= 2.5: give('Malicia', 'fouled %.2f/90' % a['fouled'])
            if pos in ('CB', 'LB', 'RB', 'DMF') and a['dduelw'] >= 62 and a['dduel'] >= 4 and pctof(i, 'dduel', 0.75): give('Man Marking', 'defensive duels %.1f/90 at %.0f%% won' % (a['dduel'], a['dduelw']))
            if pos in ('CB', 'LB', 'RB') and pctof(i, 'blocked', 0.90): give('Acrobatic Clear', 'shots blocked/90 >= p90 of %ss' % pos)
            if pos in ('CB', 'CF') and a['aerialw'] >= 55 and pctof(i, 'aerial', 0.90): give('Heading', 'aerial duels/90 >= p90 at %.0f%% won' % a['aerialw'])
            if pctof(i, 'duel', 0.95): give('Fighting Spirit', 'duels/90 >= p95 of %ss' % pos)
            if a['fk'] >= 0.5: give('Long Range Drive', 'direct free kicks %.2f/90' % a['fk'])
            elif a['shots'] >= 2.2 and pos in ('DMF', 'CMF', 'AMF'): give('Long Range Drive', 'shots %.1f/90 from midfield' % a['shots'])
        else:
            if a['longshare'] >= 0.5: give('Low Punt Trajectory', 'long passes are %.0f%% of his passes' % (100 * a['longshare']))
    if i in mFB:
        o = mFB[i]['o']
        if o['mp'] >= 10 and o['min'] >= 900 and o['mp'] - o['st'] >= 0.6 * o['mp'] and 90 * o['ga'] / o['min'] >= 0.45:
            k = SK.index('Super-sub'); p2 = P[i]
            if not p2['sk%d' % k] and sum(p2['sk%d' % j] for j in range(28)) < 10:
                p2['sk%d' % k] = 1; log[tier + ' skill Super-sub: FBref bench impact'] += 1
                rep['skill'].append((tier, tname(clubof.get(i)), P[i]['name'], pos, 'Super-sub', 'FBref: %d of %d apps off bench, %.2f G+A/90' % (o['mp'] - o['st'], o['mp'], 90 * o['ga'] / o['min'])))
    if pack17(p) != pack17(old):
        o_ = pes.P0 + p['i'] * pes.PSZ; d[o_ + 16:o_ + 51] = pack17(p); changed[i] = old
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); N = new.players
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or player ids changed'
lo = pes.P0 + pes.np * pes.PSZ; assert new.d[:pes.P0] == pes.d[:pes.P0] and new.d[lo:] == pes.d[lo:], 'something outside the player records changed'
ALLOWED = {'play_style'} | {'sk%d' % k for k in range(28)}
for i, p in N.items():
    if i in changed:
        diff = {k for k in p if k != 'raw' and p[k] != changed[i][k]}
        assert diff and diff <= ALLOWED, ('unexpected field changed', p['name'], diff)
        assert sum(p['sk%d' % k] for k in range(28)) <= 10, ('cap', p['name'])
        if 'play_style' in diff: assert works(p['play_style'], plays(i)), ('style does not switch on', p['name'])
    else:
        assert p['raw'] == pes.players[i]['raw'], ('a record outside the rule changed', p['name'])
assert set(changed) <= set(scope)
pickle.dump(dict(rep=rep, log=dict(log)), open(OUT + '.log.pkl', 'wb'))
print('players evaluated:', len(scope), '| with 450+ Wyscout minutes:', len(RAW), '| FBref matched:', len(mFB))
print('players changed:', len(changed), '| styles updated:', len(rep['style']), '| skills added:', len(rep['skill']))
for tier in ('top5', 'club', 'free agent'):
    print('--- %s ---' % tier)
    tot = collections.Counter()
    for k, v in log.items():
        if k.startswith(tier + ' '): tot[k.split(':')[0].replace(tier + ' ', '')] += v
    for k, v in sorted(tot.items(), key=lambda kv: -kv[1]): print('%-34s %d' % (k, v))
rank = {'top5': 0, 'club': 1, 'free agent': 2}
for x in sorted(rep['style'], key=lambda x: rank[x[0]])[:30]: print('  ', x)
for x in sorted(rep['skill'], key=lambda x: rank[x[0]])[:30]: print('  ', x)
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
