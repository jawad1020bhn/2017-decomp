"""Cave for NoFoulReplay.lua: skip the automatic in-match replay after a foul.

    python3 foulreplay_cave.py            assembles the cave, prints hex + disassembly

Evidence (all from the decompiled PES2017.exe, passes in the session log):

  * The only code that starts the automatic in-match replay is
    fcn_02c1fe65 at 0x02c1fe65.  It is case 0x1b of the moment dispatcher
    fcn_02c30421 (72-case switch on *(this + 0x30c + byte(this+0x35c)*4)),
    which is called every tick by the scene step fcn_02c02e47.  The function
    sends the messages 0x1050033, 0x1050004 and 0x105000b through
    fcn_03db9cb5 and calls fcn_038090f9(2); message 0x105000b is the one the
    match scene fcn_03619a84 reacts to with the "match_replay" cut.  Both
    exit paths of the function return 1 in stdcall style (ret 4).
    Manual/UI replay is a different sender (0x105000a) and is not touched.

  * The trigger reads the current restart kind from
        restart = *(*(0x025a9e68) + 0x124) + 0x150c        (dword)
    the same chain the replay classifier fcn_02c049ea uses.  The enum-name
    registry lists RESTART_KIND_NONE / KICK_OFF / THROW_IN / GOAL_KICK /
    CORNER_KICK / FREE_KICK / PENALTY_KICK / TIME_UP (0..7), and the
    classifier only produces replay-worthy moment kinds for restarts
    3/4/5 (goal kick, corner, free kick), with the foul/offside-style
    sub-conditions inside the free-kick (5) branch.  A free-kick stoppage is
    exactly what a foul (and an offside) awards, so value 5 identifies the
    "unimportant event" class this module skips.  Goals restart with
    KICK_OFF (1), shots out of play with goal kick (3) or corner (4) and
    fouls in the box with PENALTY (6) - none of them match 5.

  * What the cave does: before the original code runs, it walks the restart
    chain (every step null-checked - a missing global falls through to the
    vanilla path) and, when the restart kind equals FREE_KICK (5), returns 1
    immediately: no messages are sent, no replay camera is armed, the moment
    dispatcher continues its normal loop, recording and the manual replay
    menu are unaffected.  Otherwise the cave replays the patched bytes and
    jumps back into fcn_02c1fe65 at 0x02c1fe6e.

  * The site patch is 9 bytes: a 5-byte jmp plus 4 NOPs, so it ends on an
    instruction boundary (the patched span is `push ebp; mov ebp,esp;
    mov ecx,[0x025aafe0]`, 1+2+6 bytes).  The cave replays exactly those
    9 bytes and jumps to 0x02c1fe6e.

  * Cave location: 0x02598300, in the documented zero run after MLNews.lua's
    cave (which ends at 0x02598103) - verified zero for 0x240 bytes.

Known limits (documented in NoFoulReplay.lua): a goal scored directly from
a free kick can lose its replay because the restart kind is still 5 when the
moment fires; offside replays are skipped together with fouls (same
stoppage class); penalty replays (restart 6) are kept.
"""

from keystone import Ks, KS_ARCH_X86, KS_MODE_32
from capstone import Cs, CS_ARCH_X86, CS_MODE_32

SITE = 0x02c1fe65                       # fcn_02c1fe65 entry
SITE_HEX = '5589e58b0de0af5a02'         # push ebp; mov ebp,esp; mov ecx,[0x025aafe0]
PATCH_LEN = 9                           # jmp rel32 + 4 NOPs
BACK = 0x02c1fe6e                       # first byte after the patched span
CAVE = 0x02598300                       # zero run after MLNews.lua's cave (ends 0x02598103)

GLOBAL = 0x025a9e68                     # pointer to the match status object
STATUS_OFF = 0x124                      #   + this field
RESTART_OFF = 0x150c                    #   restart kind: NONE=0 KICK_OFF=1 THROW_IN=2
                                        #   GOAL_KICK=3 CORNER=4 FREE_KICK=5 PENALTY=6
FREE_KICK = 5

SOURCE = '''
    mov eax, dword ptr [{mgr:#x}]
    test eax, eax
    jz original
    mov eax, dword ptr [eax + {status:#x}]
    test eax, eax
    jz original
    mov eax, dword ptr [eax + {restart:#x}]
    cmp eax, {free_kick}
    jnz original
    mov eax, 1
    ret 4
original:
    push ebp
    mov ebp, esp
    mov ecx, dword ptr [{singleton:#x}]
    jmp {back:#x}
'''.format(mgr=GLOBAL, status=STATUS_OFF, restart=RESTART_OFF,
           free_kick=FREE_KICK, singleton=0x025aafe0, back=BACK)


def assemble():
    """The cave machine code (45 bytes)."""
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    encoding, _ = ks.asm(SOURCE, CAVE)
    assert encoding, 'keystone produced nothing'
    return bytes(encoding)


def disasm(code, address=CAVE):
    out = []
    for ins in Cs(CS_ARCH_X86, CS_MODE_32).disasm(code, address):
        out.append('0x%08x:  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
    return '\n'.join(out)


if __name__ == '__main__':
    code = assemble()
    print('CAVE at 0x%08x, %d bytes' % (CAVE, len(code)))
    print(disasm(code))
    print('CODE_HEX =')
    for i in range(0, len(code), 32):
        print('    "%s" ..' % code[i:i + 32].hex())
