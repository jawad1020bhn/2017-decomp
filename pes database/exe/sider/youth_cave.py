"""Youth academy / reborn-player overhaul cave generator for PES 2017 (MLYouth.lua).

Hooks all four direct call sites of fcn_038b55d8 (the sole reborn/regen routine
in Master League, verified by full .trace scan and zero indirect references):

    0x0388894f  e8 84 cc 02 00   fcn_03888865 case 10
    0x038889f6  e8 dd cb 02 00   fcn_03888865 case 12
    0x03888a9e  e8 35 cb 02 00   fcn_03888865 case 13
    0x0388b5f0  e8 e3 9f 02 00   fcn_0388aeed case 0xb

All 4 sites and fcn_038b55d8 itself are byte-identical in PES2017.exe 1.04
(sha256 44b0caaa...) and 1.05 "v5" (sha256 910993c9...).

What vanilla fcn_038b55d8 does:
  * Rewinds every retired player's attributes back to age 16 (~75 OVR for a 90
    legend), resets age = 16, picks a narrow growth curve from 0x0216f324,
    writes mode+0xd10140[id_lo], refreshes the growth record (fcn_038b2cab),
    clears team role and captain flags, and posts event 0x15 (fcn_0382cd0a).

What our cave does (pure __cdecl post-processor after calling fcn_038b55d8):
  * Runs vanilla fcn_038b55d8(player_rec) first so every internal invariant,
    SEH frame, role/flag reset, and news event stays untouched.
  * Reads a deterministic SplitMix32 seed from (id_lo, id_hi, mode_day, salt).
  * Assigns one of 4 archetypes (GEM / NORMAL / LATE / BUST) using gem_pct,
    late_pct, bust_pct.
  * Applies realistic teen OVR nerf (base_drop + star_drop + elite_drop +
    archetype bonus), optional per-attribute organic jitter, age spread
    (min_age..max_age), growth-rate & curve-ID overhaul, and peak-OVR variance.
  * Protects GK-only attributes (0x10, 0x1a..0x1d) when GK proficiency (0x0d)
    is 0, matching vanilla fcn_038b55d8.
  * Refreshes the growth record via fcn_038b2cab(player_rec, 1) when slot
    data or age/stats changed.

Memory cave: 0x02605000 in the .code zero tail (leaves 0x02604000 free for
relocating NoFoulReplay.lua; MLNews ends 0x026010a5, MatchRatings ends
0x02602543, MLRanking ends 0x02603377).
"""
import struct
import sys

CAVE = 0x0298BB40             # .code page-tail padding (past vsz 0x0298bb3c)
CFG_SIZE = 0x40
ATTR_OFF = 0x40
ATTR_COUNT = 23
ATTR_PAD = 0x18          # 23 bytes + 1 zero pad = 24 bytes (0x40..0x57)
CODE_OFF = 0x58          # 8-byte aligned

# Exact attribute selector list from 0x0216f230 (excluding trailing 0x00 sentinel).
ATTR_SELS = (
    0x0e, 0x0f, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15,
    0x16, 0x17, 0x18, 0x19, 0x1a, 0x1b, 0x1c, 0x1d,
    0x1f, 0x20, 0x21, 0x22, 0x24, 0x23, 0x25,
)
assert len(ATTR_SELS) == ATTR_COUNT

# Vanilla call sites and target helpers (identical in 1.04 and 1.05).
FCN_REBORN    = 0x038b55d8
FCN_MODE_OBJ  = 0x0381c0e5
FCN_GET_ATTR  = 0x038278b0   # __thiscall(ecx=rec, sel, &out)  ret 8
FCN_SET_ATTR  = 0x038281b0   # __thiscall(ecx=rec, sel, val)   ret 8
FCN_RESET_GR  = 0x038b2cab   # __cdecl(rec, 1)

SITES = (
    (0x0388894f, "56e884cc02008b86b400"),  # fcn_03888865 case 10
    (0x038889f6, "56e8ddcb02008b8eb400"),  # fcn_03888865 case 12
    (0x03888a9e, "56e835cb02008b96b400"),  # fcn_03888865 case 13
    (0x0388b5f0, "56e8e39f02008a96be00"),  # fcn_0388aeed case 0xb
)
REBORN_ENTRY_HEX = "5589e56aff68910d4e0464a100000000"

