-- LowSpecBoost.lua v2: CPU + Intel HD GPU + reduced-shadow optimizer (0 cave bytes)
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- Purely cosmetic / rendering-cost optimizations — ZERO effect on gameplay,
-- ball physics, player AI, referees, MatchAI, Master League, or save files.
-- Total footprint: up to 25 bytes inline across 7 verified v4==v5 sites (0 cave bytes,
-- 0 shared data writes, 0 overlap with all other 18 Sider modules).
--
-- What v2 optimizes:
--   [CPU — from v1]
--   1. match::mob::Main::Update     (0x02f7f411, __thiscall, ret 8, 3 B):
--      Skips per-frame crowd Audience state-machine updates.
--   2. match::mob::PropMain::Update (0x02f7f677, __thiscall, ret 8, 3 B):
--      Skips per-frame sideline prop & AudienceAi updates (stewards/cameramen).
--
--   [GPU — cobra::rs (Intel HD Graphics boost)]
--   3. Dx9PluginDepthOfField::Render (0x03e1e93e, __thiscall, ret 4, 3 B):
--      Skips Depth-of-Field blur passes in replays and cutscenes.
--   4. Dx9PluginTurf::Render         (0x03e30ab5, __thiscall, ret 4, 3 B):
--      Skips heavy 3D grass blades while KEEPING Dx9PluginPlaneTurf (flat pitch).
--   5. Dx9PluginShadowmap::Init      (0x03e2da26 & 0x03e2da3e, 5 B each):
--      REDUCES shadowmap texture resolution ONLY — shadows STAY ON!
--      Vanilla: Medium = 1024x1024 (0x400), High = 2048x2048 (0x800).
--      Default: SHADOW_RES = 512 (4x lighter than Medium, 16x lighter than High).
--      Allowed values: 256, 512, 1024, 2048 (never 0, so shadows are never disabled).
--
--   [Crowd draw — OPT-IN only; OFF by default to keep stadium crowd visible]
--   6. Dx9PluginAudience::Render     (0x03e1c819, __thiscall, ret 4, 3 B):
--      Skips crowd billboard/imposter drawing AND AudienceLightDirection baking
--      (removes the entire crowd!). Only enable if you explicitly want no crowd.
--
-- Recommended HDD/stutter-prevention stack in sider.ini (any order):
--     lua.module = "LowSpecBoost.lua"   -- CPU + GPU + reduced shadows + audience draw
--     lua.module = "NoReplayLogo.lua"   -- limits/removes *wipe*.usm reads & Sofdec2 CPU
--     lua.module = "NoFoulReplay.lua"   -- skips automatic foul/offside replays
--
-- Uses only: log, memory.read, memory.write, string, ipairs, table, tostring, type.

local m = {}

-- ============================ settings ============================

local WRITE                = true   -- false = verify bytes and log only
local ENABLED              = true   -- master switch

-- CPU (from v1)
local SKIP_CROWD_UPDATE    = true   -- freeze match::mob::Main::Update
local SKIP_SIDELINE_PROPS  = true   -- freeze match::mob::PropMain::Update

-- GPU (cobra::rs — Intel HD Graphics)
local SKIP_DEPTH_OF_FIELD  = true   -- skip Dx9PluginDepthOfField::Render (replays/cutscenes)
local SKIP_3D_TURF         = true   -- skip Dx9PluginTurf::Render (keeps flat PlaneTurf pitch)
local REDUCE_SHADOWS       = true   -- ONLY reduce shadowmap resolution (keeps shadows ON)
local SHADOW_RES           = 512    -- allowed: 256, 512, 1024, 2048 (never disables shadows)

-- Crowd draw (OPT-IN — false keeps the crowd visible, true removes it completely)
local SKIP_AUDIENCE_RENDER = false  -- skip Dx9PluginAudience::Render (billboards + light bake)

-- ======================= end of settings =========================

local VALID_SHADOW_RES = {
    [256]  = string.char(0xbb, 0x00, 0x01, 0x00, 0x00),   -- mov ebx, 0x100
    [512]  = string.char(0xbb, 0x00, 0x02, 0x00, 0x00),   -- mov ebx, 0x200
    [1024] = string.char(0xbb, 0x00, 0x04, 0x00, 0x00),   -- mov ebx, 0x400 (vanilla Medium)
    [2048] = string.char(0xbb, 0x00, 0x08, 0x00, 0x00),   -- mov ebx, 0x800 (vanilla High)
}

local function is_valid_shadow_bytes(b)
    for _, v in pairs(VALID_SHADOW_RES) do
        if b == v then return true end
    end
    return false
end

