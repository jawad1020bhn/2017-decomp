-- MLYouth.lua v1 - Realistic Youth Academy & Reborn-Player Overhaul for PES 2017
-- (Sider Lua module).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaa...) and 1.05 "v5"
-- (sha256 910993c9...); all four hook sites and fcn_038b55d8 are byte-identical
-- across both builds, and every place is verified before anything is written.
--
-- What this changes (killing PES 2017's "16yo 75-OVR clone regen" problem):
--   Vanilla fcn_038b55d8 rewinds every retired player back to age 16 with
--   roughly min(peak*0.5 + 30, peak - 10) stats (~75 OVR for a 90 legend) and
--   a narrow growth-curve draw. Every retired superstar instantly respawns as
--   an elite teen starter.
--
--   MLYouth wraps all four direct calls to fcn_038b55d8 (verified zero
--   indirect references), lets vanilla run first (preserving all internal
--   invariants, growth record reset, role/flag clears, and event 0x15 news),
--   then applies a deterministic SplitMix32 post-process seeded from
--   (id_lo, id_hi, mode_day, SALT):
--     * 4 archetypes: GEM (wonderkid), NORMAL, LATE (slow bloomer), BUST
--     * Realistic starting OVR drop (+ extra star/elite legend drop)
--     * Per-attribute organic jitter (GK-only stats protected for outfielders)
--     * Age spread (MIN_AGE..MAX_AGE instead of always 16)
--     * Growth-rate, curve-ID, and peak-OVR variance in mode+0xd10140[id_lo]
--     * Refreshes the growth record via fcn_038b2cab(player_rec, 1)
--
-- Cave: 0x02605000..0x02605499 (0x58 config/table + 1,090 B code = 1,178 B)
-- in the .code zero tail (leaves 0x02604000 free for relocating NoFoulReplay).
-- Matches youth_cave.py byte for byte (verified by test_youth.py).
--
-- Install: copy into sider/modules/ and add `lua.module = "MLYouth.lua"` to
-- sider.ini (safe in any load order alongside all other modules).

local m = {}

-- ---------------------------------------------------------------------------
-- User settings
-- ---------------------------------------------------------------------------
local ENABLE       = true         -- false: install disabled (pure pass-through)
local PRESET       = "nextgen"    -- "nextgen" | "hardcore" | "light" | "vanilla" | "custom"

-- Feature toggles (used when PRESET == "custom" or to inspect defaults)
local OVR_OVERHAUL = true         -- drop teen starting OVR (+ star/elite tiers)
local AGE_SPREAD   = true         -- spread regen age across MIN_AGE..MAX_AGE
local ATTR_JITTER  = true         -- organic per-attribute variance [-J, +J]
local CURVE_REWORK = true         -- assign archetype growth rate & curve ID
local PEAK_VAR     = true         -- vary regen peak OVR by archetype

-- Custom tuning (applied when PRESET == "custom")
local MIN_AGE      = 16           -- clamped [15, 21]
local MAX_AGE      = 20           -- clamped [MIN_AGE, 23]
local BASE_DROP    = -5           -- flat drop for every reborn player
local STAR_DROP    = -4           -- extra drop when peak_ovr >= STAR_OVR
local STAR_OVR     = 80
local ELITE_DROP   = -3           -- extra drop when peak_ovr >= ELITE_OVR
local ELITE_OVR    = 88
local JITTER       = 3            -- per-stat jitter +/-J, clamped [0, 8]
local GEM_PCT      = 15           -- % wonderkid gems
local LATE_PCT     = 20           -- % late bloomers
local BUST_PCT     = 15           -- % modest pros / busts (rest = NORMAL)
local SALT         = 0x594f5554   -- "YOUT"; change to reroll all regen destinies
local MIN_STAT     = 40           -- hard floor [1, 99]
local MAX_STAT     = 99           -- hard ceiling [MIN_STAT, 99]

-- ---------------------------------------------------------------------------
-- Presets
-- ---------------------------------------------------------------------------
local PRESETS = {
    nextgen = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        min_age = 16, max_age = 20, base_drop = -5, star_drop = -4, star_ovr = 80,
        elite_drop = -3, elite_ovr = 88, jitter = 3,
        gem_pct = 15, late_pct = 20, bust_pct = 15,
    },
    hardcore = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        min_age = 16, max_age = 21, base_drop = -8, star_drop = -5, star_ovr = 78,
        elite_drop = -4, elite_ovr = 86, jitter = 4,
        gem_pct = 10, late_pct = 20, bust_pct = 25,
    },
    light = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        min_age = 16, max_age = 18, base_drop = -3, star_drop = -2, star_ovr = 82,
        elite_drop = -2, elite_ovr = 90, jitter = 2,
        gem_pct = 20, late_pct = 15, bust_pct = 10,
    },
    vanilla = {
        enable = 0, ovr = false, age = false, jit = false, curve = false, peak = false,
        min_age = 16, max_age = 16, base_drop = 0, star_drop = 0, star_ovr = 99,
        elite_drop = 0, elite_ovr = 99, jitter = 0,
        gem_pct = 0, late_pct = 0, bust_pct = 0,
    },
}

