/*
 * pes17_expander_dll.c — 100% True Native PES 2017 Engine Integration
 * (Unified League Expander + Official 36-Team UEFA Champions League New Format)
 *
 * ZERO D3D9 overlay. ZERO GDI32. ZERO hotkeys. ZERO modder UI.
 *
 * Every Master League screen (Competition Info -> Standings, Fixtures & Results,
 * Monthly Schedule, Next Match, Skip Match, Simulation) renders using PES 2017's
 * OWN 100% ORIGINAL KONAMI UI (real club emblems, fonts, cursor, animations,
 * and sounds) directly from all 5 verified native mode_data tables:
 *
 *   1. COMPS      +0x552e80  (300 x 0x224)  — matchday list, n_teams, n_mds, legs
 *   2. MATCH_DAYS +0x632e6c  (1500 x 0x208) — up to 16 fixtures/round (Tue+Wed 9+9 for UCL!)
 *   3. MATCHES    +0x6f154c  (9000 x 0x24c) — bit 13=0x2000 active, bit 14=played
 *   4. CALENDAR   +0xbfd52c  (365 x 0x214)  — <= 200 matches/day
 *   5. STANDINGS  +0xc2cbb8  (300 x 0x84c)  — up to 32 native slots + +0x844/+0x848 count
 *
 * For 36-team UEFA Champions League (comp_id=3):
 *   - Auto-expands 32 stock UCL clubs -> 36 using top 4 ranked European clubs (+0xcc84cc).
 *   - Retires stock UCL group stage (600..607) and injects ALL 144 League Phase fixtures
 *     into 16 native MATCH_DAY slots (9 Tue + 9 Wed per matchday, <= 16/slot).
 *   - Installs a clean 3-slot vtable hook on menu::MenuModeCmnStandingsMenu (0x01fe62b4)
 *     (dtor[3], OnEnter[27], DrawRow[37]) so Konami's OWN scrollable Standings screen
 *     natively renders ALL 36 rows (1-8 Green R16, 9-24 Blue Play-offs, 25-36 Eliminated)
 *     with real club crests, names, arrows, fonts, and scrolling — ZERO D3D9 overlay!
 *   - Automatically schedules the 8 two-legged February Knockout Play-offs (9v24..16v17)
 *     natively into COMPS/MATCH_DAYS/MATCHES/CALENDAR once MD8 completes.
 *
 * Links ONLY kernel32 + user32 — zero d3d9.dll / gdi32.dll dependency!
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

/* Native Konami MenuModeCmnStandingsMenu vtable & helpers (verified from classes.tsv + 032/033.c.xz) */
#define ADDR_VTABLE_STANDINGS     0x01fe62b4u
#define VT_IDX_DTOR               3
#define VT_IDX_ON_ENTER           27
#define VT_IDX_DRAW_ROW           37
#define ADDR_FN_SET_LIST_COUNT    0x033be48du /* __thiscall (self, list_idx, count, sel, scroll) */
#define ADDR_FN_GET_WIDGET        0x033b7cf2u /* __thiscall (self, idx) */
#define ADDR_FN_BIND_TEAM_VEC     0x033de71fu /* __thiscall (ctx=*(self+0x58)+0x348, std_vec_u32*, widget_ctx*, flag) */

typedef void *(__fastcall *StandingsDtorFn)(void *self, void *edx_unused, int flags);
typedef void  (__fastcall *StandingsOnEnterFn)(void *self, void *edx_unused);
typedef void  (__fastcall *StandingsDrawRowFn)(void *self, void *edx_unused, void *row_widget, int row_idx);
typedef void  (__fastcall *SetListCountFn)(void *self, void *edx_unused, int list_idx, int count, int sel, int scroll);
typedef uintptr_t (__fastcall *GetWidgetFn)(void *self, void *edx_unused, uint32_t idx);
typedef void  (__fastcall *BindTeamVecFn)(void *ctx, void *edx_unused, const void *vec_hdr, void *widget_ctx, int flag);

typedef struct {
    void     *menu_self;
    uint32_t  orig_begin;
    uint32_t  orig_end;
    uint32_t  orig_cap;
    int       active;
} SavedVecCtx;

