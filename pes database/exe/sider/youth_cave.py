"""Youth academy / reborn-player overhaul cave generator v2 for PES 2017 (MLYouth.lua).

Hooks all four direct call sites of fcn_038b55d8 (the sole reborn/regen routine
in Master League, verified by full .trace scan and zero indirect references):

    0x0388894f  e8 84 cc 02 00   fcn_03888865 case 10
    0x038889f6  e8 dd cb 02 00   fcn_03888865 case 12
    0x03888a9e  e8 35 cb 02 00   fcn_03888865 case 13
    0x0388b5f0  e8 e3 9f 02 00   fcn_0388aeed case 0xb

All 4 sites and fcn_038b55d8 itself are byte-identical in PES2017.exe 1.04
(sha256 44b0caaa...) and 1.05 "v5" (sha256 910993c9...).

New in v2 (same 0x40 cfg, same 0x0298bb40..0x0298c000 cave, zero extra space):
  * FLAG_POS (1<<5) — position-aware maturation via (rec+0x04 >> 28) & 0xf:
      GK (0):       -3 starting stats, +1 age (clamped <= 63) when FLAG_AGE on
      DF (1..3):    -2 starting stats
      MF/FW (4..):  unchanged
  * FLAG_ACADEMY (1<<6) — club-tier academy boost via [rec+0xa8] -> fcn_031b1c34
    (verified rec_id == club_id so unranked clubs never inherit #1):
      Top 30  (1..30):   +10% GEM chance, +2 starting stats
      Top 100 (31..100):  +5% GEM chance, +1 starting stat
      Unranked / 101+:    +0% GEM chance, +0 starting stats

Cave: 0x0298bb40..0x0298c000 (.code page-tail padding, 1128 B code budget).
"""
import struct
import sys

CAVE = 0x0298BB40             # .code page-tail padding (past vsz 0x0298bb3c)
CFG_SIZE = 0x40
ATTR_OFF = 0x40
ATTR_COUNT = 23
ATTR_PAD = 0x18               # 23 bytes + 1 zero pad = 24 bytes (0x40..0x57)
CODE_OFF = 0x58               # 8-byte aligned
CODE_MAX = 0x0298C000 - (CAVE + CODE_OFF)   # 1128 B

ATTR_SELS = (
    0x0e, 0x0f, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15,
    0x16, 0x17, 0x18, 0x19, 0x1a, 0x1b, 0x1c, 0x1d,
    0x1f, 0x20, 0x21, 0x22, 0x24, 0x23, 0x25,
)
assert len(ATTR_SELS) == ATTR_COUNT

FCN_REBORN    = 0x038b55d8
FCN_MODE_OBJ  = 0x0381c0e5
FCN_GET_ATTR  = 0x038278b0    # __thiscall(ecx=rec, sel, &out)  ret 8
FCN_SET_ATTR  = 0x038281b0    # __thiscall(ecx=rec, sel, val)   ret 8
FCN_RESET_GR  = 0x038b2cab    # __cdecl(rec, 1)
FCN_RANK_REC  = 0x031b1c34    # __thiscall(ecx=mode+0xcc84cc, &club_id) ret 4

SITES = (
    (0x0388894f, "56e884cc02008b86b400"),
    (0x038889f6, "56e8ddcb02008b8eb400"),
    (0x03888a9e, "56e835cb02008b96b400"),
    (0x0388b5f0, "56e8e39f02008a96be00"),
)
REBORN_ENTRY_HEX = "5589e56aff68910d4e0464a100000000"

OFF_MODE_DATA   = 0x30
OFF_MODE_DAY    = 0xc2cbb0
OFF_RANK_TABLE  = 0xcc84cc
OFF_GROWTH_SLOT = 0xd10140
MAX_SLOT_ID     = 0x61a9

FLAG_OVR     = 1 << 0
FLAG_AGE     = 1 << 1
FLAG_JITTER  = 1 << 2
FLAG_CURVE   = 1 << 3
FLAG_PEAK    = 1 << 4
FLAG_POS     = 1 << 5
FLAG_ACADEMY = 1 << 6
V1_FLAGS     = FLAG_OVR | FLAG_AGE | FLAG_JITTER | FLAG_CURVE | FLAG_PEAK
ALL_FLAGS    = V1_FLAGS | FLAG_POS | FLAG_ACADEMY

