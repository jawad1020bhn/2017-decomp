/*
 * pes17_swiss_dll.c — Native 32-bit Windows DLL / ASI Plugin for PES 2017 (1.04 & 1.05)
 *
 * Transforms PES 2017 Master League's UEFA Champions League into the modern
 * 2024+ Swiss Format:
 *   - 36 clubs (32 stock UCL clubs + top 4 ranked non-UCL European clubs)
 *   - 4 pots of 9, 8 matchdays, 144 League Phase matches (MD1-6 Sep-Dec, MD7-8 Jan)
 *   - Uses genuine UCL competition id (600) so anthems/scoreboards/commentary stay UCL
 *   - Knockout Phase Play-offs (9th-24th, 8 two-legged seeded ties, mid-February)
 *   - Seeds Top 8 + 8 Play-off winners into native UCL Knockout (id=4)
 *   - Zero match-time FPS cost (runs only in ML menus / advancement hooks)
 *
 * Build (Windows 32-bit, MinGW-w64):
 *   i686-w64-mingw32-gcc -shared -O2 -Wall -Wextra -s \
 *       pes17_swiss_dll.c swiss_core.c -o pes17_swiss.dll \
 *       -Wl,--out-implib,libpes17_swiss.a
 *   (Copy pes17_swiss.dll -> pes17_swiss.asi for Ultimate ASI Loader!)
 *
 * Compatible with:
 *   - Ultimate ASI Loader (drop pes17_swiss.asi next to PES2017.exe)
 *   - Any standard Win32 DLL loader or Sider ffi.load("pes17_swiss.dll")
 */

#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "swiss_core.h"
#include "pes17_swiss_overlay.h"

/* ---------------- Verified PES 2017 1.04 / 1.05 Addresses ----------------
 * From MASTER_LEAGUE.md and COMPATIBILITY.md (.text/.data byte-identical
 * between 1.04.00 and 1.05.00).
 */
#define ADDR_MODE_OBJECT_PTR  0x026503e0u
#define ADDR_MODE_SELECT_PTR  0x0264f3e8u
#define ADDR_MODE_KIND_TABLE  0x0251d408u
#define ADDR_ADVANCE_COMP     0x036f928du /* void __cdecl fcn_036f928d(int comp_id) */

/* Mode data offsets (from *(mode_object + 0x30)) */
#define MD_OFF_TEAMS          0x00481be0u /* <= 654 x 0x520 (fcn_0381e428) */
#define MD_OFF_COMPS          0x00552e80u /* 300 x 0x224 */
#define MD_OFF_TEAM_COUNT     0x005fece0u /* u32 */
#define MD_OFF_COMP_COUNT     0x005fece8u /* u32 */
#define MD_OFF_MATCHES        0x006f154cu /* 9000 x 0x24c */
#define MD_OFF_CALENDAR       0x00bfd52cu /* 365 x 0x214 (MASTER_LEAGUE.md §4.1) */
#define MD_OFF_TODAY_DAY      0x00c2cbb0u /* u16 0..364 */
#define MD_OFF_TODAY_YEAR     0x00c2cbb2u /* u16 */
#define MD_OFF_RANKING        0x00cc84ccu /* 499 x 0x10 */
#define MD_OFF_RANK_COUNT     0x00ccad6cu /* 0xcc84cc + 0x28a0 */

#define CAL_DAYS              365u
#define CAL_STRIDE            0x214u
#define CAL_MAX_MATCHES       200u

#define TEAM_STRIDE           0x520u
#define MAX_TEAMS             654u

#define COMP_STRIDE           0x224u
#define MAX_COMPS             300u
#define MATCH_STRIDE          0x24cu
#define MAX_MATCHES           9000u
#define RANK_STRIDE           0x10u
#define MAX_RANKS             499u

#define MODE_KIND_ML          12u
#define CID_UCL_PLAYOFF       2u
#define CID_UCL_GS            3u
#define CID_UCL_KO            4u
#define CID_UCL_GROUP_A       600u
#define CID_UCL_GROUP_H       607u

/* ---------------- Configuration ---------------- */

typedef struct {
    int  enabled;
    int  auto_expand_to_36;
    int  enforce_nation_rule;
    int  log_enabled;
    int  overlay_enabled;
    int  overlay_toggle_vk; /* default VK_TAB (0x09) */
    int  hotkey_export_vk;  /* default VK_F9 (0x78) */
    int  md_month[SWISS_MATCHDAYS];
    int  md_day[SWISS_MATCHDAYS];
    int  po_leg1_month;
    int  po_leg1_day;
    int  po_leg2_month;
    int  po_leg2_day;
    char state_path[MAX_PATH];
    char export_txt[MAX_PATH];
    char export_csv[MAX_PATH];
    char log_path[MAX_PATH];
} SwissConfig;

static SwissConfig g_cfg;
static SwissState  g_state;
static CRITICAL_SECTION g_lock;
static volatile LONG g_running = 0;
static HANDLE g_worker = NULL;

/* Inline hook trampoline state for fcn_036f928d */
typedef void (__cdecl *FnAdvanceComp)(int32_t comp_id);
static FnAdvanceComp g_orig_advance = NULL;
static uint8_t g_orig_bytes[16];
static size_t  g_hook_len = 0;
static uint8_t *g_trampoline = NULL;
static int g_hook_installed = 0;

/* ---------------- Logging ---------------- */

