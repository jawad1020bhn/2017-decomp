-- MLRanking.lua: the club ranking moves with real results (Sider Lua module).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
--
-- What it changes, in the running game only (no file is touched):
--   The hidden pecking order of the 499 ranked clubs (place, points, level -
--   what the game's AI, negotiation boldness and money formulas read) gets a
--   small extra movement from actual results: every played match adds to both
--   ranked clubs "result x 50 + goal difference x 10" weighted by the
--   opponent's place (a top opponent is worth up to six times a bottom one).
--   The total is divided by SCALE (one strong season moves a top club about
--   20 points) and added on top of the vanilla event credits - base points
--   are never touched, vanilla still sorts the table and rewrites the places,
--   and with SCALE = 0 the movement is switched off and the game runs exactly
--   as it does without this module.
--   Results age too: a match from the last two seasons keeps its full
--   weight, and every year after that it counts half (FORM = true). The age
--   comes from the fixture's own date and today's date read from the game -
--   no counter is stored anywhere, so the same save recomputes the same
--   numbers. After vanilla has sorted, the cave also runs the game's own
--   level-band pass (fcn_036720d7), so a club's level follows its new place
--   in the same step: AI transfers, negotiations and money see the level
--   the place deserves.
--
-- How it is done (the full read of the ranking and every address are written
-- up in ranking_cave.py; all of it read from the decompiled source):
--   * The table lives in the mode object at +0xcc84cc (count u32 at
--     +0xccad6c), rows of 16 bytes: club id +0, place +4, base +8, points2
--     +0xa (the sort key), event add +0xc. Career setup builds it; event 31
--     (28 Jun / 29 Dec) adds fixed competition credits and re-sorts with
--     fcn_03673ef9. That sorter call - the one at 0x03675fb3, inside
--     fcn_03675b95, which only runs on event 31 - is the hook: its five
--     bytes become "call cave".
--   * The cave walks the season match table (mode+0x6f154c, stride 0x24c,
--     9,000 entries; bit14 of +6 = played, teams +0xc/+0x10, goals
--     +0x14/+0x17, date +0x08 = u16 year, u8 month, u8 day), credits both
--     ranked clubs per match into a stack accumulator, then per row writes
--     points2 = (event add already applied ? points2 : base) + sum/SCALE,
--     clamped 0..32767 - and returns into the vanilla call, so
--     fcn_03673ef9 sorts, fcn_036720d7 bands the levels, and the places are
--     rewritten exactly as they always were. No date, no counter: the
--     number is a function of the results so far, so saving and reloading
--     changes nothing.
--
-- The module first checks that the game holds the expected call at the site
-- and that the cave is empty. If anything differs, it writes nothing and logs
-- why in sider.log; a failed site write restores the original bytes.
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

-- Divisor of the accumulated result points: bigger = slower movement.
-- 50000: a champion-quality season is worth about +19, a mid-table season
-- about +5; 0 disables the movement (the game then runs exactly as vanilla).
-- Preset selector:
--   "realistic"    -> UEFA-style club coefficient with loss penalty, away bonus & KO boost (default)
--   "volatile"     -> faster-moving modern power rankings
--   "conservative" -> slow multi-year legacy coefficient
--   "vanilla_plus" -> exact v1 flat math (no loss penalty, no away/KO boost)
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

-- ======================= end of settings =========================

local CAVE = 0x03fc7df0            -- 60 B config (.trace RWX hole A, after NoFoulReplay)
local CODE_ADDR = 0x03fc9440       -- 827 B code (.trace RWX hole B, after MLMoney, before SeasonAwards)
local DATA_SIZE = 0x3c              -- 15 u32/i32 config fields (MLRanking v2)
local CODE_OFF = 0x3c

-- fcn_03675b95 ends in "e8 rel32" (call fcn_03673ef9) at 0x03675fb3. The
-- patch keeps the call and only moves its target to the cave, which does its
-- work and calls the very same sorter, so vanilla sorts either way.
local SITE_NAME = "ranking sort call"
local SITE = 0x03675fb3
local SITE_BYTES = "e841dfffff"
local PATCH_LEN = 5
local FCN_SORT = 0x03673ef9

-- The cave code, generated by ranking_cave.py (test_ranking.py checks that it
-- matches ranking_cave.assemble() byte for byte).
local CODE_HEX =
    "60a1e003650285c00f84080200008b583085db0f84fd0100008bab6cadcc0085" ..
    "ed0f84ef01000081fd8a0200007605bd8a020000833df47dfc0300740f8d05f8" ..
    "7dfc0350e8c84f8eff83c40489e9c1e10229cc89e789e0c7070000000083c704" ..
    "83e90475f289e58db34c156f008dbee0bf500039fe0f830d01000066f7460600" ..
    "400f84f6000000833df47dfc0300750431c0eb530fb7560885d274490fb705f8" ..
    "7dfc0385c0743e29d00fb6560a3815fa7dfc03720e770d0fb6560b3815fb7dfc" ..
    "037301488b15fc7dfc0385d274034a29d085c07d0431c0eb0e83f8107e09b810" ..
    "000000eb0231c0500fb646140fb64e17e823010000e877010000500fb646170f" ..
    "b64e14e810010000e847010000e85f010000508b460ce8e7010000508b4610e8" ..
    "de01000050f7442404ffffffff78218b0424e8a9010000e8830100000faf4424" ..
    "0c8b4c2410d3f86b4c24040401440d00f70424ffffffff78218b442404e87e01" ..
    "0000e8580100000faf4424088b4c2410d3f86b0c240401440d0083c41481c64c" ..
    "020000e9ebfeffffa1f07dfc0385c0746f31d2e89001000039c27364526bf204" ..
    "6bfa108d83cc84cc0001c78b44350099f73df07dfc038b0d287efc0385c97410" ..
    "39c87e0489c8eb08f7d939c87d0289c80fb74f0a66837f0c0075040fb74f0801" ..
    "c185c9790431c9eb0d81f9ff7f00007e05b9ff7f000066894f0a5a83c201eb93" ..
    "e823010000c1e00201c461e8a9a86affe8828a6affc361c339c87f0a7c108b15" ..
    "047efc03eb0e8b15007efc03eb068b15087efc0329c88b0d107efc0339c87e02" ..
    "89c8f7d939c87d0289c80faf050c7efc0301d0c385c07e188b0d147efc0385c9" ..
    "740e83c1640fafc199b964000000f7f9c30fb74e0681e1ff0f000083f9357410" ..
    "83f934741383f933741683f9327419c38b0d247efc03eb168b0d207efc03eb0e" ..
    "8b0d1c7efc03eb068b0d187efc0383f964740b0fafc199b964000000f7f9c3b9" ..
    "5802000029c183f9647d05b96400000081f9580200007e05b95802000089c8c3" ..
    "89c285d2781652e83c0000005a39c2730b6bc2108b8403d084cc00c3b82c0100" ..
    "00c331c950e81e00000039c173126bd11058398413cc84cc00740a83c101ebe4" ..
    "5883c8ffc389c8c38b836cadcc003d8a0200007605b88a020000c3"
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

local function number(name, v, lo, hi)
    if type(v) ~= "number" or v ~= v or v == math.huge or v == -math.huge then
        return name .. " must be a finite number"
    end
    if v < lo or v > hi then
        return string.format("%s must be between %g and %g", name, lo, hi)
    end
    return nil
end

local function i32_bytes(v)
    if v < 0 then
        v = v + 4294967296
    end
    return u32_bytes(v)
end

local PRESETS = {
    realistic = {
        SCALE = 50000, FULL_YEARS = 2,
        WIN_PTS = 150, DRAW_PTS = 50, LOSS_PTS = -20, GD_MULT = 12, GD_CAP = 4,
        AWAY_BONUS = 15, KO_R16 = 125, KO_QF = 140, KO_SF = 160, KO_FINAL = 200,
        MAX_DELTA = 120,
    },
    volatile = {
        SCALE = 30000, FULL_YEARS = 1,
        WIN_PTS = 150, DRAW_PTS = 40, LOSS_PTS = -40, GD_MULT = 15, GD_CAP = 5,
        AWAY_BONUS = 25, KO_R16 = 130, KO_QF = 150, KO_SF = 180, KO_FINAL = 250,
        MAX_DELTA = 200,
    },
    conservative = {
        SCALE = 80000, FULL_YEARS = 3,
        WIN_PTS = 150, DRAW_PTS = 50, LOSS_PTS = -10, GD_MULT = 8, GD_CAP = 3,
        AWAY_BONUS = 10, KO_R16 = 115, KO_QF = 125, KO_SF = 135, KO_FINAL = 150,
        MAX_DELTA = 60,
    },
    vanilla_plus = {
        SCALE = 50000, FULL_YEARS = 2,
        WIN_PTS = 150, DRAW_PTS = 50, LOSS_PTS = 0, GD_MULT = 10, GD_CAP = 3,
        AWAY_BONUS = 0, KO_R16 = 100, KO_QF = 100, KO_SF = 100, KO_FINAL = 100,
        MAX_DELTA = 0,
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
        }
    end
    return {
        SCALE = SCALE, FULL_YEARS = FULL_YEARS,
        WIN_PTS = WIN_PTS, DRAW_PTS = DRAW_PTS, LOSS_PTS = LOSS_PTS,
        GD_MULT = GD_MULT, GD_CAP = GD_CAP,
        AWAY_BONUS = AWAY_BONUS,
        KO_R16 = KO_R16, KO_QF = KO_QF, KO_SF = KO_SF, KO_FINAL = KO_FINAL,
        MAX_DELTA = MAX_DELTA,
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
    }
    for _, r in ipairs(ranges) do
        local fault = number(r[1], r[2], r[3], r[4])
        if fault then
            return fault
        end
    end
    return nil
end

local function build_image()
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
    local code = unhex(CODE_HEX)
    if #code == 0 then
        return nil
    end
    return block .. code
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
    log("MLRanking: club ranking points move with real results, "
        .. (FORM and "older matches count less, " or "")
        .. "vanilla sorts and bands the levels")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end

    local image = build_image()
    if image == nil then
        log("RESULT: nothing written. The module file is damaged (cave image).")
        return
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

    -- 2. Both cave slots (60 B config + 827 B code) must be empty.
    local cfg_bin = string.sub(image, 1, CODE_OFF)
    local code_bin = string.sub(image, CODE_OFF + 1)
    local room_cfg = memory.read(CAVE, #cfg_bin)
    local room_code = memory.read(CODE_ADDR, #code_bin)
    local empty_cfg = (room_cfg ~= nil and room_cfg == string.rep("\0", #cfg_bin))
    local empty_code = (room_code ~= nil and room_code == string.rep("\0", #code_bin))
    log(string.format("check: %-18s at %08x  %s", "free config", CAVE,
        empty_cfg and "empty" or "NOT EMPTY"))
    log(string.format("check: %-18s at %08x  %s", "free memory", CODE_ADDR,
        empty_code and "empty" or "NOT EMPTY"))
    if not empty_cfg or not empty_code then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write config + code first: nothing jumps to it until the site is patched.
    memory.write(CAVE, cfg_bin)
    memory.write(CODE_ADDR, code_bin)
    if memory.read(CAVE, #cfg_bin) ~= cfg_bin or memory.read(CODE_ADDR, #code_bin) ~= code_bin then
        memory.write(CAVE, string.rep("\0", #cfg_bin))
        memory.write(CODE_ADDR, string.rep("\0", #code_bin))
        log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
        return
    end

    -- 4. Patch the site; on failure write the original call back.
    local rel = CODE_ADDR - (SITE + PATCH_LEN)
    local patch = "\232" .. u32_bytes(rel % 4294967296)
    memory.write(SITE, patch)
    local stuck = (memory.read(SITE, #patch) == patch)
    log(string.format("written: %-16s at %08x  %s", SITE_NAME, SITE, stuck and "ok" or "FAILED"))
    if not stuck then
        memory.write(SITE, expected)
        local restored = (memory.read(SITE, #expected) == expected)
        log("RESULT: a change did not go in. "
            .. (restored and "Site restored. " or "Site restore failed. ")
            .. "Quit the game, remove the module, send this log.")
        return
    end

    local c = resolved_cfg()
    log(string.format(
        "RESULT: installed. MLRanking v2 [%s] active (SCALE=%d, FORM=%s/%dy, "
        .. "W/D/L=%d/%d/%d, GD=%dx%d, away+%d%%, KO=%d/%d/%d/%d%%, clamp=%d).",
        PRESET, c.SCALE, tostring(FORM), c.FULL_YEARS,
        c.WIN_PTS, c.DRAW_PTS, c.LOSS_PTS, c.GD_MULT, c.GD_CAP,
        c.AWAY_BONUS, c.KO_R16, c.KO_QF, c.KO_SF, c.KO_FINAL, c.MAX_DELTA))
end

return m
