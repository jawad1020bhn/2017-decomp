/*
 * swiss_core.h — PES 2017 Modern UEFA Champions League (Swiss Format) Engine
 *
 * Portable C99 core shared by:
 *   - pes17_swiss.dll / pes17_swiss.asi  (native 32-bit Windows DLL hook)
 *   - test_swiss                         (native Linux/Windows unit & fuzz tests)
 *
 * Implements the 2024+ UEFA Champions League format:
 *   - 36 clubs seeded into 4 pots of 9
 *   - 8 matchdays (144 matches): every club plays 2 opponents from each pot
 *     (1 home + 1 away per pot = 4 home, 4 away, 8 unique opponents)
 *   - Optional same-nation clash avoidance (best-effort with strict fallback)
 *   - Official League Phase tiebreakers: Pts -> GD -> GF -> Away GF -> W -> Away W -> Seed
 *   - Knockout Phase Play-offs (9th-24th): 8 seeded two-legged ties (16 matches)
 *   - Round of 16 hand-off: Top 8 + 8 Play-off winners (16 teams)
 */

#ifndef PES17_SWISS_CORE_H
#define PES17_SWISS_CORE_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SWISS_NUM_TEAMS        36
#define SWISS_NUM_POTS          4
#define SWISS_POT_SIZE          9
#define SWISS_MATCHDAYS         8
#define SWISS_MATCHES_PER_MD   18
#define SWISS_LP_MATCHES      144  /* 36 * 8 / 2 */
#define SWISS_PO_TIES           8  /* 9th..24th */
#define SWISS_PO_MATCHES       16  /* 8 ties * 2 legs */
#define SWISS_TOTAL_MATCHES   160  /* 144 + 16 */
#define SWISS_R16_TEAMS        16  /* Top 8 + 8 PO winners */

#define SWISS_STATE_MAGIC   0x53573137u /* "71WS" */
#define SWISS_STATE_VERSION 1u

typedef enum {
    SWISS_PHASE_IDLE = 0,
    SWISS_PHASE_LEAGUE_ACTIVE = 1,
    SWISS_PHASE_PLAYOFFS_ACTIVE = 2,
    SWISS_PHASE_R16_READY = 3,
    SWISS_PHASE_R16_SEEDED = 4
} SwissPhase;

typedef enum {
    SWISS_STATUS_R16_DIRECT = 0,  /* ranks 1..8   */
    SWISS_STATUS_PO_SEEDED  = 1,  /* ranks 9..16  */
    SWISS_STATUS_PO_UNSEED  = 2,  /* ranks 17..24 */
    SWISS_STATUS_ELIMINATED = 3   /* ranks 25..36 */
} SwissQualStatus;

typedef struct {
    uint32_t packed_id;    /* Exact PES 2017 packed team id (idx in bits 0..13) */
    uint16_t table_idx;    /* Low 14 bits: index in ML team table */
    uint16_t rank_pos;     /* 1-based ML club ranking position (for seeding/tiebreak) */
    uint16_t nation_id;    /* 0 if unknown/disabled */
    uint8_t  pot;          /* 0..3 (Pot 1..Pot 4) */
    uint8_t  is_expansion; /* 1 if added beyond stock 32 UCL clubs */
    char     name[32];     /* Optional short display name */
} SwissTeam;

typedef struct {
    uint8_t  round;        /* 0..7 for LP, 8 = PO Leg 1, 9 = PO Leg 2 */
    uint8_t  home_slot;    /* 0..35 index into state->teams */
    uint8_t  away_slot;    /* 0..35 index into state->teams */
    uint8_t  played;       /* 1 when result recorded */
    uint8_t  home_goals;
    uint8_t  away_goals;
    uint16_t match_slot;   /* PES 2017 match table index (0..8999), 0xffff if unset */
    uint16_t year;
    uint8_t  month;
    uint8_t  day;
} SwissMatch;