local function build_sites()
    local sh_new = VALID_SHADOW_RES[SHADOW_RES]
    return {
        {
            name = "MOB_MAIN_UPDATE",
            on   = SKIP_CROWD_UPDATE,
            addr = 0x02f7f411,
            orig = string.char(0x55, 0x89, 0xe5),               -- push ebp; mov ebp, esp
            new  = string.char(0xc2, 0x08, 0x00),               -- ret 8
        },
        {
            name = "MOB_PROP_UPDATE",
            on   = SKIP_SIDELINE_PROPS,
            addr = 0x02f7f677,
            orig = string.char(0x55, 0x89, 0xe5),               -- push ebp; mov ebp, esp
            new  = string.char(0xc2, 0x08, 0x00),               -- ret 8
        },
        {
            name = "DOF_RENDER",
            on   = SKIP_DEPTH_OF_FIELD,
            addr = 0x03e1e93e,
            orig = string.char(0x53, 0x89, 0xe3),               -- push ebx; mov ebx, esp
            new  = string.char(0xc2, 0x04, 0x00),               -- ret 4
        },
        {
            name = "AUDIENCE_RENDER",
            on   = SKIP_AUDIENCE_RENDER,
            addr = 0x03e1c819,
            orig = string.char(0x55, 0x89, 0xe5),               -- push ebp; mov ebp, esp
            new  = string.char(0xc2, 0x04, 0x00),               -- ret 4
        },
        {
            name = "TURF_RENDER",
            on   = SKIP_3D_TURF,
            addr = 0x03e30ab5,
            orig = string.char(0x53, 0x89, 0xe3),               -- push ebx; mov ebx, esp
            new  = string.char(0xc2, 0x04, 0x00),               -- ret 4
        },
        {
            name   = "SHADOW_MED_RES",
            on     = REDUCE_SHADOWS,
            shadow = true,
            addr   = 0x03e2da26,
            orig   = string.char(0xbb, 0x00, 0x04, 0x00, 0x00), -- mov ebx, 0x400 (1024)
            new    = sh_new,
        },
        {
            name   = "SHADOW_HIGH_RES",
            on     = REDUCE_SHADOWS,
            shadow = true,
            addr   = 0x03e2da3e,
            orig   = string.char(0xbb, 0x00, 0x08, 0x00, 0x00), -- mov ebx, 0x800 (2048)
            new    = sh_new,
        },
    }
end

local function hex(s)
    local out = {}
    for i = 1, #s do
        out[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(out)
end

function m.init(ctx)
    log("LowSpecBoost v2: CPU + Intel HD GPU + reduced shadows + audience draw (0 cave bytes)")

    if type(WRITE) ~= "boolean" or type(ENABLED) ~= "boolean"
       or type(SKIP_CROWD_UPDATE) ~= "boolean" or type(SKIP_SIDELINE_PROPS) ~= "boolean"
       or type(SKIP_DEPTH_OF_FIELD) ~= "boolean" or type(SKIP_3D_TURF) ~= "boolean"
       or type(SKIP_AUDIENCE_RENDER) ~= "boolean" or type(REDUCE_SHADOWS) ~= "boolean" then
        log("LowSpecBoost: INVALID CONFIG - all feature toggles must be boolean; nothing written")
        return
    end

    if REDUCE_SHADOWS and VALID_SHADOW_RES[SHADOW_RES] == nil then
        log(string.format(
            "LowSpecBoost: INVALID SHADOW_RES (%s) - allowed: 256, 512, 1024, 2048 (shadows are never disabled); nothing written",
            tostring(SHADOW_RES)))
        return
    end

    if not ENABLED then
        log("LowSpecBoost: disabled; nothing written")
        return
    end

    local sites = build_sites()
    local plan = {}
    local already = 0
    local total_enabled = 0
    for _, s in ipairs(sites) do
        if s.on then
            total_enabled = total_enabled + 1
            local cur = memory.read(s.addr, #s.orig)
            if not cur or #cur ~= #s.orig then
                log(string.format("LowSpecBoost: read failed at %s (0x%08x); nothing written", s.name, s.addr))
                return
            end
            if cur == s.new then
                already = already + 1
            elseif cur == s.orig or (s.shadow and is_valid_shadow_bytes(cur)) then
                plan[#plan + 1] = { name = s.name, addr = s.addr, orig = cur, new = s.new }
            else
                log(string.format(
                    "LowSpecBoost: unexpected bytes at %s (0x%08x): got %s, expected %s; nothing written",
                    s.name, s.addr, hex(cur), hex(s.orig)))
                return
            end
        end
    end

    if total_enabled == 0 then
        log("LowSpecBoost: no features enabled; nothing written")
        return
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
    local bytes_total = 0
    for _, s in ipairs(plan) do
        memory.write(s.addr, s.new)
        local after = memory.read(s.addr, #s.new)
        written[#written + 1] = s
        bytes_total = bytes_total + #s.new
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
        "RESULT: installed LowSpecBoost v2 (%d site(s), %d already active, %d B inline, 0 cave bytes) "
        .. "[crowd_upd=%s props=%s dof=%s aud_draw=%s turf3d=%s shadows=%s]",
        #written, already, bytes_total,
        tostring(SKIP_CROWD_UPDATE), tostring(SKIP_SIDELINE_PROPS),
        tostring(SKIP_DEPTH_OF_FIELD), tostring(SKIP_AUDIENCE_RENDER),
        tostring(SKIP_3D_TURF), REDUCE_SHADOWS and (tostring(SHADOW_RES) .. "px") or "vanilla"))
    log("LowSpecBoost: pair with NoReplayLogo.lua + NoFoulReplay.lua to minimize .usm HDD stutter")
end

return m