static void swiss_log(const char *fmt, ...) {
    if (!g_cfg.log_enabled || !g_cfg.log_path[0]) return;
    FILE *fp = fopen(g_cfg.log_path, "a");
    if (!fp) return;
    SYSTEMTIME st;
    GetLocalTime(&st);
    fprintf(fp, "[%04d-%02d-%02d %02d:%02d:%02d] ",
            st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(fp, fmt, ap);
    va_end(ap);
    fprintf(fp, "\n");
    fclose(fp);
}

/* ---------------- INI Loader ---------------- */

static void load_config(HMODULE self) {
    char dir[MAX_PATH] = {0};
    GetModuleFileNameA(self, dir, MAX_PATH);
    char *slash = strrchr(dir, '\\');
    if (slash) *(slash + 1) = '\0';

    char ini[MAX_PATH];
    snprintf(ini, sizeof(ini), "%spes17_swiss.ini", dir);

    g_cfg.enabled             = GetPrivateProfileIntA("swiss", "enabled", 1, ini);
    g_cfg.auto_expand_to_36   = GetPrivateProfileIntA("swiss", "auto_expand_to_36", 1, ini);
    g_cfg.enforce_nation_rule = GetPrivateProfileIntA("swiss", "enforce_nation_rule", 1, ini);
    g_cfg.log_enabled         = GetPrivateProfileIntA("swiss", "log_enabled", 1, ini);
    g_cfg.overlay_enabled     = GetPrivateProfileIntA("swiss", "overlay_enabled", 1, ini);
    g_cfg.overlay_toggle_vk   = GetPrivateProfileIntA("swiss", "overlay_toggle_vk", VK_TAB, ini);
    g_cfg.hotkey_export_vk    = GetPrivateProfileIntA("swiss", "hotkey_export_vk", VK_F9, ini);

    /* Matchday dates: MD1-MD6 match stock PES 2017 UCL dates; MD7-MD8 sit in late Jan */
    static const int def_mo[SWISS_MATCHDAYS] = {  9,  9, 10, 11, 11, 12,  1,  1 };
    static const int def_dy[SWISS_MATCHDAYS] = { 15, 29, 20,  3, 24,  8, 21, 28 };
    for (int i = 0; i < SWISS_MATCHDAYS; ++i) {
        char km[16], kd[16];
        snprintf(km, sizeof(km), "md%d_month", i + 1);
        snprintf(kd, sizeof(kd), "md%d_day", i + 1);
        g_cfg.md_month[i] = GetPrivateProfileIntA("dates", km, def_mo[i], ini);
        g_cfg.md_day[i]   = GetPrivateProfileIntA("dates", kd, def_dy[i], ini);
    }
    g_cfg.po_leg1_month = GetPrivateProfileIntA("dates", "po_leg1_month", 2, ini);
    g_cfg.po_leg1_day   = GetPrivateProfileIntA("dates", "po_leg1_day",  12, ini);
    g_cfg.po_leg2_month = GetPrivateProfileIntA("dates", "po_leg2_month", 2, ini);
    g_cfg.po_leg2_day   = GetPrivateProfileIntA("dates", "po_leg2_day",  19, ini);

    snprintf(g_cfg.state_path, sizeof(g_cfg.state_path), "%spes17_swiss_state.bin", dir);
    snprintf(g_cfg.export_txt, sizeof(g_cfg.export_txt), "%spes17_swiss_table.txt", dir);
    snprintf(g_cfg.export_csv, sizeof(g_cfg.export_csv), "%spes17_swiss_table.csv", dir);
    snprintf(g_cfg.log_path,   sizeof(g_cfg.log_path),   "%spes17_swiss.log", dir);
}

/* ---------------- Safe Memory Helpers ---------------- */

static int safe_read_ptr(uintptr_t addr, uintptr_t *out) {
    if (!addr || IsBadReadPtr((const void *)addr, sizeof(uintptr_t))) return 0;
    *out = *(const uintptr_t *)addr;
    return (*out != 0);
}

static uintptr_t get_ml_mode_data(void) {
    uintptr_t sel = 0, obj = 0, data = 0;
    if (!safe_read_ptr(ADDR_MODE_SELECT_PTR, &sel)) return 0;
    if (IsBadReadPtr((const void *)(sel + 0x20), 4)) return 0;
    uint32_t mode_num = *(const uint32_t *)(sel + 0x20);
    if (mode_num >= 70u) return 0;
    if (IsBadReadPtr((const void *)(ADDR_MODE_KIND_TABLE + mode_num * 4), 4)) return 0;
    uint32_t kind = *(const uint32_t *)(ADDR_MODE_KIND_TABLE + mode_num * 4);
    if (kind != MODE_KIND_ML) return 0;

    if (!safe_read_ptr(ADDR_MODE_OBJECT_PTR, &obj)) return 0;
    if (!safe_read_ptr(obj + 0x30, &data)) return 0;
    return data;
}

static uint8_t *find_comp(uintptr_t md, uint16_t cid) {
    if (IsBadReadPtr((const void *)(md + MD_OFF_COMP_COUNT), 4)) return NULL;
    uint32_t cnt = *(const uint32_t *)(md + MD_OFF_COMP_COUNT);
    if (cnt > MAX_COMPS) cnt = MAX_COMPS;
    uint8_t *base = (uint8_t *)(md + MD_OFF_COMPS);
    for (uint32_t i = 0; i < cnt; ++i) {
        uint8_t *rec = base + i * COMP_STRIDE;
        if (*(const uint16_t *)rec == cid) return rec;
    }
    return NULL;
}

static uint8_t *match_rec(uintptr_t md, uint16_t slot) {
    if (slot >= MAX_MATCHES) return NULL;
    return (uint8_t *)(md + MD_OFF_MATCHES + (size_t)slot * MATCH_STRIDE);
}

static int count_free_matches(uintptr_t md) {
    int free_cnt = 0;
    for (uint32_t i = 0; i < MAX_MATCHES; ++i) {
        uint8_t *m = match_rec(md, (uint16_t)i);
        if (*(const uint16_t *)m == 0xffffu) free_cnt++;
    }
    return free_cnt;
}

static uint16_t alloc_free_match(uintptr_t md) {
    for (uint32_t i = 0; i < MAX_MATCHES; ++i) {
        uint8_t *m = match_rec(md, (uint16_t)i);
        if (*(const uint16_t *)m == 0xffffu) return (uint16_t)i;
    }
    return 0xffffu;
}

static void write_match_record(uintptr_t md, uint16_t slot, uint16_t comp_id,
                               uint16_t round, uint16_t year, uint8_t mo, uint8_t dy,
                               uint32_t home_id, uint32_t away_id) {
    uint8_t *m = match_rec(md, slot);
    if (!m || IsBadWritePtr(m, 0x20)) return;
    *(uint16_t *)(m + 0x00) = slot;
    *(uint16_t *)(m + 0x02) = 0;
    *(uint16_t *)(m + 0x04) = comp_id;
    *(uint16_t *)(m + 0x06) = (uint16_t)(0x2000u | (round & 0x0fffu));
    *(uint16_t *)(m + 0x08) = year;
    *(uint8_t  *)(m + 0x0a) = mo;
    *(uint8_t  *)(m + 0x0b) = dy;
    *(uint32_t *)(m + 0x0c) = home_id;
    *(uint32_t *)(m + 0x10) = away_id;
    *(uint8_t  *)(m + 0x14) = 0;
    *(uint8_t  *)(m + 0x15) = 0;
    *(uint8_t  *)(m + 0x16) = 0;
    *(uint8_t  *)(m + 0x17) = 0;
    *(uint8_t  *)(m + 0x18) = 0;
    *(uint8_t  *)(m + 0x19) = 0;
    *(uint16_t *)(m + 0x1a) = 0;
    *(uint16_t *)(m + 0x1c) = 0xffffu;
    *(uint16_t *)(m + 0x1e) = 0;
}

static void free_match_record(uintptr_t md, uint16_t slot) {
    uint8_t *m = match_rec(md, slot);
    if (!m || IsBadWritePtr(m, 0x20)) return;
    *(uint16_t *)(m + 0x00) = 0xffffu;
    *(uint16_t *)(m + 0x04) = 0xffffu;
}

/* ---------------- Calendar Sync (mode_data + 0xbfd52c, 365 x 0x214) ----------------
 * Exact month table from PES 2017 0x0216bb60 (verified 6/6 on ML00000013):
 *   Sep 15 = 257, Sep 29 = 271, Oct 20 = 292, Nov 3 = 306, Nov 24 = 327, Dec 8 = 341.
 */
static int date_to_day(int month, int day) {
    static const int m_start[12] = { 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334 };
    static const int m_days[12]  = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
    if (month < 1 || month > 12) return -1;
    if (day < 1) day = 1;
    if (day > m_days[month - 1]) day = m_days[month - 1];
    return m_start[month - 1] + (day - 1);
}

static uint8_t *cal_day_rec(uintptr_t md, int day_idx) {
    if (day_idx < 0 || day_idx >= (int)CAL_DAYS) return NULL;
    return (uint8_t *)(md + MD_OFF_CALENDAR + (size_t)day_idx * CAL_STRIDE);
}

static int cal_remove_slot_set(uintptr_t md, const uint8_t *is_removed) {
    int removed = 0;
    for (int d = 0; d < (int)CAL_DAYS; ++d) {
        uint8_t *c = cal_day_rec(md, d);
        if (!c || IsBadWritePtr(c, 0x192)) continue;
        int16_t *slots = (int16_t *)c;
        uint16_t cnt = *(const uint16_t *)(c + 0x190);
        if (cnt > CAL_MAX_MATCHES) cnt = CAL_MAX_MATCHES;
        uint16_t dst = 0;
        for (uint16_t j = 0; j < cnt; ++j) {
            int16_t s = slots[j];
            if (s >= 0 && s < (int)MAX_MATCHES && is_removed[s]) {
                removed++;
                continue;
            }
            slots[dst++] = s;
        }
        if (dst != cnt) {
            for (uint16_t j = dst; j < CAL_MAX_MATCHES; ++j) slots[j] = -1;
            *(uint16_t *)(c + 0x190) = dst;
        }
    }
    return removed;
}

static int cal_has_slot(uintptr_t md, uint16_t slot) {
    for (int d = 0; d < (int)CAL_DAYS; ++d) {
        const uint8_t *c = cal_day_rec(md, d);
        if (!c || IsBadReadPtr(c, 0x192)) continue;
        const int16_t *slots = (const int16_t *)c;
        uint16_t cnt = *(const uint16_t *)(c + 0x190);
        if (cnt > CAL_MAX_MATCHES) cnt = CAL_MAX_MATCHES;
        for (uint16_t j = 0; j < cnt; ++j) {
            if (slots[j] == (int16_t)slot) return 1;
        }
    }
    return 0;
}

static int cal_add_slot(uintptr_t md, int pref_day, uint16_t slot) {
    if (pref_day < 0 || pref_day >= (int)CAL_DAYS) return 0;
    /* Try preferred day first, then +/-1..3 days if a day hits the 200-match cap */
    static const int offsets[] = { 0, 1, -1, 2, -2, 3, -3 };
    for (size_t k = 0; k < sizeof(offsets) / sizeof(offsets[0]); ++k) {
        int d = pref_day + offsets[k];
        if (d < 0 || d >= (int)CAL_DAYS) continue;
        uint8_t *c = cal_day_rec(md, d);
        if (!c || IsBadWritePtr(c, 0x192)) continue;
        int16_t *slots = (int16_t *)c;
        uint16_t cnt = *(const uint16_t *)(c + 0x190);
        if (cnt > CAL_MAX_MATCHES) continue;
        for (uint16_t j = 0; j < cnt; ++j) {
            if (slots[j] == (int16_t)slot) return 1;
        }
        if (cnt < CAL_MAX_MATCHES) {
            slots[cnt] = (int16_t)slot;
            *(uint16_t *)(c + 0x190) = (uint16_t)(cnt + 1);
            return 1;
        }
    }
    return 0;
}

static int ensure_swiss_calendar_linked(uintptr_t md) {
    int added = 0;
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) {
        const SwissMatch *sm = &g_state.lp_matches[i];
        if (sm->match_slot >= MAX_MATCHES) continue;
        if (!cal_has_slot(md, sm->match_slot)) {
            int d = date_to_day(sm->month, sm->day);
            if (cal_add_slot(md, d, sm->match_slot)) added++;
        }
    }
    if (g_state.phase >= SWISS_PHASE_PLAYOFFS_ACTIVE) {
        for (int i = 0; i < SWISS_PO_MATCHES; ++i) {
            const SwissMatch *sm = &g_state.po_matches[i];
            if (sm->match_slot >= MAX_MATCHES) continue;
            if (!cal_has_slot(md, sm->match_slot)) {
                int d = date_to_day(sm->month, sm->day);
                if (cal_add_slot(md, d, sm->match_slot)) added++;
            }
        }
    }
    return added;
}

