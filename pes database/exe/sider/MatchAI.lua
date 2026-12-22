-- MatchAI.lua v3: Next-Gen Competitive Pro AI + Off-the-Ball & Tactical Shape
-- across all PES 2017 AI layers (SubConcept* pressing/transitions, ThinkUnit*
-- on-ball decisions, ActionSelector* off-ball runners, ActionTeamActionSpaceRun
-- / ActionBasePosition off-the-ball & tactical shape, ZoneDefenceManager,
-- KeepAITacticsUnit* live tactics, and TeamMemberChange substitution timing &
-- thresholds) in one safe, self-contained Sider Lua module.
--
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- Design guarantees:
--   * Strictly OPEN PLAY: SubConceptRetreatBlockCreate / RetreatCrossBlockCreate
--     ("Compact Block When Protecting a Lead" / parking the bus) are NEVER touched.
--   * Strictly NO 5-substitutions rule: competition max_subs reads from
--     *([0x025a9e68]+0x138)+0x18 are never modified.
--   * Strictly NO cheat buffs: decisions, timing, reaction windows, and
--     positioning only - never player attributes/stamina/shot power.
--   * Zero code-cave bytes: all 67 patches rewrite verified, v4==v5-identical
--     inline instruction bytes (or ref==1 unique constants).
--   * Zero shared .srdata writes: fmul swaps point to verified read-only
--     doubles already present in PES2017.exe .xtls (0.5..12.0).
--   * Zero overlap with all 16 other Sider modules in sider/.
--   * Full pre-flight byte check + atomic rollback on any partial write failure.
--   * Symmetry note: Action* / ActionSelector* / SubConcept* / ThinkUnit* patches
--     run in shared AI routines and therefore enhance BOTH teams' AI-controlled
--     off-the-ball players (your 10 AI teammates AND the CPU's). Without a code
--     cave (only 9 B RX free in .link), inline patches cannot inject a new
--     user-team-only branch.
--
-- What MatchAI v3 upgrades:
--
--   1. Layer 1 - Playbook: Pressing, Counters & Combinations (ENABLE_PLAYBOOK)
--      * SubConceptForeCheckPress: extends high-press lock duration (vanilla 5s)
--        and cuts press re-engagement delay in half (vanilla 2s -> 1s).
--      * SubConceptFastCounter: cuts activation delay (vanilla 3s -> 2s/1.5s),
--        extends active counter window (vanilla 3s -> 5s/6s) & max (8s -> 10s/12s).
--      * SubConceptSideCounter: extends flank counter window (vanilla 3s -> 5s/6s).
--      * SubConceptCounterAfterGkCatch: faster transition reset (vanilla 10s -> 5s/3s).
--      * SubConceptChangeTriangle: faster midfield triangle resets (8s/4s -> 4s/2s or 2s/1s).
--      * SubConceptPossessionMfJoinDefenceLine: pivot drops earlier (3s/2s -> 2s/1s or 1s/1s).
--      * SubConceptPassCut: tightens ref==1 lane-interception cancel threshold
--        (0x01f16010: vanilla 729 = 27m^2 -> 529/400 = 23m^2/20m^2).
--      * SubConceptLongPassLayOffAndToSide: extends ref==1 layoff/switch range
--        (0x01f142f8: vanilla 1089 = 33m^2 -> 1369/1600 = 37m^2/40m^2).
--
--   2. Layer 2 - On-Ball Decisions (ENABLE_THINK_UNITS)
--      * ThinkUnitShoot: cuts shooting hesitation cooldown (vanilla 5s -> 3s/2s).
--      * ThinkUnitClear: gives defenders extra composure before panic clearances
--        (vanilla 48 ticks = 1.0s -> 60/72 ticks = 1.25s/1.5s @ 48 Hz).
--
--   3. Layer 3 - Off-Ball Runners & Zone Defence (ENABLE_RUNNERS)
--      * ActionSelectorLineBreak (x4): cuts line-break cooldowns in half so
--        attackers dart behind the back line the instant gaps open (1s->0.5s, 0.5s->0.25s).
--      * ActionSelectorCounterSpaceRun / SideSpaceRun / SecondLineSpaceRun:
--        cuts space-run trigger cooldowns (vanilla 1.0s -> 0.5s @ 48 Hz).
--      * ActionSelectorGoalGet (x2): faster 6-yard box crashes (0.5s->0.25s, 2s->1s).
--      * ActionSelectorOverlapCB (x2): faster CB overlap reset (2s->1s) and
--        longer overlap sustain window (6s -> 8s/9s).
--      * ActionSelectorPullAway (x2): faster striker pull-away reset (4s->2s)
--        and longer pull-away sustain window (4s -> 6s @ 48 Hz).
--      * ActionSelectorCenteringGet: faster cross-target box runs (1s->0.5s).
--      * ZoneDefenceManager: sharper defensive zone-shift reaction (2s -> 1s).
--
--   4. Layer 4 - Live CPU Tactical Variety (ENABLE_TACTICS)
--      * All 5 MatchAI v1 KeepAITacticsUnit* sites (ActiveMiddleShoot, CBDribble,
--        VsEnemyhighDFLine, AimOpenSpace).
--      * KeepAITacticsUnitKickOffPattern: extends creative kickoff routine window
--        (vanilla 5s -> 8s/9s).
--
--   5. Layer 5 - CPU Substitution Timing & Thresholds (ENABLE_SUBS)
--      * All 24 MatchAI v1 TeamMemberChange sites (SubCheck_A/B/C), including
--        Konami's missing-else bugfix at 0x02d47e1f (vanilla balanced/drawing
--        80'+ sub cap bug). Vanilla competition max_subs rule is preserved.
--
--   6. Layer 6 - Off-the-Ball & Tactical Shape Responsiveness (ENABLE_OFFBALL)
--      * ActionSelectorChanceSpaceRun: cuts pocket/half-space trigger delay in
--        half (48/3=16 -> 24/3=8 or 18/3=6 ticks @ 48 Hz).
--      * ActionSelectorSecondLineSpaceRun (x3): cuts CMF/AMF late-run minimum
--        wait (3.0s -> 1.5s/1.0s via RO .xtls double) and per-unit cooldown
--        base (48 -> 24/16 ticks per second-unit).
--      * ActionTeamActionSpaceRun: cuts team-tactic space-run reaction delay
--        (48/3=16 -> 24/3=8 or 15/3=5 ticks @ 48 Hz).
--      * ActionBasePosition: cuts tactical base-position recompute delay
--        (1.5s -> 0.75s/0.5s via RO .xtls double) so players snap back into
--        formation faster instead of bailing out early.
--
-- Note on tick rate: PES 2017 initializes get_tps() (0x04062429 -> [0x0255b740])
-- to 48 ticks/s. Sites that rewrite `call 0x4062429` use `mov eax, IMM32` (5 B)
-- calibrated to 48 ticks/s; all fmul/lea/add sites scale dynamically with get_tps().
--
-- Install: copy into the "modules" folder next to sider.exe and add
--     lua.module = "MatchAI.lua"
-- to sider.ini (in any order relative to the other modules).
--
-- Uses only: log, memory.read, memory.write, string, math, table, ipairs,
-- pairs, tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

-- Set to false to run all safety checks and log without writing memory.
local WRITE = true

-- Master switch: false leaves CPU AI completely vanilla.
local ENABLED = true

-- Independent per-layer toggles (all switchable even when ENABLED = true).
local ENABLE_PLAYBOOK    = true   -- SubConcept* pressing, counters, combos (NO RetreatBlock)
local ENABLE_THINK_UNITS = true   -- ThinkUnit* on-ball shooting & clearance decisions
local ENABLE_RUNNERS     = true   -- ActionSelector* off-ball runs & ZoneDefenceManager
local ENABLE_TACTICS     = true   -- KeepAITacticsUnit* live in-match tactics
local ENABLE_SUBS        = true   -- TeamMemberChange substitution timing & thresholds
local ENABLE_OFFBALL     = true   -- Off-the-ball runs & tactical base-position responsiveness

-- Preset selector: "realistic" (default), "pro_competitive", "vanilla", or "custom".
--   * "realistic":       sharp modern competitive football (natural timings, open play).
--   * "pro_competitive": relentless pro-player competitive AI (high press, instant
--                        counters, constant line breaks, minimal hesitation; open play).
--   * "vanilla":         matches original PES 2017 bytes exactly (safe no-op test).
--   * "custom":          uses CUSTOM below.
local PRESET = "realistic"

-- Used only when PRESET = "custom".
local CUSTOM = {
    -- Layer 1: Playbook (SubConcept*; NO RetreatBlockCreate / RetreatCrossBlockCreate)
    fcp_duration_1    = 7,     -- ForeCheckPress lock duration 1 (s, RO dbl: 5/6/7/8/10/12)
    fcp_duration_2    = 7,     -- ForeCheckPress lock duration 2 (s, RO dbl: 5/6/7/8/10/12)
    fcp_reengage      = 1,     -- ForeCheckPress re-engage mult (1=faster, 2=vanilla)
    fc_delay          = 2,     -- FastCounter activation delay (s, RO dbl: 1/1.5/2/2.5/3)
    fc_window         = 5,     -- FastCounter active window (s, RO dbl: 3/4/5/6/7/8)
    fc_max_ticks      = 10,    -- FastCounter max mult (8=vanilla, 10, 12)
    sc_flank_window   = 5,     -- SideCounter flank window (s, RO dbl: 3/4/5/6/7/8)
    cagk_cooldown     = 5,     -- CounterAfterGkCatch cooldown mult (10=vanilla, 5, 3)
    tri_cooldown_1    = 4,     -- ChangeTriangle cooldown 1 mult (8=vanilla, 4, 2)
    tri_cooldown_2    = 2,     -- ChangeTriangle cooldown 2 mult (4=vanilla, 2, 1)
    mf_drop_1         = 2,     -- PossessionMfJoinDefenceLine 1 mult (3=vanilla, 2, 1)
    mf_drop_2         = 1,     -- PossessionMfJoinDefenceLine 2 mult (2=vanilla, 1)
    passcut_min_sq    = 529,   -- PassCut ref==1 dist^2 (729=27m, 529=23m, 400=20m)
    lplayoff_max_sq   = 1369,  -- LongPassLayOff ref==1 dist^2 (1089=33m, 1369=37m, 1600=40m)

    -- Layer 2: On-Ball Decisions (ThinkUnit*)
    tu_shoot_cd       = 3,     -- ThinkUnitShoot hesitation mult (5=vanilla, 3, 2)
    tu_clear_ticks    = 60,    -- ThinkUnitClear composure ticks (48=1.0s vanilla, 60=1.25s, 72=1.5s)

    -- Layer 3: Off-Ball Runners & Zone Defence (ActionSelector* / ZoneDefenceManager)
    lb_cd_1           = 24,    -- LineBreak cooldown 1 ticks (48=vanilla, 24=0.5s)
    lb_cd_2           = 24,    -- LineBreak cooldown 2 ticks (48=vanilla, 24=0.5s)
    lb_cd_3           = 24,    -- LineBreak cooldown 3 base ticks (48>>1=24 vanilla, 24>>1=12)
    lb_cd_4           = 24,    -- LineBreak cooldown 4 ticks (48=vanilla, 24=0.5s)
    csr_cd            = 24,    -- CounterSpaceRun cooldown ticks (48=vanilla, 24=0.5s)
    ssr_cd            = 24,    -- SideSpaceRun cooldown ticks (48=vanilla, 24=0.5s)
    slsr_cd           = 24,    -- SecondLineSpaceRun cooldown ticks (48=vanilla, 24=0.5s)
    gg_cd_1           = 24,    -- GoalGet cooldown 1 base ticks (48>>1=24 vanilla, 24>>1=12)
    gg_cd_2           = 1,     -- GoalGet cooldown 2 mult (2=vanilla, 1)
    ovlcb_cd          = 1,     -- OverlapCB cooldown mult (2=vanilla, 1)
    ovlcb_win         = 8,     -- OverlapCB sustain window mult (6=vanilla, 8, 9)
    pa_cd             = 2,     -- PullAway cooldown mult (4=vanilla, 2, 1)
    pa_win            = 72,    -- PullAway sustain base ticks (48*4=4s vanilla, 72*4=6s)
    cg_cd             = 24,    -- CenteringGet cooldown ticks (48=vanilla, 24=0.5s)
    zdm_cd            = 1,     -- ZoneDefenceManager shift cooldown mult (2=vanilla, 1)

    -- Layer 4: Live CPU Tactical Variety (KeepAITacticsUnit*)
    ams_min_shots_reg = 3,     -- ActiveMiddleShoot regular-time margin (vanilla 5)
    ams_min_shots_et  = 2,     -- ActiveMiddleShoot extra-time margin   (vanilla 3)
    cb_drib_min       = 20,    -- CBDribble 2H minute                   (vanilla 30 = 75')
    high_line_samples = 6,     -- VsEnemyhighDFLine min samples         (vanilla 10)
    open_space_min    = 7,     -- AimOpenSpace 2H minute                (vanilla 15 = 60')
    ko_pattern_win    = 9,     -- KickOffPattern window mult (5=vanilla, 9)

    -- Layer 5: CPU Substitution Timing (TeamMemberChange; NO 5-sub rule)
    sa_agg_two3       = 7,     -- SubCheck_A urgency 3, 2/3 subs 2H min (vanilla 10 = 55')
    sa_agg_full       = 16,    -- SubCheck_A urgency 3, all subs 2H min (vanilla 20 = 65')
    sa_bal_one3       = 11,    -- SubCheck_A urgency 2, 1/3 subs 2H min (vanilla 15 = 60')
    sa_bal_two3       = 20,    -- SubCheck_A urgency 2, 2/3 subs 2H min (vanilla 25 = 70')
    sa_bal_full       = 30,    -- SubCheck_A urgency 2, all subs 2H min (vanilla 35 = 80')
    sa_bal_full_fix   = 1,     -- 1 = fix Konami missing-else bug at 0x02d47e1f (0 = vanilla)
    sa_con_two3       = 22,    -- SubCheck_A urgency 1, 2/3 subs 2H min (vanilla 25 = 70')

    -- CPU Stamina % Thresholds & Position Offsets (SubCheck_A)
    sa_stam_cap       = 60,    -- Max stamina % eligible for sub        (vanilla 50)
    sa_stam_df_u3     = 18,    -- CB/DF (pos 3,4) urgency 3 offset      (vanilla 15)
    sa_stam_mf_u1     = 10,    -- SB/DMF (pos 2,5) urgency 1 offset     (vanilla 5)
    sa_stam_mf_base   = 20,    -- SB/DMF (pos 2,5) base offset          (vanilla 15)
    sa_stam_mf_u3     = 32,    -- SB/DMF (pos 2,5) urgency 3 offset     (vanilla 25)
    sa_stam_fw_u1     = 22,    -- MF/WF/SS/CF (pos 6..9) urgency 1      (vanilla 15)
    sa_stam_fw_base   = 32,    -- MF/WF/SS/CF (pos 6..9) base offset    (vanilla 25)
    sa_stam_fw_u3     = 44,    -- MF/WF/SS/CF (pos 6..9) urgency 3      (vanilla 35)

    -- Tactical / Trailing Subs (SubCheck_B)
    sb_b1_ht_deficit  = 2,     -- Branch 1 HT goal deficit (opp - my)   (vanilla 2)
    sb_b1_early       = 11,    -- Branch 1 2H early minute              (vanilla 15 = 60')
    sb_b1_late        = 20,    -- Branch 1 2H late minute               (vanilla 25 = 70')
    sb_b2_ht_deficit  = 2,     -- Branch 2 HT goal deficit (opp - my)   (vanilla 2)
    sb_b2_early       = 11,    -- Branch 2 2H early minute              (vanilla 15 = 60')
    sb_b2_late        = 20,    -- Branch 2 2H late minute               (vanilla 25 = 70')

    -- Planned / General Sub Pacing (SubCheck_C)
    sc_second_min     = 11,    -- 2nd-sub unlock 2H minute              (vanilla 15 = 60')
    sc_third_min      = 22,    -- 3rd-sub unlock 2H minute              (vanilla 25 = 70')

    -- Layer 6: Off-the-Ball & Tactical Shape Responsiveness (both teams' AI teammates)
    csr_chance_cd     = 24,    -- ChanceSpaceRun base ticks (/3: 48->16t vanilla, 24->8t)
    slsr_wait_1       = 1.5,   -- SecondLineSpaceRun min wait 1 (s, RO dbl: 3/1.5/1)
    slsr_wait_2       = 1.5,   -- SecondLineSpaceRun min wait 2 (s, RO dbl: 3/1.5/1)
    slsr_unit_cd      = 24,    -- SecondLineSpaceRun unit cooldown base ticks (48 vanilla, 24)
    tasr_react_cd     = 24,    -- TeamActionSpaceRun base ticks (/3: 48->16t vanilla, 24->8t)
    abp_repos_delay   = 0.75,  -- ActionBasePosition recompute delay (s, RO dbl: 1.5/0.75/0.5)
}

-- ======================= end of settings =========================

local PRESETS = {
    vanilla = {
        fcp_duration_1    = 5,
        fcp_duration_2    = 5,
        fcp_reengage      = 2,
        fc_delay          = 3,
        fc_window         = 3,
        fc_max_ticks      = 8,
        sc_flank_window   = 3,
        cagk_cooldown     = 10,
        tri_cooldown_1    = 8,
        tri_cooldown_2    = 4,
        mf_drop_1         = 3,
        mf_drop_2         = 2,
        passcut_min_sq    = 729,
        lplayoff_max_sq   = 1089,

        tu_shoot_cd       = 5,
        tu_clear_ticks    = 48,

        lb_cd_1           = 48,
        lb_cd_2           = 48,
        lb_cd_3           = 48,
        lb_cd_4           = 48,
        csr_cd            = 48,
        ssr_cd            = 48,
        slsr_cd           = 48,
        gg_cd_1           = 48,
        gg_cd_2           = 2,
        ovlcb_cd          = 2,
        ovlcb_win         = 6,
        pa_cd             = 4,
        pa_win            = 48,
        cg_cd             = 48,
        zdm_cd            = 2,

        ams_min_shots_reg = 5,
        ams_min_shots_et  = 3,
        cb_drib_min       = 30,
        high_line_samples = 10,
        open_space_min    = 15,
        ko_pattern_win    = 5,

        sa_agg_two3       = 10,
        sa_agg_full       = 20,
        sa_bal_one3       = 15,
        sa_bal_two3       = 25,
        sa_bal_full       = 35,
        sa_bal_full_fix   = 0,
        sa_con_two3       = 25,

        sa_stam_cap       = 50,
        sa_stam_df_u3     = 15,
        sa_stam_mf_u1     = 5,
        sa_stam_mf_base   = 15,
        sa_stam_mf_u3     = 25,
        sa_stam_fw_u1     = 15,
        sa_stam_fw_base   = 25,
        sa_stam_fw_u3     = 35,

        sb_b1_ht_deficit  = 2,
        sb_b1_early       = 15,
        sb_b1_late        = 25,
        sb_b2_ht_deficit  = 2,
        sb_b2_early       = 15,
        sb_b2_late        = 25,

        sc_second_min     = 15,
        sc_third_min      = 25,

        csr_chance_cd     = 48,
        slsr_wait_1       = 3,
        slsr_wait_2       = 3,
        slsr_unit_cd      = 48,
        tasr_react_cd     = 48,
        abp_repos_delay   = 1.5,
    },
    realistic = {
        fcp_duration_1    = 7,
        fcp_duration_2    = 7,
        fcp_reengage      = 1,
        fc_delay          = 2,
        fc_window         = 5,
        fc_max_ticks      = 10,
        sc_flank_window   = 5,
        cagk_cooldown     = 5,
        tri_cooldown_1    = 4,
        tri_cooldown_2    = 2,
        mf_drop_1         = 2,
        mf_drop_2         = 1,
        passcut_min_sq    = 529,
        lplayoff_max_sq   = 1369,

        tu_shoot_cd       = 3,
        tu_clear_ticks    = 60,

        lb_cd_1           = 24,
        lb_cd_2           = 24,
        lb_cd_3           = 24,
        lb_cd_4           = 24,
        csr_cd            = 24,
        ssr_cd            = 24,
        slsr_cd           = 24,
        gg_cd_1           = 24,
        gg_cd_2           = 1,
        ovlcb_cd          = 1,
        ovlcb_win         = 8,
        pa_cd             = 2,
        pa_win            = 72,
        cg_cd             = 24,
        zdm_cd            = 1,

        ams_min_shots_reg = 3,
        ams_min_shots_et  = 2,
        cb_drib_min       = 20,
        high_line_samples = 6,
        open_space_min    = 7,
        ko_pattern_win    = 9,

        sa_agg_two3       = 7,
        sa_agg_full       = 16,
        sa_bal_one3       = 11,
        sa_bal_two3       = 20,
        sa_bal_full       = 30,
        sa_bal_full_fix   = 1,
        sa_con_two3       = 22,

        sa_stam_cap       = 60,
        sa_stam_df_u3     = 18,
        sa_stam_mf_u1     = 10,
        sa_stam_mf_base   = 20,
        sa_stam_mf_u3     = 32,
        sa_stam_fw_u1     = 22,
        sa_stam_fw_base   = 32,
        sa_stam_fw_u3     = 44,

        sb_b1_ht_deficit  = 2,
        sb_b1_early       = 11,
        sb_b1_late        = 20,
        sb_b2_ht_deficit  = 2,
        sb_b2_early       = 11,
        sb_b2_late        = 20,

        sc_second_min     = 11,
        sc_third_min      = 22,

        csr_chance_cd     = 24,
        slsr_wait_1       = 1.5,
        slsr_wait_2       = 1.5,
        slsr_unit_cd      = 24,
        tasr_react_cd     = 24,
        abp_repos_delay   = 0.75,
    },
    pro_competitive = {
        fcp_duration_1    = 8,
        fcp_duration_2    = 8,
        fcp_reengage      = 1,
        fc_delay          = 1.5,
        fc_window         = 6,
        fc_max_ticks      = 12,
        sc_flank_window   = 6,
        cagk_cooldown     = 3,
        tri_cooldown_1    = 2,
        tri_cooldown_2    = 1,
        mf_drop_1         = 1,
        mf_drop_2         = 1,
        passcut_min_sq    = 400,
        lplayoff_max_sq   = 1600,

        tu_shoot_cd       = 2,
        tu_clear_ticks    = 72,

        lb_cd_1           = 16,
        lb_cd_2           = 16,
        lb_cd_3           = 16,
        lb_cd_4           = 16,
        csr_cd            = 16,
        ssr_cd            = 16,
        slsr_cd           = 16,
        gg_cd_1           = 16,
        gg_cd_2           = 1,
        ovlcb_cd          = 1,
        ovlcb_win         = 9,
        pa_cd             = 1,
        pa_win            = 84,
        cg_cd             = 16,
        zdm_cd            = 1,

        ams_min_shots_reg = 2,
        ams_min_shots_et  = 1,
        cb_drib_min       = 12,
        high_line_samples = 4,
        open_space_min    = 0,
        ko_pattern_win    = 9,

        sa_agg_two3       = 5,
        sa_agg_full       = 12,
        sa_bal_one3       = 8,
        sa_bal_two3       = 16,
        sa_bal_full       = 26,
        sa_bal_full_fix   = 1,
        sa_con_two3       = 18,

        sa_stam_cap       = 68,
        sa_stam_df_u3     = 22,
        sa_stam_mf_u1     = 15,
        sa_stam_mf_base   = 26,
        sa_stam_mf_u3     = 38,
        sa_stam_fw_u1     = 28,
        sa_stam_fw_base   = 38,
        sa_stam_fw_u3     = 52,

        sb_b1_ht_deficit  = 1,
        sb_b1_early       = 8,
        sb_b1_late        = 16,
        sb_b2_ht_deficit  = 1,
        sb_b2_early       = 8,
        sb_b2_late        = 16,

        sc_second_min     = 8,
        sc_third_min      = 18,

        csr_chance_cd     = 18,
        slsr_wait_1       = 1,
        slsr_wait_2       = 1,
        slsr_unit_cd      = 16,
        tasr_react_cd     = 15,
        abp_repos_delay   = 0.5,
    },
}

-- Verified v4==v5 read-only .xtls double pointers encoded as `fmul qword ptr [addr]`.
local RO_FMUL = {
    [0.5]  = "dc0d70eaee01",
    [0.75] = "dc0d8890f001",
    [1]    = "dc0d8094ee01",
    [1.5]  = "dc0df890f001",
    [2]    = "dc0d98deef01",
    [2.5]  = "dc0d7897f001",
    [3]    = "dc0d68f6ef01",
    [4]    = "dc0d3862ef01",
    [5]    = "dc0dc8d3ef01",
    [6]    = "dc0d20a0f001",
    [7]    = "dc0d6090f001",
    [8]    = "dc0d28a0f001",
    [10]   = "dc0d60d0ef01",
    [12]   = "dc0df8aaf001",
}

-- Exact IEEE-754 little-endian lookup tables (LuaJIT/Lua 5.1 compatible; no string.pack).
local F64_PASSCUT = {
    [256] = "0000000000007040", -- 16m^2
    [324] = "0000000000407440", -- 18m^2
    [400] = "0000000000007940", -- 20m^2
    [484] = "0000000000407e40", -- 22m^2
    [529] = "0000000000888040", -- 23m^2
    [625] = "0000000000888340", -- 25m^2
    [729] = "0000000000c88640", -- 27m^2 (vanilla)
}

local F32_LPLAYOFF = {
    [1089] = "00208844", -- 33m^2 (vanilla)
    [1225] = "00209944", -- 35m^2
    [1369] = "0020ab44", -- 37m^2
    [1444] = "0080b444", -- 38m^2
    [1600] = "0000c844", -- 40m^2
    [1764] = "0080dc44", -- 42m^2
    [1936] = "0000f244", -- 44m^2
}

-- Verified inline multiplier encodings (exact byte length preserved).
local MAP_FADD_2_1      = { [2] = "d8c0",         [1] = "9090" }
local MAP_ADD_2_1       = { [2] = "01c0",         [1] = "9090" }
local MAP_EAX_3_2_1     = { [3] = "8d0440",       [2] = "01c090",       [1] = "909090" }
local MAP_EAX_4_2_1     = { [4] = "01c001c0",     [2] = "01c09090",     [1] = "90909090" }
local MAP_EAX_5_3_2     = { [5] = "8d0480",       [3] = "8d0440",       [2] = "01c090" }
local MAP_EAX_8_4_2     = { [8] = "01c001c001c0", [4] = "01c001c09090", [2] = "01c090909090" }
local MAP_EAX_8_10_12   = { [8] = "01c001c001c0", [10] = "8d048001c090",[12] = "8d0440c1e002" }
local MAP_ECX_10_5_3    = { [10] = "8d0c8001c9",  [5] = "8d0c809090",   [3] = "8d0c409090" }
local MAP_ECX_5_9       = { [5] = "8d0c80",       [9] = "8d0cc0" }
local MAP_ECX_6_8_9     = { [6] = "8d0c4001c9",   [8] = "89c1c1e103",   [9] = "8d0cc09090" }

-- Every orig_hex below is verified identical between PES2017.exe 1.04 and 1.05.
local SITES = {
    -- ===== Layer 1: Playbook (SubConcept*; NO RetreatBlockCreate / RetreatCrossBlockCreate) =====
    { name = "FCP_DURATION_1",   group = "playbook", key = "fcp_duration_1",
      addr = 0x02cbc196, orig_hex = "dc0dc8d3ef01",     kind = "table", map = RO_FMUL },
    { name = "FCP_DURATION_2",   group = "playbook", key = "fcp_duration_2",
      addr = 0x02cbc2e1, orig_hex = "dc0dc8d3ef01",     kind = "table", map = RO_FMUL },
    { name = "FCP_REENGAGE",     group = "playbook", key = "fcp_reengage",
      addr = 0x02cbc371, orig_hex = "d8c0",             kind = "table", map = MAP_FADD_2_1 },
    { name = "FC_DELAY",         group = "playbook", key = "fc_delay",
      addr = 0x02cd817e, orig_hex = "dc0d68f6ef01",     kind = "table", map = RO_FMUL },
    { name = "FC_WINDOW",        group = "playbook", key = "fc_window",
      addr = 0x02cd8219, orig_hex = "dc0d68f6ef01",     kind = "table", map = RO_FMUL },
    { name = "FC_MAX_TICKS",     group = "playbook", key = "fc_max_ticks",
      addr = 0x02cd8641, orig_hex = "01c001c001c0",     kind = "table", map = MAP_EAX_8_10_12 },
    { name = "SC_FLANK_WINDOW",  group = "playbook", key = "sc_flank_window",
      addr = 0x02cd4b18, orig_hex = "dc0d68f6ef01",     kind = "table", map = RO_FMUL },
    { name = "CAGK_COOLDOWN",    group = "playbook", key = "cagk_cooldown",
      addr = 0x02cd3d6a, orig_hex = "8d0c8001c9",       kind = "table", map = MAP_ECX_10_5_3 },
    { name = "TRI_COOLDOWN_1",   group = "playbook", key = "tri_cooldown_1",
      addr = 0x02cd1f0c, orig_hex = "01c001c001c0",     kind = "table", map = MAP_EAX_8_4_2 },
    { name = "TRI_COOLDOWN_2",   group = "playbook", key = "tri_cooldown_2",
      addr = 0x02cd1fb2, orig_hex = "01c001c0",         kind = "table", map = MAP_EAX_4_2_1 },
    { name = "MF_DROP_1",        group = "playbook", key = "mf_drop_1",
      addr = 0x02cd0d30, orig_hex = "8d0440",           kind = "table", map = MAP_EAX_3_2_1 },
    { name = "MF_DROP_2",        group = "playbook", key = "mf_drop_2",
      addr = 0x02cd12a9, orig_hex = "01c0",             kind = "table", map = MAP_ADD_2_1 },
    -- ref==1 unique constants in .xtls (never shared with any other function).
    { name = "PASSCUT_MIN_SQ",   group = "playbook", key = "passcut_min_sq",
      addr = 0x01f16010, orig_hex = "0000000000c88640", kind = "table", map = F64_PASSCUT },
    { name = "LPLAYOFF_MAX_SQ",  group = "playbook", key = "lplayoff_max_sq",
      addr = 0x01f142f8, orig_hex = "00208844",         kind = "table", map = F32_LPLAYOFF },

    -- ===== Layer 2: On-Ball Decisions (match::ai::bp::ThinkUnit*) =====
    { name = "TU_SHOOT_CD",      group = "think", key = "tu_shoot_cd",
      addr = 0x0428e768, orig_hex = "8d0480",           kind = "table", map = MAP_EAX_5_3_2 },
    { name = "TU_CLEAR_PATIENCE",group = "think", key = "tu_clear_ticks",
      addr = 0x0429fe47, orig_hex = "e8dd25dcff",       kind = "tps_mov", vanilla = 48 },

    -- ===== Layer 3: Off-Ball Runners & Zone Defence (ActionSelector* / ZoneDefenceManager) =====
    { name = "LB_CD_1",          group = "runners", key = "lb_cd_1",
      addr = 0x02d70aca, orig_hex = "e85a192f01",       kind = "tps_mov", vanilla = 48 },
    { name = "LB_CD_2",          group = "runners", key = "lb_cd_2",
      addr = 0x02d70e5b, orig_hex = "e8c9152f01",       kind = "tps_mov", vanilla = 48 },
    { name = "LB_CD_3",          group = "runners", key = "lb_cd_3",
      addr = 0x02d7150f, orig_hex = "e8150f2f01",       kind = "tps_mov", vanilla = 48 },
    { name = "LB_CD_4",          group = "runners", key = "lb_cd_4",
      addr = 0x02d71817, orig_hex = "e80d0c2f01",       kind = "tps_mov", vanilla = 48 },
    { name = "CSR_CD",           group = "runners", key = "csr_cd",
      addr = 0x02d6b8eb, orig_hex = "e8396b2f01",       kind = "tps_mov", vanilla = 48 },
    { name = "SSR_CD",           group = "runners", key = "ssr_cd",
      addr = 0x02d6ba90, orig_hex = "e894692f01",       kind = "tps_mov", vanilla = 48 },
    { name = "SLSR_CD",          group = "runners", key = "slsr_cd",
      addr = 0x02d7010c, orig_hex = "e818232f01",       kind = "tps_mov", vanilla = 48 },
    { name = "GG_CD_1",          group = "runners", key = "gg_cd_1",
      addr = 0x02d65f6f, orig_hex = "e8b5c42f01",       kind = "tps_mov", vanilla = 48 },
    { name = "GG_CD_2",          group = "runners", key = "gg_cd_2",
      addr = 0x02d65fc5, orig_hex = "01c0",             kind = "table", map = MAP_ADD_2_1 },
    { name = "OVLCB_CD",         group = "runners", key = "ovlcb_cd",
      addr = 0x02d64f39, orig_hex = "01c0",             kind = "table", map = MAP_ADD_2_1 },
    { name = "OVLCB_WIN",        group = "runners", key = "ovlcb_win",
      addr = 0x02d64f4d, orig_hex = "8d0c4001c9",       kind = "table", map = MAP_ECX_6_8_9 },
    { name = "PA_CD",            group = "runners", key = "pa_cd",
      addr = 0x02d72ea0, orig_hex = "01c001c0",         kind = "table", map = MAP_EAX_4_2_1 },
    { name = "PA_WIN",           group = "runners", key = "pa_win",
      addr = 0x02d73679, orig_hex = "e8abed2e01",       kind = "tps_mov", vanilla = 48 },
    { name = "CG_CD",            group = "runners", key = "cg_cd",
      addr = 0x02d767e1, orig_hex = "e843bc2e01",       kind = "tps_mov", vanilla = 48 },
    { name = "ZDM_CD",           group = "runners", key = "zdm_cd",
      addr = 0x02d7acca, orig_hex = "01c0",             kind = "table", map = MAP_ADD_2_1 },

    -- ===== Layer 4: Live CPU Tactical Variety (match::ai::KeepAITacticsUnit*) =====
    { name = "AMS_MIN_SHOTS_REG", group = "tactics", key = "ams_min_shots_reg",
      addr = 0x02d4220f, orig_hex = "c785fcffffff05000000", prefix_hex = "c785fcffffff", kind = "u32" },
    { name = "AMS_MIN_SHOTS_ET",  group = "tactics", key = "ams_min_shots_et",
      addr = 0x02d4221b, orig_hex = "c785fcffffff03000000", prefix_hex = "c785fcffffff", kind = "u32" },
    { name = "CB_DRIB_MIN",       group = "tactics", key = "cb_drib_min",
      addr = 0x02d42361, orig_hex = "83f81e",               prefix_hex = "83f8",         kind = "u8" },
    { name = "HIGH_LINE_SAMPLES", group = "tactics", key = "high_line_samples",
      addr = 0x02d41b70, orig_hex = "83fe0a",               prefix_hex = "83fe",         kind = "u8" },
    { name = "OPEN_SPACE_MIN",    group = "tactics", key = "open_space_min",
      addr = 0x02d44722, orig_hex = "83f80f",               prefix_hex = "83f8",         kind = "u8" },
    { name = "KO_PATTERN_WIN",    group = "tactics", key = "ko_pattern_win",
      addr = 0x02d4571d, orig_hex = "8d0c80",               kind = "table", map = MAP_ECX_5_9 },

    -- ===== Layer 5: Advanced CPU Substitution Timing & Thresholds (TeamMemberChange) =====
    { name = "SA_AGG_FULL",       group = "subs", key = "sa_agg_full",
      addr = 0x02d47e06, orig_hex = "83f914",               prefix_hex = "83f9",         kind = "u8" },
    { name = "SA_AGG_TWO3",       group = "subs", key = "sa_agg_two3",
      addr = 0x02d47e0b, orig_hex = "83f90a",               prefix_hex = "83f9",         kind = "u8" },
    { name = "SA_BAL_FULL",       group = "subs", key = "sa_bal_full",
      addr = 0x02d47e1c, orig_hex = "83f923",               prefix_hex = "83f9",         kind = "u8" },
    -- Fixes Konami's shipped missing-else bug: vanilla sets esi=max_subs and
    -- falls straight into cmp ecx, bal_two3 (overwriting esi=2/3*max_subs).
    -- Patched: jae 0x02d47e7c; jmp 0x02d47e2b; nop*8 (0 cave bytes, v4==v5).
    { name = "SA_BAL_FULL_FIX",   group = "subs", key = "sa_bal_full_fix",
      addr = 0x02d47e1f, orig_hex = "720a8b959cffffff0fb67218",
      patch_hex = "735beb089090909090909090",               kind = "toggle_hex" },
    { name = "SA_BAL_TWO3",       group = "subs", key = "sa_bal_two3",
      addr = 0x02d47e2b, orig_hex = "83f919",               prefix_hex = "83f9",         kind = "u8" },
    { name = "SA_BAL_ONE3",       group = "subs", key = "sa_bal_one3",
      addr = 0x02d47e3c, orig_hex = "83f90f",               prefix_hex = "83f9",         kind = "u8" },
    { name = "SA_CON_TWO3",       group = "subs", key = "sa_con_two3",
      addr = 0x02d47e5b, orig_hex = "83f919",               prefix_hex = "83f9",         kind = "u8" },

    { name = "SA_STAM_DF_U3",     group = "subs", key = "sa_stam_df_u3",
      addr = 0x02d4817c, orig_hex = "be0f000000",           prefix_hex = "be",           kind = "u32" },
    { name = "SA_STAM_MF_BASE",   group = "subs", key = "sa_stam_mf_base",
      addr = 0x02d48196, orig_hex = "be0f000000",           prefix_hex = "be",           kind = "u32" },
    { name = "SA_STAM_MF_U1",     group = "subs", key = "sa_stam_mf_u1",
      addr = 0x02d481a6, orig_hex = "be05000000",           prefix_hex = "be",           kind = "u32" },
    { name = "SA_STAM_MF_U3",     group = "subs", key = "sa_stam_mf_u3",
      addr = 0x02d481c5, orig_hex = "be19000000",           prefix_hex = "be",           kind = "u32" },
    { name = "SA_STAM_FW_BASE",   group = "subs", key = "sa_stam_fw_base",
      addr = 0x02d481dc, orig_hex = "be19000000",           prefix_hex = "be",           kind = "u32" },
    { name = "SA_STAM_FW_U1",     group = "subs", key = "sa_stam_fw_u1",
      addr = 0x02d481ec, orig_hex = "be0f000000",           prefix_hex = "be",           kind = "u32" },
    { name = "SA_STAM_FW_U3",     group = "subs", key = "sa_stam_fw_u3",
      addr = 0x02d48208, orig_hex = "be23000000",           prefix_hex = "be",           kind = "u32" },

    -- Paired stamina clamp: cmp esi, imm8 and mov esi, imm32 must stay equal.
    { name = "SA_STAM_CAP_CMP",   group = "subs", key = "sa_stam_cap",
      addr = 0x02d48305, orig_hex = "83fe32",               prefix_hex = "83fe",         kind = "u8" },
    { name = "SA_STAM_CAP_MOV",   group = "subs", key = "sa_stam_cap",
      addr = 0x02d4830a, orig_hex = "be32000000",           prefix_hex = "be",           kind = "u32" },

    { name = "SB_B1_HT_DEFICIT",  group = "subs", key = "sb_b1_ht_deficit",
      addr = 0x02d48638, orig_hex = "83fa02",               prefix_hex = "83fa",         kind = "u8" },
    { name = "SB_B1_EARLY",       group = "subs", key = "sb_b1_early",
      addr = 0x02d4867c, orig_hex = "3c0f",                 prefix_hex = "3c",           kind = "u8" },
    { name = "SB_B1_LATE",        group = "subs", key = "sb_b1_late",
      addr = 0x02d486c6, orig_hex = "80bd2bffffff19",       prefix_hex = "80bd2bffffff", kind = "u8" },
    { name = "SB_B2_HT_DEFICIT",  group = "subs", key = "sb_b2_ht_deficit",
      addr = 0x02d48726, orig_hex = "83fa02",               prefix_hex = "83fa",         kind = "u8" },
    { name = "SB_B2_EARLY",       group = "subs", key = "sb_b2_early",
      addr = 0x02d48790, orig_hex = "3c0f",                 prefix_hex = "3c",           kind = "u8" },
    { name = "SB_B2_LATE",        group = "subs", key = "sb_b2_late",
      addr = 0x02d487da, orig_hex = "80bd2fffffff19",       prefix_hex = "80bd2fffffff", kind = "u8" },

    { name = "SC_THIRD_MIN",      group = "subs", key = "sc_third_min",
      addr = 0x02d48b2e, orig_hex = "83f919",               prefix_hex = "83f9",         kind = "u8" },
    { name = "SC_SECOND_MIN",     group = "subs", key = "sc_second_min",
      addr = 0x02d48b46, orig_hex = "83f90f",               prefix_hex = "83f9",         kind = "u8" },

    -- ===== Layer 6: Off-the-Ball & Tactical Shape Responsiveness (both teams' AI teammates) =====
    { name = "CSR_CHANCE_CD",     group = "offball", key = "csr_chance_cd",
      addr = 0x02d6a8fb, orig_hex = "e8297b2f01",           kind = "tps_mov", vanilla = 48 },
    { name = "SLSR_WAIT_1",       group = "offball", key = "slsr_wait_1",
      addr = 0x02d6ecf4, orig_hex = "dc0d68f6ef01",         kind = "table", map = RO_FMUL },
    { name = "SLSR_WAIT_2",       group = "offball", key = "slsr_wait_2",
      addr = 0x02d6ed59, orig_hex = "dc0d68f6ef01",         kind = "table", map = RO_FMUL },
    { name = "SLSR_UNIT_CD",      group = "offball", key = "slsr_unit_cd",
      addr = 0x02d6f1ef, orig_hex = "e835322f01",           kind = "tps_mov", vanilla = 48 },
    { name = "TASR_REACT_CD",     group = "offball", key = "tasr_react_cd",
      addr = 0x0302347a, orig_hex = "e8aaef0301",           kind = "tps_mov", vanilla = 48 },
    { name = "ABP_REPOS_DELAY",   group = "offball", key = "abp_repos_delay",
      addr = 0x0300d7c8, orig_hex = "dc0df890f001",         kind = "table", map = RO_FMUL },
}

local RANGES = {
    tu_clear_ticks    = { 12, 144 },

    lb_cd_1           = { 6, 96 },
    lb_cd_2           = { 6, 96 },
    lb_cd_3           = { 6, 96 },
    lb_cd_4           = { 6, 96 },
    csr_cd            = { 6, 96 },
    ssr_cd            = { 6, 96 },
    slsr_cd           = { 6, 96 },
    gg_cd_1           = { 6, 96 },
    pa_win            = { 24, 144 },
    cg_cd             = { 6, 96 },

    ams_min_shots_reg = { 1, 20 },
    ams_min_shots_et  = { 1, 20 },
    cb_drib_min       = { 0, 45 },
    high_line_samples = { 1, 50 },
    open_space_min    = { 0, 45 },

    sa_agg_two3       = { 0, 45 },
    sa_agg_full       = { 0, 45 },
    sa_bal_one3       = { 0, 45 },
    sa_bal_two3       = { 0, 45 },
    sa_bal_full       = { 0, 45 },
    sa_bal_full_fix   = { 0, 1 },
    sa_con_two3       = { 0, 45 },

    sa_stam_cap       = { 10, 100 },
    sa_stam_df_u3     = { 0, 100 },
    sa_stam_mf_u1     = { 0, 100 },
    sa_stam_mf_base   = { 0, 100 },
    sa_stam_mf_u3     = { 0, 100 },
    sa_stam_fw_u1     = { 0, 100 },
    sa_stam_fw_base   = { 0, 100 },
    sa_stam_fw_u3     = { 0, 100 },

    sb_b1_ht_deficit  = { 1, 10 },
    sb_b1_early       = { 0, 45 },
    sb_b1_late        = { 0, 45 },
    sb_b2_ht_deficit  = { 1, 10 },
    sb_b2_early       = { 0, 45 },
    sb_b2_late        = { 0, 45 },

    sc_second_min     = { 0, 45 },
    sc_third_min      = { 0, 45 },

    csr_chance_cd     = { 6, 96 },
    slsr_unit_cd      = { 6, 96 },
    tasr_react_cd     = { 6, 96 },
}

local function hex(data)
    local out = {}
    for i = 1, #data do
        out[i] = string.format("%02x", string.byte(data, i))
    end
    return table.concat(out)
end

local function unhex(text)
    local out = {}
    for i = 1, #text, 2 do
        out[#out + 1] = string.char(tonumber(string.sub(text, i, i + 1), 16))
    end
    return table.concat(out)
end

local function u32_bytes(v)
    local out = {}
    for i = 1, 4 do
        out[i] = string.char(v % 256)
        v = math.floor(v / 256)
    end
    return table.concat(out)
end

local function is_int(v)
    return type(v) == "number" and v == v and v >= -2147483648 and v <= 2147483647 and math.floor(v) == v
end

local function resolve_config()
    if type(WRITE) ~= "boolean" then return nil, "WRITE must be true or false" end
    if type(ENABLED) ~= "boolean" then return nil, "ENABLED must be true or false" end
    if type(ENABLE_PLAYBOOK) ~= "boolean" then return nil, "ENABLE_PLAYBOOK must be true or false" end
    if type(ENABLE_THINK_UNITS) ~= "boolean" then return nil, "ENABLE_THINK_UNITS must be true or false" end
    if type(ENABLE_RUNNERS) ~= "boolean" then return nil, "ENABLE_RUNNERS must be true or false" end
    if type(ENABLE_TACTICS) ~= "boolean" then return nil, "ENABLE_TACTICS must be true or false" end
    if type(ENABLE_SUBS) ~= "boolean" then return nil, "ENABLE_SUBS must be true or false" end
    if type(ENABLE_OFFBALL) ~= "boolean" then return nil, "ENABLE_OFFBALL must be true or false" end
    if type(PRESET) ~= "string" then return nil, "PRESET must be a string" end

    local cfg
    if PRESET == "custom" then
        if type(CUSTOM) ~= "table" then return nil, "CUSTOM must be a table" end
        cfg = CUSTOM
    else
        cfg = PRESETS[PRESET]
        if not cfg then
            return nil, "unknown PRESET '" .. PRESET .. "' (use realistic, pro_competitive, vanilla, or custom)"
        end
    end

    for key, lim in pairs(RANGES) do
        local v = cfg[key]
        if not is_int(v) or v < lim[1] or v > lim[2] then
            return nil, string.format("%s must be an integer in [%d, %d]", key, lim[1], lim[2])
        end
    end

    for _, site in ipairs(SITES) do
        if site.kind == "table" then
            local v = cfg[site.key]
            if v == nil or site.map[v] == nil then
                return nil, string.format("%s has unsupported value %s", site.key, tostring(v))
            end
        end
    end

    -- Monotonicity invariants keep tiered windows consistent.
    if cfg.sa_agg_two3 > cfg.sa_agg_full then
        return nil, "sa_agg_two3 must be <= sa_agg_full"
    end
    if cfg.sa_bal_one3 > cfg.sa_bal_two3 or cfg.sa_bal_two3 > cfg.sa_bal_full then
        return nil, "sa_bal_one3 <= sa_bal_two3 <= sa_bal_full required"
    end
    if cfg.sa_stam_mf_u1 > cfg.sa_stam_mf_base or cfg.sa_stam_mf_base > cfg.sa_stam_mf_u3 then
        return nil, "sa_stam_mf_u1 <= sa_stam_mf_base <= sa_stam_mf_u3 required"
    end
    if cfg.sa_stam_fw_u1 > cfg.sa_stam_fw_base or cfg.sa_stam_fw_base > cfg.sa_stam_fw_u3 then
        return nil, "sa_stam_fw_u1 <= sa_stam_fw_base <= sa_stam_fw_u3 required"
    end
    if cfg.sb_b1_early > cfg.sb_b1_late then
        return nil, "sb_b1_early must be <= sb_b1_late"
    end
    if cfg.sb_b2_early > cfg.sb_b2_late then
        return nil, "sb_b2_early must be <= sb_b2_late"
    end
    if cfg.sc_second_min > cfg.sc_third_min then
        return nil, "sc_second_min must be <= sc_third_min"
    end
    if cfg.ams_min_shots_et > cfg.ams_min_shots_reg then
        return nil, "ams_min_shots_et must be <= ams_min_shots_reg"
    end

    return cfg, nil
end

local function encode_site(site, value)
    if site.kind == "u8" then
        return unhex(site.prefix_hex) .. string.char(value)
    elseif site.kind == "u32" then
        return unhex(site.prefix_hex) .. u32_bytes(value)
    elseif site.kind == "toggle_hex" then
        return unhex(value == 1 and site.patch_hex or site.orig_hex)
    elseif site.kind == "table" then
        return unhex(site.map[value])
    elseif site.kind == "tps_mov" then
        if value == site.vanilla then
            return unhex(site.orig_hex)
        end
        return string.char(0xb8) .. u32_bytes(value)
    end
    return nil
end

local function group_enabled(group)
    if group == "playbook" then return ENABLE_PLAYBOOK end
    if group == "think"    then return ENABLE_THINK_UNITS end
    if group == "runners"  then return ENABLE_RUNNERS end
    if group == "tactics"  then return ENABLE_TACTICS end
    if group == "subs"     then return ENABLE_SUBS end
    if group == "offball"  then return ENABLE_OFFBALL end
    return false
end

local function rollback(written)
    for i = #written, 1, -1 do
        local w = written[i]
        memory.write(w.addr, w.orig)
    end
end

function m.init(ctx)
    log("MatchAI v3: Next-Gen Competitive Pro AI + Off-the-Ball & Tactical Shape "
        .. "(open play; NO RetreatBlock; NO 5-sub rule; NO cheat buffs)")

    local cfg, fault = resolve_config()
    if fault then
        log("MatchAI: INVALID CONFIG - " .. fault .. "; nothing written")
        return
    end

    if not ENABLED then
        log("MatchAI: ENABLED = false; nothing written")
        return
    end

    if not (ENABLE_PLAYBOOK or ENABLE_THINK_UNITS or ENABLE_RUNNERS or ENABLE_TACTICS or ENABLE_SUBS or ENABLE_OFFBALL) then
        log("MatchAI: all layer toggles are false; nothing written")
        return
    end

    local plan = {}
    local counts = { playbook = 0, think = 0, runners = 0, tactics = 0, subs = 0, offball = 0 }
    local n_same = 0

    for _, site in ipairs(SITES) do
        if group_enabled(site.group) then
            local orig = unhex(site.orig_hex)
            local target = encode_site(site, cfg[site.key])
            if not target or #target ~= #orig then
                log(string.format("MatchAI: internal encoding size mismatch at %s; nothing written", site.name))
                return
            end
            local cur = memory.read(site.addr, #orig)
            if not cur or #cur ~= #orig then
                log(string.format("MatchAI: read failed at %s (0x%08x); nothing written", site.name, site.addr))
                return
            end
            if cur == target then
                n_same = n_same + 1
            elseif cur ~= orig then
                log(string.format(
                    "MatchAI: unexpected bytes at %s (0x%08x): got %s, expected %s; nothing written",
                    site.name, site.addr, hex(cur), site.orig_hex))
                return
            else
                plan[#plan + 1] = { site = site, orig = orig, target = target }
                counts[site.group] = counts[site.group] + 1
            end
        end
    end

    if #plan == 0 then
        log(string.format("MatchAI: preset=%s already active (%d sites match); nothing to write", PRESET, n_same))
        return
    end

    if not WRITE then
        log(string.format(
            "MatchAI: WRITE = false; all checks passed for preset=%s "
            .. "(playbook=%d think=%d runners=%d tactics=%d subs=%d offball=%d, %d already matching)",
            PRESET, counts.playbook, counts.think, counts.runners, counts.tactics, counts.subs, counts.offball, n_same))
        return
    end

    local written = {}
    for _, item in ipairs(plan) do
        local s = item.site
        memory.write(s.addr, item.target)
        local after = memory.read(s.addr, #item.target)
        written[#written + 1] = { addr = s.addr, orig = item.orig }
        if after ~= item.target then
            rollback(written)
            log(string.format(
                "MatchAI: write verification failed at %s (0x%08x); rolled back %d writes",
                s.name, s.addr, #written))
            return
        end
    end

    log(string.format(
        "MatchAI v3: installed preset=%s "
        .. "(playbook=%d think=%d runners=%d tactics=%d subs=%d offball=%d, %d unchanged, 0 cave bytes) "
        .. "[press=%gs/%gs counter=%gs->%gs/%gx side=%gs gk=%gx tri=%gx/%gx mf=%gx/%gx "
        .. "passCut=%d layoff=%d | shoot=%gx clr=%dt | lb=%dt ovl=%gx/%gx pa=%gx/%dt zdm=%gx | "
        .. "CBdrib=%d' open=%d' shots=%d/%d highLine=%d ko=%gx | stamCap=%d%% "
        .. "agg=%d'/%d' bal=%d'/%d'/%d' con=%d' htDef=%d/%d sb=%d'/%d' sc=%d'/%d' | "
        .. "offball csr=%dt/3 slsr=%gs/%gs/%dt tasr=%dt/3 abp=%gs]",
        PRESET,
        counts.playbook, counts.think, counts.runners, counts.tactics, counts.subs, counts.offball, n_same,
        cfg.fcp_duration_1, cfg.fcp_duration_2,
        cfg.fc_delay, cfg.fc_window, cfg.fc_max_ticks,
        cfg.sc_flank_window, cfg.cagk_cooldown,
        cfg.tri_cooldown_1, cfg.tri_cooldown_2,
        cfg.mf_drop_1, cfg.mf_drop_2,
        cfg.passcut_min_sq, cfg.lplayoff_max_sq,
        cfg.tu_shoot_cd, cfg.tu_clear_ticks,
        cfg.lb_cd_1, cfg.ovlcb_cd, cfg.ovlcb_win, cfg.pa_cd, cfg.pa_win, cfg.zdm_cd,
        45 + cfg.cb_drib_min, 45 + cfg.open_space_min,
        cfg.ams_min_shots_reg, cfg.ams_min_shots_et, cfg.high_line_samples, cfg.ko_pattern_win,
        cfg.sa_stam_cap,
        45 + cfg.sa_agg_two3, 45 + cfg.sa_agg_full,
        45 + cfg.sa_bal_one3, 45 + cfg.sa_bal_two3, 45 + cfg.sa_bal_full,
        45 + cfg.sa_con_two3,
        cfg.sb_b1_ht_deficit, cfg.sb_b2_ht_deficit,
        45 + cfg.sb_b1_early, 45 + cfg.sb_b1_late,
        45 + cfg.sc_second_min, 45 + cfg.sc_third_min,
        cfg.csr_chance_cd, cfg.slsr_wait_1, cfg.slsr_wait_2, cfg.slsr_unit_cd,
        cfg.tasr_react_cd, cfg.abp_repos_delay))
end

return m
