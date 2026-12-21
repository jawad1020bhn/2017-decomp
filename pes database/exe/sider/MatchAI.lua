-- MatchAI.lua: Live CPU Tactical Variety + Advanced CPU Substitution Timing
-- & Thresholds in one safe Sider Lua module (all game modes: exhibition,
-- Master League, cups, ...).
--
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- Strictly NO 5-substitutions rule: competition max_subs from
-- *([0x025a9e68]+0x138)+0x18 is never modified.
--
-- Zero code-cave bytes: all 29 patches rewrite verified, v4==v5-identical
-- inline instruction bytes inside match::ai::KeepAITacticsUnit* and
-- match::ai::TeamMemberChange. Zero overlap with all other 16 Sider modules
-- (including MatchRatings.lua, NoFoulReplay.lua, and MLRanking.lua v3).
--
-- What it changes (running game memory only; no file on disk is touched):
--
--   1. Live CPU Tactical Variety (match::ai::KeepAITacticsUnit*):
--      * ActiveMiddleShoot::f1 (0x02d421c4): lowers the minimum remaining-
--        shot threshold in regular time (vanilla 5) and extra time (vanilla 3)
--        so the CPU unlocks "Shoot on Sight" / long shots against deep blocks.
--      * CBDribble::f1 (0x02d42311): lowers the 2nd-half minute gate (vanilla
--        30' = 75') so a trailing CPU pushes a ball-playing CB forward earlier.
--      * VsEnemyhighDFLine::f1 (0x02d41a40): lowers the minimum event count
--        (vanilla 10) before the CPU adapts to an opponent's high back line.
--      * AimOpenSpace::f1 (0x02d44645): lowers the 2nd-half minute gate
--        (vanilla 15' = 60') so the CPU attacks open spaces earlier after HT.
--
--   2. Advanced CPU Substitution Timing & Thresholds
--      (match::ai::TeamMemberChange):
--      * SubCheck_A (0x02d47cc4) - stamina-sub minute windows (2nd-half min):
--          urgency 3 (aggressive/trailing): 2/3 budget, full budget
--          urgency 2 (balanced/drawing):    1/3, 2/3, full budget
--            (PLUS fixes Konami's shipped missing-else bug at 0x02d47e1f where
--            balanced/drawing CPU teams set esi=max_subs at 80'+ and fell
--            through into cmp ecx,25, silently capping them at 2/3 subs!)
--          urgency 1 (conservative/leading): 2/3 budget
--      * SubCheck_A (0x02d47cc4) - stamina % eligibility & position offsets:
--          Raises the global stamina cap (vanilla 50%, matching compare at
--          0x02d48305 and clamp at 0x02d4830a) and per-position-group offsets
--          (CB/DF, SB/DMF, MF/WF/SS/CF) so tired midfielders and forwards are
--          replaced realistically instead of staying on at 51%-60% stamina.
--      * SubCheck_B (0x02d4845b) - tactical / trailing sub windows:
--          2nd-half early/late minute checks for both branches (vanilla
--          15'/25' = 60'/70') and optional halftime deficit threshold
--          (opp_score - my_score >= N; vanilla 2).
--      * SubCheck_C (0x02d48a11) - planned/general sub pacing (2nd-half min):
--          2nd-sub unlock (vanilla 15' = 60') and 3rd-sub unlock (25' = 70').
--
-- Shared .srdata floats (referenced hundreds/thousands of times across the exe)
-- are never touched. All sites are pre-flight checked byte for byte before
-- any write; a partial write failure rolls back every previous write.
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

-- Master switch: false leaves CPU tactics and substitutions completely vanilla.
local ENABLED = true

-- Feature toggles (individually switchable even when ENABLED = true).
local ENABLE_TACTICS = true
local ENABLE_SUBS = true

-- Preset selector: "realistic" (default), "proactive", "vanilla", or "custom".
--   * "realistic": natural modern-football sub timing & stamina thresholds,
--                  earlier tactical adaptation without feeling erratic.
--   * "proactive": sharper in-game tactical shifts, earlier trailing/tired
--                  substitutions, halftime reaction when losing by 1+ goal.
--   * "vanilla":   matches original PES 2017 bytes exactly (safe no-op test).
--   * "custom":    uses CUSTOM below.
local PRESET = "realistic"

