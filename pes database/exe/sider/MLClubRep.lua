-- MLClubRep.lua v2 - Dynamic Club Reputation & Commercial Pull for PES 2017
-- (Sider Lua module).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
--
-- What it changes, in the running game only (no file is touched):
--   Vanilla fcn_03878855 (club_popularity) only adds a step-function base
--   (10k..140k by level 0..9) to twice the top 16 squad players' popularity.
--   MLClubRep wraps the entry of fcn_03878855 (all 6 callers, including
--   MLMoney.lua's INCOME_W_SITE, hit this single hook in any load order):
--     * Finance screen (0x0319f7bf)
--     * Career setup / day begin / club change -> mode+0xddf74c
--     * Season commercial income (fcn_038ade76)
--     * Home league match attendance (fcn_038daf00, +club_popularity/10)
--
--   New in v2 (matching MLRanking v2 conventions):
--     * Time-decayed form (FULL_YEARS, default 2; 0 = flat v1): old results
--       lose half their weight per completed year beyond FULL_YEARS (stateless,
--       reads today via fcn_038ae451 vs fixture date [match+0x08]).
--     * Away-win bonus (AWAY_BONUS %, default 15% on positive away results).
--     * Knockout round multipliers (KO_R16/QF/SF/FINAL % on word [match+0x06]
--       & 0xfff = 0x32..0x35, default 125/140/160/200%).
--
-- Caves (verified zero & unreferenced on 1.04 & 1.05; zero overlap):
--   config: 0x03fc7ee4..0x03fc7f30 (76 B, .trace RWX hole A, after MLNews 1b)
--   entry:  0x03fc7f30..0x03fc7fea (186 B, 22 B spare)
--   form:   0x03fc9ce4..0x03fc9da0 (188 B, .trace RWX tail after SeasonAwards v2)
--   weight: 0x047d3f08..0x047d3f89 (129 B, 23 B spare, .xcode RWX tail)
-- Matches clubrep_cave.py byte for byte (verified by test_clubrep.py).
--
-- Install: copy this file into sider/modules/ and add
--     lua.module = "MLClubRep.lua"
-- to sider.ini (safe in any load order alongside all other modules).
--
-- Uses only: log, memory.read, memory.write, string, table, math, ipairs,
-- tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

local WRITE = true           -- false: run all safety checks and log without writing

-- Preset selector:
--   "nextgen"      -> smooth rank + time-decayed form + away/KO boosts (default)
--   "dynamic"      -> stronger results swing and wider commercial gap
--   "balanced"     -> gentle smooth rank curve and light decayed form
--   "vanilla_plus" -> exact v1 flat math (no decay, no away/KO boost)
--   "vanilla"      -> pure pass-through (game runs identically to stock)
--   "custom"       -> use the exact numbers below
local PRESET = "nextgen"

local BASE_PCT     = 100     -- % of vanilla club_popularity kept (0..400)
local RANK_CAP     = 300     -- ranking places below this earn bonus (0..650)
local RANK_MULT    = 250     -- reputation bonus per place below RANK_CAP (0..2000)
local WIN_BONUS    = 1200    -- form points per win (-20000..20000)
local DRAW_BONUS   = 300     -- form points per draw (-20000..20000)
local LOSS_PENALTY = -600    -- form points per loss (-20000..20000)
local GD_BONUS     = 150     -- form points per goal difference (-5000..5000)
local GD_CAP       = 4       -- max |goal difference| counted (0..10)
local FORM_CAP     = 40000   -- clamp |form| (0 = unclamped, max 500000)
local REP_PCT      = 100     -- final global multiplier % (10..400)
local MIN_REP      = 10000   -- hard floor (0..0x00fffffe)
local MAX_REP      = 500000  -- hard ceiling (<= 0x00fffffe so mode+0xddf74c never wraps)
local FULL_YEARS   = 2       -- seasons kept at full form weight (0 = no decay, 1..10)
local AWAY_BONUS   = 15      -- extra % for positive away results (0..100)
local KO_R16       = 125     -- Round of 16 (round 0x32) multiplier % (50..400)
local KO_QF        = 140     -- Quarter-final (round 0x33) multiplier % (50..400)
local KO_SF        = 160     -- Semi-final (round 0x34) multiplier % (50..400)
local KO_FINAL     = 200     -- Final (round 0x35) multiplier % (50..400)

-- ======================= end of settings =========================

local PRESETS = {
    nextgen = {
        enable = 1, base_pct = 100, rank_cap = 300, rank_mult = 250,
        win_bonus = 1200, draw_bonus = 300, loss_penalty = -600,
        gd_bonus = 150, gd_cap = 4, form_cap = 40000,
        rep_pct = 100, min_rep = 10000, max_rep = 500000,
        full_years = 2, away_bonus = 15,
        ko_r16 = 125, ko_qf = 140, ko_sf = 160, ko_final = 200,
    },
    dynamic = {
        enable = 1, base_pct = 100, rank_cap = 350, rank_mult = 350,
        win_bonus = 2000, draw_bonus = 400, loss_penalty = -1000,
        gd_bonus = 250, gd_cap = 4, form_cap = 75000,
        rep_pct = 100, min_rep = 10000, max_rep = 600000,
        full_years = 1, away_bonus = 25,
        ko_r16 = 135, ko_qf = 160, ko_sf = 190, ko_final = 250,
    },
    balanced = {
        enable = 1, base_pct = 100, rank_cap = 250, rank_mult = 150,
        win_bonus = 600, draw_bonus = 150, loss_penalty = -300,
        gd_bonus = 80, gd_cap = 3, form_cap = 20000,
        rep_pct = 100, min_rep = 10000, max_rep = 400000,
        full_years = 3, away_bonus = 10,
        ko_r16 = 115, ko_qf = 125, ko_sf = 140, ko_final = 165,
    },
    vanilla_plus = {
        enable = 1, base_pct = 100, rank_cap = 300, rank_mult = 250,
        win_bonus = 1200, draw_bonus = 300, loss_penalty = -600,
        gd_bonus = 150, gd_cap = 4, form_cap = 40000,
        rep_pct = 100, min_rep = 10000, max_rep = 500000,
        full_years = 0, away_bonus = 0,
        ko_r16 = 100, ko_qf = 100, ko_sf = 100, ko_final = 100,
    },
    vanilla = {
        enable = 0, base_pct = 100, rank_cap = 0, rank_mult = 0,
        win_bonus = 0, draw_bonus = 0, loss_penalty = 0,
        gd_bonus = 0, gd_cap = 0, form_cap = 0,
        rep_pct = 100, min_rep = 0, max_rep = 0x00fffffe,
        full_years = 0, away_bonus = 0,
        ko_r16 = 100, ko_qf = 100, ko_sf = 100, ko_final = 100,
    },
}

local HARD_MAX    = 0x00fffffe
local CAVE        = 0x03fc7ee4      -- 76 B config (.trace RWX hole A, after MLNews 1b)
local CFG_SIZE    = 0x4c
local ENTRY_ADDR  = 0x03fc7f30      -- 186 B entry + trampoline (.trace RWX hole A)
local FORM_ADDR   = 0x03fc9ce4      -- 188 B form loop (.trace RWX tail, after SeasonAwards v2)
local WEIGHT_ADDR = 0x047d3f08      -- 129 B away/KO/decay helper (.xcode RWX tail)

local SITE_NAME   = "club_popularity"
local SITE        = 0x03878855
local SITE_BYTES  = "5589e56aff"    -- push ebp; mov ebp, esp; push -1
local PATCH_LEN   = 5

local ENTRY_HEX =
    "ff742404e8a700000083c40485c00f849b000000833de47efc03000f848e0000" ..
    "0053565755bde47efc038b0de003650285c974778b593085db7470f76d046a64" ..
    "59f7f989c78d4424148d8bcc84cc0050e8af9c1eff8b542414391075148b4804" ..
    "85c97e0d8b450829c87e060faf450c01c78b542414e83a1d000001c789f8f76d" ..
    "286a6459f7f98b4d2c85c97d0231c939c87d0289c88b4d3081f9feffff007605" ..
    "b9feffff0039c87e0289c85d5f5e5bc35589e56affe970088bff"

local FORM_HEX =
    "31c00b45100b45140b45180b451c0f84a70000005356576a00837d3400740d52" ..
    "8d44240450e843478eff585a89d731c98db34c156f008d9ee0bf500039de7361" ..
    "66f74606004074510fb646140fb656175331db397e0c7407397e10753b924329" ..
    "d0507f07740a8b4518eb088b4510eb038b45145a518b4d2039ca7e0289caf7d9" ..
    "39ca7d0289ca590faf551c01d08b542404e88ea1800001c15b81c64c020000eb" ..
    "9b588b452485c0740e39c17e0289c1f7d839c17d0289c1915f5e5bc3"

local WEIGHT_HEX =
    "515285db741585c07e118b4d3885c9740a83c164f7e96a6459f7f90fb74e0681" ..
    "e1ff0f000083e93283f90377108b4c8d3c83f9647407f7e96a6459f7f95a837d" ..
    "3400743b500fb7460885c074310fb7ca85c9742a29c189d0c1e8103a460a7207" ..
    "77063a660b7301498b45344829c185c97e0c83f9107e02b11058d3f859c35859" ..
    "c3"

local function unhex(s)
    local t = {}
    for i = 1, #s, 2 do
        local b = tonumber(string.sub(s, i, i + 1), 16)
        if b == nil then return "" end
        t[#t + 1] = string.char(b)
    end
    return table.concat(t)
end

local function hex(s)
    local t = {}
    for i = 1, #s do
        t[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(t)
end

local function u32_bytes(v)
    v = math.floor(v) % 4294967296
    local b0 = v % 256; v = math.floor(v / 256)
    local b1 = v % 256; v = math.floor(v / 256)
    local b2 = v % 256; v = math.floor(v / 256)
    local b3 = v % 256
    return string.char(b0, b1, b2, b3)
end

local function i32_bytes(v)
    v = math.floor(v)
    if v < 0 then v = v + 4294967296 end
    return u32_bytes(v)
end

local function is_int_range(v, lo, hi)
    return type(v) == "number" and v == math.floor(v) and v >= lo and v <= hi
end

local function resolved_cfg()
    if PRESET == "custom" then
        return {
            enable = 1,
            base_pct = BASE_PCT,
            rank_cap = RANK_CAP,
            rank_mult = RANK_MULT,
            win_bonus = WIN_BONUS,
            draw_bonus = DRAW_BONUS,
            loss_penalty = LOSS_PENALTY,
            gd_bonus = GD_BONUS,
            gd_cap = GD_CAP,
            form_cap = FORM_CAP,
            rep_pct = REP_PCT,
            min_rep = MIN_REP,
            max_rep = MAX_REP,
            full_years = FULL_YEARS,
            away_bonus = AWAY_BONUS,
            ko_r16 = KO_R16,
            ko_qf = KO_QF,
            ko_sf = KO_SF,
            ko_final = KO_FINAL,
        }
    end
    return PRESETS[PRESET]
end

local function settings_fault()
    if PRESET ~= "custom" and PRESETS[PRESET] == nil then
        return "unknown PRESET '" .. tostring(PRESET) .. "'"
    end
    local c = resolved_cfg()
    if not is_int_range(c.base_pct, 0, 400) then return "BASE_PCT must be 0..400" end
    if not is_int_range(c.rank_cap, 0, 650) then return "RANK_CAP must be 0..650" end
    if not is_int_range(c.rank_mult, 0, 2000) then return "RANK_MULT must be 0..2000" end
    if not is_int_range(c.win_bonus, -20000, 20000) then return "WIN_BONUS must be -20000..20000" end
    if not is_int_range(c.draw_bonus, -20000, 20000) then return "DRAW_BONUS must be -20000..20000" end
    if not is_int_range(c.loss_penalty, -20000, 20000) then return "LOSS_PENALTY must be -20000..20000" end
    if not is_int_range(c.gd_bonus, -5000, 5000) then return "GD_BONUS must be -5000..5000" end
    if not is_int_range(c.gd_cap, 0, 10) then return "GD_CAP must be 0..10" end
    if not is_int_range(c.form_cap, 0, 500000) then return "FORM_CAP must be 0..500000" end
    if not is_int_range(c.rep_pct, 10, 400) then return "REP_PCT must be 10..400" end
    if not is_int_range(c.min_rep, 0, HARD_MAX) then return "MIN_REP must be 0..16777214" end
    if not is_int_range(c.max_rep, 0, HARD_MAX) then return "MAX_REP must be 0..16777214" end
    if c.min_rep > c.max_rep then return "MIN_REP must be <= MAX_REP" end
    if not is_int_range(c.full_years, 0, 10) then return "FULL_YEARS must be 0..10" end
    if not is_int_range(c.away_bonus, 0, 100) then return "AWAY_BONUS must be 0..100" end
    if not is_int_range(c.ko_r16, 50, 400) then return "KO_R16 must be 50..400" end
    if not is_int_range(c.ko_qf, 50, 400) then return "KO_QF must be 50..400" end
    if not is_int_range(c.ko_sf, 50, 400) then return "KO_SF must be 50..400" end
    if not is_int_range(c.ko_final, 50, 400) then return "KO_FINAL must be 50..400" end
    return nil
end

local function build_cfg(c)
    return u32_bytes(c.enable)
        .. u32_bytes(c.base_pct)
        .. u32_bytes(c.rank_cap)
        .. u32_bytes(c.rank_mult)
        .. i32_bytes(c.win_bonus)
        .. i32_bytes(c.draw_bonus)
        .. i32_bytes(c.loss_penalty)
        .. i32_bytes(c.gd_bonus)
        .. u32_bytes(c.gd_cap)
        .. u32_bytes(c.form_cap)
        .. u32_bytes(c.rep_pct)
        .. u32_bytes(c.min_rep)
        .. u32_bytes(c.max_rep)
        .. u32_bytes(c.full_years)
        .. u32_bytes(c.away_bonus)
        .. u32_bytes(c.ko_r16)
        .. u32_bytes(c.ko_qf)
        .. u32_bytes(c.ko_sf)
        .. u32_bytes(c.ko_final)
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
    log("MLClubRep: dynamic club reputation v2 (smooth rank + decayed form + away/KO boosts)")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end

    local c = resolved_cfg()
    local cfg_bin = build_cfg(c)
    local entry_bin = unhex(ENTRY_HEX)
    local form_bin = unhex(FORM_HEX)
    local weight_bin = unhex(WEIGHT_HEX)
    if #cfg_bin ~= CFG_SIZE or #entry_bin == 0 or #form_bin == 0 or #weight_bin == 0 then
        log("RESULT: nothing written. The module file is damaged (cave image).")
        return
    end

    local expected = unhex(SITE_BYTES)
    local ok, got = check_bytes(SITE_NAME, SITE, expected)
    if not ok then
        if got ~= nil and #got == PATCH_LEN and string.sub(got, 1, 1) == "\233" then
            local rel = 0
            local mul = 1
            for i = 2, PATCH_LEN do
                rel = rel + string.byte(got, i) * mul
                mul = mul * 256
            end
            if rel >= 2147483648 then
                rel = rel - 4294967296
            end
            if SITE + PATCH_LEN + rel == ENTRY_ADDR then
                log("RESULT: nothing written. The club reputation hook is already installed "
                    .. "(MLClubRep.lua listed twice in sider.ini).")
                return
            end
        end
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    local slots = {
        { "free config", CAVE, cfg_bin },
        { "free entry",  ENTRY_ADDR, entry_bin },
        { "free form",   FORM_ADDR, form_bin },
        { "free weight", WEIGHT_ADDR, weight_bin },
    }
    for _, s in ipairs(slots) do
        local room = memory.read(s[2], #s[3])
        local empty = (room ~= nil and room == string.rep("\0", #s[3]))
        log(string.format("check: %-18s at %08x  %s", s[1], s[2], empty and "empty" or "NOT EMPTY"))
        if not empty then
            log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
            return
        end
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    for _, s in ipairs(slots) do
        memory.write(s[2], s[3])
    end
    for _, s in ipairs(slots) do
        if memory.read(s[2], #s[3]) ~= s[3] then
            for _, z in ipairs(slots) do
                memory.write(z[2], string.rep("\0", #z[3]))
            end
            log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
            return
        end
    end

    local rel = ENTRY_ADDR - (SITE + PATCH_LEN)
    local patch = "\233" .. u32_bytes(rel % 4294967296)
    memory.write(SITE, patch)
    local stuck = (memory.read(SITE, #patch) == patch)
    log(string.format("written: %-16s at %08x  %s", SITE_NAME, SITE, stuck and "ok" or "FAILED"))
    if not stuck then
        memory.write(SITE, expected)
        local restored = (memory.read(SITE, #expected) == expected)
        for _, z in ipairs(slots) do
            memory.write(z[2], string.rep("\0", #z[3]))
        end
        log("RESULT: a change did not go in. "
            .. (restored and "Site restored. " or "Site restore failed. ")
            .. "Quit the game, remove the module, send this log.")
        return
    end

    log(string.format(
        "RESULT: installed. MLClubRep v2 [%s] active (enable=%d, base=%d%%, rank<%d x%d, "
        .. "W/D/L=%d/%d/%d, GD=%dx%d, cap=%d, decay=%dy, away+%d%%, KO=%d/%d/%d/%d%%, "
        .. "rep=%d%%, clamp=%d..%d).",
        PRESET, c.enable, c.base_pct, c.rank_cap, c.rank_mult,
        c.win_bonus, c.draw_bonus, c.loss_penalty, c.gd_bonus, c.gd_cap,
        c.form_cap, c.full_years, c.away_bonus,
        c.ko_r16, c.ko_qf, c.ko_sf, c.ko_final,
        c.rep_pct, c.min_rep, c.max_rep))
end

return m
