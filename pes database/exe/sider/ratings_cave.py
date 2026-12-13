"""What MatchRatings.lua puts into PES2017.exe, and the same arithmetic as Python.

    python3 ratings_cave.py            print the layout and the code bytes
    python3 ratings_cave.py build      assemble the code again (needs: pip install keystone-engine)
                                       and compare it with the bytes kept in this file

MatchRatings.lua (version 3) enhances the rating of every player after a PLAYED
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
  fcn_030863e5), skips the non-players (+0xfec == -1), reads the stat counts
  with the game's own getter fcn_02f7daa0(stat, kind 5) and writes

      +0x1034 = clamp(+0x1034 + goals * GOAL_BONUS + assists * ASSIST_BONUS
                              + shots_on_target * SHOT_BONUS
                              + through_passes * THROUGH_BONUS
                              + tackles_won * TACKLE_BONUS
                              + interceptions * INTERCEPT_BONUS
                              + clearances * CLEAR_BONUS
                              + saves * SAVE_BONUS
                              + dribbles * DRIBBLE_BONUS
                              - yellows * YELLOW_PENALTY - reds * RED_PENALTY
                              - fouls * FOUL_PENALTY
                              - max(0, inframe_faced - saves) * CONCEDED_PENALTY,
                      RATING_MIN, RATING_MAX)

  The last term is the goals-conceded follow-up: in-frame shots faced minus
  saves counts the on-target shots the goalkeeper did not stop (a goal from a
  shot is exactly that; own goals are not GK-faced shots and do not count).
  Only goalkeepers ever accumulate 0x6e/0x6f - the shot handler sets the stat
  context to the opposing team's goalkeeper (fcn_0308cb94 -> fcn_0308cc64)
  before the increments - so no position lookup is needed and an outfield
  player's term is always zero. Vanilla's own rating uses0x6e/0x6f only as
  the save ratio; the additive delta previously rewarded saves with no cost
  for goals, which this term fixes.

  Stat ids on the match player object (player + 8 + id * 0x24, nine period
  dwords; kind 5 sums the match), each one confirmed twice - by the handler
  table at 0x01f25c38 (.xtls: {name string, handler} pairs, where every
  handler pushes its stat id into fcn_02e0206f, e.g. CardYellow pushes 0x2d,
  GKSave pushes 0x6f, TackleSuccess pushes 0x26) and by the increment call
  fcn_02f7db4f(id, period, 1) in the match event handlers of 030.c:

      0x00  goals       fcn_03060c98 (goal event) does fcn_02f7db4f(0, ...)
                        for the scorer; fcn_03704b6f stores stat 0 into the
                        summary byte +8; stats screen column 0
      0x04  assists     the same goal event does fcn_02f7db4f(4, ...) for
                        the second player; summary byte +9; column 3
      0x09  on target   StatsPlayerShootSuccess: the shot handler
                        fcn_0306147b increments it (flag +0x4b) and so does
                        the goal handler (a goal is on target)
      0x12  throughs    StatsPlayerPassThrouhSuccess: the pass handler
                        fcn_03061c18 increments 0x11 always and 0x12 when
                        the pass found its target (chance creation)
      0x26  tackles     StatsPlayerTackleSuccess: the tackle handler
                        fcn_0305ecb3 (dispatcher cases 0x1b/0x1c) increments
                        the total 0x25 always and 0x26 on success
      0x3e  cuts        StatsPlayerCutPass: the pressure/duel handler
                        fcn_03061f76 increments it next to the unnamed
                        attempt counter 0x3d (passes cut, i.e. interceptions)
      0x2a  clearances  StatsPlayerClear: fcn_0305ec53 (case 0x1a)
      0x6e  in frame    StatsPlayerGKInframeShootFaced: the shot handler's
                        goalkeeper branch, flag +0x4c (in frame) copied from
                        the raw shot event +0x42 in fcn_0305d3f1; only the
                        opposing team's goalkeeper is the stat context
      0x6f  saves       StatsPlayerGKSave: the same branch, flag +0x4d (the
                        shot outcome's saved bit); next to it 0x6d faced and
                        0x70 from inside the box
      0x36  dribbles    StatsPlayerDribbleSuccess: fcn_0305eb0b (case 0x19)
                        increments the total 0x35 and 0x36 on success
      0x2d  yellow      fcn_0306457f/fcn_030624bb increment it; fcn_03704b6f
                        stores it in the 2-bit summary field (bits 19..20)
      0x2e  red         the same handlers; 1-bit summary field (bit 18)
      0x2b  fouls       StatsPlayerFoul: fcn_030624bb increments 0x2b before
                        the card and offsides counts (0x2c)

  The stats screen fcn_032153c6 reads the same ids back for its columns
  (goals, assists, shots total/in-frame, pass and tackle percentages, GK
  saves ...), which is the second independent confirmation.

  What is deliberately NOT used: cross completions (StatsPlayerCenteringSuccess
  0x16 exists in the name table but no handler in the decompiled sources ever
  increments it), offsides, raw pass totals (a completion bonus would reward
  sideways centre-back passing), and any minutes factor (the delta accumulates
  from real match events, so it is already proportional to time played).

  What changes in the game: only the float at match-player +0x1034, between
  fcn_03064aa1 and the readers of the rating (after_matches_2's
  fcn_03704b6f -> fcn_037048be writes round(+0x1034 * 10) into the summary
  bits 7..13, clamped to 100; the ML staff report fcn_03633dc9 sums it the
  same way). No file, no save and no other memory is touched.

Memory cave (verified zeroed in PES2017.exe, inside the unused run of zeros
in .trace between the budget keys of MLMoney.lua, which end at 0x03fc943f,
and the function that starts at 0x03fc9da0). It moved from 0x03fc9500 to
0x03fc9460 for the conceded term - the old spot ended 12 bytes short of
SeasonAwards.lua's cave at 0x03fc9780, which the new code would have hit:

  - CAVE  0x03fc9460 .. (data 0x50 bytes, then the code; must end
                        before 0x03fc9780, SeasonAwards.lua's cave)
"""
import struct
import sys