static int count_stock_ucl_gs(uintptr_t md, int *out_played) {
    int total = 0, played = 0;
    for (uint32_t i = 0; i < MAX_MATCHES; ++i) {
        const uint8_t *m = match_rec(md, (uint16_t)i);
        if (!m || IsBadReadPtr(m, 0x20)) continue;
        uint16_t num = *(const uint16_t *)m;
        uint16_t cid = *(const uint16_t *)(m + 0x04);
        if (num != 0xffffu && cid >= CID_UCL_GROUP_A && cid <= CID_UCL_GROUP_H) {
            total++;
            uint16_t flags = *(const uint16_t *)(m + 0x06);
            if ((flags >> 14) & 1u) played++;
        }
    }
    if (out_played) *out_played = played;
    return total;
}

static int verify_state_matches_in_md(uintptr_t md) {
    if (g_state.phase == SWISS_PHASE_IDLE) return 0;
    int valid = 0;
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) {
        const SwissMatch *sm = &g_state.lp_matches[i];
        if (sm->match_slot >= MAX_MATCHES) continue;
        const uint8_t *m = match_rec(md, sm->match_slot);
        if (!m || IsBadReadPtr(m, 0x20)) continue;
        uint16_t num = *(const uint16_t *)m;
        uint16_t cid = *(const uint16_t *)(m + 0x04);
        uint32_t hid = *(const uint32_t *)(m + 0x0c);
        uint32_t aid = *(const uint32_t *)(m + 0x10);
        if (num != 0xffffu && cid == CID_UCL_GROUP_A &&
            hid == g_state.teams[sm->home_slot].packed_id &&
            aid == g_state.teams[sm->away_slot].packed_id) {
            valid++;
        }
    }
    return (valid >= SWISS_LP_MATCHES / 2);
}

