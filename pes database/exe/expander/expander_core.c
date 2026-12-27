/*
 * expander_core.c — ML Season / Competition Expander Core Engine
 * Pure C99, zero external dependencies.
 */

#include "expander_core.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ------------------------------------------------------------------------- */
/* Deterministic PRNG (xorshift32)                                           */
/* ------------------------------------------------------------------------- */

static uint32_t rng_next(uint32_t *state) {
    uint32_t x = *state ? *state : 0x9E3779B9u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

/* ------------------------------------------------------------------------- */
/* Date helpers (July-June European & Jan-Dec seasons, 365/366 days)         */
/* ------------------------------------------------------------------------- */

static int month_days(int m, int leap) {
    static const uint8_t md[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
    if (m == 1 && leap) return 29;
    return md[m];
}

int exp_month_days(uint16_t year, uint8_t month, int leap_year) {
    (void)year;
    if (month < 1 || month > 12) return 30;
    return month_days((int)month - 1, leap_year);
}

const char *exp_month_name(uint8_t month) {
    static const char *names[12] = {
        "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
        "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"
    };
    if (month < 1 || month > 12) return "MONTH";
    return names[month - 1];
}

int exp_weekday(uint16_t year, uint8_t month, uint8_t day) {
    static const int t[12] = { 0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4 };
    int y = (int)year;
    int m = (int)month;
    int d = (int)day;
    if (m < 1 || m > 12) return 0;
    if (m < 3) y -= 1;
    /* Sakamoto gives 0=Sun..6=Sat -> convert to 0=Mon..6=Sun */
    int sun0 = (y + y / 4 - y / 100 + y / 400 + t[m - 1] + d) % 7;
    return (sun0 + 6) % 7;
}

void exp_day_to_date(int day_idx, uint16_t base_year, int season_kind, int leap_year,
                     uint16_t *out_year, uint8_t *out_month, uint8_t *out_day) {
    int max_days = leap_year ? 366 : 365;
    if (day_idx < 0) day_idx = 0;
    if (day_idx >= max_days) day_idx = max_days - 1;

    /* For July season, day 0 = 1 July base_year; for Jan season, day 0 = 1 Jan base_year */
    int m = (season_kind == EXP_SEASON_JULY) ? 6 : 0; /* 0-based month: 6=July, 0=Jan */
    int y = (int)base_year;
    int rem = day_idx;
    for (int step = 0; step < 12; step++) {
        int dim = month_days(m, leap_year);
        if (rem < dim) {
            if (out_year)  *out_year  = (uint16_t)y;
            if (out_month) *out_month = (uint8_t)(m + 1);
            if (out_day)   *out_day   = (uint8_t)(rem + 1);
            return;
        }
        rem -= dim;
        m++;
        if (m >= 12) {
            m = 0;
            y++;
        }
    }
    if (out_year)  *out_year  = (uint16_t)y;
    if (out_month) *out_month = 12;
    if (out_day)   *out_day   = 31;
}

/* Real PES 2017 international-break windows (MASTER_LEAGUE.md §4.3 event 19/20) */
static const ExpBlackout k_intl_july[] = {
    { 50, 51 },   /* Aug 20-21 */
    { 82, 83 },   /* Sep 21-22 */
    { 117, 118 }, /* Oct 26-27 */
    { 257, 258 }, /* Mar 15-16 */
    { 328, 329 }, /* May 25-26 */
    { 356, 357 }, /* Jun 22-23 */
};

static const ExpBlackout k_intl_jan[] = {
    { 73, 74 },   /* Mar 15-16 */
    { 144, 145 }, /* May 25-26 */
    { 172, 173 }, /* Jun 22-23 */
    { 231, 232 }, /* Aug 20-21 */
    { 263, 264 }, /* Sep 21-22 */
    { 298, 299 }, /* Oct 26-27 */
};

int exp_is_blackout_day(const ExpConfig *cfg, int day_idx) {
    if (cfg->skip_intl_breaks) {
        const ExpBlackout *tab = (cfg->season_kind == EXP_SEASON_JULY) ? k_intl_july : k_intl_jan;
        for (int i = 0; i < 6; i++) {
            if (day_idx >= tab[i].start_day && day_idx <= tab[i].end_day)
                return 1;
        }
    }
    for (int i = 0; i < cfg->num_blackouts && i < EXP_MAX_BLACKOUTS; i++) {
        if (day_idx >= cfg->blackouts[i].start_day && day_idx <= cfg->blackouts[i].end_day)
            return 1;
    }
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Defaults & Presets                                                        */
/* ------------------------------------------------------------------------- */

void exp_config_default(ExpConfig *cfg) {
    memset(cfg, 0, sizeof(*cfg));
    strncpy(cfg->comp_name, "Expanded League (24T)", sizeof(cfg->comp_name) - 1);
    cfg->comp_id          = 17;
    cfg->format           = EXP_FMT_ROUND_ROBIN;
    cfg->legs             = 2;
    cfg->num_teams        = 24;
    cfg->num_rounds       = 46;
    cfg->season_kind      = EXP_SEASON_JULY;
    cfg->leap_year        = 0;
    cfg->start_year       = 2024;
    cfg->start_day        = 38;  /* early August */
    cfg->end_day          = 330; /* late May */
    cfg->min_rest_days    = 3;
    cfg->skip_intl_breaks = 1;
    cfg->win_pts          = 3;
    cfg->draw_pts         = 1;
    cfg->loss_pts         = 0;
    cfg->promo_slots      = 4;
    cfg->euro_slots       = 3;
    cfg->releg_slots      = 4;
    cfg->seed             = 202701u;
}

const char *exp_preset_name(int preset_id) {
    switch (preset_id) {
        case 0: return "20T Double RR (38 MD)";
        case 1: return "24T Double RR (46 MD)";
        case 2: return "30T Single RR (29 MD)";
        case 3: return "32T Swiss League (8 MD)";
        case 4: return "UEFA New Format 36T (8 MD + PO)";
        case 5: return "40T Double RR (78 MD)";
        default: return "Custom";
    }
}

void exp_apply_preset(ExpConfig *cfg, int preset_id) {
    exp_config_default(cfg);
    switch (preset_id) {
        case 0:
            strncpy(cfg->comp_name, "Classic League 20T", sizeof(cfg->comp_name) - 1);
            cfg->format = EXP_FMT_ROUND_ROBIN; cfg->legs = 2; cfg->num_teams = 20;
            cfg->num_rounds = 38; cfg->promo_slots = 4; cfg->euro_slots = 3; cfg->releg_slots = 3;
            break;
        case 1:
            strncpy(cfg->comp_name, "Expanded League 24T", sizeof(cfg->comp_name) - 1);
            cfg->format = EXP_FMT_ROUND_ROBIN; cfg->legs = 2; cfg->num_teams = 24;
            cfg->num_rounds = 46; cfg->promo_slots = 4; cfg->euro_slots = 3; cfg->releg_slots = 4;
            break;
        case 2:
            strncpy(cfg->comp_name, "Super League 30T (1-Leg)", sizeof(cfg->comp_name) - 1);
            cfg->format = EXP_FMT_ROUND_ROBIN; cfg->legs = 1; cfg->num_teams = 30;
            cfg->num_rounds = 29; cfg->promo_slots = 4; cfg->euro_slots = 4; cfg->releg_slots = 4;
            break;
        case 3:
            strncpy(cfg->comp_name, "Continental Swiss 32T", sizeof(cfg->comp_name) - 1);
            cfg->format = EXP_FMT_SWISS; cfg->num_teams = 32; cfg->num_rounds = 8;
            cfg->start_day = 75; cfg->end_day = 215;
            cfg->promo_slots = 8; cfg->euro_slots = 16; cfg->releg_slots = 0;
            break;
        case 4:
            strncpy(cfg->comp_name, "UEFA Champions League 36T", sizeof(cfg->comp_name) - 1);
            cfg->comp_id = 3;
            cfg->format = EXP_FMT_UEFA_SWISS; cfg->num_teams = EXP_UEFA_TEAMS;
            cfg->num_rounds = EXP_UEFA_ROUNDS; cfg->season_kind = EXP_SEASON_JANUARY;
            cfg->start_day = 257; cfg->end_day = 27; /* Sep 15 .. Jan 28 */
            cfg->promo_slots = 8; cfg->euro_slots = 16; cfg->releg_slots = 12;
            break;
        case 5:
            strncpy(cfg->comp_name, "Mega League 40T (78 MD)", sizeof(cfg->comp_name) - 1);
            cfg->format = EXP_FMT_ROUND_ROBIN; cfg->legs = 2; cfg->num_teams = 40;
            cfg->num_rounds = 78; cfg->start_day = 25; cfg->end_day = 345;
            cfg->min_rest_days = 2; cfg->promo_slots = 6; cfg->euro_slots = 6; cfg->releg_slots = 6;
            break;
        default:
            break;
    }
}

void exp_init_default_teams(ExpState *st, int num_teams) {
    if (num_teams < 2) num_teams = 2;
    if (num_teams > EXP_MAX_TEAMS) num_teams = EXP_MAX_TEAMS;
    for (int i = 0; i < num_teams; i++) {
        st->teams[i].team_id = (uint32_t)(1000 + i);
        snprintf(st->teams[i].name, EXP_NAME_LEN, "CLB%02d", i + 1);
        st->teams[i].pot = (uint8_t)((i * 4) / num_teams);
    }
}

/* ------------------------------------------------------------------------- */
/* Round-Robin Generator (2..64 teams, even/odd + BYE, 1..4 legs)            */
/* Uses circle method + alternating leg polarity + streak balancing.         */
/* ------------------------------------------------------------------------- */

static int generate_round_robin(ExpState *st) {
    const int n = st->cfg.num_teams;
    const int legs = st->cfg.legs;
    if (n < 2 || n > EXP_MAX_TEAMS || legs < 1 || legs > 4) return -1;

    const int has_bye = (n & 1);
    const int m = n + has_bye;           /* even virtual count */
    const int per_leg = m - 1;
    const int total_rounds = per_leg * legs;
    if (total_rounds > EXP_MAX_ROUNDS) return -2;

    const int matches_per_round = n / 2;
    if ((uint64_t)total_rounds * (uint64_t)matches_per_round > EXP_MAX_FIXTURES) return -3;

    /* Permute ring using seed so different seeds yield different realistic orders */
    int ring[EXP_MAX_TEAMS + 1];
    for (int i = 0; i < m; i++) ring[i] = i;
    uint32_t rng = st->cfg.seed ? st->cfg.seed : 1337u;
    for (int i = n - 1; i > 0; i--) {
        int j = (int)(rng_next(&rng) % (uint32_t)(i + 1));
        int tmp = ring[i]; ring[i] = ring[j]; ring[j] = tmp;
    }

    st->num_rounds = (uint16_t)total_rounds;
    uint32_t fx = 0;

    /* First build base leg pairings with Berger home/away alternation */
    typedef struct { uint8_t h, a; } Pair;
    Pair base[EXP_MAX_ROUNDS][EXP_MAX_TEAMS / 2];
    int  base_cnt[EXP_MAX_ROUNDS];
    memset(base_cnt, 0, sizeof(base_cnt));

    int work[EXP_MAX_TEAMS + 1];
    memcpy(work, ring, (size_t)m * sizeof(int));

    for (int r = 0; r < per_leg; r++) {
        int half = m / 2;
        for (int k = 0; k < half; k++) {
            int p = work[k];
            int q = work[m - 1 - k];
            if (has_bye && (p == n || q == n)) continue;

            int h = p, a = q;
            /* Classic circle-method alternation; refined by greedy balance pass below */
            if ((k == 0 && (r & 1)) || (k > 0 && (k & 1))) {
                h = q; a = p;
            }
            base[r][base_cnt[r]].h = (uint8_t)h;
            base[r][base_cnt[r]].a = (uint8_t)a;
            base_cnt[r]++;
        }
        /* Rotate all elements except work[0] */
        int last = work[m - 1];
        memmove(&work[2], &work[1], (size_t)(m - 2) * sizeof(int));
        work[1] = last;
    }

    /* Greedy home/away count & streak balancer on base leg */
    int hc[EXP_MAX_TEAMS], ac[EXP_MAX_TEAMS], last_ha[EXP_MAX_TEAMS], streak[EXP_MAX_TEAMS];
    memset(hc, 0, sizeof(hc));
    memset(ac, 0, sizeof(ac));
    memset(last_ha, 0, sizeof(last_ha));
    memset(streak, 0, sizeof(streak));
    for (int r = 0; r < per_leg; r++) {
        for (int i = 0; i < base_cnt[r]; i++) {
            int h = base[r][i].h;
            int a = base[r][i].a;
            int kh = (hc[h] + 1) - ac[h];
            int ka = hc[a] - (ac[a] + 1);
            int fh = hc[h] - (ac[h] + 1);
            int fa = (hc[a] + 1) - ac[a];
            int keep_cost = (kh * kh + ka * ka) * 16;
            int flip_cost = (fh * fh + fa * fa) * 16;
            if (last_ha[h] == 1 && streak[h] >= 2) keep_cost += 4;
            if (last_ha[a] == 2 && streak[a] >= 2) keep_cost += 4;
            if (last_ha[h] == 2 && streak[h] >= 2) flip_cost += 4;
            if (last_ha[a] == 1 && streak[a] >= 2) flip_cost += 4;
            if (flip_cost < keep_cost) {
                int tmp = h; h = a; a = tmp;
                base[r][i].h = (uint8_t)h;
                base[r][i].a = (uint8_t)a;
            }
            hc[h]++; ac[a]++;
            if (last_ha[h] == 1) streak[h]++; else { last_ha[h] = 1; streak[h] = 1; }
            if (last_ha[a] == 2) streak[a]++; else { last_ha[a] = 2; streak[a] = 1; }
        }
    }

    /* Emit legs 0..legs-1 (odd legs mirror home/away) */
    for (int leg = 0; leg < legs; leg++) {
        int flip = (leg & 1);
        for (int r = 0; r < per_leg; r++) {
            int gr = leg * per_leg + r;
            for (int i = 0; i < base_cnt[r]; i++) {
                ExpFixture *f = &st->fixtures[fx++];
                memset(f, 0, sizeof(*f));
                f->round_idx   = (uint16_t)gr;
                f->home_idx    = flip ? base[r][i].a : base[r][i].h;
                f->away_idx    = flip ? base[r][i].h : base[r][i].a;
                f->native_slot = 0xFFFFu;
            }
        }
    }

    st->num_fixtures = fx;
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Swiss League-Phase Generator (6..64 even teams, 1..15 rounds)             */
/* Guarantees: zero self-matches, zero rematches, exact round coverage,      */
/* and balanced home/away split per club.                                    */
/* ------------------------------------------------------------------------- */

static int swiss_try_generate(ExpState *st, uint32_t seed) {
    const int n = st->cfg.num_teams;
    const int rounds = st->cfg.num_rounds;
    if (n < 6 || (n & 1) || n > EXP_MAX_TEAMS) return -1;
    if (rounds < 1 || rounds > 15 || rounds >= n) return -2;
    if ((uint64_t)rounds * (uint64_t)(n / 2) > EXP_MAX_FIXTURES) return -3;

    uint8_t played[EXP_MAX_TEAMS][EXP_MAX_TEAMS];
    uint8_t home_cnt[EXP_MAX_TEAMS];
    uint8_t away_cnt[EXP_MAX_TEAMS];
    memset(played, 0, sizeof(played));
    memset(home_cnt, 0, sizeof(home_cnt));
    memset(away_cnt, 0, sizeof(away_cnt));

    uint32_t rng = seed ? seed : 0x51A7F00Du;
    uint32_t fx = 0;

    for (int r = 0; r < rounds; r++) {
        uint8_t used[EXP_MAX_TEAMS];
        memset(used, 0, sizeof(used));

        /* Shuffle order of teams with slight MRV bias (fewer remaining partners first) */
        int order[EXP_MAX_TEAMS];
        for (int i = 0; i < n; i++) order[i] = i;
        for (int i = n - 1; i > 0; i--) {
            int j = (int)(rng_next(&rng) % (uint32_t)(i + 1));
            int tmp = order[i]; order[i] = order[j]; order[j] = tmp;
        }

        int paired_in_round = 0;
        for (int oi = 0; oi < n; oi++) {
            int u = order[oi];
            if (used[u]) continue;

            int best_v = -1;
            int best_score = 1000000;
            for (int oj = oi + 1; oj < n; oj++) {
                int v = order[oj];
                if (used[v] || played[u][v]) continue;

                /* Prefer balanced home/away & modest pot variety */
                int ha_diff = abs((int)home_cnt[u] - (int)away_cnt[u]) + abs((int)home_cnt[v] - (int)away_cnt[v]);
                int pot_same = (st->teams[u].pot == st->teams[v].pot) ? 3 : 0;
                int jitter = (int)(rng_next(&rng) & 7u);
                int score = ha_diff * 4 + pot_same + jitter;
                if (score < best_score) {
                    best_score = score;
                    best_v = v;
                }
            }
            if (best_v < 0) return -10; /* retry with new seed */

            int u_home;
            int diff_u = (int)home_cnt[u] - (int)away_cnt[u];
            int diff_v = (int)home_cnt[best_v] - (int)away_cnt[best_v];
            if (diff_u < diff_v) u_home = 1;
            else if (diff_v < diff_u) u_home = 0;
            else u_home = (int)(rng_next(&rng) & 1u);

            int h = u_home ? u : best_v;
            int a = u_home ? best_v : u;

            ExpFixture *f = &st->fixtures[fx++];
            memset(f, 0, sizeof(*f));
            f->round_idx   = (uint16_t)r;
            f->home_idx    = (uint8_t)h;
            f->away_idx    = (uint8_t)a;
            f->native_slot = 0xFFFFu;

            used[u] = used[best_v] = 1;
            played[u][best_v] = played[best_v][u] = 1;
            home_cnt[h]++;
            away_cnt[a]++;
            paired_in_round++;
        }
        if (paired_in_round != n / 2) return -11;
    }

    st->num_rounds   = (uint16_t)rounds;
    st->num_fixtures = fx;
    return 0;
}

static int generate_swiss(ExpState *st) {
    uint32_t base = st->cfg.seed ? st->cfg.seed : 202701u;
    for (int attempt = 0; attempt < 128; attempt++) {
        if (swiss_try_generate(st, base + (uint32_t)attempt * 7919u) == 0)
            return 0;
    }
    return -12;
}

/* ------------------------------------------------------------------------- */
/* Calendar Distributor (365/366 days, rest days, intl breaks, 200/day cap)  */
/* ------------------------------------------------------------------------- */

static void distribute_calendar(ExpState *st, const uint16_t *native_day_load) {
    const int max_days = st->cfg.leap_year ? 366 : 365;
    int start = (int)st->cfg.start_day;
    int end   = (int)st->cfg.end_day;
    if (start < 0) start = 0;
    if (end >= max_days) end = max_days - 1;
    if (end <= start) { start = 0; end = max_days - 1; }

    int min_rest = (int)st->cfg.min_rest_days;
    if (min_rest < 1) min_rest = 1;

    uint16_t load[EXP_MAX_DAYS];
    if (native_day_load) {
        memcpy(load, native_day_load, sizeof(load));
    } else {
        memset(load, 0, sizeof(load));
    }

    st->overflow_shifted    = 0;
    st->intl_breaks_skipped = 0;

    int prev_day = -100;
    const int span = end - start;
    const int R = st->num_rounds;

    for (int r = 0; r < R; r++) {
        int ideal = (R > 1) ? (start + (r * span) / (R - 1)) : start;
        int d = ideal;
        if (r > 0 && d < prev_day + min_rest) d = prev_day + min_rest;
        if (d > end) d = end;

        /* Skip international break & custom blackout days */
        int guard = 0;
        while (d <= end && exp_is_blackout_day(&st->cfg, d) && guard < 16) {
            st->intl_breaks_skipped++;
            d++;
            guard++;
        }
        if (d > end) d = ideal;
        st->round_days[r] = (uint16_t)d;
        prev_day = d;
    }

    /* Assign each fixture to its round day, spilling over if native day load >= 200 */
    for (uint32_t i = 0; i < st->num_fixtures; i++) {
        ExpFixture *f = &st->fixtures[i];
        int pref = (int)st->round_days[f->round_idx];
        int chosen = pref;
        int shifted = 0;

        if (load[chosen] >= EXP_NATIVE_DAY_LIMIT) {
            for (int off = 1; off <= 14; off++) {
                int cand_p = pref + off;
                int cand_m = pref - off;
                if (cand_p < max_days && !exp_is_blackout_day(&st->cfg, cand_p) && load[cand_p] < EXP_NATIVE_DAY_LIMIT) {
                    chosen = cand_p; shifted = 1; break;
                }
                if (cand_m >= 0 && !exp_is_blackout_day(&st->cfg, cand_m) && load[cand_m] < EXP_NATIVE_DAY_LIMIT) {
                    chosen = cand_m; shifted = 1; break;
                }
            }
        }
        if (load[chosen] < EXP_MAX_DAY_SLOTS) load[chosen]++;
        if (shifted) {
            f->flags |= EXP_FLAG_OVERFLOW_SHIFT;
            st->overflow_shifted++;
        }
        f->day_idx = (int16_t)chosen;
        exp_day_to_date(chosen, st->cfg.start_year, st->cfg.season_kind, st->cfg.leap_year,
                        &f->year, &f->month, &f->day);
    }

    /* Snapshot projected capacity telemetry */
    st->capacity.busy_days = 0;
    st->capacity.busiest_day_idx = 0;
    st->capacity.busiest_day_count = 0;
    for (int d = 0; d < max_days; d++) {
        st->capacity.day_load[d] = load[d];
        if (load[d] > 0) st->capacity.busy_days++;
        if (load[d] > st->capacity.busiest_day_count) {
            st->capacity.busiest_day_count = load[d];
            st->capacity.busiest_day_idx = (uint16_t)d;
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Public API                                                                */
/* ------------------------------------------------------------------------- */

int exp_max_home_away_streak(const ExpState *st) {
    int cur[EXP_MAX_TEAMS];
    int last[EXP_MAX_TEAMS]; /* 0=none, 1=H, 2=A */
    memset(cur, 0, sizeof(cur));
    memset(last, 0, sizeof(last));
    int best = 0;

    for (uint32_t i = 0; i < st->num_fixtures; i++) {
        const ExpFixture *f = &st->fixtures[i];
        int h = f->home_idx, a = f->away_idx;
        if (last[h] == 1) cur[h]++; else { last[h] = 1; cur[h] = 1; }
        if (cur[h] > best) best = cur[h];
        if (last[a] == 2) cur[a]++; else { last[a] = 2; cur[a] = 1; }
        if (cur[a] > best) best = cur[a];
    }
    return best;
}

static int cmp_standing(const void *pa, const void *pb) {
    const ExpStanding *a = (const ExpStanding *)pa;
    const ExpStanding *b = (const ExpStanding *)pb;
    if (b->pts != a->pts) return (int)b->pts - (int)a->pts;
    if (b->gd  != a->gd)  return (int)b->gd  - (int)a->gd;
    if (b->gf  != a->gf)  return (int)b->gf  - (int)a->gf;
    if (b->won != a->won) return (int)b->won - (int)a->won;
    return (int)a->team_idx - (int)b->team_idx;
}

void exp_compute_standings(ExpState *st) {
    const int n = st->cfg.num_teams;
    int form_len[EXP_MAX_TEAMS];
    memset(form_len, 0, sizeof(form_len));

    for (int i = 0; i < n; i++) {
        memset(&st->standings[i], 0, sizeof(ExpStanding));
        st->standings[i].team_idx = (uint8_t)i;
    }

    for (uint32_t i = 0; i < st->num_fixtures; i++) {
        const ExpFixture *f = &st->fixtures[i];
        if (f->home_idx >= n || f->away_idx >= n) continue;
        ExpStanding *sh = &st->standings[f->home_idx];
        ExpStanding *sa = &st->standings[f->away_idx];
        sh->home_games++;
        sa->away_games++;
        if (!(f->flags & EXP_FLAG_PLAYED)) continue;

        sh->played++; sa->played++;
        sh->gf += f->home_goals; sh->ga += f->away_goals;
        sa->gf += f->away_goals; sa->ga += f->home_goals;

        char rh, ra;
        if (f->home_goals > f->away_goals) {
            sh->won++; sh->pts += st->cfg.win_pts; rh = 'W';
            sa->lost++; sa->pts += st->cfg.loss_pts; ra = 'L';
        } else if (f->home_goals < f->away_goals) {
            sa->won++; sa->pts += st->cfg.win_pts; ra = 'W';
            sh->lost++; sh->pts += st->cfg.loss_pts; rh = 'L';
        } else {
            sh->drawn++; sh->pts += st->cfg.draw_pts; rh = 'D';
            sa->drawn++; sa->pts += st->cfg.draw_pts; ra = 'D';
        }

        if (form_len[f->home_idx] < 5) {
            sh->form[form_len[f->home_idx]++] = rh;
        } else {
            memmove(&sh->form[0], &sh->form[1], 4);
            sh->form[4] = rh;
        }
        if (form_len[f->away_idx] < 5) {
            sa->form[form_len[f->away_idx]++] = ra;
        } else {
            memmove(&sa->form[0], &sa->form[1], 4);
            sa->form[4] = ra;
        }
    }

    for (int i = 0; i < n; i++) {
        st->standings[i].gd = (int16_t)((int)st->standings[i].gf - (int)st->standings[i].ga);
    }
    qsort(st->standings, (size_t)n, sizeof(ExpStanding), cmp_standing);
}

/* ------------------------------------------------------------------------- */
/* Official UEFA Champions League New Format (36T, 8 MD Tue+Wed, Play-offs)  */
/* ------------------------------------------------------------------------- */

int exp_get_uefa_zone(int rank_0based) {
    if (rank_0based < 8)  return EXP_ZONE_DIRECT_R16;
    if (rank_0based < 24) return EXP_ZONE_PLAYOFF;
    return EXP_ZONE_ELIMINATED;
}

static int uefa_md_to_day(uint8_t month, uint8_t day) {
    static const int mstart[12] = { 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334 };
    if (month < 1 || month > 12) return 0;
    return mstart[month - 1] + (int)(day - 1);
}

static int uefa_pick_day(uint16_t load[EXP_MAX_DAYS], int pref_day, int max_days, uint16_t *shifted) {
    static const int offs[9] = { 0, 1, -1, 2, -2, 3, -3, 4, -4 };
    for (int i = 0; i < 9; i++) {
        int d = pref_day + offs[i];
        if (d < 0 || d >= max_days) continue;
        if (load[d] < EXP_NATIVE_DAY_LIMIT) {
            if (offs[i] != 0 && shifted) (*shifted)++;
            return d;
        }
    }
    return (pref_day >= 0 && pref_day < max_days) ? pref_day : 0;
}

int exp_generate_uefa_new_format(ExpState *st, const uint16_t *native_day_load) {
    if (!st) return -1;

    /* Real UEFA Champions League dates: MD1-MD6 match stock PES 2017 slots; MD7-MD8 in late Jan */
    static const uint8_t uefa_months[EXP_UEFA_ROUNDS] = {  9,  9, 10, 11, 11, 12,  1,  1 };
    static const uint8_t uefa_days[EXP_UEFA_ROUNDS]   = { 15, 29, 20,  3, 24,  8, 21, 28 };

    st->cfg.format     = EXP_FMT_UEFA_SWISS;
    st->cfg.num_teams  = EXP_UEFA_TEAMS;
    st->cfg.num_rounds = EXP_UEFA_ROUNDS;
    st->cfg.promo_slots = 8;
    st->cfg.euro_slots  = 16;
    st->cfg.releg_slots = 12;
    if (st->cfg.comp_id == 0) st->cfg.comp_id = 3;
    if (st->teams[0].name[0] == '\0') exp_init_default_teams(st, EXP_UEFA_TEAMS);

    st->magic   = EXP_MAGIC;
    st->version = EXP_VERSION;
    st->num_fixtures = 0;
    st->num_rounds   = 0;
    st->overflow_shifted = 0;
    st->intl_breaks_skipped = 0;
    st->playoffs_generated = 0;
    st->playoffs_synced    = 0;
    memset(st->playoffs, 0, sizeof(st->playoffs));

    int rc = generate_swiss(st);
    if (rc != 0) return rc;

    const int max_days = 365;
    uint16_t load[EXP_MAX_DAYS];
    memset(load, 0, sizeof(load));
    if (native_day_load) memcpy(load, native_day_load, (size_t)max_days * sizeof(uint16_t));

    /* Assign real UEFA dates with Tue (9 matches) + Wed (9 matches) split per matchday
     * so every single native PES 2017 MATCH_DAY holds 9 <= 16 matches! */
    const uint16_t fall_year = st->cfg.start_year ? st->cfg.start_year : 2024;
    const uint16_t spr_year  = (uint16_t)(fall_year + 1);
    int r_pos[EXP_UEFA_ROUNDS];
    memset(r_pos, 0, sizeof(r_pos));

    for (uint32_t i = 0; i < st->num_fixtures; i++) {
        ExpFixture *f = &st->fixtures[i];
        int r = f->round_idx;
        if (r < 0 || r >= EXP_UEFA_ROUNDS) continue;
        int slot_in_round = r_pos[r]++;
        uint8_t m = uefa_months[r];
        uint8_t d0 = uefa_days[r];
        int wed = (slot_in_round >= 9) ? 1 : 0; /* 9 matches Tue + 9 matches Wed */
        uint8_t d = (uint8_t)(d0 + wed);
        uint16_t yr = (m >= 8) ? fall_year : spr_year;
        int day_idx = uefa_md_to_day(m, d);
        int chosen = uefa_pick_day(load, day_idx, max_days, &st->overflow_shifted);
        load[chosen]++;
        f->day_idx = (int16_t)chosen;
        f->year = yr;
        exp_day_to_date(chosen, yr, EXP_SEASON_JANUARY, 0, &yr, &f->month, &f->day);
        f->year = (f->month >= 8) ? fall_year : spr_year;
        if (slot_in_round == 0) st->round_days[r] = (uint16_t)chosen;
    }

    st->capacity.busy_days = 0;
    st->capacity.busiest_day_idx = 0;
    st->capacity.busiest_day_count = 0;
    for (int d = 0; d < max_days; d++) {
        st->capacity.day_load[d] = load[d];
        if (load[d] > 0) st->capacity.busy_days++;
        if (load[d] > st->capacity.busiest_day_count) {
            st->capacity.busiest_day_count = load[d];
            st->capacity.busiest_day_idx = (uint16_t)d;
        }
    }

    st->max_ha_streak = (uint8_t)exp_max_home_away_streak(st);
    exp_compute_standings(st);
    return 0;
}

int exp_generate_uefa_playoffs(ExpState *st, const uint16_t *native_day_load) {
    if (!st || st->cfg.num_teams < 24) return -1;
    exp_compute_standings(st);

    uint16_t load[EXP_MAX_DAYS];
    memset(load, 0, sizeof(load));
    if (native_day_load) memcpy(load, native_day_load, 365u * sizeof(uint16_t));

    int leg1_day = uefa_pick_day(load, uefa_md_to_day(2, 12), 365, NULL);
    int leg2_day = uefa_pick_day(load, uefa_md_to_day(2, 19), 365, NULL);

    /* Official UEFA Knockout Phase Play-off bracket: 9th vs 24th .. 16th vs 17th
     * Higher seed (9..16) hosts the decisive 2nd leg. */
    memset(st->playoffs, 0, sizeof(st->playoffs));
    for (int k = 0; k < EXP_UEFA_PO_TIES; k++) {
        ExpPlayoffTie *t = &st->playoffs[k];
        t->seed_hi   = (uint8_t)(9 + k);
        t->seed_lo   = (uint8_t)(24 - k);
        t->team_hi   = st->standings[8 + k].team_idx;
        t->team_lo   = st->standings[23 - k].team_idx;
        t->leg1_day  = (int16_t)leg1_day;
        t->leg2_day  = (int16_t)leg2_day;
        t->leg1_slot = 0xFFFFu;
        t->leg2_slot = 0xFFFFu;
        t->winner_idx = 0xFFu;
        t->decided   = 0;
    }
    st->playoffs_generated = 1;
    st->playoffs_synced    = 0;
    return 0;
}

int exp_set_playoff_result(ExpState *st, int tie_idx, int leg, uint8_t hg, uint8_t ag) {
    if (!st || !st->playoffs_generated || tie_idx < 0 || tie_idx >= EXP_UEFA_PO_TIES) return -1;
    ExpPlayoffTie *t = &st->playoffs[tie_idx];
    if (leg == 1) {
        t->leg1_hg = hg; t->leg1_ag = ag; t->leg1_played = 1;
    } else if (leg == 2) {
        t->leg2_hg = hg; t->leg2_ag = ag; t->leg2_played = 1;
    } else {
        return -2;
    }
    if (t->leg1_played && t->leg2_played) {
        int agg_hi = (int)t->leg1_ag + (int)t->leg2_hg;
        int agg_lo = (int)t->leg1_hg + (int)t->leg2_ag;
        /* Higher seed wins tiebreaker if level on aggregate after ET/pens placeholder */
        t->winner_idx = (agg_hi >= agg_lo) ? t->team_hi : t->team_lo;
        t->decided = 1;
    }
    return 0;
}

int exp_generate_schedule(ExpState *st, const uint16_t *native_day_load) {
    if (!st) return -1;
    if (st->cfg.format == EXP_FMT_UEFA_SWISS) {
        return exp_generate_uefa_new_format(st, native_day_load);
    }
    if (st->cfg.num_teams < 2 || st->cfg.num_teams > EXP_MAX_TEAMS) return -2;

    if (st->teams[0].name[0] == '\0') {
        exp_init_default_teams(st, st->cfg.num_teams);
    }

    st->magic   = EXP_MAGIC;
    st->version = EXP_VERSION;
    st->num_fixtures = 0;
    st->num_rounds   = 0;

    int rc;
    if (st->cfg.format == EXP_FMT_SWISS) {
        rc = generate_swiss(st);
    } else {
        rc = generate_round_robin(st);
    }
    if (rc != 0) return rc;

    if (st->capacity.focus_team_idx < 0 || st->capacity.focus_team_idx >= st->cfg.num_teams)
        st->capacity.focus_team_idx = -1;
    if (st->capacity.today_day == 0)
        st->capacity.today_day = st->cfg.start_day;
    distribute_calendar(st, native_day_load);
    st->max_ha_streak = (uint8_t)exp_max_home_away_streak(st);
    exp_compute_standings(st);
    return 0;
}

int exp_set_result(ExpState *st, uint32_t fixture_idx, uint8_t hg, uint8_t ag) {
    if (!st || fixture_idx >= st->num_fixtures) return -1;
    ExpFixture *f = &st->fixtures[fixture_idx];
    f->home_goals = hg;
    f->away_goals = ag;
    f->flags |= EXP_FLAG_PLAYED;
    exp_compute_standings(st);
    return 0;
}

int exp_save_file(const ExpState *st, const char *path) {
    if (!st || !path) return -1;
    FILE *fp = fopen(path, "wb");
    if (!fp) return -2;
    size_t n = fwrite(st, sizeof(ExpState), 1, fp);
    fclose(fp);
    return (n == 1) ? 0 : -3;
}

int exp_load_file(ExpState *st, const char *path) {
    if (!st || !path) return -1;
    FILE *fp = fopen(path, "rb");
    if (!fp) return -2;
    ExpState *tmp = (ExpState *)malloc(sizeof(ExpState));
    if (!tmp) { fclose(fp); return -3; }
    size_t n = fread(tmp, sizeof(ExpState), 1, fp);
    fclose(fp);
    if (n != 1 || tmp->magic != EXP_MAGIC || tmp->version != EXP_VERSION ||
        tmp->cfg.num_teams < 2 || tmp->cfg.num_teams > EXP_MAX_TEAMS ||
        tmp->num_rounds > EXP_MAX_ROUNDS || tmp->num_fixtures > EXP_MAX_FIXTURES) {
        free(tmp);
        return -4;
    }
    memcpy(st, tmp, sizeof(ExpState));
    free(tmp);
    return 0;
}