CAVE = 0x03FC9460
DATA_SIZE = 0x50
CODE_OFF = 0x50

# The two call sites inside fcn_03056e2d: push edi; mov ecx, esi; call fcn_03064aa1.
# The addresses are where the 8-byte pattern starts; the call itself is at site + 3
# and its rel32 is read from site + 4, so the cave is (CAVE + CODE_OFF) - (site + 8).
SITE1, SITE2 = 0x03056F30, 0x03057012
SITE1_BYTES = bytes.fromhex("5789f1e869db0000")
SITE2_BYTES = bytes.fromhex("5789f1e887da0000")
CALL_TARGET = 0x03064AA1          # the original callee of both sites
GETTER = 0x02F7DAA0              # fcn_02f7daa0(stat, kind) with ecx = player

# The settings, in the order their floats sit in the cave (CAVE + 0x14 upward).
SETTINGS = (
    "GOAL_BONUS", "ASSIST_BONUS", "SHOT_BONUS", "THROUGH_BONUS",
    "TACKLE_BONUS", "INTERCEPT_BONUS", "CLEAR_BONUS", "SAVE_BONUS",
    "DRIBBLE_BONUS", "YELLOW_PENALTY", "RED_PENALTY", "FOUL_PENALTY",
    "CONCEDED_PENALTY", "RATING_MIN", "RATING_MAX",
)
DEFAULTS = (0.6, 0.4, 0.2, 0.15, 0.15, 0.1, 0.05, 0.1, 0.05,
            0.3, 1.0, 0.1, 0.5, 0.0, 10.0)

