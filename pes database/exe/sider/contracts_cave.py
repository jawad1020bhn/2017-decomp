"""Master League contracts overhaul cave generator v2 for PES 2017 (MLContracts.lua).

Hooks all direct call sites of three contract routines (verified zero indirect
references across the entire exe, byte-identical in 1.04 and 1.05 "v5"):

  * fcn_0388a1be (deal_years, __cdecl, 12 call sites):
      Prevents young prospects and prime stars from signing 1-2 year deals and
      walking for free; enforces realistic veteran caps (<=2 at 31-32, 1 at 33+);
      respects fcn_03887f5d (harmonizes with MLMoney.lua YEARS_LIMIT = 5).
      Leaves Become a Legend (mode kind 0xd) untouched.
  * fcn_036623d3 (renewal_candidacy, __stdcall ret 4, 1 call site 0x0366308b):
      Lowers the silent renewal cutoff from 30 (20 on event 3) to renew_min_val
      (default 10) and renew_youth_val (default 5) for age <= youth_age, while
      strictly preserving bit 31 (retiring) and deal state 9/10 (leaving).
  * fcn_038ace2a (renewal_salary_ask, __cdecl, 3 call sites):
      Caps vanilla's up-to-+30% low-value wage demand spike to +wage_cap_pct%
      (default +10%), applies a veteran discount (age >= vet_age), and applies
      a loyalty discount (val >= loyalty_val), using exact 64-bit integer math.

New in v2 (packed into the existing reserved dword at CAVE+0x3c; CFG_SIZE stays 0x40):
  * GK veteran curve (V2_GK, gk_vet_bonus default 3):
      Registered goalkeepers ((rec+0x04 >> 28) & 0xf == 0) use eff_age =
      max(0, age - gk_vet_bonus) for veteran contract caps and vet wage discount.
  * Club-ranking negotiation pull (V2_RANK, rank_pull_pct default 8, top default 30):
      Checks player's club [rec+0xa8] in mode+0xcc84cc via fcn_031b1c34 (verifying
      rec_id == club_id so unranked clubs never inherit #1). At top clubs:
        - deal_years adds +1 year (up to 4, clamped to max_yr) for age <= prime_age.
        - renew_wage applies an exact 64-bit -rank_pull_pct% wage discount.

Cave: stays at 0x029ffa00..0x029ffdbc (.idata page-tail padding, 892 B code budget
before MLNews 2b at 0x029ffdbc) by factoring get_ml_rec and v2_meta helpers.
"""
import struct
import sys

CAVE = 0x029FFA00             # .idata page-tail padding (past vsz 0x029ffa00)
CFG_SIZE = 0x40
CODE_OFF = 0x40
CODE_MAX = 0x029FFDBC - (CAVE + CODE_OFF)   # 892 B before MLNews 2b

FCN_MODE_OBJ   = 0x0381c0e5   # () -> obj; [obj+0x30] = mode_data
FCN_MODE_SEL   = 0x03808865   # () -> selector
FCN_MODE_KIND  = 0x038093f1   # __thiscall(ecx=selector) -> 12=ML, 13=BAL
FCN_PLAYER_REC = 0x03822835   # __thiscall(ecx=mode, id_lo, id_hi) ret 8
FCN_MAX_YEARS  = 0x03887f5d   # __cdecl(&player) -> max contract years
FCN_IN_DEAL    = 0x03662383   # __thiscall(ecx=mode+0xccb80c, &player) ret 4
FCN_GET_DEAL   = 0x03120721   # __thiscall(ecx=mode+0xccb80c, &player) ret 4
FCN_RANK_REC   = 0x031b1c34   # __thiscall(ecx=mode+0xcc84cc, &club_id) ret 4

FCN_DEAL_YEARS = 0x0388a1be   # __cdecl(&player, club, &flag)
FCN_RENEW_CAND = 0x036623d3   # __stdcall(&player) ret 4
FCN_RENEW_WAGE = 0x038ace2a   # __cdecl(&player)

ENTRY_YEARS_HEX = "5589e583ec0c535657e8191ff9ff8b58"
ENTRY_CAND_HEX  = "5589e583ec08535657e8049d1b008b70"
ENTRY_WAGE_HEX  = "5589e583ec105657e8aef2f6ff8b7d08"

