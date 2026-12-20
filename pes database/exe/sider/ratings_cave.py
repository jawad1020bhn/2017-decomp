"""What MatchRatings.lua puts into PES2017.exe, and the same arithmetic as Python.

    python3 ratings_cave.py            print the layout and the code bytes
    python3 ratings_cave.py build      assemble the code again (needs: pip install keystone-engine)
                                       and compare it with the bytes kept in this file

MatchRatings.lua (version 4) gives every player realistic played-match ratings
in PES 2017 (1.04 and 1.05, sha256 44b0caaa... and 910993c9...), in all game modes - exhibition, Master League,
cups, locally played games - not only Master League. Simulated matches are not
touched: those are MLSimMatch.lua's fcn_03708cc4 path.

How it works (see the header of MatchRatings.lua for the full write-up):

  The match scene task fcn_02bfba7c -> fcn_03056e2d calls fcn_03064aa1 twice
  per match, at two sites:

      site 1  0x03056f30   (phase 1 -> 2; the e8 call is at 0x03056f33)
      site 2  0x03057012   (phase 0, state != 0x37 and +0x14 == 2; e8 at 0x03057015)

  Both sites begin "57 89 f1 e8 .. .. .. .." (push edi; mov ecx, esi; call
  fcn_03064aa1). Only the 5-byte call is rewritten to call the cave. The cave
  runs the original fcn_03064aa1 first so vanilla writes +0x1034 fresh on every
  invocation and adjustments never compound across the two calls.

  For team 0/1 x slot 0..31 (team_base = match_state + team * 0x28e30,
  player = team_base + 0x3804 + slot * 0x12b0, match_state = [this + 0xa240]
  + 0x317fc), the cave skips non-players (+0xfec == 0xff) and players with
  under 5 minutes played (end +0xfed - start +0xfec < 5, leaving vanilla's 0.0
  "no rating" untouched). For every other player it computes:

      non_pk_goals = max(0, goals(0x00) - pk_goals(0x03))
      sot_no_goal  = max(0, on_target(0x09) - goals(0x00))
      shots_miss   = max(0, shots(0x05) - on_target(0x09))
      pk_miss      = max(0, pk_shots(0x0c) - pk_goals(0x03))
      through_miss = max(0, through_att(0x11) - through_ok(0x12))
      long_miss    = max(0, long_att(0x13) - long_ok(0x14))
      dribble_fail = max(0, dribble_att(0x35) - dribble_ok(0x36))
      tackle_fail  = max(0, tackle_att(0x25) - tackle_ok(0x26))
      gk_conceded  = max(0, inframe_faced(0x6e) - saves(0x6f))

      delta = non_pk_goals * GOAL_BONUS + pk_goals * PK_GOAL_BONUS
            + assists * ASSIST_BONUS
            + sot_no_goal * SHOT_BONUS - shots_miss * SHOT_MISS_PENALTY
            - pk_miss * PK_MISS_PENALTY - own_goals * OWN_GOAL_PENALTY
            - offsides * OFFSIDE_PENALTY
            + through_ok * THROUGH_BONUS - through_miss * THROUGH_MISS_PENALTY
            + long_ok * LONG_PASS_BONUS - long_miss * LONG_PASS_MISS_PENALTY
            + dribble_ok * DRIBBLE_BONUS - dribble_fail * DRIBBLE_FAIL_PENALTY
            + tackle_ok * TACKLE_BONUS - tackle_fail * TACKLE_FAIL_PENALTY
            + intercepts * INTERCEPT_BONUS + clears * CLEAR_BONUS
            - fouls * FOUL_PENALTY - yellows * YELLOW_PENALTY - reds * RED_PENALTY
            + saves * SAVE_BONUS + saves_box * SAVE_BOX_BONUS
            - gk_conceded * CONCEDED_PENALTY
            + pass_acc_delta (if passes_att >= 10)
            + result / clean_sheet / df_conceded (if minutes >= 45)

      raw = old + delta
      if SOFT_CAP_K > 0 and raw > SOFT_CAP_START and RATING_MAX > SOFT_CAP_START:
          excess = raw - SOFT_CAP_START
          raw = SOFT_CAP_START + (RATING_MAX - SOFT_CAP_START) * excess / (excess + SOFT_CAP_K)
      +0x1034 = clamp(raw, RATING_MIN, RATING_MAX)

  Stat ids on the match player object (player + 8 + id * 0x24; getter
  fcn_02f7daa0(id, 5) sums the match), confirmed by both the name table at
  0x01f25c38 and the event handlers in 030.c (and raw asm for 0x01 own goal):

      0x00  goals           StatsPlayerGoal               fcn_03060c98
      0x01  own goals       StatsPlayerOwnGoal            fcn_03060c98 (0x0306108f)
      0x03  penalty goals   StatsPlayerPKGoal             fcn_03060c98 (period != 4)
      0x04  assists         StatsPlayerAssist             fcn_03060c98
      0x05  shots           StatsPlayerShoot              fcn_0306147b & fcn_03060c98
      0x09  on target       StatsPlayerShootSuccess       fcn_0306147b & fcn_03060c98
      0x0c  penalty shots   StatsPlayerShootPK            fcn_0306147b & fcn_03060c98 (period < 4)
      0x0d  passes att      StatsPlayerPass               fcn_03061c18
      0x0e  passes ok       StatsPlayerPassSuccess        fcn_03061c18
      0x11  through att     StatsPlayerPassThrouh         fcn_03061c18
      0x12  through ok      StatsPlayerPassThrouhSuccess  fcn_03061c18
      0x13  long pass att   StatsPlayerPassLong           fcn_03061c18
      0x14  long pass ok    StatsPlayerPassLongSuccess    fcn_03061c18
      0x25  tackle att      StatsPlayerTackle             fcn_0305ecb3
      0x26  tackle ok       StatsPlayerTackleSuccess      fcn_0305ecb3
      0x2a  clearances      StatsPlayerClear              fcn_0305ec53
      0x2b  fouls           StatsPlayerFoul               fcn_030624bb
      0x2c  offsides        StatsPlayerOffSide            fcn_030624bb
      0x2d  yellow cards    StatsPlayerCardYellow         fcn_030624bb / fcn_0306457f
      0x2e  red cards       StatsPlayerCardRed            fcn_030624bb / fcn_0306457f
      0x35  dribble att     StatsPlayerDribble            fcn_0305eb0b
      0x36  dribble ok      StatsPlayerDribbleSuccess     fcn_0305eb0b
      0x3e  interceptions   StatsPlayerCutPass            fcn_03061f76
      0x6e  in-frame faced  StatsPlayerGKInframeShootFaced fcn_0306147b (GK only)
      0x6f  saves           StatsPlayerGKSave             fcn_0306147b (GK only)
      0x70  box saves       StatsPlayerGKShootPA          fcn_0306147b (GK only)

  Team score uses fcn_02f7c85b(5) with ecx = team_base (same call fcn_03060c98
  and fcn_03063366 use). Played position uses fcn_02f7dbaf() with ecx = player
  (returns 0=GK, 1=CB, 2=LB, 3=RB, 4..12=MF/FW, 13=unknown from +0xffc).
  All four native getters (fcn_02f7daa0, fcn_02f7c85b, fcn_02f7c76b,
  fcn_02f7dbaf) were verified to touch zero XMM registers.

  Cross completions (0x16) are still left out because PES2017's own pass
  handler never increments 0x16 (it jumps to a duplicate 0x15 increment).

Memory cave: moved out of 0x02597400..0x02599fff (non-empty/unsafe on some
exe builds) to 0x02602000 in the verified .code zero tail (after MLNews v4
at 0x02600000..0x026010a4, before MLRanking v2 at 0x02603000).
"""
import struct
import sys

