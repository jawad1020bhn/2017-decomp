-- PerfSuite.lua v1.1: Unified LowSpecBoost v2 + EngineOpt v4 + StateCache v1 in ONE Sider module
-- v1.1 fix: reduced m.init upvalues from 73 -> <=35 (LuaJIT 2.0/2.1 & Lua 5.1 hard cap is 60!).
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- Single drop-in replacement for:
--   LowSpecBoost.lua (v2) + EngineOpt.lua (v4) + StateCache.lua (v1)
-- Do NOT enable the 3 standalone files alongside PerfSuite.lua (use ONLY PerfSuite.lua).
-- Recommended sider.ini stack:
--     lua.module = "PerfSuite.lua"      -- all CPU, GPU, VRAM, LUT, post-FX, spinlock & sampler-cache wins
--     lua.module = "NoReplayLogo.lua"   -- smart max-2/match replay wipe (.usm HDD reduction)
--     lua.module = "NoFoulReplay.lua"   -- skips automatic foul/offside replays
--
-- Keeps stadium crowd 100% VISIBLE, keeps shadows ON (512px), keeps flat PlaneTurf pitch ON,
-- keeps 2D UI / menus / fonts / scoreboard / radar razor-sharp, and preserves 3D stadium rendering
-- on Intel HD Graphics (Celeron B815).
-- ZERO effect on gameplay, ball physics, player AI, referees, MatchAI, Master League, or saves.
--
-- Default footprint: 68 ops, 473 B total across 3 merged pillars (ONE atomic verify + rollback):
--   [1. LowSpecBoost v2 — 6 ops, 22 B inline, 0 cave B]
--     - match::mob::Main::Update       (0x02f7f411, ret 8): skips crowd state-machine updates
--     - match::mob::PropMain::Update   (0x02f7f677, ret 8): skips sideline props & AudienceAi
--     - Dx9PluginDepthOfField::Render  (0x03e1e93e, ret 4): skips DoF blur passes (replays/cutscenes)
--     - Dx9PluginTurf::Render          (0x03e30ab5, ret 4): skips 3D grass blades (keeps PlaneTurf)
--     - Dx9PluginShadowmap::Init       (0x03e2da26 & 0x03e2da3e): 1024/2048 -> 512px (shadows ON)
--     - Dx9PluginAudience::Render      (0x03e1c819, OFF by default): opt-in only (removes crowd!)
--
--   [2. EngineOpt v4 — 51 ops, 267 B incl. 43/60 B RT_BUDGET_CAVE]
--     - Global Bilinear + Point-Mip LUT (fcn_04199b0a code + live data: 6 ops, 0 cave B):
--       MINFILTER[ANISO=3] -> LINEAR (2), MIPFILTER[LINEAR=2 / ANISO=3] -> POINT (1)
--     - Dx9PluginMirror::Render        (0x03e32848, ret 4): skips planar reflections
--     - RT VRAM Budgeter               (0x03e1944c -> cave 0x03fee68d, 43/60 B):
--       Shrinks Mirror (0x80000005..06) & DoF blur chain (0x80000071..76) to 4x4.
--       Keeps 0x80000070 (shared MRT1 in fcn_03e270b7 "AudienceBillboard"), 0x80000004
--       (active Dx9PluginPlaneTurf), 0x80000002 (ModelShadow), and LightEffect RTs full-size!
--       Mirror, LightFX & DoF RT shrinking auto-guard on SKIP_MIRROR, SKIP_LIGHT_EFFECT &
--       SKIP_DEPTH_OF_FIELD respectively.
--     - 42 D3D9 spinlock loops         (0x0419580a..0x041a31f5): 4000 -> 64 before Sleep(1)
--     - Opt-in OFF by default: FORCE_MIP_LOD_BIAS (black 3D stadium on Intel HD!),
--       CLAMP_ANISOTROPY (redundant with BILINEAR_FILTER), MAX_MIP_LEVEL, SKIP_LIGHT_EFFECT
--       (UNSAFE: black 3D scene!), SKIP_AVG_LUMINANCE, HALF_MODELSHADOW_RT, SHRINK_TURF_RT.
--
--   [3. StateCache v1 — 11 ops, 184 B, 0% visual loss]
--     - D3D9 SetSamplerState dedup     (CACHE_PS @ 0x03ae5ea6 56 B, DEDUP_CAVE @ 0x045ea44a 42 B,
--       INVAL_CAVE @ 0x0387cc8f 48 B; hooks 0x0419a59d, 0x04197163, 0x04196b0a):
--       Skips redundant 13x SetSamplerState calls (+ D3DCREATE_MULTITHREADED CS lock/unlock)
--       on pixel stages 0..13; full 14-slot reset on every command-buffer flush + per-stage
--       reset on case 0x28. Leaves D3DCREATE_MULTITHREADED intact (required by thread 0x041a2623).
--     - 5 non-D3D9 CS spin sites       (0x02bc9b06, 0x03d62356/8b5/a0e/4daf): 4000 -> 64
--
-- Uses only: log, memory.read, memory.write, string, ipairs, pairs, table, tostring, type, math.floor.