YEARS_SITES = (
    (0x03659fea, "51e8cf01230083c40c89"),
    (0x036627bf, "50e8fa79220083c40c89"),
    (0x03662fff, "52e8ba7122000fb6c0c1"),
    (0x036635fc, "00e8bd6b22008b8eb000"),
    (0x03664c2d, "00e88c5522000fb6c0c1"),
    (0x03665377, "50e8424e220083c40c8d"),
    (0x036e2853, "52e866791a0083c40c89"),
    (0x0388b2b7, "00e802efffff83c43489"),
    (0x038916f8, "00e8c18affff83c420e9"),
    (0x03891842, "00e87789ffff83c43489"),
    (0x03891b85, "00e83486ffff8b572c89"),
    (0x03892ae0, "00e8d976ffff8b4f2c8b"),
)
CAND_SITES = (
    (0x0366308b, "ffe843f3ffff84c00f84"),
)
WAGE_SITES = (
    (0x03662fb0, "ffe8759e24008985fcff"),
    (0x036635c3, "ffe8629824008b4e3089"),
    (0x03664bf4, "ffe8318224008b4f2c8b"),
)

OFF_MODE_DATA  = 0x30
OFF_DEALS      = 0xccb80c
OFF_RANK_TABLE = 0xcc84cc
MODE_ML        = 0x0c

FLAG_YEARS = 1 << 0
FLAG_CAND  = 1 << 1
FLAG_WAGE  = 1 << 2
ALL_FLAGS  = FLAG_YEARS | FLAG_CAND | FLAG_WAGE

V2_GK   = 1 << 0
V2_RANK = 1 << 1
ALL_V2  = V2_GK | V2_RANK

DEFAULT_CFG = dict(
    enable=1,
    flags=ALL_FLAGS,
    youth_age=23,
    youth_min_yr=3,
    prime_age=28,
    prime_min_yr=2,
    star_val=65,
    vet_age=31,
    vet_max_yr=2,
    renew_min_val=10,
    renew_youth_val=5,
    wage_cap_pct=10,
    vet_disc_pct=5,
    loyalty_val=70,
    loyalty_disc_pct=5,
    gk_vet_bonus=3,
    rank_pull_pct=8,
    rank_pull_top=30,
    v2_flags=ALL_V2,
)

CFG_FIELDS = (
    ("enable",           "I"),
    ("flags",            "I"),
    ("youth_age",        "I"),
    ("youth_min_yr",     "I"),
    ("prime_age",        "I"),
    ("prime_min_yr",     "I"),
    ("star_val",         "I"),
    ("vet_age",          "I"),
    ("vet_max_yr",       "I"),
    ("renew_min_val",    "I"),
    ("renew_youth_val",  "I"),
    ("wage_cap_pct",     "I"),
    ("vet_disc_pct",     "I"),
    ("loyalty_val",      "I"),
    ("loyalty_disc_pct", "I"),
    ("gk_vet_bonus",     "B"),
    ("rank_pull_pct",    "B"),
    ("rank_pull_top",    "B"),
    ("v2_flags",         "B"),
)


def pack_cfg(**overrides):
    c = dict(DEFAULT_CFG)
    c.update(overrides)
    out = struct.pack("<" + "".join(t for _, t in CFG_FIELDS), *(c[k] for k, _ in CFG_FIELDS))
    assert len(out) == CFG_SIZE
    return out


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _eff_vet_age(age, is_gk, c):
    if (c["v2_flags"] & V2_GK) and is_gk:
        return max(0, age - clamp(c["gk_vet_bonus"], 0, 10))
    return age


def _is_top_club(club_place, c):
    return bool(
        (c["v2_flags"] & V2_RANK)
        and c["rank_pull_top"] > 0
        and club_place is not None
        and 1 <= club_place <= c["rank_pull_top"]
    )


def deal_years_model(vanilla_yr, age, val, max_yr, mode_kind, cfg=None, is_gk=False, club_place=None):
    c = dict(DEFAULT_CFG)
    if cfg:
        c.update(cfg)
    if not c["enable"] or not (c["flags"] & FLAG_YEARS) or mode_kind != MODE_ML:
        return vanilla_yr
    y = vanilla_yr
    top = _is_top_club(club_place, c)
    if age <= c["youth_age"]:
        if y < c["youth_min_yr"]:
            y = c["youth_min_yr"]
        if val >= c["star_val"] and y < 4:
            y = 4
        if top and y < 4:
            y += 1
    elif age <= c["prime_age"]:
        if y < c["prime_min_yr"]:
            y = c["prime_min_yr"]
        if val >= c["star_val"] and y < 4:
            y = 4
        if top and y < 4:
            y += 1
    else:
        va = _eff_vet_age(age, is_gk, c)
        if va < c["vet_age"]:
            if y > 3:
                y = 3
        elif va <= 32:
            if y > c["vet_max_yr"]:
                y = c["vet_max_yr"]
        else:
            y = 1
    cap = max(1, max_yr)
    return clamp(y, 1, cap)


