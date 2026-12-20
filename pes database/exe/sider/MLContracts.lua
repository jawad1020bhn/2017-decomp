-- MLContracts.lua v1 - Modern Contract Lengths, Renewals & Wage Demands for PES 2017
-- (Sider Lua module).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaa...) and 1.05 "v5"
-- (sha256 910993c9...); all three hooked functions and all 16 call sites are
-- byte-identical across both builds, and every place is verified first.
--
-- What this changes (Master League only; Become a Legend stays vanilla):
--   1. Contract lengths (fcn_0388a1be, 12 call sites):
--        Stops young prospects and prime stars from taking random 1-2 year
--        deals and walking for free; caps veterans (<=2 at 31-32, 1 at 33+).
--        Respects fcn_03887f5d (harmonizes with MLMoney.lua YEARS_LIMIT = 5).
--   2. Renewal protection (fcn_036623d3, call site 0x0366308b):
--        Lowers vanilla's silent cutoff (value 30, or 20 on event 3) to
--        RENEW_MIN_VAL (default 10) and RENEW_YOUTH_VAL (default 5) for
--        age <= YOUTH_AGE. Strictly preserves bit 31 (retiring) and deal
--        states 9/10 (already leaving).
--   3. Wage demands (fcn_038ace2a, 3 call sites):
--        Caps vanilla's up-to-+30% low-value wage demand spike to
--        +WAGE_CAP_PCT% (default +10%), applies a veteran discount at
--        age >= VET_AGE, and applies a loyalty discount at val >= LOYALTY_VAL,
--        using exact 64-bit integer arithmetic.
--
-- Cave: 0x02606000..0x026063ba (0x40 config + 891 B code = 955 B) in the
-- .code zero tail (right after MLYouth.lua at 0x02605000..0x02605499; leaves
-- 0x02604000 free for relocating NoFoulReplay.lua).
-- Matches contracts_cave.py byte for byte (verified by test_contracts.py).
--
-- Install: copy into sider/modules/ and add `lua.module = "MLContracts.lua"` to
-- sider.ini (safe in any load order alongside all other modules).

local m = {}

-- ---------------------------------------------------------------------------
-- User settings
-- ---------------------------------------------------------------------------
local ENABLE           = true        -- false: pure pass-through
local PRESET           = "nextgen"   -- "nextgen" | "realistic" | "protective" | "vanilla" | "custom"

-- Feature toggles & tuning (used when PRESET == "custom")
local DEAL_YEARS       = true
local RENEW_PROTECT    = true
local WAGE_REFORM      = true

local YOUTH_AGE        = 23
local YOUTH_MIN_YR     = 3           -- prospects never take 1-2 year deals
local PRIME_AGE        = 28
local PRIME_MIN_YR     = 2
local STAR_VAL         = 65          -- value byte >= 65 targets >= 4 years (if allowed)
local VET_AGE          = 31
local VET_MAX_YR       = 2           -- age 31-32 capped at 2; age 33+ capped at 1
local RENEW_MIN_VAL    = 10          -- vanilla: 30 (20 on event 3)
local RENEW_YOUTH_VAL  = 5           -- youth/prospects protected from free walkouts
local WAGE_CAP_PCT     = 10          -- cap low-value spike (vanilla up to +30%)
local VET_DISC_PCT     = 5           -- veteran renewal discount (%)
local LOYALTY_VAL      = 70
local LOYALTY_DISC_PCT = 5           -- high-value loyalty discount (%)

-- ---------------------------------------------------------------------------
-- Presets
-- ---------------------------------------------------------------------------
local PRESETS = {
    nextgen = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        youth_age = 23, youth_min_yr = 3, prime_age = 28, prime_min_yr = 2,
        star_val = 65, vet_age = 31, vet_max_yr = 2,
        renew_min_val = 10, renew_youth_val = 5,
        wage_cap_pct = 10, vet_disc_pct = 5, loyalty_val = 70, loyalty_disc_pct = 5,
    },
    realistic = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        youth_age = 22, youth_min_yr = 3, prime_age = 28, prime_min_yr = 2,
        star_val = 70, vet_age = 31, vet_max_yr = 2,
        renew_min_val = 15, renew_youth_val = 8,
        wage_cap_pct = 15, vet_disc_pct = 5, loyalty_val = 75, loyalty_disc_pct = 3,
    },
    protective = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        youth_age = 24, youth_min_yr = 4, prime_age = 29, prime_min_yr = 3,
        star_val = 60, vet_age = 32, vet_max_yr = 2,
        renew_min_val = 5, renew_youth_val = 0,
        wage_cap_pct = 5, vet_disc_pct = 10, loyalty_val = 65, loyalty_disc_pct = 8,
    },
    vanilla = {
        enable = 0, f_years = false, f_cand = false, f_wage = false,
        youth_age = 23, youth_min_yr = 1, prime_age = 28, prime_min_yr = 1,
        star_val = 127, vet_age = 32, vet_max_yr = 2,
        renew_min_val = 30, renew_youth_val = 30,
        wage_cap_pct = 30, vet_disc_pct = 0, loyalty_val = 127, loyalty_disc_pct = 0,
    },
}

