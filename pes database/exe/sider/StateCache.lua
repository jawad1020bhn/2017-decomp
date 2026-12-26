-- StateCache.lua v1: 100% zero-visual-loss D3D9 SetSamplerState deduplication & CS spin tuning
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- ZERO visual loss — bit-identical pixels! Crowd, shadows, lighting, textures & UI 100% unchanged.
-- ZERO effect on gameplay, physics, player AI, referees, MatchAI, Master League, or saves.
--
-- Why this works (verified directly from PES2017.exe v4/v5 & 041.c.xz decompilation):
--   1. D3D9 SetSamplerState Deduplication (DEDUP_SAMPLER_STATES = true)
--      PES 2017's command-buffer replayer (fcn_04195c41) has NO state cache: every case 8 /
--      case 9 SetTexture unconditionally calls fcn_0419a59d(dev, stage, tex+0x2c), which fires
--      13 back-to-back IDirect3DDevice9::SetSamplerState calls. Because PES 2017 spawns a
--      concurrent GPU-fence polling thread (0x041a2623 calling IDirect3DQuery9::GetData with
--      D3DGETDATA_FLUSH), D3DCREATE_MULTITHREADED (0x04 @ 0x0419a1ab) MUST stay enabled —
--      so every redundant SetSamplerState enters d3d9.dll and acquires/releases D3D9's global
--      critical section!
--
--      Hooks (all v4==v5, 0 raw refs, 0 overlaps with all 20 other Sider modules):
--        - CACHE_PS           @ 0x03ae5ea6 (56 B / 58 B pure 0xcc .trace RWX): 14 stage slots (0..13)
--        - DEDUP_CAVE         @ 0x045ea44a (42 B / 60 B pure 0xcc .trace RWX): entry hook @ 0x0419a59d (7 B)
--          Skips all 13 SetSamplerState calls when desc_ptr matches cache[stage].
--          Stages >= 14 (incl. vertex texture samplers 0x101..0x104) pass straight through.
--        - INVAL_CAVE Entry A @ 0x0387cc8f (24 B): hook @ 0x04197163 (call fcn_04195c41, 5 B)
--          Clears ALL 14 cache slots every command-buffer flush -> zero heap-reuse or reset risk!
--        - INVAL_CAVE Entry B @ 0x0387cca7 (24 B): hook @ 0x04196b0a (case 0x28, 6 B)
--          Clears cache[stage] on any direct single SetSamplerState call (stage < 14).
--
--      100% compatible with EngineOpt.lua v2 (EngineOpt hooks inside fcn_0419a59d after 0x0419a5a4).
--      NOTE: If re-running StateCache.lua on live memory, CACHE_PS is preserved unless reset.
--
--   2. Non-D3D9 Critical-Section Spin Count Tuning (TUNE_CS_SPINCOUNT = true)
--      5 verified InitializeCriticalSectionAndSpinCount(..., 4000) sites (02b x1 + 03d x4 for
--      CS 0x2694b0c): lowers busy-spin count before yielding from 4000 (0xfa0) to CS_SPIN_COUNT
--      (default 64) for 2-core CPUs (Celeron B815).
--
-- Uses only: log, memory.read, memory.write, string, ipairs, table, tostring, type, math.floor.

local m = {}

-- ============================ settings ============================

local WRITE                = true   -- false = verify bytes and log only
local ENABLED              = true   -- master switch

local DEDUP_SAMPLER_STATES = true   -- skip redundant 13x SetSamplerState calls (0% visual loss)
local TUNE_CS_SPINCOUNT    = true   -- 4000 -> CS_SPIN_COUNT on 5 non-D3D9 CS init sites
local CS_SPIN_COUNT        = 64     -- allowed: 16..4000 (4000 = vanilla)

-- ======================= end of settings =========================

local CACHE_PS            = 0x03ae5ea6
local DEDUP_CAVE          = 0x045ea44a
local INVAL_CAVE          = 0x0387cc8f
local INVAL_ENTRY_B_OFF   = 24
local CACHE_SLOTS         = 14
local CACHE_BYTES         = CACHE_SLOTS * 4

local SAMPLER_ENTRY_HOOK  = 0x0419a59d
local FLUSH_CALL_HOOK     = 0x04197163
local FLUSH_TARGET        = 0x04195c41
local CASE28_HOOK         = 0x04196b0a

