/*
 * pes17_expander_dll.c — 100% True Native PES 2017 Engine Integration
 * (Unified League Expander + Official 36-Team UEFA Champions League New Format)
 *
 * ZERO D3D9 overlay. ZERO GDI32. ZERO hotkeys. ZERO modder UI.
 * Links ONLY kernel32 + user32!
 *
 * Key safety invariants:
 *   - Verifies exact v1.04 MenuModeCmnStandingsMenu vtable pointers before hooking.
 *   - Removes duplicate/dangling CALENDAR slots & duplicate (cid=3, home, away) pairs.
 *   - Adopts existing >=100 cid=3 matches across save/reload instead of re-injecting.
 *   - Auto-retires stock UCL group stage (600..607) both on sync and if spawned late.
 *   - Warns if pes17_swiss.asi/.dll is loaded alongside (conflicts on comp #3).
 *   - Installs a lightweight VEH crash logger (pes17_expander_crash.log) with breadcrumbs.
 */

#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "expander_core.h"

/* Verified PES 2017 v1.04 runtime offsets (MASTER_LEAGUE.md + decomp + ML00000013) */
#define ADDR_MODE_OBJECT_PTR      0x026503e0u
#define MD_OFF_TEAMS              0x481be0u
#define MD_TEAM_STRIDE            0x520u
#define MD_TEAM_NAME_OFF          0x4Au
#define MD_TEAM_MAX               654u
#define MD_OFF_COMPS              0x552e80u
#define MD_COMP_STRIDE            0x224u
#define MD_COMP_MAX               300u
#define MD_OFF_COMP_COUNT         0x5fece8u
#define MD_OFF_MATCH_DAYS         0x632e6cu
#define MD_MATCH_DAY_STRIDE       0x208u
#define MD_MATCH_DAY_MAX          1500u
#define MD_MAX_ENTRIES_PER_MD     16u
#define MD_OFF_MATCHES            0x6f154cu
#define MD_MATCH_STRIDE           0x24cu
#define MD_MATCH_MAX              9000u
#define MD_OFF_CALENDAR           0xbfd52cu
#define MD_CAL_STRIDE             0x214u
#define MD_CAL_DAYS               365u
#define MD_CAL_MAX_MATCHES        200u
#define MD_OFF_TODAY_DAY          0xc2cbb0u
#define MD_OFF_TODAY_YEAR         0xc2cbb2u
#define MD_OFF_STANDINGS          0xc2cbb8u
#define MD_STANDINGS_STRIDE       0x84cu
#define MD_STANDINGS_ENTRIES_OFF  0x34u
#define MD_STANDINGS_PREV_OFF     0x1b4u
#define MD_STANDINGS_COUNT_OFF    0x844u
#define MD_STANDINGS_UNK_OFF      0x848u
#define MD_STANDINGS_MAX_TEAMS    32u
#define MD_OFF_RANKING            0xcc84ccu
#define MD_OFF_RANK_COUNT         0xccad6cu
#define MD_RANK_STRIDE            0x10u
#define MD_RANK_MAX               499u

#define CID_UCL_GS                3u
#define CID_UCL_GROUP_A           600u
#define CID_UCL_GROUP_H           607u

/* Verified menu::MenuModeCmnStandingsMenu vtable (classes.tsv.xz + 032.c.xz) */
#define ADDR_VTABLE_STANDINGS     0x01fe62b4u
#define VT_IDX_DTOR               3
#define VT_IDX_ON_ENTER           27
#define VT_IDX_DRAW_ROW           37
#define EXPECT_DTOR_ADDR          0x0323a7d0u
#define EXPECT_ON_ENTER_ADDR      0x0323a885u
#define EXPECT_DRAW_ROW_ADDR      0x0323a5bcu

/* Verified process::LeagueCreation vtable (classes.tsv.xz + 037.c.xz) */
/* Inspired by FL27's generator-time schedule hook, using a 100% pure 32-bit vtable swap! */
#define ADDR_VTABLE_LEAGUE_CREATE 0x02138c00u
#define VT_LC_IDX_DTOR            0
#define VT_LC_IDX_BUILD           1
#define EXPECT_LC_DTOR_ADDR       0x0376f475u
#define EXPECT_LC_BUILD_ADDR      0x037741b4u

typedef void *(__fastcall *StandingsDtorFn)(void *self, void *edx_unused, int flags);
typedef void  (__fastcall *StandingsOnEnterFn)(void *self, void *edx_unused);
typedef void  (__fastcall *StandingsDrawRowFn)(void *self, void *edx_unused, void *row_widget, int row_idx);
typedef uint32_t (__fastcall *LeagueCreateBuildFn)(void *self, void *edx_unused, uint32_t comp_id);

typedef struct {
    int      enabled;
    int      comp_id;
    int      format;        /* EXP_FMT_ROUND_ROBIN, EXP_FMT_SWISS, EXP_FMT_UEFA_SWISS */
    int      teams;
    int      legs;
    int      rounds;
    int      auto_sync;
    int      uefa_playoffs;
    uint32_t seed;
    char     state_path[MAX_PATH];
} ExpIni;

static ExpIni              g_ini;
static ExpState            g_state;
static CRITICAL_SECTION    g_lock;
static int                 g_lock_ready = 0;
static volatile LONG       g_running    = 0;
static volatile LONG       g_synced     = 0;
static uintptr_t           g_last_md    = 0;
static char                g_last_wait[160];
static volatile const char *g_last_step = "init";
static HANDLE              g_thread     = NULL;
static FILE               *g_log_fp     = NULL;
static char                g_base_dir[MAX_PATH];
static PVOID               g_veh_handle = NULL;
static int                 g_crash_logged = 0;

static int                 g_vt_hooked  = 0;
static StandingsDtorFn     g_orig_dtor     = NULL;
static StandingsOnEnterFn  g_orig_on_enter = NULL;
static StandingsDrawRowFn  g_orig_draw_row = NULL;

static int                  g_lc_hooked    = 0;
static LeagueCreateBuildFn  g_orig_lc_build = NULL;

static void exp_log(const char *fmt, ...) {
    if (!g_log_fp) return;
    SYSTEMTIME st;
    GetLocalTime(&st);
    fprintf(g_log_fp, "[%02u:%02u:%02u] ", st.wHour, st.wMinute, st.wSecond);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log_fp, fmt, ap);
    va_end(ap);
    fputc('\n', g_log_fp);
    fflush(g_log_fp);
}

static void exp_log_once(const char *fmt, ...) {
    char buf[160];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (strcmp(buf, g_last_wait) != 0) {
        strncpy(g_last_wait, buf, sizeof(g_last_wait) - 1);
        g_last_wait[sizeof(g_last_wait) - 1] = '\0';
        exp_log("%s", buf);
    }
}

