"""MLRanking.lua v3 cave generator for PES 2017 (1.04 and 1.05 "v5").

Upgrades the event-31 ranking updater (hook @ 0x03675fb3, replacing
`call fcn_03673ef9`) into a full Elo + UEFA-style dynamic world ranking while
staying 100% stateless (no persistent counters, save/reload deterministic):

  1. True Elo upset / expectation factor (V3_ELO = 1<<0)
  2. Competition weight via fcn_03822ab9(mode, word[match+0x04]) (V3_COMP = 1<<1)
  3. Auto League Strength / UEFA coefficient (inside V3_COMP, league_str_pct)
  4. (Skipped by user request: ET/penalty differentiation.)
  5. Momentum / Streak bonus on stack (V3_STREAK = 1<<2)
  6. Dynamic K-Factor by rank tier (V3_KFACTOR = 1<<3)
  7. Calls fcn_03673ef9 (sort) then fcn_036720d7 (level bands) for live ecosystem sync.

Verified zero-ref layout across 1.04 & 1.05 (zero overlap across all 16 modules):
  CFG  (RW-): 0x0298bfa0..0x0298c000 (96 B, .code tail after MLYouth v2; data only)
  CODE (RWX): 0x03fc9440..0x03fc9780 (832 B max, .trace hole B, before SeasonAwards v2)
  H1   (RWX): 0x03fc7de4..0x03fc7e30 (76 B max, .trace hole A, get_shift__)
  H2   (R-X): 0x047d6ec4..0x047d6efe (58 B max, .link tail, raw__)
  H3   (RWX): 0x047d3f89..0x047d3fa0 (23 B max, .xcode tail, weight__)
  H4   (RWX): 0x03fc7fea..0x03fc8000 (22 B max, .trace tail, apply_away__)
  H5   (R-X): 0x047d6f4c..0x047d6f60 (20 B max, .link tail, count__)
  H6   (R-X): 0x047d6fed..0x047d7000 (19 B max, .link tail, mul_pct__)
  H7   (RWX): 0x047b0ff0..0x047b1000 (16 B max, .trace tail, clamp_sym__)
"""

import struct
import sys
from keystone import KS_ARCH_X86, KS_MODE_32, Ks
try:
    from keystone import KS_ASSEMBLER_SYNTAX_INTEL as _SYNTAX_INTEL
except ImportError:
    from keystone import KS_OPT_SYNTAX_INTEL as _SYNTAX_INTEL

CAVE      = 0x0298BFA0
CFG_SIZE  = 0x60
CODE_ADDR = 0x03FC9440
CODE_END  = 0x03FC9780
H1_ADDR   = 0x03FC7DE4
H1_END    = 0x03FC7E30
H2_ADDR   = 0x047D6EC4
H2_END    = 0x047D6EFE
H3_ADDR   = 0x047D3F89
H3_END    = 0x047D3FA0
H4_ADDR   = 0x03FC7FEA
H4_END    = 0x03FC8000
H5_ADDR   = 0x047D6F4C
H5_END    = 0x047D6F60
H6_ADDR   = 0x047D6FED
H6_END    = 0x047D7000
H7_ADDR   = 0x047B0FF0
H7_END    = 0x047B1000
CODE_OFF  = CFG_SIZE
CAVE_END  = CODE_END

SITE       = 0x03675FB3
SITE_BYTES = bytes.fromhex("e841dfffff")
CAVE_CALL_OFF = 0x5E

FCN_SORT   = 0x03673EF9
FCN_LEVELS = 0x036720D7
FCN_TODAY  = 0x038AE451
FCN_COMP   = 0x03822AB9

OFF_SCALE          = 0x00
OFF_FORM           = 0x04
OFF_TODAY          = 0x08
OFF_FULL_YEARS     = 0x0C
OFF_WIN_PTS        = 0x10
OFF_DRAW_PTS       = 0x14
OFF_LOSS_PTS       = 0x18
OFF_GD_MULT        = 0x1C
OFF_GD_CAP         = 0x20
OFF_AWAY_BONUS     = 0x24
OFF_KO_R16         = 0x28
OFF_KO_QF          = 0x2C
OFF_KO_SF          = 0x30
OFF_KO_FINAL       = 0x34
OFF_MAX_DELTA      = 0x38
OFF_V3_FLAGS       = 0x3C
OFF_ELO_PCT        = 0x40
OFF_COMP_CUP_PCT   = 0x44
OFF_COMP_GRP_PCT   = 0x48
OFF_LEAGUE_STR_PCT = 0x4C
OFF_STREAK_BONUS   = 0x50
OFF_K_TOP_PCT      = 0x54
OFF_K_LOW_PCT      = 0x58
OFF_RESERVED       = 0x5C

