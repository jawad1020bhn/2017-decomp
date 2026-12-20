"""Master League contracts overhaul cave generator for PES 2017 (MLContracts.lua).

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

Memory cave: 0x02606000 in the .code zero tail (right after MLYouth.lua at
0x02605000..0x02605499; leaves 0x02604000 free for relocating NoFoulReplay.lua).
"""
import struct
import sys

CAVE = 0x029FFA00             # .idata page-tail padding (past vsz 0x029ffa00)
CFG_SIZE = 0x40
CODE_OFF = 0x40

FCN_MODE_OBJ   = 0x0381c0e5   # () -> obj; [obj+0x30] = mode_data
FCN_MODE_SEL   = 0x03808865   # () -> selector
FCN_MODE_KIND  = 0x038093f1   # __thiscall(ecx=selector) -> 12=ML, 13=BAL
FCN_PLAYER_REC = 0x03822835   # __thiscall(ecx=mode, id_lo, id_hi) ret 8
FCN_MAX_YEARS  = 0x03887f5d   # __cdecl(&player) -> max contract years
FCN_IN_DEAL    = 0x03662383   # __thiscall(ecx=mode+0xccb80c, &player) ret 4
FCN_GET_DEAL   = 0x03120721   # __thiscall(ecx=mode+0xccb80c, &player) ret 4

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

OFF_MODE_DATA = 0x30
OFF_DEALS     = 0xccb80c
MODE_ML       = 0x0c

FLAG_YEARS = 1 << 0
FLAG_CAND  = 1 << 1
FLAG_WAGE  = 1 << 2
ALL_FLAGS  = FLAG_YEARS | FLAG_CAND | FLAG_WAGE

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
    reserved=0,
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
    ("reserved",         "I"),
)


def pack_cfg(**overrides):
    c = dict(DEFAULT_CFG)
    c.update(overrides)
    out = struct.pack("<" + "".join(t for _, t in CFG_FIELDS), *(c[k] for k, _ in CFG_FIELDS))
    assert len(out) == CFG_SIZE
    return out


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def deal_years_model(vanilla_yr, age, val, max_yr, mode_kind, cfg=None):
    c = dict(DEFAULT_CFG)
    if cfg:
        c.update(cfg)
    if not c["enable"] or not (c["flags"] & FLAG_YEARS) or mode_kind != MODE_ML:
        return vanilla_yr
    y = vanilla_yr
    if age <= c["youth_age"]:
        if y < c["youth_min_yr"]:
            y = c["youth_min_yr"]
        if val >= c["star_val"] and y < 4:
            y = 4
    elif age <= c["prime_age"]:
        if y < c["prime_min_yr"]:
            y = c["prime_min_yr"]
        if val >= c["star_val"] and y < 4:
            y = 4
    elif age < c["vet_age"]:
        if y > 3:
            y = 3
    elif age <= 32:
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