static LONG CALLBACK exp_veh_handler(EXCEPTION_POINTERS *ep) {
    if (!ep || !ep->ExceptionRecord || !ep->ContextRecord) return EXCEPTION_CONTINUE_SEARCH;
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    if (code != EXCEPTION_ACCESS_VIOLATION && code != EXCEPTION_ILLEGAL_INSTRUCTION &&
        code != EXCEPTION_STACK_OVERFLOW && code != EXCEPTION_INT_DIVIDE_BY_ZERO) {
        return EXCEPTION_CONTINUE_SEARCH;
    }
    if (g_crash_logged) return EXCEPTION_CONTINUE_SEARCH;
    g_crash_logged = 1;

    char cpath[MAX_PATH];
    snprintf(cpath, sizeof(cpath), "%s\\pes17_expander_crash.log", g_base_dir);
    FILE *fp = fopen(cpath, "a");
    if (fp) {
        CONTEXT *c = ep->ContextRecord;
        DWORD fault = (ep->ExceptionRecord->NumberParameters >= 2) ? (DWORD)ep->ExceptionRecord->ExceptionInformation[1] : 0;
        fprintf(fp, "=== CRASH code=0x%08lx eip=0x%08lx fault=0x%08lx step=%s ===\n",
                (unsigned long)code, (unsigned long)c->Eip, (unsigned long)fault,
                g_last_step ? g_last_step : "?");
        fprintf(fp, "eax=%08lx ebx=%08lx ecx=%08lx edx=%08lx esi=%08lx edi=%08lx esp=%08lx ebp=%08lx\n",
                (unsigned long)c->Eax, (unsigned long)c->Ebx, (unsigned long)c->Ecx, (unsigned long)c->Edx,
                (unsigned long)c->Esi, (unsigned long)c->Edi, (unsigned long)c->Esp, (unsigned long)c->Ebp);
        fclose(fp);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

static int eq_ci(const char *a, const char *b) {
    while (*a && *b) {
        unsigned char ca = (unsigned char)*a++;
        unsigned char cb = (unsigned char)*b++;
        if (ca >= 'A' && ca <= 'Z') ca = (unsigned char)(ca + ('a' - 'A'));
        if (cb >= 'A' && cb <= 'Z') cb = (unsigned char)(cb + ('a' - 'A'));
        if (ca != cb) return 0;
    }
    return (*a == '\0' && *b == '\0');
}

static int safe_read_u32(uintptr_t addr, uint32_t *out) {
    if (!addr || IsBadReadPtr((const void *)addr, 4)) return 0;
    *out = *(const volatile uint32_t *)addr;
    return 1;
}

static int safe_read_u16(uintptr_t addr, uint16_t *out) {
    if (!addr || IsBadReadPtr((const void *)addr, 2)) return 0;
    *out = *(const volatile uint16_t *)addr;
    return 1;
}

static int safe_write_ok(uintptr_t addr, size_t len) {
    return (addr != 0 && !IsBadWritePtr((void *)addr, len));
}

static uintptr_t get_ml_mode_data(void) {
    uint32_t obj = 0, md = 0;
    if (!safe_read_u32(ADDR_MODE_OBJECT_PTR, &obj) || !obj) return 0;
    if (!safe_read_u32((uintptr_t)obj + 0x30u, &md) || !md) return 0;
    return (uintptr_t)md;
}

static uintptr_t find_comp_ptr(uintptr_t md, uint16_t comp_id) {
    uint32_t cnt = 0;
    if (!safe_read_u32(md + MD_OFF_COMP_COUNT, &cnt) || cnt > MD_COMP_MAX) cnt = MD_COMP_MAX;
    for (uint32_t i = 0; i < cnt; ++i) {
        uintptr_t p = md + MD_OFF_COMPS + i * MD_COMP_STRIDE;
        uint16_t cid = 0;
        if (safe_read_u16(p, &cid) && cid == comp_id) return p;
    }
    return 0;
}

static uintptr_t find_standings_ptr(uintptr_t md, uint16_t comp_id) {
    for (uint32_t i = 0; i < MD_COMP_MAX; ++i) {
        uintptr_t p = md + MD_OFF_STANDINGS + i * MD_STANDINGS_STRIDE;
        uint16_t cid = 0;
        if (safe_read_u16(p, &cid) && cid == comp_id) return p;
    }
    return 0;
}

static void read_club_name(uintptr_t md, uint32_t idx, char out[EXP_NAME_LEN]) {
    snprintf(out, EXP_NAME_LEN, "CLB%03u", idx);
    if (idx >= MD_TEAM_MAX) return;
    uintptr_t tp = md + MD_OFF_TEAMS + idx * MD_TEAM_STRIDE + MD_TEAM_NAME_OFF;
    if (IsBadReadPtr((const void *)tp, EXP_NAME_LEN)) return;
    char tmp[EXP_NAME_LEN];
    int len = 0;
    for (int i = 0; i < EXP_NAME_LEN - 1; ++i) {
        unsigned char c = ((const uint8_t *)tp)[i];
        if (c == 0) break;
        if (c < 0x20 || c > 0x7e) { len = 0; break; }
        tmp[len++] = (char)c;
    }
    if (len >= 2) {
        tmp[len] = '\0';
        memcpy(out, tmp, (size_t)len + 1);
    }
}

static void pack_standing_entry(const ExpState *st, uint32_t rank_0, uint32_t *out_tid, uint32_t *out_w1, uint32_t *out_w2) {
    const ExpStanding *s = &st->standings[rank_0];
    uint32_t tid = (s->team_idx < EXP_MAX_TEAMS) ? st->teams[s->team_idx].team_id : 0u;
    uint32_t rk  = (rank_0 + 1u) & 0x3Fu;
    uint32_t pts = ((uint32_t)s->pts)   & 0xFFu;
    uint32_t w   = ((uint32_t)s->won)   & 0x3Fu;
    uint32_t l   = ((uint32_t)s->lost)  & 0x3Fu;
    uint32_t d   = ((uint32_t)s->drawn) & 0x3Fu;
    uint32_t gf  = ((uint32_t)s->gf)    & 0xFFFu;
    uint32_t ga  = ((uint32_t)s->ga)    & 0xFFFu;
    *out_tid = tid;
    *out_w1  = rk | (pts << 6) | (w << 14) | (l << 20) | (d << 26);
    *out_w2  = gf | (ga << 12);
}

static void write_native_standings(uintptr_t md, const ExpState *st) {
    uintptr_t sp = find_standings_ptr(md, st->cfg.comp_id);
    if (!sp || !safe_write_ok(sp, MD_STANDINGS_STRIDE)) return;

    uint32_t n = st->cfg.num_teams;
    if (n > MD_STANDINGS_MAX_TEAMS) n = MD_STANDINGS_MAX_TEAMS;

    memcpy((void *)(sp + MD_STANDINGS_PREV_OFF),
           (const void *)(sp + MD_STANDINGS_ENTRIES_OFF),
           MD_STANDINGS_MAX_TEAMS * 12u);
    memset((void *)(sp + MD_STANDINGS_ENTRIES_OFF), 0, MD_STANDINGS_MAX_TEAMS * 12u);

    for (uint32_t r = 0; r < n; ++r) {
        uint32_t tid = 0, w1 = 0, w2 = 0;
        pack_standing_entry(st, r, &tid, &w1, &w2);
        uintptr_t ep = sp + MD_STANDINGS_ENTRIES_OFF + r * 12u;
        *(uint32_t *)(ep + 0u) = tid;
        *(uint32_t *)(ep + 4u) = w1;
        *(uint32_t *)(ep + 8u) = w2;
    }

    *(uint32_t *)(sp + MD_STANDINGS_COUNT_OFF) = n;
    *(uint32_t *)(sp + MD_STANDINGS_UNK_OFF)   = n;
}

static void clear_md_slot(uintptr_t mdp) {
    memset((void *)mdp, 0, MD_MATCH_DAY_STRIDE);
    for (uint32_t e = 0; e < MD_MAX_ENTRIES_PER_MD; ++e) {
        uintptr_t ep = mdp + 4u + e * 0x20u;
        *(uint16_t *)(ep + 0x08u) = 0xFFFFu;
        *(uint16_t *)(ep + 0x0Au) = 0xFFFFu;
        for (int z = 0; z < 4; ++z) *(uint32_t *)(ep + 0x10u + z * 4u) = 0x07F7FFFFu;
    }
}

/* Strip duplicate CALENDAR slots (BOTH same-day AND cross-day for cid=3!),
 * dangling slots, and duplicate (cid=3, home, away) fixtures! */
static void deduplicate_ucl_and_calendar(uintptr_t md) {
    static const int mstart[12] = { 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334 };
    uint32_t seen_pairs = 0, rm_pair_slots = 0, rm_cal_dups = 0, rm_cross_day = 0, rm_dangling = 0;
    uint32_t pair_h[256], pair_a[256];
    uint16_t pair_slot[256];
    uint8_t  rm_mask[MD_MATCH_MAX];
    uint8_t  ucl_seen[MD_MATCH_MAX];
    int16_t  ucl_canon_day[MD_MATCH_MAX];
    memset(rm_mask, 0, sizeof(rm_mask));
    memset(ucl_seen, 0, sizeof(ucl_seen));
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) ucl_canon_day[i] = -1;

    /* 1) Deduplicate unplayed cid=3 matches sharing the exact same (home_id, away_id) pair,
     *    and record each surviving cid=3 match's authoritative calendar day! */
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0, flg = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        safe_read_u16(mp + 6u, &flg);
        if (mcid != CID_UCL_GS) continue;
        uint32_t h = *(const uint32_t *)(mp + 0x0Cu);
        uint32_t a = *(const uint32_t *)(mp + 0x10u);
        int dup = 0;
        for (uint32_t p = 0; p < seen_pairs; ++p) {
            if ((pair_h[p] == h && pair_a[p] == a) || (pair_h[p] == a && pair_a[p] == h)) { dup = 1; break; }
        }
        if (dup && !(flg & (1u << 14))) {
            rm_mask[i] = 1;
            if (safe_write_ok(mp, 0x20u)) {
                *(uint16_t *)(mp + 0x00u) = 0xFFFFu;
                *(uint16_t *)(mp + 0x04u) = 0;
                *(uint16_t *)(mp + 0x06u) = 0;
                rm_pair_slots++;
            }
        } else {
            uint8_t mm = *(const uint8_t *)(mp + 0x0Au);
            uint8_t dd = *(const uint8_t *)(mp + 0x0Bu);
            if (mm >= 1u && mm <= 12u && dd >= 1u && dd <= 31u) {
                int cd = mstart[mm - 1] + (int)(dd - 1);
                if (cd >= 0 && cd < (int)MD_CAL_DAYS) ucl_canon_day[i] = (int16_t)cd;
            }
            if (!dup && seen_pairs < 256u) {
                pair_h[seen_pairs] = h;
                pair_a[seen_pairs] = a;
                pair_slot[seen_pairs] = slot;
                seen_pairs++;
            }
        }
    }

    /* 2) Remove duplicate (same-day AND cross-day for cid=3), dangling, or retired slots */
    for (uint32_t d = 0; d < MD_CAL_DAYS; ++d) {
        uintptr_t dp = md + MD_OFF_CALENDAR + d * MD_CAL_STRIDE;
        uint16_t cnt = 0;
        if (!safe_read_u16(dp + 0x190u, &cnt) || cnt == 0 || cnt > MD_CAL_MAX_MATCHES) continue;
        int16_t *slots = (int16_t *)dp;
        uint16_t keep = 0;
        for (uint16_t k = 0; k < cnt; ++k) {
            int16_t s = slots[k];
            if (s < 0 || s >= (int16_t)MD_MATCH_MAX || rm_mask[s]) { rm_dangling++; continue; }
            uintptr_t mp = md + MD_OFF_MATCHES + (uint32_t)s * MD_MATCH_STRIDE;
            uint16_t mslot = 0xFFFFu, mcid = 0;
            if (!safe_read_u16(mp, &mslot) || mslot == 0xFFFFu) {
                rm_dangling++;
                continue;
            }
            safe_read_u16(mp + 4u, &mcid);
            /* For cid=3, drop any stray entry on a non-canonical day or second occurrence across days */
            if (mcid == CID_UCL_GS) {
                if (ucl_canon_day[s] >= 0 && (int)d != (int)ucl_canon_day[s]) {
                    rm_cross_day++;
                    continue;
                }
                if (ucl_seen[s]) {
                    rm_cal_dups++;
                    continue;
                }
                ucl_seen[s] = 1;
            }
            int dup_s = 0;
            for (uint16_t j = 0; j < keep; ++j) {
                if (slots[j] == s) { dup_s = 1; break; }
            }
            if (dup_s) { rm_cal_dups++; continue; }
            slots[keep++] = s;
        }
        if (keep != cnt && safe_write_ok(dp, MD_CAL_STRIDE)) {
            for (uint16_t k = keep; k < cnt; ++k) slots[k] = -1;
            *(uint16_t *)(dp + 0x190u) = keep;
        }
    }

    if (rm_pair_slots || rm_cal_dups || rm_cross_day || rm_dangling) {
        exp_log("dedup cleanup: rm_ucl_dup_pairs=%u rm_cal_dup_slots=%u rm_cross_day=%u rm_dangling=%u",
                rm_pair_slots, rm_cal_dups, rm_cross_day, rm_dangling);
    }
    (void)pair_slot;
}

