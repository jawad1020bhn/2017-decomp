"""Club reputation / popularity cave v2 for PES 2017 Master League (MLClubRep.lua).

Hooks the entry of fcn_03878855 (club_popularity, cdecl(club_id) -> int32).
All 6 direct callers are byte-identical across 1.04 and 1.05, and MLMoney.lua's
INCOME_W_SITE jumps straight into 0x03878855, so one 5-byte entry jump updates:
  - 0x0319f7bf  Finance screen (text_Revenue_0_value)
  - 0x035f4a5e  Career setup -> mode+0xddf74c
  - 0x0360a8a8  Day begin -> mode+0xddf74c
  - 0x0364a442  Club change (event 24) -> mode+0xddf74c
  - 0x038adeae  season_income (fcn_038ade76, commercial/sponsorship income)
  - 0x038db132  Match attendance (fcn_038daf00, +club_popularity/10 home league)

What v2 adds over v1 (matching MLRanking v2 conventions):
  1. Time-decayed form (FULL_YEARS, default 2; 0 disables decay):
     reads today via fcn_038ae451 onto the stack (stateless, zero scratch slot),
     compares against fixture date [match+0x08] (u16 year, u8 month, u8 day),
     and applies arithmetic right shift by clamp(completed_years - (full_years-1), 0, 16).
  2. Away-win bonus (AWAY_BONUS %, default 15%):
     multiplies positive away-match points by (100 + AWAY_BONUS) / 100.
  3. Knockout round multipliers (KO_R16/QF/SF/FINAL %, default 125/140/160/200):
     reads word [match+0x06] & 0xfff (0x32..0x35) and scales match points.

Layout (verified zero & unreferenced on 1.04 & 1.05, zero overlap with all 15 modules):
    CAVE (cfg, 76 B):    0x03fc7ee4..0x03fc7f30  (.trace RWX hole A, after MLNews 1b)
    ENTRY_ADDR (186 B):  0x03fc7f30..0x03fc8000  (22 B spare)
    FORM_ADDR:           0x03fc9ce4..0x03fc9da0  (188 B budget, .trace RWX tail after SeasonAwards v2)
    WEIGHT_ADDR:         0x047d3f08..0x047d3fa0  (152 B budget, .xcode RWX tail, zero refs)

Self-check: `python3 clubrep_cave.py` prints sizes, addresses, and hex blobs.
"""

import struct
from keystone import KS_ARCH_X86, KS_MODE_32, Ks
try:
    from keystone import KS_ASSEMBLER_SYNTAX_INTEL as _SYNTAX_INTEL
except ImportError:
    from keystone import KS_OPT_SYNTAX_INTEL as _SYNTAX_INTEL

# ------------------------------------------------------------------ layout ---
CAVE = 0x03FC7EE4             # 76 B config block (.trace RWX hole A, after MLNews 1b)
CFG_SIZE = 0x4C               # 19 x u32/i32
ENTRY_ADDR = CAVE + CFG_SIZE  # 0x03fc7f30 (main wrapper + trampoline)
ENTRY_END = 0x03FC8000        # 208 B budget
FORM_ADDR = 0x03FC9CE4        # form loop (.trace RWX tail after SeasonAwards v2 0x03fc9ce3)
FORM_END = 0x03FC9DA0         # 188 B budget
WEIGHT_ADDR = 0x047D3F08      # away/KO/date-decay helper (.xcode RWX tail, zero refs)
WEIGHT_END = 0x047D3FA0       # 152 B budget

# Config offsets (19 x u32/i32 = 0x4C = 76 B)
OFF_ENABLE = 0x00
OFF_BASE_PCT = 0x04
OFF_RANK_CAP = 0x08
OFF_RANK_MULT = 0x0C
OFF_WIN_BONUS = 0x10
OFF_DRAW_BONUS = 0x14
OFF_LOSS_PENALTY = 0x18
OFF_GD_BONUS = 0x1C
OFF_GD_CAP = 0x20
OFF_FORM_CAP = 0x24
OFF_REP_PCT = 0x28
OFF_MIN_REP = 0x2C
OFF_MAX_REP = 0x30
OFF_FULL_YEARS = 0x34         # u32: 0 = no decay, >0 = seasons at full weight
OFF_AWAY_BONUS = 0x38         # u32: extra % for positive away results
OFF_KO_R16 = 0x3C             # u32: round 0x32 multiplier %
OFF_KO_QF = 0x40              # u32: round 0x33 multiplier %
OFF_KO_SF = 0x44              # u32: round 0x34 multiplier %
OFF_KO_FINAL = 0x48           # u32: round 0x35 multiplier %

