-- EngineOpt.lua v5: VODKA-inspired D3D9 memory, VRAM, bandwidth & post-FX optimizer
-- v5 fix: defaulted TUNE_SPINLOCKS = false after real Celeron B815 2c/2t testing confirmed
--   much better FPS without throttling 42 D3D9 loops from 4000 -> 64 before Sleep(1).
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- Keeps the stadium crowd 100% VISIBLE, keeps shadows ON (reduced), keeps flat pitch ON,
-- and keeps 2D UI / menus / fonts / scoreboard / radar razor-sharp!
-- ZERO effect on gameplay, physics, player AI, referees, MatchAI, Master League, or saves.
--
-- Four real, decompilation-verified engine pillars (all v4==v5):
--   1. Texture Bandwidth, Bilinear LUT & Mipmap LOD Bias (VODKA "Texture Detail -1 / -2")
--      a) Hooks IDirect3DDevice9::SetSamplerState (fcn_0419a59d, 352/352 B v4==v5):
--         - D3DSAMP_MIPMAPLODBIAS (0x0419a653 -> cave 0x03eeafd0, 33 B): OPT-IN FALSE!
--           Confirmed in-game on Intel HD (Celeron B815): enabling the SetSamplerState
--           LOD-bias/aniso hook pair caused a black 3D stadium (menus/HUD stayed normal).
--         - D3DSAMP_MAXANISOTROPY (0x0419a677 -> cave 0x0419d53e, 18 B): OPT-IN FALSE!
--           Redundant with BILINEAR_FILTER=true (which already eliminates ANISO in the LUT).
--         - D3DSAMP_MAXMIPLEVEL (0x0419a665 -> cave 0x0419e676, 24 B, opt-in 0=off):
--           When set to 1+, skips mip level 0 on mip-filtered 3D textures (ultra mode).
--      b) Global Trilinear -> Bilinear + Point-Mip LUT patch (fcn_04199b0a, 0 cave B):
--         - 0x04199be5: MINFILTER[ANISO=3] -> D3DTEXF_LINEAR (2)
--         - 0x04199c04: MIPFILTER[LINEAR=2] -> D3DTEXF_POINT (1)  (8 -> 4 texel reads!)
--         - 0x04199c0a: MIPFILTER[ANISO=3] -> D3DTEXF_POINT (1)
--         Also writes live LUT dwords (0x026c9cf8, 0x026c9cbc, 0x026c9cc0) in case Sider
--         loads after D3D9 init. Halves Intel HD DDR3 texture bandwidth with mipmaps ON!
--
--   2. Heavy cobra::rs Post-FX Passes & Unused Render-Target VRAM Recovery
--      a) Skips post-FX Render passes (3 B each, __thiscall ret 4):
--         - Dx9PluginMirror::Render           (0x03e32848): planar reflections (safe)
--         - Dx9PluginLightEffect::Render      (0x03e3977f): OFF by default! Also runs
--           AvgLum bind (fcn_03e2e56e), lighting consts (fcn_03e2e709), HDR composite
--           (fcn_03e37bc1), and pass 0x30 (fcn_03e372d1) -> ret 4 turns 3D scene BLACK
--           while 2D HUD stays visible!
--         - Dx9PluginAverageLuminance::Render (0x03e34e99): opt-in false (auto-exposure)
--      b) VRAM Render-Target Budgeter (fcn_03e1944c -> cave 0x03fee68d, 58/60 B):
--         Even when Render() is skipped, Init() / OnReset() still allocate 18+ full/half-res
--         HDR and depth-stencil RTs in shared DDR3 RAM! Instead of returning NULL (unsafe),
--         clamps skipped RT dimensions to 4x4 (valid power-of-2 handle, >99.99% VRAM saved)
--         and halves ModelShadow (0x80000002 -> w/2 x h/2, 75% less VRAM, shadows stay ON!):
--         - 0x80000002:       ModelShadow (kept full-size by default; bound with full-res Scene DS in fcn_03e2cad9)
--         - 0x80000004:       PlaneTurf (kept full-size by default! Owned by Dx9PluginPlaneTurf, NOT Dx9PluginTurf!)
--         - 0x80000005..0x06: Mirror (2 RTs incl. depth)   -> 4x4
--         - 0x80000020..0x6f: LightEffect (kept full-size while SKIP_LIGHT_EFFECT=false)
--         - 0x80000070:       SHARED RT (kept full-size! MRT1 + sampler 3 in fcn_03e270b7 "AudienceBillboard"!)
--         - 0x80000071..0x76: DoF blur chain (6 RTs)       -> 4x4
--         Active scene/audience/UI RTs (0x80000000, 0x8000000a, 0x80000010, 0) untouched!
--         Mirror/LightFX RT shrinking auto-guards on SKIP_MIRROR / SKIP_LIGHT_EFFECT.
--         NOTE: SHRINK_DOF_RT & SHRINK_TURF_RT assume LowSpecBoost.lua skips DoF & Turf.
--               If running EngineOpt.lua WITHOUT LowSpecBoost.lua, set those two to false!
--
--   3. D3D9 Spinlock Contention Relief (VODKA 0.9.0 frame-pacing / 1%-low fix)
--      All 42 verified v4==v5 spin-wait loops inside PES 2017's D3D9 layer
--      (0x0419580a..0x041a31f5): reduces busy-spin count before Sleep(1) from
--      4000 (0xfa0) to SPINLOCK_LIMIT (default 64). On 2-core CPUs (Celeron B815),
--      waiting threads stop starving the render, audio, and HDD streaming threads.
--
-- Caves (all v4 & v5, 0 refs, 0 overlap with all 19 other Sider modules):
--   MIPBIAS_CAVE   0x03eeafd0 (33 B in 46 B 0x00)
--   MAXMIP_CAVE    0x0419e676 (24 B in 28 B 0xcc)
--   MAXANISO_CAVE  0x0419d53e (18 B in 25 B 0xcc)
--   RT_BUDGET_CAVE 0x03fee68d (58 B in 60 B 0xcc, .trace RWX)
--
-- Recommended sider.ini stack (any order, 0 overlaps):
--     lua.module = "EngineOpt.lua"      -- LOD bias, bilinear LUT, RT VRAM budgeter, post-FX, 42 spinlocks
--     lua.module = "LowSpecBoost.lua"   -- crowd/prop CPU freeze, DoF, 3D turf, 512px shadows
--     lua.module = "NoReplayLogo.lua"   -- smart max-2/match replay wipe (.usm HDD reduction)
--     lua.module = "NoFoulReplay.lua"   -- skips automatic foul/offside replays
--
-- Uses only: log, memory.read, memory.write, string, ipairs, table, tostring, type, math.floor.

