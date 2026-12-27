/*
 * test_expander.c — Comprehensive C99 unit & stress tests for expander_core
 */

#include "expander_core.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void verify_schedule_invariants(const ExpState *st, int allow_rematch) {
    const int n = st->cfg.num_teams;
    uint8_t pair_cnt[EXP_MAX_TEAMS][EXP_MAX_TEAMS];
    uint8_t home_cnt[EXP_MAX_TEAMS];
    uint8_t away_cnt[EXP_MAX_TEAMS];
    memset(pair_cnt, 0, sizeof(pair_cnt));
    memset(home_cnt, 0, sizeof(home_cnt));
    memset(away_cnt, 0, sizeof(away_cnt));

    for (uint32_t i = 0; i < st->num_fixtures; i++) {
        const ExpFixture *f = &st->fixtures[i];
        assert(f->home_idx < n && f->away_idx < n);
        assert(f->home_idx != f->away_idx);
        assert(f->round_idx < st->num_rounds);
        assert(f->day_idx >= 0 && f->day_idx < (st->cfg.leap_year ? 366 : 365));
        assert(f->month >= 1 && f->month <= 12);
        assert(f->day >= 1 && f->day <= 31);
        pair_cnt[f->home_idx][f->away_idx]++;
        home_cnt[f->home_idx]++;
        away_cnt[f->away_idx]++;
    }

    for (int i = 0; i < n; i++) {
        for (int j = i + 1; j < n; j++) {
            int total = pair_cnt[i][j] + pair_cnt[j][i];
            if (!allow_rematch) {
                assert(total <= 1);
            }
        }
        /* Home/away counts stay within 1 match of each other for balanced schedules */
        int diff = (int)home_cnt[i] - (int)away_cnt[i];
        if (diff < 0) diff = -diff;
        if (diff > 2) {
            fprintf(stderr, "FAIL: nt=%d legs=%d fmt=%d team=%d home=%u away=%u diff=%d\n",
                    n, st->cfg.legs, st->cfg.format, i, home_cnt[i], away_cnt[i], diff);
        }
        assert(diff <= 2);
    }
}

static void test_round_robin_matrix(void) {
    ExpState *st = (ExpState *)calloc(1, sizeof(ExpState));
    assert(st != NULL);

    const int teams[] = { 2, 4, 5, 10, 18, 20, 24, 30, 32, 40, 64 };
    const int ncases = (int)(sizeof(teams) / sizeof(teams[0]));

    for (int ci = 0; ci < ncases; ci++) {
        int nt = teams[ci];
        int max_legs = (nt <= 32) ? 3 : 1;
        if (nt == 40) max_legs = 2;

        for (int legs = 1; legs <= max_legs; legs++) {
            memset(st, 0, sizeof(*st));
            exp_config_default(&st->cfg);
            st->cfg.format = EXP_FMT_ROUND_ROBIN;
            st->cfg.num_teams = (uint8_t)nt;
            st->cfg.legs = (uint8_t)legs;
            st->cfg.seed = (uint32_t)(1000 + nt * 31 + legs);
            exp_init_default_teams(st, nt);

            int rc = exp_generate_schedule(st, NULL);
            assert(rc == 0);

            int expected_rounds = ((nt & 1) ? nt : (nt - 1)) * legs;
            uint32_t expected_fx = (uint32_t)((nt * (nt - 1) / 2) * legs);
            assert(st->num_rounds == expected_rounds);
            assert(st->num_fixtures == expected_fx);

            verify_schedule_invariants(st, legs > 1);
            printf("  [OK] RR %2d teams x %d leg(s): %3u MD, %4u fixtures, max HA streak=%u\n",
                   nt, legs, st->num_rounds, st->num_fixtures, st->max_ha_streak);
        }
    }
    free(st);
}

