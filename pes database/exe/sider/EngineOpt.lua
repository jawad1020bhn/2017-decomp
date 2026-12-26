-- EngineOpt.lua v1: VODKA-inspired D3D9 memory, bandwidth, post-FX & frame-pacing optimizer
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- Keeps the stadium crowd 100% VISIBLE, keeps shadows ON, keeps flat pitch ON,
-- and keeps 2D UI / menus / fonts / scoreboard / radar razor-sharp!
-- ZERO effect on gameplay, physics, player AI, referees, MatchAI, Master League, or saves.
--
-- Three real, decompilation-verified engine pillars (all v4==v5):
--   1. Texture Bandwidth & Mipmap LOD Bias (VODKA "Texture Detail -1 / -2")
--      Hooks IDirect3DDevice9::SetSamplerState (fcn_0419a59d, 352/352 B v4==v5):
--      - D3DSAMP_MIPMAPLODBIAS (0x0419a653 -> cave 0x03eeafd0, 33 B):
--        Forces mipmap LOD bias >= MIP_LOD_BIAS (default +1.0 = 0x3f800000) ONLY on
--        mip-filtered 3D textures (mipFilter != 0). 2D UI/fonts/radar stay untouched!
--        Cuts Intel HD / DDR3 texture memory bandwidth by up to 4x & boosts L1/L2 hits.
--      - D3DSAMP_MAXANISOTROPY (0x0419a677 -> cave 0x0419d53e, 17 B):
--        Clamps max anisotropy <= MAX_ANISOTROPY (default 1 = AF off on Intel HD).
--      - D3DSAMP_MAXMIPLEVEL (0x0419a665 -> cave 0x0419e676, 23 B, opt-in 0=off):
--        When set to 1+, skips mip level 0 on mip-filtered 3D textures (ultra mode).
--
--   2. Heavy cobra::rs Post-FX Render-Target Passes (GPU fill-rate + shared VRAM)
--      - Dx9PluginMirror::Render      (0x03e32848, __thiscall, ret 4, 3 B):
--        Skips planar mirror/reflection render passes.
--      - Dx9PluginLightEffect::Render (0x03e3977f, __thiscall, ret 4, 3 B):
--        Skips bloom/glare/flare/volumetric light-shaft passes.
--      - Dx9PluginAverageLuminance::Render (0x03e34e99, ret 4, opt-in false):
--        Skips HDR auto-exposure luminance pass (off by default to preserve exposure).
--
--   3. D3D9 Spinlock Contention Relief (VODKA 0.9.0 frame-pacing / 1%-low fix)
--      All 42 verified v4==v5 spin-wait loops inside PES 2017's D3D9 layer
--      (0x0419580a..0x041a31f5): reduces busy-spin count before Sleep(1) from
--      4000 (0xfa0) to SPINLOCK_LIMIT (default 64). On 2-core CPUs (Celeron B815),
--      waiting threads stop starving the render, audio, and HDD streaming threads.
--
-- Caves: 0x03eeafd0 (33 B / 0x00), 0x0419e676 (23 B / 0xcc), 0x0419d53e (17 B / 0xcc)
-- — all verified v4 & v5, 0 refs, 0 overlap with all 19 other Sider modules.
-- Recommended sider.ini stack (any order, 0 overlaps):
--     lua.module = "EngineOpt.lua"      -- texture LOD bias, AF=1, Mirror/LightFX, 42 spinlocks
--     lua.module = "LowSpecBoost.lua"   -- crowd/prop CPU freeze, DoF, 3D turf, 512px shadows
--     lua.module = "NoReplayLogo.lua"   -- smart max-2/match replay wipe (.usm HDD reduction)
--     lua.module = "NoFoulReplay.lua"   -- skips automatic foul/offside replays
--
-- Uses only: log, memory.read, memory.write, string, struct/pack-free LE32 helper, ipairs, table, tostring, type.

local m = {}

-- ============================ settings ============================

local WRITE              = true   -- false = verify bytes and log only
local ENABLED            = true   -- master switch

