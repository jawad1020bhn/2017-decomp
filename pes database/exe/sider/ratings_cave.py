"""What MatchRatings.lua puts into PES2017.exe, and the same arithmetic as Python.

    python3 ratings_cave.py            print the layout and the code bytes
    python3 ratings_cave.py build      assemble the code again (needs: pip install keystone-engine)
                                       and compare it with the bytes kept in this file

MatchRatings.lua (version 1) enhances the rating of every player after a PLAYED
match in PES 2017 (sha256 44b0caaa...), in all game modes - exhibition, Master
League, cups, online-locally played games - not only Master League. It does not
touch simulated matches: those are MLSimMatch.lua's fcn_03708cc4 path.

How it works (see the header of MatchRatings.lua for the full write-up):

  The game computes the played-match rating itself: the match scene task
  fcn_02bfba7c -> fcn_03056e2d (the after-match state machine, phases 0/1/2)
  calls fcn_03064aa1 twice per match, at two sites:

      site 1  0x03056f30   (phase 1 -> 2, the main after-match sequence; the call
                            itself is the e8 at 0x03056f33)
      site 2  0x03057012   (phase 0, gated by state != 0x37 and +0x14 == 2; the
                            call itself is the e8 at 0x03057015)

  fcn_03064aa1 (thiscall, ecx = analysis object, one stack argument, ret 4)
  collects per-player contribution floats, runs fcn_03063366 (the rating
  computer) and copies the fresh vanilla rating float into every played
  player's match object at +0x1034 (guarded by +0xfec != -1).

  Both sites start with the same three instructions:

      57                push edi
      89 f1             mov  ecx, esi          ; esi = the analysis object
      e8 .. .. .. ..    call fcn_03064aa1

  The module rewrites only the 5-byte call so that it calls the cave instead
  (the opcode stays e8; only rel32 changes). The cave runs the original
  fcn_03064aa1 first - with the argument the site already pushed, so vanilla
  runs first and every write of +0x1034 is fresh - then adjusts the ratings of
  the played players and jumps back to the instruction after the call. Because
  vanilla runs first on every invocation, the adjustment never compounds even
  though the game calls fcn_03064aa1 twice per match.

  The cave, for team 0/1 x slot 0..31 of the match player objects
  (player = match_state + 0x3804 + team * 0x28e30 + slot * 0x12b0, from
  fcn_02f7dee2/fcn_02f7c8fb; match_state = [this + 0xa240] + 0x317fc, from
  fcn_030863e5), skips the non-players (+0xfec == -1), reads four stat counts
  with the game's own getter fcn_02f7daa0(stat, kind 5) and writes

      +0x1034 = clamp(+0x1034 + goals * GOAL_BONUS + assists * ASSIST_BONUS
                              - yellows * YELLOW_PENALTY - reds * RED_PENALTY,
                      RATING_MIN, RATING_MAX)

  Stat ids on the match player object (player + 8 + id * 0x24, nine period
  dwords; kind 5 sums the match), all confirmed in the decompiled source:

      0x00  goals     fcn_03060c98 (goal event) does fcn_02f7db4f(0, ...) for
                       the scorer; fcn_03704b6f stores stat 0 into the summary
                       byte +8; the stats screen column 0 reads stat 0
      0x04  assists   the same goal event does fcn_02f7db4f(4, ...) for the
                       second player; summary byte +9; stats screen column 3
      0x2d  yellow    fcn_0306457f/fcn_030624bb increment it; fcn_03704b6f
                       stores it in the 2-bit summary field (bits 19..20)
      0x2e  red       the same handlers; 1-bit summary field (bit 18)

  What changes in the game: only the float at match-player +0x1034, between
  fcn_03064aa1 and the readers of the rating (after_matches_2's
  fcn_03704b6f -> fcn_037048be writes round(+0x1034 * 10) into the summary
  bits 7..13, clamped to 100; the ML staff report fcn_03633dc9 sums it the
  same way). No file, no save and no other memory is touched.

Memory cave (verified zeroed in PES2017.exe, inside the unused run of zeros
in .trace between the budget keys of MLMoney.lua, which end at 0x03fc943f,
and the function that starts at 0x03fc9da0):

  - CAVE  0x03fc9500 .. (data 0x40 bytes, then the code)
"""
import struct
import sys

CAVE = 0x03FC9500
DATA_SIZE = 0x40
CODE_OFF = 0x40

