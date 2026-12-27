"""Task 37: club managers as of 26 December 2026 (table `NAMED`: team id, club, manager, nationality code).
On the current file (the output of task36). Sources: club/league announcements reported November-December 2026 -
Manchester United (Carrick sacked 12 Nov, Pochettino appointed 18 Nov), Crystal Palace (Sage sacked 12 Nov,
Frank appointed 16 Nov), Rennes (Haise sacked 27 Nov, Regragui appointed 14 Dec), Strasbourg (Matos, 18 Nov),
Le Havre (Ismael appointed 12 Nov, replacing the interim Karam of task24), Elche (Anselmi sacked 6 Dec,
Contreras interim), Malaga (Funes sacked 10 Dec, Francis Bravo interim), Union Berlin (Lustrinelli sacked
28 Nov, Thorup appointed 30 Nov per the club statement via Reuters; a report naming Digard was not followed),
Ipswich (O'Neil sacked 20 Dec, Aluko interim from 26 Dec; no permanent successor announced).
Name and nationality are written into the club's manager record, as task24, and the manager edited flag
(bit 0 of byte 8) is set here, as task36 had to do afterwards for task24.
Usage: python3 task37.py <in data.dat> <out data.dat>          (ends with a self-check of the written file)
"""
import sys, struct
from lib import P17, u32

SRC, OUT = sys.argv[1:3]
ARG, DEN, MAR, POR, FRA, ESP, NGA = 144, 203, 76, 228, 208, 236, 80
NAMED = [
    (100, 'Manchester United', 'Mauricio Pochettino', ARG),
    (382, 'Crystal Palace', 'Thomas Frank', DEN),
    (218, 'Rennais', 'Walid Regragui', MAR),
    (4213, 'Strasbourg', 'Vitor Matos', POR),
    (413, 'Havre', 'Valérien Ismaël', FRA),
    (361, 'Elche', 'Pepe Contreras', ESP),
    (260, 'Málaga', 'Francis Bravo', ESP),
    (4140, 'Union Berlin', 'Jess Thorup', DEN),
    (386, 'Ipswich', 'Sone Aluko', NGA),
]

pes = P17(SRC); d = bytearray(pes.d); rep = []
assert len({t for t, *_ in NAMED}) == len(NAMED)
for t, club, name, nat in NAMED:
    X = pes.teams[t]; assert club in X['name'] and pes.isclub(t), (t, X['name'])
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
for club, old, name in rep:
    print(f'{club:32} {old} -> {name}')
print(f'self-check passed: {len(rep)} managers changed, {sum(a != b for a, b in zip(new.d, pes.d))} bytes')