-- Pillar 1: D3D9 texture bandwidth & VODKA-style Texture Detail
local FORCE_MIP_LOD_BIAS = true   -- 3D mip-filtered textures only (UI/menus untouched)
local MIP_LOD_BIAS       = "1.0"  -- allowed: "0.0", "0.5", "1.0", "1.5", "2.0"
local CLAMP_ANISOTROPY   = true   -- clamp D3DSAMP_MAXANISOTROPY
local MAX_ANISOTROPY     = 1      -- allowed: 1, 2, 4
local MAX_MIP_LEVEL      = 0      -- 0 = off (recommended), 1 = ultra (skip mip 0 on 3D textures)

-- Pillar 2: heavy cobra::rs post-processing passes (crowd & shadows stay ON!)
local SKIP_MIRROR        = true   -- skip Dx9PluginMirror::Render (planar reflections)
local SKIP_LIGHT_EFFECT  = true   -- skip Dx9PluginLightEffect::Render (bloom/glare/flare)
local SKIP_AVG_LUMINANCE = false  -- opt-in: skip HDR auto-exposure (may lock brightness)

-- Pillar 3: D3D9 spinlock contention relief (frame pacing on 2-core CPUs)
local TUNE_SPINLOCKS     = true   -- reduce 42 D3D9 busy-spin loops before Sleep(1)
local SPINLOCK_LIMIT     = 64     -- allowed: 16..4000 (4000 = vanilla)

-- ======================= end of settings =========================

local MIPBIAS_CAVE  = 0x03eeafd0   -- 33 B inside 46 B pure-0x00 gap
local MAXMIP_CAVE   = 0x0419e676   -- 23 B inside 28 B pure-0xcc gap
local MAXANISO_CAVE = 0x0419d53e   -- 17 B inside 25 B pure-0xcc gap

local MIPBIAS_HOOK  = 0x0419a653
local MAXMIP_HOOK   = 0x0419a665
local MAXANISO_HOOK = 0x0419a677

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

local function hex(s)
    local out = {}
    for i = 1, #s do
        out[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(out)
end

local function is_zero(s)
    for i = 1, #s do
        if string.byte(s, i) ~= 0 then return false end
    end
    return true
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
    log("EngineOpt v1: VODKA-inspired D3D9 texture LOD, post-FX & spinlock optimizer")

    if type(WRITE) ~= "boolean" or type(ENABLED) ~= "boolean"
       or type(FORCE_MIP_LOD_BIAS) ~= "boolean" or type(CLAMP_ANISOTROPY) ~= "boolean"
       or type(SKIP_MIRROR) ~= "boolean" or type(SKIP_LIGHT_EFFECT) ~= "boolean"
       or type(SKIP_AVG_LUMINANCE) ~= "boolean" or type(TUNE_SPINLOCKS) ~= "boolean" then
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

    -- Pillar 1: D3D9 SetSamplerState caves (caves written BEFORE hook jumps!)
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

    -- Pillar 2: heavy cobra::rs post-FX render passes
    if SKIP_MIRROR then
        if not check_and_add("MIRROR_RENDER", MIRROR_RENDER, "\x53\x89\xe3", "\xc2\x04\x00") then return end
    end
    if SKIP_LIGHT_EFFECT then
        if not check_and_add("LIGHTEFFECT_RENDER", LIGHTEFFECT_RENDER, "\x55\x89\xe5", "\xc2\x04\x00") then return end
    end
    if SKIP_AVG_LUMINANCE then
        if not check_and_add("AVGLUM_RENDER", AVGLUM_RENDER, "\x53\x89\xe3", "\xc2\x04\x00") then return end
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
        "RESULT: installed EngineOpt v1 (%d op(s), %d already active, %d B total) "
        .. "[mip_bias=%s max_mip=%d max_aniso=%s mirror_skip=%s lightfx_skip=%s avglum_skip=%s spin=%s]",
        #written, already, bytes_total,
        FORCE_MIP_LOD_BIAS and ("+" .. MIP_LOD_BIAS) or "off",
        MAX_MIP_LEVEL,
        CLAMP_ANISOTROPY and tostring(MAX_ANISOTROPY) or "off",
        tostring(SKIP_MIRROR), tostring(SKIP_LIGHT_EFFECT), tostring(SKIP_AVG_LUMINANCE),
        TUNE_SPINLOCKS and tostring(SPINLOCK_LIMIT) or "4000"))
end

return m