# Game addresses (identical on 1.04 and 1.05)
SITE = 0x03878855
SITE_BYTES = bytes.fromhex("5589e56aff")   # push ebp; mov ebp, esp; push -1
RESUME = SITE + len(SITE_BYTES)            # 0x0387885a
MODE_OBJ = 0x026503E0
OFF_MODE_DATA = 0x30
OFF_RANK_TABLE = 0xCC84CC
FCN_RANK_REC = 0x031B1C34                  # thiscall(ecx=table, &club_id) -> rec*, ret 4
FCN_TODAY = 0x038AE451                     # cdecl(&packed_date) -> fills u16 y, u8 m, u8 d
OFF_MATCHES = 0x6F154C
MATCH_STRIDE = 0x24C
MATCH_COUNT = 9000
FLAGS_PLAYED = 0x4000                      # bit 14 of word [match+0x06]
HARD_MAX = 0x00FFFFFE                      # fits 24-bit mode+0xddf74c safely

# Default "nextgen" preset (v2)
DEFAULTS = dict(
    enable=1,
    base_pct=100,
    rank_cap=300,
    rank_mult=250,
    win_bonus=1200,
    draw_bonus=300,
    loss_penalty=-600,
    gd_bonus=150,
    gd_cap=4,
    form_cap=40000,
    rep_pct=100,
    min_rep=10000,
    max_rep=500000,
    full_years=2,
    away_bonus=15,
    ko_r16=125,
    ko_qf=140,
    ko_sf=160,
    ko_final=200,
)

# Segment 1 (ENTRY_ADDR): wrapper + trampoline (uses ebp = CAVE).
ENTRY_ASM = """
entry__:
    push dword ptr [esp + 4]
    call tramp__
    add esp, 4
    test eax, eax
    jz ret_raw__
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_ENABLE:X}], 0
    je ret_raw__

    push ebx
    push esi
    push edi
    push ebp
    mov ebp, 0x{CAVE:X}

    mov ecx, dword ptr [0x{MODE_OBJ:X}]
    test ecx, ecx
    jz done_restore__
    mov ebx, dword ptr [ecx + 0x{OFF_MODE_DATA:X}]
    test ebx, ebx
    jz done_restore__

    imul dword ptr [ebp + 0x{OFF_BASE_PCT:X}]
    push 0x64
    pop ecx
    idiv ecx
    mov edi, eax

    lea eax, [esp + 0x14]
    lea ecx, [ebx + 0x{OFF_RANK_TABLE:X}]
    push eax
    call 0x{FCN_RANK_REC:X}
    mov edx, dword ptr [esp + 0x14]
    cmp dword ptr [eax], edx
    jne skip_rank__
    mov ecx, dword ptr [eax + 4]
    test ecx, ecx
    jle skip_rank__
    mov eax, dword ptr [ebp + 0x{OFF_RANK_CAP:X}]
    sub eax, ecx
    jle skip_rank__
    imul eax, dword ptr [ebp + 0x{OFF_RANK_MULT:X}]
    add edi, eax
skip_rank__:

    mov edx, dword ptr [esp + 0x14]
    call 0x{FORM_ADDR:X}
    add edi, eax

    mov eax, edi
    imul dword ptr [ebp + 0x{OFF_REP_PCT:X}]
    push 0x64
    pop ecx
    idiv ecx

    mov ecx, dword ptr [ebp + 0x{OFF_MIN_REP:X}]
    test ecx, ecx
    jge min_nn__
    xor ecx, ecx
min_nn__:
    cmp eax, ecx
    jge min_ok__
    mov eax, ecx
min_ok__:
    mov ecx, dword ptr [ebp + 0x{OFF_MAX_REP:X}]
    cmp ecx, 0x{HARD_MAX:X}
    jbe max_cap_ok__
    mov ecx, 0x{HARD_MAX:X}
max_cap_ok__:
    cmp eax, ecx
    jle done_restore__
    mov eax, ecx

done_restore__:
    pop ebp
    pop edi
    pop esi
    pop ebx
ret_raw__:
    ret

tramp__:
    push ebp
    mov ebp, esp
    push -1
    jmp 0x{RESUME:X}
"""

