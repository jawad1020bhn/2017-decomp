"""Runs MLMoney.lua and MLTransfers.lua outside the game and then runs the game's own
code with their changes.

    python3 test_money.py <PES2017.exe>        needs: pip install lupa unicorn

The exe is loaded into a CPU emulator (../tools/emu.py). Each module gets only the names
Sider gives a Lua module, and a memory.read / memory.write that work on the emulator's
memory; they are run one after the other, as Sider runs the lua.module lines of
sider.ini. Then the game's salary, fee, budget, prize, income and contract-years code is run
as machine code, with the module's changes in it, on random players and squads and on
every cup, stage and league place, and compared with money_cave.py. The yearly budget
step, which the module does not change, is run for its two days as well.

What this shows: the module's logic, and that the changed code computes what
money_cave.py says. What it does not show: Sider, Windows, the running game.
"""
import os
import random
import re
import struct
import sys
import types

from lupa.luajit21 import LuaRuntime

try:
    import keystone                              # noqa: F401  (only to assemble the routines once more)
    KEYSTONE = True
except ImportError:
    KEYSTONE = False

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import money                                     # noqa: E402
import money_keys as mk
import money_cave as mc                          # noqa: E402
import transfers_v11 as v11                      # noqa: E402
from emu import Game, REG, RETURN, STACK, STACK_SIZE     # noqa: E402
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EFLAGS, UC_X86_REG_EIP, UC_X86_REG_ESP    # noqa: E402

MODULE = os.path.join(HERE, 'MLMoney.lua')
MODULE_T = os.path.join(HERE, 'MLTransfers.lua')
SPLIT = '\n-- ---- the next module of sider.ini ----\n'      # between the two files in one text
MODE_OBJECT, MENU_OBJECT, PLAYER_RECORD, RANDOM = 0x026503e0, 0x0264f3e8, 0x03822835, 0x03855998
SALARY, FEE, BUDGETS, WAGE_BILL, CLUB_RECORD = 0x038ac66e, 0x038ab832, 0x038ad9c4, 0x038ad7a8, 0x03822969
NEW, NEW_TAGGED, DELETE, FREE = 0x02a000b0, 0x02bc5ebe, 0x02a000c0, 0x02bc5b9a
TRANSFER_BUDGET, SALARY_BUDGET, BALANCE = 0xdddfc4, 0xdddfdc, 0xdddfe4       # in the mode data
CUP_PRIZE, LEAGUE_PRIZE, YEARS_LIMIT, AWARD_HOLDER, LEAGUE_RECORD = 0x038aa307, 0x038a9ebb, 0x03887f5d, 0x0318c209, 0x03822ab9
# the two pieces of prize_step that pay a prize: (first instruction, where the run stops)
PAY_LEAGUE, PAY_CUP = (0x03640abe, 0x03640ae9), (0x03640b61, 0x03640b80)
SEASON_INCOME, RANK_INCOME, CLUB_POPULARITY, RANKING_RECORD = 0x038ade76, 0x038a9e6b, 0x03878855, 0x031b1c34
# club_money_setup from the random number to the amount by club level: (first instruction, where the run stops)
CAREER_INCOME = (0x038adfe5, 0x038ae044)
# the yearly budget step on 28 June from the grade to the transfer grant, and the function it asks for the fees
GRANT_28, GRANT_30, TOP_FEES_SUM = (0x03642bab, 0x03642cf5), (0x03642011, 0x03642171), 0x038acf42
MODES = (0x13, 0x13, 0x13, 0x12, 0x14, 0x28, 0)              # Master League and others
# what the module may touch: (address, size). Reads: the pieces of code it checks and
# its memory. Writes: its memory and the places it changes.
CAVE = ((mc.CAVE, mc.CAVE_SIZE), (mk.BASE, mk.SIZE))
# version 7 of MLTransfers.lua adds a fourth piece for the offers for the user's players
# (version 8 gives it the whole 0x700 place and the site it replaces)
INCOMING = ((mc.INCOMING_CODE, 0x700), (mc.INCOMING_SITE, 6))
READS = tuple((at, n) for _, at, n in mc.CONTEXT) + CAVE + INCOMING
# the same for MLTransfers.lua (the price ceiling): touched only when CEILING is on
# (the third piece, of the position need, only with NEED on; the fifth, of SQUAD_PRESSURE, always)
CAVE_2 = ((mc.CAVE_2, mc.CAVE_2_SIZE), (mc.CAVE_3, mc.CAVE_3_SIZE),
          (mc.INCOMING_CODE, mc.INCOMING_CAVE_SIZE), (mc.CAVE_5, mc.CAVE_5_SIZE),
          (mc.CAVE_6, mc.CAVE_6_SIZE))          # the sixth, of DEAL_MOOD, only with PERSONA on
READS_2 = tuple((at, n) for _, at, n in mc.CONTEXT_CEILING) + CAVE_2
# ai_candidates: its two calls in ai_pick_candidate (the call, where it returns to), and what it asks
CHOOSE_CALLS = ((0x03660d53, 0x03660d58), (0x03660db4, 0x03660db9))
PICK_SEARCHED = 0x03660dce      # ai_pick_candidate: the first instruction after its two searches
STEPS = 100000                  # instructions after which a run of the choosing code is given up (planted faults)
RECORD_BY_ID, TODAY, FOREIGN_RULE, SQUAD_RULE = 0x03822663, 0x038ae451, 0x0388bce3, 0x0388f107
ALL_SITES = tuple((at, len(old)) for _, at, old, _ in mc.SITES)
MONEY_SITES = tuple((at, len(old)) for name, at, old, _ in mc.SITES if name not in mc.TRANSFER_SITES)
INSTALLED = 'RESULT: installed. Changed: '
CEILING_LABEL = 'price ceiling of the computer clubs'
# the RESULT lines of MLTransfers.lua
LABELS_T = (CEILING_LABEL, 'selling side', 'club personas', 'scouting', 'soft transfer-step fit', 'rivals',
            'position need', 'mood of a deal', 'offers for your players',
            'sporting projects', 'winter panic', 'incoming fit', 'outgrown/listed discount')
INSTALLED_T_HEAD = 'RESULT: installed (v11, preset=nextgen, flags=0x0f). Changed: '
INSTALLED_T = INSTALLED_T_HEAD + ', '.join(LABELS_T) + '.'
OFF_T = ('RESULT: nothing written. CEILING, SELL_SIDE, PERSONA, NEED and INCOMING are off and RIVALS is '
         'empty: the computer clubs choose as in the game.')
NO_MONEY = 'RESULT: nothing written. MLMoney.lua is not installed'
OTHER_MONEY = 'RESULT: nothing written. The MLMoney.lua that is installed is not the version'
ALREADY = "RESULT: nothing written. The game's choosing code is changed already"


def two_modules():
    """MLMoney.lua and MLTransfers.lua as one text, in the order of sider.ini."""
    return open(MODULE, encoding='utf-8').read() + SPLIT + open(MODULE_T, encoding='utf-8').read()


def results(lines):
    return [l for l in lines if l.startswith('RESULT')]


def settings(source):
    """The settings as written in the two Lua files -> money_cave.Tables."""
    def text(name):
        return re.search(r'^local %s = (\{[^\n]*\}$|\{.*?^\}|[\w.]+)' % name, source, re.S | re.M).group(1)

    def knots(name):
        return None if text(name) == 'false' else [(float(a), float(b)) for a, b in
                                                   re.findall(r'\{\s*([\d.]+),\s*([\d.]+)\s*\}', text(name))]

    def number(name):
        return None if text(name) == 'false' else float(text(name))

    def cup():
        return None if text('CUP') == 'false' else [(int(c), int(st), float(a)) for c, st, a in re.findall(
            r'\{\s*(\d+),\s*(\d+),\s*([\d.]+)\s*\}', text('CUP'))]

    def numbers(name):
        return None if text(name) == 'false' else [float(x) for x in re.findall(r'[\d.]+', text(name))]

    def by_id():
        if text('LEAGUE_BY_ID') == 'false':
            return None
        return [(int(i), [float(x) for x in re.findall(r'[\d.]+', amounts)] if amounts else float(percent))
                for i, amounts, percent in re.findall(r'\{\s*(\d+),\s*(?:\{([^{}]*)\}|([\d.]+))\s*\}', text('LEAGUE_BY_ID'))]

    def persona():
        """ARCHETYPES, PERSONA_GROUPS, CLUBS and the numbers of MLTransfers.lua that need PERSONA"""
        if text('PERSONA') != 'true':
            return None
        kinds = []
        for name, body in re.findall(r'\{ "([^"]+)",(.*?)(?=\n    \{ "|\n\}\Z)', text('ARCHETYPES'), re.S):
            entries = {k: float(x) for k, x in re.findall(r'(\w+) = (-?[\d.]+)', body)}
            entries['age'] = tuple(float(x) for x in re.search(r'age = \{ *(-?[\d.]+), *(-?[\d.]+) *\}', body).groups())
            entries['second'] = re.search(r'second = \{ *"(\w+)", *"(\w+)" *\}', body).groups()
            if re.search(r'\brating = false\b', body):
                entries['rating'] = False
            kinds.append((name, entries))
        groups = [re.findall(r'"([^"]+)"', group) for group in re.findall(r'\{([^{}]*)\}', text('PERSONA_GROUPS')[1:])]
        clubs = [(int(c, 0), name) for c, name in re.findall(r'\{ *(0x[0-9a-fA-F]+|\d+), *"([^"]+)" *\}', text('CLUBS'))]
        # a file of version 2 has none of these, one of version 3 not the last two: the model then
        # does what that version did
        newer = {key: read(name) for key, name, read in (('keep', 'KEEP_BEST', numbers), ('known', 'KNOWN_FROM', number),
                                                         ('shift', 'AGE_SHIFT', number), ('fame', 'KNOWN_FAME', number),
                                                         ('strict_free', 'STRICT_FREE', number))
                 if re.search(r'^local %s = ' % name, source, re.M)}
        return dict(archetypes=kinds, groups=groups, clubs=clubs, spread=number('PERSONA_SPREAD'),
                    strength=numbers('STRENGTH'), winter=number('WINTER_MONTH'), squad=number('SQUAD_NEED'), **newer)
    # (a file of version 5 or older has no NEED)
    need = (number('NEED_GAP'), number('NEED_BETTER')) if re.search(r'^local NEED = true$', source, re.M) else None
    rivals = [(int(a, 0), int(b, 0)) for a, b in re.findall(r'\{ *(0x[0-9a-fA-F]+|\d+), *(0x[0-9a-fA-F]+|\d+) *\}', text('RIVALS'))]
    # (a file of version 6 or older has no SQUAD_PRESSURE)
    pressure = None
    if re.search(r'^local SQUAD_PRESSURE = \{', source, re.M):
        entries = {k: float(x) for k, x in re.findall(r'(\w+) = ([\d.]+)', text('SQUAD_PRESSURE'))}
        pressure = ([entries[k] for k in mc.GROUPS], entries['keeps_drop'])
    # (a file of version 9 or older has no DEAL_MOOD)
    mood = None
    if re.search(r'^local DEAL_MOOD = \{', source, re.M):
        body = text('DEAL_MOOD')
        m = re.search(r'mood\s*=\s*(-?[\d.]+)', body)
        styles = [float(x) for x in re.findall(r'(?:seller|trader|builder|hoarder)\s*=\s*(-?[\d.]+)', body)]
        assert m and len(styles) == len(mc.STYLES), body
        mood = (float(m.group(1)), styles)
    position = {n: float(p) for n, p in re.findall(r'(\w+)\s*=\s*([\d.]+)', text('POSITION'))}
    projects = re.search(r'^local SPORTING_PROJECTS = true$', source, re.M) is not None
    p_count = number('PROJECT_COUNT') if projects else 5
    p_boost = number('PROJECT_CEILING_BOOST') if projects else 20
    p_rank_max = number('PROJECT_RANK_MAX') if projects else 15
    move_fit = number('MOVE_FIT_MAX') if re.search(r'^local MOVE_FIT_MAX = ', source, re.M) else 0
    if move_fit is None:                       # malformed settings still need a safe model for refusal tests
        move_fit = 0
    t = mc.Tables(knots('VALUE'), knots('AGE'), position, number('SPREAD'), number('FAME'), knots('SALARY'),
                     knots('SALARY_AGE'), number('BUDGET_TRANSFER'), number('BUDGET_SALARY'), cup(),
                     numbers('LEAGUE'), numbers('LEAGUE_2'), number('PRIZE_TO_BUDGET'), number('PAY_GAP'),
                     number('BONUS'), number('YOUNG_YEARS'), knots('TALENT'), number('TALENT_STEP'),
                     number('TALENT_MAX'), number('TALENT_CAP'), number('INCOME'), by_id(), numbers('CUP_NATIONAL'),
                     knots('CUP_TV'), number('INCOME_WAGES'), numbers('CEILING'), text('CEILING_RATING') == 'true',
                     number('CEILING_STRETCH'), number('CEILING_NEED'), number('CEILING_LISTED'), number('CEILING_FREE'),
                     text('SELL_SIDE') == 'true', text('SCOUTING') == 'true', persona(), rivals, need, pressure,
                     sporting_projects=projects, project_count=p_count, project_boost=p_boost, project_rank_max=p_rank_max,
                     deal_mood=mood, move_fit=move_fit)
    # version 7: the offers for the user's players (a file of version 6 has no INCOMING)
    t.incoming = re.search(r'^local INCOMING = true$', source, re.M) is not None
    if t.incoming:
        t.transfers = True                     # the fourth piece of memory is written with the others
    t.budget_keys = text('BUDGET_SLIDER') == 'true'
    return t


def installed_t(t):
    """The RESULT line of MLTransfers.lua for these settings."""
    # scouting is only reported with PERSONA on (the module logs it inside that part),
    # mood of a deal only with PERSONA and DEAL_MOOD
    parts = [label for on, label in zip((t.has_ceiling, t.sell, t.has_persona, t.scouting and t.has_persona,
                                        t.has_persona and t.move_fit > 0, bool(t.rivals), t.need,
                                        t.has_persona and bool(getattr(t, 'mood', None)),
                                        getattr(t, 'incoming', True)), LABELS_T[:9]) if on]
    if not parts:
        return OFF_T
    # the four v11 parts: the test runs the file's own preset (nextgen), whose flags turn all four on
    return INSTALLED_T_HEAD + ', '.join(parts + list(LABELS_T[9:])) + '.'


_v11_cache = {}


def v11_pieces():
    """MLTransfers v11's own bytes: the runtime code and the calls into it."""
    if 'blob' not in _v11_cache:
        blob, entries = v11.build_code()
        _v11_cache['blob'] = blob
        _v11_cache['patches'] = v11.patches(entries)
    return _v11_cache


def cave2_want(t):
    """money_cave's second piece with MLTransfers v11's call into its own code in it:
    the stretch read at 0x047d4e54 becomes a call to the v11 limit hook."""
    want = bytearray(mc.image_2(t))
    for at, data in v11_pieces()['patches']:
        if mc.CAVE_2 <= at and at + len(data) <= mc.CAVE_2 + mc.CAVE_2_SIZE:
            want[at - mc.CAVE_2:at - mc.CAVE_2 + len(data)] = data
    return bytes(want)


def cave6_want(t, source):
    """What MLTransfers writes into the sixth piece: money_cave's mood image with the
    v11 config, cache and code in it; zeros when the module writes none (it writes the
    piece when PERSONA, CEILING or INCOMING is on)."""
    if not (t.has_persona or t.has_ceiling or t.incoming):
        return b'\0' * mc.CAVE_6_SIZE
    if t.has_persona:
        want = bytearray(mc.image_6(t))
    else:                                               # mood and fit data zero, the fit code still goes in
        want = bytearray(mc.image_6(type('t', (), {'has_persona': True, 'mood': None, 'move_fit': 0})()))
    # the module takes the month from its own setting (t.winter only holds it with PERSONA on)
    month = int(re.search(r'^local WINTER_MONTH = (\d+)', source, re.M).group(1))
    cfg = v11.cfg_image(winter_month=month)
    want[v11.V11_CFG - v11.MOOD_CAVE:v11.V11_CFG - v11.MOOD_CAVE + len(cfg)] = cfg
    code_at = v11.V11_CODE - v11.MOOD_CAVE
    want[code_at:code_at + len(v11_pieces()['blob'])] = v11_pieces()['blob']    # the cache stays zero
    return bytes(want)


def archetypes_text(kinds):
    """ARCHETYPES as the Lua file writes it, from [(name, entries)]."""
    return '{\n%s\n}' % '\n'.join('    { "%s", %s, age = { %g, %g }, second = { "%s", "%s" }%s },' % (
        (name, ', '.join('%s = %g' % (k, e[k]) for k in mc.GENE_NAMES)) + tuple(e['age']) + tuple(e['second'])
        + (', rating = false' if e.get('rating') is False else '',))
        for name, e in kinds)


def some_archetypes(count):
    """`count` personas with numbers anywhere inside their limits, the limits among them."""
    kinds = []
    for i in range(count):
        e = {k: random.choice([lo, hi, random.randint(lo, hi), random.randint(lo, hi)]) for k, (lo, hi) in mc.GENE_LIMITS.items()}
        e['free'] = random.choice([0, 100, random.randint(0, 100)])
        e['listed'] = random.choice([0, 100 - e['free'], random.randint(0, 100 - e['free'])])
        e['clubs'] = random.choice([0, 100 - e['free'] - e['listed'], random.randint(0, 100 - e['free'] - e['listed'])])
        first = random.choice([0, 63, random.randint(0, 63)])
        e['age'] = (first, random.choice([first, 63, random.randint(first, 63)]))
        e['second'] = tuple(random.sample(mc.CHANNELS, 2))
        if random.random() < 0.3:                       # one persona in three has no rating limit
            e['rating'] = False
        kinds.append(('P%d' % (i + 1), e))
    return kinds


def ages_alone(shift):
    """Settings with which a club refuses a player for his age and little else: five personas
    that know, want and can pay everybody and always buy, with narrow and wide age ranges.
    A wrong age shift shows in nearly every such case. `strict` is 95 and STRICT_FREE 79: a
    player without a contract is then refused up to the draw 75 (75 x 100 < 95 x 79 = 7505),
    and a routine that multiplies the draw by another number than 100 (101: 7575) decides
    differently at 75 or at 76, the two draws choose_cases puts players on.
    -> [(name of the setting, new text)]"""
    wide = dict(dict.fromkeys(mc.GENE_NAMES, 0), free=34, listed=33, clubs=33, winter=100, knows=100, wealth=250,
                premium=250, panic=250, ambition=99, prestige=99, strict=95)
    ages = ((20, 24), (28, 34), (17, 36), (31, 31), (40, 63))
    kinds = [('A%d' % (i + 1), dict(wide, age=age, second=mc.CHANNELS[i % 3:] + mc.CHANNELS[:i % 3]))
             for i, age in enumerate(ages)]
    groups = '{\n%s\n}' % '\n'.join('    { "A1", "A2", "A3", "A4", "A5" },' for _ in range(10))
    return [('ARCHETYPES', archetypes_text([(name, dict(e, second=e['second'][:2])) for name, e in kinds])),
            ('PERSONA_GROUPS', groups), ('CLUBS', '{ }'), ('PERSONA_SPREAD', '0'), ('SCOUTING', 'false'),
            ('KEEP_BEST', '{ 0, 0, 0 }'), ('KNOWN_FROM', '0'), ('SQUAD_NEED', '0'), ('WINTER_MONTH', '0'),
            ('AGE_SHIFT', str(shift)), ('STRICT_FREE', '79')]