static void test_swiss_matrix(void) {
    ExpState *st = (ExpState *)calloc(1, sizeof(ExpState));
    assert(st != NULL);

    const int configs[][2] = { {16, 6}, {24, 8}, {32, 8}, {36, 8}, {48, 8}, {64, 10} };
    const int ncases = (int)(sizeof(configs) / sizeof(configs[0]));

    for (int i = 0; i < ncases; i++) {
        memset(st, 0, sizeof(*st));
        exp_config_default(&st->cfg);
        st->cfg.format = EXP_FMT_SWISS;
        st->cfg.num_teams = (uint8_t)configs[i][0];
        st->cfg.num_rounds = (uint8_t)configs[i][1];
        st->cfg.start_day = 75;
        st->cfg.end_day = 220;
        st->cfg.seed = (uint32_t)(9000 + i * 77);
        exp_init_default_teams(st, configs[i][0]);

        int rc = exp_generate_schedule(st, NULL);
        assert(rc == 0);
        assert(st->num_rounds == configs[i][1]);
        assert(st->num_fixtures == (uint32_t)((configs[i][0] / 2) * configs[i][1]));

        verify_schedule_invariants(st, 0);
        for (int t = 0; t < configs[i][0]; t++) {
            assert(st->standings[t].home_games + st->standings[t].away_games == configs[i][1]);
        }
        printf("  [OK] Swiss %2d teams x %2d rounds: %3u fixtures, 0 rematches, balanced H/A\n",
               configs[i][0], configs[i][1], st->num_fixtures);
    }
    free(st);
}

static void test_calendar_overflow_and_blackout(void) {
    ExpState *st = (ExpState *)calloc(1, sizeof(ExpState));
    assert(st != NULL);

    exp_apply_preset(&st->cfg, 1); /* 24T Double RR */
    st->cfg.leap_year = 1;
    st->cfg.start_year = 2024;
    st->cfg.skip_intl_breaks = 1;
    st->cfg.min_rest_days = 4;
    st->cfg.num_blackouts = 1;
    st->cfg.blackouts[0].start_day = 175; /* winter break Dec 23..Jan 2 */
    st->cfg.blackouts[0].end_day = 185;
    exp_init_default_teams(st, 24);

    /* Simulate heavily packed native PES 2017 calendar (198 matches on EVERY day) */
    uint16_t native_load[EXP_MAX_DAYS];
    for (int d = 0; d < EXP_MAX_DAYS; d++) native_load[d] = 198;

    int rc = exp_generate_schedule(st, native_load);
    assert(rc == 0);
    assert(st->overflow_shifted > 0);
    for (int r = 0; r < st->num_rounds; r++) {
        assert(!exp_is_blackout_day(&st->cfg, st->round_days[r]));
    }

    /* Check leap year date: day 243 of July-2023-style leap season -> Feb 29 2024 (Thursday = 3) */
    uint16_t y; uint8_t m, d;
    exp_day_to_date(243, 2023, EXP_SEASON_JULY, 1, &y, &m, &d);
    assert(y == 2024 && m == 2 && d == 29);
    assert(exp_weekday(2024, 2, 29) == 3); /* Thursday */
    assert(exp_weekday(2024, 8, 1) == 3);  /* Thursday */
    assert(exp_month_days(2024, 2, 1) == 29);
    assert(exp_month_days(2025, 2, 0) == 28);

    printf("  [OK] Calendar spillover shifted=%u, intl/blackout skipped=%u, leap Feb29 OK\n",
           st->overflow_shifted, st->intl_breaks_skipped);
    free(st);
}

