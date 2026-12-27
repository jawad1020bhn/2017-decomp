/*
 * expander_core.h — ML Season / Competition Expander Core Engine
 *
 * Pure C99, zero external dependencies. Compiles identically on Linux (gcc)
 * and 32-bit Windows (MinGW-w64 i686-w64-mingw32-gcc).
 *
 * Expanded capacities vs stock PES 2017 Master League:
 *   Stock PES 2017 : 300 comps | 9,000 fixtures | 365 days | 200/day | ~58 MDs
 *   Expander Core  : 64 teams/comp | 126 MDs | 24,000 fixtures | 366 days | 512/day
 */

#ifndef EXPANDER_CORE_H
#define EXPANDER_CORE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define EXP_MAGIC               0x45585031u /* "EXP1" */
#define EXP_VERSION             4u

#define EXP_MAX_TEAMS           64
#define EXP_MAX_ROUNDS          126
#define EXP_MAX_FIXTURES        24000
#define EXP_MAX_DAYS            366
#define EXP_MAX_DAY_SLOTS       512
#define EXP_NATIVE_DAY_LIMIT    200
#define EXP_NATIVE_MATCH_LIMIT  9000
#define EXP_NATIVE_COMP_LIMIT   300
#define EXP_MAX_BLACKOUTS       16
#define EXP_NAME_LEN            24

#define EXP_FMT_ROUND_ROBIN     1
#define EXP_FMT_SWISS           2
#define EXP_FMT_UEFA_SWISS      3 /* Official 36T UEFA CL: 8 MD (Tue+Wed 9+9) + Feb Play-offs (9v24..16v17) */

#define EXP_UEFA_TEAMS          36
#define EXP_UEFA_ROUNDS         8
#define EXP_UEFA_FIXTURES       144
#define EXP_UEFA_PO_TIES        8

#define EXP_ZONE_DIRECT_R16     0 /* Ranks 1..8   */
#define EXP_ZONE_PLAYOFF        1 /* Ranks 9..24  */
#define EXP_ZONE_ELIMINATED     2 /* Ranks 25..36 */

#define EXP_SEASON_JULY         0
#define EXP_SEASON_JANUARY      1

#define EXP_FLAG_PLAYED         (1u << 0)
#define EXP_FLAG_OVERFLOW_SHIFT (1u << 1) /* Shifted off preferred day to avoid >200/day */
#define EXP_FLAG_SYNCED_ML      (1u << 2) /* Linked into live PES 2017 mode_data */

typedef struct {
    int16_t start_day; /* inclusive day index 0..365 */
    int16_t end_day;   /* inclusive day index 0..365 */
} ExpBlackout;

typedef struct {
    char     comp_name[48];
    uint16_t comp_id;
    uint8_t  format;          /* EXP_FMT_ROUND_ROBIN or EXP_FMT_SWISS */
    uint8_t  legs;            /* 1..4 for round-robin; ignored for Swiss */
    uint8_t  num_teams;       /* 2..64 */
    uint8_t  num_rounds;      /* auto for RR; 1..15 for Swiss */
    uint8_t  season_kind;     /* EXP_SEASON_JULY or EXP_SEASON_JANUARY */
    uint8_t  leap_year;       /* 0 = 365 days, 1 = 366 days */
    uint16_t start_year;
    uint16_t start_day;       /* first eligible matchday index (0..364/365) */
    uint16_t end_day;         /* last eligible matchday index */
    uint8_t  min_rest_days;   /* minimum days between consecutive rounds (1..14) */
    uint8_t  skip_intl_breaks;
    uint8_t  win_pts;
    uint8_t  draw_pts;
    uint8_t  loss_pts;
    uint8_t  promo_slots;     /* green highlight rows at top */
    uint8_t  euro_slots;      /* blue highlight rows below promo */
    uint8_t  releg_slots;     /* red highlight rows at bottom */
    uint32_t seed;
    uint8_t  num_blackouts;
    ExpBlackout blackouts[EXP_MAX_BLACKOUTS];
} ExpConfig;

typedef struct {
    uint32_t team_id;
    char     name[EXP_NAME_LEN];
    uint8_t  pot;             /* 0..3 seeding pot for Swiss */
    uint32_t assoc_id;        /* domestic league/country association (0 = unique/unknown) */
} ExpTeam;

typedef struct {
    uint16_t round_idx;       /* 0-based round / matchday */
    uint8_t  home_idx;        /* 0..num_teams-1 */
    uint8_t  away_idx;        /* 0..num_teams-1 */
    int16_t  day_idx;         /* 0..365 assigned calendar day */
    uint16_t year;
    uint8_t  month;
    uint8_t  day;
    uint8_t  home_goals;
    uint8_t  away_goals;
    uint8_t  flags;           /* EXP_FLAG_* */
    uint16_t native_slot;     /* 0xFFFF if virtual-only, else PES 2017 match slot */
} ExpFixture;