typedef struct {
    int      enabled;
    int      comp_id;
    int      format;        /* EXP_FMT_ROUND_ROBIN, EXP_FMT_SWISS, EXP_FMT_UEFA_SWISS */
    int      teams;         /* 2..32 native league; 36 fixed for uefa_new */
    int      legs;          /* 1..4 for round-robin */
    int      rounds;        /* for swiss */
    int      auto_sync;
    int      uefa_playoffs; /* 1 = auto-schedule Feb 2-leg 9v24..16v17 play-offs */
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
static HANDLE              g_thread     = NULL;
static FILE               *g_log_fp     = NULL;
static char                g_base_dir[MAX_PATH];

/* Static 36-club vector buffer for native Standings UI (never freed by msvcp100.dll!) */
static uint32_t            g_ucl_vec[EXP_UEFA_TEAMS];
static SavedVecCtx         g_saved_vec;
static int                 g_vt_hooked  = 0;
static int                 g_logged_r32 = 0;
static StandingsDtorFn     g_orig_dtor     = NULL;
static StandingsOnEnterFn  g_orig_on_enter = NULL;
static StandingsDrawRowFn  g_orig_draw_row = NULL;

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
    /* Exact bit layout verified from fcn_0323a336 & ML00000013 Comp #17 */
    *out_tid = tid;
    *out_w1  = rk | (pts << 6) | (w << 14) | (l << 20) | (d << 26);
    *out_w2  = gf | (ga << 12);
}