V3_ELO     = 1 << 0
V3_COMP    = 1 << 1
V3_STREAK  = 1 << 2
V3_KFACTOR = 1 << 3
ALL_V3     = V3_ELO | V3_COMP | V3_STREAK | V3_KFACTOR

DEFAULT_SCALE          = 50000
DEFAULT_FORM           = 1
DEFAULT_FULL_YEARS     = 2
DEFAULT_WIN_PTS        = 150
DEFAULT_DRAW_PTS       = 50
DEFAULT_LOSS_PTS       = -20
DEFAULT_GD_MULT        = 12
DEFAULT_GD_CAP         = 4
DEFAULT_AWAY_BONUS     = 15
DEFAULT_KO_R16         = 125
DEFAULT_KO_QF          = 140
DEFAULT_KO_SF          = 160
DEFAULT_KO_FINAL       = 200
DEFAULT_MAX_DELTA      = 120
DEFAULT_V3_FLAGS       = ALL_V3
DEFAULT_ELO_PCT        = 50
DEFAULT_COMP_CUP_PCT   = 120
DEFAULT_COMP_GRP_PCT   = 135
DEFAULT_LEAGUE_STR_PCT = 25
DEFAULT_STREAK_BONUS   = 20
DEFAULT_K_TOP_PCT      = 80
DEFAULT_K_LOW_PCT      = 125

MODE_OBJ        = 0x026503E0
OFF_MODE_DATA   = 0x30
OFF_COUNT       = 0xCCAD6C
OFF_ROWS        = 0xCC84CC
ROW             = 16
OFF_COMP_DUMMY  = 0x5FE840
OFF_COMP_KIND   = 0x5C
OFF_COMP_TEAMS  = 0x148
OFF_COMP_CNT    = 0x21C
MAX_COMP_SAMPLE = 32

OFF_MATCHES  = 0x6F154C
MATCH        = 0x24C
MATCHES      = 9000
FLAGS_PLAYED = 0x4000
MAX_ROWS     = 0x28A