-- ---------------------------------------------------------------------------
-- Addresses and assembled cave (from youth_cave.py)
-- ---------------------------------------------------------------------------
local CAVE       = 0x0298bb40      -- .code page-tail padding (past vsz 0x0298bb3c)
local CFG_SIZE   = 0x40
local ATTR_HEX   = "0e0f101112131415161718191a1b1c1d1f20212224232500"
local CODE_OFF   = 0x58
local FCN_REBORN = 0x038b55d8
local REBORN_HEX = "5589e56aff68910d4e0464a100000000"

local SITES = {
    { 0x0388894f, "56e884cc02008b86b400", "fcn_03888865 case 10" },
    { 0x038889f6, "56e8ddcb02008b8eb400", "fcn_03888865 case 12" },
    { 0x03888a9e, "56e835cb02008b96b400", "fcn_03888865 case 13" },
    { 0x0388b5f0, "56e8e39f02008a96be00", "fcn_0388aeed case 11" },
}

local CODE_HEX =
    "ff742404e8379af20083c404609c83ec3089e58b755885f60f84fc030000a140" ..
    "bb980285c00f84ef0300000fb75e2c81fba96100000f83df030000e80d05e900" ..
    "85c00f84d20300008b783085ff0f84c70300008d849f4001d100894508a144bb" ..
    "9802894510a178bb980283f8017d05b80100000083f8637e05b8630000008945" ..
    "188b0d7cbb980239c17d0289c183f9637e05b963000000894d1ca164bb980283" ..
    "f8087605b8080000008945140fb74630c1e01009d83387b0cbc200330574bb98" ..
    "02e85a03000089450405b979379ee84d03000031d2b964000000f7f189d38b3d" ..
    "48bb980283ff0f7d05bf0f00000083ff157e05bf150000008b0d4cbb980239f9" ..
    "7d0289f983f9177e05b9170000005751a168bb980283f8647605b86400000089" ..
    "c239d37234b86400000029d08b3d6cbb980239c7760289c701fa39d3723ab864" ..
    "00000029d08b3d70bb980239c7760289c701fa39d37240eb55595f8d470239c8" ..
    "0f4cc8c7450c05000000c7452400000000bb00000000eb4b595f8d470239c80f" ..
    "4cf8c7450cfcffffffc74524feffffffbb02000000eb2c595fc7450cfaffffff" ..
    "c74524f6ffffffbb03000000eb15595fc7450c00000000c74524fdffffffbb01" ..
    "00000051578b45040572f36e3ce84e0200005f5929f94131d2f7f101fa83fa0f" ..
    "7d05ba0f00000083fa3f7e05ba3f0000008955208b4504052b6da6dae81f0200" ..
    "0089c783fb00742183fb02743983fb03744c31d2b91f000000f7f183c2648955" ..
    "2883e701897d2ceb4d31d2b91f000000f7f181c29b00000089552883e70183c7" ..
    "02897d2ceb3031d2b91f000000f7f183c27889552883e70147897d2ceb1831d2" ..
    "b91a000000f7f183c23789552883e70183ef02897d2c8b45088b1889dac1ea11" ..
    "83e27ff7451001000000742a8b450c030550bb98023b1558bb98027206030554" ..
    "bb98023b1560bb9802720603055cbb980289450ceb07c7450c00000000f74510" ..
    "10000000742789d003452483f82d7d05b82d00000083f8637e05b86300000081" ..
    "e3ffff01ff83e07fc1e01109c3f745100800000074318b452883f8327d05b832" ..
    "0000003dc80000007e05b8c80000008b4d2c83e10fc1e11881e300fefff009cb" ..
    "25ff01000009c38b45088918f74510010000007517f74510040000000f84b800" ..
    "0000837d14000f84ae000000c74500000000008d4500506a0d89f1e8b8b9e900" ..
    "8b450089452431db83fb170f83890000000fb6bb80bb9802837d2400750d83ff" ..
    "1074718d47e683f8047269c74500000000008d4500505789f1e87ab9e9008b45" ..
    "0003450cf7451004000000742e8b4d1485c97427505169c3b979379e05997982" ..
    "5a034504e857000000598d0c4d0100000031d2f7f15801d02b45143b45187d03" ..
    "8b45183b451c7e038b451c505789f1e824c2e90043e96efffffff74510020000" ..
    "00740cff75206a2b89f1e809c2e9006a0156e8fc6cf20083c40883c4309d61c3" ..
    "89c2c1ea1031d069c02d35eb7f89c2c1ea0f31d069c08ba66c8489c2c1ea1031" ..
    "d0c3"