local m = {}

-- ============================ settings ============================

local WRITE               = true   -- false = verify bytes and log only
local ENABLED             = true   -- master switch

-- Pillar 1: D3D9 texture bandwidth, bilinear filter & VODKA-style Texture Detail
local FORCE_MIP_LOD_BIAS  = false  -- OFF by default: opt-in only (with CLAMP_ANISOTROPY, caused black 3D stadium on Intel HD!)
local MIP_LOD_BIAS        = "1.0"  -- allowed: "0.0", "0.5", "1.0", "1.5", "2.0"
local CLAMP_ANISOTROPY    = false  -- OFF by default: BILINEAR_FILTER=true already removes ANISO in the LUT with 0 caves
local MAX_ANISOTROPY      = 1      -- allowed: 1, 2, 4
local MAX_MIP_LEVEL       = 0      -- 0 = off (recommended), 1 = ultra (skip mip 0 on 3D textures)
local BILINEAR_FILTER     = true   -- trilinear/aniso LUT -> bilinear + point mip (2x less bandwidth)

-- Pillar 2A: heavy cobra::rs post-processing passes (crowd & shadows stay ON!)
local SKIP_MIRROR         = true   -- skip Dx9PluginMirror::Render (planar reflections)
local SKIP_LIGHT_EFFECT   = false  -- UNSAFE (DO NOT enable): causes BLACK 3D scene (HUD-only) because fcn_03e3977f also composites HDR (-0x80000000) & pass 0x30!
local SKIP_AVG_LUMINANCE  = false  -- opt-in: skip HDR auto-exposure (may lock brightness)