typedef struct {
    uint8_t  slot;         /* 0..35 */
    uint8_t  rank;         /* 1..36 */
    uint8_t  played;
    uint8_t  wins;
    uint8_t  draws;
    uint8_t  losses;
    uint8_t  away_wins;
    uint8_t  qual_status;  /* SwissQualStatus */
    int16_t  gd;
    uint16_t gf;
    uint16_t ga;
    uint16_t away_gf;
    uint16_t points;
} SwissStanding;

typedef struct {
    uint8_t  seeded_slot;    /* Higher ranked (9..16) — hosts Leg 2 */
    uint8_t  unseeded_slot;  /* Lower ranked (17..24) — hosts Leg 1 */
    uint8_t  seeded_rank;    /* 9..16 */
    uint8_t  unseeded_rank;  /* 17..24 */
    uint8_t  leg1_idx;       /* index inside po_matches[0..15] */
    uint8_t  leg2_idx;       /* index inside po_matches[0..15] */
    uint8_t  resolved;       /* 1 when both legs played */
    uint8_t  winner_slot;    /* 0..35 */
} SwissPlayoffTie;

typedef struct {
    uint32_t        magic;
    uint32_t        version;
    uint32_t        season_year;
    uint32_t        seed;
    uint32_t        phase;               /* SwissPhase */
    uint32_t        flags;               /* bit 0 = nation rule enforced */
    SwissTeam       teams[SWISS_NUM_TEAMS];
    SwissMatch      lp_matches[SWISS_LP_MATCHES];
    SwissMatch      po_matches[SWISS_PO_MATCHES];
    SwissPlayoffTie po_ties[SWISS_PO_TIES];
    uint8_t         r16_slots[SWISS_R16_TEAMS]; /* slots 0..35 */
    uint32_t        r16_packed_ids[SWISS_R16_TEAMS];
    uint32_t        crc32;
} SwissState;

typedef struct {
    int enforce_nation_rule; /* 1 = avoid same-nation opponents when possible */
    int max_attempts;        /* 0 = default (200) */
} SwissDrawOptions;

typedef struct {
    int ok;
    int total_matches;
    int bad_match_count;
    int bad_pot_balance;
    int bad_home_away;
    int duplicate_opponents;
    int self_matches;
    int same_nation_clashes;
    int bad_md_coverage;
} SwissDrawReport;

/* Initialize state and sort/assign 36 teams into 4 pots of 9 by rank_pos. */
int swiss_init_state(SwissState *st, uint32_t season_year, uint32_t seed,
                     const SwissTeam teams[SWISS_NUM_TEAMS]);

/* Generate the 8-matchday, 144-match UEFA Swiss League Phase draw. */
int swiss_generate_draw(SwissState *st, const SwissDrawOptions *opt,
                        SwissDrawReport *report_out);

/* Verify all constraints on state->lp_matches. Returns 1 if valid. */
int swiss_verify_draw(const SwissState *st, SwissDrawReport *report_out);

/* Compute sorted 36-team League Phase standings. */
void swiss_compute_standings(const SwissState *st,
                             SwissStanding out[SWISS_NUM_TEAMS]);

/* Check if all 144 League Phase matches have been played. */
int swiss_lp_complete(const SwissState *st);

/* Generate 8 two-legged Knockout Phase Play-off ties (16 matches). */
int swiss_generate_playoffs(SwissState *st, uint32_t seed);

/* Resolve Play-off winners once all 16 PO matches are played. */
int swiss_resolve_playoffs(SwissState *st);

/* Build the 16-team R16 list (Top 8 + 8 Play-off winners). */
int swiss_build_r16_teams(SwissState *st);

/* Binary persistence with CRC32 verification. */
uint32_t swiss_crc32(const void *data, size_t len);
int swiss_state_save(const SwissState *st, const char *path);
int swiss_state_load(SwissState *st, const char *path);

/* Human-readable / spreadsheet exports (no heavy deps). */
int swiss_export_txt(const SwissState *st, const char *path);
int swiss_export_csv(const SwissState *st, const char *path);

#ifdef __cplusplus
}
#endif

#endif /* PES17_SWISS_CORE_H */