-- ---------------------------------------------------------------------------
-- Addresses and assembled cave (from contracts_cave.py)
-- ---------------------------------------------------------------------------
local CAVE     = 0x029ffa00        -- .idata page-tail padding (past vsz 0x029ffa00)
local CFG_SIZE = 0x40
local CODE_OFF = 0x40
local CAND_OFF = 0x13d
local WAGE_OFF = 0x22f

local ENTRIES = {
    { 0x0388a1be, "5589e583ec0c535657e8191ff9ff8b58", "deal_years entry" },
    { 0x036623d3, "5589e583ec08535657e8049d1b008b70", "renew_cand entry" },
    { 0x038ace2a, "5589e583ec105657e8aef2f6ff8b7d08", "renew_wage entry" },
}

local YEARS_SITES = {
    { 0x03659fea, "51e8cf01230083c40c89" },
    { 0x036627bf, "50e8fa79220083c40c89" },
    { 0x03662fff, "52e8ba7122000fb6c0c1" },
    { 0x036635fc, "00e8bd6b22008b8eb000" },
    { 0x03664c2d, "00e88c5522000fb6c0c1" },
    { 0x03665377, "50e8424e220083c40c8d" },
    { 0x036e2853, "52e866791a0083c40c89" },
    { 0x0388b2b7, "00e802efffff83c43489" },
    { 0x038916f8, "00e8c18affff83c420e9" },
    { 0x03891842, "00e87789ffff83c43489" },
    { 0x03891b85, "00e83486ffff8b572c89" },
    { 0x03892ae0, "00e8d976ffff8b4f2c8b" },
}
local CAND_SITES = {
    { 0x0366308b, "ffe843f3ffff84c00f84" },
}
local WAGE_SITES = {
    { 0x03662fb0, "ffe8759e24008985fcff" },
    { 0x036635c3, "ffe8629824008b4e3089" },
    { 0x03664bf4, "ffe8318224008b4f2c8b" },
}

local CODE_HEX =
    "ff74240cff74240cff74240ce86da7e80083c40c53565789c68b5c2410833d00" ..
    "fa9f02000f840d010000f70504fa9f02010000000f84fd00000085db0f84f500" ..
    "0000e8de8de00089c1e86399e00083f80c0f85e0000000e849c6e10085c00f84" ..
    "d30000008b483085c90f84c8000000ff7304ff33e87c2de20085c00f84b60000" ..
    "0089c78b471cc1e80783e03f8b97b4000000c1ea1783e27f3b0508fa9f027720" ..
    "8b0d0cfa9f0239ce7d0289ce3b1518fa9f02726083fe047d5bbe04000000eb54" ..
    "3b0510fa9f0277208b0d14fa9f0239ce7d0289ce3b1518fa9f02723883fe047d" ..
    "33be04000000eb2c3b051cfa9f02730c83fe037e1fbe03000000eb1883f82077" ..
    "0e8b0d20fa9f0239ce7e0989ceeb05be0100000053e80384e80083c40483f801" ..
    "7d05b80100000039c67e0289c683fe017d05be0100000089f05f5e5bc3535657" ..
    "8b5c241053e84928c60084c00f85d2000000833d00fa9f02000f84bd000000f7" ..
    "0504fa9f02020000000f84ad00000085db0f84a5000000e8a98ce00089c1e82e" ..
    "98e00083f80c0f8590000000e814c5e10085c00f84830000008b703085f6747c" ..
    "ff7304ff3389f1e8492ce20085c0746c89c78b87b4000000a900000080755d53" ..
    "8d8e0cb8cc00e87827c60084c07420538d8e0cb8cc00e8060b720085c074108b" ..
    "501483e20f83fa09743283fa0a742d8b471cc1e80783e03f8b97b4000000c1ea" ..
    "1783e27f8b0d24fa9f023b0508fa9f0277068b0d28fa9f0239ca730831c05f5e" ..
    "5bc20400b8010000005f5e5bc20400ff742404e8b2d1ea0083c40453565789c6" ..
    "8b5c241085f60f8429010000833d00fa9f02000f841c010000f70504fa9f0204" ..
    "0000000f840c01000085db0f8404010000e8af8be00089c1e83497e00083f80c" ..
    "0f85ef000000e81ac4e10085c00f84e20000008b483085c90f84d7000000ff73" ..
    "04ff33e84d2be20085c00f84c500000089c78b9fb4000000c1eb1783e37f8b7f" ..
    "1cc1ef0783e73f8b0d2cfa9f0283f91e7605b91e00000083fb3c732f83f91e73" ..
    "2ab83c00000029d88d144d0000000039c2731881c2c80000008d88c800000089" ..
    "f052f7e283c404f7f189c68b0d30fa9f0283f9327605b9320000003b3d1cfa9f" ..
    "02721885c97414ba6400000029ca89f0f7e2b964000000f7f189c68b0d38fa9f" ..
    "0283f9327605b9320000003b1d34fa9f02721885c97414ba6400000029ca89f0" ..
    "f7e2b964000000f7f189c683fe017305be0100000089f05f5e5bc3"
