-- SeasonAwards.lua: the season awards follow real performance (Sider Lua module).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
--
-- What it changes, in the running game only (no file is touched):
--   The World/UEFA/CONMEBOL/AFC player-of-the-year decision gains the user
--   club's whole squad as candidates. Every added candidate is scored exactly
--   the way the game scores its nominees - mean per-match rating (the rating
--   field at bits 7..13 of the season match table's player slots, the same
--   value round(+0x1034 * 10) writes after each match, so MatchRatings' better
--   ratings feed the award too) over the same match window - the merged list
--   is re-sorted with the game's own sorter, and vanilla stages the top three,
--   promotes the winner and posts the news exactly as it would have.
--   With AWARDS = false the hook runs nothing and the game decides alone.
--
-- How it is done (the full decision chain and every address are written up in
-- awards_cave.py; all of it read from the decompiled source):
--   * The day-end award events run SpecialTitleSet*::slot1 (World fcn_0366a602,
--     UEFA+CONMEBOL fcn_0366d213, AFC fcn_0366c735), which nominate competition
--     leaders, score them by mean match rating, sort the vector with
--     fcn_03667182 and call fcn_03669c92. That function - all five call sites,
--     four player-award classes - is the one hook: its first five bytes
--     (55 89 E5 83 EC) become a jmp to the cave in the unused run of zeros in
--     .trace at 0x03fc9780 (after MatchRatings.lua's cave, which ends at
--     0x03fc9774, before the function at 0x03fc9da0).
--   * The cave reads the vector argument ([esp+4], this in ecx), and only for
--     the player-award vtables (0x02101130 World, 0x02101088 UEFA,
--     0x021010c0 CONMEBOL, 0x021010f8 AFC) it resolves the user club with the
--     game's own fcn_03822835 (ecx = mode), walks the squad at club+0xf8, and
--     for each member not already a candidate scans the season match table
--     (mode+0x6f154c, stride 0x24c, 9000 entries; same bit30/kind/date gates
--     as the step) for his appearances and rating sum. Members with at least
--     MIN_MATCHES matches are appended as {season, player, score, -1} with
--     score = ROUND(mean rating * factor), the vector is re-sorted with
--     fcn_03667182, and control returns into vanilla at 0x03669c98 with the
--     original stack frame - vanilla stages, promotes and announces the top
--     three itself.
--   * The Coach award (vtable 0x02101168) and every other caller pass straight
--     through; when nothing is added the sorter is not even called.
--
-- The module first checks that the game holds the expected code at the site
-- and that the cave is empty. If anything differs, it writes nothing and logs
-- why in sider.log; a failed site write restores the original bytes.
--
-- Install: copy this file into the "modules" folder next to sider.exe and add
--     lua.module = "SeasonAwards.lua"
-- to sider.ini (in any order relative to the other modules).
--
-- Uses only: log, memory.read, memory.write, string, table, math, ipairs,
-- tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

-- Set to false to run all safety checks and log without writing anything to memory.
local WRITE = true

-- Master switch: false leaves every award decision exactly as the game runs it.
local AWARDS = true

-- Preset selector:
--   "balanced"    -> Ballon d'Or blend: rating + G/A + durability - cards (default)
--   "vanilla"     -> pure mean match rating (both v1 bugs fixed)
--   "attackers"   -> goals and assists rewarded more strongly
--   "consistency" -> favors durability, high minutes, and clean discipline
--   "custom"      -> use the exact numbers below
local PRESET = "balanced"

-- Which confederation awards get your squad added as candidates:
local AWARD_WORLD = true
local AWARD_UEFA = true
local AWARD_CONMEBOL = true
local AWARD_AFC = true

-- Eligibility filters (0 to 9000 matches; 0 to 120 minutes per match).
local MIN_MATCHES = 5
local MIN_MINUTES = 15

-- Scoring adjustments (in TENTHS of a rating point, then divided by 10):
--   e.g. GOAL_BONUS = 3 means 20 goals adds +6.0 on the 0..100 award scale.
local GOAL_BONUS = 3          -- tenths per goal (0..50)
local ASSIST_BONUS = 2        -- tenths per assist (0..50)
local APP_BONUS = 1           -- tenths per 5 appearances (0..20; helps DF/GK compete)
local YELLOW_PEN = 1          -- tenths subtracted per yellow card (0..30)
local RED_PEN = 5             -- tenths subtracted per red card (0..50)
local MAX_BONUS = 12          -- clamp net adjustment to [-MAX_BONUS, +MAX_BONUS] (0..50)
local MAX_SCORE = 110         -- upper score clamp before vanilla global factor (50..150)