-- ---------------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------------
local function from_hex(h)
    return (h:gsub("..", function(cc) return string.char(tonumber(cc, 16)) end))
end

local function pack_u32(v)
    v = math.floor(v) % 0x100000000
    local b0 = v % 256; v = (v - b0) / 256
    local b1 = v % 256; v = (v - b1) / 256
    local b2 = v % 256; v = (v - b2) / 256
    local b3 = v % 256
    return string.char(b0, b1, b2, b3)
end

local function pack_i32(v)
    if v < 0 then v = v + 0x100000000 end
    return pack_u32(v)
end

local function unpack_i32(s)
    local b0, b1, b2, b3 = s:byte(1, 4)
    local v = b0 + b1 * 256 + b2 * 65536 + b3 * 16777216
    if v >= 0x80000000 then v = v - 0x100000000 end
    return v
end

local function pack_rel32(from_next, to_addr)
    return "\xe8" .. pack_i32(to_addr - from_next)
end

local function clamp(v, lo, hi)
    if v < lo then return lo end
    if v > hi then return hi end
    return v
end

local function resolve_cfg()
    local p = PRESETS[PRESET]
    local c
    if p then
        c = {
            enable     = ENABLE and p.enable or 0,
            ovr        = p.ovr, age = p.age, jit = p.jit, curve = p.curve, peak = p.peak,
            min_age    = p.min_age, max_age = p.max_age,
            base_drop  = p.base_drop, star_drop = p.star_drop, star_ovr = p.star_ovr,
            elite_drop = p.elite_drop, elite_ovr = p.elite_ovr,
            jitter     = p.jitter,
            gem_pct    = p.gem_pct, late_pct = p.late_pct, bust_pct = p.bust_pct,
        }
    else
        c = {
            enable     = ENABLE and 1 or 0,
            ovr        = OVR_OVERHAUL, age = AGE_SPREAD, jit = ATTR_JITTER,
            curve      = CURVE_REWORK, peak = PEAK_VAR,
            min_age    = MIN_AGE, max_age = MAX_AGE,
            base_drop  = BASE_DROP, star_drop = STAR_DROP, star_ovr = STAR_OVR,
            elite_drop = ELITE_DROP, elite_ovr = ELITE_OVR,
            jitter     = JITTER,
            gem_pct    = GEM_PCT, late_pct = LATE_PCT, bust_pct = BUST_PCT,
        }
    end
    c.min_age  = clamp(c.min_age, 15, 21)
    c.max_age  = clamp(c.max_age, c.min_age, 23)
    c.jitter   = clamp(c.jitter, 0, 8)
    c.gem_pct  = clamp(c.gem_pct, 0, 100)
    c.late_pct = clamp(c.late_pct, 0, 100 - c.gem_pct)
    c.bust_pct = clamp(c.bust_pct, 0, 100 - c.gem_pct - c.late_pct)
    c.min_stat = clamp(MIN_STAT, 1, 99)
    c.max_stat = clamp(MAX_STAT, c.min_stat, 99)
    c.salt     = SALT
    local flags = 0
    if c.ovr   then flags = flags + 1  end
    if c.age   then flags = flags + 2  end
    if c.jit   then flags = flags + 4  end
    if c.curve then flags = flags + 8  end
    if c.peak  then flags = flags + 16 end
    c.flags = flags
    return c
end