-- Used only when PRESET = "custom". Minutes for 2nd-half gates are relative
-- to the start of the 2nd half (0 = 45', 15 = 60', 25 = 70', 35 = 80').
local CUSTOM = {
    -- Live CPU Tactical Variety (KeepAITacticsUnit*)
    ams_min_shots_reg = 3,   -- ActiveMiddleShoot regular-time margin (vanilla 5)
    ams_min_shots_et  = 2,   -- ActiveMiddleShoot extra-time margin   (vanilla 3)
    cb_drib_min       = 20,  -- CBDribble 2H minute                   (vanilla 30 = 75')
    high_line_samples = 6,   -- VsEnemyhighDFLine min samples         (vanilla 10)
    open_space_min    = 7,   -- AimOpenSpace 2H minute                (vanilla 15 = 60')

    -- CPU Substitution Timing (TeamMemberChange; NO 5-sub rule)
    sa_agg_two3       = 7,   -- SubCheck_A urgency 3, 2/3 subs 2H min (vanilla 10 = 55')
    sa_agg_full       = 16,  -- SubCheck_A urgency 3, all subs 2H min (vanilla 20 = 65')
    sa_bal_one3       = 11,  -- SubCheck_A urgency 2, 1/3 subs 2H min (vanilla 15 = 60')
    sa_bal_two3       = 20,  -- SubCheck_A urgency 2, 2/3 subs 2H min (vanilla 25 = 70')
    sa_bal_full       = 30,  -- SubCheck_A urgency 2, all subs 2H min (vanilla 35 = 80')
    sa_bal_full_fix   = 1,   -- 1 = fix Konami's missing-else bug at 0x02d47e1f (0 = leave vanilla)
    sa_con_two3       = 22,  -- SubCheck_A urgency 1, 2/3 subs 2H min (vanilla 25 = 70')

    -- CPU Stamina % Thresholds & Position Offsets (SubCheck_A)
    sa_stam_cap       = 60,  -- Max stamina % eligible for sub        (vanilla 50)
    sa_stam_df_u3     = 18,  -- CB/DF (pos 3,4) urgency 3 offset      (vanilla 15)
    sa_stam_mf_u1     = 10,  -- SB/DMF (pos 2,5) urgency 1 offset     (vanilla 5)
    sa_stam_mf_base   = 20,  -- SB/DMF (pos 2,5) base offset          (vanilla 15)
    sa_stam_mf_u3     = 32,  -- SB/DMF (pos 2,5) urgency 3 offset     (vanilla 25)
    sa_stam_fw_u1     = 22,  -- MF/WF/SS/CF (pos 6..9) urgency 1      (vanilla 15)
    sa_stam_fw_base   = 32,  -- MF/WF/SS/CF (pos 6..9) base offset    (vanilla 25)
    sa_stam_fw_u3     = 44,  -- MF/WF/SS/CF (pos 6..9) urgency 3      (vanilla 35)

    -- Tactical / Trailing Subs (SubCheck_B)
    sb_b1_ht_deficit  = 2,   -- Branch 1 HT goal deficit (opp - my)   (vanilla 2)
    sb_b1_early       = 11,  -- Branch 1 2H early minute              (vanilla 15 = 60')
    sb_b1_late        = 20,  -- Branch 1 2H late minute               (vanilla 25 = 70')
    sb_b2_ht_deficit  = 2,   -- Branch 2 HT goal deficit (opp - my)   (vanilla 2)
    sb_b2_early       = 11,  -- Branch 2 2H early minute              (vanilla 15 = 60')
    sb_b2_late        = 20,  -- Branch 2 2H late minute               (vanilla 25 = 70')

    -- Planned / General Sub Pacing (SubCheck_C)
    sc_second_min     = 11,  -- 2nd-sub unlock 2H minute              (vanilla 15 = 60')
    sc_third_min      = 22,  -- 3rd-sub unlock 2H minute              (vanilla 25 = 70')
}

-- ======================= end of settings =========================

local PRESETS = {
    vanilla = {
        ams_min_shots_reg = 5,
        ams_min_shots_et  = 3,
        cb_drib_min       = 30,
        high_line_samples = 10,
        open_space_min    = 15,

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
    },
    realistic = {
        ams_min_shots_reg = 3,
        ams_min_shots_et  = 2,
        cb_drib_min       = 20,
        high_line_samples = 6,
        open_space_min    = 7,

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
    },
    proactive = {
        ams_min_shots_reg = 2,
        ams_min_shots_et  = 1,
        cb_drib_min       = 12,
        high_line_samples = 4,
        open_space_min    = 0,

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
    },
}

-- Each site entry:
--   name, group ("tactics"|"subs"), key (config field), addr, orig_hex,
--   prefix_hex, kind ("u8"|"u32")
-- Every single orig_hex is verified identical between PES2017.exe 1.04 and 1.05.
local SITES = {
    -- Live CPU Tactical Variety (match::ai::KeepAITacticsUnit*)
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

    -- Advanced CPU Substitution Timing & Thresholds (match::ai::TeamMemberChange)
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
}

local RANGES = {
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
    if type(ENABLE_TACTICS) ~= "boolean" then return nil, "ENABLE_TACTICS must be true or false" end
    if type(ENABLE_SUBS) ~= "boolean" then return nil, "ENABLE_SUBS must be true or false" end
    if type(PRESET) ~= "string" then return nil, "PRESET must be a string" end

    local cfg
    if PRESET == "custom" then
        if type(CUSTOM) ~= "table" then return nil, "CUSTOM must be a table" end
        cfg = CUSTOM
    else
        cfg = PRESETS[PRESET]
        if not cfg then
            return nil, "unknown PRESET '" .. PRESET .. "' (use realistic, proactive, vanilla, or custom)"
        end
    end

    for key, lim in pairs(RANGES) do
        local v = cfg[key]
        if not is_int(v) or v < lim[1] or v > lim[2] then
            return nil, string.format("%s must be an integer in [%d, %d]", key, lim[1], lim[2])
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
    end
    return nil
end

local function rollback(written)
    for i = #written, 1, -1 do
        local w = written[i]
        memory.write(w.addr, w.orig)
    end
end

function m.init(ctx)
    log("MatchAI: Live CPU Tactical Variety + Advanced CPU Substitution Timing "
        .. "(vanilla max-subs rule preserved; no 5-sub rule)")

    local cfg, fault = resolve_config()
    if fault then
        log("MatchAI: INVALID CONFIG - " .. fault .. "; nothing written")
        return
    end

    if not ENABLED then
        log("MatchAI: ENABLED = false; nothing written")
        return
    end

    if not ENABLE_TACTICS and not ENABLE_SUBS then
        log("MatchAI: both ENABLE_TACTICS and ENABLE_SUBS are false; nothing written")
        return
    end

    local plan = {}
    local n_tactics, n_subs = 0, 0
    local n_same = 0

    for _, site in ipairs(SITES) do
        local active = (site.group == "tactics" and ENABLE_TACTICS)
                    or (site.group == "subs" and ENABLE_SUBS)
        if active then
            local orig = unhex(site.orig_hex)
            local target = encode_site(site, cfg[site.key])
            if #target ~= #orig then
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
                if site.group == "tactics" then n_tactics = n_tactics + 1 else n_subs = n_subs + 1 end
            end
        end
    end

    if #plan == 0 then
        log(string.format("MatchAI: preset=%s already active (%d sites match); nothing to write", PRESET, n_same))
        return
    end

    if not WRITE then
        log(string.format(
            "MatchAI: WRITE = false; all checks passed for preset=%s (%d tactics, %d subs to write, %d already matching)",
            PRESET, n_tactics, n_subs, n_same))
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
        "MatchAI: installed preset=%s (%d tactics, %d subs patched, %d unchanged, 0 cave bytes) "
        .. "[CBdrib=%d' open=%d' shots=%d/%d highLine=%d | stamCap=%d%% "
        .. "agg=%d'/%d' bal=%d'/%d'/%d' con=%d' htDef=%d/%d sb=%d'/%d' sc=%d'/%d']",
        PRESET, n_tactics, n_subs, n_same,
        45 + cfg.cb_drib_min, 45 + cfg.open_space_min,
        cfg.ams_min_shots_reg, cfg.ams_min_shots_et, cfg.high_line_samples,
        cfg.sa_stam_cap,
        45 + cfg.sa_agg_two3, 45 + cfg.sa_agg_full,
        45 + cfg.sa_bal_one3, 45 + cfg.sa_bal_two3, 45 + cfg.sa_bal_full,
        45 + cfg.sa_con_two3,
        cfg.sb_b1_ht_deficit, cfg.sb_b2_ht_deficit,
        45 + cfg.sb_b1_early, 45 + cfg.sb_b1_late,
        45 + cfg.sc_second_min, 45 + cfg.sc_third_min))
end

return m
