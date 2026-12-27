/*
 * pes17_swiss_overlay.c — Real In-Game D3D9 UEFA Champions League Overlay
 *
 * Architecture (tuned for Celeron B815 / Intel HD Graphics):
 *   - Hooks IDirect3DDevice9::Present (vtable 17) & Reset (vtable 16)
 *   - When hidden: literally 1 integer check -> 0 draws, 0 FPS impact
 *   - When visible: draws 1 single textured quad from a cached 960x600
 *     A8R8G8B8 texture. The table is ONLY re-rasterized via Win32 GDI
 *     when scores/phase/view-mode change.
 *   - Dual-column layout shows ALL 36 CLUBS simultaneously without scrolling:
 *       Left column:  Ranks  1 - 18  (Green 1-8 R16, Cyan 9-16 PO Seeded)
 *       Right column: Ranks 19 - 36  (Amber 17-24 PO Unseeded, Red 25-36 Out)
 */

#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#define CINTERFACE
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "pes17_swiss_overlay.h"

#define TEX_W 960
#define TEX_H 600

/* ---------------- Types & Globals ---------------- */

typedef HRESULT (WINAPI *FnPresent)(IDirect3DDevice9 *, const RECT *, const RECT *, HWND, const RGNDATA *);
typedef HRESULT (WINAPI *FnReset)(IDirect3DDevice9 *, D3DPRESENT_PARAMETERS *);

typedef struct {
    float x, y, z, rhw;
    DWORD color;
    float u, v;
} QuadVertex;

#define QUAD_FVF (D3DFVF_XYZRHW | D3DFVF_DIFFUSE | D3DFVF_TEX1)

static SwissOverlayLogFn g_log = NULL;
static CRITICAL_SECTION  g_ov_lock;
static int               g_ov_cs_init = 0;

static volatile LONG     g_ov_mode = SWISS_OVERLAY_HIDDEN;
static volatile LONG     g_ov_md   = 0; /* 0..7 for schedule view */
static volatile LONG     g_ov_dirty = 1;
static SwissState        g_ov_state;
static int               g_ov_have_state = 0;

/* D3D9 hooks */
static FnPresent g_orig_present = NULL;
static FnReset   g_orig_reset   = NULL;
static uint8_t  *g_pres_target  = NULL;
static uint8_t  *g_reset_target = NULL;
static uint8_t   g_pres_orig[16];
static uint8_t   g_reset_orig[16];
static size_t    g_pres_len     = 0;
static size_t    g_reset_len    = 0;
static uint8_t  *g_pres_tramp   = NULL;
static uint8_t  *g_reset_tramp  = NULL;
static int       g_hooks_ok     = 0;

/* GPU resources */
static IDirect3DDevice9     *g_dev       = NULL;
static IDirect3DTexture9    *g_tex       = NULL;
static IDirect3DStateBlock9 *g_stateblk  = NULL;

/* CPU software canvas (BGRA) */
static uint32_t  g_canvas[TEX_W * TEX_H];

/* ---------------- Software ARGB Helpers ---------------- */

static void fill_rect(int x, int y, int w, int h, uint32_t argb) {
    int x0 = (x < 0) ? 0 : x;
    int y0 = (y < 0) ? 0 : y;
    int x1 = (x + w > TEX_W) ? TEX_W : (x + w);
    int y1 = (y + h > TEX_H) ? TEX_H : (y + h);
    for (int py = y0; py < y1; ++py) {
        uint32_t *row = g_canvas + py * TEX_W;
        for (int px = x0; px < x1; ++px) row[px] = argb;
    }
}

static void draw_border(int x, int y, int w, int h, int t, uint32_t argb) {
    fill_rect(x, y, w, t, argb);
    fill_rect(x, y + h - t, w, t, argb);
    fill_rect(x, y, t, h, argb);
    fill_rect(x + w - t, y, t, h, argb);
}

/*
 * Draws crisp text via GDI onto a black scratch DIB and alpha-composites it
 * onto g_canvas (avoids GDI's infamous alpha=0 corruption on 32-bit targets).
 */
typedef struct {
    HDC       hdc;
    HBITMAP   bmp;
    HBITMAP   old_bmp;
    uint32_t *bits;
    HFONT     font_title;
    HFONT     font_sub;
    HFONT     font_hdr;
    HFONT     font_row;
    HFONT     font_bold;
} TextCtx;