static void write_native_standings(uintptr_t md, const ExpState *st) {
    uintptr_t sp = find_standings_ptr(md, st->cfg.comp_id);
    if (!sp || !safe_write_ok(sp, MD_STANDINGS_STRIDE)) return;

    uint32_t n = st->cfg.num_teams;
    if (n > MD_STANDINGS_MAX_TEAMS) n = MD_STANDINGS_MAX_TEAMS;

    /* Preserve previous entries for up/down arrow diff before overwriting */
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

    /* Update exact Konami club counts verified in fcn_0323a885 / ML00000013 */
    *(uint32_t *)(sp + MD_STANDINGS_COUNT_OFF) = n;
    *(uint32_t *)(sp + MD_STANDINGS_UNK_OFF)   = n;

    /* Refresh static 36-club vector used by native Standings UI hook */
    if (st->cfg.format == EXP_FMT_UEFA_SWISS) {
        for (uint32_t r = 0; r < EXP_UEFA_TEAMS; ++r) {
            uint8_t tidx = st->standings[r].team_idx;
            g_ucl_vec[r] = (tidx < EXP_UEFA_TEAMS) ? st->teams[tidx].team_id : 0u;
        }
    }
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

/* Collect 36 real European clubs: 32 stock UCL clubs (cid=3) + top 4 ranked non-UCL clubs */
static int collect_uefa_36(uintptr_t md, ExpState *st) {
    uintptr_t cp = find_comp_ptr(md, CID_UCL_GS);
    if (!cp) {
        exp_log_once("waiting: UCL comp #3 not loaded yet");
        return 0;
    }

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
        st->teams[count].team_id = pid;
        st->teams[count].pot = (uint8_t)(count / 9);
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
        st->teams[count].team_id = pid;
        st->teams[count].pot = 3;
        read_club_name(md, idx, st->teams[count].name);
        count++;
    }

    if (count != EXP_UEFA_TEAMS) {
        exp_log_once("waiting: UCL clubs=%d/36 (comp3=%d/%u, rank_cnt=%u)",
                     count, from_c3, n_real, rcnt);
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

static void clear_md_slot(uintptr_t mdp) {
    memset((void *)mdp, 0, MD_MATCH_DAY_STRIDE);
    for (uint32_t e = 0; e < MD_MAX_ENTRIES_PER_MD; ++e) {
        uintptr_t ep = mdp + 4u + e * 0x20u;
        *(uint16_t *)(ep + 0x08u) = 0xFFFFu;
        *(uint16_t *)(ep + 0x0Au) = 0xFFFFu;
        for (int z = 0; z < 4; ++z) *(uint32_t *)(ep + 0x10u + z * 4u) = 0x07F7FFFFu;
    }
}

static int is_target_or_stock_ucl(uint16_t mcid, uint16_t cid, int is_uefa) {
    if (mcid == cid) return 1;
    if (is_uefa && cid == CID_UCL_GS && mcid >= CID_UCL_GROUP_A && mcid <= CID_UCL_GROUP_H) return 1;
    return 0;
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

/* True 5-table native sync (handles both regular 2..32T leagues & 36T UEFA New Format!) */
static int sync_native_5_tables(uintptr_t md, ExpState *st) {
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
        if (!collect_uefa_36(md, st)) {
            return -2;
        }
    } else {
        load_real_teams_from_ml(md, st);
    }

    /* 1) Retire old unplayed fixtures belonging to comp_id (or stock UCL groups 600..607) */
    uint8_t retired_mask[MD_MATCH_MAX];
    memset(retired_mask, 0, sizeof(retired_mask));
    uint32_t retired = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0, flg = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        safe_read_u16(mp + 6u, &flg);
        if (is_target_or_stock_ucl(mcid, cid, is_uefa) && !(flg & (1u << 14))) {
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

    /* Generate schedule against post-retirement native day load */
    uint16_t day_load[EXP_MAX_DAYS];
    read_calendar_day_load(md, day_load);
    if (is_uefa) {
        if (exp_generate_uefa_new_format(st, day_load) != 0) return -3;
    } else {
        if (exp_generate_schedule(st, day_load) != 0) return -3;
    }

    /* 3) Reclaim MATCH_DAYS for comp_id (and 600..607 for UEFA) + gather free ones */
    uint16_t md_pool[MD_MATCH_DAY_MAX];
    uint16_t md_free_n = 0;
    for (uint32_t m = 0; m < MD_MATCH_DAY_MAX; ++m) {
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + m * MD_MATCH_DAY_STRIDE;
        uint16_t mcid = 0, mcnt = 0;
        if (!safe_read_u16(mdp, &mcid) || !safe_read_u16(mdp + 0x204u, &mcnt)) continue;
        if (is_target_or_stock_ucl(mcid, cid, is_uefa)) {
            if (safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) {
                clear_md_slot(mdp);
                md_pool[md_free_n++] = (uint16_t)m;
            }
        } else if (mcnt == 0 && (mcid == 0 || mcid == 0xFFFFu)) {
            md_pool[md_free_n++] = (uint16_t)m;
        }
    }

    /* Clear stock group comp matchday counts for UEFA so PES 2017 doesn't render stale groups */
    if (is_uefa) {
        for (uint32_t i = 0; i < MD_COMP_MAX; ++i) {
            uintptr_t gcp = md + MD_OFF_COMPS + i * MD_COMP_STRIDE;
            uint16_t gcid = 0;
            if (safe_read_u16(gcp, &gcid) && gcid >= CID_UCL_GROUP_A && gcid <= CID_UCL_GROUP_H) {
                if (safe_write_ok(gcp, MD_COMP_STRIDE)) {
                    for (uint32_t k = 0; k < 58u; ++k) *(uint32_t *)(gcp + 0x60u + k * 4u) = 0xFFFFFFFFu;
                    uint32_t gf214 = *(uint32_t *)(gcp + 0x214u);
                    *(uint32_t *)(gcp + 0x214u) = gf214 & ~(0x3Fu << 19);
                }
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

    /* 5) Populate MATCH, MATCH_DAY, CALENDAR, COMP.
     *    For UEFA 36T, each round has 18 matches split into Tue (9) + Wed (9) = 2 native MATCH_DAYs (<=16)! */
    uint32_t injected = 0, used_mds = 0;
    for (uint32_t r = 0; r < st->num_rounds && used_mds < 58u; ++r) {
        /* Collect distinct days inside this round (1 for <=32T, 2 [Tue+Wed] for UEFA 36T) */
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

                *(uint16_t *)(mp + 0x00u) = slot;
                *(uint16_t *)(mp + 0x02u) = 0;
                *(uint16_t *)(mp + 0x04u) = cid;
                *(uint16_t *)(mp + 0x06u) = (uint16_t)((r & 0x0FFFu) | 0x2000u);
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
                *(uint16_t *)(ep + 0x0Eu) = (uint16_t)((r & 0x3Fu) | ((e_cnt & 0x3Fu) << 6));
                for (int z = 0; z < 4; ++z) *(uint32_t *)(ep + 0x10u + z * 4u) = 0x07F7FFFFu;

                ((int16_t *)dp)[dcnt] = (int16_t)slot;
                *(uint16_t *)(dp + 0x190u) = (uint16_t)(dcnt + 1u);

                f->native_slot = slot;
                f->flags |= EXP_FLAG_SYNCED_ML;
                e_cnt++;
                injected++;
            }
            *(uint16_t *)(mdp + 0x204u) = e_cnt;
            *(uint16_t *)(mdp + 0x206u) = (uint16_t)((r & 0x3Fu) << 10);
            *(uint32_t *)(cp + 0x60u + used_mds * 4u) = (uint32_t)md_idx;
            used_mds++;
        }
    }

    uint32_t f214 = *(uint32_t *)(cp + 0x214u);
    *(uint32_t *)(cp + 0x214u) = (f214 & ~(0x3Fu << 19)) | ((used_mds & 0x3Fu) << 19);
    uint32_t f21c = *(uint32_t *)(cp + 0x21Cu);
    f21c = (f21c & ~(0x7Fu << 16)) | (((uint32_t)st->cfg.num_teams & 0x7Fu) << 16);
    if (!is_uefa) {
        f21c = (f21c & ~(0x3u << 30)) | (((uint32_t)st->cfg.legs & 0x3u) << 30);
    }
    *(uint32_t *)(cp + 0x21Cu) = f21c;

    /* 6) Write native STANDINGS table (+0xc2cbb8, incl. +0x844/+0x848 count) */
    exp_compute_standings(st);
    write_native_standings(md, st);

    exp_log("native 5-table sync OK: mode=%s comp=#%u teams=%u retired=%u injected=%u/%u mds=%u",
            is_uefa ? "UEFA_36T" : "LEAGUE", cid, st->cfg.num_teams,
            retired, injected, st->num_fixtures, used_mds);
    return 0;
}

/* Inject the 8 two-legged February UEFA Knockout Play-offs (9v24..16v17) natively */
static int sync_uefa_playoffs_native(uintptr_t md, ExpState *st) {
    if (!st->playoffs_generated || st->playoffs_synced) return 0;
    uintptr_t cp = find_comp_ptr(md, CID_UCL_GS);
    if (!cp || !safe_write_ok(cp, MD_COMP_STRIDE)) return -1;

    uint32_t f214 = *(uint32_t *)(cp + 0x214u);
    uint32_t used_mds = (f214 >> 19) & 0x3Fu;
    if (used_mds + 2u > 58u) return -2;

    uint16_t md_pool[2];
    int got_md = 0;
    for (uint32_t m = 0; m < MD_MATCH_DAY_MAX && got_md < 2; ++m) {
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + m * MD_MATCH_DAY_STRIDE;
        uint16_t mcid = 0, mcnt = 0;
        if (safe_read_u16(mdp, &mcid) && safe_read_u16(mdp + 0x204u, &mcnt) &&
            mcnt == 0 && (mcid == 0 || mcid == 0xFFFFu)) {
            md_pool[got_md++] = (uint16_t)m;
        }
    }
    if (got_md < 2) return -3;

    uint16_t free_slots[16];
    int got_s = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX && got_s < 16; ++i) {
        uint16_t slot = 0xFFFFu;
        if (safe_read_u16(md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE, &slot) && slot == 0xFFFFu)
            free_slots[got_s++] = (uint16_t)i;
    }
    if (got_s < 16) return -4;

    uint16_t year = st->cfg.start_year ? (uint16_t)(st->cfg.start_year + 1u) : 2025u;
    int s_pos = 0;
    for (int leg = 1; leg <= 2; ++leg) {
        uint16_t md_idx = md_pool[leg - 1];
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + (uint32_t)md_idx * MD_MATCH_DAY_STRIDE;
        if (!safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) return -5;
        clear_md_slot(mdp);
        *(uint16_t *)(mdp + 0x000u) = CID_UCL_GS;
        *(uint16_t *)(mdp + 0x002u) = 0;
        uint8_t day_of_feb = (leg == 1) ? 12u : 19u;
        uint16_t round_id = (uint16_t)(7u + leg); /* round 8 = PO Leg 1, round 9 = PO Leg 2 */
        uint16_t e_cnt = 0;

        for (int k = 0; k < EXP_UEFA_PO_TIES; ++k) {
            ExpPlayoffTie *t = &st->playoffs[k];
            int d = (leg == 1) ? t->leg1_day : t->leg2_day;
            if (d < 0 || d >= (int)MD_CAL_DAYS) continue;
            uintptr_t dp = md + MD_OFF_CALENDAR + (uint32_t)d * MD_CAL_STRIDE;
            uint16_t dcnt = 0;
            if (!safe_read_u16(dp + 0x190u, &dcnt) || dcnt >= MD_CAL_MAX_MATCHES) continue;

            uint16_t slot = free_slots[s_pos++];
            uintptr_t mp = md + MD_OFF_MATCHES + (uint32_t)slot * MD_MATCH_STRIDE;
            if (!safe_write_ok(mp, 0x20u) || !safe_write_ok(dp, MD_CAL_STRIDE)) continue;

            uint32_t h_id = (leg == 1) ? st->teams[t->team_lo].team_id : st->teams[t->team_hi].team_id;
            uint32_t a_id = (leg == 1) ? st->teams[t->team_hi].team_id : st->teams[t->team_lo].team_id;

            *(uint16_t *)(mp + 0x00u) = slot;
            *(uint16_t *)(mp + 0x02u) = 0;
            *(uint16_t *)(mp + 0x04u) = CID_UCL_GS;
            *(uint16_t *)(mp + 0x06u) = (uint16_t)((round_id & 0x0FFFu) | 0x2000u);
            *(uint16_t *)(mp + 0x08u) = year;
            *(uint8_t  *)(mp + 0x0Au) = 2u;
            *(uint8_t  *)(mp + 0x0Bu) = day_of_feb;
            *(uint32_t *)(mp + 0x0Cu) = h_id;
            *(uint32_t *)(mp + 0x10u) = a_id;
            *(uint16_t *)(mp + 0x1Cu) = 0xFFFFu;

            uintptr_t ep = mdp + 4u + (uint32_t)e_cnt * 0x20u;
            *(uint32_t *)(ep + 0x00u) = h_id;
            *(uint32_t *)(ep + 0x04u) = a_id;
            *(uint16_t *)(ep + 0x08u) = slot;
            *(uint16_t *)(ep + 0x0Au) = 0xFFFFu;
            *(uint16_t *)(ep + 0x0Cu) = CID_UCL_GS;
            *(uint16_t *)(ep + 0x0Eu) = (uint16_t)((round_id & 0x3Fu) | ((e_cnt & 0x3Fu) << 6));
            for (int z = 0; z < 4; ++z) *(uint32_t *)(ep + 0x10u + z * 4u) = 0x07F7FFFFu;

            ((int16_t *)dp)[dcnt] = (int16_t)slot;
            *(uint16_t *)(dp + 0x190u) = (uint16_t)(dcnt + 1u);

            if (leg == 1) t->leg1_slot = slot; else t->leg2_slot = slot;
            e_cnt++;
        }
        *(uint16_t *)(mdp + 0x204u) = e_cnt;
        *(uint16_t *)(mdp + 0x206u) = (uint16_t)((round_id & 0x3Fu) << 10);
        *(uint32_t *)(cp + 0x60u + used_mds * 4u) = (uint32_t)md_idx;
        used_mds++;
    }

    *(uint32_t *)(cp + 0x214u) = (f214 & ~(0x3Fu << 19)) | ((used_mds & 0x3Fu) << 19);
    st->playoffs_synced = 1;
    exp_log("UEFA Knockout Play-offs (9v24..16v17) injected natively (16 fixtures in 2 Feb MDs)");
    return 0;
}

/* Retire stock UCL groups (600..607) if Konami generates them AFTER our initial sync */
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

/* Pull played scores from PES 2017's live MATCHES table into ExpState & refresh STANDINGS */
static void poll_live_results(uintptr_t md, ExpState *st) {
    if (st->cfg.format == EXP_FMT_UEFA_SWISS) {
        retire_late_stock_ucl_groups(md);
    }
    int changed = 0;
    uint32_t played_cnt = 0;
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
            played_cnt++;
        }
    }
    if (changed) {
        exp_compute_standings(st);
        write_native_standings(md, st);
    }

    /* Once all 144 UEFA League Phase games are played, auto-schedule 8 two-legged Play-offs */
    if (st->cfg.format == EXP_FMT_UEFA_SWISS && g_ini.uefa_playoffs &&
        !st->playoffs_generated && played_cnt == st->num_fixtures && st->num_fixtures == EXP_UEFA_FIXTURES) {
        uint16_t load[EXP_MAX_DAYS];
        read_calendar_day_load(md, load);
        if (exp_generate_uefa_playoffs(st, load) == 0) {
            sync_uefa_playoffs_native(md, st);
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Clean 3-Slot Vtable Hook on menu::MenuModeCmnStandingsMenu (0x01fe62b4)   */
/* Makes Konami's OWN native UI display ALL 36 UEFA clubs (ranks 1..36)!     */
/* ZERO D3D9 overlay. ZERO GDI32. ZERO hotkeys.                              */
/* ------------------------------------------------------------------------- */

static void *__fastcall hook_standings_dtor(void *self, void *edx_unused, int flags) {
    (void)edx_unused;
    if (g_saved_vec.active && g_saved_vec.menu_self == self) {
        uint32_t *v = (uint32_t *)((uintptr_t)self + 0x60u);
        v[0] = g_saved_vec.orig_begin;
        v[1] = g_saved_vec.orig_end;
        v[2] = g_saved_vec.orig_cap;
        g_saved_vec.active = 0;
        g_saved_vec.menu_self = NULL;
    }
    return g_orig_dtor ? g_orig_dtor(self, NULL, flags) : self;
}

static void __fastcall hook_standings_on_enter(void *self, void *edx_unused) {
    (void)edx_unused;
    uint16_t *cid_ptr = (uint16_t *)((uintptr_t)self + 0x70u);
    int is_uefa_view = 0;

    if (g_state.cfg.format == EXP_FMT_UEFA_SWISS && g_synced && !IsBadWritePtr(cid_ptr, 2)) {
        uint16_t cid = *cid_ptr;
        if (cid == CID_UCL_GS || (cid >= CID_UCL_GROUP_A && cid <= CID_UCL_GROUP_H)) {
            *cid_ptr = CID_UCL_GS; /* Redirect any stock UCL group standings -> unified 36T League Phase! */
            is_uefa_view = 1;
        }
    }

    if (g_orig_on_enter) g_orig_on_enter(self, NULL);

    if (is_uefa_view && g_lock_ready) {
        EnterCriticalSection(&g_lock);
        uint32_t *v = (uint32_t *)((uintptr_t)self + 0x60u);
        if (safe_write_ok((uintptr_t)v, 12u)) {
            if (!g_saved_vec.active || g_saved_vec.menu_self != self) {
                g_saved_vec.menu_self  = self;
                g_saved_vec.orig_begin = v[0];
                g_saved_vec.orig_end   = v[1];
                g_saved_vec.orig_cap   = v[2];
                g_saved_vec.active     = 1;
            }
            v[0] = (uint32_t)(uintptr_t)&g_ucl_vec[0];
            v[1] = (uint32_t)(uintptr_t)&g_ucl_vec[EXP_UEFA_TEAMS];
            v[2] = (uint32_t)(uintptr_t)&g_ucl_vec[EXP_UEFA_TEAMS];

            /* Set exact UEFA zone bars: 1..8 Green (R16), 9..24 Blue (Play-off), 25..36 None */
            *(uint32_t *)((uintptr_t)self + 0x78u) = 8u;
            *(uint32_t *)((uintptr_t)self + 0x7Cu) = 24u;
            *(uint32_t *)((uintptr_t)self + 0x80u) = 0xFFFFFFFFu;

            SetListCountFn fn_count = (SetListCountFn)(uintptr_t)ADDR_FN_SET_LIST_COUNT;
            GetWidgetFn    fn_getw  = (GetWidgetFn)(uintptr_t)ADDR_FN_GET_WIDGET;
            BindTeamVecFn  fn_bind  = (BindTeamVecFn)(uintptr_t)ADDR_FN_BIND_TEAM_VEC;
            fn_count(self, NULL, 0, EXP_UEFA_TEAMS, 0, 0);
            uint32_t obj58 = 0;
            uintptr_t w0 = fn_getw(self, NULL, 0);
            if (w0 && safe_read_u32((uintptr_t)self + 0x58u, &obj58) && obj58 != 0) {
                void *ctx = (void *)((uintptr_t)obj58 + 0x348u);
                fn_bind(ctx, NULL, v, (void *)(w0 + 100u), 0);
            }
            exp_log("native Standings UI opened: comp=#3 bound 36 clubs (1-8 R16, 9-24 PO, 25-36 Out)");
        }
        LeaveCriticalSection(&g_lock);
    }
}

static void __fastcall hook_standings_draw_row(void *self, void *edx_unused, void *row_widget, int row_idx) {
    (void)edx_unused;
    uint16_t cid = 0;
    safe_read_u16((uintptr_t)self + 0x70u, &cid);

    if (g_state.cfg.format == EXP_FMT_UEFA_SWISS && g_synced &&
        cid == CID_UCL_GS && row_idx >= 32 && row_idx < EXP_UEFA_TEAMS && g_lock_ready) {
        uintptr_t md = get_ml_mode_data();
        uintptr_t sp = md ? find_standings_ptr(md, CID_UCL_GS) : 0;
        if (sp && safe_write_ok(sp + MD_STANDINGS_ENTRIES_OFF + 31u * 12u, 12u)) {
            if (!g_logged_r32) {
                g_logged_r32 = 1;
                exp_log("native DrawRow rendering ranks 33..36 (first row=%d)", row_idx);
            }
            EnterCriticalSection(&g_lock);
            /* Temporarily map slot [31] -> row_idx (32..35) so Konami draws exact font/stats/highlight */
            uint32_t *ep = (uint32_t *)(sp + MD_STANDINGS_ENTRIES_OFF + 31u * 12u);
            uint32_t bak_tid = ep[0], bak_w1 = ep[1], bak_w2 = ep[2];
            uint32_t bak_vec = g_ucl_vec[31];

            uint32_t tid = 0, w1 = 0, w2 = 0;
            pack_standing_entry(&g_state, (uint32_t)row_idx, &tid, &w1, &w2);
            ep[0] = tid; ep[1] = w1; ep[2] = w2;
            g_ucl_vec[31] = tid;

            if (g_orig_draw_row) g_orig_draw_row(self, NULL, row_widget, 31);

            ep[0] = bak_tid; ep[1] = bak_w1; ep[2] = bak_w2;
            g_ucl_vec[31] = bak_vec;
            LeaveCriticalSection(&g_lock);
            return;
        }
    }

    if (g_orig_draw_row) g_orig_draw_row(self, NULL, row_widget, row_idx);
}

static int install_standings_vtable_hook(void) {
    if (g_vt_hooked) return 0;
    uintptr_t *vt = (uintptr_t *)(uintptr_t)ADDR_VTABLE_STANDINGS;
    if (IsBadReadPtr(vt, (VT_IDX_DRAW_ROW + 1) * sizeof(uintptr_t))) return -1;

    DWORD old_prot = 0;
    if (!VirtualProtect(vt, (VT_IDX_DRAW_ROW + 1) * sizeof(uintptr_t), PAGE_READWRITE, &old_prot))
        return -2;

    g_orig_dtor     = (StandingsDtorFn)vt[VT_IDX_DTOR];
    g_orig_on_enter = (StandingsOnEnterFn)vt[VT_IDX_ON_ENTER];
    g_orig_draw_row = (StandingsDrawRowFn)vt[VT_IDX_DRAW_ROW];

    vt[VT_IDX_DTOR]     = (uintptr_t)&hook_standings_dtor;
    vt[VT_IDX_ON_ENTER] = (uintptr_t)&hook_standings_on_enter;
    vt[VT_IDX_DRAW_ROW] = (uintptr_t)&hook_standings_draw_row;

    VirtualProtect(vt, (VT_IDX_DRAW_ROW + 1) * sizeof(uintptr_t), old_prot, &old_prot);
    g_vt_hooked = 1;
    exp_log("native MenuModeCmnStandingsMenu 3-slot vtable hook installed (36T UI ready)");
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

    install_standings_vtable_hook();

    while (g_running) {
        uintptr_t md = get_ml_mode_data();
        if (md && md != g_last_md) {
            g_last_md = md;
            g_synced = 0;
            g_last_wait[0] = '\0';
            g_logged_r32 = 0;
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
        load_ini(ini_path);
        exp_log("pes17_expander native engine loaded (enabled=%d comp=%d fmt=%d teams=%d uefa_po=%d)",
                g_ini.enabled, g_ini.comp_id, g_ini.format, g_ini.teams, g_ini.uefa_playoffs);
        if (!g_ini.enabled) return TRUE;
        g_running = 1;
        g_thread = CreateThread(NULL, 0, worker_thread, NULL, 0, NULL);
    } else if (reason == DLL_PROCESS_DETACH) {
        g_running = 0;
        if (g_thread) { WaitForSingleObject(g_thread, 2000); CloseHandle(g_thread); g_thread = NULL; }
        if (g_lock_ready) { DeleteCriticalSection(&g_lock); g_lock_ready = 0; }
        if (g_log_fp) { fclose(g_log_fp); g_log_fp = NULL; }
    }
    return TRUE;
}

#endif /* _WIN32 */
