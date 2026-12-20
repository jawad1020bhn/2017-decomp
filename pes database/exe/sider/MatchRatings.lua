-- MatchRatings.lua, version 4: realistic player ratings after every played match
-- (Sider Lua module, all game modes - not only Master League).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
--
-- What it changes, in the running game only (no file is touched):
--   After a played match the game's own rating float at match-player +0x1034 is
--   adjusted using verified match stats, pass accuracy, team result, clean sheet,
--   goals conceded and a smooth soft cap so 10/10 takes a truly historic game:
--
--     non_pk_goals = max(0, goals(0x00) - pk_goals(0x03))
--     sot_no_goal  = max(0, on_target(0x09) - goals(0x00))   (no double-count)
--     shots_miss   = max(0, shots(0x05) - on_target(0x09))
--     pk_miss      = max(0, pk_shots(0x0c) - pk_goals(0x03))
--     through_miss = max(0, through_att(0x11) - through_ok(0x12))
--     long_miss    = max(0, long_att(0x13) - long_ok(0x14))
--     dribble_fail = max(0, dribble_att(0x35) - dribble_ok(0x36))
--     tackle_fail  = max(0, tackle_att(0x25) - tackle_ok(0x26))
--     gk_conceded  = max(0, inframe_faced(0x6e) - saves(0x6f))
--
--     delta = non_pk_goals * GOAL_BONUS + pk_goals * PK_GOAL_BONUS
--           + assists * ASSIST_BONUS
--           + sot_no_goal * SHOT_BONUS - shots_miss * SHOT_MISS_PENALTY
--           - pk_miss * PK_MISS_PENALTY - own_goals * OWN_GOAL_PENALTY
--           - offsides * OFFSIDE_PENALTY
--           + through_ok * THROUGH_BONUS - through_miss * THROUGH_MISS_PENALTY
--           + long_ok * LONG_PASS_BONUS - long_miss * LONG_PASS_MISS_PENALTY
--           + dribble_ok * DRIBBLE_BONUS - dribble_fail * DRIBBLE_FAIL_PENALTY
--           + tackle_ok * TACKLE_BONUS - tackle_fail * TACKLE_FAIL_PENALTY
--           + intercepts * INTERCEPT_BONUS + clears * CLEAR_BONUS
--           - fouls * FOUL_PENALTY - yellows * YELLOW_PENALTY - reds * RED_PENALTY
--           + saves * SAVE_BONUS + saves_box * SAVE_BOX_BONUS
--           - gk_conceded * CONCEDED_PENALTY
--           + clamp((pass_ok/pass_att - PASS_ACC_BASELINE) * PASS_ACC_WEIGHT, -0.45, +0.30)  [if >= 10 passes]
--           + WIN_BONUS / -LOSS_PENALTY + GK/DF clean sheet - DF conceded (2+)             [if >= 45 min]
--
--     raw = old + delta
--     if SOFT_CAP_K > 0 and raw > SOFT_CAP_START and RATING_MAX > SOFT_CAP_START:
--         excess = raw - SOFT_CAP_START
--         raw = SOFT_CAP_START + (RATING_MAX - SOFT_CAP_START) * excess / (excess + SOFT_CAP_K)
--     new = clamp(raw, RATING_MIN, RATING_MAX)
--
--   Players who did not play (+0xfec == 0xff) or played under 5 minutes
--   (+0xfed - +0xfec < 5) are skipped so vanilla's 0.0 ("no rating") stays 0.0.
--   With the defaults (SOFT_CAP_START = 8.0, SOFT_CAP_K = 2.0, RATING_MIN = 3.0),
--   ordinary games sit near 6.0-7.0, strong games 7.5-8.5, braces/hat-tricks
--   ~8.6-9.3, and bad/red-card games drop to 3.0-4.8 instead of inflating to 10.0.
--   Set SOFT_CAP_K = 0 to disable the soft cap and use pure linear clamping.
--
-- How it is done (addresses all from the decompiled source, see ratings_cave.py):
--   * fcn_03056e2d calls fcn_03064aa1 twice per match:
--         0x03056f30  phase 1 -> 2 (e8 at 0x03056f33)
--         0x03057012  phase 0, state != 0x37 and +0x14 == 2 (e8 at 0x03057015)
--     Both sites begin "57 89 f1 e8 .. .. .. ..". Only the 5-byte call is
--     rewritten to jump into the cave at 0x02598400 in the 4.1 MB zero tail of
--     .code (after MLRanking 0x02597400, MLNews 0x02597700 and NoFoulReplay
--     0x02598300; ends at 0x02598943).
--   * The cave calls the original fcn_03064aa1 first so vanilla writes +0x1034
--     fresh on every invocation and the adjustment never compounds.
--   * All stat ids are confirmed twice: handler table at 0x01f25c38 and event
--     handlers in 030.c (raw asm for 0x01 own goal at 0x0306108f). Team score
--     uses fcn_02f7c85b(5) and played position uses fcn_02f7dbaf() (0=GK,
--     1..3=DF, 4..12=MF/FW, 13=unknown). Cross completions (0x16) are omitted
--     because PES2017's pass handler never increments 0x16.
--   * Simulated matches are not touched (MLSimMatch.lua owns fcn_03708cc4).
--
-- The module first checks that both sites hold the expected code and that the
-- cave is empty. If anything differs it writes nothing and logs why; a failed
-- site write restores every site already changed.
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