static uint32_t count_comp_matches(uintptr_t md, uint16_t cid) {
    uint32_t cnt = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        if (mcid == cid) cnt++;
    }
    return cnt;
}

static void retire_late_stock_ucl_groups(uintptr_t md) {
    uint8_t rm[MD_MATCH_MAX];
    memset(rm, 0, sizeof(rm));
    uint32_t retired = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0, flg = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        safe_read_u16(mp + 6u, &flg);
        if (mcid >= CID_UCL_GROUP_A && mcid <= CID_UCL_GROUP_H && !(flg & (1u << 14))) {
            rm[i] = 1;
            if (safe_write_ok(mp, 0x20u)) {
                *(uint16_t *)(mp + 0x00u) = 0xFFFFu;
                *(uint16_t *)(mp + 0x04u) = 0;
                *(uint16_t *)(mp + 0x06u) = 0;
                retired++;
            }
        }
    }
    if (!retired) return;
    for (uint32_t d = 0; d < MD_CAL_DAYS; ++d) {
        uintptr_t dp = md + MD_OFF_CALENDAR + d * MD_CAL_STRIDE;
        uint16_t cnt = 0;
        if (!safe_read_u16(dp + 0x190u, &cnt) || cnt == 0 || cnt > MD_CAL_MAX_MATCHES) continue;
        int16_t *slots = (int16_t *)dp;
        uint16_t keep = 0;
        for (uint16_t k = 0; k < cnt; ++k) {
            int16_t s = slots[k];
            if (s >= 0 && s < (int16_t)MD_MATCH_MAX && rm[s]) continue;
            slots[keep++] = s;
        }
        if (keep != cnt && safe_write_ok(dp, MD_CAL_STRIDE)) {
            for (uint16_t k = keep; k < cnt; ++k) slots[k] = -1;
            *(uint16_t *)(dp + 0x190u) = keep;
        }
    }
    for (uint32_t m = 0; m < MD_MATCH_DAY_MAX; ++m) {
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + m * MD_MATCH_DAY_STRIDE;
        uint16_t mcid = 0;
        if (safe_read_u16(mdp, &mcid) && mcid >= CID_UCL_GROUP_A && mcid <= CID_UCL_GROUP_H &&
            safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) {
            clear_md_slot(mdp);
        }
    }
    for (uint32_t i = 0; i < MD_COMP_MAX; ++i) {
        uintptr_t gcp = md + MD_OFF_COMPS + i * MD_COMP_STRIDE;
        uint16_t gcid = 0;
        if (safe_read_u16(gcp, &gcid) && gcid >= CID_UCL_GROUP_A && gcid <= CID_UCL_GROUP_H &&
            safe_write_ok(gcp, MD_COMP_STRIDE)) {
            for (uint32_t k = 0; k < 58u; ++k) *(uint32_t *)(gcp + 0x60u + k * 4u) = 0xFFFFFFFFu;
            *(uint32_t *)(gcp + 0x214u) &= ~(0x3Fu << 19);
        }
    }
    exp_log("retired %u late-spawned stock UCL group (600..607) fixtures", retired);
}

static uint32_t normalize_assoc_cid(uint16_t dom_cid) {
    /* Unify PES 2017 1st & 2nd tiers so e.g. Championship never draws Premier League */
    switch (dom_cid) {
        case 79u: return 17u; /* ENG: Championship -> Premier League */
        case 82u: return 18u; /* ITA: Serie B -> Serie A */
        case 80u: return 19u; /* ESP: Segunda -> LaLiga */
        case 81u: return 20u; /* FRA: Ligue 2 -> Ligue 1 */
        default:  return (uint32_t)dom_cid;
    }
}

/* Build team_idx -> domestic association map by scanning all league comps (fmt==1, 10..24 clubs) */
static void build_dom_assoc_map(uintptr_t md, uint32_t out_assoc[MD_TEAM_MAX]) {
    memset(out_assoc, 0, MD_TEAM_MAX * sizeof(uint32_t));
    uint32_t cnt = 0;
    if (!safe_read_u32(md + MD_OFF_COMP_COUNT, &cnt) || cnt > MD_COMP_MAX) cnt = MD_COMP_MAX;
    for (uint32_t i = 0; i < cnt; ++i) {
        uintptr_t cp = md + MD_OFF_COMPS + i * MD_COMP_STRIDE;
        uint16_t cid = 0;
        uint32_t fmt = 0, f21c = 0;
        if (!safe_read_u16(cp, &cid) || cid == 0 || cid == 0xFFFFu) continue;
        if (!safe_read_u32(cp + 0x5Cu, &fmt) || fmt != 1u) continue;
        if (!safe_read_u32(cp + 0x21Cu, &f21c)) continue;
        uint32_t nt = (f21c >> 16) & 0x7Fu;
        if (nt < 10u || nt > 24u) continue;
        uint32_t assoc = normalize_assoc_cid(cid);
        for (uint32_t k = 0; k < nt; ++k) {
            uint32_t pid = 0;
            if (!safe_read_u32(cp + 0x148u + k * 4u, &pid) || pid == 0 || pid == 0xFFFFFFFFu) continue;
            uint32_t idx = pid & 0x3FFFu;
            if (idx < MD_TEAM_MAX && out_assoc[idx] == 0u) out_assoc[idx] = assoc;
        }
    }
}

static uint32_t assoc_for_team(const uint32_t assoc_map[MD_TEAM_MAX], uint32_t team_id) {
    uint32_t idx = team_id & 0x3FFFu;
    if (idx < MD_TEAM_MAX && assoc_map[idx] != 0u) return assoc_map[idx];
    /* Rest-of-Europe club with no domestic league in ML: unique key so no false collision */
    return 0x80000000u | idx;
}

