-- LowSpecBoost.lua v1: Safe per-frame CPU savings for low-spec PCs (2-core / low-clock CPUs)
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- What it skips (purely cosmetic background updates — ZERO effect on gameplay,
-- ball physics, player AI, referees, MatchAI, Master League, or save files):
--   1. match::mob::Main::Update     (0x02f7f411, __thiscall, 2 stack args -> ret 8):
--      Skips per-frame crowd Audience state-machine updates (fcn_02f82bfd).
--   2. match::mob::PropMain::Update (0x02f7f677, __thiscall, 2 stack args -> ret 8):
--      Skips per-frame sideline prop & AudienceAi updates (stewards, cameramen,
--      animated bench/sideline mobs via fcn_02f8379b and fcn_02f84755).
--
-- Visual trade-off: crowd / sideline mobs stay static instead of animating every frame.
-- Code footprint: 6 bytes total inline (0 cave bytes, 0 shared data writes, 0 overlap
-- with all other 17 Sider modules).
--
-- Install: copy into sider/modules/ and add:
--     lua.module = "LowSpecBoost.lua"
-- Pair with NoFoulReplay.lua (skips automatic foul/offside replays) and, if present,
-- Script_NoCrowd.lua for maximum low-spec smoothness.
--
-- Uses only: log, memory.read, memory.write, string, ipairs, table, type.

local m = {}

-- ============================ settings ============================

local WRITE               = true   -- false = verify bytes and log only
local ENABLED             = true   -- master switch
local SKIP_CROWD_UPDATE   = true   -- freeze per-frame match::mob::Main::Update
local SKIP_SIDELINE_PROPS = true   -- freeze per-frame match::mob::PropMain::Update

-- ======================= end of settings =========================

local SITES = {
    {
        name = "MOB_MAIN_UPDATE",
        flag = "crowd",
        addr = 0x02f7f411,
        orig = string.char(0x55, 0x89, 0xe5),   -- push ebp; mov ebp, esp
        new  = string.char(0xc2, 0x08, 0x00),   -- ret 8 (cleans 2 stack args)
    },
    {
        name = "MOB_PROP_UPDATE",
        flag = "props",
        addr = 0x02f7f677,
        orig = string.char(0x55, 0x89, 0xe5),   -- push ebp; mov ebp, esp
        new  = string.char(0xc2, 0x08, 0x00),   -- ret 8 (cleans 2 stack args)
    },
}

local function hex(s)
    local out = {}
    for i = 1, #s do
        out[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(out)
end

local function site_enabled(flag)
    if flag == "crowd" then return SKIP_CROWD_UPDATE end
    if flag == "props" then return SKIP_SIDELINE_PROPS end
    return false
end

function m.init(ctx)
    log("LowSpecBoost v1: low-spec CPU frame-saver (cosmetic mob updates only)")

    if type(WRITE) ~= "boolean" or type(ENABLED) ~= "boolean"
       or type(SKIP_CROWD_UPDATE) ~= "boolean" or type(SKIP_SIDELINE_PROPS) ~= "boolean" then
        log("LowSpecBoost: INVALID CONFIG - toggles must be boolean; nothing written")
        return
    end

    if not ENABLED or not (SKIP_CROWD_UPDATE or SKIP_SIDELINE_PROPS) then
        log("LowSpecBoost: disabled; nothing written")
        return
    end

    local plan = {}
    local already = 0
    for _, s in ipairs(SITES) do
        if site_enabled(s.flag) then
            local cur = memory.read(s.addr, #s.orig)
            if not cur or #cur ~= #s.orig then
                log(string.format("LowSpecBoost: read failed at %s (0x%08x); nothing written", s.name, s.addr))
                return
            end
            if cur == s.new then
                already = already + 1
            elseif cur ~= s.orig then
                log(string.format(
                    "LowSpecBoost: unexpected bytes at %s (0x%08x): got %s, expected %s; nothing written",
                    s.name, s.addr, hex(cur), hex(s.orig)))
                return
            else
                plan[#plan + 1] = s
            end
        end
    end

    if #plan == 0 then
        log(string.format("LowSpecBoost: already active (%d site(s) match); nothing to write", already))
        return
    end

    if not WRITE then
        log(string.format("LowSpecBoost: WRITE = false; all checks passed (%d site(s) ready, %d already active)",
            #plan, already))
        return
    end

    local written = {}
    for _, s in ipairs(plan) do
        memory.write(s.addr, s.new)
        local after = memory.read(s.addr, #s.new)
        written[#written + 1] = s
        if after ~= s.new then
            for i = #written, 1, -1 do
                local w = written[i]
                memory.write(w.addr, w.orig)
            end
            log(string.format(
                "LowSpecBoost: write verify failed at %s (0x%08x); rolled back %d write(s)",
                s.name, s.addr, #written))
            return
        end
    end

    log(string.format(
        "RESULT: installed LowSpecBoost v1 (%d site(s), %d already active, 0 cave bytes) "
        .. "[crowd=%s props=%s]",
        #written, already, tostring(SKIP_CROWD_UPDATE), tostring(SKIP_SIDELINE_PROPS)))
end

return m