-- Scoring & attacking (0.0 to 3.0; PK miss / own goal 0.0 to 5.0).
-- Open-play/FK goals and non-goal shots on target are separated so goals are
-- not double-counted as shots on target.
local GOAL_BONUS = 0.45             -- per open-play / FK goal
local PK_GOAL_BONUS = 0.25          -- per in-match penalty goal
local ASSIST_BONUS = 0.30           -- per assist
local SHOT_BONUS = 0.08             -- per shot on target that did not score
local SHOT_MISS_PENALTY = 0.05      -- per off-target / blocked shot
local PK_MISS_PENALTY = 0.75        -- per missed in-match penalty
local OWN_GOAL_PENALTY = 0.85       -- per own goal
local OFFSIDE_PENALTY = 0.06        -- per offside

-- Passing & creativity.
-- Pass accuracy applies only when passes attempted >= 10, clamped to [-0.45, +0.30].
local PASS_ACC_BASELINE = 0.80      -- neutral pass completion ratio (0.0 to 1.0)
local PASS_ACC_WEIGHT = 1.50        -- delta per 1.00 accuracy gap (0.0 to 5.0; 0 = off)
local THROUGH_BONUS = 0.10          -- per completed through ball
local THROUGH_MISS_PENALTY = 0.03   -- per failed through ball
local LONG_PASS_BONUS = 0.04        -- per completed long ball
local LONG_PASS_MISS_PENALTY = 0.02 -- per failed long ball

-- Dribbling (0.0 to 3.0 each).
local DRIBBLE_BONUS = 0.06          -- per dribble beaten
local DRIBBLE_FAIL_PENALTY = 0.04   -- per failed dribble

-- Defending & duels (0.0 to 3.0 each).
local TACKLE_BONUS = 0.10           -- per tackle won
local TACKLE_FAIL_PENALTY = 0.05    -- per failed tackle
local INTERCEPT_BONUS = 0.07        -- per pass cut (interception)
local CLEAR_BONUS = 0.04            -- per clearance

-- Discipline.
local FOUL_PENALTY = 0.08           -- per foul committed (0.0 to 3.0)
local YELLOW_PENALTY = 0.30         -- per yellow card (0.0 to 3.0)
local RED_PENALTY = 1.20            -- per red card (0.0 to 5.0)

-- Goalkeeping (only goalkeepers accumulate stats 0x6e/0x6f/0x70).
local SAVE_BONUS = 0.10             -- per save (0.0 to 3.0)
local SAVE_BOX_BONUS = 0.08         -- extra per save inside the box (stacks with SAVE_BONUS)
local CONCEDED_PENALTY = 0.45       -- per GK goal conceded (in-frame faced - saves)

-- Match result & clean sheet (applies when player played >= 45 minutes).
local GK_CLEAN_SHEET_BONUS = 0.35   -- GK with 0 team goals conceded (0.0 to 3.0)
local DF_CLEAN_SHEET_BONUS = 0.20   -- CB/LB/RB with 0 team goals conceded (0.0 to 3.0)
local DF_CONCEDED_PENALTY = 0.10    -- CB/LB/RB per goal conceded beyond the 1st (0.0 to 2.0)
local WIN_BONUS = 0.15              -- team win (0.0 to 2.0)
local LOSS_PENALTY = 0.15           -- team loss (0.0 to 2.0)

