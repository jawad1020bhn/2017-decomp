-- MLYouth.lua v2 - Realistic Youth Academy & Reborn-Player Overhaul for PES 2017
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
--   New in v2 (same 0x40 cfg & single cave, zero extra memory):
--     * Position-aware maturation (POS_MATURATION, FLAG_POS 1<<5):
--         GK (pos 0):   -3 starting stats, +1 age (clamped <= 63)
--         DF (pos 1-3): -2 starting stats
--         MF/FW (4+):   unchanged
--     * Club-tier academy boost (ACADEMY_TIER, FLAG_ACADEMY 1<<6):
--         Checks [rec+0xa8] in mode+0xcc84cc via fcn_031b1c34 (rec_id == club_id):
--         Top 30:  +10% GEM chance, +2 starting stats
--         Top 100: +5% GEM chance, +1 starting stat
--
-- Cave: 0x0298bb40..0x0298bf9d (0x58 config/table + 1,029 B code = 1,117 B,
-- 99 B spare) in .code page-tail padding.
-- Matches youth_cave.py byte for byte (verified by test_youth.py).
--
-- Install: copy into sider/modules/ and add `lua.module = "MLYouth.lua"` to
-- sider.ini (safe in any load order alongside all other modules).

local m = {}

-- ---------------------------------------------------------------------------
-- User settings
-- ---------------------------------------------------------------------------
local ENABLE         = true       -- false: install disabled (pure pass-through)
local PRESET         = "nextgen"  -- "nextgen" | "hardcore" | "light" | "vanilla_plus" | "vanilla" | "custom"

-- Feature toggles (used when PRESET == "custom" or to inspect defaults)
local OVR_OVERHAUL   = true       -- drop teen starting OVR (+ star/elite tiers)
local AGE_SPREAD     = true       -- spread regen age across MIN_AGE..MAX_AGE
local ATTR_JITTER    = true       -- organic per-attribute variance [-J, +J]
local CURVE_REWORK   = true       -- assign archetype growth rate & curve ID
local PEAK_VAR       = true       -- vary regen peak OVR by archetype
local POS_MATURATION = true       -- v2: GK/DF start rawer & mature later
local ACADEMY_TIER   = true       -- v2: top-30 / top-100 club academy boost

-- Custom tuning (applied when PRESET == "custom")
local MIN_AGE        = 16         -- clamped [15, 21]
local MAX_AGE        = 20         -- clamped [MIN_AGE, 23]
local BASE_DROP      = -5         -- flat drop for every reborn player
local STAR_DROP      = -4         -- extra drop when peak_ovr >= STAR_OVR
local STAR_OVR       = 80
local ELITE_DROP     = -3         -- extra drop when peak_ovr >= ELITE_OVR
local ELITE_OVR      = 88
local JITTER         = 3          -- per-stat jitter +/-J, clamped [0, 8]
local GEM_PCT        = 15         -- % wonderkid gems
local LATE_PCT       = 20         -- % late bloomers
local BUST_PCT       = 15         -- % modest pros / busts (rest = NORMAL)
local SALT           = 0x594f5554 -- "YOUT"; change to reroll all regen destinies
local MIN_STAT       = 40         -- hard floor [1, 99]
local MAX_STAT       = 99         -- hard ceiling [MIN_STAT, 99]