-- ---------------------------------------------------------------------------
-- Pure Lua LE helpers (no dependency on memory.pack in Sider 3.6.0)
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
            enable = ENABLE and p.enable or 0,
            f_years = p.f_years, f_cand = p.f_cand, f_wage = p.f_wage,
            youth_age = p.youth_age, youth_min_yr = p.youth_min_yr,
            prime_age = p.prime_age, prime_min_yr = p.prime_min_yr,
            star_val = p.star_val, vet_age = p.vet_age, vet_max_yr = p.vet_max_yr,
            renew_min_val = p.renew_min_val, renew_youth_val = p.renew_youth_val,
            wage_cap_pct = p.wage_cap_pct, vet_disc_pct = p.vet_disc_pct,
            loyalty_val = p.loyalty_val, loyalty_disc_pct = p.loyalty_disc_pct,
        }
    else
        c = {
            enable = ENABLE and 1 or 0,
            f_years = DEAL_YEARS, f_cand = RENEW_PROTECT, f_wage = WAGE_REFORM,
            youth_age = YOUTH_AGE, youth_min_yr = YOUTH_MIN_YR,
            prime_age = PRIME_AGE, prime_min_yr = PRIME_MIN_YR,
            star_val = STAR_VAL, vet_age = VET_AGE, vet_max_yr = VET_MAX_YR,
            renew_min_val = RENEW_MIN_VAL, renew_youth_val = RENEW_YOUTH_VAL,
            wage_cap_pct = WAGE_CAP_PCT, vet_disc_pct = VET_DISC_PCT,
            loyalty_val = LOYALTY_VAL, loyalty_disc_pct = LOYALTY_DISC_PCT,
        }
    end
    c.youth_min_yr     = clamp(c.youth_min_yr, 1, 5)
    c.prime_min_yr     = clamp(c.prime_min_yr, 1, 5)
    c.vet_max_yr       = clamp(c.vet_max_yr, 1, 3)
    c.renew_min_val    = clamp(c.renew_min_val, 0, 127)
    c.renew_youth_val  = clamp(c.renew_youth_val, 0, 127)
    c.wage_cap_pct     = clamp(c.wage_cap_pct, 0, 30)
    c.vet_disc_pct     = clamp(c.vet_disc_pct, 0, 50)
    c.loyalty_disc_pct = clamp(c.loyalty_disc_pct, 0, 50)
    local flags = 0
    if c.f_years then flags = flags + 1 end
    if c.f_cand  then flags = flags + 2 end
    if c.f_wage  then flags = flags + 4 end
    c.flags = flags
    return c
end