local function build_cfg(c)
    local out = table.concat({
        pack_u32(c.enable),
        pack_u32(c.flags),
        pack_u32(c.min_age),
        pack_u32(c.max_age),
        pack_i32(c.base_drop),
        pack_i32(c.star_drop),
        pack_u32(c.star_ovr),
        pack_i32(c.elite_drop),
        pack_u32(c.elite_ovr),
        pack_u32(c.jitter),
        pack_u32(c.gem_pct),
        pack_u32(c.late_pct),
        pack_u32(c.bust_pct),
        pack_u32(c.salt),
        pack_u32(c.min_stat),
        pack_u32(c.max_stat),
    })
    assert(#out == CFG_SIZE)
    return out
end

function m.init(ctx)
    local c = resolve_cfg()
    local cfg_bin  = build_cfg(c)
    local attr_bin = from_hex(ATTR_HEX)
    local code_bin = from_hex(CODE_HEX)
    local image    = cfg_bin .. attr_bin .. code_bin
    assert(#cfg_bin + #attr_bin == CODE_OFF)

    log("MLYouth 1: realistic youth academy & reborn-player overhaul")

    -- 1. Verify fcn_038b55d8 entry bytes.
    local want_entry = from_hex(REBORN_HEX)
    local got_entry  = memory.read(FCN_REBORN, #want_entry)
    local entry_ok   = (got_entry == want_entry)
    log(string.format("check: %-20s at %08x  %s", "reborn entry", FCN_REBORN,
        entry_ok and "as expected" or "DIFFERENT"))

    -- 2. Verify all 4 call sites (exact bytes or already hooked to our cave).
    local sites_ok = true
    local originals = {}
    local already = 0
    for i, s in ipairs(SITES) do
        local addr, hex, label = s[1], s[2], s[3]
        local want = from_hex(hex)
        local got  = memory.read(addr - 1, #want)
        local ok = (got == want)
        if not ok and got and #got == #want then
            local call_b = got:sub(2, 6)
            if call_b:byte(1) == 0xe8 then
                local rel = unpack_i32(call_b:sub(2, 5))
                if addr + 5 + rel == CAVE + CODE_OFF then
                    ok = true
                    already = already + 1
                end
            end
        end
        originals[i] = want:sub(2, 6)
        log(string.format("check: %-20s at %08x  %s", label, addr,
            ok and "as expected" or "DIFFERENT"))
        if not ok then sites_ok = false end
    end

    -- 3. Verify cave is zero (or already holds our code).
    local room = memory.read(CAVE, #image)
    local empty = (room == string.rep("\0", #image))
    local same_code = (room ~= nil and #room == #image
        and room:sub(CODE_OFF + 1) == code_bin
        and already == #SITES)
    log(string.format("check: %-20s at %08x  %s", "free memory", CAVE,
        empty and "empty" or (same_code and "already installed" or "NOT EMPTY")))

    if not entry_ok or not sites_ok or (not empty and not same_code) then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    -- 4. Write cave image and verify.
    memory.write(CAVE, image)
    if memory.read(CAVE, #image) ~= image then
        memory.write(CAVE, string.rep("\0", #image))
        log("RESULT: nothing written. The memory cave could not be written.")
        return
    end
    log(string.format("written: %-18s at %08x  ok (%d bytes)", "youth cave", CAVE, #image))

    -- 5. Patch all 4 call sites with full rollback on any failure.
    local patched = {}
    local target = CAVE + CODE_OFF
    for i, s in ipairs(SITES) do
        local addr, _, label = s[1], s[2], s[3]
        local patch = pack_rel32(addr + 5, target)
        memory.write(addr, patch)
        if memory.read(addr, 5) ~= patch then
            local restored_ok = true
            for j = #patched, 1, -1 do
                local pa, po = patched[j][1], patched[j][2]
                memory.write(pa, po)
                if memory.read(pa, 5) ~= po then restored_ok = false end
            end
            memory.write(addr, originals[i])
            if memory.read(addr, 5) ~= originals[i] then restored_ok = false end
            memory.write(CAVE, string.rep("\0", #image))
            log(string.format("RESULT: a change did not go in. %s at %08x; %s",
                label, addr, restored_ok and "restored." or "restore failed."))
            return
        end
        patched[#patched + 1] = { addr, originals[i] }
        log(string.format("written: %-18s at %08x  ok", label, addr))
    end

    local normal_pct = 100 - c.gem_pct - c.late_pct - c.bust_pct
    log(string.format(
        "RESULT: installed. MLYouth v1 [%s] %s (age %d-%d, drop %d/%d@%d/%d@%d, jitter +/-%d, arch G%d/N%d/L%d/B%d, flags 0x%02x).",
        PRESET, c.enable == 1 and "active" or "disabled",
        c.min_age, c.max_age,
        c.base_drop, c.star_drop, c.star_ovr, c.elite_drop, c.elite_ovr,
        c.jitter,
        c.gem_pct, normal_pct, c.late_pct, c.bust_pct,
        c.flags
    ))
end

return m