static uint16_t rebind_match_slot(uintptr_t md, uint16_t comp_id, uint16_t round,
                                  uint32_t home_id, uint32_t away_id) {
    for (uint32_t i = 0; i < MAX_MATCHES; ++i) {
        const uint8_t *m = match_rec(md, (uint16_t)i);
        if (!m || IsBadReadPtr(m, 0x20)) continue;
        if (*(const uint16_t *)m == 0xffffu) continue;
        if (*(const uint16_t *)(m + 0x04) != comp_id) continue;
        if ((*(const uint16_t *)(m + 0x06) & 0x0fffu) != round) continue;
        if (*(const uint32_t *)(m + 0x0c) == home_id &&
            *(const uint32_t *)(m + 0x10) == away_id) {
            return (uint16_t)i;
        }
    }
    return 0xffffu;
}

/* ---------------- Collect 36 UCL Clubs ---------------- */

static void read_club_name(uintptr_t md, uint16_t idx, char out[32]) {
    snprintf(out, 32, "Club_%03u", idx);
    if (idx >= MAX_TEAMS) return;
    const uint8_t *t = (const uint8_t *)(md + MD_OFF_TEAMS + (size_t)idx * TEAM_STRIDE);
    if (IsBadReadPtr(t + 0x4a, 32)) return;
    char tmp[32];
    int len = 0;
    for (int i = 0; i < 31; ++i) {
        unsigned char c = t[0x4a + i];
        if (c == 0) break;
        if (c < 0x20 || c > 0x7e) { len = 0; break; }
        tmp[len++] = (char)c;
    }
    if (len >= 2) {
        tmp[len] = '\0';
        snprintf(out, 32, "%s", tmp);
    }
}

static uint16_t lookup_rank_pos(uintptr_t md, uint16_t table_idx) {
    if (IsBadReadPtr((const void *)(md + MD_OFF_RANK_COUNT), 4)) return 999;
    uint32_t rcnt = *(const uint32_t *)(md + MD_OFF_RANK_COUNT);
    if (rcnt > MAX_RANKS) rcnt = MAX_RANKS;
    const uint8_t *rbase = (const uint8_t *)(md + MD_OFF_RANKING);
    for (uint32_t i = 0; i < rcnt; ++i) {
        const uint8_t *r = rbase + i * RANK_STRIDE;
        uint32_t cid = *(const uint32_t *)r;
        if ((cid & 0x3fffu) == table_idx) {
            return *(const uint16_t *)(r + 4);
        }
    }
    return 999;
}

static int collect_ucl_36(uintptr_t md, SwissTeam out[SWISS_NUM_TEAMS]) {
    uint8_t *comp3 = find_comp(md, CID_UCL_GS);
    if (!comp3) return 0;

    uint32_t nteams = (*(const uint32_t *)(comp3 + 0x21c) >> 16) & 0x7fu;
    if (nteams > 32) nteams = 32;
    if (nteams < 24) {
        swiss_log("UCL comp 3 has only %u teams (expected 32); skipping", nteams);
        return 0;
    }

    memset(out, 0, sizeof(SwissTeam) * SWISS_NUM_TEAMS);
    uint8_t used_idx[16384];
    memset(used_idx, 0, sizeof(used_idx));

    int count = 0;
    for (uint32_t i = 0; i < nteams && count < SWISS_NUM_TEAMS; ++i) {
        uint32_t pid = *(const uint32_t *)(comp3 + 0x148 + i * 4);
        uint16_t idx = (uint16_t)(pid & 0x3fffu);
        if (pid == 0xffffffffu || used_idx[idx]) continue;
        used_idx[idx] = 1;
        out[count].packed_id = pid;
        out[count].table_idx = idx;
        out[count].rank_pos  = lookup_rank_pos(md, idx);
        out[count].is_expansion = 0;
        read_club_name(md, idx, out[count].name);
        count++;
    }

    /* Expand 32 -> 36 using top-ranked non-UCL clubs from ML ranking table */
    if (g_cfg.auto_expand_to_36 && count < SWISS_NUM_TEAMS) {
        uint32_t rcnt = *(const uint32_t *)(md + MD_OFF_RANK_COUNT);
        if (rcnt > MAX_RANKS) rcnt = MAX_RANKS;
        const uint8_t *rbase = (const uint8_t *)(md + MD_OFF_RANKING);
        for (uint32_t i = 0; i < rcnt && count < SWISS_NUM_TEAMS; ++i) {
            const uint8_t *r = rbase + i * RANK_STRIDE;
            uint32_t pid = *(const uint32_t *)r;
            uint16_t idx = (uint16_t)(pid & 0x3fffu);
            if (pid == 0 || pid == 0xffffffffu || idx >= 16384 || used_idx[idx]) continue;
            used_idx[idx] = 1;
            out[count].packed_id = pid;
            out[count].table_idx = idx;
            out[count].rank_pos  = *(const uint16_t *)(r + 4);
            out[count].is_expansion = 1;
            read_club_name(md, idx, out[count].name);
            count++;
        }
    }

    return (count == SWISS_NUM_TEAMS);
}

/* ---------------- Core Integration Routines ---------------- */