-- Scale & anti-10/10 soft cap.
-- Above SOFT_CAP_START, rating gain compresses asymptotically toward RATING_MAX:
--   final = start + (max - start) * excess / (excess + SOFT_CAP_K)
-- With 8.0 / 2.0: 8.5 -> 8.40, 9.0 -> 8.67, 10.0 -> 9.00, 12.5 -> 9.38.
-- Set SOFT_CAP_K = 0 to disable compression.
local SOFT_CAP_START = 8.0          -- 0.0 to 10.0 (below RATING_MAX when SOFT_CAP_K > 0)
local SOFT_CAP_K = 2.0              -- 0.0 to 20.0 (0 = off; >= max - start keeps slope <= 1)
local RATING_MIN = 3.0              -- 0.0 <= MIN < MAX <= 10.0
local RATING_MAX = 10.0

-- ======================= end of settings =========================

local CAVE = 0x02602000            -- .code tail of zeros (moved past 0x02597400..0x02599fff)
local DATA_SIZE = 0xC0
local CODE_OFF = 0xC0

-- Fixed pass-accuracy guardrails matching ratings_cave.py.
local PASS_MIN = 10.0
local PASS_LO = -0.45
local PASS_HI = 0.30

-- push edi; mov ecx, esi; call fcn_03064aa1  ->  the same push/mov, call the cave.
local SITES = {
    { "after-match 1", 0x03056f30, "5789f1e869db0000" },
    { "after-match 2", 0x03057012, "5789f1e887da0000" },
}