static int textctx_init(TextCtx *tc) {
    memset(tc, 0, sizeof(*tc));
    tc->hdc = CreateCompatibleDC(NULL);
    if (!tc->hdc) return 0;

    BITMAPINFO bmi;
    memset(&bmi, 0, sizeof(bmi));
    bmi.bmiHeader.biSize        = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth       = TEX_W;
    bmi.bmiHeader.biHeight      = -TEX_H; /* top-down */
    bmi.bmiHeader.biPlanes      = 1;
    bmi.bmiHeader.biBitCount    = 32;
    bmi.bmiHeader.biCompression = BI_RGB;

    void *ptr = NULL;
    tc->bmp = CreateDIBSection(tc->hdc, &bmi, DIB_RGB_COLORS, &ptr, NULL, 0);
    if (!tc->bmp || !ptr) {
        DeleteDC(tc->hdc);
        tc->hdc = NULL;
        return 0;
    }
    tc->bits = (uint32_t *)ptr;
    tc->old_bmp = (HBITMAP)SelectObject(tc->hdc, tc->bmp);
    SetBkMode(tc->hdc, TRANSPARENT);

    tc->font_title = CreateFontA(-22, 0, 0, 0, FW_BOLD,   0, 0, 0, DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, "Segoe UI");
    tc->font_sub   = CreateFontA(-13, 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, "Segoe UI");
    tc->font_hdr   = CreateFontA(-12, 0, 0, 0, FW_BOLD,   0, 0, 0, DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, "Consolas");
    tc->font_row   = CreateFontA(-13, 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, "Consolas");
    tc->font_bold  = CreateFontA(-13, 0, 0, 0, FW_BOLD,   0, 0, 0, DEFAULT_CHARSET, 0, 0, ANTIALIASED_QUALITY, 0, "Consolas");
    return 1;
}

static void textctx_free(TextCtx *tc) {
    if (tc->font_title) DeleteObject(tc->font_title);
    if (tc->font_sub)   DeleteObject(tc->font_sub);
    if (tc->font_hdr)   DeleteObject(tc->font_hdr);
    if (tc->font_row)   DeleteObject(tc->font_row);
    if (tc->font_bold)  DeleteObject(tc->font_bold);
    if (tc->hdc) {
        if (tc->old_bmp) SelectObject(tc->hdc, tc->old_bmp);
        if (tc->bmp) DeleteObject(tc->bmp);
        DeleteDC(tc->hdc);
    }
    memset(tc, 0, sizeof(*tc));
}

static void draw_text(TextCtx *tc, HFONT font, int x, int y, int w, int h,
                      UINT align, uint32_t rgb, const char *str) {
    if (!tc->hdc || !str || !str[0]) return;
    int x0 = (x < 0) ? 0 : x;
    int y0 = (y < 0) ? 0 : y;
    int x1 = (x + w > TEX_W) ? TEX_W : (x + w);
    int y1 = (y + h > TEX_H) ? TEX_H : (y + h);
    if (x0 >= x1 || y0 >= y1) return;

    /* Clear scratch box to pure black */
    for (int py = y0; py < y1; ++py) {
        memset(tc->bits + py * TEX_W + x0, 0, (size_t)(x1 - x0) * 4);
    }

    SelectObject(tc->hdc, font);
    SetTextColor(tc->hdc, RGB(255, 255, 255));
    RECT rc = { x0, y0, x1, y1 };
    DrawTextA(tc->hdc, str, -1, &rc, align | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX);
    GdiFlush();

    uint32_t tr = (rgb >> 16) & 0xffu;
    uint32_t tg = (rgb >>  8) & 0xffu;
    uint32_t tb = (rgb >>  0) & 0xffu;

    for (int py = y0; py < y1; ++py) {
        uint32_t *srow = tc->bits + py * TEX_W;
        uint32_t *drow = g_canvas + py * TEX_W;
        for (int px = x0; px < x1; ++px) {
            uint32_t cov = srow[px] & 0xffu; /* grayscale coverage 0..255 */
            if (cov == 0) continue;
            uint32_t dst = drow[px];
            uint32_t dr = (dst >> 16) & 0xffu;
            uint32_t dg = (dst >>  8) & 0xffu;
            uint32_t db = (dst >>  0) & 0xffu;
            uint32_t inv = 255u - cov;
            uint32_t or_ = (tr * cov + dr * inv) / 255u;
            uint32_t og_ = (tg * cov + dg * inv) / 255u;
            uint32_t ob_ = (tb * cov + db * inv) / 255u;
            drow[px] = 0xff000000u | (or_ << 16) | (og_ << 8) | ob_;
        }
    }
}

/* ---------------- Render Table & Play-offs Views ---------------- */

static uint32_t zone_color(uint8_t status) {
    switch (status) {
        case SWISS_STATUS_R16_DIRECT: return 0xff22c55eu; /* green  */
        case SWISS_STATUS_PO_SEEDED:  return 0xff38bdf8u; /* cyan   */
        case SWISS_STATUS_PO_UNSEED:  return 0xfff59e0bu; /* amber  */
        default:                      return 0xffef4444u; /* red    */
    }
}