# Segment 2 (FORM_ADDR): fixture loop (ebx=mode_data, edx=club_id, ebp=CAVE).
# Keeps today's packed date in [esp] (4-byte stack slot, 0 when FULL_YEARS==0).
# Calls WEIGHT_ADDR with: eax=pts, esi=match, ebx=is_away(0/1), edx=today, ebp=CAVE
#   -> returns eax=weighted/decayed pts; preserves ecx, edx, esi, edi, ebp.
FORM_ASM = """
calc_form__:
    xor eax, eax
    or eax, dword ptr [ebp + 0x{OFF_WIN_BONUS:X}]
    or eax, dword ptr [ebp + 0x{OFF_DRAW_BONUS:X}]
    or eax, dword ptr [ebp + 0x{OFF_LOSS_PENALTY:X}]
    or eax, dword ptr [ebp + 0x{OFF_GD_BONUS:X}]
    jz f_ret__

    push ebx
    push esi
    push edi
    push 0
    cmp dword ptr [ebp + 0x{OFF_FULL_YEARS:X}], 0
    je today_ok__
    push edx
    lea eax, [esp + 4]
    push eax
    call 0x{FCN_TODAY:X}
    pop eax
    pop edx
today_ok__:
    mov edi, edx
    xor ecx, ecx
    lea esi, [ebx + 0x{OFF_MATCHES:X}]
    lea ebx, [esi + 0x{MATCH_END:X}]
mloop__:
    cmp esi, ebx
    jae mloop_done__
    test word ptr [esi + 6], 0x{FLAGS_PLAYED:X}
    jz mnext__
    movzx eax, byte ptr [esi + 0x14]
    movzx edx, byte ptr [esi + 0x17]
    push ebx
    xor ebx, ebx
    cmp dword ptr [esi + 0x0c], edi
    je side_ok__
    cmp dword ptr [esi + 0x10], edi
    jne side_skip__
    xchg eax, edx
    inc ebx
side_ok__:
    sub eax, edx
    push eax
    jg res_win__
    je res_draw__
    mov eax, dword ptr [ebp + 0x{OFF_LOSS_PENALTY:X}]
    jmp res_got__
res_win__:
    mov eax, dword ptr [ebp + 0x{OFF_WIN_BONUS:X}]
    jmp res_got__
res_draw__:
    mov eax, dword ptr [ebp + 0x{OFF_DRAW_BONUS:X}]
res_got__:
    pop edx
    push ecx
    mov ecx, dword ptr [ebp + 0x{OFF_GD_CAP:X}]
    cmp edx, ecx
    jle gd_hi_ok__
    mov edx, ecx
gd_hi_ok__:
    neg ecx
    cmp edx, ecx
    jge gd_lo_ok__
    mov edx, ecx
gd_lo_ok__:
    pop ecx
    imul edx, dword ptr [ebp + 0x{OFF_GD_BONUS:X}]
    add eax, edx
    mov edx, dword ptr [esp + 4]
    call 0x{WEIGHT_ADDR:X}
    add ecx, eax
side_skip__:
    pop ebx
mnext__:
    add esi, 0x{MATCH_STRIDE:X}
    jmp mloop__

mloop_done__:
    pop eax
    mov eax, dword ptr [ebp + 0x{OFF_FORM_CAP:X}]
    test eax, eax
    jz f_unclamped__
    cmp ecx, eax
    jle f_hi_ok__
    mov ecx, eax
f_hi_ok__:
    neg eax
    cmp ecx, eax
    jge f_unclamped__
    mov ecx, eax
f_unclamped__:
    xchg eax, ecx
    pop edi
    pop esi
    pop ebx
f_ret__:
    ret
"""

# Segment 3 (WEIGHT_ADDR): applies away-win bonus, KO multiplier, and time decay.
# In:  eax=pts, ebx=is_away(0/1), edx=today_packed, esi=match, ebp=CAVE
# Out: eax=weighted/decayed pts (preserves ecx, esi, edi, ebp)
WEIGHT_ASM = """
apply_weight__:
    push ecx
    push edx
    test ebx, ebx
    jz chk_ko__
    test eax, eax
    jle chk_ko__
    mov ecx, dword ptr [ebp + 0x{OFF_AWAY_BONUS:X}]
    test ecx, ecx
    jz chk_ko__
    add ecx, 0x64
    imul ecx
    push 0x64
    pop ecx
    idiv ecx
chk_ko__:
    movzx ecx, word ptr [esi + 6]
    and ecx, 0xfff
    sub ecx, 0x32
    cmp ecx, 3
    ja chk_decay__
    mov ecx, dword ptr [ebp + ecx * 4 + 0x{OFF_KO_R16:X}]
    cmp ecx, 0x64
    je chk_decay__
    imul ecx
    push 0x64
    pop ecx
    idiv ecx
chk_decay__:
    pop edx
    cmp dword ptr [ebp + 0x{OFF_FULL_YEARS:X}], 0
    je w_done__
    push eax
    movzx eax, word ptr [esi + 8]
    test eax, eax
    jz w_no_decay__
    movzx ecx, dx
    test ecx, ecx
    jz w_no_decay__
    sub ecx, eax
    mov eax, edx
    shr eax, 0x10
    cmp al, byte ptr [esi + 0x0a]
    jb w_dec_yr__
    ja w_yr_ok__
    cmp ah, byte ptr [esi + 0x0b]
    jae w_yr_ok__
w_dec_yr__:
    dec ecx
w_yr_ok__:
    mov eax, dword ptr [ebp + 0x{OFF_FULL_YEARS:X}]
    dec eax
    sub ecx, eax
    test ecx, ecx
    jle w_no_decay__
    cmp ecx, 0x10
    jle w_sh_ok__
    mov cl, 0x10
w_sh_ok__:
    pop eax
    sar eax, cl
    pop ecx
    ret
w_no_decay__:
    pop eax
w_done__:
    pop ecx
    ret
"""