def wage_ask_model(vanilla_ask, age, val, mode_kind, cfg=None):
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
    if age >= c["vet_age"] and vet_disc > 0:
        w = (w * (100 - vet_disc)) // 100
    loy_disc = clamp(c["loyalty_disc_pct"], 0, 50)
    if val >= c["loyalty_val"] and loy_disc > 0:
        w = (w * (100 - loy_disc)) // 100
    return max(1, w)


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
    mov     esi, eax                ; esi = vanilla_yr
    mov     ebx, [esp + 16]         ; &player (3 pushes + ret = 16)

    cmp     dword ptr [{CAVE + 0x00:#x}], 0
    je      y_ret
    test    dword ptr [{CAVE + 0x04:#x}], {FLAG_YEARS}
    jz      y_ret
    test    ebx, ebx
    je      y_ret

    call    {FCN_MODE_SEL:#x}
    mov     ecx, eax
    call    {FCN_MODE_KIND:#x}
    cmp     eax, {MODE_ML}
    jne     y_ret

    call    {FCN_MODE_OBJ:#x}
    test    eax, eax
    je      y_ret
    mov     ecx, [eax + {OFF_MODE_DATA:#x}]
    test    ecx, ecx
    je      y_ret

    push    dword ptr [ebx + 4]
    push    dword ptr [ebx]
    call    {FCN_PLAYER_REC:#x}
    test    eax, eax
    je      y_ret
    mov     edi, eax                ; edi = player_rec

    mov     eax, [edi + 0x1c]
    shr     eax, 7
    and     eax, 0x3f               ; eax = age
    mov     edx, [edi + 0xb4]
    shr     edx, 23
    and     edx, 0x7f               ; edx = val

    cmp     eax, dword ptr [{CAVE + 0x08:#x}]   ; youth_age
    ja      y_chk_prime
    mov     ecx, dword ptr [{CAVE + 0x0c:#x}]   ; youth_min_yr
    cmp     esi, ecx
    jge     y_yth_star
    mov     esi, ecx
y_yth_star:
    cmp     edx, dword ptr [{CAVE + 0x18:#x}]   ; star_val
    jb      y_clamp_max
    cmp     esi, 4
    jge     y_clamp_max
    mov     esi, 4
    jmp     y_clamp_max

y_chk_prime:
    cmp     eax, dword ptr [{CAVE + 0x10:#x}]   ; prime_age
    ja      y_chk_vet
    mov     ecx, dword ptr [{CAVE + 0x14:#x}]   ; prime_min_yr
    cmp     esi, ecx
    jge     y_prm_star
    mov     esi, ecx
y_prm_star:
    cmp     edx, dword ptr [{CAVE + 0x18:#x}]   ; star_val
    jb      y_clamp_max
    cmp     esi, 4
    jge     y_clamp_max
    mov     esi, 4
    jmp     y_clamp_max

y_chk_vet:
    cmp     eax, dword ptr [{CAVE + 0x1c:#x}]   ; vet_age
    jae     y_is_vet
    cmp     esi, 3
    jle     y_clamp_max
    mov     esi, 3
    jmp     y_clamp_max

y_is_vet:
    cmp     eax, 32
    ja      y_is_33
    mov     ecx, dword ptr [{CAVE + 0x20:#x}]   ; vet_max_yr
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
    pop     edi
    pop     esi
    pop     ebx
    ret

cand_entry:
    push    ebx
    push    esi
    push    edi
    mov     ebx, [esp + 16]         ; &player (3 pushes + ret = 16)
    push    ebx
    call    {FCN_RENEW_CAND:#x}     ; stdcall ret 4
    test    al, al
    jnz     c_yes

    cmp     dword ptr [{CAVE + 0x00:#x}], 0
    je      c_no
    test    dword ptr [{CAVE + 0x04:#x}], {FLAG_CAND}
    jz      c_no
    test    ebx, ebx
    je      c_no

    call    {FCN_MODE_SEL:#x}
    mov     ecx, eax
    call    {FCN_MODE_KIND:#x}
    cmp     eax, {MODE_ML}
    jne     c_no

    call    {FCN_MODE_OBJ:#x}
    test    eax, eax
    je      c_no
    mov     esi, [eax + {OFF_MODE_DATA:#x}]
    test    esi, esi
    je      c_no

    push    dword ptr [ebx + 4]
    push    dword ptr [ebx]
    mov     ecx, esi
    call    {FCN_PLAYER_REC:#x}
    test    eax, eax
    je      c_no
    mov     edi, eax                ; edi = player_rec

    mov     eax, [edi + 0xb4]
    test    eax, 0x80000000         ; retiring at season end?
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
    and     eax, 0x3f               ; age
    mov     edx, [edi + 0xb4]
    shr     edx, 23
    and     edx, 0x7f               ; val
    mov     ecx, dword ptr [{CAVE + 0x24:#x}]   ; renew_min_val
    cmp     eax, dword ptr [{CAVE + 0x08:#x}]   ; youth_age
    ja      c_cmp
    mov     ecx, dword ptr [{CAVE + 0x28:#x}]   ; renew_youth_val
c_cmp:
    cmp     edx, ecx
    jae     c_yes

c_no:
    xor     eax, eax
    pop     edi
    pop     esi
    pop     ebx
    ret     4

c_yes:
    mov     eax, 1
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
    mov     esi, eax                ; esi = vanilla_ask
    mov     ebx, [esp + 16]         ; &player

    test    esi, esi
    je      w_ret
    cmp     dword ptr [{CAVE + 0x00:#x}], 0
    je      w_ret
    test    dword ptr [{CAVE + 0x04:#x}], {FLAG_WAGE}
    jz      w_ret
    test    ebx, ebx
    je      w_ret

    call    {FCN_MODE_SEL:#x}
    mov     ecx, eax
    call    {FCN_MODE_KIND:#x}
    cmp     eax, {MODE_ML}
    jne     w_ret

    call    {FCN_MODE_OBJ:#x}
    test    eax, eax
    je      w_ret
    mov     ecx, [eax + {OFF_MODE_DATA:#x}]
    test    ecx, ecx
    je      w_ret

    push    dword ptr [ebx + 4]
    push    dword ptr [ebx]
    call    {FCN_PLAYER_REC:#x}
    test    eax, eax
    je      w_ret
    mov     edi, eax

    mov     ebx, [edi + 0xb4]
    shr     ebx, 23
    and     ebx, 0x7f               ; ebx = val
    mov     edi, [edi + 0x1c]
    shr     edi, 7
    and     edi, 0x3f               ; edi = age

    ; Cap low-value demand spike: w = w * (200 + min(60-val, 2*cap_pct)) / (200 + 60-val)
    mov     ecx, dword ptr [{CAVE + 0x2c:#x}]   ; wage_cap_pct
    cmp     ecx, 30
    jbe     w_cap_ok
    mov     ecx, 30
w_cap_ok:
    cmp     ebx, 60
    jae     w_vet
    cmp     ecx, 30
    jae     w_vet
    mov     eax, 60
    sub     eax, ebx                ; diff = 60 - val
    lea     edx, [ecx*2]            ; 2 * cap_pct
    cmp     edx, eax
    jae     w_vet
    add     edx, 200                ; des_num
    lea     ecx, [eax + 200]        ; van_num
    mov     eax, esi
    push    edx
    mul     edx                     ; edx:eax = w * des_num (64-bit safe)
    add     esp, 4
    div     ecx                     ; eax = quotient
    mov     esi, eax

w_vet:
    mov     ecx, dword ptr [{CAVE + 0x30:#x}]   ; vet_disc_pct
    cmp     ecx, 50
    jbe     w_vd_ok
    mov     ecx, 50
w_vd_ok:
    cmp     edi, dword ptr [{CAVE + 0x1c:#x}]   ; vet_age
    jb      w_loy
    test    ecx, ecx
    jz      w_loy
    mov     edx, 100
    sub     edx, ecx
    mov     eax, esi
    mul     edx
    mov     ecx, 100
    div     ecx
    mov     esi, eax

w_loy:
    mov     ecx, dword ptr [{CAVE + 0x38:#x}]   ; loyalty_disc_pct
    cmp     ecx, 50
    jbe     w_ld_ok
    mov     ecx, 50
w_ld_ok:
    cmp     ebx, dword ptr [{CAVE + 0x34:#x}]   ; loyalty_val
    jb      w_floor
    test    ecx, ecx
    jz      w_floor
    mov     edx, 100
    sub     edx, ecx
    mov     eax, esi
    mul     edx
    mov     ecx, 100
    div     ecx
    mov     esi, eax

w_floor:
    cmp     esi, 1
    jae     w_ret
    mov     esi, 1

w_ret:
    mov     eax, esi
    pop     edi
    pop     esi
    pop     ebx
    ret
"""


def _strip_comments(asm_text):
    return "\n".join(line.split(";", 1)[0] for line in asm_text.splitlines())


def assemble_with_offsets():
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    enc, _ = ks.asm(_strip_comments(ASM), CAVE + CODE_OFF)
    code = bytes(enc)

    # Compute exact offsets of cand_entry and wage_entry by assembling prefixes
    # using ks.sym_resolver? Simpler: match exact prologue/split markers via label-less prefix length
    p_cand = ASM.index("\ncand_entry:") + 1
    p_wage = ASM.index("\nwage_entry:") + 1

    # Actually resolve exact bytes using Keystone with dummy trailing labels kept
    def offset_of(marker_name):
        ks2 = Ks(KS_ARCH_X86, KS_MODE_32)
        src = _strip_comments(ASM)
        lines = src.splitlines()
        for i, l in enumerate(lines):
            if l.strip() == marker_name + ":":
                sub = "\n".join(lines[:i])
                e, _ = ks2.asm(sub, CAVE + CODE_OFF)
                return len(bytes(e))
        raise RuntimeError(marker_name)

    off_years = 0
    off_cand = offset_of("cand_entry")
    off_wage = offset_of("wage_entry")
    assert off_cand > 0 and off_wage > off_cand and off_wage < len(code)
    return code, (off_years, off_cand, off_wage)


def assemble():
    return assemble_with_offsets()[0]


def format_hex(data, width=64):
    h = data.hex()
    return "\n".join(f'    "{h[i:i+width]}"' for i in range(0, len(h), width))


# Filled in by `contracts_cave.py dump`; MLContracts.lua ships the same bytes.
CAND_OFF = 0x13d
WAGE_OFF = 0x22f
CODE_HEX = (
    "ff74240cff74240cff74240ce86da7e80083c40c53565789c68b5c2410833d00"
    "fa9f02000f840d010000f70504fa9f02010000000f84fd00000085db0f84f500"
    "0000e8de8de00089c1e86399e00083f80c0f85e0000000e849c6e10085c00f84"
    "d30000008b483085c90f84c8000000ff7304ff33e87c2de20085c00f84b60000"
    "0089c78b471cc1e80783e03f8b97b4000000c1ea1783e27f3b0508fa9f027720"
    "8b0d0cfa9f0239ce7d0289ce3b1518fa9f02726083fe047d5bbe04000000eb54"
    "3b0510fa9f0277208b0d14fa9f0239ce7d0289ce3b1518fa9f02723883fe047d"
    "33be04000000eb2c3b051cfa9f02730c83fe037e1fbe03000000eb1883f82077"
    "0e8b0d20fa9f0239ce7e0989ceeb05be0100000053e80384e80083c40483f801"
    "7d05b80100000039c67e0289c683fe017d05be0100000089f05f5e5bc3535657"
    "8b5c241053e84928c60084c00f85d2000000833d00fa9f02000f84bd000000f7"
    "0504fa9f02020000000f84ad00000085db0f84a5000000e8a98ce00089c1e82e"
    "98e00083f80c0f8590000000e814c5e10085c00f84830000008b703085f6747c"
    "ff7304ff3389f1e8492ce20085c0746c89c78b87b4000000a900000080755d53"
    "8d8e0cb8cc00e87827c60084c07420538d8e0cb8cc00e8060b720085c074108b"
    "501483e20f83fa09743283fa0a742d8b471cc1e80783e03f8b97b4000000c1ea"
    "1783e27f8b0d24fa9f023b0508fa9f0277068b0d28fa9f0239ca730831c05f5e"
    "5bc20400b8010000005f5e5bc20400ff742404e8b2d1ea0083c40453565789c6"
    "8b5c241085f60f8429010000833d00fa9f02000f841c010000f70504fa9f0204"
    "0000000f840c01000085db0f8404010000e8af8be00089c1e83497e00083f80c"
    "0f85ef000000e81ac4e10085c00f84e20000008b483085c90f84d7000000ff73"
    "04ff33e84d2be20085c00f84c500000089c78b9fb4000000c1eb1783e37f8b7f"
    "1cc1ef0783e73f8b0d2cfa9f0283f91e7605b91e00000083fb3c732f83f91e73"
    "2ab83c00000029d88d144d0000000039c2731881c2c80000008d88c800000089"
    "f052f7e283c404f7f189c68b0d30fa9f0283f9327605b9320000003b3d1cfa9f"
    "02721885c97414ba6400000029ca89f0f7e2b964000000f7f189c68b0d38fa9f"
    "0283f9327605b9320000003b1d34fa9f02721885c97414ba6400000029ca89f0"
    "f7e2b964000000f7f189c683fe017305be0100000089f05f5e5bc3"
)


if __name__ == "__main__":
    code, (oy, oc, ow) = assemble_with_offsets()
    print(f"CAVE={CAVE:#010x} CODE={CAVE+CODE_OFF:#010x} len={len(code)} end={CAVE+CODE_OFF+len(code):#010x}")
    print(f"YEARS_OFF={oy} ({oy:#x})  CAND_OFF={oc} ({oc:#x})  WAGE_OFF={ow} ({ow:#x})")
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        print("CODE_HEX = (")
        print(format_hex(code))
        print(")")
    elif len(sys.argv) > 1 and sys.argv[1] == "build":
        assert CODE_HEX and CAND_OFF == oc and WAGE_OFF == ow, "offsets/CODE_HEX not populated!"
        assert bytes.fromhex(CODE_HEX) == code, "CODE_HEX mismatch!"
        print(f"ok: {len(code)} bytes of contracts cave code match CODE_HEX (cand=+{oc:#x}, wage=+{ow:#x})")