/* Validate an existing cid=3 UEFA League Phase save against ALL UEFA + schedule invariants:
 *   Returns 0 ONLY if 144 matches, 0 dups, 16 unique MDs, 0 same/adj-day conflicts,
 *   0 same-association matches, and <=2 opponents from any single other association! */
static int validate_existing_uefa_save(uintptr_t md, uint32_t *out_cnt, uint32_t *out_same_assoc,
                                       uint32_t *out_over_two, uint32_t *out_dups, uint32_t *out_bad_md) {
    uint32_t assoc_map[MD_TEAM_MAX];
    build_dom_assoc_map(md, assoc_map);

    uint32_t cnt = 0, dups = 0, same_assoc = 0, over_two = 0, bad_md = 0, adj_conflict = 0;
    uint32_t mh[256], ma[256], mday[256];
    uint32_t club_ids[64];
    uint32_t club_opps[64][16];
    uint8_t  club_on[64];
    int16_t  club_days[64][16];
    uint8_t  club_dn[64];
    int      n_clubs = 0;
    memset(club_on, 0, sizeof(club_on));
    memset(club_dn, 0, sizeof(club_dn));

    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        if (mcid != CID_UCL_GS) continue;
        if (cnt >= 256u) { cnt++; continue; }
        uint32_t h = *(const uint32_t *)(mp + 0x0Cu);
        uint32_t a = *(const uint32_t *)(mp + 0x10u);
        uint8_t mm = *(const uint8_t *)(mp + 0x0Au);
        uint8_t dd = *(const uint8_t *)(mp + 0x0Bu);
        static const int mstart[12] = { 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334 };
        int day_num = (mm >= 1 && mm <= 12) ? (mstart[mm - 1] + (int)(dd - 1)) : -1;

        for (uint32_t p = 0; p < cnt; ++p) {
            if ((mh[p] == h && ma[p] == a) || (mh[p] == a && ma[p] == h)) { dups++; break; }
        }
        mh[cnt] = h; ma[cnt] = a; mday[cnt] = (uint32_t)(day_num < 0 ? 999 : day_num);
        cnt++;

        uint32_t ah = assoc_for_team(assoc_map, h);
        uint32_t aa = assoc_for_team(assoc_map, a);
        if (ah == aa) same_assoc++;

        /* Track opponents and dates per club */
        uint32_t pair_t[2] = { h, a };
        uint32_t pair_oa[2] = { aa, ah };
        for (int side = 0; side < 2; ++side) {
            int ci = -1;
            for (int c = 0; c < n_clubs; ++c) if (club_ids[c] == pair_t[side]) { ci = c; break; }
            if (ci < 0 && n_clubs < 64) { ci = n_clubs++; club_ids[ci] = pair_t[side]; }
            if (ci >= 0) {
                if (club_on[ci] < 16u) club_opps[ci][club_on[ci]++] = pair_oa[side];
                if (day_num >= 0) {
                    for (uint8_t j = 0; j < club_dn[ci]; ++j) {
                        int diff = day_num - (int)club_days[ci][j];
                        if (diff < 0) diff = -diff;
                        if (diff <= 2) adj_conflict++;
                    }
                    if (club_dn[ci] < 16u) club_days[ci][club_dn[ci]++] = (int16_t)day_num;
                }
            }
        }
    }
    (void)mday;

    for (int c = 0; c < n_clubs; ++c) {
        for (uint8_t j = 0; j < club_on[c]; ++j) {
            int same = 0;
            for (uint8_t k = 0; k < club_on[c]; ++k)
                if (club_opps[c][k] == club_opps[c][j]) same++;
            if (same > 2) { over_two++; break; }
        }
    }

    /* Check COMP #3 MATCH_DAY count & uniqueness */
    uintptr_t cp = find_comp_ptr(md, CID_UCL_GS);
    uint32_t seen_md_mask = 0;
    uint32_t n_mds = 0;
    if (cp) {
        uint32_t f214 = 0;
        safe_read_u32(cp + 0x214u, &f214);
        n_mds = (f214 >> 19) & 0x3Fu;
        if (n_mds != 16u) bad_md++;
        for (uint32_t k = 0; k < n_mds && k < 58u; ++k) {
            uint32_t md_idx = 0;
            safe_read_u32(cp + 0x60u + k * 4u, &md_idx);
            if (md_idx >= MD_MATCH_DAY_MAX) { bad_md++; continue; }
            uint16_t md_num_sh = 0;
            safe_read_u16(md + MD_OFF_MATCH_DAYS + md_idx * MD_MATCH_DAY_STRIDE + 0x206u, &md_num_sh);
            uint32_t md_num = (md_num_sh >> 10) & 0x3Fu;
            if (md_num < 32u) {
                if (seen_md_mask & (1u << md_num)) bad_md++;
                seen_md_mask |= (1u << md_num);
            }
        }
    } else {
        bad_md++;
    }

    if (out_cnt) *out_cnt = cnt;
    if (out_same_assoc) *out_same_assoc = same_assoc;
    if (out_over_two) *out_over_two = over_two;
    if (out_dups) *out_dups = dups;
    if (out_bad_md) *out_bad_md = bad_md + adj_conflict;
    return (cnt == EXP_UEFA_FIXTURES && dups == 0 && same_assoc == 0 &&
            over_two == 0 && bad_md == 0 && adj_conflict == 0) ? 0 : 1;
}

static int collect_uefa_36(uintptr_t md, ExpState *st) {
    uintptr_t cp = find_comp_ptr(md, CID_UCL_GS);
    if (!cp) {
        exp_log_once("waiting: UCL comp #3 not loaded yet");
        return 0;
    }

    uint32_t assoc_map[MD_TEAM_MAX];
    build_dom_assoc_map(md, assoc_map);

    uint32_t f21c = 0;
    safe_read_u32(cp + 0x21Cu, &f21c);
    uint32_t n_real = (f21c >> 16) & 0x7Fu;
    if (n_real > 32u) n_real = 32u;
    if (n_real < 24u) {
        exp_log_once("waiting: UCL comp #3 has %u/32 clubs (ML initializing)", n_real);
        return 0;
    }

    uint8_t used[16384];
    memset(used, 0, sizeof(used));
    int count = 0;
    for (uint32_t i = 0; i < n_real && count < EXP_UEFA_TEAMS; ++i) {
        uint32_t pid = 0;
        if (!safe_read_u32(cp + 0x148u + i * 4u, &pid) || pid == 0 || pid == 0xFFFFFFFFu) continue;
        uint32_t idx = pid & 0x3FFFu;
        if (idx >= 16384u || used[idx]) continue;
        used[idx] = 1;
        st->teams[count].team_id  = pid;
        st->teams[count].pot      = (uint8_t)(count / 9);
        st->teams[count].assoc_id = assoc_for_team(assoc_map, pid);
        read_club_name(md, idx, st->teams[count].name);
        count++;
    }
    int from_c3 = count;

    uint32_t rcnt = 0;
    safe_read_u32(md + MD_OFF_RANK_COUNT, &rcnt);
    if (rcnt > MD_RANK_MAX) rcnt = MD_RANK_MAX;
    for (uint32_t i = 0; i < rcnt && count < EXP_UEFA_TEAMS; ++i) {
        uintptr_t rp = md + MD_OFF_RANKING + i * MD_RANK_STRIDE;
        uint32_t pid = 0;
        if (!safe_read_u32(rp, &pid) || pid == 0 || pid == 0xFFFFFFFFu) continue;
        uint32_t idx = pid & 0x3FFFu;
        if (idx >= 16384u || used[idx]) continue;
        used[idx] = 1;
        st->teams[count].team_id  = pid;
        st->teams[count].pot      = 3;
        st->teams[count].assoc_id = assoc_for_team(assoc_map, pid);
        read_club_name(md, idx, st->teams[count].name);
        count++;
    }

    if (count != EXP_UEFA_TEAMS) {
        exp_log_once("waiting: UCL clubs=%d/36 (comp3=%d/%u, rank_cnt=%u)", count, from_c3, n_real, rcnt);
        return 0;
    }
    g_last_wait[0] = '\0';
    return 1;
}

static void load_real_teams_from_ml(uintptr_t md, ExpState *st) {
    uintptr_t cp = find_comp_ptr(md, st->cfg.comp_id);
    if (!cp) return;
    uint32_t f21c = 0;
    safe_read_u32(cp + 0x21Cu, &f21c);
    int n_real = (int)((f21c >> 16) & 0x7Fu);
    for (int i = 0; i < st->cfg.num_teams && i < EXP_MAX_TEAMS; ++i) {
        uint32_t tid = 0;
        if (i < n_real && safe_read_u32(cp + 0x148u + (uint32_t)i * 4u, &tid) && tid != 0) {
            st->teams[i].team_id = tid;
            read_club_name(md, tid & 0x3FFFu, st->teams[i].name);
        }
    }
}