-- ======================= end of settings =========================

local CAVE = 0x03fc9780            -- .trace run of zeros, after MatchRatings.lua's cave
local DATA_SIZE = 0x90
local CODE_OFF = 0x90

-- fcn_03669c92 begins "55 89 E5 83 EC 1C" (push ebp; mov ebp, esp; sub esp, 0x1c).
-- The first five bytes become "e9 rel32" (jmp cave); the cave replays them and
-- jumps to 0x03669c98, so vanilla continues with its own frame and arguments.
local SITE_NAME = "award stager"
local SITE = 0x03669c92
local SITE_BYTES = "5589e583ec1c"
local PATCH_LEN = 5
local CALL_TARGET = 0x03669c98

-- The cave code, generated by awards_cave.py (test_awards.py checks that it
-- matches awards_cave.assemble() byte for byte).
local CODE_HEX =
    "833dcc97fc03000f84bb0400008b442404a38097fc03890d8497fc03609c8b358097fc038b068b560439c20f829504000029c2f7c20f0000000f8587040000c1" ..
    "ea0483fa400f877b040000e8852885ff8b5830891d8897fc03c705bc97fc0300000000a18497fc038b008b0dd497fc033d30111002750df7c1010000007544e9" ..
    "420400003d88101002750df7c1020000007530e92e0400003dc0101002750df7c104000000751ce91a0400003df81010020f850f040000f7c1080000000f8403" ..
    "0400008b832ca5e40050ffb328a5e40089d9e84e8f85ff85c00f84e7030000a38c97fc03f780b4000000000000800f84d20300008b9028030000c1ea0983e27f" ..
    "85d20f84be03000089159097fc038d059497fc0350e8274b8eff83c404c7059897fc030c0000008d059897fc03506a0089d9e869df85ffc705b097fc03000080" ..
    "3f833d9897fc0304730aa1bceb4f02a3b097fc03c705c097fc0300000000a1c097fc033b059097fc030f8343030000833dbc97fc031f0f83360300006bc00803" ..
    "058c97fc0305f80000008b088b500485d20f8410030000890d9c97fc038915a097fc038915a097fc038b358097fc038b368b1d8097fc038b5b0439de731da19c" ..
    "97fc03663906750ea1a097fc033946040f84d102000083c610ebdfc705a497fc0300000000c705a897fc0300000000c705f897fc0300000000c705fc97fc0300" ..
    "000000c7050098fc0300000000c7050498fc0300000000c705c497fc0300000000a1c497fc033d282300000f835201000069c04c02000003058897fc03054c15" ..
    "6f00a3c897fc03f74004000000400f84240100000fb7480451e88bb08dff83c40485c00f850f010000a1c897fc030fb6480a83f9080f82fd00000083f90c0f87" ..
    "f40000008b5008a19497fc0389c181e1ffff000089d381e3ffff00006639d977240f82d100000089c1c1e91089d3c1eb1038d977100f82bd00000038fd77060f" ..
    "82b3000000a1c897fc038b4008a3b897fc038d05b897fc03508d0d9497fc0351e8f5c116ff83c4083d6d0100000f83850000008d059c97fc03508b0dc897fc03" ..
    "e8d03d2dff84c0746f8d059c97fc03508b0dc897fc03e8e53c2dff85c07459a30898fc038b480c89ca83e27f3b15d897fc03724489cac1ea0783e27f0115a497" ..
    "fc030fb650080115f897fc030fb650090115fc97fc0389cac1ea1283e20101150498fc0389cac1ea1383e20301150098fc03ff05a897fc03ff05c497fc03e99e" ..
    "feffffa1a897fc033b05d097fc030f8213010000f30f2a05a497fc03f30f2a0da897fc03f30f5ec1f30f5805b497fc03f30f2cd8a1f897fc030faf05dc97fc03" ..
    "8b0dfc97fc030faf0de097fc0301c889c7a1a897fc0331d2b905000000f7f10faf05e497fc0301c7a10098fc030faf05e897fc0329c7a10498fc030faf05ec97" ..
    "fc0329c789f899b90a000000f7f98b0df097fc0339c87e0289c8f7d939c87d0289c801c385db790231db3b1df497fc037e068b1df497fc03f30f2ac3f30f5905" ..
    "b097fc03f30f5805b497fc03f30f2cc0a3ac97fc038b358097fc038b46043b460872198b0e29c8c1f804405089f1e880d632008b358097fc038b46048b0d9c97" ..
    "fc0389088b15a097fc038950048b15ac97fc03895008c7400cffffffff83460410ff05bc97fc03ff05c097fc03e9acfcffff833dbc97fc0300740bff358097fc" ..
    "03e8acd469ff9d615589e583ec1ce9b5ff69ff"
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

