-- MLNews.lua: the news cave - the ranking trigger plus six more stories,
-- all armed through the game's own posters (Sider Lua module).
-- Made for PES2017.exe sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f.
--
-- What it changes, in the running game only (no file is touched):
--   The daily news and the staff report already know one item by heart: the
--   club's place compared with where it stood at the last event 31 (the
--   game's own trigger, kind 0x44, posted by the game's own poster on event
--   31's day). This module posts that same trigger - byte-identical
--   arguments, vanilla's own poster - on the first of every month, whenever
--   the club's place has moved at least THRESHOLD places away from that
--   reference and no such item is already pending. The item therefore lands
--   on exactly the screens vanilla puts it on (InfoNewsGeneral's feed and
--   the staff report), because nothing new is routed anywhere: it is
--   vanilla's trigger, vanilla's record, vanilla's builders.
--   No counter is stored anywhere: every run recomputes the gap from the
--   mode object, the pending check reads the game's own record table, and
--   the same save arms the same news. With ENABLE = false the game runs
--   exactly as it does without this module.
--
-- The same cave also arms the Competition board's decisive-fixture item
-- (kind 0x19), the game's own "a competition's decisive match is still
-- ahead" record: any day, Master League or BL, for every competition the
-- game itself would name (never ids 0x38/0x39/0x3a/0x67, host club grade
-- 5, the competition's flag at +0x208 = 1) that owns a fixture whose
-- round & 0xfff is 0x35 and whose date is still ahead of today, and for
-- which no 0x19 record with that competition as subject is pending. The
-- record is written by the game's own poster with fcn_0360a350's own
-- eight arguments (the id pair at 0x24fba78, the kind, the day counter,
-- today, the competition id, the globals 0x24fbab8 / 0x24fbaa8, a zero),
-- so the InfoNewsCompe builders fcn_036a91cc / fcn_036a8bf7 read it on
-- the Competition screen exactly as they read vanilla's - the day tag at
-- +0x18 is today, the subject at +0x20 is the competition. One record
-- per competition until the game removes it: the kind+subject pending
-- check is the same dedup fcn_0360a350 itself performs.
--
-- Four cards ride the same day-begin arm, each with the vanilla armer's
-- own arguments and its own gates (news_cave.py has the full read):
--   * the General board's leader item (kind 0x45) - a single arm with
--     fcn_03676016's own second post, never gated on a day: the record
--     is only the trigger, the readers name the live leader from mode
--     state on every render, so one arm stays true forever;
--   * the Transfer board's signing item (kind 0x2c) - over the game's
--     own 70 deal records (mode data +0xd06438, stride 0x1dc), steps
--     1/0x18/0x19 only, the configured user pair skipped, one card per
--     pair (inline kind+pair dedup), the packed date pushed as
--     fcn_038ae451's out-pointer because its return is unreliable
--     mid-push;
--   * the Competition board's deadline-day card (kind 0x36) - only on
--     31 January / 31 August in Master League or Business League, the
--     day's news skip flag (mode+0xddcf04) and a pending kind-0x36
--     record each stopping it;
--   * the staff report's daily card (kind 0x27) - every day in Master
--     League only (its reader fcn_0367c341 lives on that board alone),
--     skip flag clear and no kind-0x27 record pending, the record
--     carrying today's packed date at +0x1c so the reader shows it
--     only on the day it was armed.
-- One step posts nothing: while the rumor queue is empty the cave
-- clears bit 0 of mode+0xd604e8, the gate on the poster fcn_03624b9b's
-- queue feed that nothing in the game ever clears, so the game's own
-- poster keeps feeding it (bit 1, the training step's, is untouched).
--
-- The After-match screen is state, not records: its entry fcn_036c221d
-- formats the match in focus (mode+0xdd0600, cleared at day-begin and
-- set to the user's match at day-end). The cave's second block runs from
-- that entry's own first call, and only there: when the channel is empty
-- it looks for yesterday's finished world match - never one of the
-- user's own fixtures, never competitions 0x38/0x39/0x3a/0x67 - writes
-- that fixture's own number into the channel, and replays the entry's
-- call, so the game's own builders format the story with the game's own
-- texts. The write lives exactly as long as vanilla's own: the next
-- day-begin clears it, or day-end replaces it with the user's match.
--
-- How it is done (the full read of the news system and every address are
-- written up in news_cave.py; all of it read from the decompiled source):
--   * Every news item is a record in one table: mode+0xe4a530, 200 slots of
--     36 bytes, kind u32 at +0, 0xff = free. One poster writes records
--     (fcn_031538bf, stdcall 8, ecx = mode+0xdddef0); one builder per
--     screen reads them. Kind 0x44 is read by fcn_03685f6c (only caller:
--     the InfoNewsGeneral chain fcn_0368e696) and by fcn_036d0796 (the
--     staff-report screens). The vanilla armer is fcn_03676016 on event
--     31's day; it also stores the "from" place at mode+0xe4c150, which
--     the builder compares against the club's place now.
--   * The site is fcn_03676016's own first call (call fcn_0381c0e5, five
--     bytes at 0x03676021): a plain call whose target moves to the cave,
--     which does its checks, calls the very same fcn_0381c0e5 and returns
--     into fcn_03676016, so the day-begin step runs exactly as before.
--   * The ranking arm checks, in order: ENABLE, a mode object, Master League
--     (fcn_038093f1 == 0xc), the first of the month (fcn_038ae451), not
--     event 31's day (fcn_038558cc - vanilla arms 0x44 itself that day),
--     a set reference (mode+0xe4c150), a gap of at least THRESHOLD between
--     the club's place now (fcn_0381e2eb key 0x21017c6 -> fcn_03138333
--     over mode+0xcc84cc) and that reference, and no pending 0x44 record
--     (fcn_0313844f). Only then does it post, with fcn_03676016's own
--     eight arguments, and the record the builders read is the record
--     vanilla writes.
--
-- The module first checks that the game holds the expected call at the site
-- and that the cave is empty. If anything differs, it writes nothing and logs
-- why in sider.log; a failed site write restores the original bytes.
--
-- Install: copy this file into the "modules" folder next to sider.exe and add
--     lua.module = "MLNews.lua"
-- to sider.ini (in any order relative to the other modules).
--
-- Uses only: log, memory.read, memory.write, string, table, math, ipairs,
-- tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

-- Set to false to run all safety checks and log without writing anything to memory.
local WRITE = true

-- Master League only for the ranking item; the decisive-fixture stories
-- (0x19) run in Master League and BL alike. true arms every story the
-- cave carries (ranking, decisive fixture, world story, leader,
-- signing, window, staff card, queue re-arm); false leaves the game
-- alone. The per-story gates live in the cave itself (news_cave.py).
local ENABLE = true

-- How far the club's place must be from the event-31 reference before the
-- first of the month arms the news. 3 = a three-place gap; 0 = any move.
local THRESHOLD = 3

-- ======================= end of settings =========================

local CAVE = 0x02597700            -- .code tail of zeros, after MLRanking's cave
local DATA_SIZE = 0x8               -- ENABLE and THRESHOLD the cave reads
local CODE_OFF = 0x8

-- fcn_03676016 starts with "e8 rel32" (call fcn_0381c0e5) at 0x03676021. The
-- patch keeps the call and only moves its target to the cave, which does its
-- checks and calls the very same fcn_0381c0e5, so the day-begin step runs
-- either way.
local SITE_NAME = "day-begin call"
local SITE = 0x03676021
local SITE_BYTES = "e8bf601a00"
local PATCH_LEN = 5
local FCN_REPLAY = 0x0381c0e5

-- fcn_036c221d (the After-match screen's entry) opens with the same
-- "e8 rel32" call to fcn_0381c0e5 at 0x036c2225. Its patch lands in the
-- cave's second block (news_cave.py: AM_ADDR = CAVE + CODE_OFF + AM_OFF),
-- which fills the match in focus with yesterday's world match when the
-- day is otherwise empty; the entry then runs its own builders unchanged.
local SITE2_NAME = "after-match call"
local SITE2 = 0x036c2225
local SITE2_BYTES = "e8bb9e1500"
local AM_OFF = 0x812

-- The cave code, generated by news_cave.py (test_news.py checks that it
-- matches news_cave.assemble() byte for byte).
local CODE_HEX =
    "60833d00775902000f84fd070000a1e003650285c00f84f00700008b703085f6" ..
    "0f84e507000083ec6089e5c7455c000000008d450050e80e6d310183c404e81a" ..
    "11270189c1e89f1c270183f80c0f85f3000000c745101f0000000fb786b0cbc2" ..
    "008945148d7d148d5d105753e853e12b0183c40884c00f85ca000000c7451800" ..
    "0000008d7d1c8d5d185368c61710025789f1e84c6b28018d7d1c578d8ecc84cc" ..
    "00e8850bba0085c00f8e980000003d8a0200000f878d00000089451c8b8e50c1" ..
    "e40085c97508898650c1e40089c129c87902f7d83b05047759027d09c7455c01" ..
    "000000eb61c74510440000008d7d10578d8ef0dedd00e84c0cba0084c075478b" ..
    "451c898650c1e400c7451400000000c74518000000008d45188d5d148d4d1050" ..
    "68c4ee4f0268d4ee4f0268c417100268b8b1620253516894ee4f028d8ef0dedd" ..
    "00e871c0bb0031db3b9ee8ec5f000f8dc001000081fb2c0100007e088dbe40e8" ..
    "5f00eb0e69c3240200008dbe802e550001c70fb7076683f8380f848f01000066" ..
    "83f8390f84850100006683f83a0f847b0100006683f8670f84710100000fb74f" ..
    "4e6683f9ff741951e804b2280185c00f84590100006683785c050f854e010000" ..
    "0fb70750e82804310183c40484c00f843a01000083bf08020000010f852d0100" ..
    "000fb7178d8630a5e40031c981f9c80000007d15833819750a663950200f840b" ..
    "01000083c02441ebe3c74534000000008b45343d282300000f8df000000069c8" ..
    "4c0200008d964c156f0001ca0fb7420625ff0f000083f835757d0fb742048945" ..
    "308d453050e8daec2b0183c4048945540fb70f894d388d453850e8c5ec2b0183" ..
    "c4043b455475508b453469c84c0200008d964c156f0001ca8b420889c125ffff" ..
    "0000c1e010c1e91066c1c90881e1ffff000009c88b4d0089ca81e1ffff0000c1" ..
    "e110c1ea1066c1ca0881e2ffff000009d139c87602eb0983453401e950ffffff" ..
    "0fb7078945480fb78eb0cbc200894d40c7454400000000c7453c190000008d45" ..
    "445068a8ba4f0268b8ba4f028d4548508d4500508d4540508d453c506878ba4f" ..
    "028d8ef0dedd00e8abbebb00eb0043e934feffffc745104500000031c08d7d10" ..
    "578d8ef0dedd00e81b0aba0084c0753ec7451400000000c74518000000008d45" ..
    "188d5d148d4d105068c4ee4f0268d4ee4f0268c417100268b8b1620253516894" ..
    "ee4f028d8ef0dedd00e849bebb0031db8d863864d00069cbdc01000001c8833d" ..
    "30ea4f0200750c837804000f84b3000000eb1b0fb710663b152cea4f02750f8b" ..
    "50043b1530ea4f020f84960000008b481c83f901740e83f918740983f9190f85" ..
    "8000000089c78d8630a5e400b9c800000083382c750f8b1739500475088b5704" ..
    "395008745f83c0244975e68b178955208b5704895524c745282c000000c7452c" ..
    "00000000c74530000000008d4530508d470c50686cea4f0268640a10028d4534" ..
    "50e82369310183c4048d4534508d452c508d4528508d4520508d8ef0dedd00e8" ..
    "73bdbb004383fb460f8222ffffffe80a0d270189c1e88f18270183f80c755f83" ..
    "be04cfdd00007556c745202700000031c08d7d20578d8ef0dedd00e8c708ba00" ..
    "84c0753ac7452400000000c74528000000008d4528506860e74f026870e74f02" ..
    "6854eb0f028d4500508d452450576830e74f028d8ef0dedd00e8f9bcbb00e89a" ..
    "0c270189c1e81f18270183f80c740983f80d0f858000000083be04cfdd000075" ..
    "778b450089c1c1e91081e1ff00000083f901740583f908755fc1e81883f81f75" ..
    "57c745203600000031c08d7d20578d8ef0dedd00e82e08ba0084c0753bc74524" ..
    "00000000c74528000000008d4528506868bb4f026878bb4f0268e46f0e026840" ..
    "4062028d452450576838bb4f028d8ef0dedd00e85fbcbb00e8000c270189c1e8" ..
    "8517270183f80c740983f80d0f850e02000083be04cfdd00000f85010200000f" ..
    "b786b0cbc20085c00f84f2010000483d6d0100000f83e601000069c014020000" ..
    "8d9e2cd5bf0001c30fb783940100003dc80000007605b8c8000000894538c745" ..
    "3c00000000c74550000000008b453c3b45380f8da80100000fbf1443ff453c66" ..
    "83faff0f84970100005289f1e846ae280185c074d789c70fb7470666a9004074" ..
    "cb0fb74f046683f9ff74c125ff0f000083f833740c83f834741083f8357414eb" ..
    "abc7452016000000eb10c7452017000000eb07c745201800000066894d2c0fb7" ..
    "d131c93b8ee8ec5f007d8169c1240200008dbe802e550001c7663917740341eb" ..
    "e2837f5c030f8561ffffff66837f4eff0f8556ffffff8b971402000081e20000" ..
    "f80181fa000008000f843effffffc7453000000000c74534000000008d453450" ..
    "68e66f0e028d45305089f1e83365280185c074048b00eb038b4530508d452c50" ..
    "e8cd592c0183c40884c07542c7453000000000c74534010000008d45345068e6" ..
    "6f0e028d45305089f1e8f564280185c074048b00eb038b4530508d452c50e88f" ..
    "592c0183c40884c00f84befeffff8d8630a5e400b9c80000008b55203910750e" ..
    "0fb7552c663950200f849efeffff83c0244975e50fb796b0cbc200895524c745" ..
    "28000000008d4528506868bb4f026878bb4f028d452c508d4500508d4524508d" ..
    "4520506838bb4f028d8ef0dedd00e844babb00ff4550837d50060f8c4cfeffff" ..
    "83c460837d5c017558c74510440000008d7d10578d8ef0dedd00e8a805ba0084" ..
    "c0753ec7451400000000c74518000000008d45188d5d148d4d105068c4ee4f02" ..
    "68d4ee4f0268c417100268b8b1620253516894ee4f028d8ef0dedd00e8d6b9bb" ..
    "00833d0077590200742183bef4f9d500007518f786e804d60001000000740783" ..
    "a6e804d600fee8bcd1080161e8cc412801c360833d00775902000f8478010000" ..
    "a1e003650285c00f846b0100008b703085f60f846001000083ec4089e56683be" ..
    "0006dd00ff0f854a0100008d450050e8f564310183c4048b450089c381e3ffff" ..
    "000089c1c1e91081e1ff00000089c2c1ea184a7552497506b90c0000004b89c8" ..
    "480fb690a780590283f902753a89d883e003753389d8894d08b96400000031d2" ..
    "f7f185d2750f89d8b99001000031d2f7f185d2750aba1d0000008b4d08eb08ba" ..
    "1c0000008b4d0889d8c1e11009c8c1e21809d0894504c74518000000008d7d1c" ..
    "8d5d185368c61710025789f1e8f26228010fb77d1c85ff0f849800000031db81" ..
    "fb282300000f8d8a00000069c34c02000001f0054c156f000fb71081faffff00" ..
    "00746c66f74006004074640fb7480483f938745b83f939745683f93a745183f9" ..
    "67744c8b48083b4d0475440fb7480c39f9743c0fb7481039f97434a1e0036502" ..
    "8b783431db89d869c02005000005c03b05008b0407c1e8073cff740b0fb6c866" ..
    "89944e0006dd004383fb0272d8eb0643e96affffff83c44061e83f402801c31f" ..
    "1c1f1e1f1e1f1f1e1f1e1f"
local function hex(data)
    local out = {}
    for i = 1, #data do
        out[i] = string.format("%02x", string.byte(data, i))
    end
    return table.concat(out)
end

local function unhex(text)
    local out = {}
    for i = 1, #text, 2 do
        out[#out + 1] = string.char(tonumber(string.sub(text, i, i + 1), 16))
    end
    return table.concat(out)
end

local function u32_bytes(v)
    local out = {}
    for i = 1, 4 do
        out[i] = string.char(v % 256)
        v = math.floor(v / 256)
    end
    return table.concat(out)
end

local function number(name, v, lo, hi)
    if type(v) ~= "number" or v ~= v or v == math.huge or v == -math.huge then
        return name .. " must be a finite number"
    end
    if v < lo or v > hi then
        return string.format("%s must be between %g and %g", name, lo, hi)
    end
    return nil
end

local function settings_fault()
    if type(WRITE) ~= "boolean" then
        return "WRITE must be true or false"
    end
    if type(ENABLE) ~= "boolean" then
        return "ENABLE must be true or false"
    end
    local fault = number("THRESHOLD", THRESHOLD, 0, 1000)
    if fault then
        return fault
    end
    return nil
end

local function build_image()
    -- 0x00..0x03: ENABLE (u32), 0x04..0x07: THRESHOLD (u32),
    -- then the cave code.
    local block = u32_bytes(ENABLE and 1 or 0) .. u32_bytes(THRESHOLD)
    local code = unhex(CODE_HEX)
    if #code == 0 then
        return nil
    end
    return block .. code
end

local function check_bytes(name, address, expected)
    local got = memory.read(address, #expected)
    if got == expected then
        log(string.format("check: %-18s at %08x  ok", name, address))
        return true, got
    end
    log(string.format("check: %-18s at %08x  %s", name, address,
        got == nil and "unreadable" or ("got " .. hex(got))))
    return false, got
end

function m.init(ctx)
    log("MLNews: the cave arms the ranking, fixture, leader, signing, "
        .. "window and staff news through the game's own posters")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end

    local image = build_image()
    if image == nil then
        log("RESULT: nothing written. The module file is damaged (cave image).")
        return
    end

    -- 1. The site must still be the game's own call to fcn_0381c0e5.
    local expected = unhex(SITE_BYTES)
    local ok, got = check_bytes(SITE_NAME, SITE, expected)
    if not ok then
        if got ~= nil and #got == PATCH_LEN and string.sub(got, 1, 1) == "\232" then
            local rel = 0
            local mul = 1
            for i = 2, PATCH_LEN do
                rel = rel + string.byte(got, i) * mul
                mul = mul * 256
            end
            if rel >= 2147483648 then
                rel = rel - 4294967296
            end
            if SITE + PATCH_LEN + rel == CAVE + CODE_OFF then
                log("RESULT: nothing written. The news hook is already installed "
                    .. "(MLNews.lua listed twice in sider.ini).")
                return
            end
        end
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    -- 1b. The After-match entry must still hold its own call too.
    local expected2 = unhex(SITE2_BYTES)
    local ok2, got2 = check_bytes(SITE2_NAME, SITE2, expected2)
    if not ok2 then
        if got2 ~= nil and #got2 == PATCH_LEN and string.sub(got2, 1, 1) == "\232" then
            local rel = 0
            local mul = 1
            for i = 2, PATCH_LEN do
                rel = rel + string.byte(got2, i) * mul
                mul = mul * 256
            end
            if rel >= 2147483648 then
                rel = rel - 4294967296
            end
            if SITE2 + PATCH_LEN + rel == CAVE + CODE_OFF + AM_OFF then
                log("RESULT: nothing written. The news hook is already installed "
                    .. "(MLNews.lua listed twice in sider.ini).")
                return
            end
        end
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    -- 2. The cave must be empty.
    local room = memory.read(CAVE, #image)
    local empty = (room ~= nil and room == string.rep("\0", #image))
    log(string.format("check: %-18s at %08x  %s", "free memory", CAVE,
        empty and "empty" or "NOT EMPTY"))
    if not empty then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write the cave first: nothing jumps to it until the site is patched.
    memory.write(CAVE, image)
    if memory.read(CAVE, #image) ~= image then
        log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
        return
    end

    -- 4. Patch the site; on failure write the original call back.
    local rel = (CAVE + CODE_OFF) - (SITE + PATCH_LEN)
    local patch = "\232" .. u32_bytes(rel % 4294967296)
    memory.write(SITE, patch)
    local stuck = (memory.read(SITE, #patch) == patch)
    log(string.format("written: %-16s at %08x  %s", SITE_NAME, SITE, stuck and "ok" or "FAILED"))
    if not stuck then
        memory.write(SITE, expected)
        local restored = (memory.read(SITE, #expected) == expected)
        log("RESULT: a change did not go in. "
            .. (restored and "Site restored. " or "Site restore failed. ")
            .. "Quit the game, remove the module, send this log.")
        return
    end

    -- 5. Patch the After-match entry; on failure undo both sites.
    local rel2 = (CAVE + CODE_OFF + AM_OFF) - (SITE2 + PATCH_LEN)
    local patch2 = "\232" .. u32_bytes(rel2 % 4294967296)
    memory.write(SITE2, patch2)
    local stuck2 = (memory.read(SITE2, #patch2) == patch2)
    log(string.format("written: %-16s at %08x  %s", SITE2_NAME, SITE2, stuck2 and "ok" or "FAILED"))
    if not stuck2 then
        memory.write(SITE2, expected2)
        memory.write(SITE, expected)
        local back2 = (memory.read(SITE2, #expected2) == expected2)
        local back1 = (memory.read(SITE, #expected) == expected)
        local state
        if back1 and back2 then
            state = "Both sites restored. "
        elseif back1 or back2 then
            state = "One site restored, the other restore failed. "
        else
            state = "Site restore failed. Site restore failed. "
        end
        log("RESULT: a change did not go in. " .. state
            .. "Quit the game, remove the module, send this log.")
        return
    end

    log(string.format(
        "RESULT: installed. Ranking news: on the first of the month, a gap of "
        .. "%d or more places from the event-31 reference arms the game's own "
        .. "0x44 trigger (pending items are not re-armed). Decisive-fixture "
        .. "news (0x19) on the Competition board any day; the After-match "
        .. "screen shows yesterday's world match when no match of your own "
        .. "was played.", THRESHOLD))
end

return m