static void render_table_view(TextCtx *tc, const SwissState *st) {
    /* Outer dark-navy UCL card */
    fill_rect(0, 0, TEX_W, TEX_H, 0xf2070e24u);
    fill_rect(0, 0, TEX_W, 64, 0xff0e1b44u);
    fill_rect(0, 62, TEX_W, 2, 0xff3b82f6u);
    draw_border(0, 0, TEX_W, TEX_H, 2, 0xff2563ebu);

    char title[128], sub[128];
    if (!g_ov_have_state || st->phase == SWISS_PHASE_IDLE) {
        draw_text(tc, tc->font_title, 20, 8, 920, 30, DT_LEFT, 0xffffffu,
                  "UEFA CHAMPIONS LEAGUE  —  SWISS FORMAT (36 CLUBS)");
        draw_text(tc, tc->font_sub, 20, 36, 920, 22, DT_LEFT, 0x93c5fdu,
                  "Waiting for Master League UCL draw / advance hook  |  TAB: Next / Close  |  F9: Refresh Log");
        draw_text(tc, tc->font_title, 40, 250, 880, 40, DT_CENTER, 0x93c5fdu,
                  "No active Swiss season yet.");
        draw_text(tc, tc->font_sub, 40, 296, 880, 30, DT_CENTER, 0xcbd5e1u,
                  "Advance Master League to the Champions League Play-offs / Group Stage draw (Aug - Sep).");
        draw_text(tc, tc->font_sub, 40, 326, 880, 30, DT_CENTER, 0x94a3b8u,
                  "Once triggered, all 36 clubs and 144 fixtures appear here automatically.");
        return;
    }

    int played_total = 0;
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) played_total += st->lp_matches[i].played ? 1 : 0;

    snprintf(title, sizeof(title),
             "UEFA CHAMPIONS LEAGUE  —  LEAGUE PHASE %u/%u",
             st->season_year, st->season_year + 1);
    snprintf(sub, sizeof(sub),
             "36 Clubs  |  %d / 144 Played  |  * = Expansion  |  [TAB] Schedule / Play-offs / Hide  |  [ESC] Hide",
             played_total);
    draw_text(tc, tc->font_title, 20, 8, 920, 30, DT_LEFT, 0xffffffu, title);
    draw_text(tc, tc->font_sub,   20, 36, 920, 22, DT_LEFT, 0x93c5fdu, sub);

    SwissStanding table[SWISS_NUM_TEAMS];
    swiss_compute_standings(st, table);

    /* Two side-by-side panels: 1-18 left, 19-36 right */
    const int col_x[2] = { 16, 488 };
    const int col_w = 456;
    const int hdr_y = 76;
    const int row_h = 25;

    for (int side = 0; side < 2; ++side) {
        int bx = col_x[side];
        fill_rect(bx, hdr_y, col_w, 24, 0xff16275au);
        draw_text(tc, tc->font_hdr, bx + 8, hdr_y, col_w - 16, 24, DT_LEFT, 0xbfdbfau,
                  " #  CLUB        P  W  D  L   GF:GA   GD  PTS");

        for (int k = 0; k < 18; ++k) {
            int idx = side * 18 + k;
            const SwissStanding *r = &table[idx];
            const SwissTeam *t = &st->teams[r->slot];
            int ry = hdr_y + 26 + k * row_h;

            uint32_t bg = (k % 2 == 0) ? 0xeb0d1838u : 0xeb111f48u;
            fill_rect(bx, ry, col_w, row_h - 1, bg);
            fill_rect(bx, ry, 4, row_h - 1, zone_color(r->qual_status));

            /* Subtle divider lines after 8 (R16) and 24 (Play-offs) */
            if (idx == 8 || idx == 24) {
                fill_rect(bx, ry - 1, col_w, 2, zone_color(idx == 8 ? SWISS_STATUS_R16_DIRECT : SWISS_STATUS_PO_UNSEED));
            }

            char nm[16];
            snprintf(nm, sizeof(nm), "%.10s%s", t->name[0] ? t->name : "Club", t->is_expansion ? "*" : "");
            char line[96];
            snprintf(line, sizeof(line),
                     "%2u  %-11s%2u %2u %2u %2u  %2u:%-2u  %+3d  %3u",
                     r->rank, nm,
                     r->played, r->wins, r->draws, r->losses,
                     r->gf, r->ga, (int)r->gd, r->points);
            draw_text(tc, tc->font_row, bx + 8, ry, col_w - 16, row_h - 1, DT_LEFT, 0xeef2ffu, line);
        }
    }

    /* Legend bar at bottom */
    fill_rect(0, TEX_H - 42, TEX_W, 42, 0xff0c1636u);
    fill_rect(0, TEX_H - 42, TEX_W, 1, 0xff1e3a8au);
    fill_rect(22,  TEX_H - 26, 12, 12, 0xff22c55eu);
    draw_text(tc, tc->font_sub, 40,  TEX_H - 32, 180, 24, DT_LEFT, 0x86efacu, "1-8: Direct R16");
    fill_rect(200, TEX_H - 26, 12, 12, 0xff38bdf8u);
    draw_text(tc, tc->font_sub, 218, TEX_H - 32, 200, 24, DT_LEFT, 0x7dd3fcu, "9-16: Play-off (Seeded)");
    fill_rect(418, TEX_H - 26, 12, 12, 0xfff59e0bu);
    draw_text(tc, tc->font_sub, 436, TEX_H - 32, 220, 24, DT_LEFT, 0xfde68au, "17-24: Play-off (Unseeded)");
    fill_rect(658, TEX_H - 26, 12, 12, 0xffef4444u);
    draw_text(tc, tc->font_sub, 676, TEX_H - 32, 160, 24, DT_LEFT, 0xfca5a5u, "25-36: Eliminated");
    draw_text(tc, tc->font_sub, 820, TEX_H - 32, 124, 24, DT_RIGHT, 0x94a3b8u, "[TAB] Switch");
}