def _asm(text, addr):
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    ks.syntax = _SYNTAX_INTEL
    enc, _ = ks.asm(text, addr)
    return bytes(enc)


def _vars():
    return dict(
        CAVE=CAVE,
        FORM_ADDR=FORM_ADDR,
        WEIGHT_ADDR=WEIGHT_ADDR,
        OFF_ENABLE=OFF_ENABLE,
        OFF_BASE_PCT=OFF_BASE_PCT,
        OFF_RANK_CAP=OFF_RANK_CAP,
        OFF_RANK_MULT=OFF_RANK_MULT,
        OFF_WIN_BONUS=OFF_WIN_BONUS,
        OFF_DRAW_BONUS=OFF_DRAW_BONUS,
        OFF_LOSS_PENALTY=OFF_LOSS_PENALTY,
        OFF_GD_BONUS=OFF_GD_BONUS,
        OFF_GD_CAP=OFF_GD_CAP,
        OFF_FORM_CAP=OFF_FORM_CAP,
        OFF_REP_PCT=OFF_REP_PCT,
        OFF_MIN_REP=OFF_MIN_REP,
        OFF_MAX_REP=OFF_MAX_REP,
        OFF_FULL_YEARS=OFF_FULL_YEARS,
        OFF_AWAY_BONUS=OFF_AWAY_BONUS,
        OFF_KO_R16=OFF_KO_R16,
        MODE_OBJ=MODE_OBJ,
        OFF_MODE_DATA=OFF_MODE_DATA,
        OFF_RANK_TABLE=OFF_RANK_TABLE,
        FCN_RANK_REC=FCN_RANK_REC,
        FCN_TODAY=FCN_TODAY,
        OFF_MATCHES=OFF_MATCHES,
        MATCH_STRIDE=MATCH_STRIDE,
        MATCH_END=MATCH_STRIDE * MATCH_COUNT,
        FLAGS_PLAYED=FLAGS_PLAYED,
        HARD_MAX=HARD_MAX,
        RESUME=RESUME,
    )


def assemble():
    v = _vars()
    entry = _asm(ENTRY_ASM.format(**v), ENTRY_ADDR)
    form = _asm(FORM_ASM.format(**v), FORM_ADDR)
    weight = _asm(WEIGHT_ASM.format(**v), WEIGHT_ADDR)
    assert ENTRY_ADDR + len(entry) <= ENTRY_END, (
        f"entry overflows ENTRY_END: {len(entry)} > {ENTRY_END - ENTRY_ADDR}"
    )
    assert FORM_ADDR + len(form) <= FORM_END, (
        f"form overflows FORM_END: {len(form)} > {FORM_END - FORM_ADDR}"
    )
    assert WEIGHT_ADDR + len(weight) <= WEIGHT_END, (
        f"weight overflows WEIGHT_END: {len(weight)} > {WEIGHT_END - WEIGHT_ADDR}"
    )
    return entry, form, weight


def patch_bytes(entry_addr=ENTRY_ADDR):
    rel = (entry_addr - (SITE + 5)) & 0xFFFFFFFF
    return b"\xe9" + struct.pack("<I", rel)


def pack_config(**overrides):
    cfg = dict(DEFAULTS)
    cfg.update(overrides)
    return struct.pack(
        "<IIIIiiiiIIIIIIIIIII",
        cfg["enable"],
        cfg["base_pct"],
        cfg["rank_cap"],
        cfg["rank_mult"],
        cfg["win_bonus"],
        cfg["draw_bonus"],
        cfg["loss_penalty"],
        cfg["gd_bonus"],
        cfg["gd_cap"],
        cfg["form_cap"],
        cfg["rep_pct"],
        cfg["min_rep"],
        cfg["max_rep"],
        cfg["full_years"],
        cfg["away_bonus"],
        cfg["ko_r16"],
        cfg["ko_qf"],
        cfg["ko_sf"],
        cfg["ko_final"],
    )


