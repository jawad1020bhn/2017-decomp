"""MLTransfers v11 extension cave builder (lives inside MOOD_CAVE 0x03fc8900..0x03fc92ff).

Implements real x86-32 runtime support for:
  - bit 0 (0x01) FLAG_PROJECTS:      Real SPORTING_PROJECTS (deterministic FNV-1a selection
                                     of up to PROJECT_COUNT AI clubs from global top
                                     PROJECT_RANK_MAX in TOP_FIVE_LEAGUES, excluding the
                                     user club; +PROJECT_BOOST% ceiling expansion on need).
  - bit 1 (0x02) FLAG_WINTER_PANIC:  Real winter-window panic premium (+WINTER_PANIC_PCT%
                                     ceiling expansion when need is active in WINTER_MONTH).
  - bit 2 (0x04) FLAG_INCOMING_FIT:  Soft transfer-step fit on INCOMING offers for the
                                     user's players (same rule as AI-to-AI MOVE_FIT).
  - bit 3 (0x08) FLAG_OUTGROWN_DISC: Extra ceiling room (+OUTGROWN_DISC_PCT%) for listed
                                     or outgrown players seeking a move.

NOTE: Wonderkid protection is intentionally NOT implemented.
"""
import struct

# ---------------- Fixed addresses inside existing MOOD_CAVE ----------------
MOOD_CAVE = 0x03fc8900
MOOD_CAVE_SIZE = 0xa00
V11_CFG = 0x03fc8b00            # 64 B config header
V11_CFG_SIZE = 64
V11_CACHE = 0x03fc8b40          # 112 B career cache + incoming scratch
V11_CACHE_SIZE = 112
V11_CODE = 0x03fc8bc0           # x86-32 code (max 0x740 = 1856 B)
V11_CODE_END = MOOD_CAVE + MOOD_CAVE_SIZE

# V11_CFG offsets
OFF_FLAGS = 0x00
OFF_PROJ_COUNT = 0x04
OFF_PROJ_BOOST = 0x08
OFF_PROJ_RANK_MAX = 0x0c
OFF_WINTER_PANIC = 0x10
OFF_WINTER_MONTH = 0x14
OFF_INCOMING_FIT_MAX = 0x18
OFF_TOP5_COUNT = 0x1c
OFF_TOP5_IDS = 0x20             # 8 x u16 (16 B: 0x20..0x2f)
OFF_OUTGROWN_DISC = 0x30

# V11_CACHE offsets
C_SEED = V11_CACHE + 0x00
C_COUNT = V11_CACHE + 0x04
C_CLUBS = V11_CACHE + 0x08      # 15 x u32 (0x08..0x43)
C_CANDS = V11_CACHE + 0x44      # scratch during rebuild? No: use stack frame!
C_LAST_MODE = V11_CACHE + 0x44
C_LAST_BUYER = V11_CACHE + 0x48
C_LAST_SELLER = V11_CACHE + 0x4c

# Feature bits
FLAG_PROJECTS = 0x01
FLAG_WINTER_PANIC = 0x02
FLAG_INCOMING_FIT = 0x04
FLAG_OUTGROWN_DISC = 0x08
DEFAULT_FLAGS = 0x0F

# Game / existing MLTransfers addresses (PES2017.exe 1.04 and 1.05; sha256 44b0caaa... and 910993c9...)
MODE_OBJECT = 0x026503e0
CURRENT_CLUB_AT = 0x0251f85c
MONTH_TABLE = 0x0216bb60        # 12 x (month, first_day, last_day)
RANK_TABLE_OFF = 0xcc84cc       # stride 0x10, count at +0xccad6c
RANK_COUNT_OFF = 0xccad6c
COMP_TABLE_OFF = 0x552e80       # stride 0x224, count at +0x5fece8
COMP_COUNT_OFF = 0x5fece8
COMP_STRIDE = 0x224
COMP_TEAMS_OFF = 0x148
DAY_NUM_OFF = 0xc2cbb0          # u16 day 0..364
STRETCH_AT = 0x047d4234
STRENGTH_A_AT = 0x047d424c
STRENGTH_B_AT = 0x047d4250
RANGE_LOW_AT = 0x047d4264
RANGE_TOP_AT = 0x047d426e