def keeps_alone():
    """Settings with which a club refuses a player of another club for what that club keeps
    and little else (SQUAD_PRESSURE then decides for many players): three personas that look
    in other clubs' squads only, know, want and can pay everybody, and keep 30, 60 and 100
    percent of their players.
    -> [(name of the setting, new text)]"""
    wide = dict(dict.fromkeys(mc.GENE_NAMES, 0), clubs=100, winter=100, knows=100, wealth=250, premium=250, panic=250,
                ambition=99, prestige=99)
    kinds = [('K%d' % (i + 1), dict(wide, keeps=keeps, age=(0, 63), second=('clubs', 'free'))) for i, keeps in enumerate((30, 60, 100))]
    groups = '{\n%s\n}' % '\n'.join('    { "K1", "K2", "K3" },' for _ in range(10))
    return [('ARCHETYPES', archetypes_text(kinds)), ('PERSONA_GROUPS', groups), ('CLUBS', '{ }'), ('PERSONA_SPREAD', '0'),
            ('SCOUTING', 'false'), ('KNOWN_FROM', '0'), ('SQUAD_NEED', '0'), ('WINTER_MONTH', '0'), ('AGE_SHIFT', '0')]


def setting(source, name, new, part=None):
    """The Lua source with one setting replaced. part: for a name both files have (WRITE),
    0 MLMoney.lua, 1 MLTransfers.lua."""
    if part is not None:
        parts = source.split(SPLIT)
        parts[part] = setting(parts[part], name, new)
        return SPLIT.join(parts)
    out, n = re.subn(r'^local %s = (\{[^\n]*\}$|\{.*?^\}|[\w.]+)' % name, lambda m: 'local %s = %s' % (name, new), source,
                     flags=re.S | re.M)
    assert n == 1, name
    return out


def run(g, source, sticky=True):
    """Runs the init of each module of the text, one after the other and each with names
    of its own, on the emulator's memory. sticky: do writes go in (or a function of the
    address that says so)? -> (log lines, reads, writes)"""
    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    lines, reads, writes = [], [], []

    def read(address, count):
        reads.append((int(address), int(count)))
        return g.read(int(address), int(count))

    def write(address, data):
        writes.append((int(address), len(data)))
        if sticky(int(address)) if callable(sticky) else sticky:
            poke(g, int(address), data)

    make = lua.eval('''function(source, log, read, write)
        local env = { assert = assert, table = table, pairs = pairs, ipairs = ipairs, string = string,
                      math = math, tonumber = tonumber, tostring = tostring, unpack = unpack,
                      error = error, _VERSION = _VERSION, type = type,
                      os = { time = os.time, clock = os.clock, date = os.date },
                      log = log, memory = { read = read, write = write } }
        local chunk = assert(loadstring(source, "module"))
        setfenv(chunk, env)
        local module = chunk()
        assert(type(module) == "table" and type(module.init) == "function")
        module.init({ sider_dir = ".\\\\" })
    end''')
    for text in source.split(SPLIT):
        make(text.encode(), lambda text: lines.append(text.decode()), read, write)
    return lines, reads, writes


def poke(g, address, data):
    """Write to the emulator's memory and drop its translated copy of the code there."""
    g.write(address, data)
    g.mu.ctl_remove_cache(address, address + len(data))


def signed(v):
    return struct.unpack('<i', struct.pack('<I', v & 0xffffffff))[0]


def inside(calls, allowed):
    return all(any(a <= address and address + count <= a + n for a, n in allowed) for address, count in calls)


def mood_image(t):
    """The sixth piece of memory for personas, including soft move-fit data when mood is off."""
    return mc.image_6(t) if getattr(t, 'has_persona', True) else b'\0' * mc.CAVE_6_SIZE