CAVE = 0x06CBE9E0             # .data RWX page-tail padding (past vsz 0x06cbe9d2)
DATA_SIZE = 0xC0
CODE_OFF = 0xC0

# Two call sites inside fcn_03056e2d: push edi; mov ecx, esi; call fcn_03064aa1.
SITE1, SITE2 = 0x03056F30, 0x03057012
SITE1_BYTES = bytes.fromhex("5789f1e869db0000")
SITE2_BYTES = bytes.fromhex("5789f1e887da0000")
CALL_TARGET = 0x03064AA1          # original callee of both sites
GETTER = 0x02F7DAA0               # fcn_02f7daa0(stat, kind) with ecx = player
TEAM_SCORE = 0x02F7C85B           # fcn_02f7c85b(kind) with ecx = team_base
PLAYER_POS = 0x02F7DBAF           # fcn_02f7dbaf() with ecx = player -> 0..13

# Settings in the exact order their binary32 floats sit at CAVE + 0x20.
SETTINGS = (
    "GOAL_BONUS", "PK_GOAL_BONUS", "ASSIST_BONUS",
    "SHOT_BONUS", "SHOT_MISS_PENALTY",
    "PK_MISS_PENALTY", "OWN_GOAL_PENALTY", "OFFSIDE_PENALTY",
    "PASS_ACC_BASELINE", "PASS_ACC_WEIGHT",
    "THROUGH_BONUS", "THROUGH_MISS_PENALTY",
    "LONG_PASS_BONUS", "LONG_PASS_MISS_PENALTY",
    "DRIBBLE_BONUS", "DRIBBLE_FAIL_PENALTY",
    "TACKLE_BONUS", "TACKLE_FAIL_PENALTY",
    "INTERCEPT_BONUS", "CLEAR_BONUS",
    "FOUL_PENALTY", "YELLOW_PENALTY", "RED_PENALTY",
    "SAVE_BONUS", "SAVE_BOX_BONUS", "CONCEDED_PENALTY",
    "GK_CLEAN_SHEET_BONUS", "DF_CLEAN_SHEET_BONUS", "DF_CONCEDED_PENALTY",
    "WIN_BONUS", "LOSS_PENALTY",
    "SOFT_CAP_START", "SOFT_CAP_K",
    "RATING_MIN", "RATING_MAX",
)
DEFAULTS = (
    0.45, 0.25, 0.30,
    0.08, 0.05,
    0.75, 0.85, 0.06,
    0.80, 1.50,
    0.10, 0.03,
    0.04, 0.02,
    0.06, 0.04,
    0.10, 0.05,
    0.07, 0.04,
    0.08, 0.30, 1.20,
    0.10, 0.08, 0.45,
    0.35, 0.20, 0.10,
    0.15, 0.15,
    8.0, 2.0,
    3.0, 10.0,
)