static void read_calendar_day_load(uintptr_t md, uint16_t out_load[EXP_MAX_DAYS]) {
    memset(out_load, 0, EXP_MAX_DAYS * sizeof(uint16_t));
    for (uint32_t d = 0; d < MD_CAL_DAYS; ++d) {
        uint16_t cnt = 0;
        if (safe_read_u16(md + MD_OFF_CALENDAR + d * MD_CAL_STRIDE + 0x190u, &cnt) && cnt <= MD_CAL_MAX_MATCHES) {
            out_load[d] = cnt;
        }
    }
}

static int sync_native_5_tables(uintptr_t md, ExpState *st) {
    g_last_step = "sync_native_5_tables";
    const int is_uefa = (st->cfg.format == EXP_FMT_UEFA_SWISS);
    const uint16_t cid = is_uefa ? CID_UCL_GS : st->cfg.comp_id;
    st->cfg.comp_id = cid;

    uintptr_t cp = find_comp_ptr(md, cid);
    if (!cp || !safe_write_ok(cp, MD_COMP_STRIDE)) {
        exp_log_once("waiting: comp #%u not found or read-only", cid);
        return -1;
    }

    uint16_t year = 2024;
    safe_read_u16(md + MD_OFF_TODAY_YEAR, &year);
    st->cfg.start_year = (year > 2000) ? year : 2024;

    if (is_uefa) {
        /* Validate existing cid=3 save against ALL UEFA rules (144 matches, 0 dups, 16 unique MDs,
         * 0 same/adj-day conflicts, 0 same-league matches, <=2 opponents per other association)!
         * If ANY rule fails (e.g. old save with Arsenal vs Nottingham Forest / Man Utd!), RE-DRAW! */
        uint32_t existing_c3 = count_comp_matches(md, CID_UCL_GS);
        if (existing_c3 >= 100u) {
            uint32_t vc = 0, vsa = 0, vo2 = 0, vdup = 0, vmd = 0;
            if (validate_existing_uefa_save(md, &vc, &vsa, &vo2, &vdup, &vmd) == 0) {
                retire_late_stock_ucl_groups(md);
                deduplicate_ucl_and_calendar(md);
                exp_log("adopted verified UEFA #3 save (%u matches: same_assoc=0 over_two=0 dups=0 bad_md=0)", vc);
                return 0;
            }
            exp_log("existing UEFA #3 save VIOLATES rules (cnt=%u same_assoc=%u over_two=%u dups=%u bad_md/adj=%u) — RE-DRAWING cleanly!",
                    vc, vsa, vo2, vdup, vmd);
        }
        if (!collect_uefa_36(md, st)) return -2;
    } else {
        load_real_teams_from_ml(md, st);
    }

    /* 1) Retire old unplayed fixtures belonging to cid (and 600..607 for UEFA) */
    uint8_t retired_mask[MD_MATCH_MAX];
    memset(retired_mask, 0, sizeof(retired_mask));
    uint32_t retired = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0, flg = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        safe_read_u16(mp + 6u, &flg);
        int match = (mcid == cid) || (is_uefa && mcid >= CID_UCL_GROUP_A && mcid <= CID_UCL_GROUP_H);
        if (match && !(flg & (1u << 14))) {
            retired_mask[i] = 1;
            if (safe_write_ok(mp, 0x20u)) {
                *(uint16_t *)(mp + 0x00u) = 0xFFFFu;
                *(uint16_t *)(mp + 0x04u) = 0;
                *(uint16_t *)(mp + 0x06u) = 0;
                retired++;
            }
        }
    }

    /* 2) Compact CALENDAR arrays */
    for (uint32_t d = 0; d < MD_CAL_DAYS; ++d) {
        uintptr_t dp = md + MD_OFF_CALENDAR + d * MD_CAL_STRIDE;
        uint16_t cnt = 0;
        if (!safe_read_u16(dp + 0x190u, &cnt) || cnt == 0 || cnt > MD_CAL_MAX_MATCHES) continue;
        int16_t *slots = (int16_t *)dp;
        uint16_t keep = 0;
        for (uint16_t k = 0; k < cnt; ++k) {
            int16_t s = slots[k];
            if (s >= 0 && s < (int16_t)MD_MATCH_MAX && retired_mask[s]) continue;
            slots[keep++] = s;
        }
        if (keep != cnt && safe_write_ok(dp, MD_CAL_STRIDE)) {
            for (uint16_t k = keep; k < cnt; ++k) slots[k] = -1;
            *(uint16_t *)(dp + 0x190u) = keep;
        }
    }

    uint16_t day_load[EXP_MAX_DAYS];
    read_calendar_day_load(md, day_load);
    if (is_uefa) {
        if (exp_generate_uefa_new_format(st, day_load) != 0) return -3;
    } else {
        if (exp_generate_schedule(st, day_load) != 0) return -3;
    }

    /* 3) Reclaim MATCH_DAYS */
    uint16_t md_pool[MD_MATCH_DAY_MAX];
    uint16_t md_free_n = 0;
    for (uint32_t m = 0; m < MD_MATCH_DAY_MAX; ++m) {
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + m * MD_MATCH_DAY_STRIDE;
        uint16_t mcid = 0, mcnt = 0;
        if (!safe_read_u16(mdp, &mcid) || !safe_read_u16(mdp + 0x204u, &mcnt)) continue;
        int match = (mcid == cid) || (is_uefa && mcid >= CID_UCL_GROUP_A && mcid <= CID_UCL_GROUP_H);
        if (match) {
            if (safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) {
                clear_md_slot(mdp);
                md_pool[md_free_n++] = (uint16_t)m;
            }
        } else if (mcnt == 0 && (mcid == 0 || mcid == 0xFFFFu)) {
            md_pool[md_free_n++] = (uint16_t)m;
        }
    }

    if (is_uefa) {
        for (uint32_t i = 0; i < MD_COMP_MAX; ++i) {
            uintptr_t gcp = md + MD_OFF_COMPS + i * MD_COMP_STRIDE;
            uint16_t gcid = 0;
            if (safe_read_u16(gcp, &gcid) && gcid >= CID_UCL_GROUP_A && gcid <= CID_UCL_GROUP_H &&
                safe_write_ok(gcp, MD_COMP_STRIDE)) {
                for (uint32_t k = 0; k < 58u; ++k) *(uint32_t *)(gcp + 0x60u + k * 4u) = 0xFFFFFFFFu;
                *(uint32_t *)(gcp + 0x214u) &= ~(0x3Fu << 19);
            }
        }
    }

    /* 4) Gather free MATCH slots */
    uint16_t free_slots[MD_MATCH_MAX];
    uint32_t free_n = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uint16_t slot = 0xFFFFu;
        if (safe_read_u16(md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE, &slot) && slot == 0xFFFFu)
            free_slots[free_n++] = (uint16_t)i;
    }

    /* 5) Populate MATCH, MATCH_DAY, CALENDAR, COMP (9 Tue + 9 Wed per UCL round!) */
    uint32_t injected = 0, used_mds = 0;
    for (uint32_t r = 0; r < st->num_rounds && used_mds < 58u; ++r) {
        int16_t round_days[4] = { -1, -1, -1, -1 };
        int nd = 0;
        for (uint32_t i = 0; i < st->num_fixtures; ++i) {
            if (st->fixtures[i].round_idx != r) continue;
            int16_t d = st->fixtures[i].day_idx;
            int seen = 0;
            for (int k = 0; k < nd; ++k) if (round_days[k] == d) seen = 1;
            if (!seen && nd < 4) round_days[nd++] = d;
        }

        for (int dk = 0; dk < nd && used_mds < md_free_n && used_mds < 58u; ++dk) {
            uint16_t md_idx = md_pool[used_mds];
            uintptr_t mdp = md + MD_OFF_MATCH_DAYS + (uint32_t)md_idx * MD_MATCH_DAY_STRIDE;
            if (!safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) break;
            clear_md_slot(mdp);
            *(uint16_t *)(mdp + 0x000u) = cid;
            *(uint16_t *)(mdp + 0x002u) = 0;

            uint16_t e_cnt = 0;
            for (uint32_t i = 0; i < st->num_fixtures && e_cnt < MD_MAX_ENTRIES_PER_MD; ++i) {
                ExpFixture *f = &st->fixtures[i];
                if (f->round_idx != r || f->day_idx != round_days[dk] || injected >= free_n) continue;
                int d = f->day_idx;
                if (d < 0 || d >= (int)MD_CAL_DAYS) continue;
                uintptr_t dp = md + MD_OFF_CALENDAR + (uint32_t)d * MD_CAL_STRIDE;
                uint16_t dcnt = 0;
                if (!safe_read_u16(dp + 0x190u, &dcnt) || dcnt >= MD_CAL_MAX_MATCHES) continue;

                uint16_t slot = free_slots[injected];
                uintptr_t mp = md + MD_OFF_MATCHES + (uint32_t)slot * MD_MATCH_STRIDE;
                if (!safe_write_ok(mp, 0x20u) || !safe_write_ok(dp, MD_CAL_STRIDE)) continue;

                uint32_t h_id = st->teams[f->home_idx].team_id;
                uint32_t a_id = st->teams[f->away_idx].team_id;

                memset((void *)mp, 0, 0x24u);
                *(uint16_t *)(mp + 0x00u) = slot;
                *(uint16_t *)(mp + 0x04u) = cid;
                *(uint16_t *)(mp + 0x06u) = (uint16_t)((used_mds & 0x0FFFu) | 0x2000u);
                *(uint16_t *)(mp + 0x08u) = f->year;
                *(uint8_t  *)(mp + 0x0Au) = f->month;
                *(uint8_t  *)(mp + 0x0Bu) = f->day;
                *(uint32_t *)(mp + 0x0Cu) = h_id;
                *(uint32_t *)(mp + 0x10u) = a_id;
                *(uint16_t *)(mp + 0x1Cu) = 0xFFFFu;

                uintptr_t ep = mdp + 4u + (uint32_t)e_cnt * 0x20u;
                *(uint32_t *)(ep + 0x00u) = h_id;
                *(uint32_t *)(ep + 0x04u) = a_id;
                *(uint16_t *)(ep + 0x08u) = slot;
                *(uint16_t *)(ep + 0x0Au) = 0xFFFFu;
                *(uint16_t *)(ep + 0x0Cu) = cid;
                *(uint16_t *)(ep + 0x0Eu) = (uint16_t)((used_mds & 0x3Fu) | ((e_cnt & 0x3Fu) << 6));
                for (int z = 0; z < 4; ++z) *(uint32_t *)(ep + 0x10u + z * 4u) = 0x07F7FFFFu;

                ((int16_t *)dp)[dcnt] = (int16_t)slot;
                *(uint16_t *)(dp + 0x190u) = (uint16_t)(dcnt + 1u);

                f->native_slot = slot;
                f->flags |= EXP_FLAG_SYNCED_ML;
                e_cnt++;
                injected++;
            }
            *(uint16_t *)(mdp + 0x204u) = e_cnt;
            *(uint16_t *)(mdp + 0x206u) = (uint16_t)((used_mds & 0x3Fu) << 10);
            *(uint32_t *)(cp + 0x60u + used_mds * 4u) = (uint32_t)md_idx;
            used_mds++;
        }
    }

    uint32_t f214 = *(uint32_t *)(cp + 0x214u);
    *(uint32_t *)(cp + 0x214u) = (f214 & ~(0x3Fu << 19)) | ((used_mds & 0x3Fu) << 19);
    uint32_t f21c = *(uint32_t *)(cp + 0x21Cu);
    f21c = (f21c & ~(0x7Fu << 16)) | (((uint32_t)st->cfg.num_teams & 0x7Fu) << 16);
    if (!is_uefa) f21c = (f21c & ~(0x3u << 30)) | (((uint32_t)st->cfg.legs & 0x3u) << 30);
    *(uint32_t *)(cp + 0x21Cu) = f21c;

    exp_compute_standings(st);
    write_native_standings(md, st);
    if (is_uefa) {
        deduplicate_ucl_and_calendar(md);
        int rsa = 0, ro2 = 0, rbp = 0, rbh = 0;
        exp_uefa_check_rules(st, &rsa, &ro2, &rbp, &rbh);
        exp_log("UEFA rules audit: same_assoc=%d over_two=%d bad_pots=%d bad_ha=%d", rsa, ro2, rbp, rbh);
    }

    exp_log("native 5-table sync OK: mode=%s comp=#%u teams=%u retired=%u injected=%u/%u mds=%u",
            is_uefa ? "UEFA_36T" : "LEAGUE", cid, st->cfg.num_teams,
            retired, injected, st->num_fixtures, used_mds);
    return 0;
}

