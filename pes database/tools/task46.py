"""Task 46: player skills and COM styles from the real games' databases, on the output of task45.py.
Tasks 22/23 gave the file FL27's skills for the players they matched and a few PlayStyle-derived skills
in the five leagues; since then the file gained players (tasks 25-41) and 3,151 club/free-agent players
have no FL27 match at all (1,287 of them have no skill). Four additive layers, at most 10 skills and
5 COM styles, nothing ever removed; top-5 league clubs first in the report:

  A. FL27 sync: every skill/COM style of the matched Football Life 27 card (`fldb.to17(fixed=True)`)
     that the file lacks.
  B. EA FC 27 PlayStyles: the matched card's PlayStyles mapped to PES 2017 skills/COM styles. The
     mapping extends task23's (PS_SKILL/PS_COM) with the styles it did not cover, each kept only where
     Football Life 27 actually gives the mapped skill to the EA style's holders at ≥2.5x the base rate
     (measured on the 9,800 players both games know): Intercept/Slide Tackle/Anticipate -> Man Marking,
     Bruiser -> Man Marking + Fighting Spirit, Enforcer -> First-time Shot, Press Proven -> One-touch
     Pass + Weighted Pass, Inventive -> Marseille Turn (+ Trickster/Mazing Run COM), First Touch ->
     Trickster/Mazing Run COM, Gamechanger -> Super-sub, Dead Ball -> Knuckle Shot + Pinpoint Crossing,
     Low Driven Shot -> First-time Shot, Power Shot -> Knuckle Shot, Quick Step -> Scotch Move +
     Scissors Feint, Rapid/Quick Step -> Incisive Run COM for attackers, and every goalkeeper PlayStyle
     -> GK Long Throw + Low Punt Trajectory (FL27 gives both to 41-58% of each style's holders).
     Chip Shot is given nothing: PES 2017 has no chip skill and its holders' FL skills are flair noise.
  C. EA skill moves: 5-star players get Scissors Feint + Cut Behind & Turn, 4-star Cut Behind & Turn
     (FL27 gives those skills to 50-62% of 5-star holders, against ~1% of 1-star players).
  D. FotMob 2026-27 dribbles (optiscout's fotmob_players.csv, 450 minutes or more): 2.0+ dribbles per
     90 at 55%+ success -> Cut Behind & Turn and Marseille Turn, 2.5+ -> also Scissors Feint. FL27
     holders of these skills sit at a median of 0.8-1.0 dribbles per 90, so the thresholds are set
     above their 75th percentile: few players, but the ones past them almost all hold the skill in FL27.

Note: the EA matching here is fixed - tasks 44/45 filtered the EA table on gender values that do not
exist in it ("Men's Football" is the stored value) and read a `birth_date` column that is named
`birthdate`, so their EA layer matched nobody and judged players on the file's own abilities instead.
Playing styles are not revisited here; that is a separate task.
Usage: python3 task46.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import os, sys, csv, collections, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, pack17
import rate, fldb, wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; d = bytearray(pes.d)
WORK = os.environ.get('PES_WORK', '/home/user/pes-work/')
def num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0

SK = ['Scissors Feint', 'Flip Flap', 'Marseille Turn', 'Sombrero', 'Cut Behind & Turn', 'Scotch Move', 'Heading', 'Long Range Drive', 'Knuckle Shot',
      'Acrobatic Finishing', 'Heel Trick', 'First-time Shot', 'One-touch Pass', 'Weighted Pass', 'Pinpoint Crossing', 'Outside Curler', 'Rabona',
      'Low Lofted Pass', 'Low Punt Trajectory', 'Long Throw', 'GK Long Throw', 'Malicia', 'Man Marking', 'Track Back', 'Acrobatic Clear', 'Captaincy',
      'Super-sub', 'Fighting Spirit']                                                     # bit order of the game (see task22.py)
COM = ['Trickster', 'Mazing Run', 'Speeding Bullet', 'Incisive Run', 'Long Ball Expert', 'Early Cross', 'Long Ranger']
ATTACK = ('CF', 'SS', 'LWF', 'RWF', 'AMF')

PS_SKILL = {'Precision Header': ['Heading'], 'Aerial Fortress': ['Heading'], 'Finesse Shot': ['Long Range Drive'], 'Acrobatic': ['Acrobatic Finishing'],
            'Tiki Taka': ['One-touch Pass'], 'Incisive Pass': ['Weighted Pass'], 'Pinged Pass': ['Weighted Pass'], 'Whipped Pass': ['Pinpoint Crossing'],
            'Long Throw': ['Long Throw'], 'Block': ['Acrobatic Clear'], 'Jockey': ['Man Marking'], 'Relentless': ['Fighting Spirit'],
            'Technical': ['Cut Behind & Turn'], 'Trickster': ['Cut Behind & Turn', 'Scissors Feint'],
            'Intercept': ['Man Marking'], 'Slide Tackle': ['Man Marking'], 'Anticipate': ['Man Marking'],
            'Bruiser': ['Man Marking', 'Fighting Spirit'], 'Enforcer': ['First-time Shot'],
            'Press Proven': ['One-touch Pass', 'Weighted Pass'], 'Inventive': ['Marseille Turn'],
            'Gamechanger': ['Super-sub'], 'Dead Ball': ['Knuckle Shot', 'Pinpoint Crossing'],
            'Low Driven Shot': ['First-time Shot'], 'Power Shot': ['Knuckle Shot'],
            'Quick Step': ['Scotch Move', 'Scissors Feint'],
            'Far Throw': ['GK Long Throw', 'Low Punt Trajectory'], 'Footwork': ['GK Long Throw', 'Low Punt Trajectory'],
            'Cross Claimer': ['GK Long Throw', 'Low Punt Trajectory'], 'Deflector': ['GK Long Throw', 'Low Punt Trajectory'],
            'Rush Out': ['GK Long Throw', 'Low Punt Trajectory'], 'Far Reach': ['GK Long Throw', 'Low Punt Trajectory']}
PS_COM = {'Trickster': ['Trickster', 'Mazing Run'], 'Technical': ['Mazing Run'], 'Rapid': ['Speeding Bullet'], 'Quick Step': ['Speeding Bullet'],
          'Long Ball Pass': ['Long Ball Expert'], 'Pinged Pass': ['Long Ball Expert'], 'Whipped Pass': ['Early Cross'], 'Power Shot': ['Long Ranger'],
          'Inventive': ['Trickster', 'Mazing Run'], 'First Touch': ['Trickster', 'Mazing Run']}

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
def tname(t): return clubname.get(t, '')
scope = [i for i in P if (i in clubof or i not in innational) and not fake(i)]
players = [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i in scope]

# tiers (as task45): top-5 league clubs by their Wyscout competition, then other clubs, then free agents
W = wyscout.load(); mw = wyscout.link(W, [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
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

# ------------------------------------------------------------------ the three databases
FD, FA, FT = fldb.load()
flteam = {}
for tid_, sq in FA.items():
    for pid, _ in sq: flteam.setdefault(pid, []).append(FT.get(tid_, ''))
FLF = [dict(id=pid, name=q['name'], short=q['name'], ovr=rate.overall(fldb.to17(q, fixed=True)), club=(flteam.get(pid) or [''])[0],
            age=q['age'], height=q['height'], pos='', nation=q['nation']) for pid, q in FD.items()]
mFL = rate.match_cards(FLF, players)

ea27 = {}
for r in csv.DictReader(open(os.path.join(WORK, 'src/mouhbnms_football-player-scouting/Data/players.csv'), encoding='utf-8-sig')):
    if r.get('gender') in (None, "Men's Football", 'male', 'Male'): ea27[r['player_id']] = r
EAFL = [dict(id=r['player_id'], name=r.get('common_name') or ((r.get('first_name') or '') + ' ' + (r.get('last_name') or '')).strip(),
             short=(r.get('first_name') or '') + ' ' + (r.get('last_name') or ''), ovr=num(r.get('overall_rating')),
             club=r.get('club') or '', age=2026 - int(float(r['birthdate'][:4])) if r.get('birthdate') else 0,
             height=num(r.get('height_cm')), pos='', nation=r.get('nationality') or '') for r in ea27.values()]
mEA = rate.match_cards(EAFL, players)
assert len(mEA) > 5000, len(mEA)          # the EA layer must really be matching (see the header note)

FMC = []
for r in csv.DictReader(open(os.path.join(WORK, 'src/optiscout-football-dss/data/fotmob_players.csv'), encoding='utf-8-sig')):
    parts = (r.get('Row_Key') or '').split('|')
    nm = r.get('FotMob_Name') or (parts[0] if parts else '')
    FMC.append(dict(id=r.get('FotMob_Player_Id') or r.get('Row_Key'), name=nm, short=nm, ovr=0,
                    club=parts[2] if len(parts) > 2 else '', age=2026 - int(num(parts[1])) if len(parts) > 1 and num(parts[1]) else 0,
                    height=0, pos='', nation='', r=r))
mFM = rate.match_cards(FMC, players)

# ------------------------------------------------------------------ add what the databases hold, layer by layer
log = collections.Counter(); changed = {}; rep = []
for i in scope:
    p = P[i]; old = dict(p); pos = plays(i); tier = tierof(i)
    have = [k for k in range(28) if p['sk%d' % k]]; hcom = [k for k in range(7) if p['com%d' % k]]
    def add_skill(sname, layer):
        k = SK.index(sname)
        if k not in have and len(have) < 10:
            p['sk%d' % k] = 1; have.append(k); log['%s %s: %s' % (tier, layer, sname)] += 1
            rep.append((tier, tname(clubof.get(i)), P[i]['name'], pos, 'skill ' + sname, layer))
    def add_com(sname, layer):
        k = COM.index(sname)
        if k not in hcom and len(hcom) < 5:
            p['com%d' % k] = 1; hcom.append(k); log['%s %s: %s' % (tier, layer, sname)] += 1
            rep.append((tier, tname(clubof.get(i)), P[i]['name'], pos, 'COM ' + sname, layer))
    if i in mFL:                                                   # A. FL27 sync
        f17 = fldb.to17(FD[mFL[i]['id']], fixed=True)
        for k in range(28):
            if f17['sk%d' % k]: add_skill(SK[k], 'FL27 sync')
        for k in range(7):
            if f17['com%d' % k]: add_com(COM[k], 'FL27 sync')
    if i in mEA:                                                   # B/C. EA FC 27
        c = ea27[mEA[i]['id']]
        ps = sorted({x.strip().rstrip('+') for x in (c.get('playstyles') or '').split(',') if x.strip()})
        for x in ps:
            for sname in PS_SKILL.get(x, []):
                if sname in ('GK Long Throw', 'Low Punt Trajectory') and pos != 'GK': continue
                add_skill(sname, 'EA PlayStyle ' + x)
            for sname in PS_COM.get(x, []): add_com(sname, 'EA PlayStyle ' + x)
            if x in ('Rapid', 'Quick Step') and (pos in ATTACK or pos in ('LMF', 'RMF')):
                add_com('Incisive Run', 'EA PlayStyle ' + x)
        sm = num(c.get('skill_moves'))
        if sm >= 5: add_skill('Scissors Feint', 'EA skill moves'); add_skill('Cut Behind & Turn', 'EA skill moves')
        elif sm == 4: add_skill('Cut Behind & Turn', 'EA skill moves')
    if i in mFM:                                                   # D. FotMob dribbles 2026-27
        r = mFM[i]['r']; mins = num(r.get('FM_Min'))
        if mins >= 450:
            d90 = num(r.get('FM_Dribbles')) * 90 / mins; pct = num(r.get('FM_Dribble_Pct'))
            if pct >= 55:
                if d90 >= 2.0:
                    add_skill('Cut Behind & Turn', 'FotMob dribbles %.1f/90' % d90)
                    add_skill('Marseille Turn', 'FotMob dribbles %.1f/90' % d90)
                if d90 >= 2.5: add_skill('Scissors Feint', 'FotMob dribbles %.1f/90' % d90)
    if pack17(p) != pack17(old):
        o = pes.P0 + p['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(p); changed[i] = old
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); N = new.players
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or player ids changed'
lo = pes.P0 + pes.np * pes.PSZ; assert new.d[:pes.P0] == pes.d[:pes.P0] and new.d[lo:] == pes.d[lo:], 'something outside the player records changed'
ALLOWED = {'sk%d' % k for k in range(28)} | {'com%d' % k for k in range(7)}
for i, p in N.items():
    if i in changed:
        diff = {k for k in p if k != 'raw' and p[k] != changed[i][k]}
        assert diff and diff <= ALLOWED, ('unexpected field changed', p['name'], diff)
        assert sum(p['sk%d' % k] for k in range(28)) <= 10 and sum(p['com%d' % k] for k in range(7)) <= 5, ('cap', p['name'])
    else:
        assert p['raw'] == pes.players[i]['raw'], ('a record outside the rule changed', p['name'])
assert set(changed) <= set(scope)
pickle.dump(dict(rep=rep, log=dict(log)), open(OUT + '.log.pkl', 'wb'))
print('players evaluated:', len(scope), '| FL matched:', len(mFL), '| EA matched:', len(mEA), '| FotMob matched:', len(mFM))
print('players changed:', len(changed), '| skills/COM added:', len(rep))
for tier in ('top5', 'club', 'free agent'):
    print('--- %s ---' % tier)
    tot = collections.Counter()
    for k, v in log.items():
        if k.startswith(tier + ' '): tot[' '.join(k.split(' ')[1:-1])] += v
    for k, v in sorted(tot.items(), key=lambda kv: -kv[1]): print('%-40s %d' % (k, v))
    byskill = collections.Counter()
    for k, v in log.items():
        if k.startswith(tier + ' '): byskill[k.split(' ', 2)[2]] += v
    print('  by skill:', ', '.join('%s %d' % kv for kv in byskill.most_common(12)))
rank = {'top5': 0, 'club': 1, 'free agent': 2}
for x in sorted(rep, key=lambda x: rank[x[0]])[:60]: print('  ', x)
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
