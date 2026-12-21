-- MLRanking.lua: dynamic Elo + UEFA-style club world ranking (Sider Lua module, v3).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
--
-- What it changes, in the running game only (no file is touched):
--   The hidden pecking order of the 499 ranked clubs (place, points, level -
--   what the game's AI, negotiation boldness and money formulas read) moves
--   with actual results every event 31 (28 Jun / 29 Dec), staying 100%
--   stateless (no extra saved counters; save/reload gives identical numbers):
--     1. Elo upset / expectation factor (V3_ELO = 1): beating a much higher-
--        ranked club earns up to +ELO_PCT%; losing to one hurts less; beating
--        a much lower club earns less; losing to one hurts more.
--     2. Competition weight (V3_COMP = 2): calls fcn_03822ab9(mode, comp_id)
--        to read competition kind (3 = cup/knockout, 4 = group/continental)
--        and multiplies match points by COMP_CUP_PCT / COMP_GRP_PCT.
--     3. Automatic league strength (inside V3_COMP, LEAGUE_STR_PCT): averages
--        the current ranking place of up to 32 teams inside the competition
--        record (+0x148, count bits 16..22 of +0x21c) to scale competition
--        weight automatically with zero hardcoded competition IDs.
--     4. Momentum / streak bonus (V3_STREAK = 4): tracks each club's running
--        result streak on the stack (clamped -10..+10); streaks of >=3 wins
--        or <=-3 losses amplify points by +STREAK_BONUS%.
--     5. Dynamic K-factor by rank tier (V3_KFACTOR = 8): scales each club's
--        final delta by K_TOP_PCT% for Top 30 and K_LOW_PCT% for 151+.
--     6. Live ecosystem sync: runs vanilla sorter fcn_03673ef9 and then the
--        level-band pass fcn_036720d7 so AI transfers, negotiations and money
--        immediately reflect the new order.
--   (Note: extra-time / penalty differentiation is intentionally omitted.)
--   Results also age with FORM = true (matches older than FULL_YEARS lose
--   half weight per further year), and SCALE = 0 turns movement completely off.
--
-- The module verifies the hook site and all 9 cave slots (96 B RW- config
-- data + 8 RX/RWX code segments) before writing. If anything differs, it
-- writes nothing and logs why in sider.log; any failed write rolls back.
--
-- Install: copy this file into the "modules" folder next to sider.exe and add
--     lua.module = "MLRanking.lua"
-- to sider.ini (in any order relative to the other modules).
--
-- Uses only: log, memory.read, memory.write, string, table, math, ipairs,
-- tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

-- Set to false to run all safety checks and log without writing anything to memory.
local WRITE = true

-- Preset selector:
--   "realistic"    -> full v3 Elo + UEFA-style competition/league/streak/K-factor (default)
--   "volatile"     -> faster-moving modern power rankings with stronger upsets & streaks
--   "conservative" -> slow multi-year legacy coefficient
--   "vanilla_plus" -> flat v1 math (all v3 features off, no loss penalty, no away/KO boost)
--   "custom"       -> use the exact numbers below
local PRESET = "realistic"

-- Divisor of the accumulated result points: bigger = slower movement; 0 = off.
local SCALE = 50000

-- Age the fixtures: true = matches older than FULL_YEARS lose half per further year.
local FORM = true
local FULL_YEARS = 2        -- seasons kept at full weight (0..10)

-- Match result & goal-difference weights
local WIN_PTS = 150         -- base points for a win (0..500)
local DRAW_PTS = 50         -- base points for a draw (-200..500)
local LOSS_PTS = -20        -- base points for a loss (-500..200; negative punishes slumps)
local GD_MULT = 12          -- points per goal difference (0..50)
local GD_CAP = 4            -- max |goal difference| counted (0..10)

-- Venue & knockout importance multipliers (percentages)
local AWAY_BONUS = 15       -- extra % for positive away results (0..100)
local KO_R16 = 125          -- Round of 16 (round 0x32) multiplier % (50..400)
local KO_QF = 140           -- Quarter-final (round 0x33) multiplier % (50..400)
local KO_SF = 160           -- Semi-final (round 0x34) multiplier % (50..400)
local KO_FINAL = 200        -- Final (round 0x35) multiplier % (50..400)

-- Safety clamp on |delta| added to any single club per event-31 run (0 = unclamped)
local MAX_DELTA = 120       -- (0..10000)

-- v3 feature bitmask: 1=Elo upset, 2=comp+league strength, 4=streak, 8=K-factor (0..15)
local V3_FLAGS = 15
local ELO_PCT = 50          -- max +/- % Elo upset adjustment (0..90)
local COMP_CUP_PCT = 120    -- cup/knockout (kind 3) base weight % (50..300)
local COMP_GRP_PCT = 135    -- group/continental (kind 4) base weight % (50..300)
local LEAGUE_STR_PCT = 25   -- max +/- % auto league strength modifier (0..60, 0=off)
local STREAK_BONUS = 20     -- +/- % bonus on >=3-win / <=-3-loss streaks (0..100)
local K_TOP_PCT = 80        -- final delta % for Top 30 clubs (20..200)
local K_LOW_PCT = 125       -- final delta % for clubs ranked 151+ (20..250)

-- ======================= end of settings =========================

local CAVE = 0x0298bfa0            -- 96 B config (.code RW- tail; data only)
local CFG_SIZE = 0x60              -- 24 u32/i32 config fields (MLRanking v3)
local CODE_ADDR = 0x03fc9440       -- 831/832 B main cave (.trace RWX hole B)
local H1_ADDR = 0x03fc7de4         -- 75/76 B get_shift__ (.trace RWX hole A)
local H2_ADDR = 0x047d6ec4         -- 56/58 B raw__ + clamp_sym__ (.link R-X tail)
local H3_ADDR = 0x047d3f89         -- 23/23 B weight__ (.xcode RWX tail)
local H4_ADDR = 0x03fc7fea         -- 21/22 B apply_away__ (.trace RWX tail)
local H5_ADDR = 0x047d6f4c         -- 19/20 B count__ (.link R-X tail)
local H6_ADDR = 0x047d6fed         -- 15/19 B mul_pct__ (.link R-X tail)
local H7_ADDR = 0x047b0ff0         -- 16/16 B clamp_u15__ (.trace RWX tail)

-- fcn_03675b95 ends in "e8 rel32" (call fcn_03673ef9) at 0x03675fb3.
local SITE_NAME = "ranking sort call"
local SITE = 0x03675fb3
local SITE_BYTES = "e841dfffff"
local PATCH_LEN = 5

-- Cave code generated by ranking_cave.py (test_ranking.py checks exact byte equality).
local CODE_HEX =
    "60a1e003650285c074478b583085db7440e8f6da800085c0743789c5bea0bf98" ..
    "02837e0400740a8d460850e8e14f8eff5889e9c1e10329cc89e7c1e90231c0f3" ..
    "ab89e58db34c156f008dbee0bf5000eb0261c339fe0f8389000000f646074074" ..
    "78e83ee9ffff50e8b0010000508b460ce8a6020000508b4610e89d020000500f" ..
    "b646140fb64e17e8f8d98000e84f0200008b4c2408e813db800089c18b442404" ..
    "8b1424e8c30000000fb646170fb64e14e8cfd98000e8f0eaffffe8210200008b" ..
    "4c2408e8e5da800089c18b04248b542404e89500000083c41081c64c020000e9" ..
    "6fffffffbea0bf9802833e00746931d2e817da800039c2735e526bfa108dbc3b" ..
    "cc84cc008b44d50099f73ef6463c08741e8b4f044983f91d77058b4e54eb0b81" ..
    "f99500000076088b4e58e87eda80008b4e38e305e876d980000fb74f0a66837f" ..
    "0c0075040fb74f0801c8e8617a7e006689470a5a42eb99e8b0d980008d24c461" ..
    "e854a96affe82d8b6affc385c07901c3565789c69251e88101000089c7baa0bf" ..
    "9802f6423c01742e5289f0e86c01000029f85a8b4a4052ba2c010000e8300100" ..
    "005a5985c97902f7d89183c16452e8fad980005aeb0158f6423c0474488b4cf5" ..
    "0485c0750431c9eb38505257998d7c120189c80fafc7790231c98d04396a0a59" ..
    "e8cad880005f5a89c15883f9037d0583f9fd7f0d518b4a5083c164e8add98000" ..
    "59894cf50497e83ea980000faff9978b4c2418d3f80144f5005f5ec3baa0bf98" ..
    "02f6423c02740d0fb746048d48ff6683f9fe72046a6458c3575689d789c65089" ..
    "d9e8339485ff8d8b40e85f0039c8740566393074045e5febdb89c66a64588b4e" ..
    "5c83f9030f44474483f9040f444748837f4c0074598b8e1c020000c1e91083e1" ..
    "7f744b80f9207602b12050515131c081c648010000ff0c24781150ade87a0000" ..
    "00e8560000005901c8ebea595931d2f7f12dc8000000f7d88b4f4cba96000000" ..
    "e80c0000008d486458e8dfd880005e5fc351520fafc19959f7f959e9cfd78000" ..
    "0fb74e0680e50f83e93283f903770c8b0c8dc8bf9802e9b2d88000c385c07815" ..
    "92e806d8800039c2730bc1e2048b8413d084cc00c3b82c010000c331c950e8e9" ..
    "d7800039c17310586bd110398413cc84cc00740841ebe65883c8ffc389c8c3"

local H1_HEX =
    "57bfa0bf980231c0394704743c0fb7560885d274340fb7470885c0742c29d066" ..
    "8b560a86f2668b4f0a86e96639d183d8008b570c85d2740329d04085c0790231" ..
    "c083f8107e036a10585fc3"

local H2_HEX =
    "53bba0bf980239c87f077c0a8b5314eb088b5310eb038b531829c88b4b20e808" ..
    "0000000faf431c01d05bc339c80f4fc1f7d939c80f4cc1c3"

local H3_HEX =
    "b95802000089ca29c183f9647d036a645939d10f4fcac3"

local H4_HEX =
    "85c07e108b0dc4bf9802e30883c164e9efef8000c3"

local H5_HEX =
    "8b836cadcc003d8a0200007605b88a020000c3"

local H6_HEX =
    "83f96474090fafc1996a6459f7f9c3"

local H7_HEX =
    "99f7d221d0b9ff7f000039c80f4fc1c3"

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

local function i32_bytes(v)
    if v < 0 then
        v = v + 4294967296
    end
    return u32_bytes(v)
end

local function number(name, v, lo, hi)
    if type(v) ~= "number" or v ~= v or v == math.huge or v == -math.huge then
        return name .. " must be a finite number"
    end
    if v < lo or v > hi then
        return string.format("%s must be between %g and %g", name, lo, hi)
    end
    return nil
end

local PRESETS = {
    realistic = {
        SCALE = 50000, FULL_YEARS = 2,
        WIN_PTS = 150, DRAW_PTS = 50, LOSS_PTS = -20, GD_MULT = 12, GD_CAP = 4,
        AWAY_BONUS = 15, KO_R16 = 125, KO_QF = 140, KO_SF = 160, KO_FINAL = 200,
        MAX_DELTA = 120,
        V3_FLAGS = 15, ELO_PCT = 50, COMP_CUP_PCT = 120, COMP_GRP_PCT = 135,
        LEAGUE_STR_PCT = 25, STREAK_BONUS = 20, K_TOP_PCT = 80, K_LOW_PCT = 125,
    },
    volatile = {
        SCALE = 30000, FULL_YEARS = 1,
        WIN_PTS = 150, DRAW_PTS = 40, LOSS_PTS = -40, GD_MULT = 15, GD_CAP = 5,
        AWAY_BONUS = 25, KO_R16 = 130, KO_QF = 150, KO_SF = 180, KO_FINAL = 250,
        MAX_DELTA = 200,
        V3_FLAGS = 15, ELO_PCT = 65, COMP_CUP_PCT = 130, COMP_GRP_PCT = 150,
        LEAGUE_STR_PCT = 35, STREAK_BONUS = 30, K_TOP_PCT = 75, K_LOW_PCT = 140,
    },
    conservative = {
        SCALE = 80000, FULL_YEARS = 3,
        WIN_PTS = 150, DRAW_PTS = 50, LOSS_PTS = -10, GD_MULT = 8, GD_CAP = 3,
        AWAY_BONUS = 10, KO_R16 = 115, KO_QF = 125, KO_SF = 135, KO_FINAL = 150,
        MAX_DELTA = 60,
        V3_FLAGS = 15, ELO_PCT = 35, COMP_CUP_PCT = 115, COMP_GRP_PCT = 125,
        LEAGUE_STR_PCT = 15, STREAK_BONUS = 10, K_TOP_PCT = 90, K_LOW_PCT = 115,
    },
    vanilla_plus = {
        SCALE = 50000, FULL_YEARS = 2,
        WIN_PTS = 150, DRAW_PTS = 50, LOSS_PTS = 0, GD_MULT = 10, GD_CAP = 3,
        AWAY_BONUS = 0, KO_R16 = 100, KO_QF = 100, KO_SF = 100, KO_FINAL = 100,
        MAX_DELTA = 0,
        V3_FLAGS = 0, ELO_PCT = 0, COMP_CUP_PCT = 100, COMP_GRP_PCT = 100,
        LEAGUE_STR_PCT = 0, STREAK_BONUS = 0, K_TOP_PCT = 100, K_LOW_PCT = 100,
    },
}

local function resolved_cfg()
    local p = PRESETS[PRESET]
    if p then
        return {
            SCALE = (SCALE == 0) and 0 or p.SCALE,
            FULL_YEARS = p.FULL_YEARS,
            WIN_PTS = p.WIN_PTS, DRAW_PTS = p.DRAW_PTS, LOSS_PTS = p.LOSS_PTS,
            GD_MULT = p.GD_MULT, GD_CAP = p.GD_CAP,
            AWAY_BONUS = p.AWAY_BONUS,
            KO_R16 = p.KO_R16, KO_QF = p.KO_QF, KO_SF = p.KO_SF, KO_FINAL = p.KO_FINAL,
            MAX_DELTA = p.MAX_DELTA,
            V3_FLAGS = p.V3_FLAGS, ELO_PCT = p.ELO_PCT,
            COMP_CUP_PCT = p.COMP_CUP_PCT, COMP_GRP_PCT = p.COMP_GRP_PCT,
            LEAGUE_STR_PCT = p.LEAGUE_STR_PCT, STREAK_BONUS = p.STREAK_BONUS,
            K_TOP_PCT = p.K_TOP_PCT, K_LOW_PCT = p.K_LOW_PCT,
        }
    end
    return {
        SCALE = SCALE, FULL_YEARS = FULL_YEARS,
        WIN_PTS = WIN_PTS, DRAW_PTS = DRAW_PTS, LOSS_PTS = LOSS_PTS,
        GD_MULT = GD_MULT, GD_CAP = GD_CAP,
        AWAY_BONUS = AWAY_BONUS,
        KO_R16 = KO_R16, KO_QF = KO_QF, KO_SF = KO_SF, KO_FINAL = KO_FINAL,
        MAX_DELTA = MAX_DELTA,
        V3_FLAGS = V3_FLAGS, ELO_PCT = ELO_PCT,
        COMP_CUP_PCT = COMP_CUP_PCT, COMP_GRP_PCT = COMP_GRP_PCT,
        LEAGUE_STR_PCT = LEAGUE_STR_PCT, STREAK_BONUS = STREAK_BONUS,
        K_TOP_PCT = K_TOP_PCT, K_LOW_PCT = K_LOW_PCT,
    }
end

local function settings_fault()
    if PRESET ~= "custom" and not PRESETS[PRESET] then
        return "PRESET must be realistic, volatile, conservative, vanilla_plus, or custom"
    end
    if type(WRITE) ~= "boolean" then
        return "WRITE must be true or false"
    end
    if type(FORM) ~= "boolean" then
        return "FORM must be true or false"
    end
    local ranges = {
        { "SCALE", SCALE, 0, 1000000000 },
        { "FULL_YEARS", FULL_YEARS, 0, 10 },
        { "WIN_PTS", WIN_PTS, 0, 500 },
        { "DRAW_PTS", DRAW_PTS, -200, 500 },
        { "LOSS_PTS", LOSS_PTS, -500, 200 },
        { "GD_MULT", GD_MULT, 0, 50 },
        { "GD_CAP", GD_CAP, 0, 10 },
        { "AWAY_BONUS", AWAY_BONUS, 0, 100 },
        { "KO_R16", KO_R16, 50, 400 },
        { "KO_QF", KO_QF, 50, 400 },
        { "KO_SF", KO_SF, 50, 400 },
        { "KO_FINAL", KO_FINAL, 50, 400 },
        { "MAX_DELTA", MAX_DELTA, 0, 10000 },
        { "V3_FLAGS", V3_FLAGS, 0, 15 },
        { "ELO_PCT", ELO_PCT, 0, 90 },
        { "COMP_CUP_PCT", COMP_CUP_PCT, 50, 300 },
        { "COMP_GRP_PCT", COMP_GRP_PCT, 50, 300 },
        { "LEAGUE_STR_PCT", LEAGUE_STR_PCT, 0, 60 },
        { "STREAK_BONUS", STREAK_BONUS, 0, 100 },
        { "K_TOP_PCT", K_TOP_PCT, 20, 200 },
        { "K_LOW_PCT", K_LOW_PCT, 20, 250 },
    }
    for _, r in ipairs(ranges) do
        local fault = number(r[1], r[2], r[3], r[4])
        if fault then
            return fault
        end
    end
    return nil
end

local function build_cfg()
    local c = resolved_cfg()
    local block = u32_bytes(c.SCALE)
        .. u32_bytes(FORM and 1 or 0)
        .. u32_bytes(0)
        .. u32_bytes(c.FULL_YEARS)
        .. i32_bytes(c.WIN_PTS)
        .. i32_bytes(c.DRAW_PTS)
        .. i32_bytes(c.LOSS_PTS)
        .. u32_bytes(c.GD_MULT)
        .. u32_bytes(c.GD_CAP)
        .. u32_bytes(c.AWAY_BONUS)
        .. u32_bytes(c.KO_R16)
        .. u32_bytes(c.KO_QF)
        .. u32_bytes(c.KO_SF)
        .. u32_bytes(c.KO_FINAL)
        .. u32_bytes(c.MAX_DELTA)
        .. u32_bytes(c.V3_FLAGS)
        .. u32_bytes(c.ELO_PCT)
        .. u32_bytes(c.COMP_CUP_PCT)
        .. u32_bytes(c.COMP_GRP_PCT)
        .. u32_bytes(c.LEAGUE_STR_PCT)
        .. u32_bytes(c.STREAK_BONUS)
        .. u32_bytes(c.K_TOP_PCT)
        .. u32_bytes(c.K_LOW_PCT)
        .. u32_bytes(0)
    if #block ~= CFG_SIZE then
        return nil
    end
    return block
end

local function segments(cfg_bin)
    return {
        { "config", CAVE, cfg_bin },
        { "cave code", CODE_ADDR, unhex(CODE_HEX) },
        { "helper H1", H1_ADDR, unhex(H1_HEX) },
        { "helper H2", H2_ADDR, unhex(H2_HEX) },
        { "helper H3", H3_ADDR, unhex(H3_HEX) },
        { "helper H4", H4_ADDR, unhex(H4_HEX) },
        { "helper H5", H5_ADDR, unhex(H5_HEX) },
        { "helper H6", H6_ADDR, unhex(H6_HEX) },
        { "helper H7", H7_ADDR, unhex(H7_HEX) },
    }
end

local function check_bytes(name, address, expected)
    local got = memory.read(address, #expected)
    if got == expected then
        log(string.format("check: %-18s at %08x  ok", name, address))
        return true, got
    end
    log(string.format("check: %-18s at %08x  %s", name, address,
        got == nil and "unreadable" or ("got " .. hex(got))))
    return false, got
end

function m.init(ctx)
    log("MLRanking v3: dynamic Elo + competition/league strength + streak + K-factor, "
        .. (FORM and "older matches fade, " or "")
        .. "vanilla sorts and bands the levels")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end

    local cfg_bin = build_cfg()
    if cfg_bin == nil then
        log("RESULT: nothing written. The module file is damaged (config block).")
        return
    end

    local segs = segments(cfg_bin)
    for _, s in ipairs(segs) do
        if #s[3] == 0 then
            log("RESULT: nothing written. The module file is damaged (" .. s[1] .. ").")
            return
        end
    end

    -- 1. The site must still be the game's own call to fcn_03673ef9.
    local expected = unhex(SITE_BYTES)
    local ok, got = check_bytes(SITE_NAME, SITE, expected)
    if not ok then
        if got ~= nil and #got == PATCH_LEN and string.sub(got, 1, 1) == "\232" then
            local rel = 0
            local mul = 1
            for i = 2, PATCH_LEN do
                rel = rel + string.byte(got, i) * mul
                mul = mul * 256
            end
            if rel >= 2147483648 then
                rel = rel - 4294967296
            end
            if SITE + PATCH_LEN + rel == CODE_ADDR then
                log("RESULT: nothing written. The ranking hook is already installed "
                    .. "(MLRanking.lua listed twice in sider.ini).")
                return
            end
        end
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    -- 2. Every cave slot must be completely empty.
    for _, s in ipairs(segs) do
        local cur = memory.read(s[2], #s[3])
        local empty = (cur ~= nil and cur == string.rep("\0", #s[3]))
        log(string.format("check: %-18s at %08x  %s", s[1], s[2],
            empty and "empty" or "NOT EMPTY"))
        if not empty then
            log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
            return
        end
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write config + cave + helpers first: nothing jumps to it until the site is patched.
    for i, s in ipairs(segs) do
        memory.write(s[2], s[3])
        if memory.read(s[2], #s[3]) ~= s[3] then
            for j = 1, i do
                memory.write(segs[j][2], string.rep("\0", #segs[j][3]))
            end
            log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
            return
        end
    end

    -- 4. Patch the site; on failure restore site + clear all written slots.
    local rel = CODE_ADDR - (SITE + PATCH_LEN)
    local patch = "\232" .. u32_bytes(rel % 4294967296)
    memory.write(SITE, patch)
    local stuck = (memory.read(SITE, #patch) == patch)
    log(string.format("written: %-16s at %08x  %s", SITE_NAME, SITE, stuck and "ok" or "FAILED"))
    if not stuck then
        memory.write(SITE, expected)
        local restored = (memory.read(SITE, #expected) == expected)
        for _, s in ipairs(segs) do
            memory.write(s[2], string.rep("\0", #s[3]))
        end
        log("RESULT: a change did not go in. "
            .. (restored and "Site restored. " or "Site restore failed. ")
            .. "Quit the game, remove the module, send this log.")
        return
    end

    local c = resolved_cfg()
    log(string.format(
        "RESULT: installed. MLRanking v3 [%s] active (SCALE=%d, FORM=%s/%dy, "
        .. "W/D/L=%d/%d/%d, GD=%dx%d, away+%d%%, KO=%d/%d/%d/%d%%, clamp=%d, "
        .. "flags=0x%x, Elo=%d%%, cup/grp=%d/%d%%, lgStr=%d%%, streak=%d%%, K=%d/%d%%).",
        PRESET, c.SCALE, tostring(FORM), c.FULL_YEARS,
        c.WIN_PTS, c.DRAW_PTS, c.LOSS_PTS, c.GD_MULT, c.GD_CAP,
        c.AWAY_BONUS, c.KO_R16, c.KO_QF, c.KO_SF, c.KO_FINAL, c.MAX_DELTA,
        c.V3_FLAGS, c.ELO_PCT, c.COMP_CUP_PCT, c.COMP_GRP_PCT,
        c.LEAGUE_STR_PCT, c.STREAK_BONUS, c.K_TOP_PCT, c.K_LOW_PCT))
end

return m