static void render_playoffs_view(TextCtx *tc, const SwissState *st) {
    fill_rect(0, 0, TEX_W, TEX_H, 0xf2070e24u);
    fill_rect(0, 0, TEX_W, 64, 0xff0e1b44u);
    fill_rect(0, 62, TEX_W, 2, 0xff38bdf8u);
    draw_border(0, 0, TEX_W, TEX_H, 2, 0xff2563ebu);

    draw_text(tc, tc->font_title, 20, 8, 920, 30, DT_LEFT, 0xffffffu,
              "UEFA CHAMPIONS LEAGUE  —  KNOCKOUT PHASE PLAY-OFFS & R16");
    draw_text(tc, tc->font_sub, 20, 36, 920, 22, DT_LEFT, 0x93c5fdu,
              "Ranks 9-24 two-legged ties (higher seed hosts Leg 2)  |  TAB: Hide Overlay");

    if (!g_ov_have_state || st->phase < SWISS_PHASE_PLAYOFFS_ACTIVE) {
        draw_text(tc, tc->font_title, 40, 250, 880, 40, DT_CENTER, 0x7dd3fcu,
                  "Play-offs bracket unlocks after Matchday 8.");
        draw_text(tc, tc->font_sub, 40, 296, 880, 30, DT_CENTER, 0xcbd5e1u,
                  "Finish all 144 League Phase fixtures to generate the 8 two-legged ties (9th-24th).");
        return;
    }

    int y0 = 92;
    for (int i = 0; i < SWISS_PO_TIES; ++i) {
        const SwissPlayoffTie *tie = &st->po_ties[i];
        const SwissMatch *m1 = &st->po_matches[tie->leg1_idx];
        const SwissMatch *m2 = &st->po_matches[tie->leg2_idx];
        int ry = y0 + i * 48;
        fill_rect(28, ry, TEX_W - 56, 40, (i % 2 == 0) ? 0xeb0d1838u : 0xeb111f48u);
        fill_rect(28, ry, 5, 40, tie->resolved ? 0xff22c55eu : 0xff38bdf8u);

        char line[160];
        if (m1->played && m2->played) {
            int agg_hi = (int)m1->away_goals + (int)m2->home_goals;
            int agg_lo = (int)m1->home_goals + (int)m2->away_goals;
            snprintf(line, sizeof(line),
                     "TIE %d   (%2u) %-12s vs (%2u) %-12s   |  %u-%u  /  %u-%u  (Agg %d-%d)  ->  %s",
                     i + 1,
                     tie->seeded_rank,   st->teams[tie->seeded_slot].name,
                     tie->unseeded_rank, st->teams[tie->unseeded_slot].name,
                     m1->home_goals, m1->away_goals,
                     m2->home_goals, m2->away_goals,
                     agg_hi, agg_lo,
                     st->teams[tie->winner_slot].name);
        } else {
            snprintf(line, sizeof(line),
                     "TIE %d   (%2u) %-12s vs (%2u) %-12s   |  Leg 1: %02u/%02u   Leg 2: %02u/%02u",
                     i + 1,
                     tie->seeded_rank,   st->teams[tie->seeded_slot].name,
                     tie->unseeded_rank, st->teams[tie->unseeded_slot].name,
                     m1->day, m1->month, m2->day, m2->month);
        }
        draw_text(tc, tc->font_bold, 44, ry, TEX_W - 88, 40, DT_LEFT, 0xeef2ffu, line);
    }

    if (st->phase >= SWISS_PHASE_R16_READY) {
        draw_text(tc, tc->font_hdr, 28, 492, 900, 24, DT_LEFT, 0x86efacu,
                  "ROUND OF 16 QUALIFIERS (SEEDED INTO NATIVE UCL KNOCKOUT id=4):");
        char row1[160] = "", row2[160] = "";
        for (int i = 0; i < 8; ++i) {
            char tmp[24];
            snprintf(tmp, sizeof(tmp), "%-10s ", st->teams[st->r16_slots[i]].name);
            strcat(row1, tmp);
            snprintf(tmp, sizeof(tmp), "%-10s ", st->teams[st->r16_slots[i + 8]].name);
            strcat(row2, tmp);
        }
        draw_text(tc, tc->font_row, 28, 520, 900, 22, DT_LEFT, 0xffffffu, row1);
        draw_text(tc, tc->font_row, 28, 544, 900, 22, DT_LEFT, 0xffffffu, row2);
    }
}