static void poll_live_results(uintptr_t md, ExpState *st) {
    if (st->cfg.format == EXP_FMT_UEFA_SWISS) {
        retire_late_stock_ucl_groups(md);
        deduplicate_ucl_and_calendar(md);
    }
    int changed = 0;
    for (uint32_t i = 0; i < st->num_fixtures; ++i) {
        ExpFixture *f = &st->fixtures[i];
        if (f->native_slot >= MD_MATCH_MAX) continue;
        uintptr_t mp = md + MD_OFF_MATCHES + (uint32_t)f->native_slot * MD_MATCH_STRIDE;
        uint16_t flg = 0;
        if (!safe_read_u16(mp + 6u, &flg)) continue;
        if (flg & (1u << 14)) {
            uint8_t hg = *(const uint8_t *)(mp + 0x14u);
            uint8_t ag = *(const uint8_t *)(mp + 0x17u);
            if (!(f->flags & EXP_FLAG_PLAYED) || f->home_goals != hg || f->away_goals != ag) {
                f->home_goals = hg;
                f->away_goals = ag;
                f->flags |= EXP_FLAG_PLAYED;
                changed = 1;
            }
        }
    }
    if (changed) {
        exp_compute_standings(st);
        write_native_standings(md, st);
    }
}

/* ------------------------------------------------------------------------- */
/* Crash-Proof Native MenuModeCmnStandingsMenu Vtable Hook                   */
/* NO blind Scaleform calls, NO static std::vector swap, exact addr check!   */
/* ------------------------------------------------------------------------- */

static void *__fastcall hook_standings_dtor(void *self, void *edx_unused, int flags) {
    (void)edx_unused;
    g_last_step = "standings_dtor";
    return g_orig_dtor ? g_orig_dtor(self, NULL, flags) : self;
}

static void __fastcall hook_standings_on_enter(void *self, void *edx_unused) {
    (void)edx_unused;
    g_last_step = "standings_on_enter_pre";
    uint16_t *cid_ptr = (uint16_t *)((uintptr_t)self + 0x70u);
    uint16_t orig_cid = 0;
    int is_uefa_view = 0;

    if (safe_read_u16((uintptr_t)cid_ptr, &orig_cid)) {
        if (g_state.cfg.format == EXP_FMT_UEFA_SWISS && g_synced &&
            (orig_cid == CID_UCL_GS || (orig_cid >= CID_UCL_GROUP_A && orig_cid <= CID_UCL_GROUP_H))) {
            if (!IsBadWritePtr(cid_ptr, 2)) {
                *cid_ptr = CID_UCL_GS;
                is_uefa_view = 1;
            }
        }
        exp_log("standings OnEnter: orig_cid=%u redirected=%d self=0x%08lx",
                orig_cid, is_uefa_view, (unsigned long)(uintptr_t)self);
    }

    g_last_step = "standings_on_enter_orig";
    if (g_orig_on_enter) g_orig_on_enter(self, NULL);

    g_last_step = "standings_on_enter_post";
    if (is_uefa_view && safe_write_ok((uintptr_t)self + 0x78u, 12u)) {
        /* Verified from fcn_0323a1e1 + fcn_03239fd3 (cmnIconRankPromotion, mode 0):
         *   rank < 8  (1..8)   -> icon_compe_0 (Direct Round of 16)
         *   rank < 8  (skip)   -> (prevents icon_compe_0 on 9..24!)
         *   rank < 24 (9..24)  -> icon_compe_1 (Knockout Play-offs)
         *   rank >= 24 (25..36)-> off          (Eliminated) */
        *(uint32_t *)((uintptr_t)self + 0x78u) = 8u;
        *(uint32_t *)((uintptr_t)self + 0x7Cu) = 8u;
        *(uint32_t *)((uintptr_t)self + 0x80u) = 24u;
        uint32_t obj58 = 0, vb = 0, ve = 0;
        safe_read_u32((uintptr_t)self + 0x58u, &obj58);
        safe_read_u32((uintptr_t)self + 0x60u, &vb);
        safe_read_u32((uintptr_t)self + 0x64u, &ve);
        exp_log("standings OnEnter OK: cid=3 obj58=0x%08lx vec=%u items zones=8/8/24",
                (unsigned long)obj58, (ve >= vb) ? ((ve - vb) / 4u) : 0u);
    }
    g_last_step = "idle";
}