OFF_MODE_DATA   = 0x30
OFF_MODE_DAY    = 0xc2cbb0
OFF_GROWTH_SLOT = 0xd10140
MAX_SLOT_ID     = 0x61a9     # strict `<` check matching vanilla 0x038b5608

FLAG_OVR    = 1 << 0
FLAG_AGE    = 1 << 1
FLAG_JITTER = 1 << 2
FLAG_CURVE  = 1 << 3
FLAG_PEAK   = 1 << 4
ALL_FLAGS   = FLAG_OVR | FLAG_AGE | FLAG_JITTER | FLAG_CURVE | FLAG_PEAK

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
    salt=0x594f5554,   # "YOUT"
    min_stat=40,
    max_stat=99,
)

# Config field offsets at CAVE + 0x00.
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
    fmt = "<" + "".join(t for _, t in CFG_FIELDS)
    out = struct.pack(fmt, *(c[k] for k, _ in CFG_FIELDS))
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


def reborn_model(attrs, pos_gk_prof, age, slot_val, id_lo, id_hi, mode_day, cfg=None):
    """Exact Python reference of the cave post-processor.

    attrs: dict[sel -> val] for all 23 selectors in ATTR_SELS.
    pos_gk_prof: getter 0x0d value (0 = non-GK, >0 = GK).
    slot_val: u32 from mode + 0xd10140 + id_lo * 4 (None if id_lo >= MAX_SLOT_ID).
    Returns: (new_attrs, new_age, new_slot_val, arch, meta_dict).
    """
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
    gem_pct = clamp(c["gem_pct"], 0, 100)
    late_pct = clamp(c["late_pct"], 0, 100 - gem_pct)
    bust_pct = clamp(c["bust_pct"], 0, 100 - gem_pct - late_pct)

    peak_ovr = (slot_val >> 17) & 0x7f
    raw_seed = ((id_lo | ((id_hi & 0xFFFF) << 16)) ^ mode_day ^ c["salt"]) & 0xFFFFFFFF
    seed = mix32(raw_seed)

    r_arch = mix32((seed + 0x9E3779B9) & 0xFFFFFFFF) % 100
    r_age  = mix32((seed + 0x3C6EF372) & 0xFFFFFFFF)
    r_rate = mix32((seed + 0xDAA66D2B) & 0xFFFFFFFF)

    if r_arch < gem_pct:
        arch = ARCH_GEM
        stat_bonus = 5
        peak_delta = 0
        rate = 155 + (r_rate % 31)          # 155..185
        curve = 2 + (r_rate & 1)            # +2 or +3
        a_lo, a_hi = min_age, min(max_age, min_age + 2)
    elif r_arch < gem_pct + late_pct:
        arch = ARCH_LATE
        stat_bonus = -4
        peak_delta = -2
        rate = 120 + (r_rate % 31)          # 120..150
        curve = 1 + (r_rate & 1)            # +1 or +2
        a_lo, a_hi = min(max_age, min_age + 2), max_age
    elif r_arch < gem_pct + late_pct + bust_pct:
        arch = ARCH_BUST
        stat_bonus = -6
        peak_delta = -10
        rate = 55 + (r_rate % 26)           # 55..80
        curve = -2 + (r_rate & 1)           # -2 or -1
        a_lo, a_hi = min_age, max_age
    else:
        arch = ARCH_NORMAL
        stat_bonus = 0
        peak_delta = -3
        rate = 100 + (r_rate % 31)          # 100..130
        curve = (r_rate & 1)                # 0 or +1
        a_lo, a_hi = min_age, max_age

    # Base stat shift
    delta = 0
    if flags & FLAG_OVR:
        delta = c["base_drop"] + stat_bonus
        if peak_ovr >= c["star_ovr"]:
            delta += c["star_drop"]
        if peak_ovr >= c["elite_ovr"]:
            delta += c["elite_drop"]

    # Apply to attributes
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
            v = clamp(attrs[sel] + delta + j, min_stat, max_stat)
            new_attrs[sel] = v

    # Age spread
    if flags & FLAG_AGE:
        span_age = a_hi - a_lo + 1
        new_age = clamp(a_lo + (r_age % span_age), 15, 63)

    # Growth slot update
    new_peak = peak_ovr
    if flags & FLAG_PEAK:
        new_peak = clamp(peak_ovr + peak_delta, 45, 99)
        new_slot = (new_slot & ~0x00FE0000) | ((new_peak & 0x7f) << 17)
    if flags & FLAG_CURVE:
        rate_c = clamp(rate, 50, 200)
        new_slot = (new_slot & ~0x0F0001FF) | ((curve & 0x0f) << 24) | (rate_c & 0x1ff)

    return new_attrs, new_age, new_slot, arch, {
        "seed": seed, "delta": delta, "peak_ovr": peak_ovr, "new_peak": new_peak,
        "rate": rate, "curve": curve,
    }