-- Pillar 2B: VRAM Render-Target Budgeter (frees tens of MB of shared DDR3 RAM!)
local SHRINK_UNUSED_RT    = true   -- master switch for fcn_03e1944c RT budgeter
local HALF_MODELSHADOW_RT = false  -- opt-in (off by default): fcn_03e2cad9 binds 0x80000002 with full-res Scene DS (0x80000001)
local SHRINK_MIRROR_RT    = true   -- 4x4 Mirror RTs (only applied when SKIP_MIRROR = true)
local SHRINK_LIGHTFX_RT   = true   -- 4x4 LightEffect RTs (auto-disabled while SKIP_LIGHT_EFFECT = false)
local SHRINK_DOF_RT       = true   -- 4x4 DoF blur RTs 0x80000071..76 (requires LowSpecBoost.lua skipping DoF!)
local SHRINK_TURF_RT      = false  -- OFF by default: 0x80000004 belongs to Dx9PluginPlaneTurf (active!), NOT Dx9PluginTurf!

-- Pillar 3: D3D9 spinlock contention relief (OPT-IN only)
local TUNE_SPINLOCKS      = false  -- OFF by default: disabling 4000->64 Sleep(1) gave big FPS gain on Celeron B815 2c/2t!
local SPINLOCK_LIMIT      = 64     -- allowed: 16..4000 (4000 = vanilla)

-- ======================= end of settings =========================

local MIPBIAS_CAVE       = 0x03eeafd0   -- 33 B inside 46 B pure-0x00 gap
local MAXMIP_CAVE        = 0x0419e676   -- 24 B inside 28 B pure-0xcc gap
local MAXANISO_CAVE      = 0x0419d53e   -- 18 B inside 25 B pure-0xcc gap
local RT_BUDGET_CAVE     = 0x03fee68d   -- <= 60 B inside 60 B pure-0xcc gap (.trace RWX)
local RT_BUDGET_CAVE_MAX = 60

local MIPBIAS_HOOK       = 0x0419a653
local MAXMIP_HOOK        = 0x0419a665
local MAXANISO_HOOK      = 0x0419a677
local RT_FACTORY_HOOK    = 0x03e1944c

-- fcn_04199b0a sampler filter LUT init sites (eax=1, edx=2, ecx=3)
local LUT_MIN_ANISO_CODE  = 0x04199be5
local LUT_MIP_LINEAR_CODE = 0x04199c04
local LUT_MIP_ANISO_CODE  = 0x04199c0a
local LUT_MIN_ANISO_DATA  = 0x026c9cf8
local LUT_MIP_LINEAR_DATA = 0x026c9cbc
local LUT_MIP_ANISO_DATA  = 0x026c9cc0

local MIRROR_RENDER      = 0x03e32848
local LIGHTEFFECT_RENDER = 0x03e3977f
local AVGLUM_RENDER      = 0x03e34e99

local SPINLOCK_CMP_ADDRS = {
    0x0419580a, 0x04195865, 0x04195953, 0x04195ac2, 0x0419710d, 0x041974ab,
    0x0419751b, 0x0419779c, 0x041987a7, 0x04198a19, 0x04198ab7, 0x04198b16,
    0x04198b96, 0x04199244, 0x041999c8, 0x0419c299, 0x0419c3ce, 0x0419d17e,
    0x0419d293, 0x0419e023, 0x0419e864, 0x0419e9fd, 0x0419fb48, 0x0419feb3,
    0x0419ffd2, 0x041a0070, 0x041a02f2, 0x041a0383, 0x041a1c91, 0x041a1df5,
    0x041a1f37, 0x041a2082, 0x041a2695, 0x041a28d4, 0x041a299b, 0x041a29f4,
    0x041a2e9f, 0x041a2f0f, 0x041a3008, 0x041a30c7, 0x041a3199, 0x041a31f5,
}

local VALID_MIP_BIAS = {
    ["0.0"] = 0x00000000,
    ["0.5"] = 0x3f000000,
    ["1.0"] = 0x3f800000,
    ["1.5"] = 0x3fc00000,
    ["2.0"] = 0x40000000,
}

local function le32(v)
    v = v % 4294967296
    local b0 = v % 256; v = (v - b0) / 256
    local b1 = v % 256; v = (v - b1) / 256
    local b2 = v % 256; v = (v - b2) / 256
    local b3 = v % 256
    return string.char(b0, b1, b2, b3)