# The two call sites inside fcn_03056e2d: push edi; mov ecx, esi; call fcn_03064aa1.
# The addresses are where the 8-byte pattern starts; the call itself is at site + 3
# and its rel32 is read from site + 4, so the cave is (CAVE + CODE_OFF) - (site + 8).
SITE1, SITE2 = 0x03056F30, 0x03057012
SITE1_BYTES = bytes.fromhex("5789f1e869db0000")
SITE2_BYTES = bytes.fromhex("5789f1e887da0000")
CALL_TARGET = 0x03064AA1          # the original callee of both sites
GETTER = 0x02F7DAA0              # fcn_02f7daa0(stat, kind) with ecx = player

# Data block, at CAVE + 0x00. The cave writes the first five dwords itself;
# MatchRatings.lua writes the six config floats before the sites are patched.
OFF_RET, OFF_THIS, OFF_MS, OFF_TB, OFF_PL = 0x00, 0x04, 0x08, 0x0C, 0x10
OFF_GOAL, OFF_ASSIST, OFF_YELLOW, OFF_RED = 0x14, 0x18, 0x1C, 0x20
OFF_MIN, OFF_MAX = 0x24, 0x28

# Offsets the code relies on (all verified against the exe).
ANALYSIS_SESSION = 0xA240        # [this + 0xa240] is the session object
SESSION_STATE = 0x317FC          # fcn_030863e5: lea eax, [ecx + 0x317fc]
PLAYER_OFF = 0x3804              # fcn_02f7dee2: match_state + 0x3804 + ...
TEAM_STRIDE = 0x28E30
SLOT_STRIDE = 0x12B0
START_MINUTE = 0xFEC               # +0xfec: -1 = did not play
RATING_OFF = 0x1034                # the rating float the cave adjusts

ASM = r"""
    pop     dword ptr [C_RET]
    mov     dword ptr [C_THIS], ecx
    call    0x03064aa1                 ; the original function, vanilla first
    pushad
    pushfd
    mov     eax, dword ptr [C_THIS]
    mov     eax, dword ptr [eax + 0xa240]
    test    eax, eax
    je      done                       ; no session: leave the ratings alone
    add     eax, 0x317fc
    mov     dword ptr [C_MS], eax
    xor     ebx, ebx                   ; team 0, then 1
team:
    mov     eax, ebx
    imul    eax, eax, 0x28e30
    add     eax, dword ptr [C_MS]
    mov     dword ptr [C_TB], eax
    xor     esi, esi                   ; slot 0 .. 31
slot:
    mov     eax, esi
    imul    eax, eax, 0x12b0
    add     eax, dword ptr [C_TB]
    add     eax, 0x3804
    cmp     byte ptr [eax + 0xfec], 0xff
    je      next                       ; did not play
    mov     dword ptr [C_PL], eax
    xorps   xmm2, xmm2                 ; the rating delta
    push    5
    push    0
    mov     ecx, eax
    call    0x02f7daa0                 ; goals
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_GOAL]
    addss   xmm2, xmm1
    push    5
    push    4
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; assists
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_ASSIST]
    addss   xmm2, xmm1
    push    5
    push    0x2d
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; yellow cards
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_YELLOW]
    subss   xmm2, xmm1
    push    5
    push    0x2e
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; red cards
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_RED]
    subss   xmm2, xmm1
    mov     eax, dword ptr [C_PL]
    movss   xmm0, dword ptr [eax + 0x1034]
    addss   xmm0, xmm2
    maxss   xmm0, dword ptr [C_MIN]
    minss   xmm0, dword ptr [C_MAX]
    movss   dword ptr [eax + 0x1034], xmm0
next:
    inc     esi
    cmp     esi, 0x20
    jl      slot
    inc     ebx
    cmp     ebx, 2
    jl      team
done:
    popfd
    popad
    jmp     dword ptr [C_RET]
"""