def renew_cand_model(vanilla_ok, rec_b4, deal_state, age, mode_kind, cfg=None):
    c = dict(DEFAULT_CFG)
    if cfg:
        c.update(cfg)
    if vanilla_ok:
        return 1
    if not c["enable"] or not (c["flags"] & FLAG_CAND) or mode_kind != MODE_ML:
        return 0
    if rec_b4 & 0x80000000:
        return 0
    if deal_state in (9, 10):
        return 0
    val = (rec_b4 >> 23) & 0x7f
    thr = c["renew_youth_val"] if age <= c["youth_age"] else c["renew_min_val"]
    return 1 if val >= thr else 0


def wage_ask_model(vanilla_ask, age, val, mode_kind, cfg=None, is_gk=False, club_place=None):
    c = dict(DEFAULT_CFG)
    if cfg:
        c.update(cfg)
    if not c["enable"] or not (c["flags"] & FLAG_WAGE) or mode_kind != MODE_ML or vanilla_ask == 0:
        return vanilla_ask
    w = vanilla_ask
    cap_pct = clamp(c["wage_cap_pct"], 0, 30)
    if val < 60 and cap_pct < 30:
        diff = 60 - val
        van_num = 200 + diff
        des_num = 200 + min(diff, cap_pct * 2)
        if des_num < van_num:
            w = (w * des_num) // van_num
    vet_disc = clamp(c["vet_disc_pct"], 0, 50)
    va = _eff_vet_age(age, is_gk, c)
    if va >= c["vet_age"] and vet_disc > 0:
        w = (w * (100 - vet_disc)) // 100
    loy_disc = clamp(c["loyalty_disc_pct"], 0, 50)
    if val >= c["loyalty_val"] and loy_disc > 0:
        w = (w * (100 - loy_disc)) // 100
    if _is_top_club(club_place, c) and c["rank_pull_pct"] > 0:
        rp = clamp(c["rank_pull_pct"], 0, 50)
        w = (w * (100 - rp)) // 100
    return max(1, w)