static void render_schedule_view(TextCtx *tc, const SwissState *st) {
    fill_rect(0, 0, TEX_W, TEX_H, 0xf2070e24u);
    fill_rect(0, 0, TEX_W, 64, 0xff0e1b44u);
    fill_rect(0, 62, TEX_W, 2, 0xff22c55eu);
    draw_border(0, 0, TEX_W, TEX_H, 2, 0xff2563ebu);

    if (!g_ov_have_state || st->phase == SWISS_PHASE_IDLE) {
        draw_text(tc, tc->font_title, 20, 8, 920, 30, DT_LEFT, 0xffffffu,
                  "UEFA CHAMPIONS LEAGUE  —  SWISS SCHEDULE (MD1 - MD8)");
        draw_text(tc, tc->font_sub, 20, 36, 920, 22, DT_LEFT, 0x93c5fdu,
                  "Waiting for Master League UCL data  |  TAB: Next / Close  |  ESC: Hide");
        draw_text(tc, tc->font_title, 40, 250, 880, 40, DT_CENTER, 0x93c5fdu,
                  "No Swiss fixtures generated yet.");
        return;
    }

    int md = (int)InterlockedCompareExchange(&g_ov_md, 0, 0);
    if (md < 0) md = 0;
    if (md >= SWISS_MATCHDAYS) md = SWISS_MATCHDAYS - 1;

    int played_md = 0, played_all = 0;
    uint8_t mo = 0, dy = 0;
    uint16_t yr = st->season_year;
    int list[18];
    int nlist = 0;
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) {
        const SwissMatch *m = &st->lp_matches[i];
        if (m->played) played_all++;
        if (m->round == md) {
            if (m->played) played_md++;
            if (nlist == 0) { yr = m->year; mo = m->month; dy = m->day; }
            if (nlist < 18) list[nlist++] = i;
        }
    }

    char title[128], sub[140];
    snprintf(title, sizeof(title),
             "UCL SWISS SCHEDULE  —  MATCHDAY %d OF 8  (%02u/%02u/%u)",
             md + 1, dy, mo, yr);
    snprintf(sub, sizeof(sub),
             "MD%d: %d/%d played  |  Season: %d/144 played  |  [<- / ->] Matchday  |  [TAB] Play-offs  |  [ESC] Hide",
             md + 1, played_md, nlist, played_all);
    draw_text(tc, tc->font_title, 20, 8, 920, 30, DT_LEFT, 0xffffffu, title);
    draw_text(tc, tc->font_sub,   20, 36, 920, 22, DT_LEFT, 0x86efacu, sub);

    /* 2 columns x 9 matches = all 18 matches of the selected matchday */
    const int col_x[2] = { 16, 488 };
    const int col_w = 456;
    const int y0 = 84;
    const int row_h = 48;

    for (int k = 0; k < nlist; ++k) {
        int side = k / 9;
        int row  = k % 9;
        int bx = col_x[side];
        int ry = y0 + row * row_h;
        const SwissMatch *m = &st->lp_matches[list[k]];
        const char *hn = st->teams[m->home_slot].name;
        const char *an = st->teams[m->away_slot].name;

        fill_rect(bx, ry, col_w, row_h - 6, (row % 2 == 0) ? 0xeb0d1838u : 0xeb111f48u);
        fill_rect(bx, ry, 5, row_h - 6, m->played ? 0xff22c55eu : 0xff3b82f6u);

        char score[16];
        if (m->played) {
            snprintf(score, sizeof(score), "%u - %u", m->home_goals, m->away_goals);
        } else {
            snprintf(score, sizeof(score), "%02u/%02u", m->day, m->month);
        }

        char line[96];
        snprintf(line, sizeof(line), "%-14.14s  [%5s]  %14.14s",
                 hn[0] ? hn : "Home", score, an[0] ? an : "Away");
        draw_text(tc, tc->font_bold, bx + 14, ry, col_w - 24, row_h - 6, DT_CENTER,
                  m->played ? 0x86efacu : 0xeef2ffu, line);
    }

    /* MD selector strip at bottom */
    fill_rect(0, TEX_H - 42, TEX_W, 42, 0xff0c1636u);
    fill_rect(0, TEX_H - 42, TEX_W, 1, 0xff1e3a8au);
    for (int d = 0; d < SWISS_MATCHDAYS; ++d) {
        int px = 28 + d * 114;
        int active = (d == md);
        fill_rect(px, TEX_H - 33, 102, 24, active ? 0xff2563ebu : 0xff16275au);
        char lbl[16];
        snprintf(lbl, sizeof(lbl), "MD %d", d + 1);
        draw_text(tc, tc->font_hdr, px, TEX_H - 33, 102, 24, DT_CENTER,
                  active ? 0xffffffu : 0x93c5fdu, lbl);
    }
}

static void rebuild_canvas(int mode) {
    TextCtx tc;
    if (!textctx_init(&tc)) return;

    EnterCriticalSection(&g_ov_lock);
    SwissState snap = g_ov_state;
    LeaveCriticalSection(&g_ov_lock);

    if (mode == SWISS_OVERLAY_PLAYOFFS) {
        render_playoffs_view(&tc, &snap);
    } else if (mode == SWISS_OVERLAY_SCHEDULE) {
        render_schedule_view(&tc, &snap);
    } else {
        render_table_view(&tc, &snap);
    }
    textctx_free(&tc);
}