local function build_cfg(c)
    local out = table.concat({
        pack_u32(c.enable),
        pack_u32(c.flags),
        pack_u32(c.youth_age),
        pack_u32(c.youth_min_yr),
        pack_u32(c.prime_age),
        pack_u32(c.prime_min_yr),
        pack_u32(c.star_val),
        pack_u32(c.vet_age),
        pack_u32(c.vet_max_yr),
        pack_u32(c.renew_min_val),
        pack_u32(c.renew_youth_val),
        pack_u32(c.wage_cap_pct),
        pack_u32(c.vet_disc_pct),
        pack_u32(c.loyalty_val),
        pack_u32(c.loyalty_disc_pct),
        pack_u32(0),
    })
    assert(#out == CFG_SIZE)
    return out
end

function m.init(ctx)
    local c = resolve_cfg()
    local cfg_bin  = build_cfg(c)
    local code_bin = from_hex(CODE_HEX)
    local image    = cfg_bin .. code_bin
    assert(#cfg_bin == CODE_OFF)

    log("MLContracts 1: modern contract lengths, renewal protection & wage reform")

    -- 1. Verify all 3 function entries.
    local ok_all = true
    for _, e in ipairs(ENTRIES) do
        local want = from_hex(e[2])
        local got = memory.read(e[1], #want)
        local ok = (got == want)
        log(string.format("check: %-18s at %08x  %s", e[3], e[1],
            ok and "as expected" or "DIFFERENT"))
        if not ok then ok_all = false end
    end

    -- 2. Verify all 16 call sites (original bytes or already hooked to our cave).
    local site_list = {}
    local already = 0
    local function add_sites(tbl, tgt, label)
        for _, s in ipairs(tbl) do
            local addr, hex = s[1], s[2]
            local want = from_hex(hex)
            local got = memory.read(addr - 1, #want)
            local ok = (got == want)
            if not ok and got and #got == #want then
                local cb = got:sub(2, 6)
                if cb:byte(1) == 0xe8 and addr + 5 + unpack_i32(cb:sub(2, 5)) == tgt then
                    ok = true
                    already = already + 1
                end
            end
            if not ok then
                log(string.format("check: %-18s at %08x  DIFFERENT", label, addr))
                ok_all = false
            end
            site_list[#site_list + 1] = { addr, want:sub(2, 6), tgt, label }
        end
    end
    add_sites(YEARS_SITES, CAVE + CODE_OFF,            "deal_years call")
    add_sites(CAND_SITES,  CAVE + CODE_OFF + CAND_OFF, "renew_cand call")
    add_sites(WAGE_SITES,  CAVE + CODE_OFF + WAGE_OFF, "renew_wage call")
    if ok_all then
        log(string.format("check: %-18s (%d sites)  as expected", "call sites", #site_list))
    end

    -- 3. Verify cave is zero (or already installed).
    local room = memory.read(CAVE, #image)
    local empty = (room == string.rep("\0", #image))
    local same = (room ~= nil and #room == #image
        and room:sub(CODE_OFF + 1) == code_bin
        and already == #site_list)
    log(string.format("check: %-18s at %08x  %s", "free memory", CAVE,
        empty and "empty" or (same and "already installed" or "NOT EMPTY")))

    if not ok_all or (not empty and not same) then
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
    log(string.format("written: %-16s at %08x  ok (%d bytes)", "contracts cave", CAVE, #image))

    -- 5. Patch all 16 call sites with full rollback on any failure.
    local patched = {}
    for _, s in ipairs(site_list) do
        local addr, orig, tgt, label = s[1], s[2], s[3], s[4]
        local patch = pack_rel32(addr + 5, tgt)
        memory.write(addr, patch)
        if memory.read(addr, 5) ~= patch then
            local restored_ok = true
            for j = #patched, 1, -1 do
                local pa, po = patched[j][1], patched[j][2]
                memory.write(pa, po)
                if memory.read(pa, 5) ~= po then restored_ok = false end
            end
            memory.write(addr, orig)
            if memory.read(addr, 5) ~= orig then restored_ok = false end
            memory.write(CAVE, string.rep("\0", #image))
            log(string.format("RESULT: a change did not go in. %s at %08x; %s",
                label, addr, restored_ok and "restored." or "restore failed."))
            return
        end
        patched[#patched + 1] = { addr, orig }
    end
    log(string.format("written: %-16s (%d sites)  ok", "call sites", #patched))

    log(string.format(
        "RESULT: installed. MLContracts v1 [%s] %s (youth<=%d min %dy, prime<=%d min %dy, vet>=%d max %dy, renew min %d/%d, wage cap +%d%% vet-%d%% loy-%d%%, flags 0x%02x).",
        PRESET, c.enable == 1 and "active" or "disabled",
        c.youth_age, c.youth_min_yr, c.prime_age, c.prime_min_yr,
        c.vet_age, c.vet_max_yr,
        c.renew_min_val, c.renew_youth_val,
        c.wage_cap_pct, c.vet_disc_pct, c.loyalty_disc_pct,
        c.flags
    ))
end

return m