# Shared helper layout:
#   get_ml_rec (ebx=&player) -> eax=player_rec (0 on fail), edx=mode_data
#   is_top_club (edi=player_rec, edx=mode_data) -> al=1 if 1<=place<=rank_pull_top else 0
#   eff_vet_age (eax=age, edi=player_rec) -> eax=age adjusted for GK bonus
ASM = f"""
years_entry:
    push    dword ptr [esp + 12]
    push    dword ptr [esp + 12]
    push    dword ptr [esp + 12]
    call    {FCN_DEAL_YEARS:#x}
    add     esp, 12

    push    ebx
    push    esi
    push    edi
    push    ebp
    mov     ebp, {CAVE:#x}
    mov     esi, eax
    mov     ebx, [esp + 20]

    cmp     dword ptr [ebp], 0
    je      y_ret
    test    dword ptr [ebp + 4], {FLAG_YEARS}
    jz      y_ret
    call    get_ml_rec
    test    eax, eax
    je      y_ret
    mov     edi, eax

    mov     eax, [edi + 0x1c]
    shr     eax, 7
    and     eax, 0x3f
    mov     ecx, [edi + 0xb4]
    shr     ecx, 23
    and     ecx, 0x7f

    cmp     eax, dword ptr [ebp + 8]
    ja      y_chk_prime
    mov     eax, dword ptr [ebp + 0x0c]
    jmp     y_min_star

y_chk_prime:
    cmp     eax, dword ptr [ebp + 0x10]
    ja      y_chk_vet
    mov     eax, dword ptr [ebp + 0x14]

y_min_star:
    cmp     esi, eax
    jge     y_star
    mov     esi, eax
y_star:
    cmp     ecx, dword ptr [ebp + 0x18]
    jb      y_top_chk
    cmp     esi, 4
    jge     y_top_chk
    mov     esi, 4
y_top_chk:
    call    is_top_club
    test    al, al
    jz      y_clamp_max
    cmp     esi, 4
    jge     y_clamp_max
    inc     esi
    jmp     y_clamp_max

y_chk_vet:
    call    eff_vet_age
    cmp     eax, dword ptr [ebp + 0x1c]
    jae     y_is_vet
    cmp     esi, 3
    jle     y_clamp_max
    mov     esi, 3
    jmp     y_clamp_max

y_is_vet:
    cmp     eax, 32
    ja      y_is_33
    mov     ecx, dword ptr [ebp + 0x20]
    cmp     esi, ecx
    jle     y_clamp_max
    mov     esi, ecx
    jmp     y_clamp_max

y_is_33:
    mov     esi, 1

y_clamp_max:
    push    ebx
    call    {FCN_MAX_YEARS:#x}
    add     esp, 4
    cmp     eax, 1
    jge     y_cap_ok
    mov     eax, 1
y_cap_ok:
    cmp     esi, eax
    jle     y_min_ok
    mov     esi, eax
y_min_ok:
    cmp     esi, 1
    jge     y_ret
    mov     esi, 1

y_ret:
    mov     eax, esi
    pop     ebp
    pop     edi
    pop     esi
    pop     ebx
    ret

cand_entry:
    push    ebx
    push    esi
    push    edi
    push    ebp
    mov     ebp, {CAVE:#x}
    mov     ebx, [esp + 20]
    push    ebx
    call    {FCN_RENEW_CAND:#x}
    test    al, al
    jnz     c_yes

    cmp     dword ptr [ebp], 0
    je      c_no
    test    dword ptr [ebp + 4], {FLAG_CAND}
    jz      c_no
    call    get_ml_rec
    test    eax, eax
    je      c_no
    mov     edi, eax
    mov     esi, edx

    test    dword ptr [edi + 0xb4], 0x80000000
    jnz     c_no

    push    ebx
    lea     ecx, [esi + {OFF_DEALS:#x}]
    call    {FCN_IN_DEAL:#x}
    test    al, al
    jz      c_check_val

    push    ebx
    lea     ecx, [esi + {OFF_DEALS:#x}]
    call    {FCN_GET_DEAL:#x}
    test    eax, eax
    je      c_check_val
    mov     edx, [eax + 0x14]
    and     edx, 0x0f
    cmp     edx, 9
    je      c_no
    cmp     edx, 10
    je      c_no

c_check_val:
    mov     eax, [edi + 0x1c]
    shr     eax, 7
    and     eax, 0x3f
    mov     edx, [edi + 0xb4]
    shr     edx, 23
    and     edx, 0x7f
    mov     ecx, dword ptr [ebp + 0x24]
    cmp     eax, dword ptr [ebp + 8]
    ja      c_cmp
    mov     ecx, dword ptr [ebp + 0x28]
c_cmp:
    cmp     edx, ecx
    jae     c_yes

c_no:
    xor     eax, eax
    jmp     c_out
c_yes:
    mov     eax, 1
c_out:
    pop     ebp
    pop     edi
    pop     esi
    pop     ebx
    ret     4

wage_entry:
    push    dword ptr [esp + 4]
    call    {FCN_RENEW_WAGE:#x}
    add     esp, 4

    push    ebx
    push    esi
    push    edi
    push    ebp
    mov     ebp, {CAVE:#x}
    mov     esi, eax
    mov     ebx, [esp + 20]

    test    esi, esi
    je      w_ret
    cmp     dword ptr [ebp], 0
    je      w_ret
    test    dword ptr [ebp + 4], {FLAG_WAGE}
    jz      w_ret
    call    get_ml_rec
    test    eax, eax
    je      w_ret
    mov     edi, eax
    push    edx

    mov     ebx, [edi + 0xb4]
    shr     ebx, 23
    and     ebx, 0x7f
    mov     eax, [edi + 0x1c]
    shr     eax, 7
    and     eax, 0x3f
    call    eff_vet_age
    push    eax

    mov     ecx, dword ptr [ebp + 0x2c]
    cmp     ecx, 30
    jbe     w_cap_ok
    mov     ecx, 30
w_cap_ok:
    cmp     ebx, 60
    jae     w_vet
    cmp     ecx, 30
    jae     w_vet
    mov     eax, 60
    sub     eax, ebx
    lea     edx, [ecx*2]
    cmp     edx, eax
    jae     w_vet
    add     edx, 200
    lea     ecx, [eax + 200]
    mov     eax, esi
    mul     edx
    div     ecx
    mov     esi, eax

w_vet:
    pop     eax
    mov     ecx, dword ptr [ebp + 0x30]
    cmp     ecx, 50
    jbe     w_vd_ok
    mov     ecx, 50
w_vd_ok:
    cmp     eax, dword ptr [ebp + 0x1c]
    jb      w_loy
    call    apply_disc

w_loy:
    mov     ecx, dword ptr [ebp + 0x38]
    cmp     ecx, 50
    jbe     w_ld_ok
    mov     ecx, 50
w_ld_ok:
    cmp     ebx, dword ptr [ebp + 0x34]
    jb      w_rank
    call    apply_disc

w_rank:
    pop     edx
    call    is_top_club
    test    al, al
    jz      w_floor
    movzx   ecx, byte ptr [ebp + 0x3d]
    cmp     ecx, 50
    jbe     w_rp_ok
    mov     ecx, 50
w_rp_ok:
    call    apply_disc

w_floor:
    cmp     esi, 1
    jae     w_ret
    mov     esi, 1

w_ret:
    mov     eax, esi
    pop     ebp
    pop     edi
    pop     esi
    pop     ebx
    ret

apply_disc:
    test    ecx, ecx
    jz      ad_ret
    mov     edx, 100
    sub     edx, ecx
    mov     eax, esi
    mul     edx
    push    100
    pop     ecx
    div     ecx
    mov     esi, eax
ad_ret:
    ret

get_ml_rec:
    test    ebx, ebx
    je      gm_zero
    call    {FCN_MODE_SEL:#x}
    mov     ecx, eax
    call    {FCN_MODE_KIND:#x}
    cmp     eax, {MODE_ML}
    jne     gm_zero
    call    {FCN_MODE_OBJ:#x}
    test    eax, eax
    je      gm_zero
    mov     ecx, [eax + {OFF_MODE_DATA:#x}]
    test    ecx, ecx
    je      gm_zero
    push    ecx
    push    dword ptr [ebx + 4]
    push    dword ptr [ebx]
    call    {FCN_PLAYER_REC:#x}
    pop     edx
    ret
gm_zero:
    xor     eax, eax
    ret

eff_vet_age:
    test    byte ptr [ebp + 0x3f], {V2_GK}
    jz      ev_ret
    test    dword ptr [edi + 0x04], 0xf0000000
    jnz     ev_ret
    movzx   edx, byte ptr [ebp + 0x3c]
    sub     eax, edx
    jns     ev_ret
    xor     eax, eax
ev_ret:
    ret

is_top_club:
    test    byte ptr [ebp + 0x3f], {V2_RANK}
    jz      it_no
    movzx   eax, byte ptr [ebp + 0x3e]
    test    eax, eax
    jz      it_no
    mov     eax, [edi + 0xa8]
    cmp     eax, 0xffffffff
    je      it_no
    push    eax
    mov     eax, esp
    push    eax
    lea     ecx, [edx + {OFF_RANK_TABLE:#x}]
    call    {FCN_RANK_REC:#x}
    pop     edx
    cmp     dword ptr [eax], edx
    jne     it_no
    mov     edx, dword ptr [eax + 4]
    test    edx, edx
    jle     it_no
    movzx   eax, byte ptr [ebp + 0x3e]
    cmp     edx, eax
    ja      it_no
    mov     al, 1
    ret
it_no:
    xor     al, al
    ret
"""


