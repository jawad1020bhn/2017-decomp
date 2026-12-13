-- MatchRatings.lua, version 3: better player ratings after every played match
-- (Sider Lua module, all game modes - not only Master League).
-- Made for PES2017.exe sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f.
--
-- What it changes, in the running game only (no file is touched):
--   After a played match the game's own rating float at match-player +0x1034 is
--   adjusted by the player's match stats before any consumer sees it:
--
--       new = clamp(old + goals * GOAL_BONUS + assists * ASSIST_BONUS
--                        + shots_on_target * SHOT_BONUS
--                        + completed_through_balls * THROUGH_BONUS
--                        + tackles_won * TACKLE_BONUS
--                        + interceptions * INTERCEPT_BONUS
--                        + clearances * CLEAR_BONUS
--                        + saves * SAVE_BONUS
--                        + dribbles_beaten * DRIBBLE_BONUS
--                        - yellows * YELLOW_PENALTY - reds * RED_PENALTY
--                        - fouls * FOUL_PENALTY
--                        - max(0, inframe_faced - saves) * CONCEDED_PENALTY,
--                   RATING_MIN, RATING_MAX)
--
--   The conceded term is the goalkeeper's goals conceded: in-frame shots
--   faced (stat 0x6e) minus saves (stat 0x6f) counts the on-target shots he
--   did not stop. Only the opposing team's goalkeeper ever accumulates those
--   stats (the shot handler sets him as the stat context), so no position
--   lookup is needed and outfield players are unaffected; own goals are not
--   GK-faced shots and do not count.
--
--   The vanilla rating stays the base: fcn_03063366 still computes it from the
--   match contributions, the module only adds the stat delta on top. All the
--   weights, the clamp and the master switch are settings at the top of this file.
--
-- How it is done (addresses all from the decompiled source, see ratings_cave.py):
--   * The match scene task fcn_02bfba7c runs the after-match state machine
--     fcn_03056e2d, which calls fcn_03064aa1 twice per match:
--         0x03056f30  phase 1 -> 2 (the main after-match sequence; the call is the
--                     e8 at 0x03056f33)
--         0x03057012  phase 0, gated by state != 0x37 and +0x14 == 2 (the call is
--                     the e8 at 0x03057015)
--     Both sites begin "57 89 f1 e8 .. .. .. .." (push edi; mov ecx, esi;
--     call fcn_03064aa1). Only the 5-byte call is rewritten, to call the cave
--     in the unused run of zeros in .trace at 0x03fc9460 (32 bytes after the
--     budget keys of MLMoney.lua, which end at 0x03fc943f; the cave ends at
--     0x03fc9711, clear of SeasonAwards.lua's cave at 0x03fc9780). The opcode
--     stays e8; only rel32 changes.
--   * The cave runs the original fcn_03064aa1 first - with the argument the
--     site already pushed - so the vanilla rating is written fresh on every
--     invocation and the adjustment never compounds even though the game calls
--     the function twice. Then, for team 0/1 x slot 0..31 of the match player
--     objects (player = match_state + 0x3804 + team * 0x28e30 + slot * 0x12b0,
--     match_state = [this + 0xa240] + 0x317fc), skipping the non-players
--     (+0xfec == -1), it reads the stat counts with the game's own getter
--     fcn_02f7daa0(stat, kind 5) and writes the clamped result back.
--   * Stat ids on the match player object (player + 8 + id * 0x24). Each id is
--     confirmed twice: by the {name, handler} table at 0x01f25c38 where every
--     handler pushes its id (CardYellow pushes 0x2d, GKSave pushes 0x6f, ...),
--     and by the fcn_02f7db4f(id, period, 1) increments in the match event
--     handlers:
--         0x00 goals        fcn_03060c98 (goal event), summary byte +8,
--                           stats screen column 0
--         0x04 assists      the same goal event, summary byte +9, column 3
--         0x09 on target    StatsPlayerShootSuccess: shot handler fcn_0306147b
--                           (flag +0x4b) and the goal handler
--         0x12 throughs     StatsPlayerPassThrouhSuccess: pass handler
--                           fcn_03061c18 counts 0x11 always, 0x12 on target
--         0x26 tackles      StatsPlayerTackleSuccess: fcn_0305ecb3 counts the
--                           total 0x25 always, 0x26 on success
--         0x3e cuts         StatsPlayerCutPass (passes cut = interceptions):
--                           fcn_03061f76, next to the attempt counter 0x3d
--         0x2a clearances   StatsPlayerClear: fcn_0305ec53
--         0x6e in frame     StatsPlayerGKInframeShootFaced: the goalkeeper
--                           branch of the shot handler, flag +0x4c; only the
--                           opposing team's keeper is the stat context
--         0x6f saves        StatsPlayerGKSave: the same branch, flag +0x4d;
--                           with 0x6e it gives the conceded count
--         0x36 dribbles     StatsPlayerDribbleSuccess: fcn_0305eb0b counts
--                           the total 0x35 and 0x36 on success
--         0x2d yellow       booking handlers fcn_0306457f/fcn_030624bb,
--                           2-bit summary field in fcn_03704b6f
--         0x2e red          the same handlers, 1-bit summary field
--         0x2b fouls        StatsPlayerFoul: fcn_030624bb, before the cards
--     The stats screen fcn_032153c6 reads the same ids back for its columns,
--     which is the second confirmation. Cross completions (0x16) were left
--     out: the name table has the stat, but no handler ever increments it.
--   * Consumers of +0x1034 are unchanged: after_matches_2 (fcn_036101d9 ->
--     fcn_03705515 -> fcn_03704b6f) stores round(+0x1034 * 10) clamped to 100
--     into the per-player summary bits 7..13, and the ML staff report
--     fcn_03633dc9 sums it the same way.
--   * Simulated matches are not touched: Skip Match and AI-vs-AI keep using
--     fcn_03708cc4, which MLSimMatch.lua owns. This hook lives in the played
--     match scene and runs for every mode that plays a match (exhibition,
--     Master League, cups, leagues, ...).
--
-- The module first checks that the game holds the expected code at both sites
-- and that the cave is empty. If anything differs, it writes nothing and logs
-- why in sider.log; a failed site write restores the sites already changed.
--
-- Install: copy this file into the "modules" folder next to sider.exe and add
--     lua.module = "MatchRatings.lua"
-- to sider.ini (in any order relative to the other modules).
--
-- Uses only: log, memory.read, memory.write, string, table, math, ipairs,
-- tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

-- Set to false to run all safety checks and log without writing anything to memory.
local WRITE = true

-- Master switch: false leaves every played match exactly as the game rates it.
local RATINGS = true

-- Rating points added per goal and per assist (0.0 to 3.0).
local GOAL_BONUS = 0.6
local ASSIST_BONUS = 0.4

-- Rating points added per shot on target, per completed through ball
-- (the module's chance-creation count) and per tackle won (0.0 to 3.0 each).
local SHOT_BONUS = 0.2
local THROUGH_BONUS = 0.15
local TACKLE_BONUS = 0.15

-- Rating points added per interception (passes cut), per clearance, per save
-- and per dribble beaten (0.0 to 3.0 each).
local INTERCEPT_BONUS = 0.1
local CLEAR_BONUS = 0.05
local SAVE_BONUS = 0.1
local DRIBBLE_BONUS = 0.05

-- Rating points subtracted per yellow and per red card (0.0 to 3.0 / 0.0 to 5.0).
local YELLOW_PENALTY = 0.3
local RED_PENALTY = 1.0

-- Rating points subtracted per foul committed (0.0 to 3.0).
local FOUL_PENALTY = 0.1

-- Rating points subtracted per goal conceded by a goalkeeper (on-target
-- shots faced and not saved; 0.0 to 3.0).
local CONCEDED_PENALTY = 0.5

-- Clamp of the adjusted rating; the game's own scale is 0.0 to 10.0 and the
-- summary writer clamps round(rating * 10) to 100 anyway (0.0 <= MIN < MAX <= 10.0).
local RATING_MIN = 0.0
local RATING_MAX = 10.0

-- ======================= end of settings =========================

local CAVE = 0x03fc9460            -- .trace run of zeros, 32 bytes after MLMoney.lua's keys
local DATA_SIZE = 0x50
local CODE_OFF = 0x50

-- push edi; mov ecx, esi; call fcn_03064aa1  ->  the same push/mov, call the cave.
-- The address is where the 8-byte pattern starts; the call is at address + 3 and
-- the cave sits at (CAVE + CODE_OFF) - (address + 8) from its return address.
local SITES = {
    { "after-match 1", 0x03056f30, "5789f1e869db0000" },
    { "after-match 2", 0x03057012, "5789f1e887da0000" },
}

-- The cave code, generated by ratings_cave.py (test_ratings.py checks that it
-- matches ratings_cave.assemble() byte for byte).
local CODE_HEX =
    "8f056094fc03890d6494fc03e8e0b509ff609ca16494fc038b8040a2000085c0" ..
    "0f843302000005fc170300a36894fc0331db89d869c0308e020003056894fc03" ..
    "a36c94fc0331f689f069c0b012000003056c94fc03050438000080b8ec0f0000" ..
    "ff0f84de010000a37094fc030f57d26a056a0089c1e87645fbfef30f2ac8f30f" ..
    "590d7494fc03f30f58d16a056a048b0d7094fc03e85745fbfef30f2ac8f30f59" ..
    "0d7894fc03f30f58d16a056a098b0d7094fc03e83845fbfef30f2ac8f30f590d" ..
    "7c94fc03f30f58d16a056a128b0d7094fc03e81945fbfef30f2ac8f30f590d80" ..
    "94fc03f30f58d16a056a268b0d7094fc03e8fa44fbfef30f2ac8f30f590d8494" ..
    "fc03f30f58d16a056a3e8b0d7094fc03e8db44fbfef30f2ac8f30f590d8894fc" ..
    "03f30f58d16a056a2a8b0d7094fc03e8bc44fbfef30f2ac8f30f590d8c94fc03" ..
    "f30f58d16a056a6f8b0d7094fc03e89d44fbfef30f2ac8f30f590d9094fc03f3" ..
    "0f58d16a056a368b0d7094fc03e87e44fbfef30f2ac8f30f590d9494fc03f30f" ..
    "58d16a056a2d8b0d7094fc03e85f44fbfef30f2ac8f30f590d9894fc03f30f5c" ..
    "d16a056a2e8b0d7094fc03e84044fbfef30f2ac8f30f590d9c94fc03f30f5cd1" ..
    "6a056a2b8b0d7094fc03e82144fbfef30f2ac8f30f590da094fc03f30f5cd16a" ..
    "056a6e8b0d7094fc03e80244fbfef30f2ac86a056a6f8b0d7094fc03e8ef43fb" ..
    "fef30f2ac0f30f5cc80f57c0f30f5fc8f30f590da494fc03f30f5cd1a17094fc" ..
    "03f30f108034100000f30f58c2f30f5f05a894fc03f30f5d05ac94fc03f30f11" ..
    "80341000004683fe200f8cf8fdffff4383fb020f8cd9fdffff9d61ff256094fc" ..
    "03"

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

-- Little-endian binary32 of a finite number (settings are validated first).
local function f32_bytes(v)
    if v == 0 then
        return "\0\0\0\0"
    end
    local sign = 0
    if v < 0 then
        sign = 1
        v = -v
    end
    local m, e = math.frexp(v)          -- v = m * 2^e with 0.5 <= m < 1
    e = e - 1                           -- v = (m * 2) * 2^e with 1 <= m*2 < 2
    local biased = e + 127
    if biased < 1 or biased > 254 then
        return nil
    end
    local frac = math.floor((m * 2 - 1) * 8388608 + 0.5)
    if frac >= 8388608 then
        frac = 0
        biased = biased + 1
        if biased > 254 then
            return nil
        end
    end
    local bits = sign * 2147483648 + biased * 8388608 + frac
    return u32_bytes(bits)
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

local function settings_fault()
    if type(RATINGS) ~= "boolean" then
        return "RATINGS must be true or false"
    end
    local fault = number("GOAL_BONUS", GOAL_BONUS, 0, 3)
        or number("ASSIST_BONUS", ASSIST_BONUS, 0, 3)
        or number("SHOT_BONUS", SHOT_BONUS, 0, 3)
        or number("THROUGH_BONUS", THROUGH_BONUS, 0, 3)
        or number("TACKLE_BONUS", TACKLE_BONUS, 0, 3)
        or number("INTERCEPT_BONUS", INTERCEPT_BONUS, 0, 3)
        or number("CLEAR_BONUS", CLEAR_BONUS, 0, 3)
        or number("SAVE_BONUS", SAVE_BONUS, 0, 3)
        or number("DRIBBLE_BONUS", DRIBBLE_BONUS, 0, 3)
        or number("YELLOW_PENALTY", YELLOW_PENALTY, 0, 3)
        or number("RED_PENALTY", RED_PENALTY, 0, 5)
        or number("FOUL_PENALTY", FOUL_PENALTY, 0, 3)
        or number("CONCEDED_PENALTY", CONCEDED_PENALTY, 0, 3)
        or number("RATING_MIN", RATING_MIN, 0, 10)
        or number("RATING_MAX", RATING_MAX, 0, 10)
    if fault then
        return fault
    end
    if RATING_MIN >= RATING_MAX then
        return "RATING_MIN must be below RATING_MAX"
    end
    return nil
end

local function build_image()
    -- The config floats, in ratings_cave.SETTINGS order: the nine bonuses,
    -- the card and foul penalties, the conceded penalty and the clamp bounds.
    local parts = {
        f32_bytes(GOAL_BONUS),
        f32_bytes(ASSIST_BONUS),
        f32_bytes(SHOT_BONUS),
        f32_bytes(THROUGH_BONUS),
        f32_bytes(TACKLE_BONUS),
        f32_bytes(INTERCEPT_BONUS),
        f32_bytes(CLEAR_BONUS),
        f32_bytes(SAVE_BONUS),
        f32_bytes(DRIBBLE_BONUS),
        f32_bytes(YELLOW_PENALTY),
        f32_bytes(RED_PENALTY),
        f32_bytes(FOUL_PENALTY),
        f32_bytes(CONCEDED_PENALTY),
        f32_bytes(RATING_MIN),
        f32_bytes(RATING_MAX),
    }
    for i = 1, 15 do
        if not parts[i] then
            return nil
        end
    end
    local config = table.concat(parts)
    -- 0x00..0x13: the five dwords the cave fills in at run time, then the
    -- config floats at 0x14, padded to DATA_SIZE; the code follows.
    local block = string.rep("\0", 0x14) .. config
    block = block .. string.rep("\0", DATA_SIZE - #block)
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
    log("MatchRatings 3: played-match ratings from goals, assists, cards, GK goals conceded and match stats (all modes)")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end
    if not RATINGS then
        log("RESULT: nothing written. RATINGS = false: played matches are rated as in the game.")
        return
    end

    local image = build_image()
    if image == nil then
        log("RESULT: nothing written. The module file is damaged (cave image).")
        return
    end

    -- 1. The two call sites must still be the game's own "call fcn_03064aa1".
    local good = true
    for _, s in ipairs(SITES) do
        local expected = unhex(s[3])
        local ok, got = check_bytes(s[1], s[2], expected)
        if not ok then
            if got ~= nil and string.sub(hex(got), 1, 8) == "5789f1e8"
                and got ~= expected then
                log("RESULT: nothing written. The after-match hooks are already modified "
                    .. "(another rating module or MatchRatings.lua listed twice in sider.ini).")
                return
            end
            good = false
        end
    end

    -- 2. The cave must be empty.
    local room = memory.read(CAVE, #image)
    local empty = (room ~= nil and room == string.rep("\0", #image))
    log(string.format("check: %-18s at %08x  %s", "free memory", CAVE,
        empty and "empty" or "NOT EMPTY"))
    if not empty then
        good = false
    end
    if not good then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write the cave first: nothing jumps to it until the sites are patched.
    memory.write(CAVE, image)
    if memory.read(CAVE, #image) ~= image then
        log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
        return
    end

    -- 4. Patch the two sites; a failure writes the original bytes back over
    -- every site from the failed one to the first (the failed write itself may
    -- have gone in damaged).
    for i, s in ipairs(SITES) do
        local rel = (CAVE + CODE_OFF) - (s[2] + 8)
        local new = string.sub(unhex(s[3]), 1, 3) .. "\232" .. u32_bytes(rel % 4294967296)
        memory.write(s[2], new)
        local stuck = (memory.read(s[2], #new) == new)
        log(string.format("written: %-16s at %08x  %s", s[1], s[2], stuck and "ok" or "FAILED"))
        if not stuck then
            local restored = true
            for j = i, 1, -1 do
                local old = unhex(SITES[j][3])
                memory.write(SITES[j][2], old)
                if memory.read(SITES[j][2], #old) ~= old then
                    restored = false
                end
            end
            log("RESULT: a change did not go in. "
                .. (restored and "Hooks restored. " or "Hook restore failed. ")
                .. "Quit the game, remove the module, send this log.")
            return
        end
    end

    log(string.format(
        "RESULT: installed. Played-match ratings: goals %+.2f, assists %+.2f, "
        .. "on target %+.2f, through %+.2f, tackle %+.2f, intercept %+.2f, "
        .. "clear %+.2f, save %+.2f, dribble %+.2f, foul %+.2f, "
        .. "conceded %+.2f, yellow %+.2f, red %+.2f, clamp %.1f-%.1f.",
        GOAL_BONUS, ASSIST_BONUS, SHOT_BONUS, THROUGH_BONUS, TACKLE_BONUS,
        INTERCEPT_BONUS, CLEAR_BONUS, SAVE_BONUS, DRIBBLE_BONUS, -FOUL_PENALTY,
        -CONCEDED_PENALTY, -YELLOW_PENALTY, -RED_PENALTY, RATING_MIN, RATING_MAX))
end

return m