static void upload_texture(IDirect3DDevice9 *dev) {
    if (!g_tex) {
        HRESULT hr = IDirect3DDevice9_CreateTexture(
            dev, TEX_W, TEX_H, 1, D3DUSAGE_DYNAMIC,
            D3DFMT_A8R8G8B8, D3DPOOL_DEFAULT, &g_tex, NULL);
        if (FAILED(hr) || !g_tex) return;
    }
    D3DLOCKED_RECT lr;
    if (SUCCEEDED(IDirect3DTexture9_LockRect(g_tex, 0, &lr, NULL, D3DLOCK_DISCARD))) {
        for (int y = 0; y < TEX_H; ++y) {
            memcpy((uint8_t *)lr.pBits + y * lr.Pitch, g_canvas + y * TEX_W, TEX_W * 4);
        }
        IDirect3DTexture9_UnlockRect(g_tex, 0);
    }
}

static void release_gpu(void) {
    if (g_stateblk) {
        IDirect3DStateBlock9_Release(g_stateblk);
        g_stateblk = NULL;
    }
    if (g_tex) {
        IDirect3DTexture9_Release(g_tex);
        g_tex = NULL;
    }
    g_dev = NULL;
    InterlockedExchange(&g_ov_dirty, 1);
}

/* ---------------- Present & Reset Hooks ---------------- */

static HRESULT WINAPI hook_reset(IDirect3DDevice9 *dev, D3DPRESENT_PARAMETERS *pp) {
    if (dev == g_dev) release_gpu();
    return g_orig_reset ? g_orig_reset(dev, pp) : D3DERR_INVALIDCALL;
}

static HRESULT WINAPI hook_present(IDirect3DDevice9 *dev, const RECT *src, const RECT *dst,
                                   HWND wnd, const RGNDATA *dirty) {
    if (!g_orig_present) return D3D_OK;
    LONG mode = InterlockedCompareExchange(&g_ov_mode, 0, 0);
    if (mode != SWISS_OVERLAY_HIDDEN && dev) {
        if (g_dev != dev) {
            release_gpu();
            g_dev = dev;
        }
        if (InterlockedExchange(&g_ov_dirty, 0) != 0 || !g_tex) {
            rebuild_canvas((int)mode);
            upload_texture(dev);
        }
        if (g_tex) {
            D3DVIEWPORT9 vp;
            if (SUCCEEDED(IDirect3DDevice9_GetViewport(dev, &vp)) && vp.Width > 320 && vp.Height > 200) {
                /* Scale cleanly to fit any resolution (720p, 768p, 1080p) */
                float max_w = (float)vp.Width  * 0.92f;
                float max_h = (float)vp.Height * 0.90f;
                float scale = max_w / (float)TEX_W;
                if ((float)TEX_H * scale > max_h) scale = max_h / (float)TEX_H;
                float dw = (float)TEX_W * scale;
                float dh = (float)TEX_H * scale;
                float dx = (float)vp.X + ((float)vp.Width  - dw) * 0.5f - 0.5f;
                float dy = (float)vp.Y + ((float)vp.Height - dh) * 0.5f - 0.5f;

                QuadVertex q[4] = {
                    { dx,      dy,      0.0f, 1.0f, 0xffffffffu, 0.0f, 0.0f },
                    { dx + dw, dy,      0.0f, 1.0f, 0xffffffffu, 1.0f, 0.0f },
                    { dx,      dy + dh, 0.0f, 1.0f, 0xffffffffu, 0.0f, 1.0f },
                    { dx + dw, dy + dh, 0.0f, 1.0f, 0xffffffffu, 1.0f, 1.0f },
                };

                if (!g_stateblk) {
                    IDirect3DDevice9_CreateStateBlock(dev, D3DSBT_ALL, &g_stateblk);
                }
                if (g_stateblk) IDirect3DStateBlock9_Capture(g_stateblk);

                if (SUCCEEDED(IDirect3DDevice9_BeginScene(dev))) {
                    IDirect3DDevice9_SetVertexShader(dev, NULL);
                    IDirect3DDevice9_SetPixelShader(dev, NULL);
                    IDirect3DDevice9_SetFVF(dev, QUAD_FVF);
                    IDirect3DDevice9_SetTexture(dev, 0, (IDirect3DBaseTexture9 *)g_tex);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_ZENABLE, FALSE);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_LIGHTING, FALSE);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_CULLMODE, D3DCULL_NONE);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_ALPHATESTENABLE, FALSE);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_ALPHABLENDENABLE, TRUE);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_SRCBLEND, D3DBLEND_SRCALPHA);
                    IDirect3DDevice9_SetRenderState(dev, D3DRS_DESTBLEND, D3DBLEND_INVSRCALPHA);
                    IDirect3DDevice9_SetTextureStageState(dev, 0, D3DTSS_COLOROP, D3DTOP_SELECTARG1);
                    IDirect3DDevice9_SetTextureStageState(dev, 0, D3DTSS_COLORARG1, D3DTA_TEXTURE);
                    IDirect3DDevice9_SetTextureStageState(dev, 0, D3DTSS_ALPHAOP, D3DTOP_SELECTARG1);
                    IDirect3DDevice9_SetTextureStageState(dev, 0, D3DTSS_ALPHAARG1, D3DTA_TEXTURE);
                    IDirect3DDevice9_SetSamplerState(dev, 0, D3DSAMP_MINFILTER, D3DTEXF_LINEAR);
                    IDirect3DDevice9_SetSamplerState(dev, 0, D3DSAMP_MAGFILTER, D3DTEXF_LINEAR);
                    IDirect3DDevice9_DrawPrimitiveUP(dev, D3DPT_TRIANGLESTRIP, 2, q, sizeof(QuadVertex));
                    IDirect3DDevice9_EndScene(dev);
                }

                if (g_stateblk) IDirect3DStateBlock9_Apply(g_stateblk);
            }
        }
    }
    return g_orig_present(dev, src, dst, wnd, dirty);
}