ARCH_GEM    = 0
ARCH_NORMAL = 1
ARCH_LATE   = 2
ARCH_BUST   = 3
ARCH_NAMES  = {0: "GEM", 1: "NORMAL", 2: "LATE", 3: "BUST"}

DEFAULT_CFG = dict(
    enable=1,
    flags=ALL_FLAGS,
    min_age=16,
    max_age=20,
    base_drop=-5,
    star_drop=-4,
    star_ovr=80,
    elite_drop=-3,
    elite_ovr=88,
    attr_jitter=3,
    gem_pct=15,
    late_pct=20,
    bust_pct=15,
    salt=0x594f5554,
    min_stat=40,
    max_stat=99,
)

CFG_FIELDS = (
    ("enable",      "I"),
    ("flags",       "I"),
    ("min_age",     "I"),
    ("max_age",     "I"),
    ("base_drop",   "i"),
    ("star_drop",   "i"),
    ("star_ovr",    "I"),
    ("elite_drop",  "i"),
    ("elite_ovr",   "I"),
    ("attr_jitter", "I"),
    ("gem_pct",     "I"),
    ("late_pct",    "I"),
    ("bust_pct",    "I"),
    ("salt",        "I"),
    ("min_stat",    "I"),
    ("max_stat",    "I"),
)


def pack_cfg(**overrides):
    c = dict(DEFAULT_CFG)
    c.update(overrides)
    out = struct.pack("<" + "".join(t for _, t in CFG_FIELDS), *(c[k] for k, _ in CFG_FIELDS))
    assert len(out) == CFG_SIZE
    return out


def pack_attr_table():
    out = bytes(ATTR_SELS) + b"\x00"
    assert len(out) == ATTR_PAD
    return out


