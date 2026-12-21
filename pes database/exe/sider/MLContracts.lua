-- MLContracts.lua v2 - Modern Contract Lengths, Renewals & Wage Demands for PES 2017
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
--   New in v2 (packed into the existing reserved dword at CAVE+0x3c; same 0x40 cfg):
--   4. GK veteran longevity curve (GK_LONGEVITY, GK_VET_BONUS default 3):
--        Registered goalkeepers ((rec+0x04 >> 28) & 0xf == 0) get eff_age =
--        max(0, age - GK_VET_BONUS) for veteran contract caps and vet wage discount.
--   5. Club-ranking negotiation pull (CLUB_RANK_PULL, RANK_PULL_PCT/TOP):
--        Top-ranked clubs (1..RANK_PULL_TOP via fcn_031b1c34, verified rec_id ==
--        club_id) add +1 year (up to 4, clamped to max_yr) for age <= PRIME_AGE
--        and receive an exact 64-bit -RANK_PULL_PCT% wage discount.
--
-- Cave: 0x029ffa00..0x029ffd79 (0x40 config + 825 B code = 889 B, 67 B spare
-- before MLNews 2b at 0x029ffdbc) in .idata page-tail padding.
-- Matches contracts_cave.py byte for byte (verified by test_contracts.py).
--
-- Install: copy into sider/modules/ and add `lua.module = "MLContracts.lua"` to
-- sider.ini (safe in any load order alongside all other modules).

local m = {}

-- ---------------------------------------------------------------------------
-- User settings
-- ---------------------------------------------------------------------------
local ENABLE           = true        -- false: pure pass-through
local PRESET           = "nextgen"   -- "nextgen" | "realistic" | "protective" | "vanilla_plus" | "vanilla" | "custom"

-- Feature toggles & tuning (used when PRESET == "custom")
local DEAL_YEARS       = true
local RENEW_PROTECT    = true
local WAGE_REFORM      = true
local GK_LONGEVITY     = true        -- v2: GK veteran curve
local CLUB_RANK_PULL   = true        -- v2: top-club contract pull & wage discount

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
local GK_VET_BONUS     = 3           -- v2: extra veteran years for GKs (0..6)
local RANK_PULL_PCT    = 8           -- v2: top-club wage ask discount % (0..30)
local RANK_PULL_TOP    = 30          -- v2: club ranking cutoff (0..250)

-- ---------------------------------------------------------------------------
-- Presets
-- ---------------------------------------------------------------------------
local PRESETS = {
    nextgen = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        f_gk = true, f_rank = true,
        youth_age = 23, youth_min_yr = 3, prime_age = 28, prime_min_yr = 2,
        star_val = 65, vet_age = 31, vet_max_yr = 2,
        renew_min_val = 10, renew_youth_val = 5,
        wage_cap_pct = 10, vet_disc_pct = 5, loyalty_val = 70, loyalty_disc_pct = 5,
        gk_vet_bonus = 3, rank_pull_pct = 8, rank_pull_top = 30,
    },
    realistic = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        f_gk = true, f_rank = true,
        youth_age = 22, youth_min_yr = 3, prime_age = 28, prime_min_yr = 2,
        star_val = 70, vet_age = 31, vet_max_yr = 2,
        renew_min_val = 15, renew_youth_val = 8,
        wage_cap_pct = 15, vet_disc_pct = 5, loyalty_val = 75, loyalty_disc_pct = 3,
        gk_vet_bonus = 3, rank_pull_pct = 5, rank_pull_top = 20,
    },
    protective = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        f_gk = true, f_rank = true,
        youth_age = 24, youth_min_yr = 4, prime_age = 29, prime_min_yr = 3,
        star_val = 60, vet_age = 32, vet_max_yr = 2,
        renew_min_val = 5, renew_youth_val = 0,
        wage_cap_pct = 5, vet_disc_pct = 10, loyalty_val = 65, loyalty_disc_pct = 8,
        gk_vet_bonus = 4, rank_pull_pct = 12, rank_pull_top = 50,
    },
    vanilla_plus = {
        enable = 1, f_years = true, f_cand = true, f_wage = true,
        f_gk = false, f_rank = false,
        youth_age = 23, youth_min_yr = 3, prime_age = 28, prime_min_yr = 2,
        star_val = 65, vet_age = 31, vet_max_yr = 2,
        renew_min_val = 10, renew_youth_val = 5,
        wage_cap_pct = 10, vet_disc_pct = 5, loyalty_val = 70, loyalty_disc_pct = 5,
        gk_vet_bonus = 0, rank_pull_pct = 0, rank_pull_top = 0,
    },
    vanilla = {
        enable = 0, f_years = false, f_cand = false, f_wage = false,
        f_gk = false, f_rank = false,
        youth_age = 23, youth_min_yr = 1, prime_age = 28, prime_min_yr = 1,
        star_val = 127, vet_age = 32, vet_max_yr = 2,
        renew_min_val = 30, renew_youth_val = 30,
        wage_cap_pct = 30, vet_disc_pct = 0, loyalty_val = 127, loyalty_disc_pct = 0,
        gk_vet_bonus = 0, rank_pull_pct = 0, rank_pull_top = 0,
    },
}