local PRESETS = {
    balanced = {
        MIN_MINUTES = 15, GOAL_BONUS = 3, ASSIST_BONUS = 2, APP_BONUS = 1,
        YELLOW_PEN = 1, RED_PEN = 5, MAX_BONUS = 12, MAX_SCORE = 110,
    },
    vanilla = {
        MIN_MINUTES = 0, GOAL_BONUS = 0, ASSIST_BONUS = 0, APP_BONUS = 0,
        YELLOW_PEN = 0, RED_PEN = 0, MAX_BONUS = 0, MAX_SCORE = 100,
    },
    attackers = {
        MIN_MINUTES = 15, GOAL_BONUS = 5, ASSIST_BONUS = 3, APP_BONUS = 0,
        YELLOW_PEN = 1, RED_PEN = 6, MAX_BONUS = 20, MAX_SCORE = 120,
    },
    consistency = {
        MIN_MINUTES = 30, GOAL_BONUS = 1, ASSIST_BONUS = 1, APP_BONUS = 3,
        YELLOW_PEN = 2, RED_PEN = 8, MAX_BONUS = 12, MAX_SCORE = 110,
    },
}

local function resolved_cfg()
    local p = PRESETS[PRESET]
    if p then
        return {
            MIN_MATCHES = MIN_MATCHES,
            MIN_MINUTES = p.MIN_MINUTES,
            GOAL_BONUS = p.GOAL_BONUS,
            ASSIST_BONUS = p.ASSIST_BONUS,
            APP_BONUS = p.APP_BONUS,
            YELLOW_PEN = p.YELLOW_PEN,
            RED_PEN = p.RED_PEN,
            MAX_BONUS = p.MAX_BONUS,
            MAX_SCORE = p.MAX_SCORE,
        }
    end
    return {
        MIN_MATCHES = MIN_MATCHES,
        MIN_MINUTES = MIN_MINUTES,
        GOAL_BONUS = GOAL_BONUS,
        ASSIST_BONUS = ASSIST_BONUS,
        APP_BONUS = APP_BONUS,
        YELLOW_PEN = YELLOW_PEN,
        RED_PEN = RED_PEN,
        MAX_BONUS = MAX_BONUS,
        MAX_SCORE = MAX_SCORE,
    }
end

local function award_flags()
    local f = 0
    if AWARD_WORLD then f = f + 0x01 end
    if AWARD_UEFA then f = f + 0x02 end
    if AWARD_CONMEBOL then f = f + 0x04 end
    if AWARD_AFC then f = f + 0x08 end
    return f
end

local function settings_fault()
    if PRESET ~= "custom" and not PRESETS[PRESET] then
        return "PRESET must be balanced, vanilla, attackers, consistency, or custom"
    end
    local bools = {
        { "WRITE", WRITE },
        { "AWARDS", AWARDS },
        { "AWARD_WORLD", AWARD_WORLD },
        { "AWARD_UEFA", AWARD_UEFA },
        { "AWARD_CONMEBOL", AWARD_CONMEBOL },
        { "AWARD_AFC", AWARD_AFC },
    }
    for _, item in ipairs(bools) do
        if type(item[2]) ~= "boolean" then
            return item[1] .. " must be true or false"
        end
    end
    local ranges = {
        { "MIN_MATCHES", MIN_MATCHES, 0, 9000 },
        { "MIN_MINUTES", MIN_MINUTES, 0, 120 },
        { "GOAL_BONUS", GOAL_BONUS, 0, 50 },
        { "ASSIST_BONUS", ASSIST_BONUS, 0, 50 },
        { "APP_BONUS", APP_BONUS, 0, 20 },
        { "YELLOW_PEN", YELLOW_PEN, 0, 30 },
        { "RED_PEN", RED_PEN, 0, 50 },
        { "MAX_BONUS", MAX_BONUS, 0, 50 },
        { "MAX_SCORE", MAX_SCORE, 50, 150 },
    }
    for _, r in ipairs(ranges) do
        local fault = number(r[1], r[2], r[3], r[4])
        if fault then
            return fault
        end
    end
    return nil