/* ---------------- Safe Inline Patcher ---------------- */

static size_t d3d_prologue_len(const uint8_t *p) {
    /* Win32 hotpatch: mov edi, edi; push ebp; mov ebp, esp (5 bytes) */
    if (p[0] == 0x8b && p[1] == 0xff && p[2] == 0x55 &&
        ((p[3] == 0x8b && p[4] == 0xec) || (p[3] == 0x89 && p[4] == 0xe5)))
        return 5;
    if (p[0] == 0x55 && ((p[1] == 0x8b && p[2] == 0xec) || (p[1] == 0x89 && p[2] == 0xe5))) {
        if (p[3] == 0x6a && p[4] == 0xff && p[5] == 0x68) return 10;
        if (p[3] == 0x83 && p[4] == 0xec) return 6;
        if (p[3] == 0x81 && p[4] == 0xec) return 9;
        if ((p[3] >= 0x50 && p[3] <= 0x57) && (p[4] >= 0x50 && p[4] <= 0x57)) return 5;
    }
    return 0;
}

static int patch_fn(uint8_t *target, void *detour, uint8_t *orig_buf,
                    size_t *out_len, uint8_t **out_tramp, void **out_orig_fn,
                    const char *name) {
    if (!target || IsBadReadPtr(target, 16)) return 0;
    size_t len = d3d_prologue_len(target);
    if (len < 5) {
        if (g_log) g_log("Overlay: unrecognized %s prologue %02x %02x %02x %02x %02x — skipped",
                         name, target[0], target[1], target[2], target[3], target[4]);
        return 0;
    }
    uint8_t *tr = (uint8_t *)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!tr) return 0;
    memcpy(orig_buf, target, len);
    memcpy(tr, target, len);
    tr[len] = 0xe9;
    int32_t rel_back = (int32_t)((uintptr_t)(target + len) - (uintptr_t)(tr + len + 5));
    memcpy(tr + len + 1, &rel_back, 4);

    /* Publish trampoline pointer BEFORE patching target bytes (avoids NULL call race!) */
    *out_len = len;
    *out_tramp = tr;
    if (out_orig_fn) *out_orig_fn = (void *)tr;
    MemoryBarrier();

    DWORD oldp = 0;
    if (!VirtualProtect(target, len, PAGE_EXECUTE_READWRITE, &oldp)) {
        if (out_orig_fn) *out_orig_fn = NULL;
        *out_tramp = NULL;
        *out_len = 0;
        VirtualFree(tr, 0, MEM_RELEASE);
        return 0;
    }
    target[0] = 0xe9;
    int32_t rel = (int32_t)((uintptr_t)detour - (uintptr_t)(target + 5));
    memcpy(target + 1, &rel, 4);
    for (size_t i = 5; i < len; ++i) target[i] = 0x90;
    VirtualProtect(target, len, oldp, &oldp);
    FlushInstructionCache(GetCurrentProcess(), target, len);

    if (g_log) g_log("Overlay: hooked %s at %p (len=%u, bytes=%02x %02x %02x %02x %02x)",
                     name, target, (unsigned)len,
                     orig_buf[0], orig_buf[1], orig_buf[2], orig_buf[3], orig_buf[4]);
    return 1;
}

static void unpatch_fn(uint8_t *target, const uint8_t *orig_buf, size_t len, uint8_t *tramp) {
    if (!target || !len) return;
    DWORD oldp = 0;
    if (VirtualProtect(target, len, PAGE_EXECUTE_READWRITE, &oldp)) {
        memcpy(target, orig_buf, len);
        VirtualProtect(target, len, oldp, &oldp);
        FlushInstructionCache(GetCurrentProcess(), target, len);
    }
    if (tramp) VirtualFree(tramp, 0, MEM_RELEASE);
}

/* ---------------- Public API ---------------- */

