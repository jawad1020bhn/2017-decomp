"""Task 39: the confirmed moves known on 26 December 2026. On the output of task38. No rating changes.
  Richarlison: Tottenham Hotspur -> Trabzonspor, announced 24 Dec 2026, joining 1 Jan 2027 (31/32 squads;
    the weakest reserve of Trabzonspor is released, as task28. His new number is not in the announcement:
    the lowest free from 12, as task31.)
  Vancouver Whitecaps year-end roster update, 21 Dec 2026: Laborda out of contract and four squad members
    whose options were declined (Veselinovic, Adekugbe, Djordjevic; Bovalina and Pierre are already free
    in the file) become free agents. The best reserve centre-back steps into Laborda's starting slot.
  Djylian N'Guessan joining Liverpool on loan at Brest changes nothing: the loan club is where he stands.
Roster slots only; game plans (identity xi/bench since task15) keep their slot indices, so a moved player
may only leave or take a slot that no taker, join or captain reference points at.
Usage: python3 task39.py <in data.dat> <out data.dat>          (ends with a self-check of the written file)
"""
import sys, struct
from lib import P17, POS, u32
import rate

SRC, OUT = sys.argv[1:3]
SPURS, TRABZON, VANCOUVER = 179, 1945, 4166
pes = P17(SRC); d = bytearray(pes.d); P = pes.players
R = {t: [list(x) for x in pes.rosters[t]] for t in (SPURS, TRABZON, VANCOUVER)}
def byname(name):
    hit = [i for i, p in P.items() if p['name'] == name]; assert len(hit) == 1, (name, hit); return hit[0]
def refs(t):
    g = pes.plans[t]; return {x for x in g['takers'] + g['join'] + [g['captain']] if x < 32}
def slot(t, pid):
    k = [i for i, (p, _) in enumerate(R[t]) if p == pid]; assert len(k) == 1, (t, pid, k); return k[0]
def last(t): return max(i for i, (p, _) in enumerate(R[t]) if p)
def compact(t, pid):
    """pid leaves; the last occupied slot takes his (his shirt number stays with him)."""
    k, m = slot(t, pid), last(t); assert k not in refs(t) and (k == m or m not in refs(t)), ('plan ref', t, pid)
    R[t][k] = R[t][m]; R[t][m] = [0, 0]; return k
def swap(t, a, b):
    ka, kb = slot(t, a), slot(t, b); assert ka not in refs(t) and kb not in refs(t), ('plan ref', t, a, b)
    R[t][ka], R[t][kb] = R[t][kb], R[t][ka]

rich = byname('Richarlison'); assert slot(SPURS, rich) >= 11
exits = [byname(n) for n in ('Ranko Veselinović', 'Sam Adekugbe', 'Nikola Djordjevic')]
laborda = byname('Mathías Laborda')
for pid in sorted(exits, key=lambda i: -slot(VANCOUVER, i)):
    compact(VANCOUVER, pid)
# Bovalina and Pierre (options declined too) are in no squad already: nothing to do, checked below.
bench_cb = max((p for p, _ in R[VANCOUVER][11:] if p and POS[P[p]['reg_pos']] == 'CB'), key=lambda i: rate.overall(P[i]))
swap(VANCOUVER, laborda, bench_cb); compact(VANCOUVER, laborda)
compact(SPURS, rich)
released = min((p for p, _ in R[TRABZON][11:] if p), key=lambda i: (rate.overall(P[i]), slot(TRABZON, i)))
compact(TRABZON, released)
used = {n for _, n in R[TRABZON] if n}; num = next(n for n in range(12, 100) if n not in used)
R[TRABZON][last(TRABZON) + 1] = [rich, num]
for t in (SPURS, TRABZON, VANCOUVER):
    o = pes.R0 + pes.teams[t]['i'] * pes.RSZ; assert u32(d, o) == t
    for k, (pid, n) in enumerate(R[t]):
        struct.pack_into('<I', d, o + 4 + 4 * k, pid); d[o + 132 + k] = n
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); mask = bytearray(len(d))
for t in (SPURS, TRABZON, VANCOUVER):
    o = pes.R0 + pes.teams[t]['i'] * pes.RSZ; mask[o:o + pes.RSZ] = b'\1' * pes.RSZ
    assert new.plans[t]['raw'] == pes.plans[t]['raw'], ('plan changed', t)
assert len(new.d) == len(d) and all(m or a == b for m, a, b in zip(mask, new.d, pes.d)), 'bytes changed outside the three rosters'
clubs = [t for t in new.teams if new.isclub(t)]
seen = {}
for t in clubs:
    for pid, _ in new.squad(t):
        assert pid not in seen, ('twice in club squads', pid); seen[pid] = t
innational = {pid for t in new.teams if not new.isclub(t) for pid, _ in new.squad(t)}
free = lambda i: i not in seen and i not in innational
assert [t for t in clubs if rich in [p for p, _ in new.squad(t)]] == [TRABZON]
assert dict(new.squad(TRABZON))[rich] == num and free(released)
assert all(free(i) for i in exits + [laborda])
assert all(len(new.squad(t)) == n for t, n in ((SPURS, 31), (TRABZON, 32), (VANCOUVER, 24)))
for t in (SPURS, TRABZON, VANCOUVER):
    nums = [n for _, n in new.squad(t)]; assert len(nums) == len(set(nums)), ('number twice', t)
gk = lambda t: sum(1 for p, _ in new.squad(t) if POS[new.players[p]['reg_pos']] == 'GK')
assert gk(TRABZON) >= 2 and gk(VANCOUVER) >= 2
print('Richarlison: Tottenham -> Trabzonspor #%d | released %s (%d)' % (num, P[released]['name'], rate.overall(P[released])))
print('Vancouver free agents: %s | Laborda replaced by %s' % (', '.join(P[i]['name'] for i in exits + [laborda]), P[bench_cb]['name']))
print('self-check passed: %d bytes changed, all inside the three roster blocks' % sum(a != b for a, b in zip(new.d, pes.d)))
