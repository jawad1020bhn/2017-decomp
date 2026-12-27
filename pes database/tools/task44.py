"""Task 44: playing styles for every player whose style is None or has no effect where he plays, on the output
of task43.py. The leftover of tasks 23/33 (376 players then; the set has since grown with the roster work):
tasks 23/33 ran one rule engine (`style`/`extras` of task23_research.py, kept unchanged) on FBref/Understat
figures and an EA card, and left a player alone when neither evidence existed. Two evidence sources are new:
FL27's own uploaded `play_style` per player (the file's styles came from there via task22, but only a
converted, possibly dead value) and the December 2026 Wyscout figures behind task33's engine, re-scaled
exactly as task33 did (quantile-mapped defensive actions, least-squares factors to the FBref/Understat
scales the rules were written for).

Who: club or free-agent players, non-fake names, whose position (`plays`: starter slot else registered)
is not covered by their style (WORKS of task22.py). Goalkeepers with a style are left alone; a goalkeeper
with no style gets a type only with an FL27 match. Assignments, in order:
  1. the FL27 style of the matched card, converted (task22) when it switches on where he plays;
  2. else `style()` on December Wyscout figures (450 minutes or more) or his EA FC 27 card;
  3. else left alone, as in tasks 23/33. Centre-backs the rules leave alone (no passing evidence for
     Build Up) stay alone too - PES 2017 has no stopper style at CB, and a fabricated one would be worse
     than the dead byte he has. Where a player has figures but no EA card, the rules read the file's own
     abilities in place of the card's substats (as task 23 did).
Skills and COM styles use `extras()` only (added, never removed, at most 10 / 5); no ability, position,
squad or line-up changes.
Usage: python3 task44.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import os, sys, csv, collections, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, pack17, norm
import rate, fldb, wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; d = bytearray(pes.d)
WORK = os.environ.get('PES_WORK', '/home/user/pes-work/')

STYLES = ['None', 'Goal Poacher', 'Dummy Runner', 'Fox in the Box', 'Prolific Winger', 'Classic No. 10', 'Hole Player', 'Box-to-Box', 'Anchor Man',
          'The Destroyer', 'Extra Frontman', 'Offensive Full-back', 'Defensive Full-back', 'Target Man', 'Creative Playmaker', 'Build Up',
          'Offensive Goalkeeper', 'Defensive Goalkeeper']
WORKS = {1: 'CF SS', 2: 'CF SS AMF', 3: 'CF', 13: 'CF', 14: 'LWF RWF SS', 4: 'LWF RWF', 5: 'AMF CMF', 6: 'AMF LMF RMF CMF', 7: 'AMF LMF RMF CMF',
         9: 'DMF CMF', 8: 'DMF', 15: 'DMF LB RB CB', 10: 'CB', 11: 'LB RB', 12: 'LB RB', 16: 'GK', 17: 'GK'}          # as in task22.py
WORKS = {k: v.split() for k, v in WORKS.items()}
def works(st, pos): return st in WORKS and pos in WORKS[st]
def convert(flstyle, pos):
    """task22's conversion of an uploaded FL style, tested where the player plays."""
    if flstyle == 0: return 0
    st = {18: 4, 19: 4, 20: 8, 21: 11}.get(flstyle, flstyle)
    if st > 17: return 0
    if st == 8 and pos in ('CMF', 'AMF'): return 5          # an Orchestrator in midfield becomes a Classic No. 10 (task22)
    if st == 14 and pos in ('CMF', 'AMF'): return 5         # a Creative Playmaker there too
    return st

SK = ['Scissors Feint', 'Flip Flap', 'Marseille Turn', 'Sombrero', 'Cut Behind & Turn', 'Scotch Move', 'Heading', 'Long Range Drive', 'Knuckle Shot',
      'Acrobatic Finishing', 'Heel Trick', 'First-time Shot', 'One-touch Pass', 'Weighted Pass', 'Pinpoint Crossing', 'Outside Curler', 'Rabona',
      'Low Lofted Pass', 'Low Punt Trajectory', 'Long Throw', 'GK Long Throw', 'Malicia', 'Man Marking', 'Track Back', 'Acrobatic Clear', 'Captaincy',
      'Super-sub', 'Fighting Spirit']                                                     # bit order of the game (see task22.py)
COM = ['Trickster', 'Mazing Run', 'Speeding Bullet', 'Incisive Run', 'Long Ball Expert', 'Early Cross', 'Long Ranger']
PS_SKILL = {'Precision Header': ['Heading'], 'Aerial Fortress': ['Heading'], 'Finesse Shot': ['Long Range Drive'], 'Acrobatic': ['Acrobatic Finishing'],
            'Tiki Taka': ['One-touch Pass'], 'Incisive Pass': ['Weighted Pass'], 'Pinged Pass': ['Weighted Pass'], 'Whipped Pass': ['Pinpoint Crossing'],
            'Long Throw': ['Long Throw'], 'Block': ['Acrobatic Clear'], 'Jockey': ['Man Marking'], 'Relentless': ['Fighting Spirit'],
            'Technical': ['Cut Behind & Turn'], 'Trickster': ['Cut Behind & Turn', 'Scissors Feint']}