# Fixed pass-accuracy guardrails (kept out of Lua settings to keep config tidy).
PASS_MIN = 10.0
PASS_LO = -0.45
PASS_HI = 0.30
RESULT_MIN_MINUTES = 45
MIN_RATED_MINUTES = 5

# Runtime dwords at CAVE + 0x00..0x1f.
OFF_RET, OFF_THIS, OFF_MS, OFF_TB, OFF_PL, OFF_MYG, OFF_OPPG, OFF_MIN = (
    0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C
)
OFF_CFG = 0x20
(OFF_GOAL, OFF_PK_GOAL, OFF_ASSIST,
 OFF_SHOT, OFF_SHOT_MISS,
 OFF_PK_MISS, OFF_OWN_GOAL, OFF_OFFSIDE,
 OFF_PASS_BASE, OFF_PASS_W,
 OFF_THROUGH, OFF_THROUGH_MISS,
 OFF_LONG, OFF_LONG_MISS,
 OFF_DRIBBLE, OFF_DRIBBLE_FAIL,
 OFF_TACKLE, OFF_TACKLE_FAIL,
 OFF_INTERCEPT, OFF_CLEAR,
 OFF_FOUL, OFF_YELLOW, OFF_RED,
 OFF_SAVE, OFF_SAVE_BOX, OFF_CONCEDED,
 OFF_GK_CS, OFF_DF_CS, OFF_DF_CONCEDED,
 OFF_WIN, OFF_LOSS,
 OFF_SOFT_START, OFF_SOFT_K,
 OFF_RMIN, OFF_RMAX) = (OFF_CFG + 4 * i for i in range(len(SETTINGS)))

# Internal constants immediately after the 35 config floats.
OFF_PASS_MIN = OFF_CFG + 4 * len(SETTINGS)
OFF_ONE = OFF_PASS_MIN + 4
OFF_PASS_LO = OFF_PASS_MIN + 8
OFF_PASS_HI = OFF_PASS_MIN + 12

# Verified game object offsets.
ANALYSIS_SESSION = 0xA240
SESSION_STATE = 0x317FC
PLAYER_OFF = 0x3804
TEAM_STRIDE = 0x28E30
SLOT_STRIDE = 0x12B0
START_MINUTE = 0xFEC
END_MINUTE = 0xFED
RATING_OFF = 0x1034