static void apply_swiss_season(uintptr_t md) {
    uint16_t cur_year = *(const uint16_t *)(md + MD_OFF_TODAY_YEAR);
    int stock_played = 0;
    int stock_total = count_stock_ucl_gs(md, &stock_played);
    if (stock_played > 0) {
        swiss_log("Stock UCL already has %d/%d played matches — skipping overwrite", stock_played, stock_total);
        return;
    }

    int free_slots = count_free_matches(md);
    if (free_slots + stock_total < SWISS_LP_MATCHES) {
        swiss_log("Not enough match slots (free=%d + stock=%d < 144); aborting Swiss build",
                  free_slots, stock_total);
        return;
    }

    SwissTeam teams[SWISS_NUM_TEAMS];
    if (!collect_ucl_36(md, teams)) {
        swiss_log("Failed to collect 36 UCL clubs");
        return;
    }

    uint32_t seed = (uint32_t)cur_year * 2654435761u ^ 0x51a9c3e7u;
    if (!swiss_init_state(&g_state, cur_year, seed, teams)) return;

    SwissDrawOptions opt;
    opt.enforce_nation_rule = g_cfg.enforce_nation_rule;
    opt.max_attempts = 200;
    SwissDrawReport rep;
    if (!swiss_generate_draw(&g_state, &opt, &rep) || !rep.ok) {
        swiss_log("Swiss draw generation FAILED (ok=%d)", rep.ok);
        return;
    }

    /* Release stock UCL Group Stage (600..607) match records AND strip them from the 365-day calendar */
    static uint8_t freed_bitmap[MAX_MATCHES];
    memset(freed_bitmap, 0, sizeof(freed_bitmap));
    uint16_t freed_list[512];
    int freed = 0;
    for (uint32_t i = 0; i < MAX_MATCHES; ++i) {
        uint8_t *m = match_rec(md, (uint16_t)i);
        if (!m || IsBadReadPtr(m, 0x20)) continue;
        uint16_t num = *(const uint16_t *)m;
        uint16_t cid = *(const uint16_t *)(m + 0x04);
        if (num != 0xffffu && cid >= CID_UCL_GROUP_A && cid <= CID_UCL_GROUP_H) {
            free_match_record(md, (uint16_t)i);
            freed_bitmap[i] = 1;
            if (freed < 512) freed_list[freed] = (uint16_t)i;
            freed++;
        }
    }
    int cal_removed = cal_remove_slot_set(md, freed_bitmap);

    /* Write all 144 Swiss League Phase fixtures (reuse freed stock slots first)
     * AND insert every single slot into PES 2017's live 365-day calendar (+0xbfd52c)! */
    int written = 0, cal_added = 0, reuse_idx = 0;
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) {
        uint16_t slot = (reuse_idx < freed) ? freed_list[reuse_idx++] : alloc_free_match(md);
        if (slot == 0xffffu) {
            swiss_log("Ran out of match slots at fixture %d!", i);
            break;
        }
        SwissMatch *sm = &g_state.lp_matches[i];
        int mo = g_cfg.md_month[sm->round];
        int dy = g_cfg.md_day[sm->round];
        uint16_t yr = (mo >= 7) ? cur_year : (uint16_t)(cur_year + 1);
        sm->year = yr;
        sm->month = (uint8_t)mo;
        sm->day = (uint8_t)dy;
        sm->match_slot = slot;

        write_match_record(md, slot, CID_UCL_GROUP_A, sm->round, yr, (uint8_t)mo, (uint8_t)dy,
                           g_state.teams[sm->home_slot].packed_id,
                           g_state.teams[sm->away_slot].packed_id);
        int day_idx = date_to_day(mo, dy);
        if (cal_add_slot(md, day_idx, slot)) cal_added++;
        written++;
    }

    swiss_state_save(&g_state, g_cfg.state_path);
    swiss_export_txt(&g_state, g_cfg.export_txt);
    swiss_export_csv(&g_state, g_cfg.export_csv);
    swiss_overlay_update_state(&g_state);
    /* Keep overlay HIDDEN by default so menus stay clean; user toggles with TAB */
    swiss_log("Built UCL Swiss %u/%u: freed=%d stock (cal_rm=%d), wrote=%d/144 Swiss (cal_add=%d/144). Press TAB for Table/Schedule!",
              cur_year, cur_year + 1, freed, cal_removed, written, cal_added);
}

static void sync_results_and_advance(uintptr_t md) {
    if (g_state.phase == SWISS_PHASE_IDLE) return;

    int changed = 0;
    /* Sync League Phase results from match records (with slot re-bind fallback) */
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) {
        SwissMatch *sm = &g_state.lp_matches[i];
        if (sm->played) continue;
        if (sm->match_slot >= MAX_MATCHES ||
            *(const uint16_t *)(match_rec(md, sm->match_slot) + 0x04) != CID_UCL_GROUP_A) {
            uint16_t found = rebind_match_slot(md, CID_UCL_GROUP_A, sm->round,
                                               g_state.teams[sm->home_slot].packed_id,
                                               g_state.teams[sm->away_slot].packed_id);
            if (found != 0xffffu) {
                sm->match_slot = found;
                changed = 1;
            } else {
                continue;
            }
        }
        const uint8_t *m = match_rec(md, sm->match_slot);
        if (!m || IsBadReadPtr(m, 0x20)) continue;
        uint16_t flags = *(const uint16_t *)(m + 0x06);
        if ((flags >> 14) & 1u) {
            sm->home_goals = *(const uint8_t *)(m + 0x14);
            sm->away_goals = *(const uint8_t *)(m + 0x17);
            sm->played = 1;
            changed = 1;
        }
    }

    /* When LP completes, generate & write Knockout Phase Play-offs (9th-24th) AND insert into calendar */
    if (g_state.phase == SWISS_PHASE_LEAGUE_ACTIVE && swiss_lp_complete(&g_state)) {
        if (swiss_generate_playoffs(&g_state, g_state.seed ^ 0x4b4f504fu)) {
            uint16_t yr = (uint16_t)(g_state.season_year + 1);
            int po_cal = 0;
            for (int i = 0; i < SWISS_PO_MATCHES; ++i) {
                SwissMatch *sm = &g_state.po_matches[i];
                uint16_t slot = alloc_free_match(md);
                if (slot == 0xffffu) break;
                int leg2 = (sm->round == 9);
                sm->year = yr;
                sm->month = (uint8_t)(leg2 ? g_cfg.po_leg2_month : g_cfg.po_leg1_month);
                sm->day   = (uint8_t)(leg2 ? g_cfg.po_leg2_day   : g_cfg.po_leg1_day);
                sm->match_slot = slot;
                write_match_record(md, slot, CID_UCL_GROUP_A, sm->round,
                                   sm->year, sm->month, sm->day,
                                   g_state.teams[sm->home_slot].packed_id,
                                   g_state.teams[sm->away_slot].packed_id);
                if (cal_add_slot(md, date_to_day(sm->month, sm->day), slot)) po_cal++;
            }
            swiss_log("Generated 8 UCL Swiss Knockout Phase Play-off ties (16 matches, cal_add=%d/16)", po_cal);
            changed = 1;
        }
    }

    /* Sync Play-off results */
    if (g_state.phase == SWISS_PHASE_PLAYOFFS_ACTIVE) {
        for (int i = 0; i < SWISS_PO_MATCHES; ++i) {
            SwissMatch *sm = &g_state.po_matches[i];
            if (sm->played || sm->match_slot >= MAX_MATCHES) continue;
            const uint8_t *m = match_rec(md, sm->match_slot);
            if (!m || IsBadReadPtr(m, 0x20)) continue;
            uint16_t flags = *(const uint16_t *)(m + 0x06);
            if ((flags >> 14) & 1u) {
                sm->home_goals = *(const uint8_t *)(m + 0x14);
                sm->away_goals = *(const uint8_t *)(m + 0x17);
                sm->played = 1;
                changed = 1;
            }
        }
        if (swiss_build_r16_teams(&g_state)) {
            uint8_t *comp4 = find_comp(md, CID_UCL_KO);
            if (comp4 && !IsBadWritePtr(comp4 + 0x148, SWISS_R16_TEAMS * 4)) {
                for (int i = 0; i < SWISS_R16_TEAMS; ++i) {
                    *(uint32_t *)(comp4 + 0x148 + i * 4) = g_state.r16_packed_ids[i];
                }
                g_state.phase = SWISS_PHASE_R16_SEEDED;
                swiss_log("Seeded 16 Swiss qualifiers (Top 8 + 8 PO winners) into UCL KO (id=4)");
            }
            changed = 1;
        }
    }

    if (changed) {
        swiss_state_save(&g_state, g_cfg.state_path);
        swiss_export_txt(&g_state, g_cfg.export_txt);
        swiss_export_csv(&g_state, g_cfg.export_csv);
        swiss_overlay_update_state(&g_state);
    }
}

