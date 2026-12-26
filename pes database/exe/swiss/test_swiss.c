/*
 * test_swiss.c — Exhaustive unit & fuzz test suite for swiss_core.c
 */

#include "swiss_core.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void make_teams(SwissTeam teams[SWISS_NUM_TEAMS], int with_nations) {
    for (int i = 0; i < SWISS_NUM_TEAMS; ++i) {
        memset(&teams[i], 0, sizeof(SwissTeam));
        teams[i].packed_id = (uint32_t)(0x00100000u + (i << 14) + i);
        teams[i].table_idx = (uint16_t)i;
        teams[i].rank_pos = (uint16_t)(i + 1);
        /* Distribute 12 nations (3 clubs each) across pots to exercise clash avoidance */
        teams[i].nation_id = with_nations ? (uint16_t)((i % 12) + 1) : 0;
        teams[i].is_expansion = (i >= 32) ? 1 : 0;
        snprintf(teams[i].name, sizeof(teams[i].name), "Club%02d", i + 1);
    }
}

static uint32_t sim_rng = 0x12345678u;
static uint32_t next_u32(void) {
    sim_rng ^= sim_rng << 13;
    sim_rng ^= sim_rng >> 17;
    sim_rng ^= sim_rng << 5;
    return sim_rng;
}

