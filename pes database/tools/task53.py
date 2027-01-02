"""Task 53: the top of the rating scale, audited and compressed.

The problem. Every task from 43 on was raise-only, and the last one (52) put 41 under-21 players on the real market
ladder, so the top of the file drifted up: Lamine Yamal (19) stands at 94, level with Pelé and above every legend
but three, Désiré Doué (21) at 91, and 13 current players plus 8 classic-team legends share 90-94. Stock PES 2017
reserves 90+ for a handful of world stars, and the classic teams own the 93-97 tier.

The rule. Classic teams are the legends' tier and are not touched (Zidane 95, Maradona 97, Platini 97, Pelé 94 stay
where the file has them). Every other player is a current one - clubs, national teams, free agents - and gets:
  - a hard cap of 92: no current player above the best two of them (the user's "current stars 88-92");
  - a compression of the 88+ tail: new = 88 + round((old - 88) * 0.6), so 94 -> 92, 92 -> 90, 91 -> 90, 90 -> 89,
    89 -> 89, 88 -> 88. The order of the tail is kept (ties stay ties) and nothing below 88 moves.
That leaves the current pyramid at 92 x1, 90 x3, 89 x14, 88 x30 and pushes every under-21 back under the 90 line,
including Doué, which is what task52's own cap (85 for a raise) implies.

Abilities move with rate.retarget, which walks the abilities that count at the registered position until the game's
own formula gives the target. Nothing else in the record changes: age, positions, squad, appearance, skills.
This is the first pass that lowers ratings; it is deliberate - a scale correction, not a form update.
Usage: python3 task53.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import sys, collections
from lib import P17, pack17, POS
import rate

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players
d = bytearray(pes.d)
SQ = {t: [pid for pid, n in r if pid] for t, r in pes.rosters.items()}
team = {i: pes.teams[t]['name'] for t, v in SQ.items() for i in v}
CAP, FLOOR, K = 92, 88, 0.6
def classic(i): return 'lassic' in team.get(i, '')
def scale(o): return CAP if o > CAP else (o if o < FLOOR else FLOOR + int(round((o - FLOOR) * K)))
def off(i): return pes.P0 + P[i]['i'] * pes.PSZ

before = collections.Counter(); after = collections.Counter(); done = {}; skip = collections.Counter()
for i, p in P.items():
    old = rate.overall(p, p['reg_pos'])
    if old >= 88 and not classic(i): before[old] += 1
    if classic(i) or old < FLOOR:
        continue
    want = scale(old)
    if want >= old: continue
    q = dict(p)
    if not rate.retarget(q, want): skip['retarget failed'] += 1; continue
    done[i] = (old, rate.overall(q, q['reg_pos']))
    d[off(i) + 16:off(i) + 51] = pack17(q)
open(OUT, 'wb').write(d)

new = P17(OUT); N = new.players
print('current players at 88 or above before:', sum(before.values()), '| lowered:', len(done), '| failed:', skip['retarget failed'])
for i, (a, b) in sorted(done.items(), key=lambda x: -x[1][0]):
    print('   %-26s %2d %-4s %3d -> %3d   %s' % (N[i]['name'], N[i]['age'], POS[N[i]['reg_pos']], a, b, team.get(i, 'free agent')))
for i in N:
    if not classic(i) and rate.overall(N[i], N[i]['reg_pos']) >= 88: after[rate.overall(N[i], N[i]['reg_pos'])] += 1
print('-- current players by overall, before -> after')
for o in sorted(set(before) | set(after), reverse=True):
    print('   %3d: %3d -> %3d' % (o, before[o], after[o]))
print('-- legends untouched:', sum(1 for i in N if classic(i) and rate.overall(N[i], N[i]['reg_pos']) >= 88),
      'at 88 or above, top', max(rate.overall(N[i], N[i]['reg_pos']) for i in N if classic(i)))

assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or players changed'
lo, hi = pes.P0, pes.P0 + pes.np * pes.PSZ
assert new.d[:lo] == pes.d[:lo] and new.d[hi:] == pes.d[hi:], 'something outside the player records changed'
for i in P:
    a, b = pes.d[off(i):off(i) + pes.PSZ], new.d[off(i):off(i) + pes.PSZ]
    if i not in done: assert a == b, ('an untouched record changed', P[i]['name']); continue
    assert a[:16] == b[:16] and a[51:] == b[51:], ('identity, age or appearance changed', P[i]['name'])
    assert rate.overall(N[i], N[i]['reg_pos']) == done[i][1] <= CAP
    for k in P[i]:
        if k in ('raw', 'i', 'id', 'u4', 'name', 'shirt', 'app_id', 'nation', 'height', 'weight', 'gc1', 'gc2', 'base_copy') or k in (
                'atk', 'ball_ctrl', 'drib', 'lowpass', 'loftpass', 'finish', 'place_kick', 'swerve', 'header', 'def', 'ball_win',
                'kick_pwr', 'speed', 'exp_pwr', 'body_ctrl', 'phys', 'jump', 'gk', 'catching', 'clearing', 'reflex', 'cover', 'stamina'): continue
        assert N[i][k] == P[i][k], ('something other than an ability changed', P[i]['name'], k)
assert all(new.rosters[t] == pes.rosters[t] for t in pes.teams), 'a squad changed'
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
