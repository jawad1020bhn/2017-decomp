"""Installs NoFoulReplay.lua outside the game and runs its cave on the emulator.

    python3 test_foulreplay.py <PES2017.exe>        needs: pip install lupa unicorn

What this shows: the module installs exactly where it says, refuses to touch a
game it does not recognise, restores a failed patch, and - with the restart
chain the game uses - skips the replay only for an ordinary free-kick stoppage
(foul or offside) while a penalty decision (same restart kind 5, but flagged
by +0x1520 == 1 and/or +0x153d) and every other restart still enter the
replay with the vanilla messages. What it does not show: Sider, Windows, the
running game, that the flags are read at the right moment in a real match.
"""
import re
import struct
import sys
from pathlib import Path

import test_money as tm
import foulreplay_cave as fc
from test_money import Game

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / 'NoFoulReplay.lua').read_text(encoding='utf-8')

SITE, CAVE = fc.SITE, fc.CAVE
CODE = fc.assemble()


def u32(g, a):
    return struct.unpack('<I', g.read(a, 4))[0]


def w32(g, a, v):
    g.write(a, struct.pack('<I', v & 0xffffffff))


def fresh(exe, source=SOURCE, sticky=True):
    """A new emulator with the module installed on it -> (game, log lines, writes)."""
    g = Game(exe)
    lines, _, writes = tm.run(g, source, sticky=sticky)
    return g, lines, writes


def result(lines):
    rs = tm.results(lines)
    assert len(rs) == 1, rs
    return rs[0]


def installed(lines):
    r = result(lines)
    assert r.startswith('RESULT: installed'), r
    return r


def set_restart(g, restart, piece_flag=0, piece_mark=0):
    """The game's chain: global -> manager, manager +0x124 -> status, +0x150c restart.

    piece_flag is the dword at +0x1520 (the predicate compares it with 1) and
    piece_mark the byte at +0x153d (byte 1 of +0x153c) - the two set-piece
    markers fcn_0308c87d uses to recognise a penalty decision.
    """
    status = g.alloc(size=0x1540)
    w32(g, status + 0x150c, restart)
    w32(g, status + 0x1520, piece_flag)
    g.write(status + 0x153d, bytes([piece_mark & 0xff]))
    mgr = g.alloc(size=0x128)
    w32(g, mgr + 0x124, status)
    w32(g, 0x025a9e68, mgr)
    return status


def arm_trigger(g):
    """The trigger's first step: singleton -> object -> vtable +0x14 -> returns 1."""
    pred = g.alloc(b'\xb8\x01\x00\x00\x00\xc2\x04\x00')      # mov eax,1; ret 4
    vt = g.alloc(size=0x20)
    w32(g, vt + 0x14, pred)
    obj = g.alloc(size=4)
    w32(g, obj, vt)
    w32(g, 0x025aafe0, obj)


def messages_hook(g):
    """Stands in for fcn_03db9cb5 and the two calls after it; -> list of message ids."""
    sent = []
    g.replace(0x03db9cb5, lambda game, arg: sent.append(arg(1)) or 0)
    g.replace(0x03808865, lambda game, arg: 0)
    g.replace(0x038090f9, lambda game, arg: 0)
    return sent


def trigger(g, arg=None):
    """Calls the hooked fcn_02c1fe65 (stdcall, one argument) -> eax. The argument
    gates the sends in the vanilla function, so it must be a readable object."""
    if arg is None:
        arg = g.alloc(size=8)
    return g.call(0x02c1fe65, [arg])


def test_code_matches_generator():
    block = re.search(r'local CODE_HEX =\s*(.*?)\n\n', SOURCE, re.S).group(1)
    hexed = ''.join(re.findall(r'"([0-9a-f]+)"', block))
    assert bytes.fromhex(hexed) == CODE, 'CODE_HEX differs from foulreplay_cave.assemble()'
    print('ok 1: CODE_HEX is foulreplay_cave.assemble() byte for byte (%d bytes)' % len(CODE))


def test_install(exe):
    g, lines, writes = fresh(exe)
    installed(lines)
    patch = g.read(SITE, 9)
    assert patch[0] == 0xe9, patch.hex()
    rel = struct.unpack('<i', patch[1:5])[0]
    assert SITE + 5 + rel == CAVE, hex(SITE + 5 + rel)
    assert patch[5:] == b'\x90' * 4, patch.hex()
    assert g.read(CAVE, len(CODE)) == CODE
    assert writes == [(CAVE, len(CODE)), (SITE, 9)], writes

    # The second listing must refuse: the site now starts with e9.
    lines2, _, writes2 = tm.run(g, SOURCE)
    assert 'already modified' in result(lines2), lines2
    assert not writes2
    print('ok 2: installs with the jmp/NOP patch at the trigger, cave first, and a '
          'second listing refuses')