# Data block, at CAVE + 0x00. The cave writes the first five dwords itself;
# MatchRatings.lua writes the config floats before the sites are patched.
OFF_RET, OFF_THIS, OFF_MS, OFF_TB, OFF_PL = 0x00, 0x04, 0x08, 0x0C, 0x10
(OFF_GOAL, OFF_ASSIST, OFF_SHOT, OFF_THROUGH, OFF_TACKLE, OFF_INTERCEPT,
 OFF_CLEAR, OFF_SAVE, OFF_DRIBBLE, OFF_YELLOW, OFF_RED, OFF_FOUL,
 OFF_CONCEDED, OFF_MIN, OFF_MAX) = (0x14 + 4 * i for i in range(len(SETTINGS)))

# Offsets the code relies on (all verified against the exe).
ANALYSIS_SESSION = 0xA240        # [this + 0xa240] is the session object
SESSION_STATE = 0x317FC          # fcn_030863e5: lea eax, [ecx + 0x317fc]
PLAYER_OFF = 0x3804              # fcn_02f7dee2: match_state + 0x3804 + ...
TEAM_STRIDE = 0x28E30
SLOT_STRIDE = 0x12B0
START_MINUTE = 0xFEC               # +0xfec: -1 = did not play
RATING_OFF = 0x1034                # the rating float the cave adjusts

# Stat ids read by the cave (see the table in the module docstring).
STAT_GOAL, STAT_ASSIST = 0x00, 0x04
STAT_SHOT, STAT_THROUGH = 0x09, 0x12
STAT_TACKLE, STAT_INTERCEPT = 0x26, 0x3E
STAT_CLEAR, STAT_SAVE, STAT_DRIBBLE = 0x2A, 0x6F, 0x36
STAT_INFRAME = 0x6E                # GK in-frame shots faced; only goalkeepers get it
STAT_YELLOW, STAT_RED, STAT_FOUL = 0x2D, 0x2E, 0x2B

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
    push    9
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; shots on target
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_SHOT]
    addss   xmm2, xmm1
    push    5
    push    0x12
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; completed through balls
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_THROUGH]
    addss   xmm2, xmm1
    push    5
    push    0x26
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; tackles won
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_TACKLE]
    addss   xmm2, xmm1
    push    5
    push    0x3e
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; passes cut (interceptions)
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_INTERCEPT]
    addss   xmm2, xmm1
    push    5
    push    0x2a
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; clearances
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_CLEAR]
    addss   xmm2, xmm1
    push    5
    push    0x6f
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; saves
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_SAVE]
    addss   xmm2, xmm1
    push    5
    push    0x36
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; dribbles beaten
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_DRIBBLE]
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
    push    5
    push    0x2b
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; fouls committed
    cvtsi2ss xmm1, eax
    mulss   xmm1, dword ptr [C_FOUL]
    subss   xmm2, xmm1
    push    5
    push    0x6e
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; in-frame shots faced (goalkeepers only)
    cvtsi2ss xmm1, eax
    push    5
    push    0x6f
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0                 ; saves
    cvtsi2ss xmm0, eax
    subss   xmm1, xmm0                 ; in-frame not saved = goals conceded
    xorps   xmm0, xmm0
    maxss   xmm1, xmm0                 ; never below zero
    mulss   xmm1, dword ptr [C_CONCEDED]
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
    "8f056094fc03890d6494fc03e8e0b509ff609ca16494fc038b8040a2000085c00f843302000005fc170300a36894fc0331db89d869c0308e020003056894fc03a36c94fc0331f689f069c0b012000003056c94fc03050438000080b8ec0f0000ff0f84de010000a37094fc030f57d26a056a0089c1e87645fbfef30f2ac8f30f590d7494fc03f30f58d16a056a048b0d7094fc03e85745fbfef30f2ac8f30f590d7894fc03f30f58d16a056a098b0d7094fc03e83845fbfef30f2ac8f30f590d7c94fc03f30f58d16a056a128b0d7094fc03e81945fbfef30f2ac8f30f590d8094fc03f30f58d16a056a268b0d7094fc03e8fa44fbfef30f2ac8f30f590d8494fc03f30f58d16a056a3e8b0d7094fc03e8db44fbfef30f2ac8f30f590d8894fc03f30f58d16a056a2a8b0d7094fc03e8bc44fbfef30f2ac8f30f590d8c94fc03f30f58d16a056a6f8b0d7094fc03e89d44fbfef30f2ac8f30f590d9094fc03f30f58d16a056a368b0d7094fc03e87e44fbfef30f2ac8f30f590d9494fc03f30f58d16a056a2d8b0d7094fc03e85f44fbfef30f2ac8f30f590d9894fc03f30f5cd16a056a2e8b0d7094fc03e84044fbfef30f2ac8f30f590d9c94fc03f30f5cd16a056a2b8b0d7094fc03e82144fbfef30f2ac8f30f590da094fc03f30f5cd16a056a6e8b0d7094fc03e80244fbfef30f2ac86a056a6f8b0d7094fc03e8ef43fbfef30f2ac0f30f5cc80f57c0f30f5fc8f30f590da494fc03f30f5cd1a17094fc03f30f108034100000f30f58c2f30f5f05a894fc03f30f5d05ac94fc03f30f1180341000004683fe200f8cf8fdffff4383fb020f8cd9fdffff9d61ff256094fc03"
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
        "C_SHOT": CAVE + OFF_SHOT,
        "C_THROUGH": CAVE + OFF_THROUGH,
        "C_TACKLE": CAVE + OFF_TACKLE,
        "C_INTERCEPT": CAVE + OFF_INTERCEPT,
        "C_CLEAR": CAVE + OFF_CLEAR,
        "C_SAVE": CAVE + OFF_SAVE,
        "C_DRIBBLE": CAVE + OFF_DRIBBLE,
        "C_YELLOW": CAVE + OFF_YELLOW,
        "C_RED": CAVE + OFF_RED,
        "C_FOUL": CAVE + OFF_FOUL,
        "C_CONCEDED": CAVE + OFF_CONCEDED,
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