ASM = f"""
; Entry from any of the 4 patched `call cave` sites (caller pushed player_rec).
entry:
    push    dword ptr [esp + 4]
    call    {FCN_REBORN:#x}
    add     esp, 4

    pushad
    pushfd
    sub     esp, 0x30               ; local frame [ebp + 0x00..0x2f]
    mov     ebp, esp
    ; Frame layout:
    ;   [ebp + 0x00]  gk_prof (out from getter 0x0d) / temp out
    ;   [ebp + 0x04]  seed
    ;   [ebp + 0x08]  slot_ptr
    ;   [ebp + 0x0c]  delta (i32)
    ;   [ebp + 0x10]  flags
    ;   [ebp + 0x14]  jitter
    ;   [ebp + 0x18]  min_stat
    ;   [ebp + 0x1c]  max_stat
    ;   [ebp + 0x20]  new_age
    ;   [ebp + 0x24]  peak_delta / temp
    ;   [ebp + 0x28]  rate / temp
    ;   [ebp + 0x2c]  curve / temp
    ; player_rec on stack: pushad(32)+pushfd(4)+locals(0x30=48)+ret(4) = 0x58
    mov     esi, [ebp + 0x58]
    test    esi, esi
    je      done

    mov     eax, dword ptr [{CAVE + 0x00:#x}]
    test    eax, eax
    je      done

    ; Bounds check id_lo < 0x61a9
    movzx   ebx, word ptr [esi + 0x2c]
    cmp     ebx, {MAX_SLOT_ID:#x}
    jae     done

    ; mode_obj -> mode_data
    call    {FCN_MODE_OBJ:#x}
    test    eax, eax
    je      done
    mov     edi, [eax + {OFF_MODE_DATA:#x}]
    test    edi, edi
    je      done

    ; slot_ptr = mode + 0xd10140 + id_lo * 4
    lea     eax, [edi + ebx*4 + {OFF_GROWTH_SLOT:#x}]
    mov     [ebp + 0x08], eax

    ; Load flags, min_stat, max_stat, jitter
    mov     eax, dword ptr [{CAVE + 0x04:#x}]
    mov     [ebp + 0x10], eax

    ; min_stat clamp [1, 99]
    mov     eax, dword ptr [{CAVE + 0x38:#x}]
    cmp     eax, 1
    jge     ms_lo_ok
    mov     eax, 1
ms_lo_ok:
    cmp     eax, 99
    jle     ms_hi_ok
    mov     eax, 99
ms_hi_ok:
    mov     [ebp + 0x18], eax

    ; max_stat clamp [min_stat, 99]
    mov     ecx, dword ptr [{CAVE + 0x3c:#x}]
    cmp     ecx, eax
    jge     xs_lo_ok
    mov     ecx, eax
xs_lo_ok:
    cmp     ecx, 99
    jle     xs_hi_ok
    mov     ecx, 99
xs_hi_ok:
    mov     [ebp + 0x1c], ecx

    ; jitter clamp [0, 8]
    mov     eax, dword ptr [{CAVE + 0x24:#x}]
    cmp     eax, 8
    jbe     jit_ok
    mov     eax, 8
jit_ok:
    mov     [ebp + 0x14], eax

    ; raw_seed = (id_lo | (id_hi << 16)) ^ mode_day ^ salt
    movzx   eax, word ptr [esi + 0x30]
    shl     eax, 16
    or      eax, ebx
    xor     eax, [edi + {OFF_MODE_DAY:#x}]
    xor     eax, dword ptr [{CAVE + 0x34:#x}]
    call    mix32
    mov     [ebp + 0x04], eax       ; seed

    ; r_arch = mix32(seed + 0x9E3779B9) % 100
    add     eax, 0x9e3779b9
    call    mix32
    xor     edx, edx
    mov     ecx, 100
    div     ecx                     ; edx = r_arch (0..99)
    mov     ebx, edx                ; ebx = r_arch

    ; Clamp min_age [15, 21], max_age [min_age, 23] -> edi = min_age, ecx = max_age
    mov     edi, dword ptr [{CAVE + 0x08:#x}]
    cmp     edi, 15
    jge     ma_lo_ok
    mov     edi, 15
ma_lo_ok:
    cmp     edi, 21
    jle     ma_hi_ok
    mov     edi, 21
ma_hi_ok:
    mov     ecx, dword ptr [{CAVE + 0x0c:#x}]
    cmp     ecx, edi
    jge     xa_lo_ok
    mov     ecx, edi
xa_lo_ok:
    cmp     ecx, 23
    jle     xa_hi_ok
    mov     ecx, 23
xa_hi_ok:

    ; Save clamped min_age/max_age briefly via push/pop after pct clamping
    push    edi
    push    ecx

    ; Clamp gem_pct [0, 100], late_pct [0, 100-gem], bust_pct [0, 100-gem-late]
    mov     eax, dword ptr [{CAVE + 0x28:#x}]
    cmp     eax, 100
    jbe     gp_ok
    mov     eax, 100
gp_ok:
    mov     edx, eax                ; edx = gem_pct
    cmp     ebx, edx
    jb      is_gem

    mov     eax, 100
    sub     eax, edx                ; rem = 100 - gem_pct
    mov     edi, dword ptr [{CAVE + 0x2c:#x}]
    cmp     edi, eax
    jbe     lp_ok
    mov     edi, eax
lp_ok:
    add     edx, edi                ; edx = gem + late
    cmp     ebx, edx
    jb      is_late

    mov     eax, 100
    sub     eax, edx                ; rem = 100 - gem - late
    mov     edi, dword ptr [{CAVE + 0x30:#x}]
    cmp     edi, eax
    jbe     bp_ok
    mov     edi, eax
bp_ok:
    add     edx, edi                ; edx = gem + late + bust
    cmp     ebx, edx
    jb      is_bust
    jmp     is_normal

is_gem:
    pop     ecx                     ; max_age
    pop     edi                     ; min_age
    ; a_hi = min(max_age, min_age + 2)
    lea     eax, [edi + 2]
    cmp     eax, ecx
    cmovl   ecx, eax
    mov     dword ptr [ebp + 0x0c], 5       ; stat_bonus = +5
    mov     dword ptr [ebp + 0x24], 0       ; peak_delta = 0
    mov     ebx, 0                          ; arch = GEM
    jmp     arch_rate

is_late:
    pop     ecx                     ; max_age
    pop     edi                     ; min_age
    ; a_lo = min(max_age, min_age + 2)
    lea     eax, [edi + 2]
    cmp     eax, ecx
    cmovl   edi, eax
    mov     dword ptr [ebp + 0x0c], -4      ; stat_bonus = -4
    mov     dword ptr [ebp + 0x24], -2      ; peak_delta = -2
    mov     ebx, 2                          ; arch = LATE
    jmp     arch_rate

is_bust:
    pop     ecx                     ; max_age
    pop     edi                     ; min_age
    mov     dword ptr [ebp + 0x0c], -6      ; stat_bonus = -6
    mov     dword ptr [ebp + 0x24], -10     ; peak_delta = -10
    mov     ebx, 3                          ; arch = BUST
    jmp     arch_rate

is_normal:
    pop     ecx                     ; max_age
    pop     edi                     ; min_age
    mov     dword ptr [ebp + 0x0c], 0       ; stat_bonus = 0
    mov     dword ptr [ebp + 0x24], -3      ; peak_delta = -3
    mov     ebx, 1                          ; arch = NORMAL

arch_rate:
    ; Compute age draw: r_age = mix32(seed + 0x3C6EF372)
    push    ecx
    push    edi
    mov     eax, [ebp + 0x04]
    add     eax, 0x3c6ef372
    call    mix32
    pop     edi                     ; a_lo
    pop     ecx                     ; a_hi
    sub     ecx, edi
    inc     ecx                     ; span_age >= 1
    xor     edx, edx
    div     ecx
    add     edx, edi
    cmp     edx, 15
    jge     na_lo
    mov     edx, 15
na_lo:
    cmp     edx, 63
    jle     na_hi
    mov     edx, 63
na_hi:
    mov     [ebp + 0x20], edx       ; new_age

    ; Compute r_rate = mix32(seed + 0xDAA66D2B)
    mov     eax, [ebp + 0x04]
    add     eax, 0xdaa66d2b
    call    mix32
    mov     edi, eax                ; edi = r_rate

    cmp     ebx, 0
    je      rt_gem
    cmp     ebx, 2
    je      rt_late
    cmp     ebx, 3
    je      rt_bust
    ; NORMAL: rate = 100 + r_rate % 31, curve = r_rate & 1
    xor     edx, edx
    mov     ecx, 31
    div     ecx
    add     edx, 100
    mov     [ebp + 0x28], edx
    and     edi, 1
    mov     [ebp + 0x2c], edi
    jmp     calc_delta

rt_gem:
    xor     edx, edx
    mov     ecx, 31
    div     ecx
    add     edx, 155
    mov     [ebp + 0x28], edx
    and     edi, 1
    add     edi, 2
    mov     [ebp + 0x2c], edi
    jmp     calc_delta

rt_late:
    xor     edx, edx
    mov     ecx, 31
    div     ecx
    add     edx, 120
    mov     [ebp + 0x28], edx
    and     edi, 1
    inc     edi
    mov     [ebp + 0x2c], edi
    jmp     calc_delta

rt_bust:
    xor     edx, edx
    mov     ecx, 26
    div     ecx
    add     edx, 55
    mov     [ebp + 0x28], edx
    and     edi, 1
    sub     edi, 2
    mov     [ebp + 0x2c], edi

calc_delta:
    ; Read peak_ovr from growth slot
    mov     eax, [ebp + 0x08]
    mov     ebx, [eax]              ; ebx = slot_val
    mov     edx, ebx
    shr     edx, 17
    and     edx, 0x7f               ; edx = peak_ovr

    ; If FLAG_OVR set: delta = stat_bonus + base_drop + (star?) + (elite?)
    test    dword ptr [ebp + 0x10], {FLAG_OVR}
    jz      no_ovr_delta
    mov     eax, [ebp + 0x0c]       ; stat_bonus
    add     eax, dword ptr [{CAVE + 0x10:#x}]   ; base_drop
    cmp     edx, dword ptr [{CAVE + 0x18:#x}]   ; star_ovr
    jb      no_star
    add     eax, dword ptr [{CAVE + 0x14:#x}]   ; star_drop
no_star:
    cmp     edx, dword ptr [{CAVE + 0x20:#x}]   ; elite_ovr
    jb      no_elite
    add     eax, dword ptr [{CAVE + 0x1c:#x}]   ; elite_drop
no_elite:
    mov     [ebp + 0x0c], eax       ; final delta
    jmp     update_slot

no_ovr_delta:
    mov     dword ptr [ebp + 0x0c], 0

update_slot:
    ; FLAG_PEAK
    test    dword ptr [ebp + 0x10], {FLAG_PEAK}
    jz      no_peak_upd
    mov     eax, edx                ; peak_ovr
    add     eax, [ebp + 0x24]       ; peak_delta
    cmp     eax, 45
    jge     pk_lo
    mov     eax, 45
pk_lo:
    cmp     eax, 99
    jle     pk_hi
    mov     eax, 99
pk_hi:
    and     ebx, 0xff01ffff         ; ~0x00fe0000
    and     eax, 0x7f
    shl     eax, 17
    or      ebx, eax
no_peak_upd:
    ; FLAG_CURVE
    test    dword ptr [ebp + 0x10], {FLAG_CURVE}
    jz      no_curve_upd
    mov     eax, [ebp + 0x28]       ; rate
    cmp     eax, 50
    jge     cr_lo
    mov     eax, 50
cr_lo:
    cmp     eax, 200
    jle     cr_hi
    mov     eax, 200
cr_hi:
    mov     ecx, [ebp + 0x2c]       ; curve
    and     ecx, 0x0f
    shl     ecx, 24
    and     ebx, 0xf0fffe00         ; ~0x0f0001ff
    or      ebx, ecx
    and     eax, 0x1ff
    or      ebx, eax
no_curve_upd:
    ; Store updated slot_val
    mov     eax, [ebp + 0x08]
    mov     [eax], ebx

    ; Apply attributes if FLAG_OVR or (FLAG_JITTER and jitter > 0)
    test    dword ptr [ebp + 0x10], {FLAG_OVR}
    jnz     do_attrs
    test    dword ptr [ebp + 0x10], {FLAG_JITTER}
    jz      do_age
    cmp     dword ptr [ebp + 0x14], 0
    je      do_age

do_attrs:
    ; Check GK proficiency via getter 0x0d (same check vanilla uses)
    mov     dword ptr [ebp + 0x00], 0
    lea     eax, [ebp + 0x00]
    push    eax
    push    0x0d
    mov     ecx, esi
    call    {FCN_GET_ATTR:#x}
    mov     eax, [ebp + 0x00]
    mov     [ebp + 0x24], eax       ; gk_prof saved in [ebp + 0x24]

    xor     ebx, ebx                ; i = 0
attr_loop:
    cmp     ebx, {ATTR_COUNT}
    jae     do_age
    movzx   edi, byte ptr [ebx + {CAVE + ATTR_OFF:#x}]  ; sel

    ; Skip GK-only stats (0x10, 0x1a..0x1d) when gk_prof == 0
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
    add     eax, [ebp + 0x0c]       ; + delta

    ; Jitter if FLAG_JITTER and jitter > 0
    test    dword ptr [ebp + 0x10], {FLAG_JITTER}
    jz      clamp_attr
    mov     ecx, [ebp + 0x14]       ; jitter
    test    ecx, ecx
    jz      clamp_attr
    push    eax
    push    ecx
    imul    eax, ebx, 0x9e3779b9
    add     eax, 0x5a827999
    add     eax, [ebp + 0x04]       ; seed
    call    mix32
    pop     ecx                     ; jitter
    lea     ecx, [ecx*2 + 1]        ; span = 2*j + 1
    xor     edx, edx
    div     ecx                     ; edx = 0..2*j
    pop     eax
    add     eax, edx
    sub     eax, [ebp + 0x14]       ; - jitter

clamp_attr:
    cmp     eax, [ebp + 0x18]       ; min_stat
    jge     ca_lo
    mov     eax, [ebp + 0x18]
ca_lo:
    cmp     eax, [ebp + 0x1c]       ; max_stat
    jle     ca_hi
    mov     eax, [ebp + 0x1c]
ca_hi:
    push    eax
    push    edi
    mov     ecx, esi
    call    {FCN_SET_ATTR:#x}

next_attr:
    inc     ebx
    jmp     attr_loop

do_age:
    test    dword ptr [ebp + 0x10], {FLAG_AGE}
    jz      refresh_gr
    push    dword ptr [ebp + 0x20]  ; new_age
    push    0x2b
    mov     ecx, esi
    call    {FCN_SET_ATTR:#x}

refresh_gr:
    push    1
    push    esi
    call    {FCN_RESET_GR:#x}
    add     esp, 8

done:
    add     esp, 0x30
    popfd
    popad
    ret

; SplitMix32-style 32-bit mixer: eax -> eax (clobbers edx)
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


def assemble():
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    stripped = "\n".join(line.split(";", 1)[0] for line in ASM.splitlines())
    enc, _ = ks.asm(stripped, CAVE + CODE_OFF)
    return bytes(enc)


def cave_end():
    return CAVE + CODE_OFF + len(assemble())


def format_hex(data, width=64):
    h = data.hex()
    return "\n".join(f'    "{h[i:i+width]}"' for i in range(0, len(h), width))


# Filled in by `youth_cave.py build`; MLYouth.lua ships the same bytes
# and test_youth.py verifies all three match byte for byte.
CODE_HEX = (
    "ff742404e8379af20083c404609c83ec3089e58b755885f60f84fc030000a140"
    "bb980285c00f84ef0300000fb75e2c81fba96100000f83df030000e80d05e900"
    "85c00f84d20300008b783085ff0f84c70300008d849f4001d100894508a144bb"
    "9802894510a178bb980283f8017d05b80100000083f8637e05b8630000008945"
    "188b0d7cbb980239c17d0289c183f9637e05b963000000894d1ca164bb980283"
    "f8087605b8080000008945140fb74630c1e01009d83387b0cbc200330574bb98"
    "02e85a03000089450405b979379ee84d03000031d2b964000000f7f189d38b3d"
    "48bb980283ff0f7d05bf0f00000083ff157e05bf150000008b0d4cbb980239f9"
    "7d0289f983f9177e05b9170000005751a168bb980283f8647605b86400000089"
    "c239d37234b86400000029d08b3d6cbb980239c7760289c701fa39d3723ab864"
    "00000029d08b3d70bb980239c7760289c701fa39d37240eb55595f8d470239c8"
    "0f4cc8c7450c05000000c7452400000000bb00000000eb4b595f8d470239c80f"
    "4cf8c7450cfcffffffc74524feffffffbb02000000eb2c595fc7450cfaffffff"
    "c74524f6ffffffbb03000000eb15595fc7450c00000000c74524fdffffffbb01"
    "00000051578b45040572f36e3ce84e0200005f5929f94131d2f7f101fa83fa0f"
    "7d05ba0f00000083fa3f7e05ba3f0000008955208b4504052b6da6dae81f0200"
    "0089c783fb00742183fb02743983fb03744c31d2b91f000000f7f183c2648955"
    "2883e701897d2ceb4d31d2b91f000000f7f181c29b00000089552883e70183c7"
    "02897d2ceb3031d2b91f000000f7f183c27889552883e70147897d2ceb1831d2"
    "b91a000000f7f183c23789552883e70183ef02897d2c8b45088b1889dac1ea11"
    "83e27ff7451001000000742a8b450c030550bb98023b1558bb98027206030554"
    "bb98023b1560bb9802720603055cbb980289450ceb07c7450c00000000f74510"
    "10000000742789d003452483f82d7d05b82d00000083f8637e05b86300000081"
    "e3ffff01ff83e07fc1e01109c3f745100800000074318b452883f8327d05b832"
    "0000003dc80000007e05b8c80000008b4d2c83e10fc1e11881e300fefff009cb"
    "25ff01000009c38b45088918f74510010000007517f74510040000000f84b800"
    "0000837d14000f84ae000000c74500000000008d4500506a0d89f1e8b8b9e900"
    "8b450089452431db83fb170f83890000000fb6bb80bb9802837d2400750d83ff"
    "1074718d47e683f8047269c74500000000008d4500505789f1e87ab9e9008b45"
    "0003450cf7451004000000742e8b4d1485c97427505169c3b979379e05997982"
    "5a034504e857000000598d0c4d0100000031d2f7f15801d02b45143b45187d03"
    "8b45183b451c7e038b451c505789f1e824c2e90043e96efffffff74510020000"
    "00740cff75206a2b89f1e809c2e9006a0156e8fc6cf20083c40883c4309d61c3"
    "89c2c1ea1031d069c02d35eb7f89c2c1ea0f31d069c08ba66c8489c2c1ea1031"
    "d0c3"
)


if __name__ == "__main__":
    code = assemble()
    print(f"CAVE={CAVE:#010x} CODE={CAVE+CODE_OFF:#010x} code_len={len(code)} end={CAVE+CODE_OFF+len(code):#010x}")
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        print("CODE_HEX = (")
        print(format_hex(code))
        print(")")
    elif len(sys.argv) > 1 and sys.argv[1] == "build":
        assert CODE_HEX, "CODE_HEX not populated yet"
        assert bytes.fromhex(CODE_HEX) == code, "CODE_HEX mismatch!"
        print(f"ok: {len(code)} bytes of youth cave code match CODE_HEX")