def test_settings(exe):
    g, lines, _ = fresh(exe, tm.setting(SOURCE, 'ENABLED', 'false'))
    r = result(lines)
    assert r.startswith('RESULT: nothing written. ENABLED = false'), r
    assert g.read(SITE, 9) == bytes.fromhex(fc.SITE_HEX)

    g, lines, _ = fresh(exe, tm.setting(SOURCE, 'WRITE', 'false'))
    r = result(lines)
    assert r.startswith('RESULT: nothing written (WRITE = false)'), r
    assert g.read(SITE, 9) == bytes.fromhex(fc.SITE_HEX)
    assert g.read(CAVE, len(CODE)) == b'\0' * len(CODE)
    print('ok 3: ENABLED = false and WRITE = false both leave the game untouched')


def test_guards(exe):
    vanilla = bytes.fromhex(fc.SITE_HEX)

    # A site that is neither vanilla nor ours.
    g = Game(exe)
    g.write(SITE, b'\x90' * 9)
    lines, _, writes = tm.run(g, SOURCE)
    r = result(lines)
    assert r.startswith('RESULT: nothing written. This game does not hold'), r
    assert not writes and g.read(SITE, 9) == b'\x90' * 9

    # Vanilla prefix, wrong tail: damaged, not ours to fix.
    g = Game(exe)
    g.write(SITE, vanilla[:5] + b'\x11\x22\x33\x44')
    lines, _, _ = tm.run(g, SOURCE)
    assert 'damaged' in result(lines), lines
    assert g.read(SITE, 9) == vanilla[:5] + b'\x11\x22\x33\x44'

    # Someone else's cave.
    g = Game(exe)
    g.write(CAVE, b'\xcc')
    lines, _, writes = tm.run(g, SOURCE)
    r = result(lines)
    assert r.startswith('RESULT: nothing written. This game does not hold'), r
    assert not writes and g.read(SITE, 9) == vanilla
    print('ok 4: foreign site, damaged trigger and an occupied cave all refuse, nothing written')


def test_refusal_restores(exe):
    refused = [False]

    def sticky(address):
        if address != SITE:
            return True
        if refused[0]:                       # only the first site write fails
            return True
        refused[0] = True
        return False

    g = Game(exe)
    lines, _, _ = tm.run(g, SOURCE, sticky=sticky)
    r = result(lines)
    assert r.startswith('RESULT: a change did not go in.'), r
    assert 'Hooks restored.' in r, r
    assert g.read(SITE, 9) == bytes.fromhex(fc.SITE_HEX), 'site not restored'
    print('ok 5: a refused site write is reported and the original bytes are back')


def test_replay_skip(exe):
    g, lines, _ = fresh(exe)
    installed(lines)
    sent = messages_hook(g)
    arm_trigger(g)                              # without it the skip assertion is vacuous

    # An ordinary foul awards a free kick: restart 5 with both set-piece
    # markers clear -> no messages, no replay.
    set_restart(g, 5)
    assert trigger(g) == 1
    assert sent == [], sent

    # A penalty decision is recorded as restart 5 too, but the game flags it
    # with +0x1520 == 1 and/or +0x153d -> the replay must still start.
    for flag, mark in ((1, 0), (0, 1), (1, 1)):
        del sent[:]
        set_restart(g, 5, piece_flag=flag, piece_mark=mark)
        arm_trigger(g)
        assert trigger(g) == 1
        assert sent == [0x1050033, 0x1050004, 0x105000b], (flag, mark, sent)

    # Every other restart keeps the vanilla replay with all three messages.
    for restart in (0, 1, 2, 3, 4, 6, 7):
        del sent[:]
        set_restart(g, restart)
        arm_trigger(g)
        assert trigger(g) == 1
        assert sent == [0x1050033, 0x1050004, 0x105000b], (restart, sent)
    print('ok 6: restart FREE_KICK (5) with +0x1520 == 0 and +0x153d == 0 skips the '
          'replay; restart 5 carrying either penalty marker and restarts 0-4 and 6,7 '
          'send the vanilla messages 0x1050033, 0x1050004, 0x105000b')


def test_null_chain(exe):
    g, lines, _ = fresh(exe)
    installed(lines)
    sent = messages_hook(g)
    w32(g, 0x025a9e68, 0)                          # the global is not there yet
    arm_trigger(g)
    assert trigger(g) == 1
    assert sent == [0x1050033, 0x1050004, 0x105000b], sent

    # A manager without the status link is also vanilla.
    del sent[:]
    mgr = g.alloc(size=0x128)                   # +0x124 stays zero
    w32(g, 0x025a9e68, mgr)
    assert trigger(g) == 1
    assert sent, 'a broken chain must fall through to the game'
    print('ok 7: a missing or short restart chain falls through to the vanilla replay')


def main(exe):
    test_code_matches_generator()
    test_install(exe)
    test_settings(exe)
    test_guards(exe)
    test_refusal_restores(exe)
    test_replay_skip(exe)
    test_null_chain(exe)
    print('all ok')


if __name__ == '__main__':
    main(sys.argv[1])