PS_COM = {'Trickster': ['Trickster', 'Mazing Run'], 'Technical': ['Mazing Run'], 'Rapid': ['Speeding Bullet'], 'Quick Step': ['Speeding Bullet'],
          'Long Ball Pass': ['Long Ball Expert'], 'Pinged Pass': ['Long Ball Expert'], 'Whipped Pass': ['Early Cross'], 'Power Shot': ['Long Ranger']}
PASSING = {'Long Ball Pass', 'Pinged Pass', 'Incisive Pass', 'Tiki Taka'}
ATTACK = ('CF', 'SS', 'LWF', 'RWF', 'AMF'); WIDE = ('LWF', 'RWF', 'LMF', 'RMF', 'LB', 'RB')

_src23 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'task23_research.py'), encoding='utf-8').read()
def _part(a, b): return _src23[_src23.index(a):_src23.index(b)]
exec(compile(_part('def ge(f, k, x)', 'def extras('), 'task23_research.py style()', 'exec'))           # ge + style, unchanged
exec(compile(_part('def extras(', '# ------------------------------------------------------------------ the table'), 'task23_research.py extras()', 'exec'))

# ------------------------------------------------------------------ the players, their clubs, where they play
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
scope = [i for i in P if (i in clubof or i not in innational) and not fake(i)]
todo = [i for i in scope if P[i]['play_style'] == 0 or (plays(i) != 'GK' and not works(P[i]['play_style'], plays(i)))]
def tname(t): return clubname.get(t, '')

# ------------------------------------------------------------------ evidence: FL27 cards, EA cards, Wyscout rows
FD, FA, FT = fldb.load()
flteam = {}
for tid_, sq in FA.items():
    for pid, _ in sq: flteam.setdefault(pid, []).append(FT.get(tid_, ''))
FLF = [dict(id=pid, name=q['name'], short=q['name'], ovr=rate.overall(fldb.to17(q, fixed=True)), club=(flteam.get(pid) or [''])[0],
            age=q['age'], height=q['height'], pos='', nation=q['nation']) for pid, q in FD.items()]
players = [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i in scope]
mFL = rate.match_cards(FLF, players)
ea27 = {}
for r in csv.DictReader(open(os.path.join(WORK, 'src/mouhbnms_football-player-scouting/Data/players.csv'), encoding='utf-8-sig')):
    if r.get('gender') in (None, 'male', 'Male'): ea27[r['player_id']] = r
EAFL = [dict(id=r['player_id'], name=r.get('common_name') or ((r.get('first_name') or '') + ' ' + (r.get('last_name') or '')).strip(),
             short=(r.get('first_name') or '') + ' ' + (r.get('last_name') or ''), ovr=rate.num(r.get('overall_rating')),
             club='', age=2026 - int(float(r['birth_date'][:4])) if r.get('birth_date') else 0, height=rate.num(r.get('height_cm')),
             pos='', nation='') for r in ea27.values() if r.get('gender') in (None, 'male', 'Male')]
mEA = rate.match_cards(EAFL, players)

# ------------------------------------------------------------------ Wyscout on the FBref / Understat scales (as task33 did)
def num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0
def rows(f): return list(csv.DictReader(open(os.path.join(WORK, 'src', f), encoding='utf-8-sig')))
# The Understat 2025-26 tables task33 fitted against (lucianomurr/asta-fantacalcio) no longer exist upstream,
# so task33's printed factors are reused as published (tools/README.md, task33 entry) instead of refitting.
# The defensive-actions mapping below is refitted live, exactly as task33 fitted it.
W = wyscout.load(); mw = wyscout.link(W, [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                              club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i, p in P.items() if not fake(i)])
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

EA = dict(sp='attacking_short_passing', lp='skill_long_passing', ic='mentality_interceptions', ag='mentality_aggression', vi='mentality_vision',
          cr='attacking_crossing', st='defending_standing_tackle')
OWN = dict(sp='lowpass', lp='loftpass', ic='def', ag='ball_win', vi='lowpass', cr='loftpass', st='ball_win')
def evidence(i):
    p = P[i]; c = ea27.get(mEA[i]['id']) if i in mEA else None
    w = mw.get(i); m = sum(x['min'] for x in w['rows']) if w else 0
    f = {'ps': {x.strip().rstrip('+') for x in (c['playstyles'] if c else '').split(',') if x.strip()}, 'ea': c is not None,
         'stats': m >= 450, 'min': m, 'g': 0.0, 'a': 0.0, 'mp': 0.0, 'sub': 0.0, 'min26': 0.0, 'min27': 0.0}
    if m >= 450:
        per = lambda col: sum(num(x['r'].get(col)) * x['min'] for x in w['rows']) / m
        for k in SCALE: f[k] = per(SCALE_COLS[k]) * SCALE[k]
        f['xg90'] = npxg(per('xG per 90') * m / 90, sum(num(x['r'].get('Penalties taken')) for x in w['rows']), m) * SCALE['xg90']
        f['def90'] = fbref(per('Successful defensive actions per 90'))
        f['g'] = sum(num(x['r'].get('Goals')) for x in w['rows']); f['a'] = sum(num(x['r'].get('Assists')) for x in w['rows'])
        f['mp'] = float(len(w['rows'])); f['min'] = m
    for k in EA: f[k] = num(c[EA[k]]) if c else float(p[OWN[k]])
    f['height'] = num(c['height_cm']) if c and num(c['height_cm']) else p['height']
    f['fin'] = num(c['attacking_finishing']) if c else float(p['finish'])
    return f