# The assembled code, filled in by `ratings_cave.py build` (do not edit by hand;
# MatchRatings.lua ships the same bytes and test_ratings.py compares all three).
CODE_HEX = (
    "8f050095fc03890d0495fc03e850b509ff609ca10495fc038b8040a2000085c00f84fe00"
    "000005fc170300a30895fc0331db89d869c0308e020003050895fc03a30c95fc0331f689"
    "f069c0b012000003050c95fc03050438000080b8ec0f0000ff0f84a9000000a31095fc03"
    "0f57d26a056a0089c1e8e644fbfef30f2ac8f30f590d1495fc03f30f58d16a056a048b0d"
    "1095fc03e8c744fbfef30f2ac8f30f590d1895fc03f30f58d16a056a2d8b0d1095fc03e8"
    "a844fbfef30f2ac8f30f590d1c95fc03f30f5cd16a056a2e8b0d1095fc03e88944fbfef3"
    "0f2ac8f30f590d2095fc03f30f5cd1a11095fc03f30f108034100000f30f58c2f30f5f05"
    "2495fc03f30f5d052895fc03f30f1180341000004683fe200f8c2dffffff4383fb020f8c"
    "0effffff9d61ff250095fc03"
)


def _labels():
    return {
        "C_RET": CAVE + OFF_RET,
        "C_THIS": CAVE + OFF_THIS,
        "C_MS": CAVE + OFF_MS,
        "C_TB": CAVE + OFF_TB,
        "C_PL": CAVE + OFF_PL,
        "C_GOAL": CAVE + OFF_GOAL,
        "C_ASSIST": CAVE + OFF_ASSIST,
        "C_YELLOW": CAVE + OFF_YELLOW,
        "C_RED": CAVE + OFF_RED,
        "C_MIN": CAVE + OFF_MIN,
        "C_MAX": CAVE + OFF_MAX,
    }


def code_size():
    return len(bytes.fromhex(CODE_HEX)) if CODE_HEX else 0


def cave_end():
    return CAVE + DATA_SIZE + code_size()


def assemble():
    """The cave code as bytes, from ASM."""
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    labels = _labels()
    src = "\n".join(line.split(";")[0] for line in ASM.splitlines())
    for name in sorted(labels, key=len, reverse=True):
        src = src.replace("[%s]" % name, "[0x%x]" % labels[name])
    # The cave code lives at CAVE + CODE_OFF: relative jumps are assembled with
    # that base, absolute addresses were substituted above.
    code, _ = ks.asm(src, addr=CAVE + CODE_OFF)
    if code is None:
        raise SystemExit("keystone could not assemble the cave")
    return bytes(code)


def config_image(goal, assist, yellow, red, rmin, rmax):
    """The 0x40-byte data block: five zero dwords the cave fills in, six floats."""
    block = bytearray(DATA_SIZE)
    struct.pack_into("<6f", block, OFF_GOAL, goal, assist, yellow, red, rmin, rmax)
    return bytes(block)


def build_image(goal, assist, yellow, red, rmin, rmax):
    return config_image(goal, assist, yellow, red, rmin, rmax) + bytes.fromhex(CODE_HEX)


def patched_site(site, site_bytes):
    """The 8 bytes the module writes at a site: the same push/mov, call -> cave."""
    rel = (CAVE + CODE_OFF) - (site + 8)
    return site_bytes[:3] + b"\xe8" + struct.pack("<i", rel)


def reference_rating(rating, goals, assists, yellows, reds,
                     goal=0.6, assist=0.4, yellow=0.3, red=1.0,
                     rmin=0.0, rmax=10.0):
    """The arithmetic of the cave, in Python (the test compares against it)."""
    delta = goals * goal + assists * assist - yellows * yellow - reds * red
    return max(rmin, min(rmax, rating + delta))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "info"
    if cmd == "info":
        print("CAVE      0x%08x  data 0x%x + code %d bytes -> 0x%08x"
              % (CAVE, DATA_SIZE, code_size(), cave_end()))
        print("SITE1     0x%08x  %s" % (SITE1, SITE1_BYTES.hex()))
        print("SITE2     0x%08x  %s" % (SITE2, SITE2_BYTES.hex()))
        print("patched   %s" % patched_site(SITE1, SITE1_BYTES).hex())
        print("CODE_HEX  %s" % (CODE_HEX[:64] + ("..." if len(CODE_HEX) > 64 else "")))
        return 0
    if cmd == "build":
        got = assemble().hex()
        if not CODE_HEX:
            print(got)
            return 0
        if got == CODE_HEX:
            print("ok: %d bytes of cave code match CODE_HEX" % (len(got) // 2))
            return 0
        print("MISMATCH")
        print("got  %s" % got)
        print("want %s" % CODE_HEX)
        return 1
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
