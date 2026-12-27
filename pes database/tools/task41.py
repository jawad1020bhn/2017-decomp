"""Task 41: formations and advanced tactics for the clubs that were never set up. On the output of task40.
Target: the 135 clubs whose three presets all share one formation (the same eleven roles in all nine
forms) - the fingerprint of a plan nobody ever built. For each, from its Wyscout 2026-27 team data
($PES_WORK/src/wyscout, btgriff/Wyscout_Data as task32):
  formation (preset 1, all three forms): the minutes-weighted mix of positions the club actually used
    (every player's primary/secondary/third positions weighted by minutes and their minute shares),
    snapped to the nearest formation already present in this file; coordinates are the commonest for
    that formation. The same eleven starters are re-slotted into the new shape (best position rating
    first) and a starter not rated A for his new role is raised to A (task18). Skipped when the snapped
    shape is the shape already there.
  advanced tactics (all three presets, flags named as in the4chancup/4ccEditor's pes17 layout):
    attacking_style, buildup, attacking_zone, positioning, defensive_style, containment_area,
    pressure and the sliders support_range, numbers_in_attack, defensive_line, compactness,
    numbers_in_defense. Each value is calibrated on the 344 clubs that were already set up: the trait
    that actually separates flag 0 from flag 1 there (possession ~ passes per match, short-pass
    build-up ~ low long-pass share, all-out defence ~ defensive duels minus box touches, and so on;
    support_range has no measurable correlate there, |r| <= 0.15, and takes short-pass volume as the
    least-wrong proxy), thresholded at the same prevalence, sliders by matching percentile in the
    already-set-up clubs' own distributions. Direction and prevalence come from that calibration, not
    from guesswork: e.g. of the set-up clubs, possession teams make 438 passes a match to counter
    teams' 387, and short-pass teams' long-pass share is 0.09 against 0.11+sd for long-pass teams.
Clubs with no Wyscout team, or under ten matches of it, keep their plan untouched. Presets 2-3 keep
their formations; squads, takers, captain and join references are untouched (they point at roster
slots, which do not move).
Usage: python3 task41.py <in data.dat> <out data.dat>          (ends with a self-check of the written file)
"""
import sys, os, collections, bisect, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, pack17
import wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); d = bytearray(pes.d); P = pes.players
tname = lambda t: pes.teams[t]['name']
def plan_off(t): return pes.G0 + pes.teams[t]['i'] * pes.GSZ
def put(pid):
    o = pes.P0 + P[pid]['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(P[pid])
clubs = [t for t in pes.teams if pes.isclub(t)]
target = [t for t in clubs if len({tuple(f['pos']) for pr in pes.plans[t]['presets'] for f in pr['forms']}) == 1]
tset = set(target)

# ---------------------------------------------------------------- Wyscout team data
W = wyscout.load()
clubof = {pid: t for t in clubs for pid, _ in pes.squad(t)}
players = [dict(id=i, names=[p['name']], age=p['age'], height=p['height'],
                club=tname(clubof[i]), nation=p['nation']) for i, p in P.items() if i in clubof]
wmap = wyscout.clubs({t: [i for i, _ in pes.squad(t)] for t in clubs}, wyscout.link(W, players))
byteam = collections.defaultdict(list)
for w in W.values():
    for row in w['rows']:
        if row['min'] > 0: byteam[row['team']].append(row)
STAT = ['Passes per 90', 'Long passes per 90', 'Short / medium passes per 90', 'Crosses per 90',
        'Interceptions per 90', 'Successful defensive actions per 90', 'Defensive duels per 90',
        'Progressive runs per 90', 'Touches in box per 90', 'Deep completions per 90']
MAP = {'GK': 'GK', 'CB': 'CB', 'RCB': 'CB', 'LCB': 'CB', 'RCB3': 'CB', 'LCB3': 'CB', 'LB': 'LB', 'LB5': 'LB',
       'LWB': 'LB', 'RB': 'RB', 'RB5': 'RB', 'RWB': 'RB', 'DMF': 'DMF', 'LDMF': 'DMF', 'RDMF': 'DMF',
       'CMF': 'CMF', 'LCMF': 'CMF', 'RCMF': 'CMF', 'LCMF3': 'CMF', 'RCMF3': 'CMF', 'LMF': 'LMF', 'LAMF': 'LMF',
       'RMF': 'RMF', 'RAMF': 'RMF', 'AMF': 'AMF', 'LW': 'LWF', 'LWF': 'LWF', 'RW': 'RWF', 'RWF': 'RWF', 'SS': 'SS', 'CF': 'CF', 'ST': 'CF'}
def teamdata(wt):
    rows = byteam.get(wt, []); tot = sum(r['min'] for r in rows); matches = tot / 990.0
    if matches < 10: return None
    s = {}
    for st in STAT: s[st] = sum(float(r['r'].get(st) or 0) * r['min'] / 90 for r in rows) / matches
    s['longshare'] = s['Long passes per 90'] / max(1.0, s['Passes per 90'])
    s['crossshare'] = s['Crosses per 90'] / max(1.0, s['Passes per 90'])
    s['press'] = s['Interceptions per 90'] + 0.5 * s['Successful defensive actions per 90']
    mix = collections.Counter(); mapped = 0.0
    for r in rows:
        for pk, sk in (('Primary position', 'Primary position, %'), ('Secondary position', 'Secondary position, %'),
                       ('Third position', 'Third position, %')):
            role = MAP.get((r['r'].get(pk) or '').strip()); share = float(r['r'].get(sk) or 0)
            if role and share > 0: mix[role] += r['min'] * share / 100.0; mapped += r['min'] * share / 100.0
    if mapped < 0.5 * tot: return None
    s['mix'] = {r: mix[r] / mapped * 11 for r in POS}
    return s

# ---------------------------------------------------------------- calibration on the set-up clubs
cal = []  # (tid, stats)
for t, wt in wmap.items():
    if t in tset: continue
    s = teamdata(wt)
    if s: cal.append((t, s))
def zparams(st):
    vals = [s[st] for _, s in cal]; return statistics.mean(vals), statistics.pstdev(vals) or 1.0
ZP = {st: zparams(st) for st in ('Defensive duels per 90', 'Deep completions per 90')}
FLAGTRAIT = [  # value 1 = Possession / Short Pass / Center / Flexible / All-out Defense / Wide containment / Conservative
    lambda t, s: s['Passes per 90'],
    lambda t, s: -s['longshare'],
    lambda t, s: -s['crossshare'],
    lambda t, s: s['Progressive runs per 90'],
    lambda t, s: (s['Defensive duels per 90'] - ZP['Defensive duels per 90'][0]) / ZP['Defensive duels per 90'][1]
                 - (s['Deep completions per 90'] - ZP['Deep completions per 90'][0]) / ZP['Deep completions per 90'][1],
    lambda t, s: s['Interceptions per 90'],
    lambda t, s: -s['press']]
SLIDTRAIT = [s for s in ('Short / medium passes per 90',)]  # support_range (weakest proxy, see docstring)
SLIDERS = [('support', lambda t, s: s['Short / medium passes per 90']),
           ('num_atk', lambda t, s: s['Touches in box per 90']),
           ('dline', lambda t, s: s['Passes per 90']),
           ('compact', lambda t, s: s['Interceptions per 90']),
           ('num_def', lambda t, s: s['Successful defensive actions per 90'])]
flagthr = []
for i, fn in enumerate(FLAGTRAIT):
    vals = sorted(fn(t, s) for t, s in cal); prev = sum(pes.plans[t]['presets'][0]['flags'][i] for t, _ in cal) / len(cal)
    flagthr.append(vals[min(len(vals) - 1, int((1 - prev) * len(vals)))])
slidvals = {}
for name, fn in SLIDERS:
    slidvals[name] = (sorted(fn(t, s) for t, s in cal), sorted(pes.plans[t]['presets'][0][name] for t, _ in cal))
def quantile_trait(fn, s, t):
    vals = slidvals[[n for n, f in SLIDERS if f is fn][0]][0]
    return bisect.bisect_right(vals, fn(t, s)) / len(vals)
def slider_value(name, pct):
    vals = slidvals[name][1]; return vals[min(len(vals) - 1, int(pct * len(vals)))]

# ---------------------------------------------------------------- formation templates in this file
freq = collections.Counter(); coords = collections.Counter()
for t in clubs:
    for pr in pes.plans[t]['presets']:
        for f in pr['forms']:
            key = tuple(f['pos']); freq[key] += 1
            if t not in tset: coords[(key, tuple(f['yx']))] += 1
templates = [k for k, c in freq.items() if c >= 5]
bestyx = {}
for key in templates:
    cands = [(c, yx) for (k2, yx), c in coords.items() if k2 == key]
    if cands: bestyx[key] = max(cands)[1]
def snap(mix):
    best = None
    for key in templates:
        cnt = collections.Counter(POS[x] for x in key)
        dist = sum(abs(cnt[r] - mix[r]) for r in POS)
        rank = (dist, -freq[key])
        if best is None or rank < best[0]: best = (rank, key)
    return best[1]

# ---------------------------------------------------------------- apply
raised = {}; changed = {}; tactonly = []; skipped = []
for t in target:
    wt = wmap.get(t); s = teamdata(wt) if wt else None
    if s is None: skipped.append(tname(t)); continue
    o = plan_off(t); g = pes.plans[t]
    # advanced tactics on all three presets
    fl = [1 if FLAGTRAIT[i](t, s) >= flagthr[i] else 0 for i in range(7)]
    sl = [slider_value(name, quantile_trait(fn, s, t)) for name, fn in SLIDERS]
    for p in range(3):
        po = o + 4 + p * 160
        d[po + 99:po + 106] = bytes(fl); d[po + 140:po + 145] = bytes(sl)
    # formation, preset 1
    cur = tuple(g['presets'][0]['forms'][0]['pos']); newkey = snap(s['mix'])
    if collections.Counter(POS[x] for x in newkey) == collections.Counter(POS[x] for x in cur):
        tactonly.append(t); continue
    yx = bestyx.get(newkey)
    if yx is None: tactonly.append(t); continue
    starters = list(g['xi']); assert len(starters) == 11
    GRP = {'GK': 0, 'CB': 1, 'LB': 1, 'RB': 1, 'DMF': 2, 'CMF': 2, 'LMF': 2, 'RMF': 2, 'AMF': 2, 'LWF': 3, 'RWF': 3, 'SS': 3, 'CF': 3}
    pairs = []
    for si, rp in enumerate(newkey):
        role = POS[rp]
        for oi, ri in enumerate(starters):
            pid = pes.rosters[t][ri][0]; pp = P[pid]['pp_' + role]; reg = POS[P[pid]['reg_pos']]
            # an A rating first, then the right position, then the nearest line of the pitch:
            # without the line term a B-rated winger wins a centre-back slot over a C-rated midfielder
            pairs.append(((pp == 2) * 10 + (3 if reg == role else 0) + pp - 3 * abs(GRP[reg] - GRP[role]), si, oi))
    assign = {}; used = set()
    for _, si, oi in sorted(pairs, reverse=True):
        if si not in assign and oi not in used: assign[si] = oi; used.add(oi)
    assert len(assign) == 11, (tname(t), assign)
    newxi = [starters[assign[k]] for k in range(11)]
    bench = [r for r in range(32) if r not in newxi][:21]  # bench slots need not be occupied (Bologna)
    assert len(bench) == 21, (tname(t), newxi, bench)
    q = o + 4 + 480
    d[q:q + 11] = bytes(newxi); d[q + 11:q + 32] = bytes(bench)
    for j in range(3):
        fo = o + 4 + j * 33
        d[fo:fo + 11] = bytes(newkey)
        for k in range(11): d[fo + 11 + 2 * k], d[fo + 12 + 2 * k] = yx[k]
    for k in range(11):
        role = POS[newkey[k]]; pid = pes.rosters[t][newxi[k]][0]
        if P[pid]['pp_' + role] != 2: P[pid]['pp_' + role] = 2; put(pid); raised[pid] = role
    changed[t] = newkey
open(OUT, 'wb').write(d)

# ---------------------------------------------------------------- self-check
new = P17(OUT); mask = bytearray(len(d))
done = set(changed) | set(tactonly)
for t in done:
    o = plan_off(t)
    for p in range(3):
        po = o + 4 + p * 160; mask[po + 99:po + 106] = b'\1' * 7; mask[po + 140:po + 145] = b'\1' * 5
    if t in changed:
        mask[o + 4:o + 4 + 99] = b'\1' * 99; q = o + 4 + 480; mask[q:q + 32] = b'\1' * 32
for pid in raised:
    o = pes.P0 + P[pid]['i'] * pes.PSZ; mask[o + 16:o + 51] = b'\1' * 35
assert len(new.d) == len(d) and all(m or a == b for m, a, b in zip(mask, new.d, pes.d)), 'bytes changed outside the targeted plans / raised players'
assert new.rosters == pes.rosters, 'squads changed'
for i in P:
    if i in raised:
        a, b = pes.players[i], new.players[i]
        assert all((a[k] == b[k]) for k in a if k not in ('raw', 'pp_' + raised[i])) and b['pp_' + raised[i]] == 2, ('raised player', a['name'])
    else:
        oo = pes.P0 + P[i]['i'] * pes.PSZ; assert pes.d[oo:oo + pes.PSZ] == new.d[oo:oo + pes.PSZ], ('player changed', P[i]['name'])
for t in new.teams:
    a, b = pes.plans[t]['raw'], new.plans[t]['raw']
    if t not in done: assert a == b, ('plan changed outside targets', tname(t)); continue
    if t in changed:
        assert a[:4] == b[:4] and a[4 + 480 + 32:] == b[4 + 480 + 32:], ('settings after the line-up changed', tname(t))
        for p in (1, 2):  # presets 2-3 keep their formations (their flags/sliders do change, by design)
            for j in range(3):
                assert pes.plans[t]['presets'][p]['forms'][j] == new.plans[t]['presets'][p]['forms'][j], ('preset %d formation changed' % (p + 1), tname(t))
        assert sorted(new.plans[t]['xi']) == sorted(pes.plans[t]['xi']), ('starters changed', tname(t))
        assert new.plans[t]['takers'] == pes.plans[t]['takers'] and new.plans[t]['captain'] == pes.plans[t]['captain'] and new.plans[t]['join'] == pes.plans[t]['join'], (tname(t), 'refs')
print('targets %d | formation changed %d | tactics only %d | skipped (no/inadequate Wyscout data) %d' % (len(target), len(changed), len(tactonly), len(skipped)))
print('raised to A: %d players' % len(raised))
for t in sorted(changed, key=lambda x: tname(x)):
    print('  %-38s %s' % (tname(t), '-'.join('%d%s' % (c, r) for r, c in collections.Counter(POS[x] for x in changed[t]).items())))
print('skipped:', ', '.join(sorted(skipped)))
print('self-check passed: %d bytes changed' % sum(a != b for a, b in zip(new.d, pes.d)))