end

local function jmp_rel32(src, dst)
    return "\xe9" .. le32((dst - (src + 5)) % 4294967296)
end

local function build_mipbias_cave(bias_bits)
    return "\x8b\x4f\x1c"              -- mov  ecx, [edi+0x1c]
        .. "\x83\x7f\x18\x00"          -- cmp  dword [edi+0x18], 0
        .. "\x74\x11"                  -- je   .done
        .. "\x85\xc9"                  -- test ecx, ecx
        .. "\x78\x08"                  -- js   .force
        .. "\x81\xf9" .. le32(bias_bits) -- cmp ecx, bias
        .. "\x73\x05"                  -- jae  .done
        .. "\xb9" .. le32(bias_bits)   -- mov  ecx, bias
        .. "\x8b\x06"                  -- mov  eax, [esi]
        .. jmp_rel32(MIPBIAS_CAVE + 28, MIPBIAS_HOOK + 5)
end

local function build_maxmip_cave(max_mip)
    return "\x8b\x4f\x20"                    -- mov  ecx, [edi+0x20]
        .. "\x83\x7f\x18\x00"                -- cmp  dword [edi+0x18], 0
        .. "\x74\x08"                        -- je   .done
        .. "\x83\xf9" .. string.char(max_mip) -- cmp ecx, imm8
        .. "\x73\x03"                        -- jae  .done
        .. "\x6a" .. string.char(max_mip) .. "\x59" -- push imm8; pop ecx
        .. "\x8b\x06"                        -- mov  eax, [esi]
        .. jmp_rel32(MAXMIP_CAVE + 19, MAXMIP_HOOK + 5)
end

local function build_maxaniso_cave(max_aniso)
    return "\x8b\x4f\x24"                    -- mov  ecx, [edi+0x24]
        .. "\x83\xf9" .. string.char(max_aniso) -- cmp ecx, imm8
        .. "\x76\x03"                        -- jbe  .done
        .. "\x6a" .. string.char(max_aniso) .. "\x59" -- push imm8; pop ecx
        .. "\x8b\x06"                        -- mov  eax, [esi]
        .. jmp_rel32(MAXANISO_CAVE + 13, MAXANISO_HOOK + 5)
end