def mix32(x):
    x &= 0xFFFFFFFF
    x = ((x ^ (x >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
    x = ((x ^ (x >> 15)) * 0x846CA68B) & 0xFFFFFFFF
    x = (x ^ (x >> 16)) & 0xFFFFFFFF
    return x


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def reborn_model(attrs, pos_gk_prof, age, slot_val, id_lo, id_hi, mode_day,
                 cfg=None, reg_pos=9, club_place=None):
    c = dict(DEFAULT_CFG)
    if cfg:
        c.update(cfg)

    new_attrs = dict(attrs)
    new_age = age
    new_slot = slot_val
    if not c["enable"] or id_lo >= MAX_SLOT_ID or slot_val is None:
        return new_attrs, new_age, new_slot, -1, {}

    flags = c["flags"]
    min_age = clamp(c["min_age"], 15, 21)
    max_age = clamp(c["max_age"], min_age, 23)
    min_stat = clamp(c["min_stat"], 1, 99)
    max_stat = clamp(c["max_stat"], min_stat, 99)
    jitter = clamp(c["attr_jitter"], 0, 8)

    gem_boost = 0
    acad_stat = 0
    if (flags & FLAG_ACADEMY) and club_place is not None:
        if 1 <= club_place <= 30:
            gem_boost, acad_stat = 10, 2
        elif 31 <= club_place <= 100:
            gem_boost, acad_stat = 5, 1

    gem_pct = clamp(c["gem_pct"] + gem_boost, 0, 100)
    late_pct = clamp(c["late_pct"], 0, 100 - gem_pct)
    bust_pct = clamp(c["bust_pct"], 0, 100 - gem_pct - late_pct)

    pos_stat = 0
    pos_age = 0
    if flags & FLAG_POS:
        if reg_pos == 0:
            pos_stat, pos_age = -3, 1
        elif 1 <= reg_pos <= 3:
            pos_stat = -2

    peak_ovr = (slot_val >> 17) & 0x7f
    raw_seed = ((id_lo | ((id_hi & 0xFFFF) << 16)) ^ mode_day ^ c["salt"]) & 0xFFFFFFFF
    seed = mix32(raw_seed)

    r_arch = mix32((seed + 0x9E3779B9) & 0xFFFFFFFF) % 100
    r_age  = mix32((seed + 0x3C6EF372) & 0xFFFFFFFF)
    r_rate = mix32((seed + 0xDAA66D2B) & 0xFFFFFFFF)

    if r_arch < gem_pct:
        arch, stat_bonus, peak_delta = ARCH_GEM, 5, 0
        rate, curve = 155 + (r_rate % 31), 2 + (r_rate & 1)
        a_lo, a_hi = min_age, min(max_age, min_age + 2)
    elif r_arch < gem_pct + late_pct:
        arch, stat_bonus, peak_delta = ARCH_LATE, -4, -2
        rate, curve = 120 + (r_rate % 31), 1 + (r_rate & 1)
        a_lo, a_hi = min(max_age, min_age + 2), max_age
    elif r_arch < gem_pct + late_pct + bust_pct:
        arch, stat_bonus, peak_delta = ARCH_BUST, -6, -10
        rate, curve = 55 + (r_rate % 26), -2 + (r_rate & 1)
        a_lo, a_hi = min_age, max_age
    else:
        arch, stat_bonus, peak_delta = ARCH_NORMAL, 0, -3
        rate, curve = 100 + (r_rate % 31), (r_rate & 1)
        a_lo, a_hi = min_age, max_age

    delta = 0
    if flags & FLAG_OVR:
        delta = c["base_drop"] + stat_bonus + acad_stat + pos_stat
        if peak_ovr >= c["star_ovr"]:
            delta += c["star_drop"]
        if peak_ovr >= c["elite_ovr"]:
            delta += c["elite_drop"]

    if (flags & FLAG_OVR) or ((flags & FLAG_JITTER) and jitter > 0):
        span = 2 * jitter + 1
        for i, sel in enumerate(ATTR_SELS):
            is_gk_stat = (sel == 0x10) or (0x1a <= sel <= 0x1d)
            if is_gk_stat and pos_gk_prof == 0:
                continue
            j = 0
            if (flags & FLAG_JITTER) and jitter > 0:
                rj = mix32((seed + 0x5A827999 + i * 0x9E3779B9) & 0xFFFFFFFF)
                j = (rj % span) - jitter
            new_attrs[sel] = clamp(attrs[sel] + delta + j, min_stat, max_stat)

    if flags & FLAG_AGE:
        span_age = a_hi - a_lo + 1
        new_age = clamp(a_lo + (r_age % span_age) + pos_age, 15, 63)

    new_peak = peak_ovr
    if flags & FLAG_PEAK:
        new_peak = clamp(peak_ovr + peak_delta, 45, 99)
        new_slot = (new_slot & ~0x00FE0000) | ((new_peak & 0x7f) << 17)
    if flags & FLAG_CURVE:
        rate_c = clamp(rate, 50, 200)
        new_slot = (new_slot & ~0x0F0001FF) | ((curve & 0x0f) << 24) | (rate_c & 0x1ff)

    return new_attrs, new_age, new_slot, arch, {
        "seed": seed, "delta": delta, "peak_ovr": peak_ovr, "new_peak": new_peak,
        "rate": rate, "curve": curve, "gem_boost": gem_boost, "acad_stat": acad_stat,
        "pos_stat": pos_stat, "pos_age": pos_age,
    }


# Frame [ebp + 0x00..0x37]:
#   0x00 out temp   0x04 seed      0x08 slot_ptr   0x0c delta/bonus
#   0x10 flags      0x14 jitter    0x18 min_stat   0x1c max_stat
#   0x20 new_age    0x24 pk_d/gkp  0x28 rate       0x2c curve
#   0x30 extra_stat (acad + pos)   0x34 gem_boost
# player_rec: pushad(32) + pushfd(4) + locals(0x38=56) + ret(4) = 0x60
ASM = f"""
entry:
    push    dword ptr [esp + 4]
    call    {FCN_REBORN:#x}
    add     esp, 4

    pushad
    pushfd
    sub     esp, 0x38
    mov     ebp, esp
    mov     esi, [ebp + 0x60]
    test    esi, esi
    je      done

    mov     eax, {CAVE:#x}
    cmp     dword ptr [eax], 0
    je      done

    movzx   ebx, word ptr [esi + 0x2c]
    cmp     ebx, {MAX_SLOT_ID:#x}
    jae     done

    call    {FCN_MODE_OBJ:#x}
    test    eax, eax
    je      done
    mov     edi, [eax + {OFF_MODE_DATA:#x}]
    test    edi, edi
    je      done

    lea     eax, [edi + ebx*4 + {OFF_GROWTH_SLOT:#x}]
    mov     [ebp + 0x08], eax

    xor     eax, eax
    mov     [ebp + 0x30], eax
    mov     [ebp + 0x34], eax

    ; Flags
    mov     eax, dword ptr [{CAVE + 0x04:#x}]
    mov     [ebp + 0x10], eax

    ; FLAG_ACADEMY: top 30 (+10% gem, +2 stat), top 100 (+5% gem, +1 stat)
    test    al, {FLAG_ACADEMY}
    jz      no_acad
    mov     eax, [esi + 0xa8]
    cmp     eax, 0xffffffff
    je      no_acad
    push    eax
    mov     eax, esp
    push    eax
    lea     ecx, [edi + {OFF_RANK_TABLE:#x}]
    call    {FCN_RANK_REC:#x}
    pop     edx
    cmp     dword ptr [eax], edx
    jne     no_acad
    mov     eax, [eax + 4]
    test    eax, eax
    jle     no_acad
    cmp     eax, 30
    ja      chk_top100
    mov     dword ptr [ebp + 0x34], 10
    mov     dword ptr [ebp + 0x30], 2
    jmp     no_acad
chk_top100:
    cmp     eax, 100
    ja      no_acad
    mov     dword ptr [ebp + 0x34], 5
    mov     dword ptr [ebp + 0x30], 1
no_acad:

    ; min_stat [1,99], max_stat [min_stat,99], jitter [0,8]
    mov     eax, dword ptr [{CAVE + 0x38:#x}]
    push    1
    pop     ecx
    push    99
    pop     edx
    call    clamp_i
    mov     [ebp + 0x18], eax
    mov     ecx, eax
    mov     eax, dword ptr [{CAVE + 0x3c:#x}]
    call    clamp_i
    mov     [ebp + 0x1c], eax

    mov     eax, dword ptr [{CAVE + 0x24:#x}]
    xor     ecx, ecx
    push    8
    pop     edx
    call    clamp_i
    mov     [ebp + 0x14], eax

    ; seed = mix32((id_lo | (id_hi << 16)) ^ mode_day ^ salt)
    movzx   eax, word ptr [esi + 0x30]
    shl     eax, 16
    or      eax, ebx
    xor     eax, [edi + {OFF_MODE_DAY:#x}]
    xor     eax, dword ptr [{CAVE + 0x34:#x}]
    call    mix32
    mov     [ebp + 0x04], eax

    ; r_arch = mix32(seed + 0x9E3779B9) % 100
    add     eax, 0x9e3779b9
    call    mix32
    xor     edx, edx
    push    100
    pop     ecx
    div     ecx
    mov     ebx, edx

    ; min_age [15,21], max_age [min_age,23]
    mov     eax, dword ptr [{CAVE + 0x08:#x}]
    push    15
    pop     ecx
    push    21
    pop     edx
    call    clamp_i
    mov     edi, eax
    mov     ecx, edi
    mov     eax, dword ptr [{CAVE + 0x0c:#x}]
    push    23
    pop     edx
    call    clamp_i
    push    edi
    push    eax

    ; gem_pct = clamp(cfg.gem_pct + gem_boost, 0, 100)
    mov     eax, dword ptr [{CAVE + 0x28:#x}]
    add     eax, [ebp + 0x34]
    xor     ecx, ecx
    push    100
    pop     edx
    call    clamp_i
    mov     edi, eax                ; edi = cum_pct = gem_pct
    cmp     ebx, edi
    jb      is_gem

    push    100
    pop     edx
    sub     edx, edi
    mov     eax, dword ptr [{CAVE + 0x2c:#x}]
    call    clamp_i
    add     edi, eax
    cmp     ebx, edi
    jb      is_late

    push    100
    pop     edx
    sub     edx, edi
    mov     eax, dword ptr [{CAVE + 0x30:#x}]
    call    clamp_i
    add     edi, eax
    cmp     ebx, edi
    jb      is_bust

    ; NORMAL
    pop     ecx
    pop     edi
    xor     eax, eax
    push    -3
    pop     edx
    push    1
    pop     ebx
    jmp     arch_set

is_gem:
    pop     ecx
    pop     edi
    lea     eax, [edi + 2]
    cmp     eax, ecx
    cmovl   ecx, eax
    push    5
    pop     eax
    xor     edx, edx
    xor     ebx, ebx
    jmp     arch_set

is_late:
    pop     ecx
    pop     edi
    lea     eax, [edi + 2]
    cmp     eax, ecx
    cmovl   edi, eax
    push    -4
    pop     eax
    push    -2
    pop     edx
    push    2
    pop     ebx
    jmp     arch_set

is_bust:
    pop     ecx
    pop     edi
    push    -6
    pop     eax
    push    -10
    pop     edx
    push    3
    pop     ebx

arch_set:
    mov     [ebp + 0x0c], eax
    mov     [ebp + 0x24], edx

    ; r_age = mix32(seed + 0x3C6EF372)
    push    ecx
    push    edi
    mov     eax, [ebp + 0x04]
    add     eax, 0x3c6ef372
    call    mix32
    pop     edi
    pop     ecx
    sub     ecx, edi
    inc     ecx
    xor     edx, edx
    div     ecx
    lea     eax, [edx + edi]

    ; FLAG_POS: GK (0) -> extra_stat -= 3, age += 1; DF (1..3) -> extra_stat -= 2
    test    byte ptr [ebp + 0x10], {FLAG_POS}
    jz      no_pos
    mov     edx, [esi + 0x04]
    shr     edx, 28
    test    edx, edx
    jne     chk_df
    sub     dword ptr [ebp + 0x30], 3
    inc     eax
    jmp     no_pos
chk_df:
    cmp     edx, 3
    ja      no_pos
    sub     dword ptr [ebp + 0x30], 2
no_pos:
    push    15
    pop     ecx
    push    63
    pop     edx
    call    clamp_i
    mov     [ebp + 0x20], eax

    ; r_rate = mix32(seed + 0xDAA66D2B)
    mov     eax, [ebp + 0x04]
    add     eax, 0xdaa66d2b
    call    mix32
    mov     edi, eax
    and     edi, 1

    ; Compact rate/curve dispatch by arch (ebx: 0=GEM,1=NORM,2=LATE,3=BUST)
    push    31
    pop     ecx
    test    ebx, ebx
    je      rt_gem
    cmp     ebx, 2
    je      rt_late
    cmp     ebx, 3
    je      rt_bust
    push    100
    pop     ebx
    jmp     rt_do
rt_gem:
    push    155
    pop     ebx
    add     edi, 2
    jmp     rt_do
rt_late:
    push    120
    pop     ebx
    inc     edi
    jmp     rt_do
rt_bust:
    push    26
    pop     ecx
    push    55
    pop     ebx
    sub     edi, 2
rt_do:
    xor     edx, edx
    div     ecx
    add     edx, ebx
    mov     [ebp + 0x28], edx
    mov     [ebp + 0x2c], edi

    ; peak_ovr & delta
    mov     eax, [ebp + 0x08]
    mov     ebx, [eax]
    mov     edx, ebx
    shr     edx, 17
    and     edx, 0x7f

    xor     eax, eax
    test    byte ptr [ebp + 0x10], {FLAG_OVR}
    jz      store_delta
    mov     eax, [ebp + 0x0c]
    add     eax, [ebp + 0x30]
    add     eax, dword ptr [{CAVE + 0x10:#x}]
    cmp     edx, dword ptr [{CAVE + 0x18:#x}]
    jb      no_star
    add     eax, dword ptr [{CAVE + 0x14:#x}]
no_star:
    cmp     edx, dword ptr [{CAVE + 0x20:#x}]
    jb      store_delta
    add     eax, dword ptr [{CAVE + 0x1c:#x}]
store_delta:
    mov     [ebp + 0x0c], eax

    ; FLAG_PEAK
    test    byte ptr [ebp + 0x10], {FLAG_PEAK}
    jz      no_peak_upd
    lea     eax, [edx]
    add     eax, [ebp + 0x24]
    push    45
    pop     ecx
    push    99
    pop     edx
    call    clamp_i
    and     ebx, 0xff01ffff
    shl     eax, 17
    or      ebx, eax
no_peak_upd:

    ; FLAG_CURVE
    test    byte ptr [ebp + 0x10], {FLAG_CURVE}
    jz      no_curve_upd
    mov     eax, [ebp + 0x28]
    push    50
    pop     ecx
    push    200
    pop     edx
    call    clamp_i
    mov     ecx, [ebp + 0x2c]
    and     ecx, 0x0f
    shl     ecx, 24
    and     ebx, 0xf0fffe00
    or      ebx, ecx
    or      ebx, eax
no_curve_upd:
    mov     eax, [ebp + 0x08]
    mov     [eax], ebx

    ; Apply attributes
    test    byte ptr [ebp + 0x10], {FLAG_OVR}
    jnz     do_attrs
    test    byte ptr [ebp + 0x10], {FLAG_JITTER}
    jz      do_age
    cmp     dword ptr [ebp + 0x14], 0
    je      do_age

do_attrs:
    mov     dword ptr [ebp + 0x00], 0
    lea     eax, [ebp + 0x00]
    push    eax
    push    0x0d
    mov     ecx, esi
    call    {FCN_GET_ATTR:#x}
    mov     eax, [ebp + 0x00]
    mov     [ebp + 0x24], eax

    xor     ebx, ebx
attr_loop:
    cmp     ebx, {ATTR_COUNT}
    jae     do_age
    movzx   edi, byte ptr [ebx + {CAVE + ATTR_OFF:#x}]
    cmp     dword ptr [ebp + 0x24], 0
    jne     read_attr
    cmp     edi, 0x10
    je      next_attr
    lea     eax, [edi - 0x1a]
    cmp     eax, 4
    jb      next_attr

read_attr:
    mov     dword ptr [ebp + 0x00], 0
    lea     eax, [ebp + 0x00]
    push    eax
    push    edi
    mov     ecx, esi
    call    {FCN_GET_ATTR:#x}
    mov     eax, [ebp + 0x00]
    add     eax, [ebp + 0x0c]

    test    byte ptr [ebp + 0x10], {FLAG_JITTER}
    jz      clamp_attr
    mov     ecx, [ebp + 0x14]
    test    ecx, ecx
    jz      clamp_attr
    push    eax
    push    ecx
    imul    eax, ebx, 0x9e3779b9
    add     eax, 0x5a827999
    add     eax, [ebp + 0x04]
    call    mix32
    pop     ecx
    lea     ecx, [ecx*2 + 1]
    xor     edx, edx
    div     ecx
    pop     eax
    add     eax, edx
    sub     eax, [ebp + 0x14]

clamp_attr:
    mov     ecx, [ebp + 0x18]
    mov     edx, [ebp + 0x1c]
    call    clamp_i
    push    eax
    push    edi
    mov     ecx, esi
    call    {FCN_SET_ATTR:#x}

next_attr:
    inc     ebx
    jmp     attr_loop

do_age:
    test    byte ptr [ebp + 0x10], {FLAG_AGE}
    jz      refresh_gr
    push    dword ptr [ebp + 0x20]
    push    0x2b
    mov     ecx, esi
    call    {FCN_SET_ATTR:#x}

refresh_gr:
    push    1
    push    esi
    call    {FCN_RESET_GR:#x}
    add     esp, 8

done:
    add     esp, 0x38
    popfd
    popad
    ret

clamp_i:
    cmp     eax, ecx
    cmovl   eax, ecx
    cmp     eax, edx
    cmovg   eax, edx
    ret

mix32:
    mov     edx, eax
    shr     edx, 16
    xor     eax, edx
    imul    eax, eax, 0x7feb352d
    mov     edx, eax
    shr     edx, 15
    xor     eax, edx
    imul    eax, eax, 0x846ca68b
    mov     edx, eax
    shr     edx, 16
    xor     eax, edx
    ret
"""


def _strip_comments(asm_text):
    return "\n".join(line.split(";", 1)[0] for line in asm_text.splitlines())


def assemble():
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    enc, _ = ks.asm(_strip_comments(ASM), CAVE + CODE_OFF)
    code = bytes(enc)
    assert len(code) <= CODE_MAX, f"youth v2 overflows budget: {len(code)} > {CODE_MAX}"
    return code


def format_hex(data, width=64):
    h = data.hex()
    return "\n".join(f'    "{h[i:i+width]}"' for i in range(0, len(h), width))


CODE_HEX = (
    "ff742404e8379af20083c404609c83ec3889e58b756085f60f84b4030000b840"
    "bb98028338000f84a60300000fb75e2c81fba96100000f8396030000e80c05e9"
    "0085c00f84890300008b783085ff0f847e0300008d849f4001d10089450831c0"
    "894530894534a144bb9802894510a840744e8b86a800000083f8ff74435089e0"
    "508d8fcc84cc00e8106082005a3910752f8b400485c07e2883f81e7710c74534"
    "0a000000c7453002000000eb1383f864770ec7453405000000c7453001000000"
    "a178bb98026a01596a635ae80803000089451889c1a17cbb9802e8f902000089"
    "451ca164bb980231c96a085ae8e70200008945140fb74630c1e01009d83387b0"
    "cbc200330574bb9802e8d502000089450405b979379ee8c802000031d26a6459"
    "f7f189d3a148bb98026a0f596a155ae8a402000089c789f9a14cbb98026a175a"
    "e8930200005750a168bb980203453431c96a645ae87f02000089c739fb72366a"
    "645a29faa16cbb9802e86a02000001c739fb72346a645a29faa170bb9802e855"
    "02000001c739fb7234595f31c06afd5a6a015beb33595f8d470239c80f4cc86a"
    "055831d231dbeb20595f8d470239c80f4cf86afc586afe5a6a025beb0b595f6a"
    "fa586af65a6a035b89450c89552451578b45040572f36e3ce8060200005f5929"
    "f94131d2f7f18d043af6451020741a8b5604c1ea1c85d27507836d300340eb09"
    "83fa037704836d30026a0f596a3f5ae8c40100008945208b4504052b6da6dae8"
    "bf01000089c783e7016a1f5985db740f83fb02741583fb0374166a645beb1a68"
    "9b0000005b83c702eb0f6a785b47eb096a1a596a375b83ef0231d2f7f101da89"
    "5528897d2c8b45088b1889dac1ea1183e27f31c0f645100174288b450c034530"
    "030550bb98023b1558bb98027206030554bb98023b1560bb9802720603055cbb"
    "980289450cf6451010741b8d020345246a2d596a635ae81d01000081e3ffff01"
    "ffc1e01109c3f645100874248b45286a325968c80000005ae8fb0000008b4d2c"
    "83e10fc1e11881e300fefff009cb09c38b45088918f64510017514f64510040f"
    "84b0000000837d14000f84a6000000c74500000000008d4500506a0d89f1e8f5"
    "b9e9008b450089452431db83fb170f83810000000fb6bb80bb9802837d240075"
    "0d83ff1074698d47e683f8047261c74500000000008d4500505789f1e8b7b9e9"
    "008b450003450cf6451004742e8b4d1485c97427505169c3b979379e05997982"
    "5a034504e85a000000598d0c4d0100000031d2f7f15801d02b45148b4d188b55"
    "1ce832000000505789f1e869c2e90043e976fffffff6451002740cff75206a2b"
    "89f1e851c2e9006a0156e8446df20083c40883c4389d61c339c80f4cc139d00f"
    "4fc2c389c2c1ea1031d069c02d35eb7f89c2c1ea0f31d069c08ba66c8489c2c1"
    "ea1031d0c3"
)


if __name__ == "__main__":
    code = assemble()
    print(f"CAVE={CAVE:#010x} CODE={CAVE+CODE_OFF:#010x} len={len(code)}/{CODE_MAX} end={CAVE+CODE_OFF+len(code):#010x} spare={CODE_MAX-len(code)}")
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        print("CODE_HEX = (")
        print(format_hex(code))
        print(")")
    elif len(sys.argv) > 1 and sys.argv[1] == "build":
        assert CODE_HEX and bytes.fromhex(CODE_HEX) == code, "CODE_HEX mismatch!"
        print(f"ok: {len(code)} bytes of youth v2 cave code match CODE_HEX")