static void __fastcall hook_standings_draw_row(void *self, void *edx_unused, void *row_widget, int row_idx) {
    (void)edx_unused;
    g_last_step = "standings_draw_row";
    if (g_orig_draw_row) g_orig_draw_row(self, NULL, row_widget, row_idx);
    g_last_step = "idle";
}

static int install_standings_vtable_hook(void) {
    if (g_vt_hooked) return 0;
    uintptr_t *vt = (uintptr_t *)(uintptr_t)ADDR_VTABLE_STANDINGS;
    if (IsBadReadPtr(vt, (VT_IDX_DRAW_ROW + 1) * sizeof(uintptr_t))) {
        exp_log("vtable hook skipped: 0x%08lx unreadable", (unsigned long)ADDR_VTABLE_STANDINGS);
        return -1;
    }

    uintptr_t dtor_a  = vt[VT_IDX_DTOR];
    uintptr_t enter_a = vt[VT_IDX_ON_ENTER];
    uintptr_t draw_a  = vt[VT_IDX_DRAW_ROW];
    if (dtor_a != EXPECT_DTOR_ADDR || enter_a != EXPECT_ON_ENTER_ADDR || draw_a != EXPECT_DRAW_ROW_ADDR) {
        exp_log("vtable hook SKIPPED (EXE mismatch): dtor=0x%08lx enter=0x%08lx draw=0x%08lx",
                (unsigned long)dtor_a, (unsigned long)enter_a, (unsigned long)draw_a);
        return -2;
    }

    DWORD old_prot = 0;
    if (!VirtualProtect(vt, (VT_IDX_DRAW_ROW + 1) * sizeof(uintptr_t), PAGE_READWRITE, &old_prot))
        return -3;

    g_orig_dtor     = (StandingsDtorFn)dtor_a;
    g_orig_on_enter = (StandingsOnEnterFn)enter_a;
    g_orig_draw_row = (StandingsDrawRowFn)draw_a;

    vt[VT_IDX_DTOR]     = (uintptr_t)&hook_standings_dtor;
    vt[VT_IDX_ON_ENTER] = (uintptr_t)&hook_standings_on_enter;
    vt[VT_IDX_DRAW_ROW] = (uintptr_t)&hook_standings_draw_row;

    VirtualProtect(vt, (VT_IDX_DRAW_ROW + 1) * sizeof(uintptr_t), old_prot, &old_prot);
    g_vt_hooked = 1;
    exp_log("native MenuModeCmnStandingsMenu hook installed (verified v1.04 addrs, zones=8/8/24)");
    return 0;
}

/* ------------------------------------------------------------------------- */
/* FL27-Inspired Native Schedule Generator Hook (process::LeagueCreation)    */
/* Pure 32-bit vtable swap @ 0x02138c00 (zero inline bytes, exact check!)    */
/* Layout of `this` verified from fcn_0376f475 & fcn_03774725:               */
/*   this+0x04..0x0C: vector<Grid2D>  (legs; each Grid2D = vec<vec<int32>>)  */
/*   this+0x14..0x1C: vector<uint32>  (team IDs)                             */
/* Returning 1 with cells=-1 emits ZERO stock 600..607 group matches!        */
/* Writing md=0..15 (9 matches/MD) lets Konami's own emitter build cid=3!    */
/* ------------------------------------------------------------------------- */

static void clear_lc_grids(uintptr_t self) {
    uint32_t g_begin = 0, g_end = 0;
    if (!safe_read_u32(self + 0x04u, &g_begin) || !safe_read_u32(self + 0x08u, &g_end)) return;
    if (!g_begin || g_end <= g_begin || ((g_end - g_begin) & 0xFu) != 0) return;
    uint32_t n_legs = (g_end - g_begin) / 16u;
    if (n_legs > 8u) return;
    for (uint32_t l = 0; l < n_legs; ++l) {
        uint32_t r_begin = 0, r_end = 0;
        if (!safe_read_u32(g_begin + l * 16u, &r_begin) || !safe_read_u32(g_begin + l * 16u + 4u, &r_end)) continue;
        if (!r_begin || r_end <= r_begin || ((r_end - r_begin) & 0xFu) != 0) continue;
        uint32_t n_rows = (r_end - r_begin) / 16u;
        if (n_rows > 64u) continue;
        for (uint32_t h = 0; h < n_rows; ++h) {
            uint32_t c_begin = 0, c_end = 0;
            if (!safe_read_u32(r_begin + h * 16u, &c_begin) || !safe_read_u32(r_begin + h * 16u + 4u, &c_end)) continue;
            if (!c_begin || c_end <= c_begin || ((c_end - c_begin) & 3u) != 0) continue;
            uint32_t n_cols = (c_end - c_begin) / 4u;
            if (n_cols > 64u || !safe_write_ok(c_begin, n_cols * 4u)) continue;
            int32_t *cells = (int32_t *)(uintptr_t)c_begin;
            for (uint32_t a = 0; a < n_cols; ++a) cells[a] = -1;
        }
    }
}

static uint32_t __fastcall hook_league_creation_build(void *self_p, void *edx_unused, uint32_t comp_id) {
    (void)edx_unused;
    g_last_step = "league_creation_build";
    uint32_t cid = comp_id & 0xFFFFu;
    uintptr_t self = (uintptr_t)self_p;

    if (g_ini.format == EXP_FMT_UEFA_SWISS) {
        /* 1) Suppress stock UCL groups 600..607 AT GENERATION TIME (zero races, zero duplicates!) */
        if (cid >= CID_UCL_GROUP_A && cid <= CID_UCL_GROUP_H) {
            clear_lc_grids(self);
            exp_log("LeagueCreation hook: suppressed stock UCL group #%u (zero dups!)", cid);
            g_last_step = "idle";
            return 1u;
        }

        /* 2) If engine ever invokes LeagueCreation directly for cid=3 with N >= 16 teams, fill Swiss grid natively! */
        if (cid == CID_UCL_GS) {
            uint32_t t_begin = 0, t_end = 0, g_begin = 0, g_end = 0;
            if (safe_read_u32(self + 0x14u, &t_begin) && safe_read_u32(self + 0x18u, &t_end) &&
                safe_read_u32(self + 0x04u, &g_begin) && safe_read_u32(self + 0x08u, &g_end) &&
                t_begin && t_end > t_begin && g_begin && g_end > g_begin) {
                uint32_t n = (t_end - t_begin) / 4u;
                if (n >= 16u && n <= EXP_MAX_TEAMS && !IsBadReadPtr((const void *)(uintptr_t)t_begin, n * 4u)) {
                    clear_lc_grids(self);
                    EnterCriticalSection(&g_lock);
                    ExpState tmp;
                    exp_config_default(&tmp.cfg);
                    exp_apply_preset(&tmp.cfg, 4);
                    tmp.cfg.comp_id = CID_UCL_GS;
                    tmp.cfg.num_teams = (uint8_t)n;
                    tmp.cfg.seed = g_ini.seed;
                    uint32_t assoc_map[MD_TEAM_MAX];
                    memset(assoc_map, 0, sizeof(assoc_map));
                    uintptr_t md_live = get_ml_mode_data();
                    if (md_live) build_dom_assoc_map(md_live, assoc_map);
                    for (uint32_t i = 0; i < n; ++i) {
                        uint32_t tid = ((const uint32_t *)(uintptr_t)t_begin)[i];
                        tmp.teams[i].team_id  = tid;
                        tmp.teams[i].pot      = (uint8_t)((i * 4u) / n);
                        tmp.teams[i].assoc_id = assoc_for_team(assoc_map, tid);
                        snprintf(tmp.teams[i].name, EXP_NAME_LEN, "T%02u", i);
                    }
                    uint16_t day_load[EXP_MAX_DAYS];
                    memset(day_load, 0, sizeof(day_load));
                    int grc = (n == EXP_UEFA_TEAMS) ? exp_generate_uefa_new_format(&tmp, day_load)
                                                    : exp_generate_schedule(&tmp, day_load);
                    uint32_t written = 0;
                    if (grc == 0) {
                        uint32_t r_begin = 0;
                        safe_read_u32(g_begin, &r_begin);
                        /* Split each round into 2 unique matchdays (9 Tue + 9 Wed) -> md 0..15 */
                        uint32_t round_seen[EXP_MAX_ROUNDS];
                        memset(round_seen, 0, sizeof(round_seen));
                        for (uint32_t i = 0; i < tmp.num_fixtures; ++i) {
                            const ExpFixture *f = &tmp.fixtures[i];
                            uint32_t h = f->home_idx, a = f->away_idx;
                            if (h >= n || a >= n || f->round_idx >= EXP_MAX_ROUNDS) continue;
                            uint32_t half = (round_seen[f->round_idx]++ >= 9u) ? 1u : 0u;
                            int32_t  md_slot = (int32_t)(f->round_idx * 2u + half);
                            uint32_t c_begin = 0;
                            if (safe_read_u32(r_begin + h * 16u, &c_begin) && c_begin &&
                                safe_write_ok(c_begin + a * 4u, 4u)) {
                                *(int32_t *)(uintptr_t)(c_begin + a * 4u) = md_slot;
                                written++;
                            }
                        }
                    }
                    int rsa = 0, ro2 = 0, rbp = 0, rbh = 0;
                    if (n == EXP_UEFA_TEAMS && grc == 0) exp_uefa_check_rules(&tmp, &rsa, &ro2, &rbp, &rbh);
                    LeaveCriticalSection(&g_lock);
                    exp_log("LeagueCreation hook: generated %u native Swiss fixtures for cid=3 (N=%u, 16 MDs, same_assoc=%d over_two=%d)",
                            written, n, rsa, ro2);
                    g_last_step = "idle";
                    return 1u;
                }
            }
        }
    }

    uint32_t rc = g_orig_lc_build ? g_orig_lc_build(self_p, NULL, comp_id) : 0u;
    g_last_step = "idle";
    return rc;
}