-- ---------------------------------------------------------------------------
-- Presets
-- ---------------------------------------------------------------------------
local PRESETS = {
    nextgen = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        pos = true, acad = true,
        min_age = 16, max_age = 20, base_drop = -5, star_drop = -4, star_ovr = 80,
        elite_drop = -3, elite_ovr = 88, jitter = 3,
        gem_pct = 15, late_pct = 20, bust_pct = 15,
    },
    hardcore = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        pos = true, acad = true,
        min_age = 16, max_age = 21, base_drop = -8, star_drop = -5, star_ovr = 78,
        elite_drop = -4, elite_ovr = 86, jitter = 4,
        gem_pct = 10, late_pct = 20, bust_pct = 25,
    },
    light = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        pos = true, acad = true,
        min_age = 16, max_age = 18, base_drop = -3, star_drop = -2, star_ovr = 82,
        elite_drop = -2, elite_ovr = 90, jitter = 2,
        gem_pct = 20, late_pct = 15, bust_pct = 10,
    },
    vanilla_plus = {
        enable = 1, ovr = true, age = true, jit = true, curve = true, peak = true,
        pos = false, acad = false,
        min_age = 16, max_age = 20, base_drop = -5, star_drop = -4, star_ovr = 80,
        elite_drop = -3, elite_ovr = 88, jitter = 3,
        gem_pct = 15, late_pct = 20, bust_pct = 15,
    },
    vanilla = {
        enable = 0, ovr = false, age = false, jit = false, curve = false, peak = false,
        pos = false, acad = false,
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
    "ff742404e8379af20083c404609c83ec3889e58b756085f60f84b4030000b840" ..
    "bb98028338000f84a60300000fb75e2c81fba96100000f8396030000e80c05e9" ..
    "0085c00f84890300008b783085ff0f847e0300008d849f4001d10089450831c0" ..
    "894530894534a144bb9802894510a840744e8b86a800000083f8ff74435089e0" ..
    "508d8fcc84cc00e8106082005a3910752f8b400485c07e2883f81e7710c74534" ..
    "0a000000c7453002000000eb1383f864770ec7453405000000c7453001000000" ..
    "a178bb98026a01596a635ae80803000089451889c1a17cbb9802e8f902000089" ..
    "451ca164bb980231c96a085ae8e70200008945140fb74630c1e01009d83387b0" ..
    "cbc200330574bb9802e8d502000089450405b979379ee8c802000031d26a6459" ..
    "f7f189d3a148bb98026a0f596a155ae8a402000089c789f9a14cbb98026a175a" ..
    "e8930200005750a168bb980203453431c96a645ae87f02000089c739fb72366a" ..
    "645a29faa16cbb9802e86a02000001c739fb72346a645a29faa170bb9802e855" ..
    "02000001c739fb7234595f31c06afd5a6a015beb33595f8d470239c80f4cc86a" ..
    "055831d231dbeb20595f8d470239c80f4cf86afc586afe5a6a025beb0b595f6a" ..
    "fa586af65a6a035b89450c89552451578b45040572f36e3ce8060200005f5929" ..
    "f94131d2f7f18d043af6451020741a8b5604c1ea1c85d27507836d300340eb09" ..
    "83fa037704836d30026a0f596a3f5ae8c40100008945208b4504052b6da6dae8" ..
    "bf01000089c783e7016a1f5985db740f83fb02741583fb0374166a645beb1a68" ..
    "9b0000005b83c702eb0f6a785b47eb096a1a596a375b83ef0231d2f7f101da89" ..
    "5528897d2c8b45088b1889dac1ea1183e27f31c0f645100174288b450c034530" ..
    "030550bb98023b1558bb98027206030554bb98023b1560bb9802720603055cbb" ..
    "980289450cf6451010741b8d020345246a2d596a635ae81d01000081e3ffff01" ..
    "ffc1e01109c3f645100874248b45286a325968c80000005ae8fb0000008b4d2c" ..
    "83e10fc1e11881e300fefff009cb09c38b45088918f64510017514f64510040f" ..
    "84b0000000837d14000f84a6000000c74500000000008d4500506a0d89f1e8f5" ..
    "b9e9008b450089452431db83fb170f83810000000fb6bb80bb9802837d240075" ..
    "0d83ff1074698d47e683f8047261c74500000000008d4500505789f1e8b7b9e9" ..
    "008b450003450cf6451004742e8b4d1485c97427505169c3b979379e05997982" ..
    "5a034504e85a000000598d0c4d0100000031d2f7f15801d02b45148b4d188b55" ..
    "1ce832000000505789f1e869c2e90043e976fffffff6451002740cff75206a2b" ..
    "89f1e851c2e9006a0156e8446df20083c40883c4389d61c339c80f4cc139d00f" ..
    "4fc2c389c2c1ea1031d069c02d35eb7f89c2c1ea0f31d069c08ba66c8489c2c1" ..
    "ea1031d0c3"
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
            pos        = p.pos, acad = p.acad,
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
            pos        = POS_MATURATION, acad = ACADEMY_TIER,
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
    if c.pos   then flags = flags + 32 end
    if c.acad  then flags = flags + 64 end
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

    log("MLYouth 2: realistic youth academy & reborn-player overhaul + pos maturation & club-tier academies")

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
        "RESULT: installed. MLYouth v2 [%s] %s (age %d-%d, drop %d/%d@%d/%d@%d, jitter +/-%d, arch G%d/N%d/L%d/B%d, pos=%s, acad=%s, flags 0x%02x).",
        PRESET, c.enable == 1 and "active" or "disabled",
        c.min_age, c.max_age,
        c.base_drop, c.star_drop, c.star_ovr, c.elite_drop, c.elite_ovr,
        c.jitter,
        c.gem_pct, normal_pct, c.late_pct, c.bust_pct,
        c.pos and "on" or "off", c.acad and "on" or "off",
        c.flags
    ))
end

return m