# Existing 5/8-byte patch points inside CAVE_2 and INCOMING_CAVE
LIMIT_HOOK_SITE = 0x047d4e54    # 5 bytes: a1 34 42 7d 04  (mov eax, [STRETCH_AT])
INCOMING_SAVE_SITE = 0x047d6625 # 8 bytes: 8b 02 8b 15 5c f8 51 02
INCOMING_HOOK_SITE = 0x047d6740 # 5 bytes: a1 34 42 7d 04  (mov eax, [STRETCH_AT])

DEFAULT_TOP5 = (17, 18, 19, 20, 50)


def cfg_image(flags=DEFAULT_FLAGS, proj_count=5, proj_boost=20, proj_rank_max=15,
              winter_panic=20, winter_month=9, incoming_fit_max=20,
              top5=DEFAULT_TOP5, outgrown_disc=15):
    t5 = list(top5)[:8]
    cnt = len(t5)
    t5 += [0] * (8 - cnt)
    out = struct.pack('<IIIIIIII', flags, proj_count, proj_boost, proj_rank_max,
                      winter_panic, winter_month, incoming_fit_max, cnt)
    out += struct.pack('<8H', *t5)
    out += struct.pack('<IIII', outgrown_disc, 0, 0, 0)
    assert len(out) == V11_CFG_SIZE, len(out)
    return out


def muldiv_sat(x, num, den):
    if den == 0:
        return x
    v = (x * num) // den
    return 0xffffffff if v > 0xffffffff else v


def _is_top5(cid, mode_comp_teams):
    return cid in mode_comp_teams


def compute_projects(user_club, rankings, in_top5, count=5, rank_max=15):
    """Deterministic FNV-1a selection matching v11_ensure_projects()."""
    seed = 0x811c9dc5
    if user_club:
        seed = ((seed ^ (user_club & 0xffffffff)) * 0x01000193) & 0xffffffff
    # rankings: list of (cid, place, pts, level)
    for cid, place, pts, lvl in rankings[:15]:
        seed = ((seed ^ (cid & 0xffffffff)) * 0x01000193) & 0xffffffff
        seed = ((seed ^ (place & 0xffffffff)) * 0x01000193) & 0xffffffff
    # Collect qualifying clubs in ranking order
    qual = []
    for cid, place, pts, lvl in rankings:
        if 1 <= place <= rank_max and cid != 0 and cid != user_club and cid in in_top5:
            if cid not in qual:
                qual.append(cid)
    if len(qual) <= count:
        return seed, qual
    # Deterministic Fisher-Yates shuffle using LCG from seed
    pool = list(qual)
    state = seed if seed != 0 else 1
    out = []
    for i in range(count):
        state = (state * 0x19660d + 0x3c6ef35f) & 0xffffffff
        j = i + ((state >> 8) % (len(pool) - i))
        pool[i], pool[j] = pool[j], pool[i]
        out.append(pool[i])
    return seed, out


def apply_limit_v11(limit, need, month, is_proj, is_outgrown_or_listed,
                    flags=DEFAULT_FLAGS, winter_panic=20, winter_month=9,
                    proj_boost=20, outgrown_disc=15):
    lim = limit & 0xffffffff
    if need:
        if (flags & FLAG_WINTER_PANIC) and winter_month and month == winter_month:
            lim = muldiv_sat(lim, 100 + winter_panic, 100)
        if (flags & FLAG_PROJECTS) and is_proj:
            lim = muldiv_sat(lim, 100 + proj_boost, 100)
    if (flags & FLAG_OUTGROWN_DISC) and is_outgrown_or_listed:
        lim = muldiv_sat(lim, 100 + outgrown_disc, 100)
    return lim