/* ---------------- Hook on fcn_036f928d ---------------- */

/*
 * Post-hook invoked safely after original fcn_036f928d finishes.
 */
static volatile LONG g_hook_calls = 0;

void __cdecl on_advance_comp_post(int32_t comp_id, uint32_t esp_delta) {
    LONG n = InterlockedIncrement(&g_hook_calls);
    uint16_t cid = (uint16_t)(comp_id & 0xffff);
    if (n <= 8 || cid == CID_UCL_PLAYOFF || cid == CID_UCL_GS || cid == CID_UCL_KO) {
        swiss_log("fcn_036f928d #%ld cid=%u (0x%x) esp_delta=%u", (long)n, cid, cid, esp_delta);
    }
    if (!g_cfg.enabled) return;

    if (cid == CID_UCL_PLAYOFF || cid == CID_UCL_GS) {
        EnterCriticalSection(&g_lock);
        uintptr_t md = get_ml_mode_data();
        if (md) {
            uint16_t yr = *(const uint16_t *)(md + MD_OFF_TODAY_YEAR);
            if (g_state.phase == SWISS_PHASE_IDLE || g_state.season_year != yr) {
                swiss_log("Hook triggered for comp_id=%u (year=%u)", cid, yr);
                apply_swiss_season(md);
            }
        }
        LeaveCriticalSection(&g_lock);
    }
}

/*
 * Calling-convention-agnostic trampoline wrapper for fcn_036f928d.
 *
 * Real crash telemetry on PES2017.exe showed eip=0x00000043 (comp_id=67!)
 * right after returning from hook_advance_comp with -O2/-fomit-frame-pointer:
 * if fcn_036f928d cleans its stack argument (__stdcall, ret 4) while the hook
 * assumed __cdecl (ret), ESP shifts by +4 and `ret` pops comp_id into EIP!
 *
 * This file-scope x86 stub preserves ALL registers/flags (including incoming
 * ECX/EAX and outgoing EAX), measures the exact ESP delta across g_orig_advance
 * (0=cdecl, 4=stdcall), calls on_advance_comp_post safely in C, and returns
 * with `ret` or `ret $4` to match the real function 100% either way.
 */
extern void hook_advance_comp(void);
void __cdecl on_advance_comp_post(int32_t comp_id, uint32_t esp_delta);
FnAdvanceComp g_orig_advance_sym = NULL; /* mirrored from g_orig_advance */

__asm__(
    ".text\n\t"
    ".globl _hook_advance_comp\n\t"
    "_hook_advance_comp:\n\t"
    "  pushl %ebp\n\t"
    "  movl %esp, %ebp\n\t"
    "  subl $16, %esp\n\t"          /* [ebp-4]=comp_id, [ebp-8]=delta, [ebp-12]=orig_esp */
    "  pushfl\n\t"
    "  pushal\n\t"                  /* saves EAX,ECX,EDX,EBX,ESP,EBP,ESI,EDI; EAX at [esp+28] */
    "  movl 8(%ebp), %eax\n\t"
    "  movl %eax, -4(%ebp)\n\t"     /* comp_id */
    "  movl %esp, -12(%ebp)\n\t"    /* orig_esp */
    "  movl 28(%esp), %eax\n\t"     /* restore incoming EAX before calling original */
    "  pushl -4(%ebp)\n\t"          /* push comp_id */
    "  cmpl $0, _g_orig_advance_sym\n\t"
    "  je 2f\n\t"
    "  call *_g_orig_advance_sym\n\t"
    "  movl %esp, %edx\n\t"
    "  subl -12(%ebp), %edx\n\t"
    "  addl $4, %edx\n\t"           /* edx = 0 (cdecl) or 4 (stdcall) */
    "  movl %edx, -8(%ebp)\n\t"
    "  movl -12(%ebp), %esp\n\t"    /* restore exact ESP */
    "  movl %eax, 28(%esp)\n\t"     /* preserve original return EAX */
    "  jmp 3f\n\t"
    "2:\n\t"
    "  movl -12(%ebp), %esp\n\t"
    "  movl $0, -8(%ebp)\n\t"
    "3:\n\t"
    "  pushl -8(%ebp)\n\t"          /* arg2: esp_delta */
    "  pushl -4(%ebp)\n\t"          /* arg1: comp_id */
    "  call _on_advance_comp_post\n\t"
    "  addl $8, %esp\n\t"
    "  cmpl $4, -8(%ebp)\n\t"
    "  je 1f\n\t"
    "  popal\n\t"
    "  popfl\n\t"
    "  movl %ebp, %esp\n\t"
    "  popl %ebp\n\t"
    "  ret\n\t"
    "1:\n\t"
    "  popal\n\t"
    "  popfl\n\t"
    "  movl %ebp, %esp\n\t"
    "  popl %ebp\n\t"
    "  ret $4\n\t"
);