def config_image(cfg=None):
    """The 0x50-byte data block: five zero dwords the cave fills in, then the floats."""
    cfg = DEFAULTS if cfg is None else tuple(cfg)
    if len(cfg) != len(SETTINGS):
        raise SystemExit("config needs %d values" % len(SETTINGS))
    block = bytearray(DATA_SIZE)
    struct.pack_into("<%df" % len(cfg), block, OFF_GOAL, *cfg)
    return bytes(block)


def build_image(cfg=None):
    return config_image(cfg) + bytes.fromhex(CODE_HEX)


def patched_site(site, site_bytes):
    """The 8 bytes the module writes at a site: the same push/mov, call -> cave."""
    rel = (CAVE + CODE_OFF) - (site + 8)
    return site_bytes[:3] + b"\xe8" + struct.pack("<i", rel)


def reference_rating(rating, goals=0, assists=0, yellows=0, reds=0,
                     shots=0, through=0, tackle=0, intercept=0, clear=0,
                     save=0, dribble=0, foul=0, inframe=0, cfg=None):
    """The arithmetic of the cave, in Python (the test compares against it)."""
    w = dict(zip(SETTINGS, DEFAULTS if cfg is None else cfg))
    conceded = max(0, inframe - save)
    delta = (goals * w["GOAL_BONUS"] + assists * w["ASSIST_BONUS"]
             + shots * w["SHOT_BONUS"] + through * w["THROUGH_BONUS"]
             + tackle * w["TACKLE_BONUS"] + intercept * w["INTERCEPT_BONUS"]
             + clear * w["CLEAR_BONUS"] + save * w["SAVE_BONUS"]
             + dribble * w["DRIBBLE_BONUS"]
             - yellows * w["YELLOW_PENALTY"] - reds * w["RED_PENALTY"]
             - foul * w["FOUL_PENALTY"]
             - conceded * w["CONCEDED_PENALTY"])
    return max(w["RATING_MIN"], min(w["RATING_MAX"], rating + delta))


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