SCALE_COLS = dict(kp90='Shot assists per 90', xa90='xA per 90', xg90='xG per 90', sh90='Shots per 90', g90='Non-penalty goals per 90', crs90='Crosses per 90')

# ------------------------------------------------------------------ decide, write the record bytes back
log = collections.Counter(); changed = {}; was = {}; rep = {'style': [], 'extra': []}
for i in todo:
    p = P[i]; old = dict(p); pos = plays(i); fl = mFL.get(i)
    flst = convert(FD[fl['id']]['play_style'], pos) if fl else 0
    if pos == 'GK':
        assert p['play_style'] == 0
        if flst and works(flst, 'GK'):
            p['play_style'] = flst; log['GK style given: ' + STYLES[flst]] += 1
            rep['style'].append((tname(clubof.get(i)), P[i]['name'], pos, 'None', '->', STYLES[flst], 'FL27 card'))
        else:
            log['GK left alone: no FL27 match with a keeper style'] += 1
    else:
        f = evidence(i)
        new = flst if (flst and works(flst, pos)) else None
        how = 'FL27 card' if new else None
        if new is None:
            why = []
            s = style(pos, f, why)
            if s is not None and f['stats']:
                why.append('Wyscout %d minutes' % f['min']); new, how = s, 'Wyscout figures'
            elif s is not None and f['ea']:
                why.append('EA card'); new, how = s, 'EA card'
        if new is None:
            log['left alone: no figures and no card, or the rules give no style at ' + pos] += 1
        elif new == p['play_style']:
            log['left alone: the evidence keeps the current style'] += 1
        else:
            assert works(new, pos), (P[i]['name'], new, pos)
            p['play_style'] = new; log['style given: ' + how] += 1
            rep['style'].append((tname(clubof.get(i)), P[i]['name'], pos, STYLES[old['play_style']] if old['play_style'] < len(STYLES) else str(old['play_style']),
                                 '->', STYLES[new], how + ('; ' + '; '.join(why) if how != 'FL27 card' else '')))
        if f['stats'] or f['ea']:
            sk, com = extras(pos, f)
            have = [k for k in range(28) if p['sk%d' % k]]; hcom = [k for k in range(7) if p['com%d' % k]]
            for s_, r_ in sk:
                k = SK.index(s_)
                if k not in have and len(have) < 10:
                    p['sk%d' % k] = 1; have.append(k); log['skill added: ' + s_] += 1; rep['extra'].append((P[i]['name'], pos, 'skill ' + s_, r_))
            for s_, r_ in com:
                k = COM.index(s_)
                if k not in hcom and len(hcom) < 5: p['com%d' % k] = 1; hcom.append(k); log['COM added: ' + s_] += 1; rep['extra'].append((P[i]['name'], pos, 'COM ' + s_, r_))
    if pack17(p) != pack17(old):
        o = pes.P0 + p['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(p); changed[i] = old
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); N = new.players
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or player ids changed'
lo = pes.P0 + pes.np * pes.PSZ; assert new.d[:pes.P0] == pes.d[:pes.P0] and new.d[lo:] == pes.d[lo:], 'something outside the player records changed'
ALLOWED = {'play_style'} | {'sk%d' % k for k in range(28)} | {'com%d' % k for k in range(7)}
for i, p in N.items():
    if i in changed:
        diff = {k for k in p if k != 'raw' and p[k] != changed[i][k]}
        assert diff and diff <= ALLOWED, ('unexpected field changed', p['name'], diff)
        assert sum(p['sk%d' % k] for k in range(28)) <= 10 and sum(p['com%d' % k] for k in range(7)) <= 5, ('cap', p['name'])
    else:
        assert p['raw'] == pes.players[i]['raw'], ('a record outside the rule changed', p['name'])
assert set(changed) <= set(todo)
left_dead = sum(1 for i in todo if N[i]['play_style'] and not works(N[i]['play_style'], plays(i)))
left_none = sum(1 for i in todo if not N[i]['play_style'])
pickle.dump(dict(rep=rep, log=dict(log)), open(OUT + '.log.pkl', 'wb'))
print('no-effect styles or none:', len(todo), '| players changed:', len(changed))
for k, v in sorted(log.items()): print('%-58s %d' % (k, v))
print('still dead (Destroyer at CB etc.):', left_dead, '| still None:', left_none)
for x in rep['style'][:80]: print('  ', x)
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