/* Forensic crash logger: writes exact faulting EIP, module+offset, and addr to pes17_swiss.log */
static PVOID g_veh = NULL;
static volatile LONG g_crash_logs = 0;
static LONG CALLBACK crash_veh(EXCEPTION_POINTERS *ep) {
    if (!ep || !ep->ExceptionRecord || !ep->ContextRecord) return EXCEPTION_CONTINUE_SEARCH;
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    if (code != EXCEPTION_ACCESS_VIOLATION &&
        code != EXCEPTION_ILLEGAL_INSTRUCTION &&
        code != EXCEPTION_STACK_OVERFLOW &&
        code != EXCEPTION_PRIV_INSTRUCTION &&
        code != EXCEPTION_INT_DIVIDE_BY_ZERO) {
        return EXCEPTION_CONTINUE_SEARCH;
    }
    if (InterlockedIncrement(&g_crash_logs) > 8) return EXCEPTION_CONTINUE_SEARCH;
    uintptr_t eip = (uintptr_t)ep->ContextRecord->Eip;
    uintptr_t addr = (ep->ExceptionRecord->NumberParameters >= 2)
                         ? (uintptr_t)ep->ExceptionRecord->ExceptionInformation[1] : 0;
    HMODULE mod = NULL;
    char modname[MAX_PATH] = "unknown";
    uintptr_t off = eip;
    if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                           GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           (LPCSTR)eip, &mod) && mod) {
        GetModuleFileNameA(mod, modname, MAX_PATH);
        char *sl = strrchr(modname, '\\');
        if (sl) memmove(modname, sl + 1, strlen(sl));
        off = eip - (uintptr_t)mod;
    }
    swiss_log("CRASH code=0x%08lx eip=0x%08x (%s+0x%x) access=0x%08x hook_calls=%ld",
              (unsigned long)code, (unsigned)eip, modname, (unsigned)off, (unsigned)addr,
              (long)InterlockedCompareExchange(&g_hook_calls, 0, 0));
    swiss_log("REGS eax=%08x ebx=%08x ecx=%08x edx=%08x esi=%08x edi=%08x ebp=%08x esp=%08x",
              (unsigned)ep->ContextRecord->Eax, (unsigned)ep->ContextRecord->Ebx,
              (unsigned)ep->ContextRecord->Ecx, (unsigned)ep->ContextRecord->Edx,
              (unsigned)ep->ContextRecord->Esi, (unsigned)ep->ContextRecord->Edi,
              (unsigned)ep->ContextRecord->Ebp, (unsigned)ep->ContextRecord->Esp);
    uintptr_t sp = (uintptr_t)ep->ContextRecord->Esp;
    if (!IsBadReadPtr((const void *)sp, 24)) {
        const uint32_t *s = (const uint32_t *)sp;
        swiss_log("STACK [esp+0..20]: %08x %08x %08x %08x %08x %08x",
                  s[0], s[1], s[2], s[3], s[4], s[5]);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

/* Safe x86 prologue length detector (accepts both MSVC 8B EC and 89 E5 mov ebp,esp) */
static size_t detect_safe_prologue(const uint8_t *p) {
    if (p[0] != 0x55) return 0;
    int is_frame = (p[1] == 0x8b && p[2] == 0xec) || (p[1] == 0x89 && p[2] == 0xe5);
    if (!is_frame) return 0;
    /* push ebp; mov ebp, esp; push -1; push imm32  (SEH function: 10 bytes) */
    if (p[3] == 0x6a && p[4] == 0xff && p[5] == 0x68)
        return 10;
    /* push ebp; mov ebp, esp; sub esp, imm8 (6 bytes) */
    if (p[3] == 0x83 && p[4] == 0xec)
        return 6;
    /* push ebp; mov ebp, esp; sub esp, imm32 (9 bytes) */
    if (p[3] == 0x81 && p[4] == 0xec)
        return 9;
    /* push ebp; mov ebp, esp; push reg; push reg (5 bytes) */
    if ((p[3] >= 0x50 && p[3] <= 0x57) && (p[4] >= 0x50 && p[4] <= 0x57))
        return 5;
    return 0;
}

static int install_hook(void) {
    uint8_t *target = (uint8_t *)(uintptr_t)ADDR_ADVANCE_COMP;
    if (IsBadReadPtr(target, 16)) {
        swiss_log("Hook target 0x%08x unreadable — refusing to patch", ADDR_ADVANCE_COMP);
        return 0;
    }

    size_t len = detect_safe_prologue(target);
    if (len < 5) {
        swiss_log("Unrecognized prologue at 0x%08x: %02x %02x %02x %02x %02x %02x %02x %02x — refusing to patch",
                  ADDR_ADVANCE_COMP, target[0], target[1], target[2], target[3],
                  target[4], target[5], target[6], target[7]);
        return 0;
    }

    g_trampoline = (uint8_t *)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!g_trampoline) return 0;

    memcpy(g_orig_bytes, target, len);
    memcpy(g_trampoline, target, len);
    /* jmp back to target + len */
    g_trampoline[len] = 0xe9;
    int32_t rel_back = (int32_t)((uintptr_t)(target + len) - (uintptr_t)(g_trampoline + len + 5));
    memcpy(g_trampoline + len + 1, &rel_back, 4);
    g_orig_advance = (FnAdvanceComp)(void *)g_trampoline;
    g_orig_advance_sym = g_orig_advance;
    MemoryBarrier();
    g_hook_len = len;

    DWORD old_prot = 0;
    if (!VirtualProtect(target, len, PAGE_EXECUTE_READWRITE, &old_prot)) {
        g_orig_advance_sym = NULL;
        g_orig_advance = NULL;
        VirtualFree(g_trampoline, 0, MEM_RELEASE);
        g_trampoline = NULL;
        return 0;
    }

    target[0] = 0xe9;
    int32_t rel_hook = (int32_t)((uintptr_t)hook_advance_comp - (uintptr_t)(target + 5));
    memcpy(target + 1, &rel_hook, 4);
    for (size_t i = 5; i < len; ++i) target[i] = 0x90; /* NOP pad */

    VirtualProtect(target, len, old_prot, &old_prot);
    FlushInstructionCache(GetCurrentProcess(), target, len);
    g_hook_installed = 1;
    swiss_log("Installed inline hook at 0x%08x (len=%u, tramp=%p)",
              ADDR_ADVANCE_COMP, (unsigned)len, (void *)g_trampoline);
    return 1;
}