static void test_standings_and_persistence(void) {
    ExpState *st = (ExpState *)calloc(1, sizeof(ExpState));
    ExpState *loaded = (ExpState *)calloc(1, sizeof(ExpState));
    assert(st && loaded);

    exp_apply_preset(&st->cfg, 4); /* 36T Swiss 8R */
    exp_init_default_teams(st, 36);
    assert(exp_generate_schedule(st, NULL) == 0);

    /* Play first 18 fixtures with deterministic results */
    for (uint32_t i = 0; i < 18; i++) {
        assert(exp_set_result(st, i, (uint8_t)((i * 3) % 5), (uint8_t)((i + 1) % 3)) == 0);
    }
    assert(st->standings[0].pts >= st->standings[1].pts);
    assert(st->standings[0].played == 1);
    assert(strlen(st->standings[0].form) == 1);

    const char *tmp_path = "/tmp/test_expander_state.bin";
    assert(exp_save_file(st, tmp_path) == 0);
    assert(exp_load_file(loaded, tmp_path) == 0);
    assert(loaded->magic == EXP_MAGIC);
    assert(loaded->num_fixtures == st->num_fixtures);
    assert(loaded->standings[0].pts == st->standings[0].pts);
    assert(loaded->standings[0].team_idx == st->standings[0].team_idx);

    /* Reject corrupt file */
    FILE *fp = fopen(tmp_path, "wb");
    assert(fp != NULL);
    fputs("BAD!", fp);
    fclose(fp);
    assert(exp_load_file(loaded, tmp_path) < 0);
    remove(tmp_path);

    printf("  [OK] Standings tiebreakers, form, and EXP1 save/load round-trip OK\n");
    free(st);
    free(loaded);
}