def _cdiv(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def ref_rep(vanilla_rep, place, matches, today=(2027, 6, 28), **overrides):
    """Exact integer reference matching the v2 cave assembly.

    matches: list of tuples (gf, ga) OR (gf, ga, is_away, rnd, (y, m, d))
    """
    cfg = dict(DEFAULTS)
    cfg.update(overrides)
    if vanilla_rep == 0 or cfg["enable"] == 0:
        return vanilla_rep

    rep = _cdiv(vanilla_rep * cfg["base_pct"], 100)
    if place is not None and 0 < place < cfg["rank_cap"]:
        rep += (cfg["rank_cap"] - place) * cfg["rank_mult"]

    if any((cfg["win_bonus"], cfg["draw_bonus"], cfg["loss_penalty"], cfg["gd_bonus"])):
        form = 0
        ty, tm, td = today if today else (0, 0, 0)
        ko_map = {
            0x32: cfg["ko_r16"],
            0x33: cfg["ko_qf"],
            0x34: cfg["ko_sf"],
            0x35: cfg["ko_final"],
        }
        for item in matches:
            if len(item) == 2:
                gf, ga = item
                is_away, rnd, mdate = False, 0, (0, 0, 0)
            else:
                gf, ga, is_away, rnd, mdate = item
            raw_diff = gf - ga
            if raw_diff > 0:
                res = cfg["win_bonus"]
            elif raw_diff == 0:
                res = cfg["draw_bonus"]
            else:
                res = cfg["loss_penalty"]
            diff = raw_diff
            if diff > cfg["gd_cap"]:
                diff = cfg["gd_cap"]
            elif diff < -cfg["gd_cap"]:
                diff = -cfg["gd_cap"]
            pts = res + diff * cfg["gd_bonus"]
            if is_away and pts > 0 and cfg["away_bonus"] > 0:
                pts = _cdiv(pts * (100 + cfg["away_bonus"]), 100)
            ko_pct = ko_map.get(rnd & 0xFFF, 100)
            if ko_pct != 100:
                pts = _cdiv(pts * ko_pct, 100)
            my, mm, md = mdate
            if cfg["full_years"] > 0 and my > 0 and ty > 0:
                yrs = ty - my
                if (tm, td) < (mm, md):
                    yrs -= 1
                shift = yrs - (cfg["full_years"] - 1)
                if shift > 0:
                    if shift > 16:
                        shift = 16
                    pts = pts >> shift  # arithmetic shift (sar)
            form += pts
        if cfg["form_cap"] > 0:
            if form > cfg["form_cap"]:
                form = cfg["form_cap"]
            elif form < -cfg["form_cap"]:
                form = -cfg["form_cap"]
        rep += form

    rep = _cdiv(rep * cfg["rep_pct"], 100)
    lo = max(0, cfg["min_rep"])
    hi = min(cfg["max_rep"], HARD_MAX)
    if rep < lo:
        rep = lo
    if rep > hi:
        rep = hi
    return rep


if __name__ == "__main__":
    entry, form, weight = assemble()
    pb = patch_bytes()
    print(f"CAVE (cfg):  {CAVE:#010x}..{CAVE + CFG_SIZE:#010x} ({CFG_SIZE} B)")
    print(f"ENTRY_ADDR:  {ENTRY_ADDR:#010x}..{ENTRY_ADDR + len(entry):#010x} ({len(entry)} B, {ENTRY_END - (ENTRY_ADDR + len(entry))} B spare)")
    print(f"FORM_ADDR:   {FORM_ADDR:#010x}..{FORM_ADDR + len(form):#010x} ({len(form)} B, {FORM_END - (FORM_ADDR + len(form))} B spare)")
    print(f"WEIGHT_ADDR: {WEIGHT_ADDR:#010x}..{WEIGHT_ADDR + len(weight):#010x} ({len(weight)} B, {WEIGHT_END - (WEIGHT_ADDR + len(weight))} B spare)")
    print(f"PATCH @ {SITE:#010x}: {pb.hex()}  (replaces {SITE_BYTES.hex()})")
    for label, blob in (("ENTRY_HEX", entry), ("FORM_HEX", form), ("WEIGHT_HEX", weight)):
        hx = blob.hex()
        print(f"{label} ({len(blob)} B):")
        for i in range(0, len(hx), 64):
            print(f'    "{hx[i:i+64]}"' + (" .." if i + 64 < len(hx) else ""))