-- The cave code, generated by ratings_cave.py (test_ratings.py checks that it
-- matches ratings_cave.assemble() byte for byte).
local CODE_HEX =
    "8f0500206002890d04206002e8d029a600609ca1042060028b8040a2000085c0" ..
    "0f842704000005fc170300a3082060020f57e431db89d869c0308e0200030508" ..
    "206002a30c2060026a0589c1e84aa79700a31420600289d883f00169c0308e02" ..
    "000305082060026a0589c1e82ba79700a31820600231f689f069c0b012000003" ..
    "050c20600205043800000fb688ec0f000081f9ff0000000f849c0300000fb690" ..
    "ed0f000029ca83fa050f8c8a03000089151c206002a3102060020f57d2b80000" ..
    "0000ba03000000e89c030000f30f590520206002f30f58d0b803000000e87303" ..
    "0000f30f590524206002f30f58d0b804000000e85d030000f30f590528206002" ..
    "f30f58d0b809000000ba00000000e855030000f30f59052c206002f30f58d0b8" ..
    "05000000ba09000000e83a030000f30f590530206002f30f5cd0b80c000000ba" ..
    "03000000e81f030000f30f590534206002f30f5cd0b801000000e8f6020000f3" ..
    "0f590538206002f30f5cd0b82c000000e8e0020000f30f59053c206002f30f5c" ..
    "d0b80d000000e8ca0200000f28d80f2f1dac206002723eb80e000000e8b40200" ..
    "00f30f5ec3f30f5fc4f30f5d05b0206002f30f5c0540206002f30f5905442060" ..
    "02f30f5f05b4206002f30f5d05b8206002f30f58d0b812000000e876020000f3" ..
    "0f590548206002f30f58d0b811000000ba12000000e86e020000f30f59054c20" ..
    "6002f30f5cd0b814000000e845020000f30f590550206002f30f58d0b8130000" ..
    "00ba14000000e83d020000f30f590554206002f30f5cd0b836000000e8140200" ..
    "00f30f590558206002f30f58d0b835000000ba36000000e80c020000f30f5905" ..
    "5c206002f30f5cd0b826000000e8e3010000f30f590560206002f30f58d0b825" ..
    "000000ba26000000e8db010000f30f590564206002f30f5cd0b83e000000e8b2" ..
    "010000f30f590568206002f30f58d0b82a000000e89c010000f30f59056c2060" ..
    "02f30f58d0b82b000000e886010000f30f590570206002f30f5cd0b82d000000" ..
    "e870010000f30f590574206002f30f5cd0b82e000000e85a010000f30f590578" ..
    "206002f30f5cd0b86f000000e844010000f30f59057c206002f30f58d0b87000" ..
    "0000e82e010000f30f590580206002f30f58d0b86e000000ba6f000000e82601" ..
    "0000f30f590584206002f30f5cd0833d1c2060022d7c77a1142060028b0d1820" ..
    "600239c87f047c0ceb12f30f581594206002eb08f30f5c15982060028b0d1020" ..
    "6002e868b797008b0d1820600285c9751d85c0750af30f581588206002eb2f83" ..
    "f803772af30f58158c206002eb2083f9027c1b83f801721683f803771149f30f" ..
    "2ac1f30f590590206002f30f5cd0a110206002f30f108034100000f30f58c2f3" ..
    "0f100da02060020f2fcc7635f30f101d9c2060020f2fc37628f30f102da82060" ..
    "02f30f5ceb0f2fec7617f30f5cc3f30f58c8f30f59e8f30f5ee9f30f58eb0f28" ..
    "c5f30f5f05a4206002f30f5d05a8206002f30f1180341000004683fe200f8c34" ..
    "fcffff4383fb020f8ce8fbffff9d61ff25002060026a05508b0d10206002e87d" ..
    "b59700f30f2ac0c352e8e7ffffff0f28d858e8defffffff30f5cd8f30f5fdc0f" ..
    "28c3c3"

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
        or number("PK_GOAL_BONUS", PK_GOAL_BONUS, 0, 3)
        or number("ASSIST_BONUS", ASSIST_BONUS, 0, 3)
        or number("SHOT_BONUS", SHOT_BONUS, 0, 3)
        or number("SHOT_MISS_PENALTY", SHOT_MISS_PENALTY, 0, 3)
        or number("PK_MISS_PENALTY", PK_MISS_PENALTY, 0, 5)
        or number("OWN_GOAL_PENALTY", OWN_GOAL_PENALTY, 0, 5)
        or number("OFFSIDE_PENALTY", OFFSIDE_PENALTY, 0, 3)
        or number("PASS_ACC_BASELINE", PASS_ACC_BASELINE, 0, 1)
        or number("PASS_ACC_WEIGHT", PASS_ACC_WEIGHT, 0, 5)
        or number("THROUGH_BONUS", THROUGH_BONUS, 0, 3)
        or number("THROUGH_MISS_PENALTY", THROUGH_MISS_PENALTY, 0, 3)
        or number("LONG_PASS_BONUS", LONG_PASS_BONUS, 0, 3)
        or number("LONG_PASS_MISS_PENALTY", LONG_PASS_MISS_PENALTY, 0, 3)
        or number("DRIBBLE_BONUS", DRIBBLE_BONUS, 0, 3)
        or number("DRIBBLE_FAIL_PENALTY", DRIBBLE_FAIL_PENALTY, 0, 3)
        or number("TACKLE_BONUS", TACKLE_BONUS, 0, 3)
        or number("TACKLE_FAIL_PENALTY", TACKLE_FAIL_PENALTY, 0, 3)
        or number("INTERCEPT_BONUS", INTERCEPT_BONUS, 0, 3)
        or number("CLEAR_BONUS", CLEAR_BONUS, 0, 3)
        or number("FOUL_PENALTY", FOUL_PENALTY, 0, 3)
        or number("YELLOW_PENALTY", YELLOW_PENALTY, 0, 3)
        or number("RED_PENALTY", RED_PENALTY, 0, 5)
        or number("SAVE_BONUS", SAVE_BONUS, 0, 3)
        or number("SAVE_BOX_BONUS", SAVE_BOX_BONUS, 0, 3)
        or number("CONCEDED_PENALTY", CONCEDED_PENALTY, 0, 3)
        or number("GK_CLEAN_SHEET_BONUS", GK_CLEAN_SHEET_BONUS, 0, 3)
        or number("DF_CLEAN_SHEET_BONUS", DF_CLEAN_SHEET_BONUS, 0, 3)
        or number("DF_CONCEDED_PENALTY", DF_CONCEDED_PENALTY, 0, 2)
        or number("WIN_BONUS", WIN_BONUS, 0, 2)
        or number("LOSS_PENALTY", LOSS_PENALTY, 0, 2)
        or number("SOFT_CAP_START", SOFT_CAP_START, 0, 10)
        or number("SOFT_CAP_K", SOFT_CAP_K, 0, 20)
        or number("RATING_MIN", RATING_MIN, 0, 10)
        or number("RATING_MAX", RATING_MAX, 0, 10)
    if fault then
        return fault
    end
    if RATING_MIN >= RATING_MAX then
        return "RATING_MIN must be below RATING_MAX"
    end
    if SOFT_CAP_K > 0 and SOFT_CAP_START >= RATING_MAX then
        return "SOFT_CAP_START must be below RATING_MAX when SOFT_CAP_K > 0"
    end
    return nil
end