def _strip_comments(asm_text):
    return "\n".join(line.split(";", 1)[0] for line in asm_text.splitlines())


def assemble_with_offsets():
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    enc, _ = ks.asm(_strip_comments(ASM), CAVE + CODE_OFF)
    code = bytes(enc)

    def offset_of(marker_name):
        ks2 = Ks(KS_ARCH_X86, KS_MODE_32)
        src = _strip_comments(ASM)
        lines = src.splitlines()
        for i, l in enumerate(lines):
            if l.strip() == marker_name + ":":
                sub = "\n".join(lines[:i])
                tail = "\napply_disc:\nget_ml_rec:\neff_vet_age:\nis_top_club:\n"
                e, _ = ks2.asm(sub + tail, CAVE + CODE_OFF)
                return len(bytes(e))
        raise RuntimeError(marker_name)

    off_years = 0
    off_cand = offset_of("cand_entry")
    off_wage = offset_of("wage_entry")
    assert off_cand > 0 and off_wage > off_cand and off_wage < len(code)
    assert len(code) <= CODE_MAX, f"contracts v2 overflows budget: {len(code)} > {CODE_MAX}"
    return code, (off_years, off_cand, off_wage)


def assemble():
    return assemble_with_offsets()[0]


def format_hex(data, width=64):
    h = data.hex()
    return "\n".join(f'    "{h[i:i+width]}"' for i in range(0, len(h), width))