ASM = r"""
    pop     dword ptr [C_RET]
    mov     dword ptr [C_THIS], ecx
    call    0x03064aa1                 ; run vanilla first so rating is always fresh
    pushad
    pushfd
    mov     eax, dword ptr [C_THIS]
    mov     eax, dword ptr [eax + 0xa240]
    test    eax, eax
    je      done
    add     eax, 0x317fc
    mov     dword ptr [C_MS], eax
    xorps   xmm4, xmm4                 ; constant 0.0
    xor     ebx, ebx                   ; team 0, then 1
team:
    mov     eax, ebx
    imul    eax, eax, 0x28e30
    add     eax, dword ptr [C_MS]
    mov     dword ptr [C_TB], eax
    push    5
    mov     ecx, eax
    call    0x02f7c85b                 ; my team goals
    mov     dword ptr [C_MYG], eax
    mov     eax, ebx
    xor     eax, 1
    imul    eax, eax, 0x28e30
    add     eax, dword ptr [C_MS]
    push    5
    mov     ecx, eax
    call    0x02f7c85b                 ; opponent team goals
    mov     dword ptr [C_OPPG], eax
    xor     esi, esi                   ; slot 0 .. 31
slot:
    mov     eax, esi
    imul    eax, eax, 0x12b0
    add     eax, dword ptr [C_TB]
    add     eax, 0x3804
    movzx   ecx, byte ptr [eax + 0xfec]
    cmp     ecx, 0xff
    je      next                       ; did not play
    movzx   edx, byte ptr [eax + 0xfed]
    sub     edx, ecx
    cmp     edx, 5
    jl      next                       ; < 5 min: keep vanilla's 0.0 ("no rating")
    mov     dword ptr [C_MIN], edx
    mov     dword ptr [C_PL], eax
    xorps   xmm2, xmm2                 ; rating delta accumulator

    ; --- Scoring & Attacking ---
    mov     eax, 0x00
    mov     edx, 0x03
    call    diff_stat                  ; non-PK goals = max(0, goals - pk_goals)
    mulss   xmm0, dword ptr [C_GOAL]
    addss   xmm2, xmm0

    mov     eax, 0x03
    call    read_stat                  ; PK goals
    mulss   xmm0, dword ptr [C_PK_GOAL]
    addss   xmm2, xmm0

    mov     eax, 0x04
    call    read_stat                  ; assists
    mulss   xmm0, dword ptr [C_ASSIST]
    addss   xmm2, xmm0

    mov     eax, 0x09
    mov     edx, 0x00
    call    diff_stat                  ; non-goal shots on target
    mulss   xmm0, dword ptr [C_SHOT]
    addss   xmm2, xmm0

    mov     eax, 0x05
    mov     edx, 0x09
    call    diff_stat                  ; off-target / blocked shots
    mulss   xmm0, dword ptr [C_SHOT_MISS]
    subss   xmm2, xmm0

    mov     eax, 0x0c
    mov     edx, 0x03
    call    diff_stat                  ; missed in-match penalties
    mulss   xmm0, dword ptr [C_PK_MISS]
    subss   xmm2, xmm0

    mov     eax, 0x01
    call    read_stat                  ; own goals
    mulss   xmm0, dword ptr [C_OWN_GOAL]
    subss   xmm2, xmm0

    mov     eax, 0x2c
    call    read_stat                  ; offsides
    mulss   xmm0, dword ptr [C_OFFSIDE]
    subss   xmm2, xmm0

    ; --- Passing & Creation ---
    mov     eax, 0x0d
    call    read_stat                  ; passes attempted
    movaps  xmm3, xmm0
    comiss  xmm3, dword ptr [C_PASS_MIN]
    jb      skip_pass
    mov     eax, 0x0e
    call    read_stat                  ; passes completed
    divss   xmm0, xmm3
    maxss   xmm0, xmm4
    minss   xmm0, dword ptr [C_ONE]
    subss   xmm0, dword ptr [C_PASS_BASE]
    mulss   xmm0, dword ptr [C_PASS_W]
    maxss   xmm0, dword ptr [C_PASS_LO]
    minss   xmm0, dword ptr [C_PASS_HI]
    addss   xmm2, xmm0
skip_pass:
    mov     eax, 0x12
    call    read_stat                  ; completed through balls
    mulss   xmm0, dword ptr [C_THROUGH]
    addss   xmm2, xmm0

    mov     eax, 0x11
    mov     edx, 0x12
    call    diff_stat                  ; failed through balls
    mulss   xmm0, dword ptr [C_THROUGH_MISS]
    subss   xmm2, xmm0

    mov     eax, 0x14
    call    read_stat                  ; completed long passes
    mulss   xmm0, dword ptr [C_LONG]
    addss   xmm2, xmm0

    mov     eax, 0x13
    mov     edx, 0x14
    call    diff_stat                  ; failed long passes
    mulss   xmm0, dword ptr [C_LONG_MISS]
    subss   xmm2, xmm0

    ; --- Dribbling ---
    mov     eax, 0x36
    call    read_stat                  ; successful dribbles
    mulss   xmm0, dword ptr [C_DRIBBLE]
    addss   xmm2, xmm0

    mov     eax, 0x35
    mov     edx, 0x36
    call    diff_stat                  ; failed dribbles
    mulss   xmm0, dword ptr [C_DRIBBLE_FAIL]
    subss   xmm2, xmm0

    ; --- Defending & Duels ---
    mov     eax, 0x26
    call    read_stat                  ; tackles won
    mulss   xmm0, dword ptr [C_TACKLE]
    addss   xmm2, xmm0

    mov     eax, 0x25
    mov     edx, 0x26
    call    diff_stat                  ; failed tackles
    mulss   xmm0, dword ptr [C_TACKLE_FAIL]
    subss   xmm2, xmm0

    mov     eax, 0x3e
    call    read_stat                  ; passes cut (interceptions)
    mulss   xmm0, dword ptr [C_INTERCEPT]
    addss   xmm2, xmm0

    mov     eax, 0x2a
    call    read_stat                  ; clearances
    mulss   xmm0, dword ptr [C_CLEAR]
    addss   xmm2, xmm0

    ; --- Discipline ---
    mov     eax, 0x2b
    call    read_stat                  ; fouls committed
    mulss   xmm0, dword ptr [C_FOUL]
    subss   xmm2, xmm0

    mov     eax, 0x2d
    call    read_stat                  ; yellow cards
    mulss   xmm0, dword ptr [C_YELLOW]
    subss   xmm2, xmm0

    mov     eax, 0x2e
    call    read_stat                  ; red cards
    mulss   xmm0, dword ptr [C_RED]
    subss   xmm2, xmm0

    ; --- Goalkeeping (only GKs accumulate 0x6e/0x6f/0x70) ---
    mov     eax, 0x6f
    call    read_stat                  ; saves
    mulss   xmm0, dword ptr [C_SAVE]
    addss   xmm2, xmm0

    mov     eax, 0x70
    call    read_stat                  ; saves from inside penalty box
    mulss   xmm0, dword ptr [C_SAVE_BOX]
    addss   xmm2, xmm0

    mov     eax, 0x6e
    mov     edx, 0x6f
    call    diff_stat                  ; GK goals conceded = max(0, inframe - saves)
    mulss   xmm0, dword ptr [C_CONCEDED]
    subss   xmm2, xmm0

    ; --- Team result, clean sheet & defender conceded (minutes >= 45) ---
    cmp     dword ptr [C_MIN], 45
    jl      apply
    mov     eax, dword ptr [C_MYG]
    mov     ecx, dword ptr [C_OPPG]
    cmp     eax, ecx
    jg      is_win
    jl      is_loss
    jmp     check_cs
is_win:
    addss   xmm2, dword ptr [C_WIN]
    jmp     check_cs
is_loss:
    subss   xmm2, dword ptr [C_LOSS]
check_cs:
    mov     ecx, dword ptr [C_PL]
    call    0x02f7dbaf                 ; played position: 0=GK, 1..3=DF, 4..12=MF/FW, 13=?
    mov     ecx, dword ptr [C_OPPG]
    test    ecx, ecx
    jne     check_df_conc
    test    eax, eax
    jne     cs_not_gk
    addss   xmm2, dword ptr [C_GK_CS]
    jmp     apply
cs_not_gk:
    cmp     eax, 3
    ja      apply
    addss   xmm2, dword ptr [C_DF_CS]
    jmp     apply
check_df_conc:
    cmp     ecx, 2
    jl      apply
    cmp     eax, 1
    jb      apply
    cmp     eax, 3
    ja      apply
    dec     ecx
    cvtsi2ss xmm0, ecx
    mulss   xmm0, dword ptr [C_DF_CONCEDED]
    subss   xmm2, xmm0

apply:
    mov     eax, dword ptr [C_PL]
    movss   xmm0, dword ptr [eax + 0x1034]
    addss   xmm0, xmm2
    movss   xmm1, dword ptr [C_SOFT_K]
    comiss  xmm1, xmm4
    jbe     clamp
    movss   xmm3, dword ptr [C_SOFT_START]
    comiss  xmm0, xmm3
    jbe     clamp
    movss   xmm5, dword ptr [C_RMAX]
    subss   xmm5, xmm3                 ; headroom = RATING_MAX - SOFT_CAP_START
    comiss  xmm5, xmm4
    jbe     clamp
    subss   xmm0, xmm3                 ; excess = raw - SOFT_CAP_START
    addss   xmm1, xmm0                 ; excess + SOFT_CAP_K
    mulss   xmm5, xmm0                 ; headroom * excess
    divss   xmm5, xmm1                 ; compressed excess
    addss   xmm5, xmm3
    movaps  xmm0, xmm5
clamp:
    maxss   xmm0, dword ptr [C_RMIN]
    minss   xmm0, dword ptr [C_RMAX]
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

read_stat:
    push    5
    push    eax
    mov     ecx, dword ptr [C_PL]
    call    0x02f7daa0
    cvtsi2ss xmm0, eax
    ret

diff_stat:
    push    edx
    call    read_stat
    movaps  xmm3, xmm0
    pop     eax
    call    read_stat
    subss   xmm3, xmm0
    maxss   xmm3, xmm4
    movaps  xmm0, xmm3
    ret
"""

