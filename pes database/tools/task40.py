"""Task 40: formations of the clubs that changed manager after 12 November 2026. On the output of task39.
Preset 1 only (all three forms), as task18: other presets, line-ups and settings untouched; a starter who is
not rated A for his new role is raised to A. Evidence is the confirmed December line-ups:
  Manchester United (Pochettino, task37): 4-2-3-1 at Arsenal, 20 Dec 2026. The file has a single pivot
    (slider CMF Tielemans ahead of DMF Mainoo); Tielemans is already A at DMF, so one role byte changes.
  1. FC Union Berlin (Thorup): 3-5-2 against Hoffenheim, 20 Dec 2026. The file is a 4-4-2 with every
    form identical; the new slots and coordinates are OGC Nice's 3-5-2 preset, already in this file.
    Trimmel (CB) and Jeong (CMF) are raised to A.
  Stade Rennais (Regragui): 4-3-3 on his debut at Sable, 20 Dec 2026 (sports.fr). The file has an AMF
    between two CMFs; Szymanski becomes the third CMF, already A there.
  RC Strasbourg (Matos): 4-2-3-1 against Lorient (5 Dec) and Oberlauterbach (18 Dec). The file has a CMF
    where the AMF stands; El Mourabet is raised to A at AMF.
Left alone: Crystal Palace already play Frank's 3-4-2-1 in the file; Le Havre already have a back three
and the reports of their shape conflict (back four at Lens per TopMercato, 3-5-2 per WhoScored);
Elche, Malaga and Ipswich have interim/caretaker managers or no published shape. A minutes-based audit
of all 496 clubs (Wyscout primary positions of each club's eleven most-used players) disagrees with the
file for 460 clubs, mostly through rotation, so it is not evidence enough to rewrite a formation.
Usage: python3 task40.py <in data.dat> <out data.dat>          (ends with a self-check of the written file)
"""
import sys
from lib import P17, POS, pack17

SRC, OUT = sys.argv[1:3]
# team id -> {slot: (role, (depth, width))}; (None, coord) keeps the role, (role, None) keeps the spot
EDIT = {
    100: {5: ('DMF', None)},  # Manchester United: second pivot beside Mainoo
    4140: {1: ('CB', (11, 52)), 2: ('CB', (11, 72)), 3: ('CB', (11, 32)), 4: ('LMF', (25, 12)),
           5: ('RMF', (25, 92)), 6: ('DMF', (21, 68)), 7: ('CMF', (23, 36)), 8: ('AMF', (31, 52))},
    218: {7: ('CMF', (25, 52))},  # Stade Rennais: third central midfielder
    4213: {7: ('AMF', (31, 52))},  # RC Strasbourg: the man behind the striker
}
pes = P17(SRC); d = bytearray(pes.d); P = pes.players
tname = lambda t: pes.teams[t]['name']
def plan_off(t): return pes.G0 + pes.teams[t]['i'] * pes.GSZ
def put(pid):
    o = pes.P0 + P[pid]['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(P[pid])
raised = {}; report = []
for t, slots in EDIT.items():
    g = pes.plans[t]; f0 = g['presets'][0]['forms'][0]
    assert all(g['presets'][0]['forms'][j]['pos'] == f0['pos'] and g['presets'][0]['forms'][j]['yx'] == f0['yx']
               for j in (1, 2)), ('preset 1 forms differ', tname(t))
    want = [POS[x] for x in f0['pos']]
    line = []
    for k, (role, spot) in sorted(slots.items()):
        want[k] = role
        pid = pes.rosters[t][g['xi'][k]][0]
        if P[pid]['pp_' + role] != 2:
            P[pid]['pp_' + role] = 2; put(pid); raised[pid] = role
        line.append('%s %s->%s' % (P[pid]['name'], POS[f0['pos'][k]], role))
    for k, (role, spot) in slots.items():
        y, x = spot if spot else f0['yx'][k]
        for j in range(3):
            o = plan_off(t) + 4 + j * 33
            d[o + k] = POS.index(role); d[o + 11 + 2 * k] = y; d[o + 12 + 2 * k] = x
    report.append('%s (%d): %s' % (tname(t), t, '; '.join(line)))
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); mask = bytearray(len(d))
for t in EDIT:
    o = plan_off(t) + 4; mask[o:o + 99] = b'\1' * 99  # the three forms of preset 1
for pid in raised:
    o = pes.P0 + P[pid]['i'] * pes.PSZ; mask[o + 16:o + 51] = b'\1' * 35
assert len(new.d) == len(d) and all(m or a == b for m, a, b in zip(mask, new.d, pes.d)), 'bytes changed outside the four presets / raised players'
assert new.rosters == pes.rosters and new.teams.keys() == pes.teams.keys(), 'squads or teams changed'
for pid in raised:
    a, b = pes.players[pid], new.players[pid]
    assert all(a[k] == b[k] for k in a if k not in ('raw', 'pp_' + raised[pid])) and b['pp_' + raised[pid]] == 2, ('raised player', a['name'])
for i in P:
    if i not in raised: assert pes.d[pes.P0 + P[i]['i'] * pes.PSZ: pes.P0 + (P[i]['i'] + 1) * pes.PSZ] == new.d[pes.P0 + P[i]['i'] * pes.PSZ: pes.P0 + (P[i]['i'] + 1) * pes.PSZ], ('player changed', P[i]['name'])
for t in new.teams:
    a, b = pes.plans[t], new.plans[t]
    if t not in EDIT:
        assert a['raw'] == b['raw'], ('plan changed', tname(t)); continue
    assert a['raw'][:4] == b['raw'][:4] and a['raw'][4 + 99:] == b['raw'][4 + 99:], ('preset 2/3, line-up or settings changed', tname(t))
    for j in range(3):
        fa, fb = a['presets'][0]['forms'][j], b['presets'][0]['forms'][j]
        for k in range(11):
            if k in EDIT[t]:
                role, spot = EDIT[t][k]
                assert POS[fb['pos'][k]] == role and fb['yx'][k] == (spot or fa['yx'][k]), (tname(t), k)
                assert new.players[new.rosters[t][b['xi'][k]][0]]['pp_' + role] == 2, (tname(t), k)
            else:
                assert fa['pos'][k] == fb['pos'][k] and fa['yx'][k] == fb['yx'][k], (tname(t), k)
print('\n'.join(report))
print('raised to A: %s' % ', '.join('%s (%s)' % (pes.players[i]['name'], r) for i, r in sorted(raised.items())))
print('self-check passed: %d bytes changed, all inside preset 1 of the four clubs or the raised players' % sum(a != b for a, b in zip(new.d, pes.d)))