local m = {}

-- ============================ settings ============================

local WRITE                = true   -- false = verify bytes and log only
local ENABLED              = true   -- master switch

-- [1] LowSpecBoost v2 (CPU + GPU + reduced shadows)
local SKIP_CROWD_UPDATE    = true   -- freeze match::mob::Main::Update
local SKIP_SIDELINE_PROPS  = true   -- freeze match::mob::PropMain::Update
local SKIP_DEPTH_OF_FIELD  = true   -- skip Dx9PluginDepthOfField::Render (replays/cutscenes)
local SKIP_3D_TURF         = true   -- skip Dx9PluginTurf::Render (keeps flat PlaneTurf pitch)
local REDUCE_SHADOWS       = true   -- ONLY reduce shadowmap resolution (keeps shadows ON)
local SHADOW_RES           = 512    -- allowed: 256, 512, 1024, 2048 (never disables shadows)
local SKIP_AUDIENCE_RENDER = false  -- OPT-IN only: true removes stadium crowd completely!

-- [2] EngineOpt v4 (bilinear LUT, post-FX, VRAM RT budgeter, D3D9 spinlocks)
local FORCE_MIP_LOD_BIAS   = false  -- OFF by default: caused black 3D stadium on Intel HD!
local MIP_LOD_BIAS         = "1.0"  -- allowed: "0.0", "0.5", "1.0", "1.5", "2.0"
local CLAMP_ANISOTROPY     = false  -- OFF by default: BILINEAR_FILTER=true already removes ANISO
local MAX_ANISOTROPY       = 1      -- allowed: 1, 2, 4
local MAX_MIP_LEVEL        = 0      -- 0 = off (recommended), 1 = ultra (skip mip 0 on 3D textures)
local BILINEAR_FILTER      = true   -- trilinear/aniso LUT -> bilinear + point mip (2x less bandwidth)

local SKIP_MIRROR          = true   -- skip Dx9PluginMirror::Render (planar reflections)
local SKIP_LIGHT_EFFECT    = false  -- UNSAFE (DO NOT enable): black 3D scene (HUD-only)!
local SKIP_AVG_LUMINANCE   = false  -- opt-in: skip HDR auto-exposure (may lock brightness)

local SHRINK_UNUSED_RT     = true   -- master switch for fcn_03e1944c RT budgeter
local HALF_MODELSHADOW_RT  = false  -- opt-in: fcn_03e2cad9 binds 0x80000002 with full-res Scene DS
local SHRINK_MIRROR_RT     = true   -- 4x4 Mirror RTs (auto-guarded on SKIP_MIRROR)
local SHRINK_LIGHTFX_RT    = true   -- 4x4 LightEffect RTs (auto-guarded on SKIP_LIGHT_EFFECT)
local SHRINK_DOF_RT        = true   -- 4x4 DoF blur RTs 0x80000071..76 (auto-guarded on SKIP_DEPTH_OF_FIELD)
local SHRINK_TURF_RT       = false  -- OFF: 0x80000004 belongs to active Dx9PluginPlaneTurf!

local TUNE_SPINLOCKS       = true   -- reduce 42 D3D9 busy-spin loops before Sleep(1)
local SPINLOCK_LIMIT       = 64     -- allowed: 16..4000 (4000 = vanilla)

-- [3] StateCache v1 (zero-visual-loss sampler dedup + non-D3D9 CS spin tuning)
local DEDUP_SAMPLER_STATES = true   -- skip redundant 13x SetSamplerState calls (0% visual loss)
local TUNE_CS_SPINCOUNT    = true   -- 4000 -> CS_SPIN_COUNT on 5 non-D3D9 CS init sites
local CS_SPIN_COUNT        = 64     -- allowed: 16..4000 (4000 = vanilla)

-- ======================= end of settings =========================
-- Constants and helpers are packed into tables (`A`, `H`) to stay well under
-- LuaJIT 2.0/2.1 & Lua 5.1's hard limit of 60 upvalues per function!

