"""Task 43: re-rate every matched player from FC 27 / Football Life 27. On the output of task41.
Sources ($PES_WORK/src, see rate.py/fldb.py): EA FC 27 overall ratings (mouhbnms/football-player-scouting
snapshot, heights joined from the FL 27 cards), the FL 27 database for the stat lines (choepd's
data_s26271.cpk with the v1.2 name lists - the full data_s26272 cpk is a release asset this sandbox
cannot download), and SoFIFA's FC 27 roster of 3 December 2026 for the overall overrides and the
potentials below (top-by-potential table and the wonderkids guide built on it).
For each club or free-agent player matched (rate.match_cards, the task15 matcher):
  - FL 27 matched: the FL 27 stat line (fldb.to17, fixed=True) replaces the current abilities, then
    retarget() shifts it to the target overall (task11-15's method).
  - target: the EA FC 27 overall when EA-matched, overridden by SoFIFA's 3 Dec overall for the 45
    players tabulated there; else the FL 27 estimate (rate.est_table calibrated here on doubly matched
    players over 23, as task15), moved at most 5 points from the current overall (task14's clamp).
  - an EA match more than 7 points from the current overall is distrusted unless the FL 27 estimate
    agrees within 4 or the EA club is the file player's club - the namesakes it catches are real
    (the Flamengo Danilo matched to an Austrian Danilo at 67).
  - potentials: PES 2017's record has no potential/growth field (the 280-bit layout of lib.F17, the
    4ccEditor and pesforge field lists contain none; Master League growth follows age curves from the
    current stats), so a verified EA potential is encoded as a bounded trajectory bonus on the target:
    at most +4, one point per three of potential-above-overall gap, age 23 or under, from the SoFIFA
    tables named above (POT_ID by EA id, POT by name).
Everything else about the player is preserved byte for byte: registered position, position ratings
(task40/41 raises included), play style, skills, comic styles, foot, form, age, edited flags.
National-team-only records, legends with made-up names and unmatched players are untouched.
Usage: PES_WORK=<dir> python3 task43.py <in data.dat> <out data.dat>   (ends with a self-check)
"""
import sys, os, csv, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import P17, POS, STATS17, pack17, norm
import rate, fldb

SOFIFA_OVR = {239085: 91, 231747: 91, 277643: 90, 255253: 90, 252371: 90, 251854: 90, 247827: 90, 233419: 90,
              231866: 90, 231443: 90, 202126: 90, 192119: 90, 256196: 89, 252145: 89, 247635: 89, 232580: 89,
              158023: 89, 272834: 88, 243715: 88, 241084: 88, 238794: 88, 235212: 88, 234378: 88, 230621: 88,
              229558: 88, 220901: 88, 212622: 88, 212198: 88, 203376: 88, 271421: 87, 247819: 87, 246669: 87,
              239053: 87, 235073: 87, 231478: 87, 226271: 87, 224232: 87, 215698: 87, 212831: 87, 209331: 87,
              207865: 87, 200389: 87, 278046: 86, 259532: 86, 256790: 86}
POT_ID = {277643: (90, 95), 252371: (90, 93), 251854: (90, 93), 271421: (87, 93), 272834: (88, 92),
          278046: (86, 91), 256790: (86, 90)}