static int install_league_creation_vtable_hook(void) {
    if (g_lc_hooked) return 0;
    uintptr_t *vt = (uintptr_t *)(uintptr_t)ADDR_VTABLE_LEAGUE_CREATE;
    if (IsBadReadPtr(vt, 2 * sizeof(uintptr_t))) {
        exp_log("LeagueCreation hook skipped: 0x%08lx unreadable", (unsigned long)ADDR_VTABLE_LEAGUE_CREATE);
        return -1;
    }
    uintptr_t dtor_a  = vt[VT_LC_IDX_DTOR];
    uintptr_t build_a = vt[VT_LC_IDX_BUILD];
    if (dtor_a != EXPECT_LC_DTOR_ADDR || build_a != EXPECT_LC_BUILD_ADDR) {
        exp_log("LeagueCreation hook SKIPPED (EXE mismatch): dtor=0x%08lx build=0x%08lx",
                (unsigned long)dtor_a, (unsigned long)build_a);
        return -2;
    }
    DWORD old_prot = 0;
    if (!VirtualProtect(vt, 2 * sizeof(uintptr_t), PAGE_READWRITE, &old_prot))
        return -3;
    g_orig_lc_build = (LeagueCreateBuildFn)build_a;
    vt[VT_LC_IDX_BUILD] = (uintptr_t)&hook_league_creation_build;
    VirtualProtect(vt, 2 * sizeof(uintptr_t), old_prot, &old_prot);
    g_lc_hooked = 1;
    exp_log("native process::LeagueCreation hook installed (0x02138c04, FL27-inspired zero-dup)");
    return 0;
}

static void load_ini(const char *path) {
    g_ini.enabled       = GetPrivateProfileIntA("competition", "enabled", 1, path);
    g_ini.comp_id       = GetPrivateProfileIntA("competition", "comp_id", 3, path);
    g_ini.teams         = GetPrivateProfileIntA("competition", "teams", 36, path);
    g_ini.legs          = GetPrivateProfileIntA("competition", "legs", 2, path);
    g_ini.rounds        = GetPrivateProfileIntA("competition", "rounds", 8, path);
    g_ini.auto_sync     = GetPrivateProfileIntA("competition", "auto_sync", 1, path);
    g_ini.uefa_playoffs = GetPrivateProfileIntA("competition", "uefa_playoffs", 1, path);
    g_ini.seed          = (uint32_t)GetPrivateProfileIntA("competition", "seed", 202701, path);
    char fmt[32] = "uefa_new";
    GetPrivateProfileStringA("competition", "format", "uefa_new", fmt, sizeof(fmt), path);
    if (eq_ci(fmt, "uefa_new") || eq_ci(fmt, "uefa")) {
        g_ini.format  = EXP_FMT_UEFA_SWISS;
        g_ini.comp_id = CID_UCL_GS;
        g_ini.teams   = EXP_UEFA_TEAMS;
        g_ini.rounds  = EXP_UEFA_ROUNDS;
    } else if (eq_ci(fmt, "swiss")) {
        g_ini.format = EXP_FMT_SWISS;
        if (g_ini.teams > (int)MD_STANDINGS_MAX_TEAMS) g_ini.teams = (int)MD_STANDINGS_MAX_TEAMS;
    } else {
        g_ini.format = EXP_FMT_ROUND_ROBIN;
        if (g_ini.teams > (int)MD_STANDINGS_MAX_TEAMS) g_ini.teams = (int)MD_STANDINGS_MAX_TEAMS;
    }
    GetPrivateProfileStringA("competition", "state_file", "pes17_expander_state.bin",
                             g_ini.state_path, sizeof(g_ini.state_path), path);
}

static DWORD WINAPI worker_thread(LPVOID param) {
    (void)param;
    exp_config_default(&g_state.cfg);
    if (g_ini.format == EXP_FMT_UEFA_SWISS) {
        exp_apply_preset(&g_state.cfg, 4);
    } else {
        g_state.cfg.comp_id    = (uint16_t)g_ini.comp_id;
        g_state.cfg.format     = (uint8_t)g_ini.format;
        g_state.cfg.num_teams  = (uint8_t)g_ini.teams;
        g_state.cfg.legs       = (uint8_t)g_ini.legs;
        g_state.cfg.num_rounds = (uint8_t)g_ini.rounds;
    }
    g_state.cfg.seed = g_ini.seed;
    exp_init_default_teams(&g_state, g_state.cfg.num_teams);

    if (GetModuleHandleA("pes17_swiss.asi") || GetModuleHandleA("pes17_swiss.dll")) {
        exp_log("WARNING: pes17_swiss.asi/.dll is ALSO loaded! Remove it to avoid duplicate UCL fixtures & conflicts!");
    }

    install_standings_vtable_hook();
    install_league_creation_vtable_hook();

    while (g_running) {
        uintptr_t md = get_ml_mode_data();
        if (md && md != g_last_md) {
            g_last_md = md;
            g_synced = 0;
            g_last_wait[0] = '\0';
            exp_log("ML mode_data detected at 0x%08lx — waiting for comp ready", (unsigned long)md);
        }
        if (md && g_ini.auto_sync && !g_synced) {
            EnterCriticalSection(&g_lock);
            int rc = sync_native_5_tables(md, &g_state);
            LeaveCriticalSection(&g_lock);
            if (rc == 0) {
                g_synced = 1;
                char full_state[MAX_PATH];
                snprintf(full_state, sizeof(full_state), "%s\\%s", g_base_dir, g_ini.state_path);
                exp_save_file(&g_state, full_state);
            }
        } else if (md && g_synced) {
            EnterCriticalSection(&g_lock);
            poll_live_results(md, &g_state);
            LeaveCriticalSection(&g_lock);
        }
        Sleep(1500);
    }
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinst);
        InitializeCriticalSection(&g_lock);
        g_lock_ready = 1;
        GetModuleFileNameA(hinst, g_base_dir, sizeof(g_base_dir));
        char *slash = strrchr(g_base_dir, '\\');
        if (slash) *slash = '\0';
        char ini_path[MAX_PATH], log_path[MAX_PATH];
        snprintf(ini_path, sizeof(ini_path), "%s\\pes17_expander.ini", g_base_dir);
        snprintf(log_path, sizeof(log_path), "%s\\pes17_expander.log", g_base_dir);
        g_log_fp = fopen(log_path, "a");
        g_veh_handle = AddVectoredExceptionHandler(1, exp_veh_handler);
        load_ini(ini_path);
        exp_log("pes17_expander native engine v3.1 loaded (enabled=%d comp=%d fmt=%d teams=%d)",
                g_ini.enabled, g_ini.comp_id, g_ini.format, g_ini.teams);
        if (!g_ini.enabled) return TRUE;
        g_running = 1;
        g_thread = CreateThread(NULL, 0, worker_thread, NULL, 0, NULL);
    } else if (reason == DLL_PROCESS_DETACH) {
        g_running = 0;
        if (g_thread) { WaitForSingleObject(g_thread, 2000); CloseHandle(g_thread); g_thread = NULL; }
        if (g_veh_handle) { RemoveVectoredExceptionHandler(g_veh_handle); g_veh_handle = NULL; }
        if (g_lock_ready) { DeleteCriticalSection(&g_lock); g_lock_ready = 0; }
        if (g_log_fp) { fclose(g_log_fp); g_log_fp = NULL; }
    }
    return TRUE;
}

#endif /* _WIN32 */