CAND_OFF = 0xeb
WAGE_OFF = 0x192
CODE_HEX = (
    "ff74240cff74240cff74240ce86da7e80083c40c53565755bd00fa9f0289c68b"
    "5c2414837d00000f84b7000000f74504010000000f84aa000000e86902000085"
    "c00f849d00000089c78b471cc1e80783e03f8b8fb4000000c1e91783e17f3b45"
    "0877058b450ceb083b451077298b451439c67d0289c63b4d18720a83fe047d05"
    "be04000000e86d02000084c0743383fe047d2e46eb2be8420200003b451c730c"
    "83fe037e1cbe03000000eb1583f820770b8b4d2039ce7e0989ceeb05be010000"
    "0053e85684e80083c40483f8017d05b80100000039c67e0289c683fe017d05be"
    "0100000089f05d5f5e5bc353565755bd00fa9f028b5c241453e89528c60084c0"
    "0f8580000000837d00007476f7450402000000746de88e01000085c0746489c7"
    "89d6f787b4000000000000807554538d8e0cb8cc00e80928c60084c07420538d"
    "8e0cb8cc00e8970b720085c074108b501483e20f83fa09742983fa0a74248b47"
    "1cc1e80783e03f8b97b4000000c1ea1783e27f8b4d243b450877038b4d2839ca"
    "730431c0eb05b8010000005d5f5e5bc20400ff742404e84fd2ea0083c4045356"
    "5755bd00fa9f0289c68b5c241485f60f84d5000000837d00000f84cb000000f7"
    "4504040000000f84be000000e8d700000085c00f84b100000089c7528b9fb400"
    "0000c1eb1783e37f8b471cc1e80783e03fe8e7000000508b4d2c83f91e7605b9"
    "1e00000083fb3c732b83f91e7326b83c00000029d88d144d0000000039c27314"
    "81c2c80000008d88c800000089f0f7e2f7f189c6588b4d3083f9327605b93200"
    "00003b451c7205e8450000008b4d3883f9327605b9320000003b5d347205e82e"
    "0000005ae88e00000084c074130fb64d3d83f9327605b932000000e811000000"
    "83fe017305be0100000089f05d5f5e5bc385c97412ba6400000029ca89f0f7e2"
    "6a6459f7f189c6c385db742ee8748be00089c1e8f996e00083f80c751de8e3c3"
    "e10085c074148b483085c9740d51ff7304ff33e81d2be2005ac331c0c3f6453f"
    "017413f74704000000f0750a0fb6553c29d0790231c0c3f6453f0274390fb645"
    "3e85c074318b87a800000083f8ff74265089e0508d8acc84cc00e8d51e7b005a"
    "391075128b500485d27e0b0fb6453e39c27703b001c330c0c3"
)


if __name__ == "__main__":
    code, (oy, oc, ow) = assemble_with_offsets()
    print(f"CAVE={CAVE:#010x} CODE={CAVE+CODE_OFF:#010x} len={len(code)}/{CODE_MAX} end={CAVE+CODE_OFF+len(code):#010x} spare={CODE_MAX-len(code)}")
    print(f"YEARS_OFF={oy} ({oy:#x})  CAND_OFF={oc} ({oc:#x})  WAGE_OFF={ow} ({ow:#x})")
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        print("CODE_HEX = (")
        print(format_hex(code))
        print(")")
    elif len(sys.argv) > 1 and sys.argv[1] == "build":
        assert CODE_HEX and CAND_OFF == oc and WAGE_OFF == ow, "offsets/CODE_HEX not populated!"
        assert bytes.fromhex(CODE_HEX) == code, "CODE_HEX mismatch!"
        print(f"ok: {len(code)} bytes of contracts v2 cave code match CODE_HEX (cand=+{oc:#x}, wage=+{ow:#x})")