POT = {'Lamine Yamal': (90, 95), 'Désiré Doué': (87, 93), 'João Neves': (88, 92), 'Pau Cubarsí': (86, 91),
       'Arda Güler': (85, 90), 'Yan Diomande': (84, 90), 'Estêvão': (80, 90), 'Kenan Yıldız': (84, 89),
       'Nico Paz': (84, 89), 'Warren Zaïre-Emery': (83, 89), 'Luka Vušković': (82, 89), 'Victor Froholdt': (82, 88),
       'Ibrahim Maza': (82, 88), 'Ayyoub Bouaddi': (80, 88), 'Eli Junior Kroupi': (80, 88), 'Antonio Nusa': (80, 88),
       'Endrick': (79, 88), 'Rayan': (79, 88), 'Gianluca Prestianni': (78, 88), 'Nicolò Tresoldi': (78, 88),
       'Geovany Quenda': (76, 88), 'Givairo Read': (77, 88), 'Oskar Pietuszewski': (74, 88), 'Marc Bernal': (78, 88),
       'Robin Risser': (81, 87), 'Dennis Seimen': (73, 87), 'Mike Penders': (78, 86), 'Joaquin Seys': (76, 88),
       'Finn Jeltsch': (75, 87), 'Lewis Hall': (83, 87), 'Myles Lewis-Skelly': (79, 87), 'Joane Gadou': (75, 88),
       'Dean Huijsen': (82, 87), 'Rodrigo Mora': (77, 88), 'Rio Ngumoha': (76, 88), 'Lennart Karl': (77, 88),
       'Alan Alcaraz': (60, 87), 'Daniel Banjaqui': (65, 87), 'Francesco Camarda': (66, 87), 'Mathis Albert': (67, 88),
       'Kennet Eichhorn': (68, 88), 'Abdellah Ouazane': (69, 88), 'Cavan Sullivan': (69, 88), 'Nathan De Cat': (71, 88),
       'Francis Onyeka': (71, 88), 'Christ Inao Oulaï': (72, 87)}
POTN = {norm(k): v for k, v in POT.items()}

SRC, OUT = sys.argv[1:3]
pes = P17(SRC); d = bytearray(pes.d); P = pes.players
tname = lambda t: pes.teams[t]['name']
def put(i):
    o = pes.P0 + P[i]['i'] * pes.PSZ; d[o + 16:o + 51] = pack17(P[i])
# ---------------------------------------------------------------- sources
D, A, T = fldb.load()
flteam = {}
for tid_, sq in A.items():
    for pid, _ in sq: flteam.setdefault(pid, []).append(T.get(tid_, ''))
hmap = collections.defaultdict(collections.Counter)
for q in D.values():
    t = rate.toks(q['name'])
    if t: hmap[(t[-1], t[0][0], q['age'])][q['height']] += 1
def flheight(name, age):
    t = rate.toks(name)
    if not t: return 0
    for a in (age, age - 1, age + 1):
        c = hmap.get((t[-1], t[0][0], a))
        if c: return c.most_common(1)[0][0]
    return 0
EA = []
for r in csv.DictReader(open(fldb.W + 'src/mouhbnms_football-player-scouting/Data/players.csv', encoding='utf-8-sig')):
    if not r['gender'].startswith('Men'): continue
    y, m, dd = map(int, r['birthdate'].split('-')); age = 2026 - y - ((12, 31) < (m, dd))
    full = (r['first_name'] + ' ' + r['last_name']).strip(); eid = int(r['player_id'])
    EA.append(dict(id=str(eid), name=full, short=r['common_name'] or full,
                   ovr=SOFIFA_OVR.get(eid, int(r['overall_rating'])), club=r['club'], league=r['league'],
                   age=age, height=flheight(full, age), pos=r['position'], nation=r['nationality']))
FL = []
for pid, q in D.items():
    FL.append(dict(id=pid, name=q['name'], short=q['name'], ovr=rate.overall(fldb.to17(q, fixed=True)),
                   club=(flteam.get(pid) or [''])[0], age=q['age'], height=q['height'], pos='', nation=q['nation']))
# ---------------------------------------------------------------- matching
clubs = [t for t in pes.teams if pes.isclub(t)]
clubof = {pid: t for t in clubs for pid, _ in pes.squad(t)}
innat = {pid for t in pes.teams if not pes.isclub(t) for pid, _ in pes.squad(t)}
fake = lambda i: P[i]['name'] == P[i]['name'].lower() and any(c.isalpha() for c in P[i]['name'])
scope = [i for i in P if (i in clubof or i not in innat) and not fake(i)]
players = [dict(id=i, names=[P[i]['name']], age=P[i]['age'], height=P[i]['height'],
                club=tname(clubof[i]) if i in clubof else '', nation=P[i]['nation']) for i in scope]