def _trunc_div(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def _sar(v, sh):
    v &= 0xFFFFFFFF
    if v & 0x80000000:
        v -= 0x100000000
    return v >> sh


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _assemble(src, addr):
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    ks.syntax = _SYNTAX_INTEL
    enc, _ = ks.asm(src, addr)
    return bytes(enc)


# H1 (76 B RWX): get_shift__(esi=match) -> eax=shift (0..16), clobbers eax,ecx,edx
ASM_H1 = """
    push edi
    mov edi, 0x{CAVE:X}
    xor eax, eax
    cmp [edi + 0x{OFF_FORM:X}], eax
    je sr__
    movzx edx, word ptr [esi + 8]
    test edx, edx
    jz sr__
    movzx eax, word ptr [edi + 0x{OFF_TODAY:X}]
    test eax, eax
    jz sr__
    sub eax, edx
    mov dx, [esi + 0x0a]
    xchg dl, dh
    mov cx, [edi + 0x{OFF_TODAY_M:X}]
    xchg cl, ch
    cmp cx, dx
    sbb eax, 0
    mov edx, [edi + 0x{OFF_FULL_YEARS:X}]
    test edx, edx
    jz sc__
    sub eax, edx
    inc eax
sc__:
    test eax, eax
    jns sp__
    xor eax, eax
sp__:
    cmp eax, 0x10
    jle sr__
    push 0x10
    pop eax
sr__:
    pop edi
    ret
"""

# H2 (58 B R-X): raw__(eax=gf, ecx=ga) -> eax=raw pts; clobbers eax,ecx,edx
#   H2_CLAMP = H2_ADDR + len(raw__) -> clamp_sym__(eax, ecx>=0)
ASM_H2 = """
    push ebx
    mov ebx, 0x{CAVE:X}
    cmp eax, ecx
    jg rw__
    jl rl__
    mov edx, [ebx + 0x{OFF_DRAW_PTS:X}]
    jmp rg__
rw__:
    mov edx, [ebx + 0x{OFF_WIN_PTS:X}]
    jmp rg__
rl__:
    mov edx, [ebx + 0x{OFF_LOSS_PTS:X}]
rg__:
    sub eax, ecx
    mov ecx, [ebx + 0x{OFF_GD_CAP:X}]
    call clamp_sym__
    imul eax, [ebx + 0x{OFF_GD_MULT:X}]
    add eax, edx
    pop ebx
    ret
clamp_sym__:
    cmp eax, ecx
    cmovg eax, ecx
    neg ecx
    cmp eax, ecx
    cmovl eax, ecx
    ret
"""

# H3 (23 B RWX): weight__(eax=opp_place) -> ecx=clamp(600-eax, 100, 600)
ASM_H3 = """
    mov ecx, 0x258
    mov edx, ecx
    sub ecx, eax
    cmp ecx, 0x64
    jge w1__
    push 0x64
    pop ecx
w1__:
    cmp ecx, edx
    cmovg ecx, edx
    ret
"""

# H4 (22 B RWX): apply_away__(eax=pts) -> eax; clobbers ecx,edx
ASM_H4 = """
    test eax, eax
    jle aa_r__
    mov ecx, [0x{CAVE:X} + 0x{OFF_AWAY_BONUS:X}]
    jecxz aa_r__
    add ecx, 0x64
    jmp 0x{H6_ADDR:X}
aa_r__:
    ret
"""

# H5 (20 B R-X): count__(ebx=mode) -> eax=min(cnt, 650)
ASM_H5 = """
    mov eax, [ebx + 0x{OFF_COUNT:X}]
    cmp eax, 0x{MAX_ROWS:X}
    jbe c_ok__
    mov eax, 0x{MAX_ROWS:X}
c_ok__:
    ret
"""

# H6 (19 B R-X): mul_pct__(eax=val, ecx=pct) -> eax; clobbers ecx,edx
ASM_H6 = """
    cmp ecx, 0x64
    je mp_r__
    imul eax, ecx
    cdq
    push 0x64
    pop ecx
    idiv ecx
mp_r__:
    ret
"""

# H7 (16 B RWX): clamp_u15__(eax) -> eax=clamp(eax, 0, 0x7fff); clobbers ecx,edx
ASM_H7 = """
    cdq
    not edx
    and eax, edx
    mov ecx, 0x7fff
    cmp eax, ecx
    cmovg eax, ecx
    ret
"""

# H2_CLAMP = H2_ADDR + len(raw__) -> clamp_sym__(eax, ecx>=0)
H2_CLAMP = H2_ADDR + 43

ASM_CODE = """
    pushad
    mov eax, [0x{MODE_OBJ:X}]
    test eax, eax
    jz out__
    mov ebx, [eax + 0x{OFF_MODE_DATA:X}]
    test ebx, ebx
    jz out__
    call 0x{H5_ADDR:X}
    test eax, eax
    jz out__
    mov ebp, eax
    mov esi, 0x{CAVE:X}
    cmp dword ptr [esi + 0x{OFF_FORM:X}], 0
    je t_ok__
    lea eax, [esi + 0x{OFF_TODAY:X}]
    push eax
    call 0x{FCN_TODAY:X}
    pop eax
t_ok__:
    mov ecx, ebp
    shl ecx, 3
    sub esp, ecx
    mov edi, esp
    shr ecx, 2
    xor eax, eax
    rep stosd
    mov ebp, esp
    lea esi, [ebx + 0x{OFF_MATCHES:X}]
    lea edi, [esi + 0x{MATCH:X} * 0x{MATCHES:X}]
    jmp mloop__
out__:
    popad
    ret
mloop__:
    cmp esi, edi
    jae rows__
    test byte ptr [esi + 7], 0x40
    jz mnext__
    call 0x{H1_ADDR:X}
    push eax
    call comp_mult__
    push eax
    mov eax, [esi + 0x0c]
    call row__
    push eax
    mov eax, [esi + 0x10]
    call row__
    push eax
    movzx eax, byte ptr [esi + 0x14]
    movzx ecx, byte ptr [esi + 0x17]
    call 0x{H2_ADDR:X}
    call apply_ko__
    mov ecx, [esp + 8]
    call 0x{H6_ADDR:X}
    mov ecx, eax
    mov eax, [esp + 4]
    mov edx, [esp]
    call apply_side__
    movzx eax, byte ptr [esi + 0x17]
    movzx ecx, byte ptr [esi + 0x14]
    call 0x{H2_ADDR:X}
    call 0x{H4_ADDR:X}
    call apply_ko__
    mov ecx, [esp + 8]
    call 0x{H6_ADDR:X}
    mov ecx, eax
    mov eax, [esp]
    mov edx, [esp + 4]
    call apply_side__
    add esp, 0x10
mnext__:
    add esi, 0x{MATCH:X}
    jmp mloop__

rows__:
    mov esi, 0x{CAVE:X}
    cmp dword ptr [esi], 0
    je rdone__
    xor edx, edx
rloop__:
    call 0x{H5_ADDR:X}
    cmp edx, eax
    jae rdone__
    push edx
    imul edi, edx, 0x10
    lea edi, [ebx + edi + 0x{OFF_ROWS:X}]
    mov eax, [ebp + edx*8]
    cdq
    idiv dword ptr [esi]
    test byte ptr [esi + 0x{OFF_V3_FLAGS:X}], 0x{V3_KFACTOR:X}
    jz no_kf__
    mov ecx, [edi + 4]
    dec ecx
    cmp ecx, 0x1d
    ja kf_hi__
    mov ecx, [esi + 0x{OFF_K_TOP_PCT:X}]
    jmp kf_do__
kf_hi__:
    cmp ecx, 0x95
    jbe no_kf__
    mov ecx, [esi + 0x{OFF_K_LOW_PCT:X}]
kf_do__:
    call 0x{H6_ADDR:X}
no_kf__:
    mov ecx, [esi + 0x{OFF_MAX_DELTA:X}]
    jecxz no_dc__
    call 0x{H2_CLAMP:X}
no_dc__:
    movzx ecx, word ptr [edi + 0x0a]
    cmp word ptr [edi + 0x0c], 0
    jne cur_ok__
    movzx ecx, word ptr [edi + 0x08]
cur_ok__:
    add eax, ecx
    call 0x{H7_ADDR:X}
    mov [edi + 0x0a], ax
    pop edx
    inc edx
    jmp rloop__
rdone__:
    call 0x{H5_ADDR:X}
    lea esp, [esp + eax*8]
    popad
    call 0x{FCN_SORT:X}
    call 0x{FCN_LEVELS:X}
    ret

apply_side__:
    test eax, eax
    jns as_go__
    ret
as_go__:
    push esi
    push edi
    mov esi, eax
    xchg eax, edx
    push ecx
    call place__
    mov edi, eax
    mov edx, 0x{CAVE:X}
    test byte ptr [edx + 0x{OFF_V3_FLAGS:X}], 0x{V3_ELO:X}
    jz as_ne__
    push edx
    mov eax, esi
    call place__
    sub eax, edi
    pop edx
    mov ecx, [edx + 0x{OFF_ELO_PCT:X}]
    push edx
    mov edx, 0x12c
    call scale_mod__
    pop edx
    pop ecx
    test ecx, ecx
    jns as_ep__
    neg eax
as_ep__:
    xchg eax, ecx
    add ecx, 0x64
    push edx
    call 0x{H6_ADDR:X}
    pop edx
    jmp as_stk__
as_ne__:
    pop eax
as_stk__:
    test byte ptr [edx + 0x{OFF_V3_FLAGS:X}], 0x{V3_STREAK:X}
    jz as_w__
    mov ecx, [ebp + esi*8 + 4]
    test eax, eax
    jnz st_nz__
    xor ecx, ecx
    jmp st_sv__
st_nz__:
    push eax
    push edx
    push edi
    cdq
    lea edi, [edx + edx + 1]
    mov eax, ecx
    imul eax, edi
    jns st_k__
    xor ecx, ecx
st_k__:
    lea eax, [ecx + edi]
    push 0x0a
    pop ecx
    call 0x{H2_CLAMP:X}
    pop edi
    pop edx
    mov ecx, eax
    pop eax
    cmp ecx, 3
    jge st_b__
    cmp ecx, -3
    jg st_sv__
st_b__:
    push ecx
    mov ecx, [edx + 0x{OFF_STREAK_BONUS:X}]
    add ecx, 0x64
    call 0x{H6_ADDR:X}
    pop ecx
st_sv__:
    mov [ebp + esi*8 + 4], ecx
as_w__:
    xchg eax, edi
    call 0x{H3_ADDR:X}
    imul edi, ecx
    xchg eax, edi
    mov ecx, [esp + 0x18]
    sar eax, cl
    add [ebp + esi*8], eax
    pop edi
    pop esi
    ret

comp_mult__:
    mov edx, 0x{CAVE:X}
    test byte ptr [edx + 0x{OFF_V3_FLAGS:X}], 0x{V3_COMP:X}
    jz cm_100__
    movzx eax, word ptr [esi + 4]
    lea ecx, [eax - 1]
    cmp cx, 0xfffe
    jb cm_go__
cm_100__:
    push 0x64
    pop eax
    ret
cm_go__:
    push edi
    push esi
    mov edi, edx
    mov esi, eax
    push eax
    mov ecx, ebx
    call 0x{FCN_COMP:X}
    lea ecx, [ebx + 0x{OFF_COMP_DUMMY:X}]
    cmp eax, ecx
    je cm_d__
    cmp [eax], si
    je cm_ok0__
cm_d__:
    pop esi
    pop edi
    jmp cm_100__
cm_ok0__:
    mov esi, eax
    push 0x64
    pop eax
    mov ecx, [esi + 0x{OFF_COMP_KIND:X}]
    cmp ecx, 3
    cmove eax, [edi + 0x{OFF_COMP_CUP_PCT:X}]
    cmp ecx, 4
    cmove eax, [edi + 0x{OFF_COMP_GRP_PCT:X}]
    cmp dword ptr [edi + 0x{OFF_LEAGUE_STR_PCT:X}], 0
    je cm_out__
    mov ecx, [esi + 0x{OFF_COMP_CNT:X}]
    shr ecx, 0x10
    and ecx, 0x7f
    jz cm_out__
    cmp cl, 0x{MAX_COMP_SAMPLE:X}
    jbe cm_ok__
    mov cl, 0x{MAX_COMP_SAMPLE:X}
cm_ok__:
    push eax
    push ecx
    push ecx
    xor eax, eax
    add esi, 0x{OFF_COMP_TEAMS:X}
cm_lp__:
    dec dword ptr [esp]
    js cm_av__
    push eax
    lodsd
    call row__
    call place__
    pop ecx
    add eax, ecx
    jmp cm_lp__
cm_av__:
    pop ecx
    pop ecx
    xor edx, edx
    div ecx
    sub eax, 0xc8
    neg eax
    mov ecx, [edi + 0x{OFF_LEAGUE_STR_PCT:X}]
    mov edx, 0x96
    call scale_mod__
    lea ecx, [eax + 0x64]
    pop eax
    call 0x{H6_ADDR:X}
cm_out__:
    pop esi
    pop edi
    ret

scale_mod__:
    push ecx
    push edx
    imul eax, ecx
    cdq
    pop ecx
    idiv ecx
    pop ecx
    jmp 0x{H2_CLAMP:X}

apply_ko__:
    movzx ecx, word ptr [esi + 6]
    and ch, 0x0f
    sub ecx, 0x32
    cmp ecx, 3
    ja ak_r__
    mov ecx, [ecx*4 + 0x{CAVE:X} + 0x{OFF_KO_R16:X}]
    jmp 0x{H6_ADDR:X}
ak_r__:
    ret

place__:
    test eax, eax
    js pm__
    xchg eax, edx
    call 0x{H5_ADDR:X}
    cmp edx, eax
    jae pm__
    shl edx, 4
    mov eax, [ebx + edx + 0x{OFF_ROWS:X} + 4]
    ret
pm__:
    mov eax, 0x12c
    ret

row__:
    xor ecx, ecx
rl__:
    push eax
    call 0x{H5_ADDR:X}
    cmp ecx, eax
    jae rm__
    pop eax
    imul edx, ecx, 0x10
    cmp [ebx + edx + 0x{OFF_ROWS:X}], eax
    je rf__
    inc ecx
    jmp rl__
rm__:
    pop eax
    or eax, -1
    ret
rf__:
    mov eax, ecx
    ret
"""


def _fmt_vars():
    return dict(
        CAVE=CAVE, MODE_OBJ=MODE_OBJ, OFF_MODE_DATA=OFF_MODE_DATA,
        OFF_COUNT=OFF_COUNT, OFF_ROWS=OFF_ROWS, OFF_MATCHES=OFF_MATCHES,
        OFF_COMP_DUMMY=OFF_COMP_DUMMY, OFF_COMP_KIND=OFF_COMP_KIND,
        OFF_COMP_TEAMS=OFF_COMP_TEAMS, OFF_COMP_CNT=OFF_COMP_CNT,
        MAX_COMP_SAMPLE=MAX_COMP_SAMPLE,
        MATCH=MATCH, MATCHES=MATCHES, FLAGS_PLAYED=FLAGS_PLAYED,
        MAX_ROWS=MAX_ROWS, FCN_SORT=FCN_SORT, FCN_LEVELS=FCN_LEVELS,
        FCN_TODAY=FCN_TODAY, FCN_COMP=FCN_COMP,
        H1_ADDR=H1_ADDR, H2_ADDR=H2_ADDR, H2_CLAMP=H2_CLAMP, H3_ADDR=H3_ADDR,
        H4_ADDR=H4_ADDR, H5_ADDR=H5_ADDR, H6_ADDR=H6_ADDR, H7_ADDR=H7_ADDR,
        OFF_TODAY_M=OFF_TODAY + 2, OFF_TODAY_D=OFF_TODAY + 3,
        OFF_SCALE=OFF_SCALE, OFF_FORM=OFF_FORM, OFF_TODAY=OFF_TODAY,
        OFF_FULL_YEARS=OFF_FULL_YEARS, OFF_WIN_PTS=OFF_WIN_PTS,
        OFF_DRAW_PTS=OFF_DRAW_PTS, OFF_LOSS_PTS=OFF_LOSS_PTS,
        OFF_GD_MULT=OFF_GD_MULT, OFF_GD_CAP=OFF_GD_CAP,
        OFF_AWAY_BONUS=OFF_AWAY_BONUS, OFF_KO_R16=OFF_KO_R16,
        OFF_MAX_DELTA=OFF_MAX_DELTA, OFF_V3_FLAGS=OFF_V3_FLAGS,
        OFF_ELO_PCT=OFF_ELO_PCT, OFF_COMP_CUP_PCT=OFF_COMP_CUP_PCT,
        OFF_COMP_GRP_PCT=OFF_COMP_GRP_PCT, OFF_LEAGUE_STR_PCT=OFF_LEAGUE_STR_PCT,
        OFF_STREAK_BONUS=OFF_STREAK_BONUS, OFF_K_TOP_PCT=OFF_K_TOP_PCT,
        OFF_K_LOW_PCT=OFF_K_LOW_PCT,
        V3_ELO=V3_ELO, V3_COMP=V3_COMP, V3_STREAK=V3_STREAK, V3_KFACTOR=V3_KFACTOR,
    )


def assemble_parts():
    v = _fmt_vars()
    return (
        _assemble(ASM_CODE.format(**v), CODE_ADDR),
        _assemble(ASM_H1.format(**v), H1_ADDR),
        _assemble(ASM_H2.format(**v), H2_ADDR),
        _assemble(ASM_H3.format(**v), H3_ADDR),
        _assemble(ASM_H4.format(**v), H4_ADDR),
        _assemble(ASM_H5.format(**v), H5_ADDR),
        _assemble(ASM_H6.format(**v), H6_ADDR),
        _assemble(ASM_H7.format(**v), H7_ADDR),
    )


def assemble():
    return assemble_parts()[0]


def patched_site():
    return b"\xE8" + struct.pack("<i", CODE_ADDR - (SITE + 5))


def config_image(scale=DEFAULT_SCALE, form=DEFAULT_FORM,
                 full_years=DEFAULT_FULL_YEARS,
                 win_pts=DEFAULT_WIN_PTS, draw_pts=DEFAULT_DRAW_PTS,
                 loss_pts=DEFAULT_LOSS_PTS, gd_mult=DEFAULT_GD_MULT,
                 gd_cap=DEFAULT_GD_CAP, away_bonus=DEFAULT_AWAY_BONUS,
                 ko_r16=DEFAULT_KO_R16, ko_qf=DEFAULT_KO_QF,
                 ko_sf=DEFAULT_KO_SF, ko_final=DEFAULT_KO_FINAL,
                 max_delta=DEFAULT_MAX_DELTA,
                 v3_flags=DEFAULT_V3_FLAGS, elo_pct=DEFAULT_ELO_PCT,
                 comp_cup_pct=DEFAULT_COMP_CUP_PCT, comp_grp_pct=DEFAULT_COMP_GRP_PCT,
                 league_str_pct=DEFAULT_LEAGUE_STR_PCT, streak_bonus=DEFAULT_STREAK_BONUS,
                 k_top_pct=DEFAULT_K_TOP_PCT, k_low_pct=DEFAULT_K_LOW_PCT):
    out = struct.pack(
        "<IIIIiiiIIIIIIIIIIIIIIIII",
        scale, 1 if form else 0, 0, full_years,
        win_pts, draw_pts, loss_pts, gd_mult, gd_cap,
        away_bonus, ko_r16, ko_qf, ko_sf, ko_final,
        max_delta,
        v3_flags, elo_pct, comp_cup_pct, comp_grp_pct,
        league_str_pct, streak_bonus, k_top_pct, k_low_pct,
        0,
    )
    assert len(out) == CFG_SIZE
    return out


def update(rows, matches, scale=DEFAULT_SCALE, form=DEFAULT_FORM, today=None,
           full_years=DEFAULT_FULL_YEARS,
           win_pts=DEFAULT_WIN_PTS, draw_pts=DEFAULT_DRAW_PTS,
           loss_pts=DEFAULT_LOSS_PTS, gd_mult=DEFAULT_GD_MULT,
           gd_cap=DEFAULT_GD_CAP, away_bonus=DEFAULT_AWAY_BONUS,
           ko_r16=DEFAULT_KO_R16, ko_qf=DEFAULT_KO_QF,
           ko_sf=DEFAULT_KO_SF, ko_final=DEFAULT_KO_FINAL,
           max_delta=DEFAULT_MAX_DELTA,
           v3_flags=DEFAULT_V3_FLAGS, elo_pct=DEFAULT_ELO_PCT,
           comp_cup_pct=DEFAULT_COMP_CUP_PCT, comp_grp_pct=DEFAULT_COMP_GRP_PCT,
           league_str_pct=DEFAULT_LEAGUE_STR_PCT, streak_bonus=DEFAULT_STREAK_BONUS,
           k_top_pct=DEFAULT_K_TOP_PCT, k_low_pct=DEFAULT_K_LOW_PCT,
           comps=None):
    n = min(len(rows), MAX_ROWS)
    idx_by_id = {r["id"]: i for i, r in enumerate(rows[:n])}
    comps = comps or {}

    def place_of_row(idx):
        return rows[idx]["place"] if 0 <= idx < n else 300

    def mul_pct(val, pct):
        return val if pct == 100 else _trunc_div(val * pct, 100)

    def raw_pts(gf, ga):
        base = win_pts if gf > ga else (draw_pts if gf == ga else loss_pts)
        return base + _clamp(gf - ga, -gd_cap, gd_cap) * gd_mult

    def ko_apply(val, rnd):
        table = {0x32: ko_r16, 0x33: ko_qf, 0x34: ko_sf, 0x35: ko_final}
        r = rnd & 0xfff
        return mul_pct(val, table[r]) if r in table else val

    def comp_mult(comp_id):
        if not (v3_flags & V3_COMP) or comp_id in (0, 0xffff):
            return 100
        info = comps.get(comp_id)
        if info is None:
            return 100
        kind = info.get("kind", 1)
        pct = comp_cup_pct if kind == 3 else (comp_grp_pct if kind == 4 else 100)
        teams = info.get("teams", [])[:MAX_COMP_SAMPLE]
        if league_str_pct and teams:
            avg = sum(place_of_row(idx_by_id.get(cid, -1)) for cid in teams) // len(teams)
            d = _clamp(_trunc_div((200 - avg) * league_str_pct, 150), -league_str_pct, league_str_pct)
            pct = mul_pct(pct, 100 + d)
        return pct

    def shift_of(mdate):
        if not form or not today or not mdate or mdate[0] == 0 or today[0] == 0:
            return 0
        years = today[0] - mdate[0]
        if (today[1], today[2]) < (mdate[1], mdate[2]):
            years -= 1
        if full_years > 0:
            years -= (full_years - 1)
        return _clamp(years, 0, 16)

    acc = [0] * n
    streak = [0] * n

    def apply_side(me_idx, opp_idx, pts, sh):
        if me_idx < 0:
            return
        if v3_flags & V3_ELO:
            diff = place_of_row(me_idx) - place_of_row(opp_idx)
            emod = 100 + _clamp(_trunc_div(diff * elo_pct, 300), -elo_pct, elo_pct)
            pts = mul_pct(pts, emod if pts >= 0 else 200 - emod)
        if v3_flags & V3_STREAK:
            s = streak[me_idx]
            if pts > 0:
                s = min(s + 1 if s >= 0 else 1, 10)
                if s >= 3:
                    pts = mul_pct(pts, 100 + streak_bonus)
            elif pts < 0:
                s = max(s - 1 if s <= 0 else -1, -10)
                if s <= -3:
                    pts = mul_pct(pts, 100 + streak_bonus)
            else:
                s = 0
            streak[me_idx] = s
        w = _clamp(600 - place_of_row(opp_idx), 100, 600)
        acc[me_idx] += _sar(pts * w, sh)

    for m in matches:
        if not m.get("played"):
            continue
        sh = shift_of(m.get("date"))
        cm = comp_mult(m.get("comp_id", 0))
        hg, ag = m["hg"], m["ag"]
        rnd = m.get("round", 0)
        hp = mul_pct(ko_apply(raw_pts(hg, ag), rnd), cm)
        ap = raw_pts(ag, hg)
        if ap > 0 and away_bonus:
            ap = mul_pct(ap, 100 + away_bonus)
        ap = mul_pct(ko_apply(ap, rnd), cm)
        hi = idx_by_id.get(m["home"], -1)
        ai = idx_by_id.get(m["away"], -1)
        apply_side(hi, ai, hp, sh)
        apply_side(ai, hi, ap, sh)

    out = [dict(r) for r in rows]
    if scale == 0:
        return out
    for i in range(n):
        d = _trunc_div(acc[i], scale)
        if v3_flags & V3_KFACTOR:
            p = out[i]["place"]
            if 1 <= p <= 30:
                d = mul_pct(d, k_top_pct)
            elif p > 150:
                d = mul_pct(d, k_low_pct)
        if max_delta:
            d = _clamp(d, -max_delta, max_delta)
        cur = out[i]["points2"] if out[i].get("event_add", 0) != 0 else out[i]["base"]
        out[i]["points2"] = _clamp(cur + d, 0, 0x7fff)
    return out


CODE_HEX = (
    "60a1e003650285c074478b583085db7440e8f6da800085c0743789c5bea0bf98"
    "02837e0400740a8d460850e8e14f8eff5889e9c1e10329cc89e7c1e90231c0f3"
    "ab89e58db34c156f008dbee0bf5000eb0261c339fe0f8389000000f646074074"
    "78e83ee9ffff50e8b0010000508b460ce8a6020000508b4610e89d020000500f"
    "b646140fb64e17e8f8d98000e84f0200008b4c2408e813db800089c18b442404"
    "8b1424e8c30000000fb646170fb64e14e8cfd98000e8f0eaffffe8210200008b"
    "4c2408e8e5da800089c18b04248b542404e89500000083c41081c64c020000e9"
    "6fffffffbea0bf9802833e00746931d2e817da800039c2735e526bfa108dbc3b"
    "cc84cc008b44d50099f73ef6463c08741e8b4f044983f91d77058b4e54eb0b81"
    "f99500000076088b4e58e87eda80008b4e38e305e876d980000fb74f0a66837f"
    "0c0075040fb74f0801c8e8617a7e006689470a5a42eb99e8b0d980008d24c461"
    "e854a96affe82d8b6affc385c07901c3565789c69251e88101000089c7baa0bf"
    "9802f6423c01742e5289f0e86c01000029f85a8b4a4052ba2c010000e8300100"
    "005a5985c97902f7d89183c16452e8fad980005aeb0158f6423c0474488b4cf5"
    "0485c0750431c9eb38505257998d7c120189c80fafc7790231c98d04396a0a59"
    "e8cad880005f5a89c15883f9037d0583f9fd7f0d518b4a5083c164e8add98000"
    "59894cf50497e83ea980000faff9978b4c2418d3f80144f5005f5ec3baa0bf98"
    "02f6423c02740d0fb746048d48ff6683f9fe72046a6458c3575689d789c65089"
    "d9e8339485ff8d8b40e85f0039c8740566393074045e5febdb89c66a64588b4e"
    "5c83f9030f44474483f9040f444748837f4c0074598b8e1c020000c1e91083e1"
    "7f744b80f9207602b12050515131c081c648010000ff0c24781150ade87a0000"
    "00e8560000005901c8ebea595931d2f7f12dc8000000f7d88b4f4cba96000000"
    "e80c0000008d486458e8dfd880005e5fc351520fafc19959f7f959e9cfd78000"
    "0fb74e0680e50f83e93283f903770c8b0c8dc8bf9802e9b2d88000c385c07815"
    "92e806d8800039c2730bc1e2048b8413d084cc00c3b82c010000c331c950e8e9"
    "d7800039c17310586bd110398413cc84cc00740841ebe65883c8ffc389c8c3"
)
H1_HEX = (
    "57bfa0bf980231c0394704743c0fb7560885d274340fb7470885c0742c29d066"
    "8b560a86f2668b4f0a86e96639d183d8008b570c85d2740329d04085c0790231"
    "c083f8107e036a10585fc3"
)
H2_HEX = (
    "53bba0bf980239c87f077c0a8b5314eb088b5310eb038b531829c88b4b20e808"
    "0000000faf431c01d05bc339c80f4fc1f7d939c80f4cc1c3"
)
H3_HEX = (
    "b95802000089ca29c183f9647d036a645939d10f4fcac3"
)
H4_HEX = (
    "85c07e108b0dc4bf9802e30883c164e9efef8000c3"
)
H5_HEX = (
    "8b836cadcc003d8a0200007605b88a020000c3"
)
H6_HEX = (
    "83f96474090fafc1996a6459f7f9c3"
)
H7_HEX = (
    "99f7d221d0b9ff7f000039c80f4fc1c3"
)


def _fmt_hex(data, w=64):
    h = data.hex()
    return "\n".join(f'    "{h[i:i+w]}"' for i in range(0, len(h), w))


if __name__ == "__main__":
    parts = assemble_parts()
    labels = [
        ("CODE (RWX)", CODE_ADDR, CODE_END),
        ("H1   (RWX)", H1_ADDR, H1_END),
        ("H2   (R-X)", H2_ADDR, H2_END),
        ("H3   (RWX)", H3_ADDR, H3_END),
        ("H4   (RWX)", H4_ADDR, H4_END),
        ("H5   (R-X)", H5_ADDR, H5_END),
        ("H6   (R-X)", H6_ADDR, H6_END),
        ("H7   (RWX)", H7_ADDR, H7_END),
    ]
    print(f"CFG  (RW-): {CAVE:#010x}..{CAVE+CFG_SIZE:#010x} ({CFG_SIZE} B)")
    for (lbl, addr, end), b in zip(labels, parts):
        cap = end - addr
        print(f"{lbl}: {addr:#010x}..{addr+len(b):#010x} ({len(b):3d}/{cap:3d} B, spare={cap-len(b):+d})")
    print(f"PATCH @ {SITE:#010x}: {patched_site().hex()}  (replaces {SITE_BYTES.hex()})")
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        for name, b in zip(("CODE_HEX", "H1_HEX", "H2_HEX", "H3_HEX", "H4_HEX", "H5_HEX", "H6_HEX", "H7_HEX"), parts):
            print(f"{name} = (\n{_fmt_hex(b)}\n)")