int main(void) {
    SwissTeam teams[SWISS_NUM_TEAMS];
    SwissState st;
    SwissDrawReport rep;
    SwissDrawOptions opt;

    /* Test 1: 100 random seasons WITHOUT nation constraint */
    make_teams(teams, 0);
    opt.enforce_nation_rule = 0;
    opt.max_attempts = 100;
    for (uint32_t s = 1; s <= 100; ++s) {
        assert(swiss_init_state(&st, 2026 + (s % 10), s * 17u, teams));
        assert(swiss_generate_draw(&st, &opt, &rep));
        assert(rep.ok == 1);
        assert(rep.total_matches == 144);
        assert(rep.bad_pot_balance == 0);
        assert(rep.bad_home_away == 0);
        assert(rep.duplicate_opponents == 0);
        assert(rep.bad_md_coverage == 0);
    }
    printf("[PASS] 100 random Swiss draws (pot/home-away/unique/8-round invariants)\n");

    /* Test 2: 20 seasons WITH nation constraint (12 nations x 3 clubs) */
    make_teams(teams, 1);
    opt.enforce_nation_rule = 1;
    opt.max_attempts = 200;
    int zero_clash = 0;
    int total_clashes = 0;
    for (uint32_t s = 1; s <= 20; ++s) {
        assert(swiss_init_state(&st, 2026, 1000u + s * 31u, teams));
        assert(swiss_generate_draw(&st, &opt, &rep));
        assert(rep.ok == 1);
        if (rep.same_nation_clashes == 0) zero_clash++;
        total_clashes += rep.same_nation_clashes;
    }
    printf("[PASS] 20 nation-constrained draws: zero-clash=%d/20, avg_clashes=%.2f\n",
           zero_clash, total_clashes / 20.0);

    /* Test 3: Full League Phase -> Standings -> Play-offs -> R16 end-to-end */
    make_teams(teams, 1);
    assert(swiss_init_state(&st, 2026, 0x20262027u, teams));
    assert(swiss_generate_draw(&st, &opt, &rep) && rep.ok);

    /* Simulate realistic scores (stronger seed scores slightly more) */
    for (int i = 0; i < SWISS_LP_MATCHES; ++i) {
        SwissMatch *m = &st.lp_matches[i];
        int strength_h = 36 - m->home_slot;
        int strength_a = 36 - m->away_slot;
        int gh = (int)(next_u32() % 4) + (strength_h > strength_a ? 1 : 0);
        int ga = (int)(next_u32() % 3) + (strength_a > strength_h ? 1 : 0);
        m->home_goals = (uint8_t)gh;
        m->away_goals = (uint8_t)ga;
        m->played = 1;
    }
    assert(swiss_lp_complete(&st));

    SwissStanding table[SWISS_NUM_TEAMS];
    swiss_compute_standings(&st, table);
    int total_pts = 0, total_played = 0;
    for (int i = 0; i < SWISS_NUM_TEAMS; ++i) {
        assert(table[i].played == 8);
        total_played += table[i].played;
        total_pts += table[i].points;
        if (i > 0) {
            assert(table[i - 1].points >= table[i].points);
        }
        if (i < 8) assert(table[i].qual_status == SWISS_STATUS_R16_DIRECT);
        else if (i < 16) assert(table[i].qual_status == SWISS_STATUS_PO_SEEDED);
        else if (i < 24) assert(table[i].qual_status == SWISS_STATUS_PO_UNSEED);
        else assert(table[i].qual_status == SWISS_STATUS_ELIMINATED);
    }
    assert(total_played == 288);
    assert(total_pts >= 288 && total_pts <= 432);
    printf("[PASS] League Phase standings (288 team-apps, %d total pts)\n", total_pts);

    /* Generate & simulate Play-offs */
    assert(swiss_generate_playoffs(&st, 0x777u));
    assert(st.phase == SWISS_PHASE_PLAYOFFS_ACTIVE);
    for (int i = 0; i < SWISS_PO_TIES; ++i) {
        assert(st.po_ties[i].seeded_rank >= 9 && st.po_ties[i].seeded_rank <= 16);
        assert(st.po_ties[i].unseeded_rank >= 17 && st.po_ties[i].unseeded_rank <= 24);
        /* Verify Leg 1 hosted by unseeded, Leg 2 hosted by seeded */
        assert(st.po_matches[st.po_ties[i].leg1_idx].home_slot == st.po_ties[i].unseeded_slot);
        assert(st.po_matches[st.po_ties[i].leg2_idx].home_slot == st.po_ties[i].seeded_slot);
        st.po_matches[st.po_ties[i].leg1_idx].home_goals = (uint8_t)(next_u32() % 3);
        st.po_matches[st.po_ties[i].leg1_idx].away_goals = (uint8_t)(next_u32() % 3);
        st.po_matches[st.po_ties[i].leg1_idx].played = 1;
        st.po_matches[st.po_ties[i].leg2_idx].home_goals = (uint8_t)(next_u32() % 3);
        st.po_matches[st.po_ties[i].leg2_idx].away_goals = (uint8_t)(next_u32() % 3);
        st.po_matches[st.po_ties[i].leg2_idx].played = 1;
    }
    assert(swiss_build_r16_teams(&st));
    assert(st.phase == SWISS_PHASE_R16_READY);

    /* Verify all 16 R16 teams are unique */
    for (int i = 0; i < SWISS_R16_TEAMS; ++i) {
        for (int j = i + 1; j < SWISS_R16_TEAMS; ++j) {
            assert(st.r16_slots[i] != st.r16_slots[j]);
        }
    }
    printf("[PASS] Play-offs (8 two-legged ties) -> 16 unique R16 qualifiers\n");

    /* Test 4: Save / Load / CRC32 tamper detection */
    const char *bin_path = "/tmp/test_swiss_state.bin";
    assert(swiss_state_save(&st, bin_path));
    SwissState loaded;
    assert(swiss_state_load(&loaded, bin_path));
    assert(loaded.season_year == st.season_year);
    assert(memcmp(loaded.r16_slots, st.r16_slots, sizeof(st.r16_slots)) == 0);
    assert(memcmp(loaded.lp_matches, st.lp_matches, sizeof(st.lp_matches)) == 0);

    /* Corrupt 1 byte and verify load fails */
    FILE *fp = fopen(bin_path, "r+b");
    assert(fp);
    fseek(fp, 24, SEEK_SET);
    int b = fgetc(fp);
    fseek(fp, 24, SEEK_SET);
    fputc(b ^ 0xff, fp);
    fclose(fp);
    assert(!swiss_state_load(&loaded, bin_path));
    printf("[PASS] Binary state save/load + CRC32 tamper rejection\n");

    /* Test 5: TXT & CSV export */
    assert(swiss_export_txt(&st, "/tmp/test_swiss_table.txt"));
    assert(swiss_export_csv(&st, "/tmp/test_swiss_table.csv"));
    printf("[PASS] TXT & CSV exports written\n");

    printf("\nALL SWISS CORE TESTS PASSED!\n");
    return 0;
}
