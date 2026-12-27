"""Task 38: national-team managers as of 26 December 2026 (table `NAMED`: team id, team, manager, nationality code).
On the output of task37. Source: FIFA, "How new coaches have fared since the World Cup" (24 Dec 2026) - the
post-World-Cup appointments it lists whose manager in the file still differs - plus U.S. Soccer's appointment
of Roberto Martinez on 21 Dec 2026 (after the interim Cherundolo camp FIFA describes), and Croatia's
reappointment of Bilic on 13 July 2026. France (Zidane), Germany (Klopp), Portugal (Jesus) and Ecuador
(Gallardo) already have the new man in the file and are not listed.
Name and nationality are written into the team's manager record and the edited flag is set, as task37.
National squads are not touched. Usage: python3 task38.py <in data.dat> <out data.dat>  (ends with a self-check)
"""
import sys, struct
from lib import P17, u32

SRC, OUT = sys.argv[1:3]
ESP, BEL, NED, CRO, TUR, ALG, CPV, FRA, RSA, TUN, EGY, SWE, MAR, MEX, URU = 236, 197, 224, 200, 190, 44, 51, 208, 87, 92, 58, 237, 76, 124, 152
NAMED = [
    (10, 'Netherlands', 'Xavi Hernández', ESP),
    (9, 'Belgium', 'Mark van Bommel', NED),
    (3, 'Scotland', 'Sébastien Pocognoli', BEL),
    (13, 'Czechia', 'Santi Denia', ESP),
    (24, 'Croatia', 'Slaven Bilić', CRO),
    (29, 'Türkiye', 'Sergen Yalçın', TUR),
    (1040, 'Algeria', 'Ibrahim Hamdani', ALG),
    (1046, 'Cabo Verde', 'Humberto Bettencourt', CPV),
    (1051, "Côte d'Ivoire", 'Hervé Renard', FRA),
    (38, 'Senegal', 'Patrick Vieira', FRA),
    (37, 'South Africa', 'Pitso Mosimane', RSA),
    (33, 'Tunisia', 'Mouin Chaabani', TUN),
    (34, 'Egypt', 'Ali Maher', EGY),
    (1058, 'Ghana', 'Kim Lars Björkegren', SWE),
    (1011, 'Jordan', 'Badou Zaki', MAR),
    (53, 'Korea Republic', 'Robert Moreno', ESP),
    (49, 'Uruguay', 'Diego Forlán', URU),
    (40, 'Mexico', 'Rafael Márquez', MEX),
    (6166, 'Haiti', 'David Badia', ESP),
    (39, 'United States', 'Roberto Martínez', ESP),
]

pes = P17(SRC); d = bytearray(pes.d); rep = []
assert len({t for t, *_ in NAMED}) == len(NAMED)
for t, team, name, nat in NAMED:
    X = pes.teams[t]; assert team in X['name'] and not pes.isclub(t), (t, X['name'])
    m = pes.managers[u32(X['raw'], 4)]; o = pes.M0 + m['i'] * 88; b = name.encode('utf8')
    n = max(len(b), len(m['name'].encode('utf8'))) + 1; assert n <= 60
    struct.pack_into('<H', d, o + 4, nat); d[o + 9:o + 9 + n] = b.ljust(n, b'\0'); d[o + 8] |= 1
    if (m['name'], m['nat']) != (name, nat): rep.append((X['name'], m['name'], name))
open(OUT, 'wb').write(d)

# ------------------------------------------------------------------ self-check on the written file
new = P17(OUT); want = {t: (name, nat) for t, _, name, nat in NAMED}; mine = set()
for t, (name, nat) in want.items():
    m = new.managers[u32(new.teams[t]['raw'], 4)]; mine.add(m['i'])
    assert (m['name'], m['nat']) == (name, nat), (t, m)
    assert new.d[pes.M0 + m['i'] * 88 + 8] & 1, ('edited flag', t)
assert len(mine) == len(NAMED)
lo, hi = pes.M0, pes.M0 + 88 * (max(m['i'] for m in pes.managers.values()) + 1)
assert len(new.d) == len(pes.d) and new.d[:lo] == pes.d[:lo] and new.d[hi:] == pes.d[hi:]
for i in range((hi - lo) // 88):
    o = lo + i * 88; assert i in mine or new.d[o:o + 88] == pes.d[o:o + 88], i
for team, old, name in rep:
    print(f'{team:32} {old} -> {name}')
print(f'self-check passed: {len(rep)} managers changed, {sum(a != b for a, b in zip(new.d, pes.d))} bytes')
