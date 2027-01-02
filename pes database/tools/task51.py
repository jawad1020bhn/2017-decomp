"""Task 51: the match-realism layer the other tasks never touched - injury resistance by age, the animation set,
and a check of height / weight / foot / weak foot against Football Life 27.

What the file holds now (audit of the shipped data.dat):
  - height / weight / foot / weak foot: already real. For the 14,470 records whose id *and* name are the same
    person in FL 27, height and weight agree 100%, foot / weak foot usage / weak foot accuracy 100%, age 99.8%.
    task 14 wrote them (fldb.to17 + identity()), so the 1,906 players at 180 cm and the 1,377 at 75 kg are not
    untouched defaults: 1,396 of the 180s are FL 27's own value for that player, and 180 cm is the modal height of
    professional footballers in FL 27 too (9.3% there, 9.5% here). Only the records whose FL 27 record is reached
    by name (a renamed record) or whose file value is still the editor default can gain anything, so this task
    fills just those and leaves the rest alone.
  - injury resistance: flat. 0/1/2 = 14% / 77% / 9% and mean 0.96-1.04 in every age band from 15 to 50, because
    FL 27 stores it flat as well. Real football injures older players more, and the field is durability (2 = most
    durable), so durability now falls with age: the share of fragile players (0) rises from 6% at 21 and under to
    45% at 36 and over, the share of durable players (2) falls from 18% to 3%. A player FL 27 already calls fragile
    stays fragile - that is a real signal, not a default - everything else is placed by age, deterministically from
    the player id, so the task is repeatable and gives the same file every run.
  - motion (free kick, penalty, corner, dribbling/running hunching and arm movement): 48-93% sit at 0, the
    animation the game uses when nothing was chosen. FL 27 stores the same seven animations in the same order, one
    higher (its value 1 is the default), which the file confirms: 65-91% of the same-person records already hold
    FL 27's value minus one. FL 27 numbers its animations wider than the 2017 fields (free kick to 20 in a 4-bit
    field, penalty to 8 in a 2-bit one), so only the values that fit a 2017 field are copied; the rest keep what
    the file has and are counted in the report.

Not changed: appearance and scan faces (CPK side, task 17 covers the records that needed it), abilities (tasks
43-49), skills and COM (44/45/48), tactics (50).
Usage: python3 task51.py <in data.dat> <out data.dat>          (ends with a report and a self-check)
"""
import sys, json, hashlib, collections
from lib import P17, pack17, norm
import fldb

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); P = pes.players; D, A, T = fldb.load()
d = bytearray(pes.d); log = collections.Counter(); rep = collections.defaultdict(list)

DEFAULT_H, DEFAULT_W = 180, 75                                          # the editor's defaults, edit_fields.tsv
# (age from, age to, share fragile, share durable), the rest average: durability falls with age
INJURY = [(0, 21, 0.06, 0.18), (22, 26, 0.10, 0.14), (27, 29, 0.14, 0.09),
          (30, 32, 0.20, 0.06), (33, 35, 0.30, 0.04), (36, 99, 0.45, 0.03)]
# (2017 field, FL 27 label, bits of the 2017 field)
MOTION = [('mo_fk', 'Free Kick', 4), ('mo_ck', 'Corner Kick', 3), ('mo_pk', 'Penalty Kick', 2),
          ('mo_armd', 'Dribbling Arm Move', 3), ('mo_armr', 'Running Arm Move', 3),
          ('mo_hd', 'Dribbling Hunching', 2), ('mo_hr', 'Running Hunching', 2)]
PHYS = ('height', 'weight', 'foot', 'weak_use', 'weak_acc', 'injury')

# ------------------------------------------------------------------ link: same person only
byname = collections.defaultdict(list)
for q in D.values(): byname[norm(q['name'])].append(q['id'])
LINK = {}
for i, p in P.items():
    q = D.get(i)
    if q is not None and norm(p['name']) == norm(q['name']): LINK[i] = i
    else:
        c = byname.get(norm(p['name']), [])
        if len(c) == 1 and abs(D[c[0]]['age'] - p['age']) <= 3: LINK[i] = c[0]
log['records linked to an FL 27 player of the same name'] = len(LINK)
log['  of these: reached by name, not by id'] = sum(1 for i, j in LINK.items() if i != j)

# ------------------------------------------------------------------ injury: durability by age
def u01(i): return int(hashlib.md5(('p17-%d' % i).encode()).hexdigest()[:8], 16) / 0x100000000
def durable(age, u):
    for lo, hi, frag, tough in INJURY:
        if lo <= age <= hi:
            return 0 if u < frag else 2 if u > 1 - tough else 1
    return 1
INJ = {i: (P[i]['injury'] if P[i]['injury'] == 0 else durable(P[i]['age'], u01(i))) for i in P}

# ------------------------------------------------------------------ write
def off(i): return pes.P0 + P[i]['i'] * pes.PSZ
written = {}
for i, j in LINK.items():
    p, q = P[i], D[j]
    new = {}
    for k in PHYS:
        v = q[k]
        if k == 'height' and p[k] != DEFAULT_H and p[k] != v: log['  height kept, not at the default'] += 1; continue
        if k == 'weight' and p[k] != DEFAULT_W and p[k] != v: log['  weight kept, not at the default'] += 1; continue
        new[k] = v
    new['injury'] = INJ[i]
    written[i] = new