local function build_image()
    -- 35 config floats in ratings_cave.SETTINGS order, followed by 4 fixed constants.
    local parts = {
        f32_bytes(GOAL_BONUS),
        f32_bytes(PK_GOAL_BONUS),
        f32_bytes(ASSIST_BONUS),
        f32_bytes(SHOT_BONUS),
        f32_bytes(SHOT_MISS_PENALTY),
        f32_bytes(PK_MISS_PENALTY),
        f32_bytes(OWN_GOAL_PENALTY),
        f32_bytes(OFFSIDE_PENALTY),
        f32_bytes(PASS_ACC_BASELINE),
        f32_bytes(PASS_ACC_WEIGHT),
        f32_bytes(THROUGH_BONUS),
        f32_bytes(THROUGH_MISS_PENALTY),
        f32_bytes(LONG_PASS_BONUS),
        f32_bytes(LONG_PASS_MISS_PENALTY),
        f32_bytes(DRIBBLE_BONUS),
        f32_bytes(DRIBBLE_FAIL_PENALTY),
        f32_bytes(TACKLE_BONUS),
        f32_bytes(TACKLE_FAIL_PENALTY),
        f32_bytes(INTERCEPT_BONUS),
        f32_bytes(CLEAR_BONUS),
        f32_bytes(FOUL_PENALTY),
        f32_bytes(YELLOW_PENALTY),
        f32_bytes(RED_PENALTY),
        f32_bytes(SAVE_BONUS),
        f32_bytes(SAVE_BOX_BONUS),
        f32_bytes(CONCEDED_PENALTY),
        f32_bytes(GK_CLEAN_SHEET_BONUS),
        f32_bytes(DF_CLEAN_SHEET_BONUS),
        f32_bytes(DF_CONCEDED_PENALTY),
        f32_bytes(WIN_BONUS),
        f32_bytes(LOSS_PENALTY),
        f32_bytes(SOFT_CAP_START),
        f32_bytes(SOFT_CAP_K),
        f32_bytes(RATING_MIN),
        f32_bytes(RATING_MAX),
        f32_bytes(PASS_MIN),
        f32_bytes(1.0),
        f32_bytes(PASS_LO),
        f32_bytes(PASS_HI),
    }
    for i = 1, 39 do
        if not parts[i] then
            return nil
        end
    end
    local config = table.concat(parts)
    -- 0x00..0x1f: eight runtime dwords, then 39 floats at 0x20, padded to DATA_SIZE.
    local block = string.rep("\0", 0x20) .. config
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
    log("MatchRatings 4: realistic played-match ratings with advanced pluses/minuses and soft cap (all modes)")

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
        "RESULT: installed. Played-match ratings v4: goal %+.2f (PK %+.2f), assist %+.2f, "
        .. "SOT %+.2f/miss %+.2f, PK miss %+.2f, OG %+.2f, offside %+.2f, "
        .. "pass %.0f%%x%.2f, through %+.2f/%+.2f, long %+.2f/%+.2f, "
        .. "dribble %+.2f/%+.2f, tackle %+.2f/%+.2f, int %+.2f, clr %+.2f, "
        .. "foul %+.2f, Y %+.2f, R %+.2f, save %+.2f (box %+.2f), conc %+.2f, "
        .. "CS GK %+.2f/DF %+.2f (DF conc %+.2f), W/L %+.2f/%+.2f, "
        .. "soft cap %.1f (k=%.1f), clamp %.1f-%.1f.",
        GOAL_BONUS, PK_GOAL_BONUS, ASSIST_BONUS,
        SHOT_BONUS, -SHOT_MISS_PENALTY, -PK_MISS_PENALTY, -OWN_GOAL_PENALTY, -OFFSIDE_PENALTY,
        PASS_ACC_BASELINE * 100, PASS_ACC_WEIGHT,
        THROUGH_BONUS, -THROUGH_MISS_PENALTY, LONG_PASS_BONUS, -LONG_PASS_MISS_PENALTY,
        DRIBBLE_BONUS, -DRIBBLE_FAIL_PENALTY, TACKLE_BONUS, -TACKLE_FAIL_PENALTY,
        INTERCEPT_BONUS, CLEAR_BONUS,
        -FOUL_PENALTY, -YELLOW_PENALTY, -RED_PENALTY,
        SAVE_BONUS, SAVE_BOX_BONUS, -CONCEDED_PENALTY,
        GK_CLEAN_SHEET_BONUS, DF_CLEAN_SHEET_BONUS, -DF_CONCEDED_PENALTY,
        WIN_BONUS, -LOSS_PENALTY,
        SOFT_CAP_START, SOFT_CAP_K, RATING_MIN, RATING_MAX))
end

return m