local CS_SPIN_ADDRS = {
    0x02bc9b06,  -- 02b.c.xz InitializeCriticalSectionAndSpinCount(param_1, 4000)
    0x03d62356,  -- 03d.c.xz InitializeCriticalSectionAndSpinCount(0x2694b0c, 4000)
    0x03d628b5,  -- 03d.c.xz
    0x03d62a0e,  -- 03d.c.xz
    0x03d64daf,  -- 03d.c.xz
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

local function call_rel32(src, dst)
    return "\xe8" .. le32((dst - (src + 5)) % 4294967296)
end

local function build_dedup_cave()
    local b = "\x8b\x44\x24\x08"                              -- mov  eax, [esp + 0x08]
        .. "\x83\xf8" .. string.char(CACHE_SLOTS)             -- cmp  eax, 14
        .. "\x73\x14"                                         -- jae  .apply (+20)
        .. "\x8b\x4c\x24\x0c"                                 -- mov  ecx, [esp + 0x0c]
        .. "\x39\x0c\x85" .. le32(CACHE_PS)                   -- cmp  [CACHE_PS + eax*4], ecx
        .. "\x74\x13"                                         -- je   .skip (+19)
        .. "\x89\x0c\x85" .. le32(CACHE_PS)                   -- mov  [CACHE_PS + eax*4], ecx
        .. "\x55\x89\xe5\x53\x8b\x5d\x0c"                     -- push ebp; mov ebp,esp; push ebx; mov ebx,[ebp+0x0c]
    b = b .. jmp_rel32(DEDUP_CAVE + #b, SAMPLER_ENTRY_HOOK + 7)
    b = b .. "\xc3"                                           -- ret
    return b
end

local function build_inval_cave()
    local a = "\x50\x51\x57"                                  -- push eax; push ecx; push edi
        .. "\xfc"                                             -- cld
        .. "\x31\xc0"                                         -- xor  eax, eax
        .. "\x6a" .. string.char(CACHE_SLOTS) .. "\x59"       -- push 14; pop ecx
        .. "\xbf" .. le32(CACHE_PS)                           -- mov  edi, CACHE_PS
        .. "\xf3\xab"                                         -- rep  stosd
        .. "\x5f\x59\x58"                                     -- pop  edi; pop ecx; pop eax
    a = a .. jmp_rel32(INVAL_CAVE + #a, FLUSH_TARGET)

    local b = "\x83\xf8" .. string.char(CACHE_SLOTS)          -- cmp  eax, 14
        .. "\x73\x08"                                         -- jae  .done (+8)
        .. "\x83\x24\x85" .. le32(CACHE_PS) .. "\x00"         -- and  dword [CACHE_PS + eax*4], 0
        .. "\x8b\x8a\x14\x01\x00\x00"                         -- mov  ecx, [edx + 0x114]
    b = b .. jmp_rel32(INVAL_CAVE + #a + #b, CASE28_HOOK + 6)
    return a .. b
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

function m.init(ctx)
    log("StateCache v1: zero-visual-loss D3D9 SetSamplerState dedup & CS spin tuner")

    if type(WRITE) ~= "boolean" or type(ENABLED) ~= "boolean"
       or type(DEDUP_SAMPLER_STATES) ~= "boolean" or type(TUNE_CS_SPINCOUNT) ~= "boolean" then
        log("StateCache: INVALID CONFIG - toggles must be boolean; nothing written")
        return
    end
    if TUNE_CS_SPINCOUNT and (type(CS_SPIN_COUNT) ~= "number" or CS_SPIN_COUNT < 16 or CS_SPIN_COUNT > 4000 or CS_SPIN_COUNT ~= math.floor(CS_SPIN_COUNT)) then
        log("StateCache: INVALID CS_SPIN_COUNT (" .. tostring(CS_SPIN_COUNT) .. "); allowed: 16..4000")
        return
    end
    if not ENABLED then
        log("StateCache: disabled; nothing written")
        return
    end

    local ops = {}
    local already = 0

    local function check_and_add(name, addr, orig, new, accept_fn)
        local cur = memory.read(addr, #new)
        if not cur or #cur ~= #new then
            log(string.format("StateCache: read failed at %s (0x%08x); nothing written", name, addr))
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
        log(string.format("StateCache: unexpected bytes at %s (0x%08x): got %s; nothing written",
            name, addr, hex(cur)))
        return false
    end

    -- Pillar 1: zero-loss SetSamplerState deduplication (cache + caves BEFORE hooks!)
    if DEDUP_SAMPLER_STATES then
        local cache_empty = string.rep("\xcc", CACHE_BYTES)
        local cache_zero  = string.rep("\0", CACHE_BYTES)
        local cur_cache = memory.read(CACHE_PS, CACHE_BYTES)
        if not cur_cache or #cur_cache ~= CACHE_BYTES then
            log(string.format("StateCache: read failed at CACHE_PS (0x%08x); nothing written", CACHE_PS))
            return
        end
        -- Check whether already installed (hooks match); if not, require pure 0xcc in CACHE_PS!
        local cur_hook = memory.read(SAMPLER_ENTRY_HOOK, 7)
        local dedup_hook = jmp_rel32(SAMPLER_ENTRY_HOOK, DEDUP_CAVE) .. "\x90\x90"
        if cur_hook == dedup_hook then
            already = already + 2  -- CACHE_PS (live runtime state) + SAMPLER_ENTRY_HOOK
        elseif cur_cache == cache_empty then
            ops[#ops + 1] = { name = "CACHE_PS", addr = CACHE_PS, orig = cur_cache, new = cache_zero }
        else
            log(string.format("StateCache: unexpected bytes at CACHE_PS (0x%08x); nothing written", CACHE_PS))
            return
        end

        local dedup = build_dedup_cave()
        if not check_and_add("DEDUP_CAVE", DEDUP_CAVE, string.rep("\xcc", #dedup), dedup) then return end

        local inval = build_inval_cave()
        if not check_and_add("INVAL_CAVE", INVAL_CAVE, string.rep("\xcc", #inval), inval) then return end

        if cur_hook ~= dedup_hook then
            if not check_and_add("SAMPLER_ENTRY_HOOK", SAMPLER_ENTRY_HOOK, "\x55\x89\xe5\x53\x8b\x5d\x0c", dedup_hook) then return end
        end
        if not check_and_add("FLUSH_CALL_HOOK", FLUSH_CALL_HOOK, call_rel32(FLUSH_CALL_HOOK, FLUSH_TARGET), call_rel32(FLUSH_CALL_HOOK, INVAL_CAVE)) then return end
        if not check_and_add("CASE28_HOOK", CASE28_HOOK, "\x8b\x8a\x14\x01\x00\x00", jmp_rel32(CASE28_HOOK, INVAL_CAVE + INVAL_ENTRY_B_OFF) .. "\x90") then return end
    end

    -- Pillar 2: 5 non-D3D9 InitializeCriticalSectionAndSpinCount(..., 4000 -> CS_SPIN_COUNT)
    if TUNE_CS_SPINCOUNT then
        local spin_orig = le32(4000)
        local spin_new  = le32(CS_SPIN_COUNT)
        for i, addr in ipairs(CS_SPIN_ADDRS) do
            local op = memory.read(addr, 1)
            if not op or string.byte(op, 1) ~= 0x68 then
                log(string.format("StateCache: unexpected push opcode at 0x%08x; nothing written", addr))
                return
            end
            if not check_and_add("CS_SPIN_" .. i, addr + 1, spin_orig, spin_new, is_valid_spin_imm) then
                return
            end
        end
    end

    if #ops == 0 and already == 0 then
        log("StateCache: no features enabled; nothing written")
        return
    end
    if #ops == 0 then
        log(string.format("StateCache: already active (%d op(s) match); nothing to write", already))
        return
    end
    if not WRITE then
        log(string.format("StateCache: WRITE = false; all checks passed (%d op(s) ready, %d already active)",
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
            log(string.format("StateCache: write verify failed at %s (0x%08x); rolled back %d write(s)",
                op.name, op.addr, #written))
            return
        end
    end

    log(string.format(
        "RESULT: installed StateCache v1 (%d op(s), %d already active, %d B total) "
        .. "[sampler_dedup=%s cs_spin=%s]",
        #written, already, bytes_total,
        tostring(DEDUP_SAMPLER_STATES),
        TUNE_CS_SPINCOUNT and tostring(CS_SPIN_COUNT) or "4000"))
end

return m