typedef struct {
    uint8_t  team_idx;
    uint16_t played;
    uint16_t won;
    uint16_t drawn;
    uint16_t lost;
    uint16_t gf;
    uint16_t ga;
    int16_t  gd;
    uint16_t pts;
    uint16_t home_games;
    uint16_t away_games;
    char     form[6];         /* last 5 results: 'W','D','L','\0' */
} ExpStanding;

typedef struct {
    uint32_t active_comps;
    uint32_t used_matches;
    uint32_t free_matches;
    uint16_t busy_days;
    uint16_t busiest_day_idx;
    uint16_t busiest_day_count;
    uint16_t today_day;
    uint32_t synced_fixtures;
    uint16_t retired_old_matches;
    int16_t  focus_team_idx;
    uint16_t day_load[EXP_MAX_DAYS]; /* native PES 2017 occupancy per day */
} ExpCapacity;

typedef struct {
    uint8_t  seed_hi;         /* 9..16 (1-based rank, hosts Leg 2) */
    uint8_t  seed_lo;         /* 17..24 (1-based rank, hosts Leg 1) */
    uint8_t  team_hi;         /* 0..35 index into st->teams */
    uint8_t  team_lo;         /* 0..35 index into st->teams */
    uint8_t  leg1_hg;         /* Leg 1: team_lo vs team_hi */
    uint8_t  leg1_ag;
    uint8_t  leg2_hg;         /* Leg 2: team_hi vs team_lo */
    uint8_t  leg2_ag;
    uint8_t  leg1_played;
    uint8_t  leg2_played;
    int16_t  leg1_day;
    int16_t  leg2_day;
    uint16_t leg1_slot;       /* PES 2017 native match slot or 0xFFFF */
    uint16_t leg2_slot;
    uint8_t  winner_idx;      /* team_idx of winner when decided */
    uint8_t  decided;
} ExpPlayoffTie;

typedef struct {
    uint32_t     magic;
    uint32_t     version;
    ExpConfig    cfg;
    ExpTeam      teams[EXP_MAX_TEAMS];
    uint16_t     num_rounds;
    uint16_t     round_days[EXP_MAX_ROUNDS];
    uint32_t     num_fixtures;
    ExpFixture   fixtures[EXP_MAX_FIXTURES];
    ExpStanding  standings[EXP_MAX_TEAMS];
    uint8_t      max_ha_streak;
    uint16_t     overflow_shifted;
    uint16_t     intl_breaks_skipped;
    ExpCapacity  capacity;
    uint8_t      playoffs_generated;
    uint8_t      playoffs_synced;
    ExpPlayoffTie playoffs[EXP_UEFA_PO_TIES];
} ExpState;

/* Defaults & presets */
void exp_config_default(ExpConfig *cfg);
void exp_apply_preset(ExpConfig *cfg, int preset_id);
const char *exp_preset_name(int preset_id);
#define EXP_PRESET_COUNT 6

/* Date helpers (supports 365-day standard & 366-day leap year) */
void exp_day_to_date(int day_idx, uint16_t base_year, int season_kind, int leap_year,
                     uint16_t *out_year, uint8_t *out_month, uint8_t *out_day);
/* Returns 0=Mon .. 6=Sun (Sakamoto algorithm, exact for Gregorian dates) */
int  exp_weekday(uint16_t year, uint8_t month, uint8_t day);
int  exp_month_days(uint16_t year, uint8_t month, int leap_year);
const char *exp_month_name(uint8_t month);
int  exp_is_blackout_day(const ExpConfig *cfg, int day_idx);

/* Populate default placeholder team names when generating standalone */
void exp_init_default_teams(ExpState *st, int num_teams);

/* Flexible realistic fixture generation + calendar distribution */
/* Returns 0 on success, negative error code on invalid config or failure. */
int  exp_generate_schedule(ExpState *st, const uint16_t *native_day_load);

/* Official UEFA Champions League New Format (36T, 8 MD Tue+Wed 9+9, Feb Play-offs) */
int  exp_generate_uefa_new_format(ExpState *st, const uint16_t *native_day_load);
int  exp_generate_uefa_playoffs(ExpState *st, const uint16_t *native_day_load);
int  exp_set_playoff_result(ExpState *st, int tie_idx, int leg, uint8_t hg, uint8_t ag);
int  exp_get_uefa_zone(int rank_0based); /* EXP_ZONE_* */
int  exp_uefa_check_rules(const ExpState *st, int *out_same_assoc, int *out_over_two,
                          int *out_bad_pots, int *out_bad_ha);

/* Set score & recompute live standings */
int  exp_set_result(ExpState *st, uint32_t fixture_idx, uint8_t hg, uint8_t ag);
void exp_compute_standings(ExpState *st);

/* Telemetry helper */
int  exp_max_home_away_streak(const ExpState *st);

/* Binary persistence (fail-closed magic/version/bounds checks) */
int  exp_save_file(const ExpState *st, const char *path);
int  exp_load_file(ExpState *st, const char *path);

#ifdef __cplusplus
}
#endif

#endif /* EXPANDER_CORE_H */
