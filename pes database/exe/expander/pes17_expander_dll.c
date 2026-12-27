/*
 * pes17_expander_dll.c — 100% True Native PES 2017 Engine Integration
 *
 * ZERO D3D9 overlay. ZERO GDI32. ZERO hotkeys. ZERO modder UI.
 *
 * Every Master League screen (Competition Info -> Standings, Fixtures & Results,
 * Monthly Schedule, Next Match, Skip Match, Simulation) renders using PES 2017's
 * OWN 100% ORIGINAL KONAMI UI (real club emblems, fonts, cursor, animations,
 * and sounds) directly from all 5 verified native mode_data tables:
 *
 *   1. COMPS      +0x552e80  (300 x 0x224) — matchday list, n_teams, n_mds, legs
 *   2. MATCH_DAYS +0x632e6c  (1500 x 0x208) — up to 16 fixtures/round (fcn_038e09f3)
 *   3. MATCHES    +0x6f154c  (9000 x 0x24c) — bit 13=0x2000 active, real dates & IDs
 *   4. CALENDAR   +0xbfd52c  (365 x 0x214)  — <= 200 matches/day
 *   5. STANDINGS  +0xc2cbb8  (300 x 0x84c)  — up to 32 clubs @ +0x34 (fcn_0381e21b)
 *
 * Note: Zero d3d9.dll dependency — links only kernel32/user32!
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
#define MD_STANDINGS_MAX_TEAMS    32u

typedef struct {
    int      enabled;
    int      comp_id;
    int      format;      /* EXP_FMT_ROUND_ROBIN or EXP_FMT_SWISS */
    int      teams;       /* 2..32 native UI limit */
    int      legs;        /* 1..4 for round-robin */
    int      rounds;      /* for swiss */
    int      auto_sync;
    uint32_t seed;
    char     state_path[MAX_PATH];
} ExpIni;

static ExpIni           g_ini;
static ExpState         g_state;
static volatile LONG    g_running = 0;
static HANDLE           g_thread  = NULL;
static FILE            *g_log_fp  = NULL;
static char             g_base_dir[MAX_PATH];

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

static void write_native_standings(uintptr_t md, const ExpState *st) {
    uintptr_t sp = find_standings_ptr(md, st->cfg.comp_id);
    if (!sp || !safe_write_ok(sp, MD_STANDINGS_STRIDE)) return;

    uint32_t n = st->cfg.num_teams;
    if (n > MD_STANDINGS_MAX_TEAMS) n = MD_STANDINGS_MAX_TEAMS;

    /* Clear entries while preserving header (+0x00..+0x33) */
    memset((void *)(sp + MD_STANDINGS_ENTRIES_OFF), 0, MD_STANDINGS_MAX_TEAMS * 12u);

    for (uint32_t r = 0; r < n; ++r) {
        const ExpStanding *s = &st->standings[r];
        uint32_t tid = (s->team_idx < EXP_MAX_TEAMS) ? st->teams[s->team_idx].team_id : 0u;
        uint32_t rk  = (r + 1u) & 0x3Fu;
        uint32_t pts = ((uint32_t)s->pts)   & 0xFFu;
        uint32_t w   = ((uint32_t)s->won)   & 0x3Fu;
        uint32_t l   = ((uint32_t)s->lost)  & 0x3Fu;
        uint32_t d   = ((uint32_t)s->drawn) & 0x3Fu;
        uint32_t gf  = ((uint32_t)s->gf)    & 0xFFFu;
        uint32_t ga  = ((uint32_t)s->ga)    & 0xFFFu;

        /* Exact bit layout proven from fcn_0323a336 & ML00000013 Comp #17 */
        uint32_t w1 = rk | (pts << 6) | (w << 14) | (l << 20) | (d << 26);
        uint32_t w2 = gf | (ga << 12);

        uintptr_t ep = sp + MD_STANDINGS_ENTRIES_OFF + r * 12u;
        *(uint32_t *)(ep + 0u) = tid;
        *(uint32_t *)(ep + 4u) = w1;
        *(uint32_t *)(ep + 8u) = w2;
    }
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
            uint32_t idx = tid & 0x3FFFu;
            uintptr_t tp = md + MD_OFF_TEAMS + idx * MD_TEAM_STRIDE + MD_TEAM_NAME_OFF;
            if (idx < 654 && !IsBadReadPtr((const void *)tp, EXP_NAME_LEN)) {
                memcpy(st->teams[i].name, (const void *)tp, EXP_NAME_LEN - 1);
                st->teams[i].name[EXP_NAME_LEN - 1] = '\0';
            }
        }
    }
}

