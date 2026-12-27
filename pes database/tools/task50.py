"""Task 50: advanced tactics for every club from real Wyscout team data, on the output of task49.py.
Task41 derived these from Wyscout 2026-27 for the 135 clubs that were never set up, calibrated on the
344 already-set-up clubs. This task applies the same derivation to all 496 clubs (all three presets;
formations, line-ups, takers, captain and join untouched), because the derivation is from real matches
and the factory tactics are not. Calibration is refitted on the same 344 clubs (Wyscout-mapped, ten or
more matches, presets not already identical - task41's own clubs, whose derived tactics are identical
across presets, fall out of the calibration set automatically): each flag's trait is thresholded at the
prevalence the set-up clubs show, each slider is percentile-matched into the set-up clubs' own
distributions, exactly as task41 did. Two flags are weak there (positioning ~ progressive runs and
pressure ~ interceptions + defensive actions agree with the set-up clubs only 55-56% of the time,
against 65-84% for the other five), so for those two the derived value is applied only at the trait
extremes (top/bottom quartile of the calibration clubs) and the current value kept in between.
Coverage: a club's Wyscout team rows (4+ matches), else its linked players' Wyscout rows aggregated
(2+ matches-equivalent); below that there is no evidence and the tactics stay (5 clubs). Flags are named
as in the4chancup/4ccEditor's PES 2017 layout: attacking_style, buildup, attacking_zone, positioning,
defensive_style, containment_area, pressure; sliders support_range, numbers_in_attack, defensive_line,
compactness, numbers_in_defense.
Usage: python3 task50.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import os, sys, collections, bisect, statistics, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS
import wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; d = bytearray(pes.d)
tname = lambda t: pes.teams[t]['name']
def plan_off(t): return pes.G0 + pes.teams[t]['i'] * pes.GSZ
def names(i): return [P[i]['name']] + ([P[i]['name'].split()[0], P[i]['name'].split()[-1]] if ' ' in P[i]['name'] else [])
clubs = [t for t in pes.teams if pes.isclub(t)]
clubof = {pid: t for t in clubs for pid, _ in pes.squad(t)}

W = wyscout.load()
players = [dict(id=i, names=names(i), age=p['age'], height=p['height'], club=tname(clubof[i]), nation=p['nation']) for i, p in P.items() if i in clubof]
mw = wyscout.link(W, players)
wmap = wyscout.clubs({t: [i for i, _ in pes.squad(t)] for t in clubs}, mw)
BIG5C = ('Premier League 26-27', 'La Liga 26-27', 'Serie A 26-27', 'Bundesliga 26-27', 'Ligue 1 26-27')
comp_of = collections.defaultdict(set)
for w in W.values():
    for x in w['rows']: comp_of[x['team']].add(x['comp'])
TOP5CLUBS = {t for t, wn in wmap.items() if comp_of.get(wn, set()) & set(BIG5C)}
def tierof(t): return 'top5' if t in TOP5CLUBS else 'club'

byteam = collections.defaultdict(list)
for w in W.values():
    for row in w['rows']:
        if row['min'] > 0: byteam[row['team']].append(row)
STAT = ['Passes per 90', 'Long passes per 90', 'Short / medium passes per 90', 'Crosses per 90',
        'Interceptions per 90', 'Successful defensive actions per 90', 'Defensive duels per 90',
        'Progressive runs per 90', 'Touches in box per 90', 'Deep completions per 90']
def stats_from(rows):
    tot = sum(r['min'] for r in rows)
    if tot <= 0: return None
    s = {st: sum(float(r['r'].get(st) or 0) * r['min'] for r in rows) / tot for st in STAT}
    s['matches'] = tot / 990.0
    s['longshare'] = s['Long passes per 90'] / max(1.0, s['Passes per 90'])
    s['crossshare'] = s['Crosses per 90'] / max(1.0, s['Passes per 90'])
    s['press'] = s['Interceptions per 90'] + 0.5 * s['Successful defensive actions per 90']
    return s
def teamdata(t):
    if t in wmap:
        s = stats_from(byteam.get(wmap[t], []))
        if s and s['matches'] >= 4: return s, 'team'
    rows = []
    for pid, _ in pes.squad(t):
        w = mw.get(pid)
        if w: rows.extend(w['rows'])
    s = stats_from(rows)
    if s and s['matches'] >= 2: return s, 'players'
    return None, None

def flagsidentical(t):
    fl = [tuple(pr['flags']) for pr in pes.plans[t]['presets']]
    sl = [tuple(pr[k] for k in ('support', 'num_atk', 'dline', 'compact', 'num_def')) for pr in pes.plans[t]['presets']]
    return len(set(fl)) == 1 and len(set(sl)) == 1

TD = {}
for t in clubs:
    s, how = teamdata(t)
    if s: TD[t] = (s, how)
cal = [(t, TD[t][0]) for t in clubs if t in wmap and t in TD and TD[t][0]['matches'] >= 10 and not flagsidentical(t)]
assert len(cal) > 250, len(cal)
def zparams(st):
    vals = [s[st] for _, s in cal]; return statistics.mean(vals), statistics.pstdev(vals) or 1.0
ZP = {st: zparams(st) for st in ('Defensive duels per 90', 'Deep completions per 90')}
FLAGTRAIT = [lambda s: s['Passes per 90'], lambda s: -s['longshare'], lambda s: -s['crossshare'],
             lambda s: s['Progressive runs per 90'],
             lambda s: (s['Defensive duels per 90'] - ZP['Defensive duels per 90'][0]) / ZP['Defensive duels per 90'][1]
                       - (s['Deep completions per 90'] - ZP['Deep completions per 90'][0]) / ZP['Deep completions per 90'][1],
             lambda s: s['Interceptions per 90'], lambda s: -s['press']]
WEAK = {3, 6}        # positioning and pressure: applied only at the trait extremes (see header)
SLIDERS = [('support', 'Short / medium passes per 90'), ('num_atk', 'Touches in box per 90'),
           ('dline', 'Passes per 90'), ('compact', 'Interceptions per 90'),
           ('num_def', 'Successful defensive actions per 90')]
flagthr = []; caltrait = []
for i, fn in enumerate(FLAGTRAIT):
    vals = sorted(fn(s) for _, s in cal); caltrait.append(vals)
    prev = sum(pes.plans[t]['presets'][0]['flags'][i] for t, _ in cal) / len(cal)
    flagthr.append(vals[min(len(vals) - 1, int((1 - prev) * len(vals)))])
slidvals = {n: (sorted(s[st] for _, s in cal), sorted(pes.plans[t]['presets'][0][n] for t, _ in cal)) for n, st in SLIDERS}
def slider_value(name, traitval):
    vals, cur = slidvals[name]
    pct = bisect.bisect_right(vals, traitval) / len(vals)
    return cur[min(len(cur) - 1, int(pct * len(cur)))]

FLAGN = ['attacking_style', 'buildup', 'attacking_zone', 'positioning', 'defensive_style', 'containment_area', 'pressure']
log = collections.Counter(); rep = []; skipped = []
changed_ranges = []
for t in clubs:
    if t not in TD: skipped.append(tname(t)); log['no evidence (left untouched)'] += 1; continue
    s, how = TD[t]; tier = tierof(t); o = plan_off(t)
    fl = [1 if FLAGTRAIT[i](s) >= flagthr[i] else 0 for i in range(7)]
    extreme = {}
    for i in WEAK:
        pct = bisect.bisect_right(caltrait[i], FLAGTRAIT[i](s)) / len(caltrait[i])
        extreme[i] = 1 if pct >= 0.75 else (0 if pct <= 0.25 else None)
    sl = [slider_value(n, s[st]) for n, st in SLIDERS]
    for p in range(3):
        po = o + 4 + p * 160
        curfl = list(pes.plans[t]['presets'][p]['flags'])
        newfl = curfl[:]
        for i in range(7):
            want = extreme[i] if i in WEAK else fl[i]
            if want is not None and want != curfl[i]:
                newfl[i] = want; log['%s flag %s (preset %d, %s stats)' % (tier, FLAGN[i], p + 1, how)] += 1
                rep.append((tier, tname(t), 'flag %s preset %d %d->%d' % (FLAGN[i], p + 1, curfl[i], want)))
        cursl = [pes.plans[t]['presets'][p][n] for n, _ in SLIDERS]
        for j, n in enumerate(('support', 'num_atk', 'dline', 'compact', 'num_def')):
            if sl[j] != cursl[j]:
                log['%s slider %s (preset %d, %s stats)' % (tier, n, p + 1, how)] += 1
                rep.append((tier, tname(t), 'slider %s preset %d %d->%d' % (n, p + 1, cursl[j], sl[j])))
        d[po + 99:po + 106] = bytes(newfl); d[po + 140:po + 145] = bytes(sl)
        changed_ranges.append((po + 99, po + 106)); changed_ranges.append((po + 140, po + 145))
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT)
assert len(new.d) == len(pes.d), 'file size changed'
allowed = set()
for a, b in changed_ranges: allowed.update(range(a, b))
diffpos = {i for i in range(len(d)) if d[i] != pes.d[i]}
assert diffpos <= allowed, ('bytes changed outside club preset flags/sliders', sorted(diffpos - allowed)[:5])
for t in pes.teams:
    if pes.isclub(t): continue
    assert new.plans[t]['raw'] == pes.plans[t]['raw'], ('national team plan changed', t)
for t in clubs:
    for p in range(3):
        assert new.plans[t]['presets'][p]['forms'] == pes.plans[t]['presets'][p]['forms'], ('formation changed', tname(t))
        assert new.plans[t]['xi'] == pes.plans[t]['xi'] and new.plans[t]['captain'] == pes.plans[t]['captain']
pickle.dump(dict(rep=rep, log=dict(log)), open(OUT + '.log.pkl', 'wb'))
print('clubs:', len(clubs), '| with evidence:', len(TD), '| calibration clubs:', len(cal), '| tactic bytes changed:', len(diffpos))
for tier in ('top5', 'club'):
    print('--- %s ---' % tier)
    tot = collections.Counter()
    for k, v in log.items():
        if k.startswith(tier + ' '): tot[k.split(' (')[0].replace(tier + ' ', '')] += v
    for k, v in sorted(tot.items(), key=lambda kv: -kv[1]): print('%-34s %d' % (k, v))
print('no-evidence clubs left untouched:', skipped)
rank = {'top5': 0, 'club': 1}
for x in sorted(rep, key=lambda x: rank[x[0]])[:30]: print('  ', x)
print('bytes changed', len(diffpos), '| self-check passed')