local A = {
    -- LowSpecBoost constants
    VALID_SHADOW_RES = {
        [256]  = "\xbb\x00\x01\x00\x00",  -- mov ebx, 0x100
        [512]  = "\xbb\x00\x02\x00\x00",  -- mov ebx, 0x200
        [1024] = "\xbb\x00\x04\x00\x00",  -- mov ebx, 0x400 (vanilla Medium)
        [2048] = "\xbb\x00\x08\x00\x00",  -- mov ebx, 0x800 (vanilla High)
    },

    -- EngineOpt constants
    MIPBIAS_CAVE         = 0x03eeafd0,
    MAXMIP_CAVE          = 0x0419e676,
    MAXANISO_CAVE        = 0x0419d53e,
    RT_BUDGET_CAVE       = 0x03fee68d,
    RT_BUDGET_CAVE_MAX   = 60,

    MIPBIAS_HOOK         = 0x0419a653,
    MAXMIP_HOOK          = 0x0419a665,
    MAXANISO_HOOK        = 0x0419a677,
    RT_FACTORY_HOOK      = 0x03e1944c,

    LUT_MIN_ANISO_CODE   = 0x04199be5,
    LUT_MIP_LINEAR_CODE  = 0x04199c04,
    LUT_MIP_ANISO_CODE   = 0x04199c0a,
    LUT_MIN_ANISO_DATA   = 0x026c9cf8,
    LUT_MIP_LINEAR_DATA  = 0x026c9cbc,
    LUT_MIP_ANISO_DATA   = 0x026c9cc0,

    MIRROR_RENDER        = 0x03e32848,
    LIGHTEFFECT_RENDER   = 0x03e3977f,
    AVGLUM_RENDER        = 0x03e34e99,

    VALID_MIP_BIAS = {
        ["0.0"] = 0x00000000,
        ["0.5"] = 0x3f000000,
        ["1.0"] = 0x3f800000,
        ["1.5"] = 0x3fc00000,
        ["2.0"] = 0x40000000,
    },

    -- StateCache constants
    CACHE_PS             = 0x03ae5ea6,
    DEDUP_CAVE           = 0x045ea44a,
    INVAL_CAVE           = 0x0387cc8f,
    INVAL_ENTRY_B_OFF    = 24,
    CACHE_SLOTS          = 14,
    CACHE_BYTES          = 14 * 4,

    SAMPLER_ENTRY_HOOK   = 0x0419a59d,
    FLUSH_CALL_HOOK      = 0x04197163,
    FLUSH_TARGET         = 0x04195c41,
    CASE28_HOOK          = 0x04196b0a,

    CS_SPIN_ADDRS = {
        0x02bc9b06,  -- 02b.c.xz InitializeCriticalSectionAndSpinCount(param_1, 4000)
        0x03d62356,  -- 03d.c.xz InitializeCriticalSectionAndSpinCount(0x2694b0c, 4000)
        0x03d628b5,  -- 03d.c.xz
        0x03d62a0e,  -- 03d.c.xz
        0x03d64daf,  -- 03d.c.xz
    },
}

local SPINLOCK_CMP_ADDRS = {
    0x0419580a, 0x04195865, 0x04195953, 0x04195ac2, 0x0419710d, 0x041974ab,
    0x0419751b, 0x0419779c, 0x041987a7, 0x04198a19, 0x04198ab7, 0x04198b16,
    0x04198b96, 0x04199244, 0x041999c8, 0x0419c299, 0x0419c3ce, 0x0419d17e,
    0x0419d293, 0x0419e023, 0x0419e864, 0x0419e9fd, 0x0419fb48, 0x0419feb3,
    0x0419ffd2, 0x041a0070, 0x041a02f2, 0x041a0383, 0x041a1c91, 0x041a1df5,
    0x041a1f37, 0x041a2082, 0x041a2695, 0x041a28d4, 0x041a299b, 0x041a29f4,
    0x041a2e9f, 0x041a2f0f, 0x041a3008, 0x041a30c7, 0x041a3199, 0x041a31f5,
}

local H = {}

function H.le32(v)
    v = v % 4294967296
    local b0 = v % 256; v = (v - b0) / 256
    local b1 = v % 256; v = (v - b1) / 256
    local b2 = v % 256; v = (v - b2) / 256
    local b3 = v % 256
    return string.char(b0, b1, b2, b3)
end

function H.jmp_rel32(src, dst)
    return "\xe9" .. H.le32((dst - (src + 5)) % 4294967296)
end

function H.call_rel32(src, dst)
    return "\xe8" .. H.le32((dst - (src + 5)) % 4294967296)
end