local function build_rt_budget_cave(half_shadow, s_turf, s_mirror, s_lightfx, s_dof)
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
        emit("\x2d" .. le32(0x80000002))  -- sub eax, 0x80000002
        cur_base = 0x80000002
        j_not_ms = #b + 1
        emit("\x75\x00")                  -- jne .check_ranges
        emit("\xd1\x6c\x24\x10")          -- shr dword [esp + 0x10], 1
        emit("\xd1\x6c\x24\x14")          -- shr dword [esp + 0x14], 1
        j_jmp_done[#j_jmp_done + 1] = #b + 1
        emit("\xeb\x00")                  -- jmp .done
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
            emit("\x2d" .. le32(delta))
        else
            emit("\x83\xe8" .. string.char(delta))
        end
        cur_base = lo
        local span = hi - lo
        emit("\x83\xf8" .. string.char(span))
        if idx < #ranges then
            j_shrink[#j_shrink + 1] = #b + 1
            emit("\x76\x00")  -- jbe .shrink
        else
            j_done[#j_done + 1] = #b + 1
            emit("\x77\x00")  -- ja .done
        end
    end

    local shrink = #b
    for _, pos in ipairs(j_shrink) do
        b[pos + 1] = shrink - (pos + 1)
    end

    if #ranges > 0 then
        emit("\xb0\x04")          -- mov al, 4 (upper 24 bits already 0!)
        emit("\x89\x44\x24\x10")  -- mov [esp + 0x10], eax
        emit("\x89\x44\x24\x14")  -- mov [esp + 0x14], eax
    end

    local done = #b
    for _, pos in ipairs(j_done) do
        b[pos + 1] = done - (pos + 1)
    end
    for _, pos in ipairs(j_jmp_done) do
        b[pos + 1] = done - (pos + 1)
    end

    emit("\x55\x89\xe5\x8b\x55\x20")  -- push ebp; mov ebp, esp; mov edx, [ebp + 0x20]
    emit(jmp_rel32(RT_BUDGET_CAVE + #b, RT_FACTORY_HOOK + 6))

    local out = {}
    for i = 1, #b do out[i] = string.char(b[i]) end
    return table.concat(out)
end

local function hex(s)
    local out = {}
    for i = 1, #s do
        out[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(out)
end

local function is_valid_spin_imm(b)
    if #b ~= 4 then return false end
    local v = string.byte(b, 1)
            + string.byte(b, 2) * 256
            + string.byte(b, 3) * 65536
            + string.byte(b, 4) * 16777216
    return v >= 16 and v <= 4000
end

local function same_cave_shape(cur, template, imm_offsets, imm_len)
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

function m.init(ctx)
    log("EngineOpt v4: VODKA-inspired D3D9 bilinear LUT, RT VRAM budgeter, post-FX & spinlock optimizer")

    if type(WRITE) ~= "boolean" or type(ENABLED) ~= "boolean"
       or type(FORCE_MIP_LOD_BIAS) ~= "boolean" or type(CLAMP_ANISOTROPY) ~= "boolean"
       or type(BILINEAR_FILTER) ~= "boolean"
       or type(SKIP_MIRROR) ~= "boolean" or type(SKIP_LIGHT_EFFECT) ~= "boolean"
       or type(SKIP_AVG_LUMINANCE) ~= "boolean"
       or type(SHRINK_UNUSED_RT) ~= "boolean" or type(HALF_MODELSHADOW_RT) ~= "boolean"
       or type(SHRINK_MIRROR_RT) ~= "boolean" or type(SHRINK_LIGHTFX_RT) ~= "boolean"
       or type(SHRINK_DOF_RT) ~= "boolean" or type(SHRINK_TURF_RT) ~= "boolean"
       or type(TUNE_SPINLOCKS) ~= "boolean" then
        log("EngineOpt: INVALID CONFIG - toggles must be boolean; nothing written")
        return
    end
    if FORCE_MIP_LOD_BIAS and VALID_MIP_BIAS[MIP_LOD_BIAS] == nil then
        log("EngineOpt: INVALID MIP_LOD_BIAS (" .. tostring(MIP_LOD_BIAS) .. "); nothing written")
        return
    end
    if CLAMP_ANISOTROPY and (MAX_ANISOTROPY ~= 1 and MAX_ANISOTROPY ~= 2 and MAX_ANISOTROPY ~= 4) then
        log("EngineOpt: INVALID MAX_ANISOTROPY (" .. tostring(MAX_ANISOTROPY) .. "); allowed: 1, 2, 4")
        return
    end
    if type(MAX_MIP_LEVEL) ~= "number" or MAX_MIP_LEVEL < 0 or MAX_MIP_LEVEL > 2 or MAX_MIP_LEVEL ~= math.floor(MAX_MIP_LEVEL) then
        log("EngineOpt: INVALID MAX_MIP_LEVEL (" .. tostring(MAX_MIP_LEVEL) .. "); allowed: 0, 1, 2")
        return
    end
    if TUNE_SPINLOCKS and (type(SPINLOCK_LIMIT) ~= "number" or SPINLOCK_LIMIT < 16 or SPINLOCK_LIMIT > 4000 or SPINLOCK_LIMIT ~= math.floor(SPINLOCK_LIMIT)) then
        log("EngineOpt: INVALID SPINLOCK_LIMIT (" .. tostring(SPINLOCK_LIMIT) .. "); allowed: 16..4000")
        return
    end
    if not ENABLED then
        log("EngineOpt: disabled; nothing written")
        return
    end

    local ops = {}
    local already = 0

    local function check_and_add(name, addr, orig, new, accept_fn)
        local cur = memory.read(addr, #new)
        if not cur or #cur ~= #new then
            log(string.format("EngineOpt: read failed at %s (0x%08x); nothing written", name, addr))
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
        log(string.format("EngineOpt: unexpected bytes at %s (0x%08x): got %s; nothing written",
            name, addr, hex(cur)))
        return false
    end

    -- Pillar 1A: D3D9 SetSamplerState caves (caves written BEFORE hook jumps!)
    if FORCE_MIP_LOD_BIAS then
        local cave = build_mipbias_cave(VALID_MIP_BIAS[MIP_LOD_BIAS])
        local zeros = string.rep("\0", #cave)
        if not check_and_add("MIPBIAS_CAVE", MIPBIAS_CAVE, zeros, cave, function(c)
            return same_cave_shape(c, cave, { 16, 23 })
        end) then return end
        if not check_and_add("MIPBIAS_HOOK", MIPBIAS_HOOK, "\x8b\x4f\x1c\x8b\x06", jmp_rel32(MIPBIAS_HOOK, MIPBIAS_CAVE)) then return end
    end

    if MAX_MIP_LEVEL > 0 then
        local cave = build_maxmip_cave(MAX_MIP_LEVEL)
        local pad = string.rep("\xcc", #cave)
        if not check_and_add("MAXMIP_CAVE", MAXMIP_CAVE, pad, cave, function(c)
            return same_cave_shape(c, cave, { 12, 15 }, 1)
        end) then return end
        if not check_and_add("MAXMIP_HOOK", MAXMIP_HOOK, "\x8b\x4f\x20\x8b\x06", jmp_rel32(MAXMIP_HOOK, MAXMIP_CAVE)) then return end
    end

    if CLAMP_ANISOTROPY then
        local cave = build_maxaniso_cave(MAX_ANISOTROPY)
        local pad = string.rep("\xcc", #cave)
        if not check_and_add("MAXANISO_CAVE", MAXANISO_CAVE, pad, cave, function(c)
            return same_cave_shape(c, cave, { 6, 9 }, 1)
        end) then return end
        if not check_and_add("MAXANISO_HOOK", MAXANISO_HOOK, "\x8b\x4f\x24\x8b\x06", jmp_rel32(MAXANISO_HOOK, MAXANISO_CAVE)) then return end
    end

    -- Pillar 1B: Global trilinear -> bilinear + point-mip LUT patch (code + live data)
    if BILINEAR_FILTER then
        if not check_and_add("LUT_MIN_ANISO_CODE",  LUT_MIN_ANISO_CODE,  "\x89\x0d\xf8\x9c\x6c\x02", "\x89\x15\xf8\x9c\x6c\x02") then return end
        if not check_and_add("LUT_MIP_LINEAR_CODE", LUT_MIP_LINEAR_CODE, "\x89\x15\xbc\x9c\x6c\x02", "\x89\x05\xbc\x9c\x6c\x02") then return end
        if not check_and_add("LUT_MIP_ANISO_CODE",  LUT_MIP_ANISO_CODE,  "\x89\x0d\xc0\x9c\x6c\x02", "\x89\x05\xc0\x9c\x6c\x02") then return end
        local zero4 = le32(0)
        if not check_and_add("LUT_MIN_ANISO_DATA",  LUT_MIN_ANISO_DATA,  le32(3), le32(2), function(c) return c == zero4 end) then return end
        if not check_and_add("LUT_MIP_LINEAR_DATA", LUT_MIP_LINEAR_DATA, le32(2), le32(1), function(c) return c == zero4 end) then return end
        if not check_and_add("LUT_MIP_ANISO_DATA",  LUT_MIP_ANISO_DATA,  le32(3), le32(1), function(c) return c == zero4 end) then return end
    end

    -- Pillar 2A: heavy cobra::rs post-FX render passes
    if SKIP_MIRROR then
        if not check_and_add("MIRROR_RENDER", MIRROR_RENDER, "\x53\x89\xe3", "\xc2\x04\x00") then return end
    end
    if SKIP_LIGHT_EFFECT then
        if not check_and_add("LIGHTEFFECT_RENDER", LIGHTEFFECT_RENDER, "\x55\x89\xe5", "\xc2\x04\x00") then return end
    end
    if SKIP_AVG_LUMINANCE then
        if not check_and_add("AVGLUM_RENDER", AVGLUM_RENDER, "\x53\x89\xe3", "\xc2\x04\x00") then return end
    end

    -- Pillar 2B: VRAM Render-Target Budgeter (auto-guards Mirror & LightFX on SKIP_* flags!)
    local eff_mirror  = SHRINK_UNUSED_RT and SHRINK_MIRROR_RT and SKIP_MIRROR
    local eff_lightfx = SHRINK_UNUSED_RT and SHRINK_LIGHTFX_RT and SKIP_LIGHT_EFFECT
    local eff_dof     = SHRINK_UNUSED_RT and SHRINK_DOF_RT
    local eff_turf    = SHRINK_UNUSED_RT and SHRINK_TURF_RT
    local eff_shadow  = SHRINK_UNUSED_RT and HALF_MODELSHADOW_RT
    if eff_shadow or eff_turf or eff_mirror or eff_lightfx or eff_dof then
        local rt_cave = build_rt_budget_cave(eff_shadow, eff_turf, eff_mirror, eff_lightfx, eff_dof)
        if #rt_cave > RT_BUDGET_CAVE_MAX then
            log(string.format("EngineOpt: RT_BUDGET_CAVE overflow (%d > %d); nothing written", #rt_cave, RT_BUDGET_CAVE_MAX))
            return
        end
        local rt_padded = rt_cave .. string.rep("\xcc", RT_BUDGET_CAVE_MAX - #rt_cave)
        local rt_empty  = string.rep("\xcc", RT_BUDGET_CAVE_MAX)
        if not check_and_add("RT_BUDGET_CAVE", RT_BUDGET_CAVE, rt_empty, rt_padded, function(c)
            return string.sub(c, 1, 4) == "\x8b\x44\x24\x0c"
        end) then return end
        if not check_and_add("RT_FACTORY_HOOK", RT_FACTORY_HOOK, "\x55\x89\xe5\x8b\x55\x20", jmp_rel32(RT_FACTORY_HOOK, RT_BUDGET_CAVE) .. "\x90") then return end
    end

    -- Pillar 3: 42 D3D9 spinlock loops (cmp reg, 4000 -> SPINLOCK_LIMIT)
    if TUNE_SPINLOCKS then
        local spin_orig = le32(4000)
        local spin_new  = le32(SPINLOCK_LIMIT)
        for i, cmp_addr in ipairs(SPINLOCK_CMP_ADDRS) do
            local hdr = memory.read(cmp_addr, 2)
            if not hdr or #hdr ~= 2 or string.byte(hdr, 1) ~= 0x81 or (string.byte(hdr, 2) ~= 0xfe and string.byte(hdr, 2) ~= 0xff) then
                log(string.format("EngineOpt: unexpected spinlock opcode at 0x%08x; nothing written", cmp_addr))
                return
            end
            if not check_and_add("SPINLOCK_" .. i, cmp_addr + 2, spin_orig, spin_new, is_valid_spin_imm) then
                return
            end
        end
    end

    if #ops == 0 and already == 0 then
        log("EngineOpt: no features enabled; nothing written")
        return
    end
    if #ops == 0 then
        log(string.format("EngineOpt: already active (%d op(s) match); nothing to write", already))
        return
    end
    if not WRITE then
        log(string.format("EngineOpt: WRITE = false; all checks passed (%d op(s) ready, %d already active)",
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
            log(string.format("EngineOpt: write verify failed at %s (0x%08x); rolled back %d write(s)",
                op.name, op.addr, #written))
            return
        end
    end

    log(string.format(
        "RESULT: installed EngineOpt v5 (%d op(s), %d already active, %d B total) "
        .. "[mip_bias=%s max_mip=%d max_aniso=%s bilinear=%s rt_budget=%s(ms=%s,m=%s,lfx=%s,dof=%s,turf=%s) "
        .. "mirror_skip=%s lightfx_skip=%s avglum_skip=%s spin=%s]",
        #written, already, bytes_total,
        FORCE_MIP_LOD_BIAS and ("+" .. MIP_LOD_BIAS) or "off",
        MAX_MIP_LEVEL,
        CLAMP_ANISOTROPY and tostring(MAX_ANISOTROPY) or "off",
        tostring(BILINEAR_FILTER),
        tostring(eff_shadow or eff_turf or eff_mirror or eff_lightfx or eff_dof),
        tostring(eff_shadow), tostring(eff_mirror), tostring(eff_lightfx), tostring(eff_dof), tostring(eff_turf),
        tostring(SKIP_MIRROR), tostring(SKIP_LIGHT_EFFECT), tostring(SKIP_AVG_LUMINANCE),
        TUNE_SPINLOCKS and tostring(SPINLOCK_LIMIT) or "4000"))
end

return m