# Filled in by `ratings_cave.py build`; MatchRatings.lua ships the same bytes
# and test_ratings.py verifies all three match byte for byte.
CODE_HEX = (
    "8f05e0e9cb06890de4e9cb06e8f05f3afc609ca1e4e9cb068b8040a2000085c0"
    "0f842704000005fc170300a3e8e9cb060f57e431db89d869c0308e02000305e8"
    "e9cb06a3ece9cb066a0589c1e86add2bfca3f4e9cb0689d883f00169c0308e02"
    "000305e8e9cb066a0589c1e84bdd2bfca3f8e9cb0631f689f069c0b012000003"
    "05ece9cb0605043800000fb688ec0f000081f9ff0000000f849c0300000fb690"
    "ed0f000029ca83fa050f8c8a0300008915fce9cb06a3f0e9cb060f57d2b80000"
    "0000ba03000000e89c030000f30f590500eacb06f30f58d0b803000000e87303"
    "0000f30f590504eacb06f30f58d0b804000000e85d030000f30f590508eacb06"
    "f30f58d0b809000000ba00000000e855030000f30f59050ceacb06f30f58d0b8"
    "05000000ba09000000e83a030000f30f590510eacb06f30f5cd0b80c000000ba"
    "03000000e81f030000f30f590514eacb06f30f5cd0b801000000e8f6020000f3"
    "0f590518eacb06f30f5cd0b82c000000e8e0020000f30f59051ceacb06f30f5c"
    "d0b80d000000e8ca0200000f28d80f2f1d8ceacb06723eb80e000000e8b40200"
    "00f30f5ec3f30f5fc4f30f5d0590eacb06f30f5c0520eacb06f30f590524eacb"
    "06f30f5f0594eacb06f30f5d0598eacb06f30f58d0b812000000e876020000f3"
    "0f590528eacb06f30f58d0b811000000ba12000000e86e020000f30f59052cea"
    "cb06f30f5cd0b814000000e845020000f30f590530eacb06f30f58d0b8130000"
    "00ba14000000e83d020000f30f590534eacb06f30f5cd0b836000000e8140200"
    "00f30f590538eacb06f30f58d0b835000000ba36000000e80c020000f30f5905"
    "3ceacb06f30f5cd0b826000000e8e3010000f30f590540eacb06f30f58d0b825"
    "000000ba26000000e8db010000f30f590544eacb06f30f5cd0b83e000000e8b2"
    "010000f30f590548eacb06f30f58d0b82a000000e89c010000f30f59054ceacb"
    "06f30f58d0b82b000000e886010000f30f590550eacb06f30f5cd0b82d000000"
    "e870010000f30f590554eacb06f30f5cd0b82e000000e85a010000f30f590558"
    "eacb06f30f5cd0b86f000000e844010000f30f59055ceacb06f30f58d0b87000"
    "0000e82e010000f30f590560eacb06f30f58d0b86e000000ba6f000000e82601"
    "0000f30f590564eacb06f30f5cd0833dfce9cb062d7c77a1f4e9cb068b0df8e9"
    "cb0639c87f047c0ceb12f30f581574eacb06eb08f30f5c1578eacb068b0df0e9"
    "cb06e888ed2bfc8b0df8e9cb0685c9751d85c0750af30f581568eacb06eb2f83"
    "f803772af30f58156ceacb06eb2083f9027c1b83f801721683f803771149f30f"
    "2ac1f30f590570eacb06f30f5cd0a1f0e9cb06f30f108034100000f30f58c2f3"
    "0f100d80eacb060f2fcc7635f30f101d7ceacb060f2fc37628f30f102d88eacb"
    "06f30f5ceb0f2fec7617f30f5cc3f30f58c8f30f59e8f30f5ee9f30f58eb0f28"
    "c5f30f5f0584eacb06f30f5d0588eacb06f30f1180341000004683fe200f8c34"
    "fcffff4383fb020f8ce8fbffff9d61ff25e0e9cb066a05508b0df0e9cb06e89d"
    "eb2bfcf30f2ac0c352e8e7ffffff0f28d858e8defffffff30f5cd8f30f5fdc0f"
    "28c3c3"
)