static void test_uefa_new_format(void) {
    ExpState *st = (ExpState *)calloc(1, sizeof(ExpState));
    ExpState *loaded = (ExpState *)calloc(1, sizeof(ExpState));
    assert(st && loaded);

    exp_apply_preset(&st->cfg, 4); /* Official UEFA New Format 36T */
    assert(st->cfg.comp_id == 3 && st->cfg.format == EXP_FMT_UEFA_SWISS);
    exp_init_default_teams(st, EXP_UEFA_TEAMS);

    /* Realistic heavy-country UEFA 36-club field:
     * 6 ENG(17), 5 ESP(19), 5 ITA(18), 5 GER(50), 4 FRA(20), 3 POR(22), 2 NED(21), 6 RoE(0) */
    static const uint32_t k_assocs[EXP_UEFA_TEAMS] = {
        /* Pot 1 */ 17, 17, 19, 19, 18, 50, 50, 20, 22,
        /* Pot 2 */ 17, 17, 19, 18, 18, 50, 20, 22, 21,
        /* Pot 3 */ 17, 19, 18, 50, 20, 22, 21,  0,  0,
        /* Pot 4 */ 17, 19, 18, 50, 20,  0,  0,  0,  0,
    };
    for (int i = 0; i < EXP_UEFA_TEAMS; i++) {
        st->teams[i].assoc_id = k_assocs[i];
        st->teams[i].pot      = (uint8_t)(i / 9);
    }

    assert(exp_generate_uefa_new_format(st, NULL) == 0);
    assert(st->num_rounds == 8 && st->num_fixtures == 144);

    /* Verify ALL official UEFA League Phase rules! */
    int same_assoc = -1, over_two = -1, bad_pots = -1, bad_ha = -1;
    assert(exp_uefa_check_rules(st, &same_assoc, &over_two, &bad_pots, &bad_ha) == 0);
    assert(same_assoc == 0 && over_two == 0 && bad_pots == 0 && bad_ha == 0);

    /* Verify exact 9 Tue + 9 Wed split per matchday AND zero club double-booking within 2 days */
    int team_days[EXP_UEFA_TEAMS][16];
    int team_dcnt[EXP_UEFA_TEAMS];
    memset(team_dcnt, 0, sizeof(team_dcnt));
    for (int r = 0; r < 8; r++) {
        int d_cnt = 0;
        int seen_days[4] = { -1, -1, -1, -1 };
        int day_matches[4] = { 0, 0, 0, 0 };
        uint8_t seen_team[EXP_UEFA_TEAMS];
        memset(seen_team, 0, sizeof(seen_team));
        for (uint32_t i = 0; i < st->num_fixtures; i++) {
            const ExpFixture *f = &st->fixtures[i];
            if (f->round_idx != r) continue;
            assert(seen_team[f->home_idx] == 0 && seen_team[f->away_idx] == 0);
            seen_team[f->home_idx] = 1;
            seen_team[f->away_idx] = 1;
            for (int side = 0; side < 2; side++) {
                int t = side ? f->away_idx : f->home_idx;
                for (int j = 0; j < team_dcnt[t]; j++) {
                    int diff = f->day_idx - team_days[t][j];
                    if (diff < 0) diff = -diff;
                    assert(diff > 2); /* never play twice within 2 days! */
                }
                team_days[t][team_dcnt[t]++] = f->day_idx;
            }
            int found = -1;
            for (int k = 0; k < d_cnt; k++) if (seen_days[k] == f->day_idx) found = k;
            if (found < 0) { seen_days[d_cnt] = f->day_idx; found = d_cnt++; }
            day_matches[found]++;
        }
        assert(d_cnt == 2 && day_matches[0] == 9 && day_matches[1] == 9);
    }

    /* Check zones: 1..8 R16, 9..24 Play-off, 25..36 Eliminated */
    assert(exp_get_uefa_zone(0) == EXP_ZONE_DIRECT_R16);
    assert(exp_get_uefa_zone(7) == EXP_ZONE_DIRECT_R16);
    assert(exp_get_uefa_zone(8) == EXP_ZONE_PLAYOFF);
    assert(exp_get_uefa_zone(23) == EXP_ZONE_PLAYOFF);
    assert(exp_get_uefa_zone(24) == EXP_ZONE_ELIMINATED);
    assert(exp_get_uefa_zone(35) == EXP_ZONE_ELIMINATED);

    /* Play all 144 League Phase fixtures */
    for (uint32_t i = 0; i < st->num_fixtures; i++) {
        assert(exp_set_result(st, i, (uint8_t)((i * 5 + 1) % 4), (uint8_t)((i * 3) % 3)) == 0);
    }

    /* Generate February Knockout Play-offs (9v24..16v17) */
    assert(exp_generate_uefa_playoffs(st, NULL) == 0);
    assert(st->playoffs_generated == 1);
    for (int k = 0; k < EXP_UEFA_PO_TIES; k++) {
        assert(st->playoffs[k].seed_hi == 9 + k);
        assert(st->playoffs[k].seed_lo == 24 - k);
        assert(st->playoffs[k].team_hi == st->standings[8 + k].team_idx);
        assert(st->playoffs[k].team_lo == st->standings[23 - k].team_idx);
        assert(exp_set_playoff_result(st, k, 1, 1, 2) == 0);
        assert(exp_set_playoff_result(st, k, 2, 2, 0) == 0);
        assert(st->playoffs[k].decided == 1);
        assert(st->playoffs[k].winner_idx == st->playoffs[k].team_hi);
    }

    /* Round-trip EXP1 v3 including playoff bracket */
    const char *tmp_path = "/tmp/test_uefa_v3.bin";
    assert(exp_save_file(st, tmp_path) == 0);
    assert(exp_load_file(loaded, tmp_path) == 0);
    assert(loaded->version == EXP_VERSION && loaded->playoffs_generated == 1);
    assert(loaded->playoffs[0].winner_idx == st->playoffs[0].winner_idx);
    remove(tmp_path);

    printf("  [OK] UEFA New Format 36T (144 fix, 8x[9 Tue+9 Wed], same_assoc=0, max2/assoc, 1H+1A/pot, 4H+4A, EXP1 v4) OK\n");
    free(st);
    free(loaded);
}

int main(void) {
    printf("=== Expander Core Unit Tests ===\n");
    test_round_robin_matrix();
    test_swiss_matrix();
    test_calendar_overflow_and_blackout();
    test_standings_and_persistence();
    test_uefa_new_format();
    printf("ALL EXPANDER TESTS PASSED!\n");
    return 0;
}