class Harness:
    """The game's salary, fee, budget, prize and contract-years code with chosen answers for
    what it would look up (the set-up of ../tools/check_findings.py, checks 7 and 8, of
    ../tools/prize.py, and a club record)."""

    def __init__(self, exe):
        self.g = g = Game(exe)
        self.dice = random.Random(11)                        # choose_cases: the ids that sit on a limit
        self.v = v = {'overall': None, 'league': 17, 'age': 0, 'holders': None}
        self.mode_data = mode = g.alloc(size=0xf00000)
        holder, menu = g.alloc(size=0x40), g.alloc(size=0x40)
        g.write(holder + 0x30, struct.pack('<I', mode))
        g.write(MODE_OBJECT, struct.pack('<I', holder))
        g.write(menu + 0x20, struct.pack('<I', 0x13))        # Master League
        g.write(MENU_OBJECT, struct.pack('<I', menu))
        self.menu = menu
        self.league = g.alloc(size=0x400)                    # record of a league
        self.holder = [g.alloc(size=0x100) for _ in range(4)]    # records of four award holders
        self.line = g.alloc(size=0x20)                       # one competition line of the account
        self.rec = rec = g.alloc(size=0x400)
        self.squad = [g.alloc(size=0x400) for _ in range(40)]
        self.by_id = {}
        self.club = club = g.alloc(size=0x400)
        g.replace(PLAYER_RECORD, lambda g, a: self.by_id.get(a(0) & 0xffff, rec))
        g.replace(CLUB_RECORD, lambda g, a: club)
        g.replace(WAGE_BILL, lambda g, a: v['wages'])
        g.replace(0x03879e04, lambda g, a: v['league'])      # league of the club; 17: not 60, 61, 62
        g.replace(LEAGUE_RECORD, lambda g, a: self.league)
        g.replace(0x038a4ebb, lambda g, a: 0)                # cup_prize: two "is not a cup" tests
        g.replace(0x038a4f07, lambda g, a: 0)
        g.replace(0x02c7d227, lambda g, a: 1)
        g.replace(0x03138333, lambda g, a: v['rank'])
        g.replace(mc.PLAYER_BAND, lambda g, a: v['band'])
        g.replace(CLUB_POPULARITY, lambda g, a: (v.__setitem__('asked', a(0)), v['popularity'])[1])
        g.replace(RANKING_RECORD, lambda g, a: club)         # the club's record in the ranking
        g.replace(TOP_FEES_SUM, lambda g, a: v['top'])
        # the holder of award 0 to 3 (none: the award part is left out, as in version 2 of this test)
        g.replace(AWARD_HOLDER, lambda g, a: self.holder[struct.unpack('<I', g.read(a(0), 4))[0]] if v['holders'] else 0)
        g.replace(0x0388d14a, lambda g, a: 0)
        g.replace(0x0381e2eb, lambda g, a: a(0))
        g.replace(RANDOM, lambda g, a: v['random'].pop(0))
        g.replace(NEW, lambda g, a: g.alloc(size=a(0) + 16))
        g.replace(NEW_TAGGED, lambda g, a: g.alloc(size=a(1) + 16))
        g.replace(DELETE, lambda g, a: 0)
        g.replace(FREE, lambda g, a: 0)
        # the rating: a chosen number, or (budget cases) a byte kept in the fake record
        for a in (0x03853b42, 0x03853b52, 0x0383899a):
            g.replace(a, lambda g, a: v['overall'] if v['overall'] is not None else g.read(a(0) + 0x300, 1)[0])

        def field(g, a):
            g.write(a(1), struct.pack('<I', v['field20'] if a(0) == 0x20 else v['age'] if a(0) == 0x2b else 0))
            return 0
        g.replace(0x038278b0, field)
        self.pid, self.team = g.alloc(struct.pack('<II', 1234, 1)), g.alloc(struct.pack('<I', 0x4066))
        self.zero, self.number = g.alloc(b'\0' * 8), g.alloc(b'\0' * 4)
        self.kind, self.change, self.one = g.alloc(b'\0' * 4), g.alloc(b'\0' * 4), g.alloc(b'\1')
        self.clubid = g.alloc(struct.pack('<I', 100))
        g.write(rec + 0x2c, struct.pack('<II', 1234, 1))
        g.write(rec + 0xbc, struct.pack('<h', -1))
        self.heap = g.top
        self.clean = [(a, g.read(a, n)) for a, n in READS + READS_2 + ALL_SITES]
        # for choose_cases: the object with the lists of players, a transfer plan, the list of
        # candidates, the frame of ai_pick_candidate with room below it for the stack
        self.pool, self.plan = g.alloc(size=0x7ac + 4 * mc.POOL_CLUBS + 0x20), g.alloc(size=0x118)
        self.entries, self.found, self.found_data = g.alloc(size=16 * 64), g.alloc(size=16), g.alloc(size=64)
        self.cells = [g.alloc(size=4) for _ in range(9)]
        self.pick_frame = g.alloc(size=0x4000) + 0x3f00
        # for mood_cases: a frame laid out as the ceiling routine's and a jump into the routine
        # of DEAL_MOOD that gives it that frame (the routine reads [ebp - ...] only)
        self.mood_frame = g.alloc(size=0x100) + 0x80
        cell, self.mood_into = g.alloc(size=4), g.alloc(size=0x20)
        g.write(cell, struct.pack('<I', self.mood_frame))
        g.write(self.mood_into, b'\x8b\x2d' + struct.pack('<I', cell)
                + b'\xe9' + struct.pack('<i', mc.MOOD_CODE - (self.mood_into + 11)))
        # the records of four selling clubs and of the players of their squads who are on no list
        self.teams, self.bench = [g.alloc(size=0x520) for _ in range(4)], [g.alloc(size=0xc0) for _ in range(96)]
        self.squads = random.Random(12)                      # choose_cases: the squads of the selling clubs
        self.pressed = 0                                     # choose_cases: players who pass for SQUAD_PRESSURE alone
        g.write(self.pool + 0x7a0, b'\xff' * 8)              # no club shut out of the search
        g.write(self.plan, struct.pack('<I', 100))           # the buying club
        self.heap = g.top

    def restore(self):
        for a, d in self.clean:
            poke(self.g, a, d)

    def unchanged(self):
        return all(self.g.read(a, len(d)) == d for a, d in self.clean)

    def player(self, rec, o, age, x, position, ident, salary=0, own=0, level=0):
        """Fills a fake player record; every bit the routines do not read is random."""
        g = self.g
        low, high = ident
        g.write(rec + 0x04, struct.pack('<I', random.getrandbits(28) | position << 28))
        g.write(rec + 0x1c, struct.pack('<I', random.getrandbits(32) & ~(0x3f << 7) | age << 7))
        g.write(rec + 0x2c, struct.pack('<II', low, high))
        g.write(rec + 0xb4, struct.pack('<II', x << 11 | random.getrandbits(11) | random.getrandbits(9) << 23,
                                        own << 28 | level << 26))
        g.write(rec + 0xcc, struct.pack('<I', salary))
        g.write(rec + 0x300, bytes([o]))

    @staticmethod
    def some_player():
        o = random.choice([random.randint(40, 99), random.randint(40, 99), random.randint(100, 255)])
        ident = (random.getrandbits(32), random.getrandbits(32) | 1)
        return o, random.randint(0, 63), random.randint(0, 15), ident

    def salary_cases(self, n, want, ranks=None):
        """want(rating, age, popularity, role, level, rank, band, field 0x20, awards) -> salary.
        ranks: run one case for each of these places of the club ranking instead of n cases."""
        g, v, rec = self.g, self.v, self.rec
        for rank in ranks or [None] * n:
            o, age, position, _ = self.some_player()
            x = random.choice([0, 800, 801, 1800, 1801, 4095, random.randint(0, 4095)])
            role, level = random.randint(0, 22), random.randint(0, 3)
            given = random.randint(0, 1)                     # the rating is handed in, or looked up
            if rank is None:
                rank = random.choice([1, 250, 251, 300, random.randint(1, 300)])
            v.update(rank=rank, band=random.randint(0, 7), field20=random.randint(40, 99), overall=o)
            # which of the four awards the player holds (10,000 for the first, 5,000 for the others)
            won = random.choice([None, [random.randint(0, 1) for _ in range(4)]])
            v['holders'] = won is not None
            for i in range(4):
                g.write(self.holder[i] + 8, struct.pack('<II', 1234 if won and won[i] else 4321, 1))
            status = random.choice([0, 0, 6, random.randint(0, 15)])      # 6: the game skips the awards
            awards = 0 if not won or status == 6 else 10000 * won[0] + 5000 * sum(won[1:])
            self.player(rec, o, age, x, position, (1234, 1), level=level)
            g.write(rec + 0xb4, struct.pack('<II', x << 11 | status, level << 26))
            g.write(rec + 0xc4, bytes([role]))
            g.write(self.number, struct.pack('<I', o if given else 0))
            got = g.call(SALARY, [self.pid, self.team, self.zero, self.zero, self.number])
            assert got == want(o, age, x, role, level, rank, v['band'], v['field20'], awards), (
                o, age, x, role, level, v, won, got)
        v['holders'] = None

    def fee_cases(self, n, want):
        g, v, rec = self.g, self.v, self.rec
        for _ in range(n):
            o, age, position, ident = self.some_player()
            x = random.randint(0, 4095)
            base, given = random.randint(1, 400000), random.choice([0, 0, 777])
            k, own, do = random.choice([0, 1, 2, 3]), random.randint(0, 1), random.randint(0, 1)
            v['overall'] = o
            self.player(rec, o, age, x, position, ident, base, own)
            g.write(self.number, struct.pack('<I', given))
            g.write(self.kind, struct.pack('<I', k))
            g.write(self.change, bytes([do]))
            r, sign = random.randint(0, 49), random.randint(0, 1)
            v['random'] = [] if not do else [r] if k in (1, 2) else [sign, r % 20]
            percent = (0 if not do else (-r or 1) if k == 1 else (r or 1) if k == 2
                       else ((r % 20) or 1 if sign == 0 else -(r % 20) or 1))
            got = g.call(FEE, [self.pid, self.number, self.kind, self.change, self.one])
            assert got == want(o, age, x, position, ident, given or base, percent, bool(k and not own)), (
                o, age, x, position, ident, base, given, k, own, do, got)

    def budget_cases(self, n, fee, t, top=400000):
        """Whole squads through fcn_038ad9c4: what it adds to the two budgets.
        fee(o, age, x, position, ident, salary) -> the fee of one player."""
        g, v = self.g, self.v
        v['overall'] = None
        for case in range(n):
            g.top = self.heap
            size = (0, 1, 15, 16, 17, 32, 40)[case] if case < 7 else random.randint(0, 40)
            fees, salaries, self.by_id = [], [], {}
            for i in range(size):
                o, age, position, ident = self.some_player()
                ident = (1000 + i, ident[1])
                x, salary = random.randint(0, 4095), random.randint(1, top)
                self.player(self.squad[i], o, age, x, position, ident, salary, own=1)
                self.by_id[ident[0]] = self.squad[i]
                g.write(self.club + 0xf8 + 8 * i, struct.pack('<II', *ident))
                fees.append(fee(o, age, x, position, ident, salary))
                salaries.append(salary)
            g.write(self.club + 0x328, struct.pack('<I', random.getrandbits(9) | size << 9 | random.getrandbits(16) << 16))
            v['wages'] = random.randint(0, 30000000)
            before = random.randint(-1000000, 1000000), random.randint(-1000000, 1000000)
            g.write(self.mode_data + TRANSFER_BUDGET, struct.pack('<i', before[0]))
            g.write(self.mode_data + SALARY_BUDGET, struct.pack('<i', before[1]))
            g.call(BUDGETS, [self.clubid])
            got = (struct.unpack('<i', g.read(self.mode_data + TRANSFER_BUDGET, 4))[0] - before[0],
                   struct.unpack('<i', g.read(self.mode_data + SALARY_BUDGET, 4))[0] - before[1])
            assert got == mc.budgets(t, fees, salaries, v['wages']), (size, got, mc.budgets(t, fees, salaries, v['wages']))
        self.by_id = {}
        g.top = self.heap


    def mode(self, number):
        self.g.write(self.menu + 0x20, struct.pack('<I', number))

    def mood_cases(self, n):
        """DEAL_MOOD's routine, entered at its first instruction with a frame of the ceiling
        routine's, against mc.mood(): any window, any styles, any two clubs (in and out of the
        pool of the club counts), any player, any date, keeps 0 to 96. -> number of cases."""
        g = self.g
        for case in range(n):
            window = random.randint(0, 96)
            styles = [random.randint(-96, 96) for _ in range(len(mc.STYLES))]
            live = types.SimpleNamespace(mood=(window, styles))
            # DEAL_MOOD off (what MLTransfers.lua writes then): the whole piece of memory is
            # zero, so MOOD_ON is 0 and the ceiling routine does not call this one at all
            poke(g, mc.CAVE_6, mc.image_6(live) if case else b'\0' * mc.CAVE_6_SIZE)
            on = struct.unpack('<I', g.read(mc.MOOD_ON_AT, 4))[0]
            assert on == (0 if not case else 1), (case, on)
            seller = random.getrandbits(22) << 1 | 1
            buyer = random.getrandbits(22) << 1
            ident = (random.getrandbits(16), random.getrandbits(32) | 1)
            date = random.getrandbits(32)
            keeps = random.randint(0, 96)
            key = mc.player_key(ident)
            for off, value in ((0x28, key), (0x2c, key ^ mc.club_key(buyer)), (0x3c, seller),
                               (0x54, date), (0x30, 2)):
                g.write(self.mood_frame - off, struct.pack('<I', value))
            if not case:                       # nothing to call: MOOD_ON is 0 (checked above)
                continue
            got = g.call(self.mood_into, [], eax=keeps, ecx=0)
            want = min(max(keeps + mc.mood(live, seller, buyer, ident, date), 0), 96)
            assert got == want, (case, window, styles, seller, buyer, ident, date, keeps, got, want)
            # and a player without a club has no mood at all
            if case % 16 == 0:
                g.write(self.mood_frame - 0x30, struct.pack('<I', 0))
                assert g.call(self.mood_into, [], eax=keeps, ecx=0) == keeps, 'clubless'
                g.write(self.mood_frame - 0x30, struct.pack('<I', 2))
        poke(g, mc.CAVE_6, b'\0' * mc.CAVE_6_SIZE)
        return n

    def cup_cases(self, t):
        """cup_prize for the competitions 0 to 100 and the stages 0 to 12. -> number of cases"""
        g = self.g
        for number in (0x13, 0x12):                          # every mode but 0x28 reads the same table
            self.mode(number)
            for competition in range(101):
                for stage in range(13):
                    g.write(self.number, struct.pack('<I', competition))
                    g.write(self.kind, struct.pack('<I', stage))
                    got = g.call(CUP_PRIZE, [self.number, self.kind, self.clubid])
                    assert got == mc.cup_prize(t, competition, stage), (competition, stage, got)
        self.mode(0x13)
        return 2 * 101 * 13

    def cup_other_mode(self):
        """cup_prize in game mode 0x28, which has a table of its own."""
        g, out = self.g, []
        self.mode(0x28)
        for competition in range(101):
            for stage in range(13):
                g.write(self.number, struct.pack('<I', competition))
                g.write(self.kind, struct.pack('<I', stage))
                out.append(g.call(CUP_PRIZE, [self.number, self.kind, self.clubid]))
        self.mode(0x13)
        return out

    def league_cases(self, t):
        """league_prize for every list, place and kind of season. -> number of cases"""
        g, v, n = self.g, self.v, 0
        named = tuple(i for i, _ in t.league_rows) if t is not None else ()
        for league in (17, 60, 61, 0x3458, 0x3459, 0x27d8, 0x27d9, 18, 19, 50, 99, 0, 0xffff, 0x10013, 0x320032) + named:
            for division in range(4):
                for half in range(4):
                    for place in range(28):
                        v['league'] = league
                        g.write(self.league + 0x218, struct.pack('<I', division << 30 | random.getrandbits(30)))
                        g.write(self.number, struct.pack('<I', place))
                        g.write(self.kind, struct.pack('<I', half))
                        got = signed(g.call(LEAGUE_PRIZE, [self.clubid, self.number, self.kind]))
                        assert got == mc.league_prize(t, league, division, place, half), (league, division, half, place, got)
                        n += 1
        v['league'] = 17
        return n

    def piece(self, begin, end, frame, depth=0x400, **regs):
        """Runs the game's code from `begin` until `end` with ebp = frame and esp `depth`
        below it. -> (registers after, esp moved?)"""
        mu = self.g.mu
        esp = frame - depth
        mu.reg_write(UC_X86_REG_ESP, esp)
        mu.reg_write(UC_X86_REG_EBP, frame)
        for k in REG:
            mu.reg_write(REG[k], regs.get(k, 0) & 0xffffffff)
        mu.emu_start(begin, end)
        out = {k: mu.reg_read(REG[k]) for k in REG}
        out['ebp'] = mu.reg_read(UC_X86_REG_EBP)
        return out, mu.reg_read(UC_X86_REG_ESP) - esp

    def choose_cases(self, n, t):
        """The whole of ai_candidates (the game's code that lists up to three players a
        computer club may sign). Of eight cases, four enter it through its two calls in
        ai_pick_candidate with a made-up frame of that function (any range, club levels 0 to
        9 and six numbers that are no level); three run ai_pick_candidate itself from its
        first instruction to the end of its two searches, so that the level, the range and
        the "second search" byte are where the game puts them; one calls it from somewhere
        else. Random lists of players by overall in both sets, players with and without a
        contract, listed, in a deal and on loan, of clubs in and out of the club ranking and
        of no club, with any status band; slots that ask for a status band, plans of every
        kind, any day of the year; buying and selling clubs with random places in the club
        ranking (some named in CLUBS, some in RIVALS and then often with a rival among the
        selling clubs, some missing from the ranking, a ranking with a count
        that cannot be) and random numbers of players in the pool; every selling club has a
        squad (SQUAD_PRESSURE): its players on the lists, players on no list, some in a deal,
        entries without a player, entries past its count. The players listed must be those
        of money_cave.candidates.
        -> (cases in which the module changed the list, players refused by it)."""
        g, v, mu = self.g, self.v, self.g.mu
        today, bands = [0, 0, 0], {}

        def date(g, a):
            g.write(a(0), struct.pack('<HBB', *today))
            return a(0)
        answers = ((TODAY, date), (SQUAD_RULE, lambda g, a: 1), (FOREIGN_RULE, lambda g, a: 1),
                   (RECORD_BY_ID, lambda g, a: self.by_id.get(a(0) & 0xffff, 0)))
        for address, fn in answers:
            assert address not in g.replaced
            g.replace(address, fn)
        usual_band, usual_ranking = g.replaced[mc.PLAYER_BAND], g.replaced.pop(RANKING_RECORD)
        g.replaced[mc.PLAYER_BAND] = (lambda g, a: bands[a(0)], usual_band[1])
        usual_rating, wrong_calls = g.replaced[mc.RATING], []
        # the record of a club: of a selling club its own. The record of a player: one of a squad
        # who is on no list has an even second part of his id (the others an odd one), twice his
        # place in self.bench
        usual_team, usual_player, team_at = g.replaced[CLUB_RECORD], g.replaced[PLAYER_RECORD], {}
        g.replaced[CLUB_RECORD] = (lambda g, a: team_at.get(a(0), self.club), usual_team[1])
        g.replaced[PLAYER_RECORD] = (lambda g, a: usual_player[0](g, a) if a(1) & 1 else self.bench[a(1) >> 1], usual_player[1])

        def rating(g, a):
            """the game's rating function. Called by the routine of MLTransfers.lua: it must ask
            as the fee function does (record, -> 13, 2), and only al of the answer counts"""
            if mc.CAVE_2 <= a(-1) < mc.CAVE_2 + mc.CAVE_2_SIZE:
                if (struct.unpack('<I', g.read(a(1), 4))[0], a(2)) != (13, 2) or a(0) not in bands:
                    wrong_calls.append((a(0), a(1), a(2)))
                    return 0
                return usual_rating[0](g, a) | random.getrandbits(24) << 8
            return usual_rating[0](g, a)
        g.replaced[mc.RATING] = (rating, usual_rating[1])
        saved = dict(v)
        v.update(overall=None, age=25)
        sel, top, low, pos, flag, age_low, age_high, band, level_at = self.cells
        frame, changed, refused = self.pick_frame, 0, 0
        ranking = self.mode_data + mc.RANK_TABLE
        named = [club for club, _ in t.hand] if t is not None else []
        rivals = t.rivals if t is not None else []
        in_pairs = sorted({c for pair in rivals for c in pair})
        ceilings = t.ceiling[:] if t is not None else None
        try:
            for case in range(n):
                g.top = self.heap
                how = ('frame', 'frame', 'pick', 'frame', 'pick', 'frame', 'pick', 'other')[case % 8]
                level = random.choice(list(range(10)) * 4 + [8, 9] * 4 + ([] if how == 'pick' else [10, 11, 0x100, 0x109, 0x80000003, 0xffffffff]))
                wide, which = random.randint(0, 1), random.randint(0, 1)
                lowest = 40 if wide else random.randint(40, 70)
                highest = 99 if wide else mc.WINDOW_TOP[level] if how == 'pick' else random.randint(71, 99)
                # the slot asks for a status band (the game: 6, for one slot of a top club on the last day of a
                # window) or for none
                asked = 0 if wide and how == 'pick' else random.choice([0, 0, 6])
                kind = random.choice([0, 0, 1, 1, 2, 3, 4, 4])   # of the plan: 1 and 4 search the second set only
                today[:] = [random.randint(2016, 2060), random.choice([random.randint(1, 12), t.winter if t is not None else 9]),
                            random.randint(1, 31)]

                def some_club():
                    """an id: most with a place among the clubs the pool counts, a few beyond it"""
                    if named and random.randint(0, 3) == 0:
                        return random.choice(named)
                    if in_pairs and random.randint(0, 3) == 0:
                        return random.choice(in_pairs)
                    return random.getrandbits(18) << 14 | random.choice([random.randint(1, mc.POOL_CLUBS - 1)] * 9 + [
                        mc.POOL_CLUBS, random.randint(mc.POOL_CLUBS, 0x3fff), random.choice([0xff, 0x1ff])])
                club = some_club()
                sellers = [some_club() for _ in range(4)]
                # every other time a buyer that has rivals finds one of them among the sellers, and
                # a rival of that club which is none of its own
                partners = [a if b == club else b for a, b in rivals if club in (a, b)]
                if partners and random.randint(0, 1):
                    sellers[0] = random.choice(partners)
                    sellers[1] = random.choice([a if b == sellers[0] else b for a, b in rivals if sellers[0] in (a, b)])
                sellers = [c for c in sellers if c != club] or [club ^ 0x4000]
                # the pool: how many players it counts for each club
                g.write(self.pool, b'\0' * 0x780)
                g.write(self.pool + mc.POOL_COUNTS, b'\0' * (4 * mc.POOL_CLUBS))
                counts = {}
                for c in [club] + sellers:
                    index = c & 0x3fff
                    if index < mc.POOL_CLUBS:
                        counts.setdefault(index, random.choice([0, 11, 22, 23, 23, 24, 24, 25, 30, 32, 40]))
                        g.write(self.pool + mc.POOL_COUNTS + 4 * index, struct.pack('<I', counts[index]))
                # the club ranking: records of (club, place, points, a second number, 0, level); four clubs in five are in it
                rows = [(c, random.randint(1, 499), random.choice([0, 984, 1464, 0xffff, random.randint(900, 1500)]),
                         random.choice(list(range(10)) * 3 + [10, 200]))
                        for c in dict.fromkeys([club] + sellers) if random.randint(0, 4)]
                rows += [(random.getrandbits(32), 1, 1200, 5) for _ in range(random.randint(0, 5))]
                random.shuffle(rows)
                broken = random.randint(0, 40) == 0              # a count the game cannot have: nobody is looked up
                g.write(ranking, b''.join(struct.pack('<IIHHHH', c, place, points, random.getrandbits(16), 0, lv) for c, place, points, lv in rows))
                g.write(ranking + mc.RANK_COUNT, struct.pack('<I', mc.RANK_MOST + 1 + random.choice([0, random.getrandbits(6), random.getrandbits(20)]) if broken else len(rows)))
                if not rows:
                    g.write(ranking, bytes(16))
                ranked = {} if broken else {c: (lv, points) for c, place, points, lv in reversed(rows)}
                # a club that is not in the ranking: the first record, as the game's own search gives it
                first_row = rows[0][3:1:-1] if rows else (0, 0)

                groups = {}                                      # club: its players by group, filled with the squads below

                def club_of(c):
                    lv, points = ranked.get(c, first_row)
                    return dict(id=c, level=lv, points=points, count=counts.get(c & 0x3fff),
                                groups=groups.setdefault(c, [0] * len(mc.GROUPS)))
                buyer = club_of(club)
                if not broken:                                   # the game's own search of the ranking finds the same record
                    for c in [club] + sellers:
                        found_at = g.call(RANKING_RECORD, [g.alloc(struct.pack('<I', c))], ecx=ranking)
                        assert (struct.unpack('<H', g.read(found_at + 8, 2))[0], g.read(found_at + 0xe, 1)[0]) == (
                            club_of(c)['points'], club_of(c)['level']), 'ranking'
                self.by_id.clear()
                bands.clear()
                # one player in four is put on a limit that chance alone meets too seldom: an id whose
                # draw for the age or for scouting is the buyer's number (`strict`, `knows`) or one less
                # (for a player without a contract: the first draw at which STRICT_FREE lets him pass, or
                # one less); a
                # rating at the line of his club's first team (KEEP_BEST) with an id whose draw is at
                # one end of what the club keeps there; an age at one end of the ages the buyer wants
                # (AGE_SHIFT). Own dice: the other players are those of every run
                limits = ()
                if t is not None and t.transfers:
                    mine = mc.persona(t, club, buyer['level'])
                    limits = tuple((factor, mc.gene(t, mine, mc.GENE_NAMES.index(name), club))
                                   for factor, name in ((mc.HASH_AGE, 'strict'), (mc.HASH_KNOWS, 'knows')))
                    # and in the winter month every other case gets a year in which the club's draw
                    # for buying in winter is its number `winter` or one less, if there is one
                    if today[1] == t.winter and self.dice.randint(0, 1):
                        winter = mc.gene(t, mine, mc.GENE_NAMES.index('winter'), club)
                        for year in self.dice.sample(range(2016, 2061), 45):
                            turn = (13 * mc.HASH_POSITION & mc.M32) ^ mc.club_key(club) ^ ((year | today[1] << 16) * mc.HASH_A & mc.M32)
                            if mc.draw(turn, mc.HASH_WINTER) in (winter - 1, winter):
                                today[0] = year
                                break
                lists, records, everyone, at = ({}, {}), [], [], self.entries
                keys = random.sample(range(1, 0x10000), 14)      # the low word of an id: what the game finds the record by
                for k in range(random.randint(1, 14)):
                    rec = self.squad[k]
                    o, age, position, ident = self.some_player()
                    ident = (ident[0] & 0xffff0000 | keys[k], ident[1])
                    x = random.randint(0, 4095)
                    # KNOWN_FAME: of eight players two get the popularity at which a player is known to
                    # all or one less, three a lower one (chance alone gives few of those: the game's
                    # numbers end near 1,100, the field at 4,095). Half of those at the number itself
                    # are known for the name alone and have nothing else in that dword (on_fame): a
                    # routine that asks "above" for "at or above" refuses only them
                    on_fame = False
                    if t is not None and t.transfers and 0 < t.known_fame < mc.MAX_KNOWN_FAME:
                        roll = self.dice.randint(0, 7)
                        x = (t.known_fame - roll if roll < 2 else self.dice.randint(0, t.known_fame - 1) if roll < 5 else x)
                        on_fame = roll == 0 and self.dice.randint(0, 1) == 0
                    self.player(rec, o, age, x, position, ident)
                    # status 0, 1 or 2 (with or without a contract); one in four is listed by his club
                    # (mark 29, 30 or both); one in eight is already in a deal and one in eight on
                    # loan: the game's own tests refuse those
                    deal, loan = random.randint(0, 7) == 0, random.randint(0, 7) == 0
                    status, mark = random.choice([0, 0, 0, 1, 2] * 3 + [3, 5, 6, 9, 10, 15]), random.choice([0, 0, 0, 0, 0, 0, 1, 2, 3])
                    if on_fame:                                  # a contract, no deal, not listed
                        status, deal, mark = 0, False, 0
                    g.write(rec + 0xb4, struct.pack('<II', x << 11 | status | deal << 4 | random.getrandbits(9) << 23,
                                                    loan << 28 | mark << 29 | random.getrandbits(28)))
                    his = random.choice(sellers * 3 + [mc.NO_CLUB])
                    if on_fame:                                  # and no club that could refuse to sell him
                        his = mc.NO_CLUB
                    g.write(rec + 0xa8, struct.pack('<I', his))
                    if limits and (on_fame or self.dice.randint(0, 3) == 0):
                        factor, limit = self.dice.choice(limits)
                        free_age = factor == mc.HASH_AGE and status in (1, 2)
                        if free_age:
                            limit = -(-limit * t.strict_free // 100)
                        limit -= self.dice.randint(0, 1)                 # the last draw on one side, the first on the other
                        other = mc.club_key(club)
                        edge = mine[self.dice.choice([mc.AGE_FROM, mc.AGE_TO])] + mc.age_shift(t, club) + self.dice.randint(-1, 1)
                        if on_fame:                              # the first scouting draw the club does not know
                            factor, limit = limits[1]
                        elif free_age:                           # always the draw: few players are of this kind
                            pass
                        elif self.dice.randint(0, 2) == 0 and 0 <= edge <= 63:
                            age, limit = edge, None              # with the id he has
                            word = struct.unpack('<I', g.read(rec + 0x1c, 4))[0]
                            g.write(rec + 0x1c, struct.pack('<I', word & ~(0x3f << 7) | age << 7))
                        elif his != mc.NO_CLUB and self.dice.randint(0, 1):
                            seller = club_of(his)
                            line = mc.eleven(t, seller['points'], seller['level']) - t.keep_from
                            above = self.dice.randint(0, 2)
                            if 40 <= line + above <= 99:
                                o = line + above
                                keeps = mc.gene(t, mc.persona(t, his, seller['level']), mc.GENE_NAMES.index('keeps'), his)
                                limit = keeps + self.dice.choice([0, above]) * t.keep_step - self.dice.randint(0, 1)
                                limit -= self.dice.choice([0, t.pressure_drop])      # SQUAD_PRESSURE: the other end
                                factor = mc.HASH_KEEPS
                                other = mc.club_key(his) ^ ((today[0] | today[1] << 16) * mc.HASH_A & mc.M32)
                        for _ in range(300 if limit is not None else 0):
                            new = (self.dice.getrandbits(16) << 16 | keys[k], self.dice.getrandbits(32) | 1)
                            if mc.draw(mc.player_key(new) ^ other, factor) == limit:
                                ident = new
                                break
                        g.write(rec + 0x2c, struct.pack('<II', *ident))
                        g.write(rec + 0x300, bytes([o]))
                    bands[rec] = random.choice([0, 3, 3, 5, 6, 6, 7, 7, 8])
                    self.by_id[keys[k]] = rec
                    i = random.randint(0, 1) if how == 'pick' else which
                    player = dict(rating=o, age=age, popularity=x, position=position, id=ident, status=status,
                                  listed=mark != 0, fits=not deal and not loan, band=bands[rec], set=i, deal=deal,
                                  club=None if his == mc.NO_CLUB else club_of(his))
                    lists[i].setdefault(random.randint(max(40, lowest - 1), highest), []).append(player)     # the lists are those of 99 to 40
                    everyone.append(player)
                    records.append(rec)
                for i in (0, 1):
                    for o in sorted(lists[i]):
                        begin = at
                        for p in lists[i][o]:
                            g.write(at, struct.pack('<II', *p['id']) + bytes(random.getrandbits(8) for _ in range(8)))
                            at += 16
                        g.write(self.pool + 0x3c0 * i + (99 - o) * 16, struct.pack('<III', begin, at, at))
                assert at <= self.entries + 16 * 64
                # the squads of the selling clubs, with three in four of their players on the lists
                team_at.clear()
                bench = iter(self.squads.sample(self.bench[1:], len(self.bench) - 1))
                for c, team in zip(dict.fromkeys(sellers), self.teams):
                    team_at[c] = team
                    club_of(c)['groups'][:] = self.squad_of(team, bench, [
                        (p['id'], p['position'], not p['deal']) for p in everyone
                        if p['club'] is not None and p['club']['id'] == c and self.squads.randint(0, 3)])
                g.write(self.found, struct.pack('<III', self.found_data, self.found_data, self.found_data + 64))
                g.write(self.plan, struct.pack('<II', club, kind) + b'\0' * 0x110)
                for cell, value in ((sel, which), (top, highest), (low, 0 if wide and how == 'pick' else lowest), (pos, 13),
                                    (flag, wide), (age_low, 0), (age_high, 99), (band, asked), (level_at, level)):
                    g.write(cell, struct.pack('<I', value))
                g.write(frame + 0x1b, bytes([wide]))
                g.write(frame + 0x1c, struct.pack('<I', level_at))
                args = [sel, top, low, pos, self.plan, 0, flag, self.found, age_low, age_high, band]
                before = [g.read(rec, 0x100) for rec in records]
                tables = None if how == 'other' else t
                site, back = random.choice(CHOOSE_CALLS)

                def search(i):
                    """what the routine knows of the search: the first of the two calls is the one
                    that returns to the first place (made-up frame) or that of set 1 (ai_pick_candidate)"""
                    first = i == 1 if how == 'pick' else back == mc.AI_PICK_RETURNS[0]
                    return dict(wide=bool(wide), first=first, band=asked, kind=kind, position=13, date=tuple(today[:2]))
                # every other time the ceiling of this level is put where one player is just
                # within the club's limit for him (he is taken), or 1 below that (he is not)
                edge = (tables is not None and level < mc.LEVELS and case % 2 == 0 and t.ceiling[level] != mc.NO_CEILING)
                if edge:
                    p = random.choice(everyone)
                    usual = t.ceiling[level]

                    def taken(amount):
                        t.ceiling[level] = amount
                        return mc.accepts(t, level, p, buyer, search(p['set']))
                    lo, hi = 0, mc.NO_CEILING - 1
                    if taken(hi):                                # nothing but the price can stand against him
                        while lo < hi:                           # the lowest ceiling with which he is within the limit
                            if taken((lo + hi) // 2):
                                hi = (lo + hi) // 2
                            else:
                                lo = (lo + hi) // 2 + 1
                        t.ceiling[level] = max(0, lo - random.randint(0, 1))
                    else:
                        t.ceiling[level] = usual
                    g.write(mc.CEILING_TAB + 4 * level, struct.pack('<I', t.ceiling[level]))

                def walk(tables, i, most=3):
                    """the first set (i = 1) has none of the game's tests of the status band"""
                    def fits(p):
                        return p['fits'] and (i == 1 or p['band'] >= asked and not (
                            p['status'] == 0 and asked == 0 and not p['listed'] and p['band'] > (
                                7 if g.read(mc.STAR_BAND_SITE, 3) == mc.STAR_BAND_SITE_NEW else 5)))
                    return [p['id'] for p in mc.candidates(tables, level, lists[i], lowest, highest, fits, most,
                                                           buyer, search(i))]

                def result(tables, most=3):
                    if how != 'pick':
                        return walk(tables, which, most)
                    return (walk(tables, 1, most) if kind not in (1, 4) else []) or walk(tables, 0, most)
                # the emulator keeps translated code together with the place it was told to stop at
                mu.ctl_remove_cache(mc.AI_PICK, PICK_SEARCHED + 16)
                # MLTransfers v11 sends the ceiling's stretch read into its own code, whose frames
                # these made-up cases do not set up: run the ceiling instruction of the plain game
                poke(g, 0x047d4e54, bytes.fromhex('a134427d04'))
                if t is not None and t.has_persona:        # persona routines/data occupy the sixth piece
                    poke(g, mc.CAVE_6, mc.image_6(t))

                if how == 'frame':
                    esp = frame - 0x60
                    mu.mem_write(esp - 0x1000, random.getrandbits(8 * 0x1000).to_bytes(0x1000, 'little'))   # what the stack held before
                    mu.mem_write(esp, struct.pack('<11I', *args))
                    for k in REG:
                        mu.reg_write(REG[k], random.getrandbits(32))
                    kept = {k: mu.reg_read(REG[k]) for k in ('ebx', 'esi', 'edi')}
                    mu.reg_write(REG['ecx'], self.pool)
                    mu.reg_write(UC_X86_REG_ESP, esp)
                    mu.reg_write(UC_X86_REG_EBP, frame)
                    if t is not None:
                        poke(g, mc.CAVE_6, mood_image(t))
                    mu.emu_start(site, back, count=STEPS)
                    assert mu.reg_read(UC_X86_REG_ESP) == esp + 0x2c and mu.reg_read(UC_X86_REG_EBP) == frame, 'stack'
                    assert all(mu.reg_read(REG[k]) == value for k, value in kept.items()), 'registers'
                    begin, end, room = struct.unpack('<III', g.read(self.found, 12))
                    assert begin == self.found_data and room == begin + 64
                elif how == 'pick':
                    # (result, position, plan, ?, lowest overall, level, lowest age, highest age, band); this in ecx
                    esp = STACK + STACK_SIZE - 0x1000
                    mu.mem_write(esp - 0x1000, random.getrandbits(8 * 0x1000).to_bytes(0x1000, 'little'))
                    mu.mem_write(esp, struct.pack('<10I', RETURN, self.found_data, pos, self.plan, 0, low, level_at,
                                                  age_low, age_high, band))
                    for k in REG:
                        mu.reg_write(REG[k], random.getrandbits(32))
                    mu.reg_write(REG['ecx'], self.pool)
                    mu.reg_write(UC_X86_REG_ESP, esp)
                    mu.reg_write(UC_X86_REG_EBP, random.getrandbits(32))
                    if t is not None:
                        poke(g, mc.CAVE_6, mood_image(t))
                    mu.emu_start(mc.AI_PICK, PICK_SEARCHED, count=STEPS)
                    assert mu.reg_read(UC_X86_REG_EBP) == esp - 4, 'frame'
                    begin, end, room = struct.unpack('<III', g.read(esp - 4 - 0x3c, 12))
                    # what the routine reads through the saved ebp: the "second search" byte and the level
                    assert g.read(esp - 4 + 0x1b, 1)[0] == wide and struct.unpack('<I', g.read(esp - 4 + 0x1c, 4))[0] == level_at
                else:
                    g.call(mc.AI_CANDIDATES, args, limit=STEPS, ecx=self.pool)
                    begin, end, room = struct.unpack('<III', g.read(self.found, 12))
                got = [struct.unpack('<II', g.read(a, 8)) for a in range(begin, end, 8)]
                want, free = result(tables), result(None)
                assert not wrong_calls, 'rating asked for with other arguments'
                assert got == want, (case, how, level, wide, which, kind, asked, lowest, highest, got, want, lists, buyer, today)
                assert len(got) <= 3
                assert [g.read(rec, 0x100) for rec in records] == before, 'a player record was written to'
                assert g.read(self.plan, 0x118) == struct.pack('<II', club, kind) + b'\0' * 0x110
                changed += want != free
                refused += sum(len(walk(None, i, 99)) - len(walk(tables, i, 99)) for i in ((0, 1) if how == 'pick' else (which,)))
                if tables is not None and t.pressure_drop:       # the same without SQUAD_PRESSURE: it only lets players go
                    with_it = sum(len(walk(tables, i, 99)) for i in ((0, 1) if how == 'pick' else (which,)))
                    drop, t.pressure_drop = t.pressure_drop, 0
                    self.pressed += with_it - sum(len(walk(tables, i, 99)) for i in ((0, 1) if how == 'pick' else (which,)))
                    t.pressure_drop = drop
                if edge:
                    t.ceiling[level] = usual
                    g.write(mc.CEILING_TAB + 4 * level, struct.pack('<I', usual))
        finally:                                             # also after a failed case: the harness as it was
            for address, _ in answers:
                del g.replaced[address]
            g.replaced[mc.PLAYER_BAND], g.replaced[RANKING_RECORD] = usual_band, usual_ranking
            g.replaced[mc.RATING] = usual_rating
            g.replaced[CLUB_RECORD], g.replaced[PLAYER_RECORD] = usual_team, usual_player
            if ceilings != (t.ceiling if t is not None else None):
                t.ceiling[:] = ceilings
                g.write(mc.CEILING_TAB, struct.pack('<%dI' % mc.LEVELS, *ceilings))
            v.clear()
            v.update(saved)
            g.top = self.heap
        return changed, refused

    def squad_of(self, team, bench, listed=(), sizes=(0, 3, 6, 9, 12, 20)):
        """Fills the record of a club with a squad: the players of `listed` (id pair, position,
        not in a deal?), one of `sizes` players on no list (records of `bench`; one in six in
        a deal: bit 4, 5 or both of +0xb4), up to two entries that are the game's "no player";
        one squad in four has entries past its count.
        -> how many of its players the routine of SQUAD_PRESSURE counts for each group."""
        g, dice = self.g, self.squads
        squad = list(listed)
        for _ in range(dice.choice(sizes)):
            rec, position, out = next(bench), dice.randint(0, 15), dice.choice([0] * 15 + [1, 2, 3])
            g.write(rec + 4, struct.pack('<I', dice.getrandbits(28) | position << 28))
            g.write(rec + 0xb4, struct.pack('<I', dice.getrandbits(32) & ~0x30 | out << 4))
            squad.append(((dice.getrandbits(32), 2 * self.bench.index(rec)), position, not out))
        squad += [((dice.getrandbits(32), 0), 0, False)] * dice.randint(0, 2)
        dice.shuffle(squad)
        counted = len(squad) - dice.choice([0, 0, 0, 1]) * dice.randint(0, len(squad))
        g.write(team, dice.getrandbits(8 * 0x520).to_bytes(0x520, 'little'))
        g.write(team + mc.TEAM_SQUAD, b''.join(struct.pack('<II', *ident) for ident, _, _ in squad))
        g.write(team + mc.TEAM_COUNT, struct.pack('<I', dice.getrandbits(32) & ~(0x7f << 9) | counted << 9))
        return [sum(counts and position < len(mc.POSITIONS) and mc.GROUP_OF[position] == k
                    for _, position, counts in squad[:counted]) for k in range(len(mc.GROUPS))]

    def pressure_cases(self, n, t):
        """The routine of SQUAD_PRESSURE alone, entered as the routine of the second piece
        enters it: a draw, `keeps` at the draw, one above, at the draw plus the drop, one
        above that, or anywhere up to 16,000; a player of any position, his club with a
        random squad of up to 70 entries (what a club record holds). The carry flag (the
        club keeps him) must be what money_cave.pressed_keeps gives; the squad is looked at
        only for a draw from `keeps` minus the drop to `keeps` minus 1, and then the club of
        the frame and each of its counted players once, in their order, in the mode data of
        the frame; ebx, esi, edi, ebp and the stack come back as they were.
        -> cases in which the club lets the player go for SQUAD_PRESSURE alone."""
        g, mu, dice = self.g, self.g.mu, self.squads
        usual_team, usual_player = g.replaced[CLUB_RECORD], g.replaced[PLAYER_RECORD]
        asked, team, rec = [], self.teams[0], self.squad[0]
        g.replaced[CLUB_RECORD] = (lambda g, a: (asked.append((mu.reg_read(REG['ecx']), a(0))), team)[1], usual_team[1])
        g.replaced[PLAYER_RECORD] = (lambda g, a: (asked.append((mu.reg_read(REG['ecx']), (a(0), a(1)))),
                                                   self.bench[a(1) >> 1])[1], usual_player[1])
        frame, esp, freed = self.pick_frame, STACK + STACK_SIZE - 0x1000, 0
        try:
            for case in range(n):
                club, position, draw = dice.getrandbits(32), dice.randint(0, 15), dice.randint(0, 99)
                keeps = max(0, draw + dice.choice([0, 1, t.pressure_drop, t.pressure_drop + 1, dice.randint(-100, 150),
                                                   dice.randint(150, 16000)]))
                groups = self.squad_of(team, iter(dice.sample(self.bench[1:], len(self.bench) - 1)), sizes=(0, 3, 6, 9, 12, 20, 33, 68))
                g.write(rec, dice.getrandbits(8 * 0xc0).to_bytes(0xc0, 'little'))
                g.write(rec + 4, struct.pack('<I', dice.getrandbits(28) | position << 28))
                g.write(frame - 0x3c, struct.pack('<II', club, frame - 0x800))
                g.write(frame - 0x800 - 8, struct.pack('<I', self.mode_data))
                mu.mem_write(esp - 0x100, dice.getrandbits(8 * 0x100).to_bytes(0x100, 'little') + struct.pack('<I', RETURN))
                start = dict(eax=keeps, ecx=draw, edx=dice.getrandbits(32), ebx=rec, esi=dice.getrandbits(32), edi=dice.getrandbits(32))
                for k, value in start.items():
                    mu.reg_write(REG[k], value)
                mu.reg_write(UC_X86_REG_ESP, esp)
                mu.reg_write(UC_X86_REG_EBP, frame)
                del asked[:]
                mu.emu_start(mc.PRESSURE_CODE, RETURN, count=STEPS)
                assert mu.reg_read(UC_X86_REG_EIP) == RETURN and mu.reg_read(UC_X86_REG_ESP) == esp + 4, 'stack'
                assert mu.reg_read(UC_X86_REG_EBP) == frame and all(mu.reg_read(REG[k]) == start[k] for k in ('ebx', 'esi', 'edi')), 'registers'
                want = mc.pressed_keeps(t, keeps, position, groups)
                assert mu.reg_read(UC_X86_REG_EFLAGS) & 1 == (draw < want), (case, draw, keeps, position, groups)
                looked = t.pressure_drop > 0 and keeps - t.pressure_drop <= draw < keeps and position < len(mc.POSITIONS)
                ids = struct.unpack('<140I', g.read(team + mc.TEAM_SQUAD, 0x230))
                count = struct.unpack('<I', g.read(team + mc.TEAM_COUNT, 4))[0] >> 9 & 0x7f
                assert asked == [(self.mode_data, club)] + [(self.mode_data, pair) for pair in zip(ids[:2 * count:2], ids[1:2 * count:2])
                                                            if pair[1]] if looked else not asked, 'squad looked at'
                freed += want <= draw < keeps
        finally:
            g.replaced[CLUB_RECORD], g.replaced[PLAYER_RECORD] = usual_team, usual_player
        return freed

    def prize_cases(self, n, t):
        """The two places of prize_step that pay a prize: what reaches the balance, the
        transfer budget and the account line."""
        g, frame = self.g, STACK + STACK_SIZE - 0x2000
        for case in range(n):
            amount = random.choice([0, 1, 99, 101, mc.CAP, 99999999, 100000000, 150000000, -1, -99, -5000,
                                    random.randint(1, 20000000), random.randint(1, 300000), random.randint(1, 300000)])
            number = random.choice(MODES)
            self.mode(number)
            before = [random.randint(-10 ** 9, 10 ** 9) for _ in range(3)]
            for at, value in zip((BALANCE, TRANSFER_BUDGET, SALARY_BUDGET), before):
                g.write(self.mode_data + at, struct.pack('<i', value))
            keep = {k: random.getrandbits(32) for k in ('ebx', 'esi', 'edi')}
            old_line = random.randint(0, 10 ** 6)
            g.write(self.line, struct.pack('<6I', 7, 99, old_line, 0, 0, 0))
            if case % 2:                                     # a league
                stage = random.randint(1, 24)
                g.write(frame - 0x30, struct.pack('<i', amount))
                g.write(frame - 0x34, struct.pack('<I', self.line))
                g.write(frame - 0x20, struct.pack('<I', stage))
                r, moved = self.piece(*PAY_LEAGUE, frame, **keep)
                line_amount = old_line + amount
                assert signed(r['eax']) == amount
            else:                                            # a cup
                stage = keep['esi'] = random.randint(0, 10)
                g.write(frame - 0x38, struct.pack('<i', amount))
                g.write(frame - 0x34, struct.pack('<I', self.line))
                r, moved = self.piece(*PAY_CUP, frame, eax=amount, **keep)
                line_amount = amount
            assert moved == 0 and r['ebp'] == frame and all(r[k] == keep[k] for k in keep), (case, moved, r, keep)
            line = struct.unpack('<3I', g.read(self.line, 12))
            assert line == (7, stage, line_amount & 0xffffffff) and g.read(self.line + 0x14, 1) == b'\1', (case, line)
            after = [signed(struct.unpack('<I', g.read(self.mode_data + at, 4))[0]) for at in (BALANCE, TRANSFER_BUDGET, SALARY_BUDGET)]
            want = mc.prize_paid(t, amount, number)
            assert (after[0] - before[0], after[1] - before[1], after[2] - before[2]) == want + (0,), (
                case, amount, number, after, before, want)
        self.mode(0x13)

    def income_cases(self, n, t):
        """The three amounts of yearly income: season_income and the amount by rank (whole
        functions), and the amount by club level in club_money_setup (a piece of it)."""
        g, v, frame = self.g, self.v, STACK + STACK_SIZE - 0x2000
        for case in range(n):
            v['popularity'] = random.choice([0, 138053, 138054, 149999, 150000, 150001, 236000, random.randint(0, 300000)])
            v['wages'] = random.choice([0, 1, 99, 100, 101, random.randint(0, 3000000), random.randint(0, 40000000), 0x7fffffff])
            field = random.choice([0, 399, 400, 401, random.randint(0, 5000), 0xffffffff])
            g.write(self.club + 4, struct.pack('<I', field))
            who, kept = random.getrandbits(32), {k: random.getrandbits(32) for k in ('esi', 'edi', 'ebx')}
            got = signed(g.call(SEASON_INCOME, [who], **kept))
            want = mc.season_income(t, v['popularity'], field, v['wages'])
            assert got == want, (case, v['popularity'], field, v['wages'], got, want)
            # club_popularity was asked for this club, and the function gives back the registers it must keep
            assert v['asked'] == who and {k: g.reg(k) for k in kept} == kept, (case, who, v['asked'], kept)
            v['rank'] = random.choice([1, 2, 250, 401, 402, 403, 404, random.randint(1, 500), random.randint(1, 500)])
            got = signed(g.call(RANK_INCOME, [100]))
            assert got == mc.rank_income(t, v['rank']), (case, v['rank'], got)
            level, p = random.randint(0, 9), random.randint(-10, 10)
            g.write(self.club + 0xe, bytes([level]))
            g.write(frame - 0x10, struct.pack('<I', self.clubid))
            keep = {'edi': random.getrandbits(32), 'edx': random.getrandbits(32)}
            r, moved = self.piece(*CAREER_INCOME, frame, eax=p + 10, ebx=self.mode_data, **keep)
            base = mc.career_income(t, level)
            assert r['esi'] == base and abs(signed(r['eax']) - (base + int(base * p / 100))) <= 1, (case, level, p, r)
            # the piece starts after four pushes of the function and holds the add that removes them
            assert moved == 16 and r['ebp'] == frame and r['edi'] == keep['edi'], (case, moved, r)
        v['wages'] = 0

    def grant_cases(self, n):
        """The yearly budget step on 28 and on 30 June, from the grade to the two grants (the
        game's own code; the module does not change it): against money_cave.june_grants."""
        g, v, frame = self.g, self.v, STACK + STACK_SIZE - 0x2000
        fractions = mc.june_constants(g.read)            # this build's own 0.6 / 0.4 (1.05: 0.39375 on 30 June)
        for case in range(n):
            grade, rank = random.randint(1, 6), random.randint(1, 200)
            wages = random.choice([1, random.randint(1, 10 ** 4), random.randint(10 ** 4, 5 * 10 ** 6), random.randint(10 ** 6, 5 * 10 ** 7)])
            v['top'] = random.choice([0, random.randint(0, 10 ** 6), random.randint(0, 9 * 10 ** 8)])
            flags = random.getrandbits(32)
            g.write(self.mode_data + 0x7077c, struct.pack('<I', flags))
            g.write(frame - 0x5b8, struct.pack('<I', self.mode_data))
            g.write(frame - 0x590, struct.pack('<I', rank))
            g.write(frame - 0x598, struct.pack('<I', wages))
            g.write(frame - 0x584, struct.pack('<I', 0))
            r, moved = self.piece(*GRANT_28, frame, depth=0x800, eax=grade)
            salary_grant = signed(struct.unpack('<I', g.read(frame - 0x584, 4))[0])
            want_s, _ = mc.june_grants(28, grade, rank, wages, v['top'], fractions=fractions)
            want_t = int(v['top'] * mc.f32((salary_grant + wages) / wages) / 5.0 * fractions[0])
            assert abs(salary_grant - want_s) <= 1 and abs(signed(r['eax']) - want_t) <= 1, (
                case, grade, rank, wages, v['top'], salary_grant, want_s, signed(r['eax']), want_t)
            after = struct.unpack('<I', g.read(self.mode_data + 0x7077c, 4))[0]
            # the two arguments of top_fees_sum stay on the stack; the function removes them later
            assert after == flags & ~0xf000000 | grade << 24 and moved == -8, (case, hex(flags), hex(after), moved)
        # 30 June: the same kind of piece, from the grade to the transfer grant
        for case in range(n):
            grade, rank = random.randint(0, 7), random.randint(1, 200)
            wages = random.choice([1, random.randint(1, 10 ** 4), random.randint(10 ** 4, 5 * 10 ** 6), random.randint(10 ** 6, 5 * 10 ** 7)])
            budget = random.choice([1, wages, random.randint(1, 10 ** 4), random.randint(10 ** 4, 5 * 10 ** 6), random.randint(10 ** 6, 5 * 10 ** 7)])
            extras = random.choice([(0.0, 0.0), (random.randint(-59, 41) / 100, random.randint(0, 50) / 100)])
            v['top'] = random.choice([0, random.randint(0, 10 ** 6), random.randint(0, 9 * 10 ** 8)])
            g.write(self.mode_data + 0xec, struct.pack('<I', budget))
            g.write(frame - 0x5b8, struct.pack('<I', self.mode_data))
            g.write(frame - 0x594, struct.pack('<I', grade))
            g.write(frame - 0x590, struct.pack('<I', rank))
            g.write(frame - 0x5b0, struct.pack('<I', wages))
            g.write(frame - 0x5a4, struct.pack('<f', extras[0]))
            g.write(frame - 0x5c8, struct.pack('<f', extras[1]))
            r, moved = self.piece(*GRANT_30, frame, depth=0x800)
            salary_grant = signed(struct.unpack('<I', g.read(frame - 0x59c, 4))[0])
            want_s, _ = mc.june_grants(30, grade, rank, wages, v['top'], budget, extras, fractions=fractions)
            want_t = int(v['top'] * mc.f32((salary_grant + budget) / budget) / 5.0 * fractions[1])
            # a salary budget of almost nothing makes the grant larger than 32 bits hold: the game keeps the low 32
            assert abs(salary_grant - want_s) <= 2 and abs(signed(r['eax'] - want_t)) <= 1 and moved == 0, (
                case, grade, rank, wages, budget, extras, v['top'], salary_grant, want_s, signed(r['eax']), want_t, moved)

    def bonus_routines(self, n, t):
        """The two bonus routines on their own: the result, and every other register as it was."""
        g, frame = self.g, STACK + STACK_SIZE - 0x2000
        for case in range(n):
            regs = {k: random.getrandbits(32) for k in REG}
            regs['esi'] = random.choice([0, 1000, 3000, 7500, 15000, random.randint(0, 20000)])
            a, b = random.randint(0, 40000), random.randint(0, 400000)
            g.write(frame - 0x50, struct.pack('<I', a))
            g.write(frame - 0x34, struct.pack('<I', b))
            g.write(frame - 0x400, struct.pack('<I', RETURN))
            want = dict(regs)
            if case % 2:
                r, moved = self.piece(mc.BONUS_R_CODE, RETURN, frame, **regs)
                want['esi'] = regs['esi'] * t.bonus // 100 + a
            else:
                r, moved = self.piece(mc.BONUS_END_CODE, RETURN, frame, **regs)
                want['eax'] = (a + b) * t.bonus // 100
            assert moved == 4 and r == dict(want, ebp=frame), (case, moved, r, want)

    def years_cases(self, t):
        g, v = self.g, self.v
        for age in range(64):
            v['age'] = age
            assert g.call(YEARS_LIMIT, [self.pid]) == mc.young_years(t, age), age
        v['age'] = 0


def test_budget_rebalancing():
    """Verify smart budget rebalancing with contract amortization in Python and Lua."""
    # 1. Python model:
    t0, s0 = 480137, 123735
    # Move 10M from transfers to salary (ratio 4.0: 10M -> 2.5M/yr)
    t1, s1 = mc.rebalance_budgets(t0, s0, transfer_delta_m=10.0, ratio=4.0)
    assert (t1, s1) == (380137, 148735), f"Failed transfer to salary: {t1}, {s1}"

    # Move 2.5M from salary back to transfers
    t2, s2 = mc.rebalance_budgets(t1, s1, salary_delta_m=2.5, ratio=4.0)
    assert (t2, s2) == (t0, s0), f"Failed salary to transfer symmetry: {t2}, {s2}"

    # Ratio 5.0 (5-year contract): 10M -> 2.0M/yr
    t3, s3 = mc.rebalance_budgets(t0, s0, transfer_delta_m=10.0, ratio=5.0)
    assert (t3, s3) == (380137, 143735), f"Failed ratio 5.0: {t3}, {s3}"

    # Overdraft / floor protection: moving 500M when we only have 48M
    t_floor, s_floor = mc.rebalance_budgets(t0, s0, transfer_delta_m=500.0, ratio=4.0)
    assert t_floor == 0, f"Transfer budget floor failed: {t_floor}"
    assert s_floor == s0 + int(round(t0 / 4.0)), f"Salary addition from clamped floor failed: {s_floor}"

    # 2. Lua module integration test via LuaRuntime:
    lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
    memory_store = {}

    def mem_read(addr, size):
        buf = bytearray()
        for i in range(int(size)):
            buf.append(memory_store.get(int(addr) + i, 0))
        return bytes(buf)

    def mem_write(addr, data):
        for i, b in enumerate(data):
            memory_store[int(addr) + i] = b

    # Mock mode structures
    MODE_OBJ = 0x20000000
    MODE_DATA = 0x30000000
    MENU_OBJ = 0x21000000

    mem_write(0x026503e0, struct.pack('<I', MODE_OBJ))
    mem_write(MODE_OBJ + 0x30, struct.pack('<I', MODE_DATA))
    mem_write(0x0264f3e8, struct.pack('<I', MENU_OBJ))
    mem_write(MENU_OBJ + 0x20, struct.pack('<I', 0x13))

    mem_write(MODE_DATA + 0xdddfc4, struct.pack('<i', 480137))
    mem_write(MODE_DATA + 0xdddfdc, struct.pack('<i', 123735))

    loader = lua.eval('''function(source, log, read, write)
        local env = { assert = assert, table = table, pairs = pairs, ipairs = ipairs, string = string,
                      math = math, tonumber = tonumber, tostring = tostring, unpack = unpack,
                      error = error, _VERSION = _VERSION, type = type,
                      log = log, memory = { read = read, write = write } }
        local f = loadstring(source)
        setfenv(f, env)
        return f()
    end''')

    source = open(MODULE, 'rb').read()
    mod = loader(source, lambda *a: None, mem_read, mem_write)

    # Test mod.rebalance: move 10M from transfers to salary
    ok, _ = mod.rebalance(10.0, None)
    assert ok, "mod.rebalance failed"
    got_t = struct.unpack('<i', mem_read(MODE_DATA + 0xdddfc4, 4))[0]
    got_s = struct.unpack('<i', mem_read(MODE_DATA + 0xdddfdc, 4))[0]
    assert (got_t, got_s) == (380137, 148735), f"Lua rebalance got: {got_t}, {got_s}"

    # Move 2.5M from salary back to transfers
    ok, _ = mod.rebalance(None, 2.5)
    assert ok, "mod.rebalance failed"
    got_t = struct.unpack('<i', mem_read(MODE_DATA + 0xdddfc4, 4))[0]
    got_s = struct.unpack('<i', mem_read(MODE_DATA + 0xdddfdc, 4))[0]
    assert (got_t, got_s) == (480137, 123735), f"Lua rebalance restore got: {got_t}, {got_s}"
    print("ok 0a: smart budget slider rebalances transfers and salaries with 4.0x contract amortization")


def test_budget_messages(exe):
    # Exercise the installed main message pump, not a direct call to the balance API.
    g = Game(exe)
    source = open(MODULE, encoding='utf-8').read()
    assert g.read(mk.SITE,6)==mk.OLD
    # A different mod owning these bytes must not be overwritten. Disabling only
    # the keys must leave that mod alone without disabling the rest of MLMoney.
    g.write(mk.BASE,b'X'); lines,_,writes=run(g,source)
    assert not writes and 'in use' in results(lines)[0]
    g.write(mk.SITE,b'X'*6)
    for enabled in (False,True):
        text = source if enabled else source.replace('local BUDGET_SLIDER = true','local BUDGET_SLIDER = false')
        lines,_,writes=run(g,text)
        assert results(lines)[0].startswith(INSTALLED)
        assert ((mk.SITE,6) in writes)==enabled and ((mk.BASE,mk.SIZE) in writes)==enabled
        if not enabled:
            assert g.read(mk.SITE,6)==b'X'*6 and g.read(mk.BASE,1)==b'X'
            g=Game(exe)
    if KEYSTONE:
        assert g.read(mk.BASE,len(mk.code()))==mk.code()
    pack=lambda x: struct.pack('<I',x)
    menu,holder,mode=g.alloc(size=0x24),g.alloc(size=0x34),g.alloc(size=0xdde000)
    g.write(MENU_OBJECT,pack(menu)); g.write(MODE_OBJECT,pack(holder)); g.write(holder+0x30,pack(mode))
    queue=[]; forwarded=[]; foreground=[42]
    def peek(g,arg):
        if not queue: return 0
        g.write(arg(0),queue.pop(0)); return 1
    g.replace(0x02bd1f49,lambda g,a:0); g.replace(0x03d62a90,lambda g,a:0)
    for slot,fn,n in [(0x047d7980,peek,20),(0x047d79b0,lambda g,a:1,4),
                      (0x047d7948,lambda g,a:foreground[0],0),
                      (0x047d78a0,lambda g,a:forwarded.append(g.read(a(0),28)) or 0,4)]:
        ptr=g.alloc(); g.write(slot,pack(ptr)); g.replaced[ptr]=fn,n
    def msg(key,flags=0,kind=0x100):
        return struct.pack('<7I',42,kind,key,flags,0,0,0)
    def budgets():
        return tuple(struct.unpack('<i',g.read(mode+offset,4))[0] for offset in (TRANSFER_BUDGET,SALARY_BUDGET))
    def send(*messages):
        queue.extend(messages); forwarded.clear(); g.call(0x02bd2639,limit=2000)
        assert forwarded==list(messages)
        return budgets()
    def start(t,s):
        for off,val in ((TRANSFER_BUDGET,t),(SALARY_BUDGET,s)):
            g.write(mode+off,struct.pack('<i',val))
    before,after=(480137,123735),(440137,133735)
    start(*before)
    for kind in (0x13,0x28):
        g.write(menu+0x20,pack(kind))
        assert send(msg(0x75),msg(0x75,1<<30),msg(0x75,kind=0x101))==after
        assert send(msg(0x76))==before
    foreground[0]=7; assert send(msg(0x75))==before
    foreground[0]=42; assert send(msg(0x74),msg(0x76,kind=0x104))==before
    g.write(menu+0x20,pack(0x14)); assert send(msg(0x76))==before
    g.write(menu+0x20,pack(0x13)); g.write(holder+0x30,pack(0)); assert send(msg(0x75))==before
    g.write(holder+0x30,pack(mode)); start(30,0); assert send(msg(0x75))==(0,8)
    start(40000,99999999); assert send(msg(0x75))==(40000,99999999)
    start(-1,10000); assert send(msg(0x76))==(-1,10000)
    print('ok 0b: real message pump forwards every message; F6/F7 taps work without file loads in both ML modes; repeats/focus/range guarded')


def main(exe=None):
    test_budget_rebalancing()
    if exe is None:
        return
    test_budget_messages(exe)
    random.seed(2017)
    source = two_modules()
    h = Harness(exe)
    g = h.g

    def old_salary(o, age, x, role, level, rank, band, field20, awards):
        return money.salary(min(o, 255), x, role, level, rank, band, field20, awards)

    def old_fee(o, age, x, position, ident, base, percent, keep):
        return money.fee(base, o, x & 0xfff, percent, keep)

    def new_salary(t):
        def f(o, age, x, role, level, rank, band, field20, awards):
            bonus = money.AGE_BONUS[band]
            return mc.salary(t, o, age, x, money.role_bonus(role, level), rank, bonus + field20 * 20 if bonus else 0, awards)
        return f

    def new_fee(t):
        return lambda o, age, x, position, ident, base, percent, keep: mc.fee(t, o, age, x, position, ident, base, percent, keep)

    def squad_fee(t):
        if t is None:
            return lambda o, age, x, position, ident, salary: money.fee(salary, o, x)
        return lambda o, age, x, position, ident, salary: mc.fee(t, o, age, x, position, ident)

    def check(t, n, squads, top=400000):
        """Every piece of the game the module can change, against money_cave.py with the
        settings t (None: against the game's own formulas). -> (cup cases, league cases)"""
        h.salary_cases(n, old_salary if t is None else new_salary(t))
        h.salary_cases(0, old_salary if t is None else new_salary(t), ranks=range(262))
        h.fee_cases(n, old_fee if t is None else new_fee(t))
        h.budget_cases(squads, squad_fee(t), t, top)
        cups = h.cup_cases(t)
        assert h.cup_other_mode() == mode28, 'the cup prizes of game mode 0x28 changed'
        leagues = h.league_cases(t)
        h.prize_cases(max(80, n // 5), t)
        h.years_cases(t)
        h.income_cases(max(100, n // 5), t)
        if t is not None and t.bonus is not None:
            h.bonus_routines(200, t)
        chosen = h.choose_cases(max(160, n // 4), t)
        # (the position need alone puts the routine in with nothing for it to refuse)
        assert (chosen[0] > 0) == (t is not None and (t.has_ceiling or t.sell or t.has_persona or bool(t.rivals))), chosen
        return cups, leagues

    def names(t):
        return [name for name, _, _, _ in t.sites()]

    def install(source, changed):
        """Runs the two modules on the clean game; checks what they read, wrote and reported."""
        h.restore()
        t = settings(source)
        lines, reads, writes = run(g, source)
        ceiling = t.transfers                                # only then the second piece of memory is touched
        assert changed.endswith(', ' + CEILING_LABEL) == t.has_ceiling, changed
        assert results(lines) == [INSTALLED + changed.replace(', ' + CEILING_LABEL, '') + '.', installed_t(t)], results(lines)
        used = {name: (at, old, new) for name, at, old, new in t.sites()}
        places = tuple((at, len(old)) for at, old, _ in used.values())
        assert inside(reads, READS + places + (READS_2 if ceiling else ())), reads
        assert inside(writes, CAVE + places + (CAVE_2 if ceiling else ())), writes
        assert g.read(mc.CAVE, mc.CAVE_SIZE) == mc.image(t), 'the tables or routines differ from money_cave.py'
        assert g.read(mc.CAVE_2, mc.CAVE_2_SIZE) == (cave2_want(t) if ceiling else b'\0' * mc.CAVE_2_SIZE), 'ceiling'
        assert g.read(mc.CAVE_3, mc.CAVE_3_SIZE) == (mc.image_3(t) if t.need else b'\0' * mc.CAVE_3_SIZE), 'need'
        assert ((mc.CAVE_3, mc.CAVE_3_SIZE) in writes) == t.need
        assert g.read(mc.CAVE_5, mc.CAVE_5_SIZE) == (mc.image_5(t) if ceiling else b'\0' * mc.CAVE_5_SIZE), 'squad pressure'
        got6, want6 = g.read(mc.CAVE_6, mc.CAVE_6_SIZE), cave6_want(t, source)
        if got6 != want6:
            d = [i for i in range(mc.CAVE_6_SIZE) if got6[i] != want6[i]]
            raise AssertionError('deal mood / move fit: %d bytes differ at %s..; got %s want %s' % (
                len(d), ', '.join(hex(mc.CAVE_6 + i) for i in d[:4]),
                got6[d[0]:d[0] + 12].hex(), want6[d[0]:d[0] + 12].hex()))
        for name, at, old, _ in mc.SITES:
            assert g.read(at, len(old)) == (used[name][2] if name in used else old), name
        assert [l.split()[1] + (' ' + l.split()[2] if l.split()[3] == 'at' else '') for l in lines if l.startswith('written:')] == list(used)
        return t, lines

    # 0. before the module: the game's own formulas (the harness itself is sound)
    mode28 = h.cup_other_mode()
    cups, leagues = check(None, 300, 40)
    h.grant_cases(2000)
    assert mc.june_grants(28, 1, 1, 2000000, 10000000) == (128400, 1277040) and mc.june_grants(30, 6, 1, 2000000, 10000000, 2000000) == (15999, 806399)
    assert (mc.season_income(None, 236000, 4, 999), mc.season_income(None, 0, 0), mc.rank_income(None, 403)) == (2445990, 298670, 1000)
    assert all(mc.cup_prize(None, c, s) == a for c, s, a in mc.GAME_CUP_ROWS) and len({r[:2] for r in mc.GAME_CUP_ROWS}) == mc.CUP_ROWS
    print('ok 0: without the module the emulated game gives the amounts of ../tools/money.py (salary with role, '
          'age band and award bonuses at every place of the club ranking; fee); its budget function adds twice '
          'the mean of the 16 highest fees and the wage bill plus twice the mean of the 16 highest salaries; '
          'cup_prize and league_prize give the game\'s lists (%d and %d cases); a prize goes to the balance '
          'only; the contract limit is 3 years up to age 23; the three amounts of yearly income are 25 x '
          'popularity - 670 x the club\'s number - 3,451,330 (whatever the wage bill), (403 - rank) x 5,000 and '
          '15,000 + 165,000 x club level; on 28 and on 30 June the yearly budget step gives the two grants of money_cave.june_grants '
          'for 2,000 cases each (to within 2); ai_candidates, the code that lists the players a computer club may '
          'sign, run whole through its two calls in ai_pick_candidate and, for three cases in eight, with '
          'ai_pick_candidate itself run from its first instruction to the end of its two searches, lists the '
          'first three players of the lists from the highest overall down who pass its tests (in a deal, on '
          'loan, the status band a slot asks for), whatever their value; ai_pick_candidate searches the first '
          'set of lists and then the second, a plan of kind 1 or 4 the second only, in the rating range of the '
          'club level, or from 99 down to 41 when the lowest overall handed in is 0' % (cups, leagues))

    # 1. the module as it is
    money_text, transfers_text = source.split(SPLIT)
    assert mc.lua_block(exe) in money_text, 'ROUTINES, SITES or CONTEXT of MLMoney.lua are not what money_cave.py makes'
    # MLTransfers.lua holds the v11 cave between money_cave's MOVE_FIT routine and its
    # MONEY section, so the generated block is checked as its two halves around it
    t_head, t_tail = mc.lua_block_transfers(exe).split('-- What MLMoney.lua must have put into its memory')
    assert t_head in transfers_text, 'ROUTINE, SITE, NEED_ROUTINES, NEED_SITES, PRESSURE_ROUTINE of MLTransfers.lua are not what money_cave.py makes'
    assert '-- What MLMoney.lua must have put into its memory' + t_tail in transfers_text, 'MONEY or CONTEXT of MLTransfers.lua are not what money_cave.py makes'
    assert 'eiling' not in money_text.split('local m = {}')[1], 'MLMoney.lua still holds a part of the ceiling'
    assert mc.build() == {name: getattr(mc, name) for name in [r[2] for r in mc.ROUTINES] + [
        'CEILING_BYTES', 'NEED_PLAN_BYTES', 'NEED_PICK_BYTES', 'INCOMING_BYTES', 'PRESSURE_BYTES',
        'MOOD_BYTES', 'MOVE_FIT_BYTES']} if KEYSTONE else True
    everything = ('values, salaries, transfer budget, cup prizes, league prizes, prizes into the transfer budget, '
                  'pay gap, salary bonuses, contract years, yearly income, national cup prizes, '
                  'price ceiling of the computer clubs')
    # the numbers of the game the ceiling goes by: the rating range by club level, the ranking places by level
    assert [g.call(mc.AI_MAX_OVERALL, [g.alloc(struct.pack('<I', i))]) for i in range(11)] == list(mc.WINDOW_TOP) + [74]
    assert [mc.level_of_place(p) for p in (1, 10, 11, 20, 21, 50, 51, 80, 81, 120, 121, 170, 171, 220, 221, 260, 261,
                                           300, 301, 650)] == [9, 9, 8, 8, 7, 7, 6, 6, 5, 5, 4, 4, 3, 3, 2, 2, 1, 1, 0, 0]
    t, lines = install(source, everything)
    print('\n'.join('    ' + l for l in lines))
    print('ok 1: MLMoney.lua and then MLTransfers.lua pass their checks, write only their own memory and the '
          'places they report, and what they wrote is what money_cave.py builds from the same settings')

    n = 3000
    cups, leagues = check(t, n, 150)
    assert (t.prize_share, t.gap, t.bonus, t.young_years) == (75, 3.0, 300, 5)
    assert mc.cup_prize(t, 2, 0) == 1058200 and mc.cup_prize(t, 2, 7) == 533200 and mc.league_prize(t, 17, 0, 1) == 531000
    assert mc.cup_prize(t, 3, 0) == 315600 and mc.cup_prize(t, 5, 0) == 322500         # television money: 2 and 3 only
    assert [mc.league_prize(t, i, 0, 1) for i in (19, 50, 18, 21, 29, 20, 22, 99)] == [
        584000, 711000, 742000, 147300, 80000, 47700, 26500, 531000]
    assert mc.league_prize(t, 21, 0, 22) == 33700 and mc.league_prize(t, 19, 2, 1) == 20000   # last number repeated; second division
    assert [mc.cup_prize(t, 23, st) for st in range(8)] == [39100, 29100, 14100, 14100, 4600, 2350, 1150, 0]
    assert (t.income, t.income_wages, mc.rank_income(t, 1), mc.career_income(t, 9)) == (None, 60, 2010000, 1500000)
    assert mc.season_income(t, 236000, 4, 2000000) == 2445990 + 1200000 and mc.season_income(t, 0, 0, 101) == 298670 + 60
    assert ('income 1' in names(t), 'income 2' in names(t), 'income 4' in names(t)) == (True, False, True)
    assert (t.talent[15], t.talent[19], t.talent[23], t.talent[24], t.talent_step, t.talent_max, t.talent_cap) == (
        62, 68, 76, 255, 6, 60, 400000)
    assert mc.prize_paid(t, 821200) == (821200, 615900) and mc.prize_paid(t, 821200, 0x12) == (821200, 0)
    print('ok 2: with the changes in, the game\'s code gives the amounts of money_cave.py: salary and fee for '
          '%d + %d random players (ratings 40 to 255, ages 0 to 63, every position, with and without awards '
          'and the random change) and for every place of the club ranking; the budgets of 150 squads of 0 to '
          '40 players; cup_prize for %d cases (competitions 0 to 100, stages 0 to 12, two game modes; mode '
          '0x28 keeps its own table); league_prize for %d cases (every list, place and half); the two places '
          'that pay a prize, in Master League and four other modes: balance, transfer budget, account line, '
          'registers and stack; the two bonus routines leave every other register as it was; the contract '
          'limit for every age; the three amounts of yearly income for %d cases each, with wage bills from 0 to '
          'the largest number; ai_candidates run whole for %d random sets of lists (club levels 0 to 9 and six '
          'numbers that are no level, both searches, both sets of lists, plans of every kind, any day, slots '
          'that ask for a status band; players without a contract, listed, in a deal and on loan, of any status '
          'band, of clubs with 0 to 40 counted players and of no club; buying and selling clubs anywhere in a '
          'made-up club ranking, named in CLUBS or not, some missing from the ranking, which the game\'s own '
          'search of the ranking answers as the routine does; the ceiling put where one player is just within '
          'the club\'s limit for him and 1 below that; three cases in eight with ai_pick_candidate itself run '
          'up to the end of its two searches, so that level, range, the mark of the second search and the '
          'place each search returns to are where the game puts them): it lists the players of '
          'money_cave.candidates (rivals, selling side, scouting, the persona of the buying club and of the selling '
          'club, the price), passes over the others and goes on, leaves stack, registers, player records and '
          'plan as the game does, and entered from anywhere else it lists as the game' % (
              n, n, cups, leagues, n // 5, max(160, n // 4)))

    # 3. the switches, and settings at their limits
    optional = ('SALARY', 'BUDGET_TRANSFER', 'BUDGET_SALARY', 'BUDGET_SLIDER', 'CUP', 'LEAGUE', 'LEAGUE_2', 'PRIZE_TO_BUDGET',
                'PAY_GAP', 'BONUS', 'YOUNG_YEARS', 'TALENT', 'INCOME', 'LEAGUE_BY_ID', 'CUP_NATIONAL', 'CUP_TV',
                'INCOME_WAGES', 'CEILING', 'SELL_SIDE', 'PERSONA', 'RIVALS', 'NEED', 'INCOMING', 'SPORTING_PROJECTS')

    def only(**kept):
        """The module with every optional part off but the ones named (None: as in the file)."""
        text = source
        for name in optional:
            if name not in kept:
                text = setting(text, name, '{ }' if name == 'RIVALS' else 'false')
            elif kept[name] is not None:
                text = setting(text, name, kept[name])
        return text

    t, _ = install(only(), 'values')
    assert len(t.sites()) == 1
    h.salary_cases(400, old_salary)
    h.fee_cases(400, new_fee(t))
    h.budget_cases(40, squad_fee(t), t)
    assert h.cup_cases(None) and h.league_cases(None)
    h.prize_cases(80, None)
    h.years_cases(None)
    second = '{\n    %s,\n}' % ', '.join('%g' % (7 - 0.25 * i) for i in range(24))
    alone = (('SALARY', None, 'salaries'), ('BUDGET_TRANSFER', None, 'transfer budget'), ('BUDGET_SALARY', '2.5', 'salary budget'),
             ('CUP', None, 'cup prizes'), ('LEAGUE', None, 'league prizes'), ('LEAGUE_2', second, 'league prizes'),
             ('PRIZE_TO_BUDGET', None, 'prizes into the transfer budget'), ('PAY_GAP', None, 'pay gap'),
             ('BONUS', None, 'salary bonuses'), ('YOUNG_YEARS', None, 'contract years'),
             ('INCOME', '150', 'yearly income'), ('INCOME_WAGES', None, 'yearly income'),
             ('CUP_NATIONAL', None, 'national cup prizes'), ('CEILING', None, 'price ceiling of the computer clubs'),
             # the two other parts of MLTransfers.lua: MLMoney.lua reports nothing for them
             ('SELL_SIDE', None, None), ('PERSONA', None, None), ('RIVALS', None, None), ('NEED', None, None),
             # these three change no place of their own: the talent bonus is part of the fee
             # routine, a list by league needs LEAGUE, television money needs CUP
             ('TALENT', None, None), ('LEAGUE_BY_ID', None, None), ('CUP_TV', None, None))
    for name, new, label in alone:
        t, _ = install(only(**{name: new}), 'values, ' + label if label else 'values')
        check(t, 150, 10)
        if name == 'LEAGUE_BY_ID':
            assert not t.league_rows and len(t.sites()) == 1
        if name == 'YOUNG_YEARS':
            assert t.young_years == 5 and mc.young_years(t, 23) == 5 and mc.young_years(t, 24) == 5 and mc.young_years(None, 23) == 3
    t, _ = install(only(LEAGUE=None, LEAGUE_BY_ID=None), 'values, league prizes')
    assert len(t.league_rows) == 11 and h.league_cases(t)
    t, _ = install(only(CUP=None, CUP_TV=None), 'values, cup prizes')
    assert mc.cup_prize(t, 2, 0) == 1058200 and h.cup_cases(t)
    for value in ('10', '99', '101', '1000'):
        t, _ = install(only(INCOME=value), 'values, yearly income')
        assert t.income == int(value) and names(t) == ['fee', 'income 1', 'income 2', 'income 3']
        h.income_cases(300, t)
    for value, percent in (('1', None), ('60', None), ('100', None), ('37', '250'), ('100', '10')):
        t, _ = install(only(INCOME_WAGES=value, **({'INCOME': percent} if percent else {})), 'values, yearly income')
        assert t.income_wages == int(value) and names(t) == (
            ['fee', 'income 1', 'income 2', 'income 3', 'income 4'] if percent else ['fee', 'income 1', 'income 4'])
        h.income_cases(300, t)
    assert mc.rank_income(t, 1) == 201000 and mc.season_income(t, 236000, 4, 1000000) == 244599 + 1000000
    for knots, step, most, cap in (('{ { 0, 0 }, { 63, 0 } }', '50', '200', '999'), ('{ { 30, 254 } }', '6', '60', '40'),
                                   ('{ { 16, 40 }, { 40, 99 } }', '1', '200', '0.5'), ('{ { 20, 70 } }', '0', '60', '40')):
        text = setting(setting(setting(setting(only(), 'TALENT', knots), 'TALENT_STEP', step), 'TALENT_MAX', most), 'TALENT_CAP', cap)
        t, _ = install(text, 'values')
        h.fee_cases(600, new_fee(t))
    rows = '{\n    %s,\n}' % ', '.join('{ %d, %s }' % (i, '{ 650, 0.01, 0, 3 }' if i % 2 else '1000') for i in range(1, 13))
    t, _ = install(setting(only(LEAGUE=None), 'LEAGUE_BY_ID', rows), 'values, league prizes')
    assert len(t.league_rows) == 12 and mc.league_prize(t, 1, 0, 1) == 6500000 and mc.league_prize(t, 1, 0, 9) == 30000
    assert mc.league_prize(t, 12, 0, 1) == 5310000 and mc.league_prize(t, 13, 0, 1) == 531000
    h.league_cases(t)
    national = '{ 2000, 0.001, 7, 0.5, 0.25, 0.125 }'
    t, _ = install(only(CUP_NATIONAL=national), 'values, national cup prizes')
    assert [mc.cup_prize(t, 23, st) for st in range(8)] == [20000000, 10, 70000, 70000, 5000, 2500, 1250, 0]
    h.cup_cases(t)
    # the ceiling: without the rating rule; a group without a ceiling; the lowest and the highest amounts
    for amounts, rating in ((None, 'false'), ('{ 0, 100, 50, 28, 18, 12, 8, 6, 4.5, 0 }', 'true'),
                            ('{ 9999, 0.01, 0, 0.5, 1, 2, 3, 9999, 0.01, 0.02 }', 'true'),
                            ('{ 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 }', 'true'), ('{ 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01 }', 'false')):
        t, lines = install(setting(only(CEILING=amounts), 'CEILING_RATING', rating), 'values, price ceiling of the computer clubs')
        assert t.ceiling_top == (list(mc.WINDOW_TOP) if rating == 'true' else [255] * 10)
        prefix = '  second search: no player rated above' if rating == 'true' else '  second search: from rating 99'
        assert any(line.startswith(prefix) for line in lines), prefix
        assert h.choose_cases(500, t)[0] > 0
    assert t.ceiling == [100] * 10
    # the four numbers of the limit: the hard ceiling of version 5, each part alone, all at their limits
    for stretch, need, listed, free in ((0, 0, 100, 100), (50, 0, 100, 100), (0, 30, 100, 100), (0, 0, 70, 100),
                                        (0, 0, 100, 50), (300, 300, 0, 0), (17.4, 299.6, 99, 1)):
        text = only(CEILING=None)
        for name, new in (('CEILING_STRETCH', stretch), ('CEILING_NEED', need), ('CEILING_LISTED', listed), ('CEILING_FREE', free)):
            text = setting(text, name, str(new))
        t, lines = install(text, 'values, price ceiling of the computer clubs')
        assert (t.ceiling_stretch, t.ceiling_need, t.ceiling_listed, t.ceiling_free) == tuple(
            int(x + 0.5) for x in (stretch, need, listed, free))
        expected = ('  above the ceiling: the chance falls to none at %d percent above it; a club in need '
                    'counts its ceiling %d percent higher; a listed player counts at %d percent of his '
                    'value, a player without a contract at %d percent' % (
                        t.ceiling_stretch, t.ceiling_need, t.ceiling_listed, t.ceiling_free))
        assert expected in lines, expected
        if (stretch, need) == (0, 0):
            assert all(mc.limit(t, level, (random.getrandbits(32), random.getrandbits(32)), random.getrandbits(32),
                                random.randint(0, 1)) == t.ceiling[level] for level in range(10) for _ in range(50))
        assert h.choose_cases(400, t)[0] > 0
    t, _ = install(only(CEILING=None), 'values, price ceiling of the computer clubs')
    assert (t.ceiling_stretch, t.ceiling_need, t.ceiling_listed, t.ceiling_free) == (50, 30, 70, 75)
    # 200 millions, a club in need, every step of the hash: from 260 millions to just under 390
    reach = sorted({mc.limit(t, 9, (i, 0), 0, True) for i in range(4000)})
    assert len(reach) == 256 and reach[0] == 2600000 and reach[-1] == 2600000 + 2600000 * (255 * 50) // 25600
    cheap, dear = (dict(rating=o, age=27, popularity=0, position=5, id=(0, 0)) for o in (60, 99))
    assert mc.accepts(t, 0, cheap, dict(id=5, level=0, points=0, count=99)) and not mc.accepts(
        t, 0, dear, dict(id=5, level=0, points=0, count=99))
    # the other parts of MLTransfers.lua, alone and together, with their numbers at the limits
    # (KEEP_BEST, KNOWN_FROM, AGE_SHIFT, KNOWN_FAME, STRICT_FREE: as in the file, at their lowest,
    # off (version 3 for the last two), and three more)
    for case, (spread, strength, winter, squad, scouting, keep, known, shift, fame, strict_free) in enumerate((
            ('0', '{ 0.0533, 9.45 }', '0', '0', 'true', (4, 12, 2), 80, 2, 600, 35),
            ('50', '{ 0.5, 99 }', '12', '32', 'false', (99, 100, 99), 0, 5, 0, 0),
            ('20', '{ 0, 0 }', '1', '23', 'true', (0, 0, 0), 100, 0, 4096, 100),
            ('33.4', '{ 0.02, 40 }', '9', '25', 'true', (10, 3, 0), 70, 1, 300, 25),
            ('20', '{ 0.0533, 9.45 }', '9', '23', 'false', (0, 100, 99), 55, 5, 4095, 99),
            ('20', '{ 0.0533, 9.45 }', '9', '23', 'true', (6, 20, 5), 75, 3, 1000, 75))):
        text = only(PERSONA=None, **dict(([('CEILING', None)] if case % 2 else []) + ([('SELL_SIDE', None)] if case % 3 else [])
                                         + ([] if case % 2 else [('RIVALS', None)])))
        for name, new in (('PERSONA_SPREAD', spread), ('STRENGTH', strength), ('WINTER_MONTH', winter), ('SQUAD_NEED', squad),
                          ('SCOUTING', scouting), ('KEEP_BEST', '{ %d, %d, %d }' % keep), ('KNOWN_FROM', str(known)),
                          ('AGE_SHIFT', str(shift)), ('KNOWN_FAME', str(fame)), ('STRICT_FREE', str(strict_free))):
            text = setting(text, name, new)
        t, lines = install(text, 'values, ' + CEILING_LABEL if case % 2 else 'values')
        assert (t.known_fame, t.strict_free) == (fame, strict_free)
        assert ('  players of a popularity of %d or more are known to every club; for a player without a contract '
                '%d percent of `strict` count' % (fame, strict_free)) in lines
        assert (t.has_ceiling, t.sell, t.has_persona, t.scouting) == (bool(case % 2), bool(case % 3), True, scouting == 'true')
        assert len(t.rivals) == (0 if case % 2 else 61)
        assert (t.persona_range, t.winter, t.squad) == (20 * int(float(spread) + 0.5), int(winter), int(squad))
        assert ((t.keep_from, t.keep_step, t.keep_bigger), t.known, t.age_shift) == (keep, known, shift)
        assert ('  players rated %d or more are known to every club; the ages of a persona are moved by up to %d years '
                'from club to club' % (known, shift)) in lines
        assert (('  a club keeps its first team: for each rating point a player stands above its eleven minus %d, %d '
                 'percent more often; not against a buyer whose eleven is %d or more points better' % keep) if keep[1]
                else '  a club keeps its first team no more often than its other players (KEEP_BEST is off)') in lines
        assert {mc.age_shift(t, c) for c in range(3000)} == set(range(-shift, shift + 1))
        assert len(t.genes) == 14 and len(t.hand) == 183 and t.genes[0] == mc.NEUTRAL
        assert all(record[mc.GENE_NAMES.index('knows')] == 255 for record in t.genes) == (scouting == 'false')
        assert h.choose_cases(500, t)[0] > 0
    # the ages alone, moved by up to 2 and up to 5 years: nearly every refusal is one for the age
    for shift in (2, 5):
        text = only(PERSONA=None)
        for name, new in ages_alone(shift):
            text = setting(text, name, new)
        t, lines = install(text, 'values')
        assert t.age_shift == shift and len(t.genes) == 6 and not t.hand and not t.scouting
        chosen = h.choose_cases(300, t)
        assert chosen[1] > 300, chosen
    # SQUAD_PRESSURE: off; a drop of 0; limits no squad is above; limits every squad is above; a small
    # drop without KEEP_BEST; numbers that are rounded. Its routine alone for 3,000 cases each, then
    # the choosing code with clubs that refuse for what the selling club keeps and little else, with
    # and without the selling side. Counted: the cases, and the players on the lists, in which a
    # club lets a player go for SQUAD_PRESSURE alone
    pressures = (('false', [0] * 4, 0), ('{ positions = { GK = 3, DF = 8, MF = 9, FW = 6 }, keeps_drop = 0 }', [3, 8, 9, 6], 0),
                 ('{ positions = { GK = 99, DF = 99, MF = 99, FW = 99 }, keeps_drop = 100 }', [99] * 4, 100),
                 ('{ positions = { GK = 0, DF = 0, MF = 0, FW = 0 }, keeps_drop = 100 }', [0] * 4, 100),
                 ('{ positions = { GK = 1, DF = 2, MF = 4, FW = 3 }, keeps_drop = 10 }', [1, 2, 4, 3], 10),
                 ('{ keeps_drop = 24.5, positions = { FW = 3.4, MF = 2.5, DF = 2, GK = 0 } }', [0, 2, 3, 3], 25))
    freed = []
    for case, (pressure, limits, drop) in enumerate(pressures):
        text = setting(only(PERSONA=None, **({'SELL_SIDE': None} if case % 2 else {})), 'SQUAD_PRESSURE', pressure)
        for name, new in keeps_alone() + ([('KEEP_BEST', '{ 0, 0, 0 }')] if case == 4 else []):
            text = setting(text, name, new)
        t, lines = install(text, 'values')
        assert (t.pressure_limits, t.pressure_drop) == (limits, drop)
        assert (('  squad pressure: a club with more than %d goalkeepers, %d defenders, %d midfielders or %d forwards '
                 'counts `keeps` %d lower for a player of that group' % (*limits, drop)) if drop
                else '  squad pressure: off; a club keeps a player the same however many it has for his position') in lines
        h.pressed = 0
        freed.append((h.pressure_cases(3000, t), h.pressed))
        assert h.choose_cases(500, t)[0] > 0
        freed[-1] = (freed[-1][0], h.pressed)
    assert freed[:3] == [(0, 0)] * 3 and min(direct for direct, _ in freed[3:]) > 50 and freed[3][1] > 20, freed
    # the model itself, with the numbers of the file: a club with one player too many of a group lets
    # players of that group go that it keeps otherwise, and no player of another group (the buyer's
    # slot asks for a status band: the buyer then looks everywhere, at any age)
    t, _ = install(only(PERSONA=None), 'values')
    assert (t.pressure_limits, t.pressure_drop) == ([3, 8, 9, 6], 40)
    two = [dict(id=c, level=5, points=1200, count=30) for c in (0x00194321, 0x00191234)]

    def let_go(position, squad):
        n = 0
        for i in range(1500):
            p = dict(rating=random.randint(55, 70), age=25, popularity=0, position=position, id=(i, 1))
            usual, pressed = (mc.accepts(t, 5, dict(p, club=dict(two[0], groups=groups)), two[1], dict(band=6))
                              for groups in ([3, 8, 9, 6], squad))
            assert usual <= pressed                              # a larger squad never makes a club keep a player
            n += usual != pressed
        return n
    freed_by = [let_go(position, squad) for position, squad in ((0, [4, 8, 9, 6]), (2, [3, 9, 9, 6]), (5, [3, 8, 10, 6]),
                                                              (12, [3, 8, 9, 7]), (12, [9, 9, 10, 6]), (13, [9, 9, 10, 7]))]
    assert min(freed_by[:4]) > 20 and freed_by[4:] == [0, 0], freed_by
    # the rivals alone and with each other part: 64 pairs among 12 clubs (every club has many
    # rivals, and many pairs stand twice or the other way round), one pair, 64 pairs of 128 clubs
    def some_rivals(pairs, clubs):
        ids = random.sample(range(1, mc.POOL_CLUBS), clubs)
        ids = [random.getrandbits(18) << 14 | c for c in ids]
        return '{\n%s\n}' % '\n'.join('    { %s, %s },' % tuple(
            random.choice(['0x%08x', '%d']) % c for c in (random.sample(ids, 2) if clubs < 2 * pairs else ids[2 * k:2 * k + 2]))
            for k in range(pairs))
    for case, (pairs, clubs) in enumerate(((64, 12), (1, 2), (64, 128), (64, 12), (20, 9), (64, 30))):
        others = (), ('CEILING',), ('SELL_SIDE',), ('PERSONA',), ('CEILING', 'SELL_SIDE'), ('CEILING', 'SELL_SIDE', 'PERSONA')
        t, lines = install(only(RIVALS=some_rivals(pairs, clubs), **{name: None for name in others[case]}),
                           'values, ' + CEILING_LABEL if 'CEILING' in others[case] else 'values')
        assert len(t.rivals) == pairs and t.transfers and (t.has_ceiling, t.sell, t.has_persona) == tuple(
            name in others[case] for name in ('CEILING', 'SELL_SIDE', 'PERSONA'))
        assert ('rivals: %d pairs of clubs do not buy each other\'s players who have a contract' % pairs) in lines
        chosen = h.choose_cases(600, t)
        assert chosen[0] > (0 if pairs == 1 else 20), chosen
    # 1 to 15 personas with any numbers, lists of 1 to 8 names for the ten groups, 0 to 192 named clubs
    for count, clubs in ((15, 192), (1, 0), (7, 1), (15, 40)):
        kinds = some_archetypes(count)
        groups = '{\n%s\n}' % '\n'.join('    { %s },' % ', '.join(
            '"P%d"' % random.randint(1, count) for _ in range(random.choice([1, 8, random.randint(1, 8)]))) for _ in range(10))
        ids = [random.getrandbits(18) << 14 | random.randint(1, mc.POOL_CLUBS - 1) for _ in range(clubs)]
        ids[len(ids) // 2:] = ids[:len(ids) - len(ids) // 2] if clubs == 40 else ids[len(ids) // 2:]      # each id twice: the last counts
        named = '{\n%s\n}' % '\n'.join('    { %s, "P%d" },' % (random.choice(['0x%08x', '%d']) % c, random.randint(1, count)) for c in ids)
        text = source
        for name, new in (('ARCHETYPES', archetypes_text(kinds)), ('PERSONA_GROUPS', groups), ('CLUBS', named if clubs else '{ }'),
                          ('PERSONA_SPREAD', random.choice(['0', '50', '20'])),
                          ('KEEP_BEST', '{ %d, %d, %d }' % (random.randint(0, 20), random.choice([0, 100, random.randint(1, 30)]),
                                                            random.choice([0, 99, random.randint(0, 10)]))),
                          ('KNOWN_FROM', str(random.choice([0, 100, random.randint(40, 99)]))),
                          ('AGE_SHIFT', str(random.randint(0, 5))),
                          ('KNOWN_FAME', str(random.choice([4096, random.randint(1, 4095), random.randint(200, 1100)]))),
                          ('STRICT_FREE', str(random.choice([0, 100, random.randint(1, 99)])))):
            text = setting(text, name, new)
        t, lines = install(text, everything)
        assert (len(t.genes), len(t.hand)) == (count + 1, clubs)
        assert all(len(set(row)) == 1 for row in t.by_level) if count == 1 else True
        if clubs == 40:
            assert all(mc.persona_index(t, c, 0) == [i for cc, i in t.hand if cc == c][-1] for c in ids)
        assert h.choose_cases(700, t)[0] > 0
    t, lines = install(source, everything)
    assert [l for l in lines if l.startswith('club personas')] == [
        'club personas: 13 personas, 183 clubs named, the others by their place in the club ranking; each number up to 20 '
        'percent lower or higher from club to club']
    assert sum(l.startswith('  ') and 'looks first: free' in l for l in lines) == 13
    assert not any('name a club that a later entry names again' in l for l in lines)
    assert ((t.keep_from, t.keep_step, t.keep_bigger), t.known, t.age_shift) == ((4, 12, 2), 70, 2)
    assert (t.known_fame, t.strict_free) == (400, 35)
    twice = settings(source).hand[7][0]
    _, lines = install(source.replace('local CLUBS = {', 'local CLUBS = {\n    { 0x%08x, "Crisis" },' % twice), everything)
    assert ('  note: 1 entries of CLUBS name a club that a later entry names again; the last entry of a club counts') in lines
    t, lines = install(source, everything)
    assert 'selling side: a player whose club does not let him go takes no place on a buyer\'s list' in lines
    assert 'rivals: 61 pairs of clubs do not buy each other\'s players who have a contract' in lines and len(t.rivals) == 61
    assert len({frozenset(pair) for pair in t.rivals}) == 61 and all(a != b for a, b in t.rivals)
    t = settings(setting(source, 'CEILING', '{ 9999, 0.01, 0, 0.5, 1, 2, 3, 9999, 0.01, 0.02 }'))
    assert t.ceiling == [200, 100, 99990000, 30000, 20000, 10000, 5000, mc.NO_CEILING, 100, 99990000]
    both = setting(setting(source, 'BUDGET_SALARY', '2.5'), 'BUDGET_TRANSFER', '0.1')
    t, _ = install(both, everything.replace('transfer budget, cup', 'transfer budget, salary budget, cup'))
    assert (t.budget_transfer, t.budget_salary) == (10, 250)
    h.budget_cases(60, squad_fee(t), t)
    h.salary_cases(200, new_salary(t))
    plain = setting(setting(setting(setting(source, 'SPREAD', '0'), 'POSITION', '{ %s }' % ', '.join(
        '%s = 100' % p for p in mc.POSITIONS)), 'SALARY_AGE', '{\n    { 20, 100 },\n}'), 'TALENT', 'false')
    t, _ = install(plain, everything)
    h.fee_cases(400, lambda o, age, x, position, ident, base, percent, keep: mc.fee(t, o, age, x, 5, (0, 0), base, percent, keep))
    for o, age, x in ((89, 30, 955), (94, 25, 0), (70, 19, 3000)):
        first = min(mc.CAP, t.value[o] * t.age[age] // 100)
        assert mc.fee(t, o, age, x) == first + first * x * t.fame // 100000      # the formula written out once more
    t, _ = install(setting(plain, 'TALENT', '{ { 16, 62 }, { 18, 66 }, { 20, 70 }, { 22, 74 }, { 23, 76 } }'), everything)
    h.fee_cases(400, lambda o, age, x, position, ident, base, percent, keep: mc.fee(t, o, age, x, 5, (0, 0), base, percent, keep))
    #          rating, age: percent more (6 per point above 68 at 19, 72 at 21; at most 60), and the 40 million limit
    for o, age, more in ((68, 19, 0), (70, 19, 12), (75, 19, 42), (80, 19, 60), (75, 21, 18), (80, 24, 0), (60, 16, 0)):
        first = t.value[o] * t.age[age] // 100
        assert mc.fee(t, o, age, 0) == first + first * more // 100 and first * more // 100 < 400000, (o, age)
    assert mc.fee(t, 90, 18, 0) == t.value[90] * t.age[18] // 100 + 400000
    gaps = ('1', '1.5', '2', '2.75', '7.3', '10')
    for gap in gaps:                                         # the club factor at every place, for several gaps
        t, _ = install(setting(source, 'PAY_GAP', gap), everything)
        assert t.gap == float(gap)
        h.salary_cases(0, new_salary(t), ranks=list(range(262)) * 2)
    for share, bonus, years in (('1', '0', '1'), ('33', '1', '2'), ('100', '1000', '4')):
        t, _ = install(setting(setting(setting(source, 'PRIZE_TO_BUDGET', share), 'BONUS', bonus), 'YOUNG_YEARS', years), everything)
        assert (t.prize_share, t.bonus, t.young_years) == (int(share), int(bonus), int(years))
        h.salary_cases(300, new_salary(t))
        h.prize_cases(200, t)
        h.years_cases(t)
    limits = source
    cup_limits = '{\n%s}' % ''.join('    { %d, %d, %s },\n' % (c, st, ('2000', '0.001', '1234.567')[i % 3])
                                    for i, (c, st, _) in enumerate(mc.GAME_CUP_ROWS))
    for name, new in (('VALUE', '{\n    { 40, 900 }, { 99, 20000 },\n}'), ('AGE', '{\n    { 10, 300 }, { 50, 0 },\n}'),
                      ('POSITION', '{ %s }' % ', '.join('%s = %d' % (p, 200 - 15 * i) for i, p in enumerate(mc.POSITIONS))),
                      ('SPREAD', '30'), ('FAME', '100'), ('SALARY', '{\n    { 40, 500 }, { 99, 100000 },\n}'),
                      ('SALARY_AGE', '{\n    { 10, 200 }, { 50, 0 },\n}'), ('BUDGET_TRANSFER', '10'), ('BUDGET_SALARY', '10'),
                      ('CUP', cup_limits), ('LEAGUE', '{\n    %s,\n}' % ', '.join(['2000', '0'] * 11)),
                      ('LEAGUE_2', '{\n    %s,\n}' % ', '.join(['0', '2000', '0.004'] * 8)), ('PRIZE_TO_BUDGET', '100'),
                      ('PAY_GAP', '10'), ('BONUS', '1000'), ('YOUNG_YEARS', '1'), ('INCOME', '1000'), ('INCOME_WAGES', '100'),
                      ('TALENT', '{ { 0, 0 }, { 63, 0 } }'), ('TALENT_STEP', '50'), ('TALENT_MAX', '200'), ('TALENT_CAP', '999'),
                      ('CUP_TV', '{ { 2, 2000 }, { 3, 0 } }'), ('CUP_NATIONAL', '{ 2000, 0.001, 2000, 0.001, 1234.567, 2000 }'),
                      ('CEILING', '{ 9999, 0.01, 0, 0.5, 1, 2, 3, 9999, 0.01, 0.02 }'),
                      ('CEILING_STRETCH', '300'), ('CEILING_NEED', '300'),
                      ('LEAGUE_BY_ID', '{\n    %s,\n}' % ', '.join(
                          '{ %d, %s }' % (i, '{ %s }' % ', '.join(['650', '0'] * 11) if i % 2 else '1000') for i in range(17, 29)))):
        limits = setting(limits, name, new)
    t, _ = install(limits, everything.replace('transfer budget, cup', 'transfer budget, salary budget, cup'))
    assert max(t.value) == mc.CAP and max(t.salary) == mc.MAX_SALARY and max(t.age) == 300 and max(t.salary_age) == 200
    assert sorted({r[2] for r in t.cup_rows}) == [10, 12345670, 20000000] and max(t.league) == max(t.league_2) == 20000000
    assert (t.income, t.talent_step, t.talent_max, t.talent_cap, min(t.talent), len(t.league_rows)) == (1000, 50, 200, 9990000, 0, 12)
    assert t.income_wages == 100
    assert max(max(w) for _, w in t.league_rows) == 0xffff and t.national == [20000000, 10, 20000000, 10, 12345670, 20000000]
    check(t, 1500, 150, top=mc.CAP)
    print('ok 3: with every optional part switched off only the fee place is written and salary, prizes and '
          'contract limit are the game\'s own; each of the %d optional parts switched on alone changes its '
          'own places and nothing else; BUDGET_SALARY changes the salary budget; with spread, position and '
          'salary age switched off the value is VALUE x AGE plus popularity; PAY_GAP = %s give the club '
          'factor of money_cave.py at every place of the ranking; with every setting at its limit the code '
          'and money_cave.py still agree; the ceiling without the rating rule, with groups without a ceiling, '
          'with none at all (the rating rule alone) and with the lowest amount everywhere; the hard ceiling of '
          'version 5 (CEILING_STRETCH = 0, CEILING_NEED = 0, CEILING_LISTED = CEILING_FREE = 100), each of the '
          'four alone, and all four at their limits; the rivals alone and with each other part, 1 to 64 pairs '
          'among 2 to 128 clubs; MLTransfers.lua with the personas alone, with the selling '
          'side, with the ceiling, with and without scouting, PERSONA_SPREAD 0 to 50, STRENGTH, WINTER_MONTH, '
          'SQUAD_NEED, KEEP_BEST, KNOWN_FROM, AGE_SHIFT, KNOWN_FAME and STRICT_FREE at their limits and off; personas that refuse for the age alone, with AGE_SHIFT 2 and 5; 1, 7 and 15 personas with numbers anywhere inside their limits, groups '
          'of 1 to 8 names, 0, 1, 40 (each id twice) and 192 named clubs: 500 to 700 sets of lists each; '
          'SQUAD_PRESSURE off, with a drop of 0, with limits no squad and every squad is above, with a small '
          'drop and with numbers that are rounded: its routine alone gives the carry flag of '
          'money_cave.pressed_keeps for 3,000 cases each and looks at a squad only when the draw lies between '
          '`keeps` and `keeps` minus the drop (%s cases in which a club lets a player go for it alone), and '
          'the choosing code lists the players of money_cave.candidates (%s players listed for it alone); in '
          'the model a club with one player too many of a group lets go %s of 1,500 goalkeepers, full backs, '
          'midfielders and forwards it keeps otherwise, and no player of another group' % (
              len(alone), ', '.join(gaps), ', '.join(str(direct) for direct, _ in freed[3:]),
              ', '.join(str(listed) for _, listed in freed[3:]), ', '.join(map(str, freed_by[:4]))))

    # 4. cases in which nothing may be written
    rest = everything.replace(', ' + CEILING_LABEL, '')

    def refused(name, source, prepare, last, sticky=True, may_write_cave=False, part=0):
        """part 0: MLMoney.lua refuses, and MLTransfers.lua after it because it finds no
        MLMoney.lua: nothing is written. part 1: MLMoney.lua installs and MLTransfers.lua
        refuses: its memory and its place stay as they were."""
        h.restore()
        prepare()
        before = [(a, g.read(a, n)) for a, n in READS + READS_2 + ALL_SITES]
        lines, reads, writes = run(g, source, sticky)
        said = results(lines)
        assert len(said) == 2 and said[part].startswith(last), (name, said)
        if part == 1:
            assert said[0] == INSTALLED + rest + '.', (name, said)
            tables = settings(SPLIT.join((source.split(SPLIT)[0], transfers_text)))      # the settings of MLTransfers.lua may be faulty
            money = tuple((at, len(old)) for n, at, old, _ in tables.sites() if n not in mc.TRANSFER_SITES)
            assert inside(reads, READS + READS_2 + money), name
            assert inside(writes, CAVE + money + (CAVE_2 if may_write_cave == 2 else ())), (name, writes)
            assert (mc.CAVE_2, mc.CAVE_2_SIZE) in writes if may_write_cave == 2 else True, name
            assert (mc.CAVE_3, mc.CAVE_3_SIZE) not in writes or tables.need, name
            assert all(g.read(a, len(d)) == d for a, d in before if (a, len(d)) in READS_2), name
            return lines
        assert said[1].startswith(NO_MONEY), (name, said)
        assert inside(reads, READS + READS_2), name
        if may_write_cave:
            assert writes == [(mc.CAVE, mc.CAVE_SIZE)], (name, writes)
            assert all(g.read(a, len(d)) == d for a, d in before if (a, len(d)) not in CAVE), name
        else:
            assert writes == [] and all(g.read(a, len(d)) == d for a, d in before), name
        return lines

    refused('WRITE = false', setting(source, 'WRITE', 'false', part=0), lambda: None,
            'RESULT: nothing written (WRITE = false). All checks passed.')
    refused('WRITE = false in MLTransfers.lua', setting(source, 'WRITE', 'false', part=1), lambda: None,
            'RESULT: nothing written (WRITE = false). All checks passed.', part=1)
    flips = 0
    for name, at, size in mc.CONTEXT:
        for where in sorted({at, at + size // 2, at + size - 1}):
            lines = refused(name, source, lambda: poke(g, where, bytes([g.read(where, 1)[0] ^ 1])),
                            'RESULT: nothing written. This game')
            assert [l for l in lines if l.endswith('DIFFERENT')] == ['check: %-13s at %08x  DIFFERENT' % (name, at)], lines
            flips += 1
    # the code the ceiling relies on, and its memory: MLTransfers.lua refuses, MLMoney.lua is in
    flips_t = 0
    for name, at, size in mc.CONTEXT_CEILING:
        for where in sorted({at, at + size // 2, at + size - 1}):
            lines = refused(name, source, lambda: poke(g, where, bytes([g.read(where, 1)[0] ^ 1])),
                            'RESULT: nothing written. This game', part=1)
            assert [l for l in lines if l.endswith('DIFFERENT')] == ['check: %-13s at %08x  DIFFERENT' % (name, at)], lines
            flips_t += 1
    for cave, size in CAVE_2:
        for where in (0, size // 2, size - 1):
            lines = refused('memory 2 in use', source, lambda: poke(g, cave + where, b'\x01'),
                            'RESULT: nothing written. This game', part=1)
            assert [l for l in lines if l.endswith('NOT EMPTY')] == ['check: %-13s at %08x  NOT EMPTY' % ('free memory', cave)]
            assert not any(l.endswith('DIFFERENT') for l in lines), lines
    # with NEED off its memory is not looked at
    h.restore()
    poke(g, mc.CAVE_3, b'\x01')
    lines, _, writes = run(g, setting(source, 'NEED', 'false', part=1))
    assert results(lines)[1] == INSTALLED_T.replace(', position need', '') and not any(l.endswith('NOT EMPTY') for l in lines)
    assert (mc.CAVE_3, mc.CAVE_3_SIZE) not in writes and g.read(mc.CAVE_3, mc.CAVE_3_SIZE) == b'\x01'.ljust(mc.CAVE_3_SIZE, b'\0')
    assert all(g.read(at, len(old)) == old for name, at, old, _ in mc.SITES if name.startswith('need '))
    # MLTransfers.lua and MLMoney.lua: alone, before it, with another MLMoney.lua in the
    # game, a second time
    def on_its_own(prepare, last, found):
        """MLTransfers.lua run on its own on the game as `prepare` leaves it: it writes nothing."""
        prepare()
        before = [(a, g.read(a, n)) for a, n in READS + READS_2 + ALL_SITES]
        lines, reads, writes = run(g, transfers_text)
        assert results(lines)[-1].startswith(last) and writes == [] and inside(reads, READS + READS_2), lines
        assert ('check: %-13s at %08x  %s' % ('MLMoney.lua', mc.MARK_AT, found)) in lines, lines
        assert all(g.read(a, len(d)) == d for a, d in before)
        return lines

    def money_in():
        h.restore()
        assert results(run(g, money_text)[0]) == [INSTALLED + rest + '.']
    on_its_own(h.restore, NO_MONEY, 'NOT FOUND')
    h.restore()
    lines, _, writes = run(g, SPLIT.join((transfers_text, money_text)))          # the wrong order in sider.ini
    assert results(lines)[0].startswith(NO_MONEY) and results(lines)[1] == INSTALLED + rest + '.', results(lines)
    assert inside(writes, CAVE + MONEY_SITES) and all(
        g.read(at, len(old)) == old for name, at, old, _ in mc.SITES if name in mc.TRANSFER_SITES)
    on_its_own(lambda: (money_in(), poke(g, mc.MARK_AT, b'XLM7')), NO_MONEY, 'NOT FOUND')
    money_in()                                               # another version number with the same value routine will do
    poke(g, mc.MARK_AT, b'MLM9')
    lines, _, writes = run(g, transfers_text)
    assert results(lines) == [INSTALLED_T] and 'check: MLMoney.lua   at %08x  installed, version 9' % mc.MARK_AT in lines
    sites_written = [(at, len(old)) for name, at, old, _ in mc.SITES if name in mc.TRANSFER_SITES]
    if re.search(r'^local INCOMING = true$', transfers_text, re.M):
        sites_written.append((mc.INCOMING_SITE, len(mc.INCOMING_SITE_OLD)))
    assert writes == list(CAVE_2) + sites_written, writes
    needed = 0
    for name, at, data in mc.MONEY_NEEDED:
        for where in sorted({at, at + len(data) // 2, at + len(data) - 1}):
            lines = on_its_own(lambda: (money_in(), poke(g, where, bytes([g.read(where, 1)[0] ^ 1]))), OTHER_MONEY,
                          'installed, version ' + mc.MARK[3:].decode())
            assert [l for l in lines if l.endswith('DIFFERENT')] == ['check: %-13s at %08x  DIFFERENT' % (name, at)], lines
            needed += 1
    assert inside(tuple((at, len(data)) for _, at, data in mc.MONEY_NEEDED),
                  CAVE + ((mc.FEE_SITE, len(mc.FEE_SITE_NEW)),))
    on_its_own(lambda: install(source, everything), ALREADY, 'installed, version ' + mc.MARK[3:].decode())
    for name, at, old, _ in mc.SITES:                        # every changed place lies inside a checked piece
        pieces = mc.CONTEXT_CEILING if name in mc.TRANSFER_SITES else mc.CONTEXT
        assert any(a <= at and at + len(old) <= a + n for _, a, n in pieces), hex(at)
    assert mc.CAVE + mc.CAVE_SIZE <= mc.CAVE_LIMIT <= mc.CAVE_2 and mc.CAVE_2 + mc.CAVE_2_SIZE <= mc.CAVE_2_LIMIT
    for where in (0, mc.CAVE_SIZE // 2, mc.CAVE_SIZE - 1):
        lines = refused('memory in use', source, lambda: poke(g, mc.CAVE + where, b'\x01'), 'RESULT: nothing written. This game')
        assert any(l.endswith('NOT EMPTY') for l in lines) and not any(l.endswith('DIFFERENT') for l in lines), lines
    bad = (('VALUE', source.replace('{ 85, 65 }', '{ 85, 0 }')), ('AGE', source.replace('{ 29, 80 }', '{ 26, 80 }')),
           ('SALARY_AGE', source.replace('{ 24, 90 }', '{ 24, -1 }')), ('SALARY', source.replace('{ 85, 10 }', '{ 85 }')),
           ('POSITION.GK', source.replace('GK = 45', 'GK = 450')), ('POSITION.CF', source.replace('CF = 110,', '')),
           ('SPREAD', setting(source, 'SPREAD', '31')), ('FAME', setting(source, 'FAME', '500')),
           ('BUDGET_TRANSFER', setting(source, 'BUDGET_TRANSFER', '0')), ('BUDGET_TRANSFER', setting(source, 'BUDGET_TRANSFER', 'true')),
           ('BUDGET_SALARY', setting(source, 'BUDGET_SALARY', '11')),
           ('CUP: entry 1: the game has no prize', source.replace('{ 2, 0, 82.12 }', '{ 2, 5, 82.12 }')),
           ('CUP: entry 14: the amount', source.replace('{ 4, 0, 5 }', '{ 4, 0, 0 }')),
           ('CUP: entry 14: the amount', source.replace('{ 4, 0, 5 }', '{ 4, 0, 2001 }')),
           ('CUP: entry 14 is not', source.replace('{ 4, 0, 5 }', '{ 4, 0 }')), ('CUP is not', setting(source, 'CUP', 'true')),
           ('LEAGUE is not a list of 22', source.replace('2.6, 2.6, 2.6,', '2.6, 2.6,')),
           ('LEAGUE: entry 1 is', source.replace('53.1,', '5310,')), ('LEAGUE: entry 2 is', source.replace('50.4,', '-1,')),
           ('LEAGUE_2 is not a list of 24', setting(source, 'LEAGUE_2', '{ 1, 2, 3 }')),
           ('LEAGUE_2: entry 24 is', setting(source, 'LEAGUE_2', '{ %s }' % ', '.join(['1'] * 23 + ['"x"']))),
           ('PRIZE_TO_BUDGET', setting(source, 'PRIZE_TO_BUDGET', '0')), ('PRIZE_TO_BUDGET', setting(source, 'PRIZE_TO_BUDGET', '101')),
           ('PAY_GAP', setting(source, 'PAY_GAP', '0.5')), ('PAY_GAP', setting(source, 'PAY_GAP', '11')),
           ('BONUS', setting(source, 'BONUS', '-1')), ('BONUS', setting(source, 'BONUS', '1001')),
           ('YOUNG_YEARS', setting(source, 'YOUNG_YEARS', '0')), ('YOUNG_YEARS', setting(source, 'YOUNG_YEARS', '6')),
           ('YOUNG_YEARS', setting(source, 'YOUNG_YEARS', 'true')),
           ('INCOME', setting(source, 'INCOME', '9')), ('INCOME', setting(source, 'INCOME', '1001')),
           ('INCOME', setting(source, 'INCOME', 'true')),
           ('INCOME_WAGES', setting(source, 'INCOME_WAGES', '0')), ('INCOME_WAGES', setting(source, 'INCOME_WAGES', '101')),
           ('INCOME_WAGES', setting(source, 'INCOME_WAGES', 'true')),
           ('TALENT: entry 5 is not {', source.replace('{ 22, 74 }, { 23, 76 }', '{ 22, 74 }, { 64, 76 }')),
           ('TALENT: entry 3 is not above', source.replace('{ 18, 66 }, { 20, 70 }', '{ 18, 66 }, { 18, 70 }')),
           ('TALENT: entry 2 is below 0', source.replace('{ 18, 66 }, { 20, 70 }', '{ 18, -1 }, { 20, 70 }')),
           ('TALENT: entry 1 is not {', source.replace('{ 16, 62 }, { 18, 66 }', '{ 16, 255 }, { 18, 66 }')),
           ('TALENT is empty', setting(source, 'TALENT', 'true')),
           ('TALENT_STEP', setting(source, 'TALENT_STEP', '51')), ('TALENT_MAX', setting(source, 'TALENT_MAX', '201')),
           ('TALENT_CAP', setting(source, 'TALENT_CAP', '1000')), ('TALENT_CAP', setting(source, 'TALENT_CAP', 'false')),
           ('LEAGUE_BY_ID is not a list of at most 12', setting(source, 'LEAGUE_BY_ID', '{\n    %s,\n}' % ', '.join(
               '{ %d, 5 }' % i for i in range(1, 14)))),
           ('LEAGUE_BY_ID: entry 6: the percent', source.replace('{ 20, 9 }', '{ 20, 1001 }')),
           ('LEAGUE_BY_ID: entry 6 does not start', source.replace('{ 20, 9 }', '{ 0, 9 }')),
           ('LEAGUE_BY_ID: entry 7 has neither', source.replace('{ 22, 5 }', '{ 22, {} }')),
           ('LEAGUE_BY_ID: entry 1: amount 2 is not', source.replace('{ 19, { 58.4, 51.5,', '{ 19, { 58.4, 651,')),
           ('LEAGUE_BY_ID is not a list', setting(source, 'LEAGUE_BY_ID', '5')),
           ('LEAGUE_BY_ID: entry 7 names league 20 a second time', source.replace('{ 22, 5 }', '{ 20, 5 }')),
           ('CUP_TV: entry 2: CUP has no amounts for competition 7', source.replace('{ 3, 5.5 } }', '{ 7, 5.5 } }')),
           ('CUP_TV: entry 2 is not', source.replace('{ 3, 5.5 } }', '{ 3, 2001 } }')), ('CUP_TV is not', setting(source, 'CUP_TV', '24')),
           ('CUP_NATIONAL is not a list of 6', setting(source, 'CUP_NATIONAL', '{ 3, 2, 1, 0.5, 0.2 }')),
           ('CUP_NATIONAL: entry 6 is not', setting(source, 'CUP_NATIONAL', '{ 3, 2, 1, 0.5, 0.2, 0 }')))
    bad_t = (('NEED is not true or false', setting(source, 'NEED', '1')),
             ('MOVE_FIT_MAX is not a number from 0 to 50', setting(source, 'MOVE_FIT_MAX', '51')),
             ('MOVE_FIT_MAX is not a number from 0 to 50', setting(source, 'MOVE_FIT_MAX', 'false')),
             ('NEED_GAP is not a number from 1 to 30', setting(source, 'NEED_GAP', '0')),
             ('NEED_GAP is not a number from 1 to 30', setting(source, 'NEED_GAP', '31')),
             ('NEED_BETTER is not a number from 1 to 20', setting(source, 'NEED_BETTER', 'false')),
             ('NEED_BETTER is not a number from 1 to 20', setting(source, 'NEED_BETTER', '21')),
             ('WRITE is not true or false', setting(source, 'WRITE', '1', part=1)),
           ('CEILING is not a list of 10', setting(source, 'CEILING', '{ 200, 100, 50, 28, 18, 12, 8, 6, 4.5 }')),
           ('CEILING is not a list of 10', setting(source, 'CEILING', 'true')),
           ('CEILING: entry 3 is not 0 or', setting(source, 'CEILING', '{ 200, 100, 0.001, 28, 18, 12, 8, 6, 4.5, 3 }')),
           ('CEILING: entry 1 is not 0 or', setting(source, 'CEILING', '{ 10000, 100, 50, 28, 18, 12, 8, 6, 4.5, 3 }')),
           ('CEILING: entry 10 is not 0 or', setting(source, 'CEILING', '{ 200, 100, 50, 28, 18, 12, 8, 6, 4.5, -3 }')),
           ('CEILING_RATING is not', setting(source, 'CEILING_RATING', '5')),
           ('CEILING_STRETCH is not a number from 0 to 300', setting(source, 'CEILING_STRETCH', '301')),
           ('CEILING_NEED is not a number from 0 to 300', setting(source, 'CEILING_NEED', '-1')),
           ('CEILING_LISTED is not a number from 0 to 100', setting(source, 'CEILING_LISTED', '100.5')),
           ('CEILING_FREE is not a number from 0 to 100', setting(source, 'CEILING_FREE', 'true')),
           ('SELL_SIDE is not true or false', setting(source, 'SELL_SIDE', '1')),
           ('PERSONA is not true or false', setting(source, 'PERSONA', '0')),
           ('SCOUTING is not true or false', setting(source, 'SCOUTING', '2')),
           ('PERSONA_SPREAD is not a number from 0 to 50', setting(source, 'PERSONA_SPREAD', '51')),
           ('STRENGTH is not', setting(source, 'STRENGTH', '{ 0.6, 9 }')), ('STRENGTH is not', setting(source, 'STRENGTH', '{ 0.05 }')),
           ('STRENGTH is not', setting(source, 'STRENGTH', '{ 0.05, 100 }')),
           ('WINTER_MONTH is not a whole number from 0 to 12', setting(source, 'WINTER_MONTH', '13')),
           ('WINTER_MONTH is not a whole number from 0 to 12', setting(source, 'WINTER_MONTH', '1.5')),
           ('SQUAD_NEED is not a number from 0 to 32', setting(source, 'SQUAD_NEED', '33')),
           ('KNOWN_FROM is not a number from 0 to 100', setting(source, 'KNOWN_FROM', '101')),
           ('KNOWN_FROM is not a number from 0 to 100', setting(source, 'KNOWN_FROM', 'true')),
           ('AGE_SHIFT is not a number from 0 to 5', setting(source, 'AGE_SHIFT', '6')),
           ('KNOWN_FAME is not a number from 0 to 4096', setting(source, 'KNOWN_FAME', '4097')),
           ('KNOWN_FAME is not a number from 0 to 4096', setting(source, 'KNOWN_FAME', '-1')),
           ('STRICT_FREE is not a number from 0 to 100', setting(source, 'STRICT_FREE', '101')),
           ('STRICT_FREE is not a number from 0 to 100', setting(source, 'STRICT_FREE', 'false')),
           ('KEEP_BEST is not {', setting(source, 'KEEP_BEST', '{ 4, 12 }')),
           ('KEEP_BEST is not {', setting(source, 'KEEP_BEST', '{ 100, 12, 2 }')),
           ('KEEP_BEST is not {', setting(source, 'KEEP_BEST', '{ 4, 101, 2 }')),
           ('KEEP_BEST is not {', setting(source, 'KEEP_BEST', '{ 4, 12, -1 }')),
           ('KEEP_BEST is not {', setting(source, 'KEEP_BEST', '12')),
           ('SQUAD_PRESSURE is not false or {', setting(source, 'SQUAD_PRESSURE', 'true')),
           ('SQUAD_PRESSURE is not false or {', setting(source, 'SQUAD_PRESSURE', '{ GK = 3, DF = 8, MF = 9, FW = 6, keeps_drop = 40 }')),
           ('SQUAD_PRESSURE is not false or {', source.replace('FW = 6 }, keeps_drop = 40', 'FW = 6 }, keeps_drop = 101')),
           ('SQUAD_PRESSURE is not false or {', source.replace('FW = 6 }, keeps_drop = 40', 'FW = 6 }')),
           ('SQUAD_PRESSURE is not false or {', source.replace('MF = 9, FW = 6 }, keeps_drop', 'MF = 9 }, keeps_drop')),
           ('SQUAD_PRESSURE is not false or {', source.replace('GK = 3, DF = 8, MF', 'GK = 100, DF = 8, MF')),
           ('SQUAD_PRESSURE is not false or {', source.replace('GK = 3, DF = 8, MF', 'GK = 3, DF = -1, MF')),
           ('ARCHETYPES: entry 1 (Galactico): free + listed + clubs is above 100',
            source.replace('free = 5, listed = 10, clubs = 85', 'free = 6, listed = 10, clubs = 85')),
           ('ARCHETYPES: entry 3 (Moneyball): knows is not a number from 1 to 100', source.replace('knows = 90', 'knows = 0')),
           ('ARCHETYPES: entry 1 (Galactico): wealth is not a number from 10 to 250', source.replace('wealth = 150,', 'wealth = 251,', 1)),
           ('ARCHETYPES: entry 1 (Galactico): wealth is not a number from 10 to 250', source.replace('wealth = 150,', 'wealth = "150",', 1)),
           ('ARCHETYPES: entry 2 (State-backed): wealth is not a number from 10 to 250', source.replace('wealth = 160', 'wealth = 251')),
           ('ARCHETYPES: entry 4 (Elite trader): fog is not a number from 0 to 10',
            source.replace('fog = 1, wealth = 100, premium = 60', 'fog = 11, wealth = 100, premium = 60')),
           ('ARCHETYPES: entry 7 (Mid-table): keeps is not a number from 0 to 100', source.replace('prestige = 4, keeps = 15', 'prestige = 4')),
           ('ARCHETYPES: entry 9 (Crisis): age is not', source.replace('age = { 17, 38 }', 'age = { 38, 17 }')),
           ('ARCHETYPES: entry 10 (New-money): age is not', source.replace('age = { 24, 31 }', 'age = { 24, 64 }')),
           ('ARCHETYPES: entry 11 (Selling farm): second is not two different places',
            source.replace('second = { "listed", "free" }', 'second = { "listed", "listed" }')),
           ('ARCHETYPES: entry 8 (Survival churner): second is not two different places',
            source.replace('second = { "free", "listed" }, winter = 80', 'second = { "free", "loan" }, winter = 80')),
           ('ARCHETYPES: entry 6 (Galactico): the name stands twice', source.replace('{ "Old-money", free = 30', '{ "Galactico", free = 30')),
           ('ARCHETYPES: entry 5 has no name', source.replace('{ "Academy purist", free = 15', '{ free = 15')),
           ('ARCHETYPES is not a list of 1 to 15 personas', setting(source, 'ARCHETYPES', archetypes_text(some_archetypes(16)))),
           ('ARCHETYPES is not a list of 1 to 15 personas', setting(source, 'ARCHETYPES', '{ }')),
           ('PERSONA_GROUPS: entry 1 names a persona', source.replace('{ "Galactico", "Old-money", "State-backed", "Elite trader" }',
                                                                    '{ "Galactico", "Old-money", "Nobody" }')),
           ('PERSONA_GROUPS is not a list of 10 lists', setting(source, 'PERSONA_GROUPS', '{\n    { "Mid-table" },\n}')),
           ('PERSONA_GROUPS: entry 3 is not a list of 1 to 8 names', setting(source, 'PERSONA_GROUPS', '{\n%s\n}' % '\n'.join(
               '    { %s },' % ', '.join(['"Mid-table"'] * (9 if i == 2 else 2)) for i in range(10)))),
           ('PERSONA_GROUPS: entry 10 is not a list of 1 to 8 names', setting(source, 'PERSONA_GROUPS', '{\n%s\n}' % '\n'.join(
               '    { %s },' % ', '.join(['"Mid-table"'] * (0 if i == 9 else 2)) for i in range(10)))),
           ('CLUBS is not a list of at most 192 clubs', setting(source, 'CLUBS', '{\n%s\n}' % '\n'.join(
               '    { %d, "Crisis" },' % i for i in range(193)))),
           ('CLUBS is not a list of at most 192 clubs', setting(source, 'CLUBS', 'true')),
           ('CLUBS: entry 2 names a persona', source.replace('{ 0x001b4036, "Galactico" }', '{ 0x001b4036, "Galactic" }')),
           ('CLUBS: entry 1 does not start with a club id', source.replace('{ 0x001c804a, "State-backed" }', '{ "x", "State-backed" }')),
           ('CLUBS: entry 3 does not start with a club id', source.replace('{ 0x001b002b, "Old-money" }', '{ 0.5, "Old-money" }')),
           ('RIVALS is not a list of at most 64 pairs', setting(source, 'RIVALS', '{\n%s\n}' % '\n'.join(
               '    { %d, %d },' % (i, i + 1) for i in range(65)))),
           ('RIVALS is not a list of at most 64 pairs', setting(source, 'RIVALS', 'true')),
           ('RIVALS: entry 1 is not a pair of two different club ids',
            source.replace('{ 0x0019000d, 0x0019c00b }', '{ 0x0019000d, 0x0019000d }')),
           ('RIVALS: entry 2 is not a pair of two different club ids',
            source.replace('{ 0x0019000d, 0x002b400c }', '{ 0x0019000d, 0x002b400c, 0x0019c00b }')),
           ('RIVALS: entry 3 is not a pair of two different club ids', source.replace('{ 0x0019000d, 0x001a000a }', '{ 0x0019000d }')),
           ('RIVALS: entry 3 is not a pair of two different club ids', source.replace('{ 0x0019000d, 0x001a000a }', '{ 0x0019000d, 1.5 }')),
           ('RIVALS: entry 2 is not a pair of two different club ids', source.replace('{ 0x0019000d, 0x002b400c }', '{ -1, 0x002b400c }')),
           ('RIVALS: entry 1 is not a pair of two different club ids', source.replace('{ 0x0019000d, 0x0019c00b }', '"x"')))
    for part, faulty in enumerate((bad, bad_t)):
        for name, text in faulty:
            assert text != source, name
            refused('bad settings', text, lambda: None, 'RESULT: nothing written. Settings: ' + name, part=part)
    refused('write does not stick', source, lambda: None, 'RESULT: the tables could not be written', sticky=False,
            may_write_cave=1)
    refused('write to the second memory does not stick', source, lambda: None, 'RESULT: the table could not be written',
            sticky=lambda address: address != mc.CAVE_2, may_write_cave=2, part=1)
    for fails, last in ((mc.CAVE_3, 'RESULT: the table could not be written'),
                        (mc.NEED_PLAN_SITE, 'RESULT: a change did not go in.'), (mc.NEED_PICK_SITE, 'RESULT: a change did not go in.')):
        h.restore()                                          # the memory or a place of the position need
        lines, _, writes = run(g, source, sticky=lambda address: address != fails)
        assert results(lines)[1].startswith(last), (hex(fails), results(lines))
        if fails == mc.CAVE_3:
            assert writes[-1][0] == fails, writes
        else:
            assert 'Hooks restored.' in results(lines)[1], lines
        for label, at, old, _ in settings(source).sites():
            if label in mc.TRANSFER_SITES:
                assert g.read(at, len(old)) == old, (hex(fails), label)
    h.restore()
    assert h.unchanged()
    check(None, 200, 20)
    print('ok 4: WRITE = false, one changed byte at %d places of the checked code and data, memory not empty, %d '
          'kinds of faulty settings: MLMoney.lua writes nothing, and MLTransfers.lua after it writes nothing '
          'either; a write to its memory that does not stick: the code is not touched. MLTransfers.lua: WRITE = '
          'false, one changed byte at %d places of the transfer code, its memory not empty, %d kinds of faulty '
          'settings, a write that does not stick: it writes no place of the code and MLMoney.lua is installed as '
          'without it; run without MLMoney.lua, before it, with a mark that is not MLMoney.lua\'s, with a changed '
          'byte at %d places of the value routine and the two numbers it uses, or a second time: it writes nothing; with '
          'another version number in the mark and the same value routine it installs; with CEILING, SELL_SIDE, '
          'PERSONA and NEED off and RIVALS empty it does not look at the game at all; the memory of the '
          'position need in use: nothing is written, and with NEED = false it installs without it; a write '
          'to that memory or to one of its two places that does not stick: what comes after is not written' % (flips, len(bad), flips_t, len(bad_t), needed))

    # 5. the one player we have screen numbers of
    assert money.fee(72597, 89, 955) * mc.UNIT == 36743200
    assert [o for o in range(60, 100) if any(money.fee(72597, o, x) == 367432 for x in range(3001))] == [89]
    print('ok 5: Bruno Fernandes as the user saw him without a module (rating 89, salary 7,259,700, value '
          '36,743,200): the game\'s formula gives exactly that value from that salary with popularity 955, and '
          'with no other rating from 60 to 99')
    t, exact = settings(source), settings(setting(source, 'SPREAD', '0'))
    assert [x for x in range(3001) if mc.fee(exact, 89, 32, x, 8) * mc.UNIT == 52973200] == [910]
    print('      as the user saw him with version 2 and SPREAD = 0 in a new career (age 32, value 52,973,200): '
          'the module\'s formula gives exactly that for an AMF of rating 89 with popularity 910, and with no '
          'other popularity')
    low, high = (1000 - 10 * 12) / 1000.0, (1000 + 10 * 12) / 1000.0
    for name, position in (('AMF', 8), ('CMF', 5)):
        print('      with the module, as %s, his value will read (SPREAD = 0 / range with SPREAD = 12): ' % name + '; '.join(
            'age %d: %s / %s to %s' % (a, format(mc.fee(exact, 89, a, 955, position) * mc.UNIT, ','),
                                       format(min(mc.fee(t, 89, a, 955, position, (i, 1)) for i in range(3000)) * mc.UNIT, ','),
                                       format(max(mc.fee(t, 89, a, 955, position, (i, 1)) for i in range(3000)) * mc.UNIT, ','))
            for a in (31, 32, 33)))
    counts = [0] * 256
    for i in range(1, 30001):
        counts[mc.spread_hash(i, 1)] += 1
    assert min(counts) > 60 and max(counts) < 180, (min(counts), max(counts))       # 117 expected per value
    print('      the 256 steps of the spread are used evenly by the ids 1 to 30,000 (%d to %d players each)' % (min(counts), max(counts)))

    print('ok 6: the routine of DEAL_MOOD, with a frame of the ceiling routine\'s, gives %d cases of '
          'money_cave.mood: any window 0 to 96 (0: DEAL_MOOD off), any four styles, any selling and buying '
          'club, any player and date, keeps 0 to 96, and the same clamps at 0 and 96' % h.mood_cases(1200))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else None)