mEA = rate.match_cards(EA, players); mFL = rate.match_cards(FL, players)
cal = collections.defaultdict(list)
for i in set(mEA) & set(mFL):
    if P[i]['age'] > 23: cal[mFL[i]['ovr']].append(mEA[i]['ovr'])
EST = rate.est_table(cal, 0)
# ---------------------------------------------------------------- apply
log = collections.Counter(); target = {}; bonusrep = []; failrep = []
for i in sorted(set(mEA) | set(mFL)):
    p = P[i]; cur = rate.overall(p); ea = mEA.get(i); fl = mFL.get(i); tg = None; how = None
    if ea:
        agree = i in clubof and (norm(ea['club']) in norm(tname(clubof[i])) or norm(tname(clubof[i])) in norm(ea['club']))
        ok = abs(ea['ovr'] - cur) <= 7 or agree or (fl and abs(EST[fl['ovr']] - ea['ovr']) <= 4)
        if ok: tg, how = ea['ovr'], 'EA'
        else: log['EA match distrusted (namesake guard)'] += 1
    if tg is None and fl:
        tg = cur + max(-5, min(5, EST[fl['ovr']] - cur)); how = 'FL-est'
    if tg is None: continue
    pot = POT_ID.get(int(ea['id'])) if ea else None
    if pot is None: pot = POTN.get(norm(p['name']))
    if pot and p['age'] <= 23 and pot[1] > pot[0]:
        b = min(4, (pot[1] - pot[0]) // 3)
        if b: tg = min(99, tg + b); bonusrep.append((p['name'], p['age'], pot[0], pot[1], b))
    q = dict(p)
    if fl:
        conv = fldb.to17(D[fl['id']], fixed=True)
        for k in STATS17: q[k] = conv[k]
    if rate.overall(q) != tg and not rate.retarget(q, tg):
        failrep.append(p['name']); continue
    if q == p: continue
    p.update(q); put(i); target[i] = tg; log['rated from ' + how + (' with FL stat line' if fl else ' on current shape')] += 1
open(OUT, 'wb').write(d)

# ---------------------------------------------------------------- self-check
new = P17(OUT); mask = bytearray(len(d))
for i in target:
    o = pes.P0 + P[i]['i'] * pes.PSZ; mask[o + 16:o + 51] = b'\1' * 35
assert len(new.d) == len(d) and all(m or a == b for m, a, b in zip(mask, new.d, pes.d)), 'bytes changed outside rated players\' ability blocks'
assert new.rosters == pes.rosters and new.managers == pes.managers, 'squads or managers changed'
for t in new.teams: assert new.plans[t]['raw'] == pes.plans[t]['raw'], ('plan changed', tname(t))
KEEP = [k for k in P[scope[0]] if k not in ('raw',) + tuple(STATS17)]
for i in P:
    if i not in target:
        o = pes.P0 + P[i]['i'] * pes.PSZ; assert pes.d[o:o + pes.PSZ] == new.d[o:o + pes.PSZ], ('player changed', P[i]['name']); continue
    a, b = P[i], new.players[i]
    assert all(a[k] == b[k] for k in KEEP), ('non-ability field changed', a['name'])
    assert rate.overall(b) == target[i], ('overall missed', a['name'], rate.overall(b), target[i])
print('scope %d players | EA matched %d | FL matched %d | rated %d' % (len(scope), len(mEA), len(mFL), len(target)))
for k, v in sorted(log.items()): print('  %-44s %d' % (k, v))
print('retarget unreachable (skipped):', len(failrep), failrep[:10])
print('potential bonus applied: %d players' % len(bonusrep))
for x in bonusrep: print('  %-26s age %d  %d->%d pot (+%d on target)' % x)
print('self-check passed: %d bytes changed' % sum(a != b for a, b in zip(new.d, pes.d)))