/* True 5-table native sync: COMPS + MATCH_DAYS + MATCHES + CALENDAR + STANDINGS */
static int sync_native_5_tables(uintptr_t md, ExpState *st) {
    const uint16_t cid = st->cfg.comp_id;
    uintptr_t cp = find_comp_ptr(md, cid);
    if (!cp || !safe_write_ok(cp, MD_COMP_STRIDE)) {
        exp_log("sync skipped: comp #%u not found or read-only", cid);
        return -1;
    }

    uint16_t year = 2024;
    safe_read_u16(md + MD_OFF_TODAY_YEAR, &year);
    st->cfg.start_year = (year > 2000) ? year : 2024;
    load_real_teams_from_ml(md, st);
    exp_generate_schedule(st, NULL);

    /* 1) Retire old unplayed fixtures belonging to comp_id */
    uint8_t retired_mask[MD_MATCH_MAX];
    memset(retired_mask, 0, sizeof(retired_mask));
    uint32_t retired = 0;
    for (uint32_t i = 0; i < MD_MATCH_MAX; ++i) {
        uintptr_t mp = md + MD_OFF_MATCHES + i * MD_MATCH_STRIDE;
        uint16_t slot = 0xFFFFu, mcid = 0, flg = 0;
        if (!safe_read_u16(mp, &slot) || slot == 0xFFFFu) continue;
        safe_read_u16(mp + 4u, &mcid);
        safe_read_u16(mp + 6u, &flg);
        if (mcid == cid && !(flg & (1u << 14))) {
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

    /* 3) Reclaim MATCH_DAYS for comp_id + gather free ones */
    uint16_t md_pool[MD_MATCH_DAY_MAX];
    uint16_t md_free_n = 0;
    for (uint32_t m = 0; m < MD_MATCH_DAY_MAX; ++m) {
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + m * MD_MATCH_DAY_STRIDE;
        uint16_t mcid = 0, mcnt = 0;
        if (!safe_read_u16(mdp, &mcid) || !safe_read_u16(mdp + 0x204u, &mcnt)) continue;
        if (mcid == cid) {
            if (safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) {
                memset((void *)mdp, 0, MD_MATCH_DAY_STRIDE);
                for (uint32_t e = 0; e < MD_MAX_ENTRIES_PER_MD; ++e) {
                    uintptr_t ep = mdp + 4u + e * 0x20u;
                    *(uint16_t *)(ep + 0x08u) = 0xFFFFu;
                    *(uint16_t *)(ep + 0x0Au) = 0xFFFFu;
                    for (int z = 0; z < 4; ++z) *(uint32_t *)(ep + 0x10u + z * 4u) = 0x07F7FFFFu;
                }
                md_pool[md_free_n++] = (uint16_t)m;
            }
        } else if (mcnt == 0 && (mcid == 0 || mcid == 0xFFFFu)) {
            md_pool[md_free_n++] = (uint16_t)m;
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

    /* 5) Populate MATCH, MATCH_DAY, CALENDAR, COMP */
    uint32_t injected = 0, used_mds = 0;
    uint32_t max_native_mds = (st->num_rounds < 58u) ? st->num_rounds : 58u;
    for (uint32_t r = 0; r < max_native_mds && used_mds < md_free_n; ++r) {
        uint16_t md_idx = md_pool[used_mds];
        uintptr_t mdp = md + MD_OFF_MATCH_DAYS + (uint32_t)md_idx * MD_MATCH_DAY_STRIDE;
        if (!safe_write_ok(mdp, MD_MATCH_DAY_STRIDE)) break;
        *(uint16_t *)(mdp + 0x000u) = cid;
        *(uint16_t *)(mdp + 0x002u) = 0;

        uint16_t e_cnt = 0;
        for (uint32_t i = 0; i < st->num_fixtures && e_cnt < MD_MAX_ENTRIES_PER_MD; ++i) {
            ExpFixture *f = &st->fixtures[i];
            if (f->round_idx != r || injected >= free_n) continue;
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

    uint32_t f214 = *(uint32_t *)(cp + 0x214u);
    *(uint32_t *)(cp + 0x214u) = (f214 & ~(0x3Fu << 19)) | ((used_mds & 0x3Fu) << 19);
    uint32_t f21c = *(uint32_t *)(cp + 0x21Cu);
    f21c = (f21c & ~(0x7Fu << 16)) | (((uint32_t)st->cfg.num_teams & 0x7Fu) << 16);
    f21c = (f21c & ~(0x3u  << 30)) | (((uint32_t)st->cfg.legs & 0x3u) << 30);
    *(uint32_t *)(cp + 0x21Cu) = f21c;

    /* 6) Write native STANDINGS table (0xc2cbb8) so Konami's own Standings UI updates immediately */
    exp_compute_standings(st);
    write_native_standings(md, st);

    exp_log("native 5-table sync OK: comp=#%u retired=%u injected=%u/%u mds=%u",
            cid, retired, injected, st->num_fixtures, used_mds);
    return 0;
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

static void load_ini(const char *path) {
    g_ini.enabled   = GetPrivateProfileIntA("competition", "enabled", 1, path);
    g_ini.comp_id   = GetPrivateProfileIntA("competition", "comp_id", 17, path);
    g_ini.teams     = GetPrivateProfileIntA("competition", "teams", 24, path);
    g_ini.legs      = GetPrivateProfileIntA("competition", "legs", 2, path);
    g_ini.rounds    = GetPrivateProfileIntA("competition", "rounds", 8, path);
    g_ini.auto_sync = GetPrivateProfileIntA("competition", "auto_sync", 1, path);
    g_ini.seed      = (uint32_t)GetPrivateProfileIntA("competition", "seed", 202701, path);
    char fmt[32] = "round_robin";
    GetPrivateProfileStringA("competition", "format", "round_robin", fmt, sizeof(fmt), path);
    g_ini.format = eq_ci(fmt, "swiss") ? EXP_FMT_SWISS : EXP_FMT_ROUND_ROBIN;
    GetPrivateProfileStringA("competition", "state_file", "pes17_expander_state.bin", g_ini.state_path, sizeof(g_ini.state_path), path);
    if (g_ini.teams > (int)MD_STANDINGS_MAX_TEAMS) {
        exp_log("note: clamping native UI teams %d -> 32 (Konami standings struct cap)", g_ini.teams);
        g_ini.teams = (int)MD_STANDINGS_MAX_TEAMS;
    }
}

static DWORD WINAPI worker_thread(LPVOID param) {
    (void)param;
    exp_config_default(&g_state.cfg);
    g_state.cfg.comp_id    = (uint16_t)g_ini.comp_id;
    g_state.cfg.format     = (uint8_t)g_ini.format;
    g_state.cfg.num_teams  = (uint8_t)g_ini.teams;
    g_state.cfg.legs       = (uint8_t)g_ini.legs;
    g_state.cfg.num_rounds = (uint8_t)g_ini.rounds;
    g_state.cfg.seed       = g_ini.seed;
    exp_init_default_teams(&g_state, g_state.cfg.num_teams);

    int synced = 0;
    while (g_running) {
        uintptr_t md = get_ml_mode_data();
        if (md && g_ini.auto_sync && !synced) {
            if (sync_native_5_tables(md, &g_state) == 0) {
                synced = 1;
                char full_state[MAX_PATH];
                snprintf(full_state, sizeof(full_state), "%s\\%s", g_base_dir, g_ini.state_path);
                exp_save_file(&g_state, full_state);
            }
        }
        Sleep(1000);
    }
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hinst);
        GetModuleFileNameA(hinst, g_base_dir, sizeof(g_base_dir));
        char *slash = strrchr(g_base_dir, '\\');
        if (slash) *slash = '\0';
        char ini_path[MAX_PATH], log_path[MAX_PATH];
        snprintf(ini_path, sizeof(ini_path), "%s\\pes17_expander.ini", g_base_dir);
        snprintf(log_path, sizeof(log_path), "%s\\pes17_expander.log", g_base_dir);
        g_log_fp = fopen(log_path, "a");
        load_ini(ini_path);
        exp_log("pes17_expander native 5-table engine loaded (enabled=%d comp=%d fmt=%d teams=%d)",
                g_ini.enabled, g_ini.comp_id, g_ini.format, g_ini.teams);
        if (!g_ini.enabled) return TRUE;
        g_running = 1;
        g_thread = CreateThread(NULL, 0, worker_thread, NULL, 0, NULL);
    } else if (reason == DLL_PROCESS_DETACH) {
        g_running = 0;
        if (g_thread) { WaitForSingleObject(g_thread, 2000); CloseHandle(g_thread); g_thread = NULL; }
        if (g_log_fp) { fclose(g_log_fp); g_log_fp = NULL; }
    }
    return TRUE;
}

#endif /* _WIN32 */