def _labels():
    m = {
        "C_RET": CAVE + OFF_RET,
        "C_THIS": CAVE + OFF_THIS,
        "C_MS": CAVE + OFF_MS,
        "C_TB": CAVE + OFF_TB,
        "C_PL": CAVE + OFF_PL,
        "C_MYG": CAVE + OFF_MYG,
        "C_OPPG": CAVE + OFF_OPPG,
        "C_MIN": CAVE + OFF_MIN,
        "C_PASS_MIN": CAVE + OFF_PASS_MIN,
        "C_ONE": CAVE + OFF_ONE,
        "C_PASS_LO": CAVE + OFF_PASS_LO,
        "C_PASS_HI": CAVE + OFF_PASS_HI,
    }
    for i, name in enumerate(SETTINGS):
        key = {
            "GOAL_BONUS": "C_GOAL",
            "PK_GOAL_BONUS": "C_PK_GOAL",
            "ASSIST_BONUS": "C_ASSIST",
            "SHOT_BONUS": "C_SHOT",
            "SHOT_MISS_PENALTY": "C_SHOT_MISS",
            "PK_MISS_PENALTY": "C_PK_MISS",
            "OWN_GOAL_PENALTY": "C_OWN_GOAL",
            "OFFSIDE_PENALTY": "C_OFFSIDE",
            "PASS_ACC_BASELINE": "C_PASS_BASE",
            "PASS_ACC_WEIGHT": "C_PASS_W",
            "THROUGH_BONUS": "C_THROUGH",
            "THROUGH_MISS_PENALTY": "C_THROUGH_MISS",
            "LONG_PASS_BONUS": "C_LONG",
            "LONG_PASS_MISS_PENALTY": "C_LONG_MISS",
            "DRIBBLE_BONUS": "C_DRIBBLE",
            "DRIBBLE_FAIL_PENALTY": "C_DRIBBLE_FAIL",
            "TACKLE_BONUS": "C_TACKLE",
            "TACKLE_FAIL_PENALTY": "C_TACKLE_FAIL",
            "INTERCEPT_BONUS": "C_INTERCEPT",
            "CLEAR_BONUS": "C_CLEAR",
            "FOUL_PENALTY": "C_FOUL",
            "YELLOW_PENALTY": "C_YELLOW",
            "RED_PENALTY": "C_RED",
            "SAVE_BONUS": "C_SAVE",
            "SAVE_BOX_BONUS": "C_SAVE_BOX",
            "CONCEDED_PENALTY": "C_CONCEDED",
            "GK_CLEAN_SHEET_BONUS": "C_GK_CS",
            "DF_CLEAN_SHEET_BONUS": "C_DF_CS",
            "DF_CONCEDED_PENALTY": "C_DF_CONCEDED",
            "WIN_BONUS": "C_WIN",
            "LOSS_PENALTY": "C_LOSS",
            "SOFT_CAP_START": "C_SOFT_START",
            "SOFT_CAP_K": "C_SOFT_K",
            "RATING_MIN": "C_RMIN",
            "RATING_MAX": "C_RMAX",
        }[name]
        m[key] = CAVE + OFF_CFG + 4 * i
    return m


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
    code, _ = ks.asm(src, addr=CAVE + CODE_OFF)
    if code is None:
        raise SystemExit("keystone could not assemble the cave")
    return bytes(code)