static void remove_hook(void) {
    if (!g_hook_installed) return;
    uint8_t *target = (uint8_t *)(uintptr_t)ADDR_ADVANCE_COMP;
    DWORD old_prot = 0;
    if (VirtualProtect(target, g_hook_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
        memcpy(target, g_orig_bytes, g_hook_len);
        VirtualProtect(target, g_hook_len, old_prot, &old_prot);
        FlushInstructionCache(GetCurrentProcess(), target, g_hook_len);
    }
    g_orig_advance_sym = NULL;
    g_orig_advance = NULL;
    MemoryBarrier();
    if (g_trampoline) {
        VirtualFree(g_trampoline, 0, MEM_RELEASE);
        g_trampoline = NULL;
    }
    g_hook_installed = 0;
}

/* ---------------- Low-Frequency Worker (Zero FPS Impact) ---------------- */

static DWORD WINAPI worker_thread(LPVOID unused) {
    (void)unused;
    /* Initialize D3D9 overlay outside DllMain loader lock */
    if (g_cfg.overlay_enabled) {
        Sleep(1500);
        if (InterlockedCompareExchange(&g_running, 1, 1) == 1) {
            swiss_overlay_init(swiss_log);
            EnterCriticalSection(&g_lock);
            if (g_state.phase != SWISS_PHASE_IDLE) {
                swiss_overlay_update_state(&g_state);
            }
            LeaveCriticalSection(&g_lock);
        }
    }

    int tick = 0;
    int last_state_check_yr = -1;
    while (InterlockedCompareExchange(&g_running, 1, 1) == 1) {
        Sleep(120); /* Light menu hotkey poll — zero impact on gameplay FPS */
        tick++;

        if (g_cfg.overlay_enabled) {
            if (g_cfg.overlay_toggle_vk && (GetAsyncKeyState(g_cfg.overlay_toggle_vk) & 1)) {
                swiss_overlay_cycle_mode();
            }
            int ov_mode = swiss_overlay_get_mode();
            if (ov_mode != SWISS_OVERLAY_HIDDEN && (GetAsyncKeyState(VK_ESCAPE) & 1)) {
                swiss_overlay_set_mode(SWISS_OVERLAY_HIDDEN);
            }
            if (ov_mode == SWISS_OVERLAY_SCHEDULE) {
                if (GetAsyncKeyState(VK_LEFT) & 1)  swiss_overlay_step_md(-1);
                if (GetAsyncKeyState(VK_RIGHT) & 1) swiss_overlay_step_md(+1);
            }
        }

        int force = (g_cfg.hotkey_export_vk && (GetAsyncKeyState(g_cfg.hotkey_export_vk) & 1));
        if (force || (tick % 12 == 0)) {
            EnterCriticalSection(&g_lock);
            uintptr_t md = get_ml_mode_data();
            if (md) {
                uint16_t cur_year = *(const uint16_t *)(md + MD_OFF_TODAY_YEAR);

                /* 1. Try restoring saved Swiss state if we haven't checked this season yet */
                if (g_cfg.enabled && g_state.phase == SWISS_PHASE_IDLE && last_state_check_yr != (int)cur_year) {
                    last_state_check_yr = (int)cur_year;
                    SwissState tmp;
                    if (swiss_state_load(&tmp, g_cfg.state_path) &&
                        tmp.season_year == cur_year &&
                        tmp.phase != SWISS_PHASE_IDLE) {
                        g_state = tmp;
                        if (verify_state_matches_in_md(md)) {
                            int fixed = ensure_swiss_calendar_linked(md);
                            swiss_overlay_update_state(&g_state);
                            swiss_log("Restored Swiss state %u/%u (phase=%u, cal_repaired=%d)",
                                      cur_year, cur_year + 1, g_state.phase, fixed);
                        } else {
                            /* Save belongs to a different career — clear it cleanly */
                            memset(&g_state, 0, sizeof(g_state));
                        }
                    }
                }

                /* 2. Auto-convert unplayed stock UCL (600..607) into 36-team Swiss + calendar links!
                 *    Runs both for a fresh New ML AND for an existing save loaded before MD1,
                 *    and handles season rollover automatically. */
                if (g_cfg.enabled && (g_state.phase == SWISS_PHASE_IDLE || g_state.season_year != cur_year)) {
                    int stock_played = 0;
                    int stock_total = count_stock_ucl_gs(md, &stock_played);
                    if (stock_total >= 48 && stock_played == 0) {
                        swiss_log("Auto-detected unplayed stock UCL (%d matches, year=%u) — converting to 36-team Swiss!",
                                  stock_total, cur_year);
                        apply_swiss_season(md);
                    }
                }

                /* 3. Ensure active Swiss matches are always linked in PES 2017's live calendar */
                if (g_state.phase != SWISS_PHASE_IDLE && (tick % 120 == 0)) {
                    int fixed = ensure_swiss_calendar_linked(md);
                    if (fixed > 0) {
                        swiss_log("Calendar repair: re-linked %d Swiss matches into calendar", fixed);
                    }
                }

                /* 4. Live score & standings sync + automatic Play-offs / R16 seeding */
                sync_results_and_advance(md);

                if (force) {
                    if (g_state.phase != SWISS_PHASE_IDLE) {
                        swiss_export_txt(&g_state, g_cfg.export_txt);
                        swiss_export_csv(&g_state, g_cfg.export_csv);
                        int played = 0;
                        for (int i = 0; i < SWISS_LP_MATCHES; ++i) played += g_state.lp_matches[i].played ? 1 : 0;
                        swiss_log("F9 status: Swiss %u/%u active (phase=%u, played=%d/144, hook_calls=%ld) -> %s",
                                  g_state.season_year, g_state.season_year + 1, g_state.phase,
                                  played, (long)InterlockedCompareExchange(&g_hook_calls, 0, 0),
                                  g_cfg.export_txt);
                    } else {
                        uint16_t day = *(const uint16_t *)(md + MD_OFF_TODAY_DAY);
                        uint8_t *c3  = find_comp(md, CID_UCL_GS);
                        uint32_t nt  = c3 ? ((*(const uint32_t *)(c3 + 0x21c) >> 16) & 0x7fu) : 0u;
                        int sp = 0, st = count_stock_ucl_gs(md, &sp);
                        swiss_log("F9 status: ML active, year=%u day=%u, free=%d, stock_ucl=%d (played=%d), comp3_teams=%u, hook_calls=%ld",
                                  cur_year, day, count_free_matches(md), st, sp, nt,
                                  (long)InterlockedCompareExchange(&g_hook_calls, 0, 0));
                    }
                }
            } else if (force) {
                swiss_log("F9 status: not inside Master League (hook=%d, hook_calls=%ld, phase=%u)",
                          g_hook_installed, (long)InterlockedCompareExchange(&g_hook_calls, 0, 0),
                          g_state.phase);
            }
            LeaveCriticalSection(&g_lock);
        }
    }
    return 0;
}

/* ---------------- Public C ABI Exports ---------------- */

__declspec(dllexport) int __cdecl swiss_api_version(void) {
    return (int)SWISS_STATE_VERSION;
}

__declspec(dllexport) int __cdecl swiss_api_status(void) {
    return (int)g_state.phase;
}

__declspec(dllexport) int __cdecl swiss_api_dump_table(const char *path) {
    EnterCriticalSection(&g_lock);
    int ok = swiss_export_txt(&g_state, path ? path : g_cfg.export_txt);
    LeaveCriticalSection(&g_lock);
    return ok;
}

__declspec(dllexport) int __cdecl swiss_api_force_refresh(void) {
    EnterCriticalSection(&g_lock);
    uintptr_t md = get_ml_mode_data();
    if (md) sync_results_and_advance(md);
    LeaveCriticalSection(&g_lock);
    return (md != 0);
}

/* ---------------- DllMain ---------------- */

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        InitializeCriticalSection(&g_lock);
        load_config(hModule);
        swiss_log("pes17_swiss v%u loaded (enabled=%d, expand36=%d, nation=%d)",
                  SWISS_STATE_VERSION, g_cfg.enabled, g_cfg.auto_expand_to_36, g_cfg.enforce_nation_rule);
        if (g_cfg.enabled) {
            g_veh = AddVectoredExceptionHandler(1, crash_veh);
            if (swiss_state_load(&g_state, g_cfg.state_path)) {
                swiss_log("Loaded persisted Swiss state (season %u/%u, phase=%u)",
                          g_state.season_year, g_state.season_year + 1, g_state.phase);
            }
            install_hook();
            InterlockedExchange(&g_running, 1);
            g_worker = CreateThread(NULL, 0, worker_thread, NULL, 0, NULL);
        }
    } else if (reason == DLL_PROCESS_DETACH) {
        InterlockedExchange(&g_running, 0);
        if (g_worker) {
            WaitForSingleObject(g_worker, 2000);
            CloseHandle(g_worker);
            g_worker = NULL;
        }
        remove_hook();
        swiss_overlay_shutdown();
        if (g_veh) {
            RemoveVectoredExceptionHandler(g_veh);
            g_veh = NULL;
        }
        DeleteCriticalSection(&g_lock);
    }
    return TRUE;
}

#endif /* _WIN32 */