int swiss_overlay_init(SwissOverlayLogFn log_fn) {
    g_log = log_fn;
    if (!g_ov_cs_init) {
        InitializeCriticalSection(&g_ov_lock);
        g_ov_cs_init = 1;
    }
    if (g_hooks_ok) return 1;

    WNDCLASSA wc;
    memset(&wc, 0, sizeof(wc));
    wc.lpfnWndProc   = DefWindowProcA;
    wc.hInstance     = GetModuleHandleA(NULL);
    wc.lpszClassName = "PES17SwissDummyD3D";
    RegisterClassA(&wc);

    HWND hwnd = CreateWindowA(wc.lpszClassName, "", WS_OVERLAPPEDWINDOW,
                              0, 0, 100, 100, NULL, NULL, wc.hInstance, NULL);
    if (!hwnd) return 0;

    IDirect3D9 *d3d = Direct3DCreate9(D3D_SDK_VERSION);
    if (!d3d) {
        DestroyWindow(hwnd);
        return 0;
    }

    D3DPRESENT_PARAMETERS pp;
    memset(&pp, 0, sizeof(pp));
    pp.Windowed         = TRUE;
    pp.SwapEffect       = D3DSWAPEFFECT_DISCARD;
    pp.hDeviceWindow    = hwnd;
    pp.BackBufferFormat = D3DFMT_UNKNOWN;

    IDirect3DDevice9 *dev = NULL;
    HRESULT hr = IDirect3D9_CreateDevice(
        d3d, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, hwnd,
        D3DCREATE_SOFTWARE_VERTEXPROCESSING | D3DCREATE_DISABLE_DRIVER_MANAGEMENT,
        &pp, &dev);
    if (FAILED(hr) || !dev) {
        hr = IDirect3D9_CreateDevice(
            d3d, D3DADAPTER_DEFAULT, D3DDEVTYPE_NULLREF, hwnd,
            D3DCREATE_SOFTWARE_VERTEXPROCESSING, &pp, &dev);
    }

    if (SUCCEEDED(hr) && dev) {
        void **vtbl = *(void ***)dev;
        g_reset_target = (uint8_t *)vtbl[16];
        g_pres_target  = (uint8_t *)vtbl[17];
        IDirect3DDevice9_Release(dev);
    }
    IDirect3D9_Release(d3d);
    DestroyWindow(hwnd);
    UnregisterClassA(wc.lpszClassName, wc.hInstance);

    if (!g_pres_target || !g_reset_target) {
        if (g_log) g_log("Overlay: failed to locate D3D9 Present/Reset vtable");
        return 0;
    }

    int ok_p = patch_fn(g_pres_target, (void *)hook_present, g_pres_orig, &g_pres_len,
                        &g_pres_tramp, (void **)&g_orig_present, "Present");
    int ok_r = patch_fn(g_reset_target, (void *)hook_reset, g_reset_orig, &g_reset_len,
                        &g_reset_tramp, (void **)&g_orig_reset, "Reset");
    g_hooks_ok = (ok_p && ok_r);

    if (g_hooks_ok) {
        if (g_log) g_log("Overlay: D3D9 in-game table hooked (Present=%p, Reset=%p)", g_pres_target, g_reset_target);
    } else {
        if (ok_p) unpatch_fn(g_pres_target, g_pres_orig, g_pres_len, g_pres_tramp);
        if (ok_r) unpatch_fn(g_reset_target, g_reset_orig, g_reset_len, g_reset_tramp);
        g_orig_present = NULL;
        g_orig_reset = NULL;
        g_pres_tramp = g_reset_tramp = NULL;
    }
    return g_hooks_ok;
}

void swiss_overlay_shutdown(void) {
    InterlockedExchange(&g_ov_mode, SWISS_OVERLAY_HIDDEN);
    if (g_hooks_ok) {
        unpatch_fn(g_pres_target, g_pres_orig, g_pres_len, g_pres_tramp);
        unpatch_fn(g_reset_target, g_reset_orig, g_reset_len, g_reset_tramp);
        g_hooks_ok = 0;
        g_pres_tramp = g_reset_tramp = NULL;
    }
    release_gpu();
    if (g_ov_cs_init) {
        DeleteCriticalSection(&g_ov_lock);
        g_ov_cs_init = 0;
    }
}

void swiss_overlay_set_mode(int mode) {
    InterlockedExchange(&g_ov_mode, mode);
    InterlockedExchange(&g_ov_dirty, 1);
}

int swiss_overlay_get_mode(void) {
    return (int)InterlockedCompareExchange(&g_ov_mode, 0, 0);
}

void swiss_overlay_cycle_mode(void) {
    int cur = swiss_overlay_get_mode();
    int next = (cur + 1) % SWISS_OVERLAY_MODES;
    swiss_overlay_set_mode(next);
}

void swiss_overlay_step_md(int delta) {
    int cur = (int)InterlockedCompareExchange(&g_ov_md, 0, 0);
    int next = (cur + delta) % SWISS_MATCHDAYS;
    if (next < 0) next += SWISS_MATCHDAYS;
    InterlockedExchange(&g_ov_md, next);
    InterlockedExchange(&g_ov_dirty, 1);
}

void swiss_overlay_update_state(const SwissState *st) {
    if (!st || !g_ov_cs_init) return;
    EnterCriticalSection(&g_ov_lock);
    g_ov_state = *st;
    g_ov_have_state = 1;
    LeaveCriticalSection(&g_ov_lock);
    InterlockedExchange(&g_ov_dirty, 1);
}

#endif /* _WIN32 */
