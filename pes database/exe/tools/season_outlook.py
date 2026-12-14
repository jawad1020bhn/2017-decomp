#!/usr/bin/env python3
"""season_outlook.py -- read-only season outlook of a Master League save (section 13).

Answers, from one save file (no emulator, no game running):
  * today's date in the save,
  * who leaves at the season end (bit 31 of player + 0xb4, written only by
    fcn_036e0db7 -- MASTER_LEAGUE.md sections 12.4 and 13),
  * whose contract ends within --days of today (default 365: the window in
    which fcn_03135cea offers new terms, section 12.4), grouped by days left,
  * the next renewal day: window_last_day (fcn_03889a55) is true on
    31 January and 31 August -- the two dates the section 13 saves show every
    contract end falling on, and the days the renewal write of fcn_036e067a
    fires.

Field reads follow MASTER_LEAGUE.md sections 12.4 and 13.  The packed-record
walk is player_block from sider/window_report.py, copied here because that
module imports the emulator while this one stays stdlib-only.

Usage:
  python3 season_outlook.py <save> [--days N]
  python3 season_outlook.py --selftest
"""
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import savefile  # noqa: E402  (same pattern as sider/window_report.py)

# Offsets of the save data.dat -- MASTER_LEAGUE.md section 13 (as used by
# sider/window_report.py, whose constants these are).
TODAY = 0x75bea8          # <HH: day of year (0-based), year
TEAMS = 0x50
TEAM = 0x520
RANKING = 0x92262c
RANKED = 499              # 16-byte rows: club id, place, points ...
PLANS = 0x92596c
PLAN = 0x118
PLANNED = 498
RECORD = 0xe0

# Days before each month in a year without leap days; the game's calendar has
# none (section 13), and day of year is 0-based: 1 July is day 181, as both
# section 13 saves show.
CUM = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)

STATUS = ('free', 'under contract', 'on loan out', 'transfer listed',
          'contract cancelled', 'on loan in', 'retired')
DEAL = ('no offer', 'offer received', 'negotiating')
NONE = 0xffffffff


def player_block(data):
    """The unpacked player records of the save's data (section 13): the walk that
    ends exactly at the end of the data is the right one.

    Copied from sider/window_report.py -- that module imports the emulator, so
    this stdlib-only tool carries its own copy.
    """
    o = 0
    while True:
        o = data.index(b'\x00\x04\x00\x00', o + 1)        # the size of the first chunk
        total = struct.unpack_from('>I', data, o - 8)[0]
        if data[o + 12] != 0x78 or total % RECORD or not 0 < total < 1 << 25:
            continue
        at, out = o, b''
        try:
            while len(out) < total:
                size, used, _ = struct.unpack_from('>III', data, at)
                out += zlib.decompress(data[at + 12:at + 12 + used])
                at += 12 + used
        except (zlib.error, struct.error):
            continue
        if len(out) == total and at == len(data):
            assert out, 'the player block is not where it was'
            return out


def ordinal(year, month, day):
    """Days since 1 January of year 0; the game's date arithmetic has no leap day."""
    assert 1 <= month <= 12 and 1 <= day <= 31, (year, month, day)
    return year * 365 + CUM[month - 1] + (day - 1)


def today_of(data):
    doy, year = struct.unpack_from('<HH', data, TODAY)
    assert doy < 366 and 2000 <= year <= 2100, (doy, year)
    return year, doy


def date_of(year, doy):
    """(year, day of year 0-based) -> (month, day)."""
    assert 0 <= doy < 365, (year, doy)
    for m in range(11, -1, -1):
        if doy >= CUM[m]:
            return m + 1, doy - CUM[m] + 1
    raise AssertionError((year, doy))


def next_window_last_day(year, doy):
    """The next 31 January / 31 August on or after (year, doy) -- fcn_03889a55."""
    today = ordinal(year, *date_of(year, doy))
    for y, m, d in sorted((y, m, d) for y in (year, year + 1)
                          for m, d in ((1, 31), (8, 31))):
        if ordinal(y, m, d) >= today:
            return y, m, d
    raise AssertionError((year, doy))