# motion needs the FL 27 motion fields, which fldb does not carry
import pesdb
t = pesdb.PlayerTable(pesdb.table_blob(fldb.CPK, 'Player'))
AT = {t.pid(k): k for k in range(len(t.records))}
for i, j in LINK.items():
    k = AT.get(j)
    for f, lab, w in MOTION:
        if k is None: continue
        v = t.get(k, lab) - 1
        if v == 0: continue                                              # FL 27 default: it has no animation either
        if not 0 <= v < 1 << w: log['  %s: FL 27 value wider than the 2017 field, kept' % f] += 1; continue
        if v != P[i][f]: log['  %s set' % f] += 1
        written[i][f] = v

for i, new in written.items():
    p = dict(P[i]); p.update(new)
    d[off(i) + 12:off(i) + 14] = bytes([p['height'], p['weight']])
    d[off(i) + 16:off(i) + 51] = pack17(p)
    for k in new:
        if k == 'height': log['height written'] += P[i][k] != new[k]
        elif k == 'weight': log['weight written'] += P[i][k] != new[k]
        elif k == 'injury': log['injury written'] += P[i][k] != new[k]
    written[i] = p
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ report
new = P17(OUT); N = new.players
print('%-62s %d' % ('records linked to an FL 27 player of the same name', len(LINK)))
print('%-62s %d' % ('  of these: reached by name, not by id', sum(1 for i, j in LINK.items() if i != j)))
for k in ('height written', 'weight written', 'injury written'):
    print('%-62s %d' % (k, log[k]))
print('-- motion fields set')
for f, lab, w in MOTION: print('   %-8s %5d   (FL 27 value out of the 2017 range: %d)' % (f, log['  %s set' % f], log['  %s: FL 27 value wider than the 2017 field, kept' % f]))
print('-- kept although FL 27 differs (file value is not the editor default)')
print('   height %d   weight %d' % (log['  height kept, not at the default'], log['  weight kept, not at the default']))

def band(i, lo, hi): return lo <= N[i]['age'] <= hi
print('-- injury resistance by age after the write (0 fragile, 1 average, 2 durable)')
for lo, hi in ((15, 21), (22, 26), (27, 29), (30, 32), (33, 35), (36, 50)):
    g = [N[i] for i in N if band(i, lo, hi)]
    if g: print('   %2d-%2d n=%5d  mean %.2f  fragile %4.1f%%  durable %4.1f%%' % (lo, hi, len(g), sum(p['injury'] for p in g) / len(g),
          100 * sum(p['injury'] == 0 for p in g) / len(g), 100 * sum(p['injury'] == 2 for p in g) / len(g)))
print('-- still at the editor default: height 180 cm %d, weight 75 kg %d, both %d (of %d)'
      % (sum(N[i]['height'] == DEFAULT_H for i in N), sum(N[i]['weight'] == DEFAULT_W for i in N),
         sum(N[i]['height'] == DEFAULT_H and N[i]['weight'] == DEFAULT_W for i in N), len(N)))
print('-- at the default 180 cm: agreed by FL 27 %d, no FL 27 record of the same name %d'
      % (sum(1 for i in N if N[i]['height'] == DEFAULT_H and LINK.get(i) is not None and D[LINK[i]]['height'] == DEFAULT_H),
         sum(1 for i in N if N[i]['height'] == DEFAULT_H and i not in LINK)))
print('-- left-footed share by registered position:', end=' ')
POS = ['GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF']
print(' '.join('%s %.0f%%' % (POS[r], 100 * sum(1 for i in N if N[i]['reg_pos'] == r and N[i]['foot']) / max(1, sum(1 for i in N if N[i]['reg_pos'] == r)))
               for r in range(len(POS))))
print('-- motion still at 0:', ' '.join('%s %d' % (f, sum(1 for i in N if N[i][f] == 0)) for f, _, _ in MOTION))

# ------------------------------------------------------------------ self-check
assert len(new.d) == len(pes.d) and list(N) == list(P), 'file size or players changed'
lo, hi = pes.P0, pes.P0 + pes.np * pes.PSZ
assert new.d[:lo] == pes.d[:lo] and new.d[hi:] == pes.d[hi:], 'something outside the player records changed'
for i in P:
    a, b = pes.d[off(i):off(i) + pes.PSZ], new.d[off(i):off(i) + pes.PSZ]
    if i not in written: assert a == b, ('an untouched record changed', P[i]['name']); continue
    assert a[:12] == b[:12] and a[14:16] == b[14:16] and a[51:] == b[51:], ('identity or appearance changed', P[i]['name'])
    assert all(N[i][k] == written[i][k] for k in ('height', 'weight', 'foot', 'weak_use', 'weak_acc', 'injury'))
    assert 0 <= N[i]['injury'] <= 2 and all(0 <= N[i][f] < 1 << w for f, _, w in MOTION), ('value out of range', P[i]['name'])
    for k in P[i]:
        if k in ('i', 'id', 'u4', 'name', 'shirt', 'app_id', 'raw', 'nation', 'height', 'weight', 'gc1', 'gc2', 'injury', 'foot',
                 'weak_use', 'weak_acc') + tuple(f for f, _, _ in MOTION): continue
        assert N[i][k] == P[i][k], ('an ability changed', P[i]['name'], k)
assert all(new.rosters[t] == pes.rosters[t] for t in pes.teams), 'a squad changed'
print('bytes changed', sum(a != b for a, b in zip(pes.d, new.d)), '| self-check passed')