def config_image(cfg=None):
    """The 0xc0-byte data block: 8 runtime dwords, 35 config floats, 4 guard constants."""
    cfg = DEFAULTS if cfg is None else tuple(cfg)
    if len(cfg) != len(SETTINGS):
        raise SystemExit("config needs %d values" % len(SETTINGS))
    block = bytearray(DATA_SIZE)
    struct.pack_into("<%df" % len(cfg), block, OFF_CFG, *cfg)
    struct.pack_into("<4f", block, OFF_PASS_MIN, PASS_MIN, 1.0, PASS_LO, PASS_HI)
    return bytes(block)


def build_image(cfg=None):
    return config_image(cfg) + bytes.fromhex(CODE_HEX)


def patched_site(site, site_bytes):
    """The 8 bytes the module writes at a site: the same push/mov, call -> cave."""
    rel = (CAVE + CODE_OFF) - (site + 8)
    return site_bytes[:3] + b"\xe8" + struct.pack("<i", rel)


def reference_rating(rating, goals=0, pk_goals=0, assists=0,
                     shots=0, sot=0, pk_shots=0,
                     own_goals=0, offsides=0,
                     passes=0, passes_ok=0,
                     through_att=0, through_ok=0,
                     long_att=0, long_ok=0,
                     dribbles_att=0, dribbles_ok=0,
                     tackles_att=0, tackles_ok=0,
                     intercept=0, clear=0,
                     foul=0, yellows=0, reds=0,
                     inframe=0, save=0, save_box=0,
                     minutes=90, pos=13, my_goals=0, opp_goals=0,
                     cfg=None):
    """The exact arithmetic of the cave, in Python."""
    if minutes < MIN_RATED_MINUTES:
        return rating
    w = dict(zip(SETTINGS, DEFAULTS if cfg is None else cfg))
    non_pk_goals = max(0, goals - pk_goals)
    sot_no_goal = max(0, sot - goals)
    shots_miss = max(0, shots - sot)
    pk_miss = max(0, pk_shots - pk_goals)
    through_miss = max(0, through_att - through_ok)
    long_miss = max(0, long_att - long_ok)
    dribble_fail = max(0, dribbles_att - dribbles_ok)
    tackle_fail = max(0, tackles_att - tackles_ok)
    conceded = max(0, inframe - save)

    delta = (non_pk_goals * w["GOAL_BONUS"]
             + pk_goals * w["PK_GOAL_BONUS"]
             + assists * w["ASSIST_BONUS"]
             + sot_no_goal * w["SHOT_BONUS"]
             - shots_miss * w["SHOT_MISS_PENALTY"]
             - pk_miss * w["PK_MISS_PENALTY"]
             - own_goals * w["OWN_GOAL_PENALTY"]
             - offsides * w["OFFSIDE_PENALTY"]
             + through_ok * w["THROUGH_BONUS"]
             - through_miss * w["THROUGH_MISS_PENALTY"]
             + long_ok * w["LONG_PASS_BONUS"]
             - long_miss * w["LONG_PASS_MISS_PENALTY"]
             + dribbles_ok * w["DRIBBLE_BONUS"]
             - dribble_fail * w["DRIBBLE_FAIL_PENALTY"]
             + tackles_ok * w["TACKLE_BONUS"]
             - tackle_fail * w["TACKLE_FAIL_PENALTY"]
             + intercept * w["INTERCEPT_BONUS"]
             + clear * w["CLEAR_BONUS"]
             - foul * w["FOUL_PENALTY"]
             - yellows * w["YELLOW_PENALTY"]
             - reds * w["RED_PENALTY"]
             + save * w["SAVE_BONUS"]
             + save_box * w["SAVE_BOX_BONUS"]
             - conceded * w["CONCEDED_PENALTY"])

    if passes >= PASS_MIN:
        acc = max(0.0, min(1.0, passes_ok / passes))
        pdelta = (acc - w["PASS_ACC_BASELINE"]) * w["PASS_ACC_WEIGHT"]
        delta += max(PASS_LO, min(PASS_HI, pdelta))

    if minutes >= RESULT_MIN_MINUTES:
        if my_goals > opp_goals:
            delta += w["WIN_BONUS"]
        elif my_goals < opp_goals:
            delta -= w["LOSS_PENALTY"]
        if opp_goals == 0:
            if pos == 0:
                delta += w["GK_CLEAN_SHEET_BONUS"]
            elif 1 <= pos <= 3:
                delta += w["DF_CLEAN_SHEET_BONUS"]
        elif 1 <= pos <= 3 and opp_goals >= 2:
            delta -= (opp_goals - 1) * w["DF_CONCEDED_PENALTY"]

    raw = rating + delta
    if w["SOFT_CAP_K"] > 0 and raw > w["SOFT_CAP_START"] and w["RATING_MAX"] > w["SOFT_CAP_START"]:
        excess = raw - w["SOFT_CAP_START"]
        headroom = w["RATING_MAX"] - w["SOFT_CAP_START"]
        raw = w["SOFT_CAP_START"] + headroom * excess / (excess + w["SOFT_CAP_K"])
    return max(w["RATING_MIN"], min(w["RATING_MAX"], raw))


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
        print("MISMATCH (%d bytes)" % (len(got) // 2))
        print("got  %s" % got)
        print("want %s" % CODE_HEX)
        return 1
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