-- ---------------------------------------------------------------------------
-- Addresses and assembled cave (from contracts_cave.py)
-- ---------------------------------------------------------------------------
local CAVE     = 0x029ffa00        -- .idata page-tail padding (past vsz 0x029ffa00)
local CFG_SIZE = 0x40
local CODE_OFF = 0x40
local CAND_OFF = 0xeb
local WAGE_OFF = 0x192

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
    "ff74240cff74240cff74240ce86da7e80083c40c53565755bd00fa9f0289c68b" ..
    "5c2414837d00000f84b7000000f74504010000000f84aa000000e86902000085" ..
    "c00f849d00000089c78b471cc1e80783e03f8b8fb4000000c1e91783e17f3b45" ..
    "0877058b450ceb083b451077298b451439c67d0289c63b4d18720a83fe047d05" ..
    "be04000000e86d02000084c0743383fe047d2e46eb2be8420200003b451c730c" ..
    "83fe037e1cbe03000000eb1583f820770b8b4d2039ce7e0989ceeb05be010000" ..
    "0053e85684e80083c40483f8017d05b80100000039c67e0289c683fe017d05be" ..
    "0100000089f05d5f5e5bc353565755bd00fa9f028b5c241453e89528c60084c0" ..
    "0f8580000000837d00007476f7450402000000746de88e01000085c0746489c7" ..
    "89d6f787b4000000000000807554538d8e0cb8cc00e80928c60084c07420538d" ..
    "8e0cb8cc00e8970b720085c074108b501483e20f83fa09742983fa0a74248b47" ..
    "1cc1e80783e03f8b97b4000000c1ea1783e27f8b4d243b450877038b4d2839ca" ..
    "730431c0eb05b8010000005d5f5e5bc20400ff742404e84fd2ea0083c4045356" ..
    "5755bd00fa9f0289c68b5c241485f60f84d5000000837d00000f84cb000000f7" ..
    "4504040000000f84be000000e8d700000085c00f84b100000089c7528b9fb400" ..
    "0000c1eb1783e37f8b471cc1e80783e03fe8e7000000508b4d2c83f91e7605b9" ..
    "1e00000083fb3c732b83f91e7326b83c00000029d88d144d0000000039c27314" ..
    "81c2c80000008d88c800000089f0f7e2f7f189c6588b4d3083f9327605b93200" ..
    "00003b451c7205e8450000008b4d3883f9327605b9320000003b5d347205e82e" ..
    "0000005ae88e00000084c074130fb64d3d83f9327605b932000000e811000000" ..
    "83fe017305be0100000089f05d5f5e5bc385c97412ba6400000029ca89f0f7e2" ..
    "6a6459f7f189c6c385db742ee8748be00089c1e8f996e00083f80c751de8e3c3" ..
    "e10085c074148b483085c9740d51ff7304ff33e81d2be2005ac331c0c3f6453f" ..
    "017413f74704000000f0750a0fb6553c29d0790231c0c3f6453f0274390fb645" ..
    "3e85c074318b87a800000083f8ff74265089e0508d8acc84cc00e8d51e7b005a" ..
    "391075128b500485d27e0b0fb6453e39c27703b001c330c0c3"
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
            f_gk = p.f_gk, f_rank = p.f_rank,
            youth_age = p.youth_age, youth_min_yr = p.youth_min_yr,
            prime_age = p.prime_age, prime_min_yr = p.prime_min_yr,
            star_val = p.star_val, vet_age = p.vet_age, vet_max_yr = p.vet_max_yr,
            renew_min_val = p.renew_min_val, renew_youth_val = p.renew_youth_val,
            wage_cap_pct = p.wage_cap_pct, vet_disc_pct = p.vet_disc_pct,
            loyalty_val = p.loyalty_val, loyalty_disc_pct = p.loyalty_disc_pct,
            gk_vet_bonus = p.gk_vet_bonus,
            rank_pull_pct = p.rank_pull_pct, rank_pull_top = p.rank_pull_top,
        }
    else
        c = {
            enable = ENABLE and 1 or 0,
            f_years = DEAL_YEARS, f_cand = RENEW_PROTECT, f_wage = WAGE_REFORM,
            f_gk = GK_LONGEVITY, f_rank = CLUB_RANK_PULL,
            youth_age = YOUTH_AGE, youth_min_yr = YOUTH_MIN_YR,
            prime_age = PRIME_AGE, prime_min_yr = PRIME_MIN_YR,
            star_val = STAR_VAL, vet_age = VET_AGE, vet_max_yr = VET_MAX_YR,
            renew_min_val = RENEW_MIN_VAL, renew_youth_val = RENEW_YOUTH_VAL,
            wage_cap_pct = WAGE_CAP_PCT, vet_disc_pct = VET_DISC_PCT,
            loyalty_val = LOYALTY_VAL, loyalty_disc_pct = LOYALTY_DISC_PCT,
            gk_vet_bonus = GK_VET_BONUS,
            rank_pull_pct = RANK_PULL_PCT, rank_pull_top = RANK_PULL_TOP,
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
    c.gk_vet_bonus     = clamp(c.gk_vet_bonus, 0, 6)
    c.rank_pull_pct    = clamp(c.rank_pull_pct, 0, 30)
    c.rank_pull_top    = clamp(c.rank_pull_top, 0, 250)
    local flags = 0
    if c.f_years then flags = flags + 1 end
    if c.f_cand  then flags = flags + 2 end
    if c.f_wage  then flags = flags + 4 end
    c.flags = flags
    local v2_flags = 0
    if c.f_gk   then v2_flags = v2_flags + 1 end
    if c.f_rank then v2_flags = v2_flags + 2 end
    c.v2_flags = v2_flags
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
        string.char(c.gk_vet_bonus, c.rank_pull_pct, c.rank_pull_top, c.v2_flags),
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

    log("MLContracts 2: modern contract lengths, renewals, wages + GK curve & club-rank pull")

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
        "RESULT: installed. MLContracts v2 [%s] %s (youth<=%d min %dy, prime<=%d min %dy, vet>=%d max %dy, renew min %d/%d, wage cap +%d%% vet-%d%% loy-%d%%, gk+%dy, rank top%d -%d%%, flags 0x%02x/0x%02x).",
        PRESET, c.enable == 1 and "active" or "disabled",
        c.youth_age, c.youth_min_yr, c.prime_age, c.prime_min_yr,
        c.vet_age, c.vet_max_yr,
        c.renew_min_val, c.renew_youth_val,
        c.wage_cap_pct, c.vet_disc_pct, c.loyalty_disc_pct,
        c.gk_vet_bonus, c.rank_pull_top, c.rank_pull_pct,
        c.flags, c.v2_flags
    ))
end

return m