def load(path):
    data = savefile.read(path)['data']
    year, doy = today_of(data)
    block = player_block(data)
    players = []
    for i in range(len(block) // RECORD):
        r = block[i * RECORD:(i + 1) * RECORD]
        w = struct.unpack_from('<I', r, 0xb4)[0]
        end = struct.unpack_from('<HBB', r, 0xb0)   # year, month, day; 0xffff = none
        ident = struct.unpack_from('<II', r, 0x2c)
        players.append(dict(
            name=r[0x38:0x66].split(b'\0')[0].decode('utf-8', 'replace'),
            ident=ident, age=struct.unpack_from('<I', r, 0x1c)[0] >> 7 & 0x3f,
            club=struct.unpack_from('<I', r, 0xa8)[0],
            status=w & 15, deal=w >> 4 & 3, value=w >> 23 & 0x7f,
            leaver=w >> 31, end=None if end[0] == 0xffff else end,
            rec=r))
    teams = {}
    for i in range(626):
        t = data[TEAMS + i * TEAM:TEAMS + (i + 1) * TEAM]
        teams[struct.unpack_from('<I', t, 0)[0]] = t[4:0x4a].split(b'\0')[0].decode('utf-8', 'replace')
    rows = [struct.unpack_from('<IIHHHH', data, RANKING + 16 * i) for i in range(RANKED)]
    assert [r[1] for r in rows] == list(range(1, RANKED + 1)), 'the club ranking is not where it was'
    ranking = {r[0] for r in rows}
    plans = {struct.unpack_from('<I', data, PLANS + PLAN * i)[0] for i in range(PLANNED)}
    assert plans < ranking, 'the plan records are not where they were'
    (user,) = ranking - plans                      # the one ranked club without a plan
    return dict(data=data, year=year, doy=doy, players=players, teams=teams,
                user=user, ranking=ranking)


def fmt_end(end, year, doy):
    if end is None:
        return '-', 0
    y, m, d = end
    left = ordinal(y, m, d) - ordinal(year, *date_of(year, doy))
    return '%04d-%02d-%02d' % (y, m, d), left


def outlook(path, days=365):
    s = load(path)
    year, doy = s['year'], s['doy']
    today = '%04d-%02d-%02d' % ((year,) + date_of(year, doy))
    ny, nm, nd = next_window_last_day(year, doy)
    print('save: %s' % os.path.basename(path))
    print('today: %s (day %d of %d); players: %d; user club: %s' % (
        today, doy, year, len(s['players']), s['teams'].get(s['user'], s['user'])))
    print('next renewal day (window_last_day): %04d-%02d-%02d' % (ny, nm, nd))

    leavers = [p for p in s['players'] if p['leaver']]
    print('\nleaves at the season end (bit 31): %d' % len(leavers))
    for p in sorted(leavers, key=lambda p: p['name']):
        print('  %-26s age %2d  %s' % (p['name'], p['age'],
                                       s['teams'].get(p['club'], '%#x' % p['club'])))

    ends, later, free = [], 0, 0
    for p in s['players']:
        if p['end'] is None:
            free += 1
            continue
        text, left = fmt_end(p['end'], year, doy)
        p['end_text'], p['left'] = text, left
        if -366 <= left <= days:
            ends.append(p)
        else:
            later += 1
    ends.sort(key=lambda p: (p['left'], p['name']))

    print('\ncontracts ending within %d days: %d (later: %d; no contract: %d)'
          % (days, len(ends), later, free))
    print('%-10s %5s %3s %2s %2s %3s  %s' % ('end', 'days', 'age', 'st', 'dl', 'val', 'name'))
    buckets = {'today': 0, '<=30': 0, '<=90': 0, '<=180': 0, '<=%d' % days: 0}
    for p in ends:
        star = '*' if p['club'] == s['user'] else ' '
        print('%-10s %5d %3d %2d %2d %3d  %s%s %s' % (
            p['end_text'], p['left'], p['age'], p['status'], p['deal'], p['value'],
            p['name'], star, s['teams'].get(p['club'], '%#x' % p['club'])))
        if p['left'] == 0:
            buckets['today'] += 1
        for cap in (30, 90, 180, days):
            if p['left'] <= cap:
                buckets['<=%d' % cap] += 1
    print('ends today %d; in 30 days %d; in 90 %d; in 180 %d; in %d %d'
          % (buckets['today'], buckets['<=30'], buckets['<=90'],
             buckets['<=180'], days, buckets['<=%d' % days]))

    off = [p for p in ends if p['end'][1] not in (1, 8) or p['end'][2] != 31]
    if off:
        print('note: %d end(s) not on 31 January / 31 August: %s'
              % (len(off), ', '.join(sorted({p['end_text'] for p in off}))))
    return s


def selftest():
    # The date rule the section 13 saves show: no leap day, 0-based day of year.
    assert CUM[6] == 181 and date_of(2024, 181) == (7, 1)
    assert date_of(2024, 257) == (9, 15)
    assert ordinal(2024, 7, 1) - ordinal(2024, 1, 1) == 181
    assert ordinal(2025, 8, 31) - ordinal(2024, 8, 31) == 365
    # Renewal days: fcn_03889a55 is true only on 31 January / 31 August.
    assert next_window_last_day(2024, 181) == (2024, 8, 31)    # 1 July
    assert next_window_last_day(2024, 257) == (2025, 1, 31)    # 15 September
    assert next_window_last_day(2024, 242) == (2024, 8, 31)    # 31 August itself
    assert next_window_last_day(2024, 243) == (2025, 1, 31)    # 1 September: past
    assert next_window_last_day(2024, 364) == (2025, 1, 31)    # 31 December
    assert next_window_last_day(2025, 30) == (2025, 1, 31)     # 31 January itself
    # One synthetic record: end date parse, bit 31, status/deal/value fields.
    # The date at +0xb0 is u16 year, u8 month, u8 day; +0xb4 is the flags dword.
    r = bytearray(RECORD)
    struct.pack_into('<HBB', r, 0xb0, 2026, 8, 31)
    struct.pack_into('<I', r, 0xb4, 1 | (2 << 4) | (61 << 23) | (1 << 31))
    struct.pack_into('<I', r, 0x1c, 24 << 7)
    w = struct.unpack_from('<I', r, 0xb4)[0]
    assert w & 15 == 1 and w >> 4 & 3 == 2 and w >> 23 & 0x7f == 61 and w >> 31 == 1
    assert struct.unpack_from('<HBB', r, 0xb0) == (2026, 8, 31)
    assert struct.unpack_from('<I', r, 0x1c)[0] >> 7 & 0x3f == 24
    text, left = fmt_end((2026, 8, 31), 2024, 181)
    assert text == '2026-08-31' and left == ordinal(2026, 8, 31) - ordinal(2024, 7, 1)
    assert STATUS[1] == 'under contract' and DEAL[2] == 'negotiating'
    print('selftest ok')


def main(argv):
    if argv[:1] == ['--selftest']:
        selftest()
        return 0
    if not argv or argv[0].startswith('-'):
        print(__doc__)
        return 2
    days = 365
    if '--days' in argv:
        i = argv.index('--days')
        days = int(argv[i + 1])
        del argv[i:i + 2]
    outlook(argv[0], days)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