end

local function put_u32(block, off, val)
    return string.sub(block, 1, off) .. u32_bytes(val) .. string.sub(block, off + 5)
end

local function build_image()
    -- 0x00..0x4b: scratch dwords (0x34 = 0.5f); 0x4c..0x77: settings; 0x78..0x8f: scratch; code @ 0x90.
    local c = resolved_cfg()
    local block = string.rep("\0", DATA_SIZE)
    block = put_u32(block, 0x34, 0x3f000000)
    block = put_u32(block, 0x4c, AWARDS and 1 or 0)
    block = put_u32(block, 0x50, c.MIN_MATCHES)
    block = put_u32(block, 0x54, award_flags())
    block = put_u32(block, 0x58, c.MIN_MINUTES)
    block = put_u32(block, 0x5c, c.GOAL_BONUS)
    block = put_u32(block, 0x60, c.ASSIST_BONUS)
    block = put_u32(block, 0x64, c.APP_BONUS)
    block = put_u32(block, 0x68, c.YELLOW_PEN)
    block = put_u32(block, 0x6c, c.RED_PEN)
    block = put_u32(block, 0x70, c.MAX_BONUS)
    block = put_u32(block, 0x74, c.MAX_SCORE)
    local code = unhex(CODE_HEX)
    local out = block .. code
    if #block ~= DATA_SIZE or #out ~= DATA_SIZE + #code then
        return nil
    end
    return out
end

local function check_bytes(name, addr, expected)
    local got = memory.read(addr, #expected)
    local same = (got ~= nil and got == expected)
    log(string.format("check: %-18s at %08x  %s", name, addr,
        same and "as expected" or ("DIFFERENT: " .. (got and hex(got) or "not readable"))))
    return same, got
end

function m.init(ctx)
    log("SeasonAwards: the year awards decide on mean match rating over the user squad too")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end
    if not AWARDS then
        log("RESULT: nothing written. AWARDS = false: the game decides every award alone.")
        return
    end

    local image = build_image()
    if image == nil then
        log("RESULT: nothing written. The module file is damaged (cave image).")
        return
    end

    -- 1. The site must still be the game's own fcn_03669c92 prologue.
    local expected = unhex(SITE_BYTES)
    local ok, got = check_bytes(SITE_NAME, SITE, expected)
    if not ok then
        if got ~= nil and string.sub(hex(got), 1, 2) == "e9" then
            log("RESULT: nothing written. The award hook is already modified "
                .. "(another awards module or SeasonAwards.lua listed twice in sider.ini).")
            return
        end
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    -- 2. The cave must be empty.
    local room = memory.read(CAVE, #image)
    local empty = (room ~= nil and room == string.rep("\0", #image))
    log(string.format("check: %-18s at %08x  %s", "free memory", CAVE,
        empty and "empty" or "NOT EMPTY"))
    if not empty then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write the cave first: nothing jumps to it until the site is patched.
    memory.write(CAVE, image)
    if memory.read(CAVE, #image) ~= image then
        log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
        return
    end

    -- 4. Patch the site; on failure write the original prologue back.
    local rel = (CAVE + CODE_OFF) - (SITE + PATCH_LEN)
    local patch = "\233" .. u32_bytes(rel % 4294967296)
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
        "RESULT: installed. SeasonAwards v2 [%s] active (flags 0x%02x, min %d apps/%d min, "
        .. "G+%d A+%d App+%d YC-%d RC-%d, bonus cap %d, max score %d).",
        PRESET, award_flags(), c.MIN_MATCHES, c.MIN_MINUTES,
        c.GOAL_BONUS, c.ASSIST_BONUS, c.APP_BONUS,
        c.YELLOW_PEN, c.RED_PEN, c.MAX_BONUS, c.MAX_SCORE))
end

return m