def build_code():
    """Assemble V11_CODE at 0x03fc8bc0; returns (bytes, entry_map)."""
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)

    src = f"""
    // ---- Entry 0: v11_limit_hook (called from CEILING_BYTES at 0x047d4e54) ----
    // Stack/regs match CEILING_BYTES: ebp = CEILING frame, ebx = player record.
    // Replaces: mov eax, dword ptr [0x047d4234] (5 bytes)
    v11_limit_hook:
        pushad
        pushfd
        mov eax, dword ptr [{V11_CFG + OFF_FLAGS:#x}]
        test eax, eax
        jz vl_done
        mov esi, eax                                    // esi = flags

        // mode_data pointer (safe null check)
        mov eax, dword ptr [{MODE_OBJECT:#x}]
        test eax, eax
        jz vl_no_proj
        mov edi, dword ptr [eax + 0x30]                 // edi = mode_data
        test edi, edi
        jz vl_no_proj

        // ensure sporting projects cache when FLAG_PROJECTS is on
        test esi, {FLAG_PROJECTS:#x}
        jz vl_no_proj
        mov edx, dword ptr [{CURRENT_CLUB_AT:#x}]
        mov eax, edi
        call v11_ensure_projects

    vl_no_proj:
        // need = [ebp - 0x1c] | [ebp - 0x10]
        mov ecx, dword ptr [ebp - 0x1c]
        or ecx, dword ptr [ebp - 0x10]
        test ecx, ecx
        jz vl_outgrown

        // FLAG_WINTER_PANIC (0x02)
        test esi, {FLAG_WINTER_PANIC:#x}
        jz vl_chk_proj
        mov eax, dword ptr [{V11_CFG + OFF_WINTER_MONTH:#x}]
        test eax, eax
        jz vl_chk_proj
        mov ecx, dword ptr [ebp - 0x38]
        movzx ecx, byte ptr [ecx - 0x22]                // planning month
        cmp ecx, eax
        jne vl_chk_proj
        mov eax, dword ptr [ebp - 4]
        mov ecx, dword ptr [{V11_CFG + OFF_WINTER_PANIC:#x}]
        add ecx, 0x64
        call v11_pct_sat
        mov dword ptr [ebp - 4], eax

    vl_chk_proj:
        // FLAG_PROJECTS (0x01)
        test esi, {FLAG_PROJECTS:#x}
        jz vl_outgrown
        mov eax, dword ptr [ebp - 0x18]                 // buyer club id
        call v11_is_project
        test eax, eax
        jz vl_outgrown
        mov eax, dword ptr [ebp - 4]
        mov ecx, dword ptr [{V11_CFG + OFF_PROJ_BOOST:#x}]
        add ecx, 0x64
        call v11_pct_sat
        mov dword ptr [ebp - 4], eax

    vl_outgrown:
        // FLAG_OUTGROWN_DISC (0x08): channel == 1 (listed) OR [ebx+0xb8]&0x60000000
        test esi, {FLAG_OUTGROWN_DISC:#x}
        jz vl_done
        mov eax, dword ptr [ebp - 0x30]
        cmp eax, 1
        je vl_disc_apply
        test ebx, ebx
        jz vl_done
        test dword ptr [ebx + 0xb8], 0x60000000
        jz vl_done
    vl_disc_apply:
        mov eax, dword ptr [ebp - 4]
        mov ecx, dword ptr [{V11_CFG + OFF_OUTGROWN_DISC:#x}]
        add ecx, 0x64
        call v11_pct_sat
        mov dword ptr [ebp - 4], eax

    vl_done:
        popfd
        popad
        mov eax, dword ptr [{STRETCH_AT:#x}]
        ret

    // ---- Entry 1: v11_incoming_save (called from INCOMING_BYTES at 0x047d6625) ----
    // Replaces 8 bytes: mov eax, [edx]; mov edx, [0x0251f85c]
    // On entry: eax = mode_data, edx = &buyer_club
    v11_incoming_save:
        mov dword ptr [{C_LAST_MODE:#x}], eax
        mov eax, dword ptr [edx]
        mov dword ptr [{C_LAST_BUYER:#x}], eax
        mov edx, dword ptr [{CURRENT_CLUB_AT:#x}]
        mov dword ptr [{C_LAST_SELLER:#x}], edx
        ret

    // ---- Entry 2: v11_incoming_hook (called from INCOMING_BYTES at 0x047d6740) ----
    // Replaces 5 bytes: mov eax, dword ptr [0x047d4234]
    // Live: esi = limit, edi = need (2 when active), [ebp - 0x6c] = in_ctx
    v11_incoming_hook:
        push eax
        push ebx
        push ecx
        push edx
        push edi
        pushfd
        mov eax, dword ptr [{V11_CFG + OFF_FLAGS:#x}]
        test eax, eax
        jz vi_done
        mov ebx, eax                                    // ebx = flags

        // cache mode_data
        mov eax, dword ptr [{C_LAST_MODE:#x}]
        test eax, eax
        jz vi_done

        // ensure sporting projects cache
        test ebx, {FLAG_PROJECTS:#x}
        jz vi_chk_need
        mov edx, dword ptr [{C_LAST_SELLER:#x}]
        call v11_ensure_projects

    vi_chk_need:
        cmp edi, 2
        jne vi_chk_fit

        // FLAG_WINTER_PANIC on incoming need offer
        test ebx, {FLAG_WINTER_PANIC:#x}
        jz vi_need_proj
        mov eax, dword ptr [{V11_CFG + OFF_WINTER_MONTH:#x}]
        test eax, eax
        jz vi_need_proj
        mov eax, dword ptr [{C_LAST_MODE:#x}]
        call v11_month_of_mode
        cmp eax, dword ptr [{V11_CFG + OFF_WINTER_MONTH:#x}]
        jne vi_need_proj
        mov eax, esi
        mov ecx, dword ptr [{V11_CFG + OFF_WINTER_PANIC:#x}]
        add ecx, 0x64
        call v11_pct_sat
        mov esi, eax

    vi_need_proj:
        // FLAG_PROJECTS on incoming need offer
        test ebx, {FLAG_PROJECTS:#x}
        jz vi_done
        mov eax, dword ptr [{C_LAST_BUYER:#x}]
        call v11_is_project
        test eax, eax
        jz vi_done
        mov eax, esi
        mov ecx, dword ptr [{V11_CFG + OFF_PROJ_BOOST:#x}]
        add ecx, 0x64
        call v11_pct_sat
        mov esi, eax
        jmp vi_done

    vi_chk_fit:
        // FLAG_INCOMING_FIT (0x04): non-need contracted & unlisted offers for user player
        test ebx, {FLAG_INCOMING_FIT:#x}
        jz vi_done
        mov ecx, dword ptr [{V11_CFG + OFF_INCOMING_FIT_MAX:#x}]
        test ecx, ecx
        jz vi_done
        mov ecx, dword ptr [ebp - 0x6c]                 // in_ctx
        test ecx, ecx
        jz vi_done
        cmp dword ptr [ecx + 0x1c], 2                   // contracted & unlisted?
        jne vi_done

        // buyer_xi vs seller_xi using ranking points & STRENGTH[0..1]
        mov eax, dword ptr [{C_LAST_MODE:#x}]
        mov edx, dword ptr [{C_LAST_BUYER:#x}]
        call v11_club_xi                                // eax = buyer_xi (0 if missing)
        test eax, eax
        jz vi_done
        push eax
        mov eax, dword ptr [{C_LAST_MODE:#x}]
        mov edx, dword ptr [{C_LAST_SELLER:#x}]
        call v11_club_xi                                // eax = seller_xi
        pop edx                                         // edx = buyer_xi
        test eax, eax
        jz vi_done

        // tolerance = 4 (conservative, no extra persona pointer dependency)
        add edx, 4
        sub eax, edx                                    // excess gap = seller - (buyer + 4)
        jle vi_done
        imul eax, eax, 5
        mov ecx, dword ptr [{V11_CFG + OFF_INCOMING_FIT_MAX:#x}]
        cmp eax, ecx
        jbe vi_fit_age
        mov eax, ecx
    vi_fit_age:
        // halve penalty for age >= 30 (age byte at [in_ctx + 0x08] if present -> safe read from player [in_ctx])
        mov ecx, dword ptr [ebp - 0x6c]
        mov ecx, dword ptr [ecx]
        test ecx, ecx
        jz vi_fit_draw
        mov ecx, dword ptr [ecx + 0x1c]
        shr ecx, 7
        and ecx, 0x3f
        cmp ecx, 0x1e                                   // 30
        jb vi_fit_draw
        shr eax, 1
    vi_fit_draw:
        test eax, eax
        jz vi_done
        // deterministic draw: hash(buyer, seller, player_id) % 100 < chance
        mov edx, dword ptr [{C_LAST_BUYER:#x}]
        imul edx, edx, 0x9e3779b1
        xor edx, dword ptr [{C_LAST_SELLER:#x}]
        mov ecx, dword ptr [ebp - 0x6c]
        mov ecx, dword ptr [ecx]
        test ecx, ecx
        jz vi_fit_h2
        movzx ecx, word ptr [ecx + 0x2c]
        xor edx, ecx
    vi_fit_h2:
        imul edx, edx, 0x85ebca6b
        shr edx, 0x18
        imul edx, edx, 0x64
        shr edx, 8                                      // 0..99
        cmp edx, eax
        jae vi_done
        // reject cleanly by setting limit esi = 0
        xor esi, esi

    vi_done:
        popfd
        pop edi
        pop edx
        pop ecx
        pop ebx
        pop eax
        mov eax, dword ptr [{STRETCH_AT:#x}]
        ret

    // ---- Helper: eax = muldiv_sat(eax, ecx, 100) ----
    v11_pct_sat:
        push edx
        push edi
        mul ecx
        mov edi, 0x64
        cmp edx, edi
        jae vp_sat
        div edi
        pop edi
        pop edx
        ret
    vp_sat:
        mov eax, 0xffffffff
        pop edi
        pop edx
        ret

    // ---- Helper: eax = month (1..12) from mode_data (eax) ----
    v11_month_of_mode:
        push ebx
        push ecx
        movzx eax, word ptr [eax + {DAY_NUM_OFF:#x}]
        xor ecx, ecx
    vm_loop:
        cmp ecx, 0x0c
        jae vm_zero
        lea ebx, [ecx + ecx * 2]
        lea ebx, [{MONTH_TABLE:#x} + ebx * 4]
        cmp eax, dword ptr [ebx + 4]
        jb vm_next
        cmp eax, dword ptr [ebx + 8]
        ja vm_next
        mov eax, dword ptr [ebx]
        pop ecx
        pop ebx
        ret
    vm_next:
        inc ecx
        jmp vm_loop
    vm_zero:
        xor eax, eax
        pop ecx
        pop ebx
        ret

    // ---- Helper: eax = estimated XI rating for club edx in mode_data eax ----
    v11_club_xi:
        push ebx
        push ecx
        push esi
        mov ecx, dword ptr [eax + {RANK_COUNT_OFF:#x}]
        cmp ecx, 0x28a
        jbe vx_cap
        mov ecx, 0x28a
    vx_cap:
        lea esi, [eax + {RANK_TABLE_OFF:#x}]
        xor ebx, ebx
    vx_loop:
        cmp ebx, ecx
        jae vx_miss
        cmp dword ptr [esi], edx
        je vx_hit
        add esi, 0x10
        inc ebx
        jmp vx_loop
    vx_hit:
        movzx eax, word ptr [esi + 8]                   // points
        imul eax, dword ptr [{STRENGTH_A_AT:#x}]
        add eax, dword ptr [{STRENGTH_B_AT:#x}]
        shr eax, 0x10
        movzx ecx, byte ptr [esi + 0x0e]                // level 0..9
        cmp ecx, 9
        jbe vx_lv
        mov ecx, 9
    vx_lv:
        movzx edx, byte ptr [ecx + {RANGE_LOW_AT:#x}]
        cmp eax, edx
        jge vx_hi
        mov eax, edx
    vx_hi:
        movzx edx, byte ptr [ecx + {RANGE_TOP_AT:#x}]
        cmp eax, edx
        jle vx_ret
        mov eax, edx
    vx_ret:
        pop esi
        pop ecx
        pop ebx
        ret
    vx_miss:
        xor eax, eax
        pop esi
        pop ecx
        pop ebx
        ret

    // ---- Helper: eax = 1 if club eax is in V11_CACHE, else 0 ----
    v11_is_project:
        push ecx
        push edx
        mov ecx, dword ptr [{C_COUNT:#x}]
        cmp ecx, 0x0f
        jbe vip_ok
        mov ecx, 0x0f
    vip_ok:
        xor edx, edx
    vip_loop:
        cmp edx, ecx
        jae vip_no
        cmp dword ptr [{C_CLUBS:#x} + edx * 4], eax
        je vip_yes
        inc edx
        jmp vip_loop
    vip_yes:
        mov eax, 1
        pop edx
        pop ecx
        ret
    vip_no:
        xor eax, eax
        pop edx
        pop ecx
        ret

    // ---- Helper: v11_ensure_projects(eax = mode_data, edx = user_club) ----
    // Computes FNV-1a career hash over (user_club, top 15 ranking entries).
    // On cache miss, gathers up to PROJECT_RANK_MAX qualifying top-5-league AI clubs
    // and selects up to PROJECT_COUNT deterministically via LCG Fisher-Yates.
    v11_ensure_projects:
        push ebp
        mov ebp, esp
        sub esp, 0xd8                                   // [ebp-0xcc..ebp-4]: up to 50 u32 cands + locals
        push ebx
        push esi
        push edi

        mov [ebp - 4], eax                              // mode_data
        mov [ebp - 8], edx                              // user_club

        // FNV-1a seed
        mov edi, 0x811c9dc5
        test edx, edx
        jz vp_h_rank
        xor edi, edx
        imul edi, edi, 0x01000193
    vp_h_rank:
        mov ecx, dword ptr [eax + {RANK_COUNT_OFF:#x}]
        cmp ecx, 0x0f
        jbe vp_h_cap
        mov ecx, 0x0f
    vp_h_cap:
        lea esi, [eax + {RANK_TABLE_OFF:#x}]
        xor ebx, ebx
    vp_h_loop:
        cmp ebx, ecx
        jae vp_h_done
        xor edi, dword ptr [esi]                        // cid
        imul edi, edi, 0x01000193
        xor edi, dword ptr [esi + 4]                    // place
        imul edi, edi, 0x01000193
        add esi, 0x10
        inc ebx
        jmp vp_h_loop
    vp_h_done:
        // cache hit?
        test edi, edi
        jz vp_rebuild
        cmp edi, dword ptr [{C_SEED:#x}]
        je vp_ret

    vp_rebuild:
        mov dword ptr [{C_SEED:#x}], edi
        mov dword ptr [{C_COUNT:#x}], 0
        mov dword ptr [ebp - 0x0c], 0                   // qual_count = 0

        mov eax, [ebp - 4]
        mov ecx, dword ptr [eax + {RANK_COUNT_OFF:#x}]
        cmp ecx, 0x28a
        jbe vp_rcap
        mov ecx, 0x28a
    vp_rcap:
        mov [ebp - 0x10], ecx                           // rank_count
        lea esi, [eax + {RANK_TABLE_OFF:#x}]
        xor ebx, ebx                                    // rank idx
    vp_scan:
        cmp ebx, [ebp - 0x10]
        jae vp_select
        mov ecx, dword ptr [esi + 4]                    // place
        cmp ecx, 1
        jb vp_snext
        cmp ecx, dword ptr [{V11_CFG + OFF_PROJ_RANK_MAX:#x}]
        ja vp_snext
        mov edx, dword ptr [esi]                        // cid
        test edx, edx
        jz vp_snext
        cmp edx, [ebp - 8]                              // exclude user club
        je vp_snext

        // check membership in TOP5 kind==1 competitions
        push ebx
        push esi
        mov eax, [ebp - 4]
        call v11_in_top5
        pop esi
        pop ebx
        test eax, eax
        jz vp_snext

        // dedup against pool [ebp - 0xd8 ..]
        mov edx, dword ptr [esi]
        mov ecx, [ebp - 0x0c]
        xor eax, eax
    vp_dup:
        cmp eax, ecx
        jae vp_add
        cmp dword ptr [ebp - 0xd8 + eax * 4], edx
        je vp_snext
        inc eax
        jmp vp_dup
    vp_add:
        cmp ecx, 0x32                                   // max 50 cands
        jae vp_snext
        mov dword ptr [ebp - 0xd8 + ecx * 4], edx
        inc ecx
        mov [ebp - 0x0c], ecx
    vp_snext:
        add esi, 0x10
        inc ebx
        jmp vp_scan

    vp_select:
        mov ebx, [ebp - 0x0c]                           // qual_count
        mov ecx, dword ptr [{V11_CFG + OFF_PROJ_COUNT:#x}]
        cmp ecx, 0x0f
        jbe vp_cnt_cap
        mov ecx, 0x0f
    vp_cnt_cap:
        cmp ebx, ecx
        jbe vp_copy_all

        // Fisher-Yates shuffle select `ecx` out of `ebx`
        mov esi, edi                                    // state = seed
        test esi, esi
        jnz vp_fy_init
        mov esi, 1
    vp_fy_init:
        xor eax, eax                                    // i = 0
    vp_fy_loop:
        cmp eax, ecx
        jae vp_copy_n
        imul esi, esi, 0x19660d
        add esi, 0x3c6ef35f
        push eax
        push ecx
        mov eax, esi
        shr eax, 8
        mov ecx, ebx
        sub ecx, [esp + 4]                              // len - i
        xor edx, edx
        div ecx                                         // edx = r % (len - i)
        pop ecx
        pop eax
        add edx, eax                                    // j = i + r
        push esi
        mov esi, dword ptr [ebp - 0xd8 + eax * 4]
        mov edi, dword ptr [ebp - 0xd8 + edx * 4]
        mov dword ptr [ebp - 0xd8 + eax * 4], edi
        mov dword ptr [ebp - 0xd8 + edx * 4], esi
        pop esi
        inc eax
        jmp vp_fy_loop

    vp_copy_all:
        mov ecx, ebx
    vp_copy_n:
        mov dword ptr [{C_COUNT:#x}], ecx
        xor eax, eax
    vp_cp_loop:
        cmp eax, ecx
        jae vp_ret
        mov edx, dword ptr [ebp - 0xd8 + eax * 4]
        mov dword ptr [{C_CLUBS:#x} + eax * 4], edx
        inc eax
        jmp vp_cp_loop

    vp_ret:
        pop edi
        pop esi
        pop ebx
        mov esp, ebp
        pop ebp
        ret

    // ---- Helper: eax = 1 if club edx plays in a TOP5 kind==1 competition in mode_data eax ----
    v11_in_top5:
        push ebx
        push ecx
        push esi
        push edi
        mov esi, dword ptr [eax + {COMP_COUNT_OFF:#x}]
        cmp esi, 0x12c                                  // 300
        jbe vt_cap
        mov esi, 0x12c
    vt_cap:
        lea ebx, [eax + {COMP_TABLE_OFF:#x}]
        xor ecx, ecx
    vt_comp:
        cmp ecx, esi
        jae vt_no
        cmp dword ptr [ebx + 0x5c], 1                   // kind == 1 (league)
        jne vt_next
        // match u16 comp_id against TOP5_IDS[0..TOP5_COUNT-1]
        movzx eax, word ptr [ebx]
        push ecx
        xor edi, edi
        mov ecx, dword ptr [{V11_CFG + OFF_TOP5_COUNT:#x}]
        cmp ecx, 8
        jbe vt_idcap
        mov ecx, 8
    vt_idcap:
        cmp edi, ecx
        jae vt_id_no
        cmp ax, word ptr [{V11_CFG + OFF_TOP5_IDS:#x} + edi * 2]
        je vt_id_hit
        inc edi
        jmp vt_idcap
    vt_id_no:
        pop ecx
        jmp vt_next
    vt_id_hit:
        pop ecx
        // scan 24 team slots at +0x148
        xor edi, edi
    vt_team:
        cmp edi, 0x18                                   // 24
        jae vt_next
        mov eax, dword ptr [ebx + {COMP_TEAMS_OFF:#x} + edi * 4]
        cmp eax, edx
        je vt_yes
        inc edi
        jmp vt_team
    vt_next:
        add ebx, {COMP_STRIDE:#x}
        inc ecx
        jmp vt_comp
    vt_yes:
        mov eax, 1
        pop edi
        pop esi
        pop ecx
        pop ebx
        ret
    vt_no:
        xor eax, eax
        pop edi
        pop esi
        pop ecx
        pop ebx
        ret
    """

    enc, _ = ks.asm(src, V11_CODE)
    assert enc is not None, 'keystone failed on transfers_v11'
    blob = bytes(enc)
    assert V11_CODE + len(blob) <= V11_CODE_END, (len(blob), V11_CODE_END - V11_CODE)

    # Disassemble to find exact entry addresses of the three hooks
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    insns = list(md.disasm(blob, V11_CODE))
    # Entry 0 is always at V11_CODE
    limit_hook = V11_CODE
    # Entry 1 starts with: mov dword ptr [C_LAST_MODE], eax
    pat_save = b'\xa3' + struct.pack('<I', C_LAST_MODE)
    incoming_save = V11_CODE + blob.index(pat_save)
    # Entry 2 immediately follows Entry 1's `ret`
    ret_idx = blob.index(b'\xc3', incoming_save - V11_CODE)
    incoming_hook = V11_CODE + ret_idx + 1
    return blob, {
        'limit_hook': limit_hook,
        'incoming_save': incoming_save,
        'incoming_hook': incoming_hook,
    }


def _call_rel32(src, dst):
    return b'\xe8' + struct.pack('<i', dst - (src + 5))


def patches(entries):
    return (
        (LIMIT_HOOK_SITE, _call_rel32(LIMIT_HOOK_SITE, entries['limit_hook'])),
        (INCOMING_SAVE_SITE, _call_rel32(INCOMING_SAVE_SITE, entries['incoming_save']) + b'\x90\x90\x90'),
        (INCOMING_HOOK_SITE, _call_rel32(INCOMING_HOOK_SITE, entries['incoming_hook'])),
    )


if __name__ == '__main__':
    blob, entries = build_code()
    print(f"V11_CODE: 0x{V11_CODE:08x}..0x{V11_CODE + len(blob):08x} ({len(blob)} / {V11_CODE_END - V11_CODE} B, "
          f"{V11_CODE_END - (V11_CODE + len(blob))} B free before MLMoney)")
    for k, v in entries.items():
        print(f"  {k:16s} = 0x{v:08x}")
    for at, data in patches(entries):
        print(f"  patch 0x{at:08x}: {data.hex()}")
