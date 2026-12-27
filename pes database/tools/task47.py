"""Task 47: the last two deterministic skill leftovers, on the output of task46.py.
  - Captaincy: every club (and national-team) captain in the gameplan who lacks the skill gets it
    (327 of the 496 club captains after task46; FL27 only gives it to some of its captains, but in this
    file the captaincy is recorded in the gameplan itself, so the skill follows the armband).
  - Heading: players with 3 or more headed goals in the Wyscout rows (2025-26 and 2026-27) who lack the
    skill get it (78 players). Task45's extras already gave Heading to centre-backs with 4+ goals of any
    kind; this is the headed-goals evidence on its own, for every position.
Additive only, at most 10 skills; players already at the cap are skipped and counted. Nothing else
changes. After this task the skill audit is closed: the remaining skill-less players are the ones both
real games also leave without skills (FL27 cards with none, no EA PlayStyles, no elite dribble or
heading figures), and 106 players sit at the 10-skill cap where nothing can be added without removing.
Usage: python3 task47.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import os, sys, collections, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, pack17
import wyscout

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; d = bytearray(pes.d)
def num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0
def names(i): return [P[i]['name']] + ([P[i]['name'].split()[0], P[i]['name'].split()[-1]] if ' ' in P[i]['name'] else [])
clubs = [t for t in pes.teams if pes.isclub(t)]
clubof = {pid: t for t in clubs for pid, _ in pes.squad(t)}
innational = {pid for t in pes.teams if not pes.isclub(t) for pid, _ in pes.squad(t)}
def fake(i): return not P[i]['name'] or P[i]['name'] == P[i]['name'].lower()
scope = [i for i in P if (i in clubof or i not in innational) and not fake(i)]
def tname(t): return pes.teams[t]['name'] if t in pes.teams else ''

captains = []
for t in pes.teams:
    g = pes.plans.get(t); r = pes.rosters.get(t)
    if not g or not r: continue
    c = g.get('captain')
    if c is not None and 0 <= c < len(r) and r[c][0] and r[c][0] in scope:
        captains.append((r[c][0], t))

W = wyscout.load()
mw = wyscout.link(W, [dict(id=i, names=names(i), age=P[i]['age'], height=P[i]['height'],
                            club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i, p in P.items() if not fake(i)])
headed = {}
for i in scope:
    w = mw.get(i)
    if w: headed[i] = sum(num(x['r'].get('Head goals')) for x in w['rows'])

log = collections.Counter(); changed = {}; rep = []
was = {i: dict(P[i]) for i in scope}
def give(i, k, what):
    p = P[i]
    if p['sk%d' % k]: log[what + ': already has it'] += 1; return
    if sum(p['sk%d' % j] for j in range(28)) >= 10: log[what + ': skipped, at 10-skill cap'] += 1; return
    p['sk%d' % k] = 1; log[what] += 1
    rep.append((P[i]['name'], what))
seen = set()
for i, t in captains:
    if i in seen: continue
    seen.add(i); give(i, 25, 'Captaincy (club/national captain): ' + tname(t))
for i in scope:
    if headed.get(i, 0) >= 3: give(i, 6, 'Heading (%d headed goals)' % headed[i])
for i in scope:
    p = P[i]
    if pack17(p) != pack17(was[i]):
        o = pes.P0 + p['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(p); changed[i] = was[i]
open(OUT, 'wb').write(d)

new = P17(OUT); N = new.players
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or player ids changed'
lo = pes.P0 + pes.np * pes.PSZ; assert new.d[:pes.P0] == pes.d[:pes.P0] and new.d[lo:] == pes.d[lo:], 'something outside the player records changed'
for i, p in N.items():
    if i in changed:
        diff = {k for k in p if k != 'raw' and p[k] != changed[i][k]}
        assert diff and diff <= {'sk%d' % k for k in range(28)}, ('unexpected field changed', p['name'], diff)
        assert sum(p['sk%d' % k] for k in range(28)) <= 10, ('cap', p['name'])
    else:
        assert p['raw'] == pes.players[i]['raw'], ('a record outside the rule changed', p['name'])
assert set(changed) <= set(scope)
pickle.dump(dict(rep=rep, log=dict(log)), open(OUT + '.log.pkl', 'wb'))
print('captains in scope:', len(seen), '| players with 3+ headed goals lacking Heading were:', sum(1 for i in scope if headed.get(i, 0) >= 3))
for k, v in sorted(log.items()): print('%-58s %d' % (k, v))
print('players changed:', len(changed))
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