function H.hex(s)
    local out = {}
    for i = 1, #s do
        out[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(out)
end

function H.is_valid_shadow_bytes(b)
    for _, v in pairs(A.VALID_SHADOW_RES) do
        if b == v then return true end
    end
    return false
end

function H.is_valid_spin_imm(b)
    if #b ~= 4 then return false end
    local v = string.byte(b, 1)
            + string.byte(b, 2) * 256
            + string.byte(b, 3) * 65536
            + string.byte(b, 4) * 16777216
    return v >= 16 and v <= 4000
end

function H.same_cave_shape(cur, template, imm_offsets, imm_len)
    if #cur ~= #template then return false end
    local skip = {}
    local n = imm_len or 4
    for _, off in ipairs(imm_offsets) do
        for k = 0, n - 1 do skip[off + k] = true end
    end
    for i = 1, #cur do
        if not skip[i] and string.byte(cur, i) ~= string.byte(template, i) then
            return false
        end
    end
    return true
end

function H.build_mipbias_cave(bias_bits)
    return "\x8b\x4f\x1c"
        .. "\x83\x7f\x18\x00"
        .. "\x74\x11"
        .. "\x85\xc9"
        .. "\x78\x08"
        .. "\x81\xf9" .. H.le32(bias_bits)
        .. "\x73\x05"
        .. "\xb9" .. H.le32(bias_bits)
        .. "\x8b\x06"
        .. H.jmp_rel32(A.MIPBIAS_CAVE + 28, A.MIPBIAS_HOOK + 5)
end

function H.build_maxmip_cave(max_mip)
    return "\x8b\x4f\x20"
        .. "\x83\x7f\x18\x00"
        .. "\x74\x08"
        .. "\x83\xf9" .. string.char(max_mip)
        .. "\x73\x03"
        .. "\x6a" .. string.char(max_mip) .. "\x59"
        .. "\x8b\x06"
        .. H.jmp_rel32(A.MAXMIP_CAVE + 19, A.MAXMIP_HOOK + 5)
end

function H.build_maxaniso_cave(max_aniso)
    return "\x8b\x4f\x24"
        .. "\x83\xf9" .. string.char(max_aniso)
        .. "\x76\x03"
        .. "\x6a" .. string.char(max_aniso) .. "\x59"
        .. "\x8b\x06"
        .. H.jmp_rel32(A.MAXANISO_CAVE + 13, A.MAXANISO_HOOK + 5)
end

function H.build_rt_budget_cave(half_shadow, s_turf, s_mirror, s_lightfx, s_dof)
    local ranges = {}
    if s_turf and s_mirror then
        ranges[#ranges + 1] = { 0x80000004, 0x80000006 }
    elseif s_turf then
        ranges[#ranges + 1] = { 0x80000004, 0x80000004 }
    elseif s_mirror then
        ranges[#ranges + 1] = { 0x80000005, 0x80000006 }
    end
    if s_lightfx and s_dof then
        ranges[#ranges + 1] = { 0x80000020, 0x8000006f }
        ranges[#ranges + 1] = { 0x80000071, 0x80000076 }
    elseif s_lightfx then
        ranges[#ranges + 1] = { 0x80000020, 0x8000006f }
    elseif s_dof then
        ranges[#ranges + 1] = { 0x80000071, 0x80000076 }
    end

    local b = {}
    local function emit(s)
        for i = 1, #s do b[#b + 1] = string.byte(s, i) end
    end

    emit("\x8b\x44\x24\x0c")  -- mov eax, [esp + 0x0c] (rt_id)

    local cur_base = 0
    local j_not_ms = nil
    local j_jmp_done = {}
    local j_done = {}

    if half_shadow then
        emit("\x2d" .. H.le32(0x80000002))
        cur_base = 0x80000002
        j_not_ms = #b + 1
        emit("\x75\x00")
        emit("\xd1\x6c\x24\x10")
        emit("\xd1\x6c\x24\x14")
        j_jmp_done[#j_jmp_done + 1] = #b + 1
        emit("\xeb\x00")
    end

    local check_ranges = #b
    if j_not_ms then
        b[j_not_ms + 1] = check_ranges - (j_not_ms + 1)
    end

    local j_shrink = {}
    for idx, r in ipairs(ranges) do
        local lo, hi = r[1], r[2]
        local delta = lo - cur_base
        if cur_base == 0 then
            emit("\x2d" .. H.le32(delta))
        else
            emit("\x83\xe8" .. string.char(delta))
        end
        cur_base = lo
        emit("\x83\xf8" .. string.char(hi - lo))
        if idx < #ranges then
            j_shrink[#j_shrink + 1] = #b + 1
            emit("\x76\x00")
        else
            j_done[#j_done + 1] = #b + 1
            emit("\x77\x00")
        end
    end

    local shrink = #b
    for _, pos in ipairs(j_shrink) do
        b[pos + 1] = shrink - (pos + 1)
    end

    if #ranges > 0 then
        emit("\xb0\x04")
        emit("\x89\x44\x24\x10")
        emit("\x89\x44\x24\x14")
    end

    local done = #b
    for _, pos in ipairs(j_done) do
        b[pos + 1] = done - (pos + 1)
    end
    for _, pos in ipairs(j_jmp_done) do
        b[pos + 1] = done - (pos + 1)
    end

    emit("\x55\x89\xe5\x8b\x55\x20")
    emit(H.jmp_rel32(A.RT_BUDGET_CAVE + #b, A.RT_FACTORY_HOOK + 6))

    local out = {}
    for i = 1, #b do out[i] = string.char(b[i]) end
    return table.concat(out)
end

function H.build_dedup_cave()
    local b = "\x8b\x44\x24\x08"
        .. "\x83\xf8" .. string.char(A.CACHE_SLOTS)
        .. "\x73\x14"
        .. "\x8b\x4c\x24\x0c"
        .. "\x39\x0c\x85" .. H.le32(A.CACHE_PS)
        .. "\x74\x13"
        .. "\x89\x0c\x85" .. H.le32(A.CACHE_PS)
        .. "\x55\x89\xe5\x53\x8b\x5d\x0c"
    b = b .. H.jmp_rel32(A.DEDUP_CAVE + #b, A.SAMPLER_ENTRY_HOOK + 7)
    b = b .. "\xc3"
    return b
end

function H.build_inval_cave()
    local a = "\x50\x51\x57"
        .. "\xfc"
        .. "\x31\xc0"
        .. "\x6a" .. string.char(A.CACHE_SLOTS) .. "\x59"
        .. "\xbf" .. H.le32(A.CACHE_PS)
        .. "\xf3\xab"
        .. "\x5f\x59\x58"
    a = a .. H.jmp_rel32(A.INVAL_CAVE + #a, A.FLUSH_TARGET)

    local b = "\x83\xf8" .. string.char(A.CACHE_SLOTS)
        .. "\x73\x08"
        .. "\x83\x24\x85" .. H.le32(A.CACHE_PS) .. "\x00"
        .. "\x8b\x8a\x14\x01\x00\x00"
    b = b .. H.jmp_rel32(A.INVAL_CAVE + #a + #b, A.CASE28_HOOK + 6)
    return a .. b
end

function m.init(ctx)
    log("PerfSuite v1.1: LowSpecBoost v2 + EngineOpt v4 + StateCache v1 (unified module)")

    -- Validate all config types
    local bools = {
        WRITE, ENABLED,
        SKIP_CROWD_UPDATE, SKIP_SIDELINE_PROPS, SKIP_DEPTH_OF_FIELD,
        SKIP_3D_TURF, REDUCE_SHADOWS, SKIP_AUDIENCE_RENDER,
        FORCE_MIP_LOD_BIAS, CLAMP_ANISOTROPY, BILINEAR_FILTER,
        SKIP_MIRROR, SKIP_LIGHT_EFFECT, SKIP_AVG_LUMINANCE,
        SHRINK_UNUSED_RT, HALF_MODELSHADOW_RT, SHRINK_MIRROR_RT,
        SHRINK_LIGHTFX_RT, SHRINK_DOF_RT, SHRINK_TURF_RT,
        TUNE_SPINLOCKS, DEDUP_SAMPLER_STATES, TUNE_CS_SPINCOUNT,
    }
    for i = 1, #bools do
        if type(bools[i]) ~= "boolean" then
            log("PerfSuite: INVALID CONFIG - all feature toggles must be boolean; nothing written")
            return
        end
    end
    if REDUCE_SHADOWS and A.VALID_SHADOW_RES[SHADOW_RES] == nil then
        log("PerfSuite: INVALID SHADOW_RES (" .. tostring(SHADOW_RES) .. "); allowed: 256, 512, 1024, 2048")
        return
    end
    if FORCE_MIP_LOD_BIAS and A.VALID_MIP_BIAS[MIP_LOD_BIAS] == nil then
        log("PerfSuite: INVALID MIP_LOD_BIAS (" .. tostring(MIP_LOD_BIAS) .. "); nothing written")
        return
    end
    if CLAMP_ANISOTROPY and (MAX_ANISOTROPY ~= 1 and MAX_ANISOTROPY ~= 2 and MAX_ANISOTROPY ~= 4) then
        log("PerfSuite: INVALID MAX_ANISOTROPY (" .. tostring(MAX_ANISOTROPY) .. "); allowed: 1, 2, 4")
        return
    end
    if type(MAX_MIP_LEVEL) ~= "number" or MAX_MIP_LEVEL < 0 or MAX_MIP_LEVEL > 2 or MAX_MIP_LEVEL ~= math.floor(MAX_MIP_LEVEL) then
        log("PerfSuite: INVALID MAX_MIP_LEVEL (" .. tostring(MAX_MIP_LEVEL) .. "); allowed: 0, 1, 2")
        return
    end
    if TUNE_SPINLOCKS and (type(SPINLOCK_LIMIT) ~= "number" or SPINLOCK_LIMIT < 16 or SPINLOCK_LIMIT > 4000 or SPINLOCK_LIMIT ~= math.floor(SPINLOCK_LIMIT)) then
        log("PerfSuite: INVALID SPINLOCK_LIMIT (" .. tostring(SPINLOCK_LIMIT) .. "); allowed: 16..4000")
        return
    end
    if TUNE_CS_SPINCOUNT and (type(CS_SPIN_COUNT) ~= "number" or CS_SPIN_COUNT < 16 or CS_SPIN_COUNT > 4000 or CS_SPIN_COUNT ~= math.floor(CS_SPIN_COUNT)) then
        log("PerfSuite: INVALID CS_SPIN_COUNT (" .. tostring(CS_SPIN_COUNT) .. "); allowed: 16..4000")
        return
    end
    if not ENABLED then
        log("PerfSuite: disabled; nothing written")
        return
    end

    local ops = {}
    local already = 0

    local function check_and_add(name, addr, orig, new, accept_fn)
        local cur = memory.read(addr, #new)
        if not cur or #cur ~= #new then
            log(string.format("PerfSuite: read failed at %s (0x%08x); nothing written", name, addr))
            return false
        end
        if cur == new then
            already = already + 1
            return true
        end
        if cur == orig or (accept_fn and accept_fn(cur)) then
            ops[#ops + 1] = { name = name, addr = addr, orig = cur, new = new }
            return true
        end
        log(string.format("PerfSuite: unexpected bytes at %s (0x%08x): got %s; nothing written",
            name, addr, H.hex(cur)))
        return false
    end

    -- ================= [1] LowSpecBoost v2 (inline, 0 cave bytes) =================
    local sh_new = A.VALID_SHADOW_RES[SHADOW_RES]
    local lsb_sites = {
        { name = "MOB_MAIN_UPDATE", on = SKIP_CROWD_UPDATE,    addr = 0x02f7f411, orig = "\x55\x89\xe5", new = "\xc2\x08\x00" },
        { name = "MOB_PROP_UPDATE", on = SKIP_SIDELINE_PROPS,  addr = 0x02f7f677, orig = "\x55\x89\xe5", new = "\xc2\x08\x00" },
        { name = "DOF_RENDER",      on = SKIP_DEPTH_OF_FIELD,  addr = 0x03e1e93e, orig = "\x53\x89\xe3", new = "\xc2\x04\x00" },
        { name = "AUDIENCE_RENDER", on = SKIP_AUDIENCE_RENDER, addr = 0x03e1c819, orig = "\x55\x89\xe5", new = "\xc2\x04\x00" },
        { name = "TURF_RENDER",     on = SKIP_3D_TURF,         addr = 0x03e30ab5, orig = "\x53\x89\xe3", new = "\xc2\x04\x00" },
        { name = "SHADOW_MED_RES",  on = REDUCE_SHADOWS,       addr = 0x03e2da26, orig = "\xbb\x00\x04\x00\x00", new = sh_new, accept = H.is_valid_shadow_bytes },
        { name = "SHADOW_HIGH_RES", on = REDUCE_SHADOWS,       addr = 0x03e2da3e, orig = "\xbb\x00\x08\x00\x00", new = sh_new, accept = H.is_valid_shadow_bytes },
    }
    for _, s in ipairs(lsb_sites) do
        if s.on then
            if not check_and_add(s.name, s.addr, s.orig, s.new, s.accept) then return end
        end
    end

    -- ================= [2] EngineOpt v4 (LUT, post-FX, RT budgeter, D3D9 spinlocks) =================
    if FORCE_MIP_LOD_BIAS then
        local cave = H.build_mipbias_cave(A.VALID_MIP_BIAS[MIP_LOD_BIAS])
        if not check_and_add("MIPBIAS_CAVE", A.MIPBIAS_CAVE, string.rep("\0", #cave), cave, function(c)
            return H.same_cave_shape(c, cave, { 16, 23 })
        end) then return end
        if not check_and_add("MIPBIAS_HOOK", A.MIPBIAS_HOOK, "\x8b\x4f\x1c\x8b\x06", H.jmp_rel32(A.MIPBIAS_HOOK, A.MIPBIAS_CAVE)) then return end
    end

    if MAX_MIP_LEVEL > 0 then
        local cave = H.build_maxmip_cave(MAX_MIP_LEVEL)
        if not check_and_add("MAXMIP_CAVE", A.MAXMIP_CAVE, string.rep("\xcc", #cave), cave, function(c)
            return H.same_cave_shape(c, cave, { 12, 15 }, 1)
        end) then return end
        if not check_and_add("MAXMIP_HOOK", A.MAXMIP_HOOK, "\x8b\x4f\x20\x8b\x06", H.jmp_rel32(A.MAXMIP_HOOK, A.MAXMIP_CAVE)) then return end
    end

    if CLAMP_ANISOTROPY then
        local cave = H.build_maxaniso_cave(MAX_ANISOTROPY)
        if not check_and_add("MAXANISO_CAVE", A.MAXANISO_CAVE, string.rep("\xcc", #cave), cave, function(c)
            return H.same_cave_shape(c, cave, { 6, 9 }, 1)
        end) then return end
        if not check_and_add("MAXANISO_HOOK", A.MAXANISO_HOOK, "\x8b\x4f\x24\x8b\x06", H.jmp_rel32(A.MAXANISO_HOOK, A.MAXANISO_CAVE)) then return end
    end

    if BILINEAR_FILTER then
        if not check_and_add("LUT_MIN_ANISO_CODE",  A.LUT_MIN_ANISO_CODE,  "\x89\x0d\xf8\x9c\x6c\x02", "\x89\x15\xf8\x9c\x6c\x02") then return end
        if not check_and_add("LUT_MIP_LINEAR_CODE", A.LUT_MIP_LINEAR_CODE, "\x89\x15\xbc\x9c\x6c\x02", "\x89\x05\xbc\x9c\x6c\x02") then return end
        if not check_and_add("LUT_MIP_ANISO_CODE",  A.LUT_MIP_ANISO_CODE,  "\x89\x0d\xc0\x9c\x6c\x02", "\x89\x05\xc0\x9c\x6c\x02") then return end
        local zero4 = H.le32(0)
        if not check_and_add("LUT_MIN_ANISO_DATA",  A.LUT_MIN_ANISO_DATA,  H.le32(3), H.le32(2), function(c) return c == zero4 end) then return end
        if not check_and_add("LUT_MIP_LINEAR_DATA", A.LUT_MIP_LINEAR_DATA, H.le32(2), H.le32(1), function(c) return c == zero4 end) then return end
        if not check_and_add("LUT_MIP_ANISO_DATA",  A.LUT_MIP_ANISO_DATA,  H.le32(3), H.le32(1), function(c) return c == zero4 end) then return end
    end

    if SKIP_MIRROR then
        if not check_and_add("MIRROR_RENDER", A.MIRROR_RENDER, "\x53\x89\xe3", "\xc2\x04\x00") then return end
    end
    if SKIP_LIGHT_EFFECT then
        if not check_and_add("LIGHTEFFECT_RENDER", A.LIGHTEFFECT_RENDER, "\x55\x89\xe5", "\xc2\x04\x00") then return end
    end
    if SKIP_AVG_LUMINANCE then
        if not check_and_add("AVGLUM_RENDER", A.AVGLUM_RENDER, "\x53\x89\xe3", "\xc2\x04\x00") then return end
    end

    -- Auto-guards: Mirror/LightFX/DoF RTs only shrink when their matching Render pass is skipped!
    local eff_mirror  = SHRINK_UNUSED_RT and SHRINK_MIRROR_RT and SKIP_MIRROR
    local eff_lightfx = SHRINK_UNUSED_RT and SHRINK_LIGHTFX_RT and SKIP_LIGHT_EFFECT
    local eff_dof     = SHRINK_UNUSED_RT and SHRINK_DOF_RT and SKIP_DEPTH_OF_FIELD
    local eff_turf    = SHRINK_UNUSED_RT and SHRINK_TURF_RT
    local eff_shadow  = SHRINK_UNUSED_RT and HALF_MODELSHADOW_RT
    if eff_shadow or eff_turf or eff_mirror or eff_lightfx or eff_dof then
        local rt_cave = H.build_rt_budget_cave(eff_shadow, eff_turf, eff_mirror, eff_lightfx, eff_dof)
        if #rt_cave > A.RT_BUDGET_CAVE_MAX then
            log(string.format("PerfSuite: RT_BUDGET_CAVE overflow (%d > %d); nothing written", #rt_cave, A.RT_BUDGET_CAVE_MAX))
            return
        end
        local rt_padded = rt_cave .. string.rep("\xcc", A.RT_BUDGET_CAVE_MAX - #rt_cave)
        local rt_empty  = string.rep("\xcc", A.RT_BUDGET_CAVE_MAX)
        if not check_and_add("RT_BUDGET_CAVE", A.RT_BUDGET_CAVE, rt_empty, rt_padded, function(c)
            return string.sub(c, 1, 4) == "\x8b\x44\x24\x0c"
        end) then return end
        if not check_and_add("RT_FACTORY_HOOK", A.RT_FACTORY_HOOK, "\x55\x89\xe5\x8b\x55\x20", H.jmp_rel32(A.RT_FACTORY_HOOK, A.RT_BUDGET_CAVE) .. "\x90") then return end
    end

    if TUNE_SPINLOCKS then
        local spin_orig = H.le32(4000)
        local spin_new  = H.le32(SPINLOCK_LIMIT)
        for i, cmp_addr in ipairs(SPINLOCK_CMP_ADDRS) do
            local hdr = memory.read(cmp_addr, 2)
            if not hdr or #hdr ~= 2 or string.byte(hdr, 1) ~= 0x81 or (string.byte(hdr, 2) ~= 0xfe and string.byte(hdr, 2) ~= 0xff) then
                log(string.format("PerfSuite: unexpected spinlock opcode at 0x%08x; nothing written", cmp_addr))
                return
            end
            if not check_and_add("SPINLOCK_" .. i, cmp_addr + 2, spin_orig, spin_new, H.is_valid_spin_imm) then
                return
            end
        end
    end

    -- ================= [3] StateCache v1 (zero-visual-loss sampler dedup + CS spins) =================
    if DEDUP_SAMPLER_STATES then
        local cache_empty = string.rep("\xcc", A.CACHE_BYTES)
        local cache_zero  = string.rep("\0", A.CACHE_BYTES)
        local cur_cache = memory.read(A.CACHE_PS, A.CACHE_BYTES)
        if not cur_cache or #cur_cache ~= A.CACHE_BYTES then
            log(string.format("PerfSuite: read failed at CACHE_PS (0x%08x); nothing written", A.CACHE_PS))
            return
        end
        local cur_hook = memory.read(A.SAMPLER_ENTRY_HOOK, 7)
        local dedup_hook = H.jmp_rel32(A.SAMPLER_ENTRY_HOOK, A.DEDUP_CAVE) .. "\x90\x90"
        if cur_hook == dedup_hook then
            already = already + 2  -- CACHE_PS (live runtime state) + SAMPLER_ENTRY_HOOK
        elseif cur_cache == cache_empty then
            ops[#ops + 1] = { name = "CACHE_PS", addr = A.CACHE_PS, orig = cur_cache, new = cache_zero }
        else
            log(string.format("PerfSuite: unexpected bytes at CACHE_PS (0x%08x); nothing written", A.CACHE_PS))
            return
        end

        local dedup = H.build_dedup_cave()
        if not check_and_add("DEDUP_CAVE", A.DEDUP_CAVE, string.rep("\xcc", #dedup), dedup) then return end

        local inval = H.build_inval_cave()
        if not check_and_add("INVAL_CAVE", A.INVAL_CAVE, string.rep("\xcc", #inval), inval) then return end

        if cur_hook ~= dedup_hook then
            if not check_and_add("SAMPLER_ENTRY_HOOK", A.SAMPLER_ENTRY_HOOK, "\x55\x89\xe5\x53\x8b\x5d\x0c", dedup_hook) then return end
        end
        if not check_and_add("FLUSH_CALL_HOOK", A.FLUSH_CALL_HOOK, H.call_rel32(A.FLUSH_CALL_HOOK, A.FLUSH_TARGET), H.call_rel32(A.FLUSH_CALL_HOOK, A.INVAL_CAVE)) then return end
        if not check_and_add("CASE28_HOOK", A.CASE28_HOOK, "\x8b\x8a\x14\x01\x00\x00", H.jmp_rel32(A.CASE28_HOOK, A.INVAL_CAVE + A.INVAL_ENTRY_B_OFF) .. "\x90") then return end
    end

    if TUNE_CS_SPINCOUNT then
        local spin_orig = H.le32(4000)
        local spin_new  = H.le32(CS_SPIN_COUNT)
        for i, addr in ipairs(A.CS_SPIN_ADDRS) do
            local op = memory.read(addr, 1)
            if not op or string.byte(op, 1) ~= 0x68 then
                log(string.format("PerfSuite: unexpected push opcode at 0x%08x; nothing written", addr))
                return
            end
            if not check_and_add("CS_SPIN_" .. i, addr + 1, spin_orig, spin_new, H.is_valid_spin_imm) then
                return
            end
        end
    end

    if #ops == 0 and already == 0 then
        log("PerfSuite: no features enabled; nothing written")
        return
    end
    if #ops == 0 then
        log(string.format("PerfSuite: already active (%d op(s) match); nothing to write", already))
        return
    end
    if not WRITE then
        log(string.format("PerfSuite: WRITE = false; all checks passed (%d op(s) ready, %d already active)",
            #ops, already))
        return
    end

    local written = {}
    local bytes_total = 0
    for _, op in ipairs(ops) do
        memory.write(op.addr, op.new)
        local after = memory.read(op.addr, #op.new)
        written[#written + 1] = op
        bytes_total = bytes_total + #op.new
        if after ~= op.new then
            for i = #written, 1, -1 do
                local w = written[i]
                memory.write(w.addr, w.orig)
            end
            log(string.format("PerfSuite: write verify failed at %s (0x%08x); rolled back %d write(s)",
                op.name, op.addr, #written))
            return
        end
    end

    log(string.format(
        "RESULT: installed PerfSuite v1.1 (%d op(s), %d already active, %d B total) "
        .. "[crowd=%s props=%s dof=%s turf3d=%s shadows=%s aud_draw=%s "
        .. "bilinear=%s rt_budget=%s(ms=%s,m=%s,lfx=%s,dof=%s,turf=%s) mirror_skip=%s spin=%s "
        .. "sampler_dedup=%s cs_spin=%s mip_bias=%s max_aniso=%s]",
        #written, already, bytes_total,
        tostring(SKIP_CROWD_UPDATE), tostring(SKIP_SIDELINE_PROPS),
        tostring(SKIP_DEPTH_OF_FIELD), tostring(SKIP_3D_TURF),
        REDUCE_SHADOWS and (tostring(SHADOW_RES) .. "px") or "vanilla",
        tostring(SKIP_AUDIENCE_RENDER),
        tostring(BILINEAR_FILTER),
        tostring(eff_shadow or eff_turf or eff_mirror or eff_lightfx or eff_dof),
        tostring(eff_shadow), tostring(eff_mirror), tostring(eff_lightfx), tostring(eff_dof), tostring(eff_turf),
        tostring(SKIP_MIRROR),
        TUNE_SPINLOCKS and tostring(SPINLOCK_LIMIT) or "4000",
        tostring(DEDUP_SAMPLER_STATES),
        TUNE_CS_SPINCOUNT and tostring(CS_SPIN_COUNT) or "4000",
        FORCE_MIP_LOD_BIAS and ("+" .. MIP_LOD_BIAS) or "off",
        CLAMP_ANISOTROPY and tostring(MAX_ANISOTROPY) or "off"))
    log("PerfSuite: pair with NoReplayLogo.lua + NoFoulReplay.lua (do NOT load LowSpecBoost/EngineOpt/StateCache separately)")
end

return m
