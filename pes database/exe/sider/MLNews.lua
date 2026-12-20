-- MLNews.lua: the news cave - the ranking trigger plus six more stories,
-- all armed through the game's own posters (Sider Lua module).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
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

-- Master switch: true arms the enabled story families below; false leaves
-- the game completely untouched (per-story gates live in news_cave.py).
local ENABLE = true

-- How far the club's place must move from the event-31 reference before a
-- movement card (0x44) fires and updates the reference. Smaller gaps emit
-- the daily standing card instead. 3 = three-place move; 0 = any move.
local THRESHOLD = 3

-- Max yesterday matchday digest cards (0x16/0x17/0x18) posted each morning.
-- Stage-priority walk always posts Finals (0x35) before Semi-finals (0x34)
-- before Quarter-finals (0x33). Range: 0..20 (0 disables the digest).
-- Quick preset selector:
--   "nextgen"  -> rich daily football newspaper (default)
--   "ultra"    -> maximum headlines & transfer frenzy across all boards
--   "balanced" -> lighter v3-style daily volume
--   "custom"   -> use the exact numbers listed below
local PRESET = "nextgen"

-- Matchday digest (Competition board 0x16/0x17/0x18)
local DIGEST_MAX = 24       -- max digest cards per morning (0..60)
local DIGEST_DAYS = 3       -- rolling lookback window in days (1..7)

-- Safety headroom & player quality filter
local RESERVE_SLOTS = 24    -- always keep >= N free slots in the 200-slot table (0..100)
local STAR_MIN_OVR = 0      -- optional min OVR for 0x30/0x31/0x37 (0 = off, e.g. 80 for stars only)

-- Transfer-window intensity multipliers
local BOOST_WINDOW = 2      -- cap multiplier in Jan, Jul, Aug (1..5)
local BOOST_DEADLINE = 3    -- cap multiplier on 31 Jan / 31 Aug (1..6)

-- Daily caps for Transfer & Growth story families
local MAX_SIGNINGS = 15     -- Transfer board: AI completed signings (0x2c, 0..40)
local MAX_BIDS = 8          -- Transfer board: active bids & interest (0x2b, 0..30)
local MAX_BUZZ = 6          -- Transfer board: target buzz, 4 rotating headlines (0x2e, 0..30)
local MAX_WATCH = 6         -- Transfer board: contract / departure watch (0x2f, 0..30)
local MAX_SURGE = 2         -- Growth board: daily player surge spotlight (0x30, 0..10)
local MAX_BREAK = 2         -- Growth + Staff Report: daily breakout watch (0x31, 0..10)
local MAX_STARS = 15        -- Growth board: world rising star candidates (0x37, 0..40; reader picks top OVR)

-- Per-story toggles (all 15 true by default):
local WORLD_HEADLINE = true   -- After-match: pick biggest match (derby > rivalry > final > SF > QF > R16 > league)
local DECISIVE_FIX = true     -- Competition board: decisive fixture watch (0x19)
local LEADER_CARD = true      -- General board: league leader / title race (0x45)
local SIGNINGS = true         -- Transfer board: AI completed signings (0x2c)
local STAFF_DAILY = true      -- ML Staff Report: daily card (0x27)
local DEADLINE_DAY = true     -- Competition board: deadline day card (0x36, 31 Jan / 31 Aug)
local RUMOR_QUEUE = true      -- Clear stuck rumor-queue bit 0 + run fcn_036250cf
local RANKING_CARD = true     -- General board: ranking movement & standing cards (0x44)
local TRANSFER_BIDS = true    -- Transfer board: active transfer bids / club interest (0x2b)
local MARKET_BUZZ = true      -- Transfer board: transfer target buzz (0x2e)
local DEPARTURE_WATCH = true  -- Transfer board: contract / departure watch (0x2f)
local PLAYER_SURGE = true     -- Growth board: daily player surge spotlight (0x30)
local BREAKOUT_WATCH = true   -- Growth + Staff Report: daily breakout watch (0x31)
local RISING_STAR = true      -- Growth board: world rising star feature (0x37)
local TRANSFER_BOOST = true   -- Auto-boost transfer coverage in Jan/Jul/Aug & Deadline Day

-- ======================= end of settings =========================

-- Relocated out of live .code BSS (0x02600000 collided with 0x02600170!) into
-- 5 verified zero-BSS slots (zero overlap with all 14 other modules on 1.04/1.05):
local CAVE = 0x03fc7e30            -- 64 B config (.trace RWX hole A)
local DATA_SIZE = 0x40              -- 16 u32 config fields (MLNews v4)
local CODE_OFF = 0x40
local S1_ADDR = 0x0298c2ec         -- block 1a: 3343 B (.text tail past vsz)
local S1_LEN = 3343
local S1_TAIL_ADDR = 0x03fc7e70    -- block 1b: 115 B (.trace RWX hole A)
local S1_TAIL_LEN = 115
local AM_ADDR = 0x06cbef24         -- block 2a: 217 B (.data RWX tail past vsz)
local S2_LEN = 217
local S2_TAIL_ADDR = 0x029ffdbc    -- block 2b: 542 B (.idata tail past vsz)
local S2_TAIL_LEN = 542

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
local AM_OFF = S1_LEN + S1_TAIL_LEN

-- The cave code, generated by news_cave.py (test_news.py checks that it
-- matches news_cave.assemble() byte for byte).
local CODE_HEX =
    "60833d307efc03000f84870b0000a1e003650285c00f847a0b00008b703085f60f846f0b000083ec6089e5c7455c000000008d450050e82a21f20083c404f705" ..
    "3c7efc03800000000f8421010000e826c5e70085c00f841401000089c1e8a3d0e70083f80c0f8504010000c745101f0000000fb786b0cbc2008945148d7d148d" ..
    "5d105753e85795ec0083c40884c00f85db000000c74518000000008d7d1c8d5d185368c61710025789f1e8501fe9008d7d1c578d8ecc84cc00e889bf7a0085c0" ..
    "0f8ea90000003d8a0200000f879e00000089451c8b8e50c1e40085c97508898650c1e40089c129c87902f7d83b05347efc037d09c7455c01000000eb72c74510" ..
    "440000008d7d108d8630a5e400b9c8000000833844750b8b501c3b15b8b16202744d83c0244975ea8b451c898650c1e400c7451400000000c74518000000008d" ..
    "45188d5d148d4d105068c4ee4f0268d4ee4f0268c417100268b8b1620253516894ee4f028d8ef0dedd00e864747c00f7053c7efc03020000000f84d001000031" ..
    "db3b9ee8ec5f000f8dc201000081fb2c0100007c088dbe40e85f00eb0e69c3240200008dbe802e550001c70fb7076683f8380f84910100006683f8390f848701" ..
    "00006683f83a0f847d0100006683f8670f84730100000fb74f4e6683f9ff741b5189f1e8e565e90085c00f84590100006683785c050f854e0100000fb70750e8" ..
    "09b8f10083c40484c00f843a01000083bf08020000010f852d0100000fb7178d8630a5e40031c981f9c80000007d15833819750a663950200f840b01000083c0" ..
    "2441ebe3c74534000000008b45343d282300000f8df000000069c84c0200008d964c156f0001ca0fb7420625ff0f000083f835757d0fb742048945308d453050" ..
    "e8bba0ec0083c4048945540fb70f894d388d453850e8a6a0ec0083c4043b455475508b453469c84c0200008d964c156f0001ca8b420889c125ffff0000c1e010" ..
    "c1e91066c1c90881e1ffff000009c88b4d0089ca81e1ffff0000c1e110c1ea1066c1ca0881e2ffff000009d139c87602eb0983453401e950ffffff0fb7078945" ..
    "480fb78eb0cbc200894d40c7454400000000c7453c190000008d45445068a8ba4f0268b8ba4f028d4548508d4500508d4540508d453c506878ba4f028d8ef0de" ..
    "dd00e88c727c00eb0043e932fefffff7053c7efc03040000007469c74510450000008d7d108d8630a5e400b9c8000000833845750b8b501c3b15b8b162027444" ..
    "83c0244975eac7451400000000c74518000000008d45188d5d148d4d105068c4ee4f0268d4ee4f0268c417100268b8b1620253516894ee4f028d8ef0dedd00e8" ..
    "0f727c00e8e3b7630189454cf7053c7efc03080000000f8409010000a1507efc030faf454c894550c745540000000031db8b45543b45500f8de80000008d8638" ..
    "64d00069cbdc01000001c8833d30ea4f0200750c837804000f84bd000000eb1b0fb710663b152cea4f02750f8b50043b1530ea4f020f84a00000008b481c83f9" ..
    "01740e83f918740983f9190f858a00000089c78d8630a5e400b9c800000083382c750f8b1739500475088b5704395008746983c0244975e6e807b7630172668b" ..
    "178955208b5704895524c745282c000000c7452c00000000c74530000000008d4530508d470c50686cea4f0268640a10028d453450e8ab1cf20083c4048d4534" ..
    "508d452c508d4528508d4520508d8ef0dedd00e8fb707c00ff45544383fb460f820cffffff0fb786b0cbc200894524c7452800000000f7053c7efc0300010000" ..
    "7443a1407efc030faf454c894538c745202b0000008b452431d2b946000000f7f1895534c7453c00000000c745406cea4f02c74544640a1002c7454803000000" ..
    "e857060000f7053c7efc03000200007446a1447efc030faf454c894538c745202e0000008b45246bc00531d2b946000000f7f1895534c7453c00000000c74540" ..
    "6cea4f02c74544640a1002c7454802000000e805060000f7053c7efc03000400007449a1487efc030faf454c894538c745202f0000008b45246bc01183c00331" ..
    "d2b946000000f7f1895534c7453c00000000c745406cea4f02c74544640a1002c7454802000000e8b0050000f7053c7efc03000800007442a1547efc03894538" ..
    "c74520300000008b45246bc00331d2b946000000f7f1895534c7453c44e54f02c7454054e54f02c74544e4db0f02c745480c000000e862050000f7053c7efc03" ..
    "001000007445a1587efc03894538c74520310000008b45246bc00783c01331d2b946000000f7f1895534c7453c44e54f02c7454054e54f02c74544e4db0f02c7" ..
    "45480c000000e811050000f7053c7efc03002000007445a14c7efc03894538c74520370000008b45246bc01383c00731d2b946000000f7f1895534c7453c44e5" ..
    "4f02c7454054e54f02c74544e4db0f02c7454808000000e8c0040000f7053c7efc03100000000f8480000000e888bee70085c0747789c1e809cae70083f80c75" ..
    "6b83be04cfdd00007562c74520270000008d7d208d8630a5e400b9c800000083382775088b501c3b5500744083c0244975edc7452400000000c7452800000000" ..
    "8d4528506860e74f026870e74f026854eb0f028d4500508d452450576830e74f028d8ef0dedd00e8676e7c00f7053c7efc03200000000f84b5000000e8f8bde7" ..
    "0085c00f84a800000089c1e875c9e70083f80c740983f80d0f859300000083be04cfdd00000f85860000008b450089c1c1e91081e1ff00000083f901740583f9" ..
    "08756ec1e81883f81f7566c74520360000008d7d208d8630a5e400b9c8000000833836750b8b501c3b1540406202744183c0244975eac7452400000000c74528" ..
    "000000008d4528506868bb4f026878bb4f0268e46f0e0268404062028d452450576838bb4f028d8ef0dedd00e8a26d7c00e843bde70085c00f84ad02000089c1" ..
    "e8c0c8e70083f80c740983f80d0f859802000083be04cfdd00000f858b020000833d387efc03000f847e020000833d5c7efc03000f84710200000fb786b0cbc2" ..
    "0085c00f8462020000483d6d0100000f8356020000c7455000000000c7455435000000c74558010000008b45583b055c7efc030f87250200000fb78eb0cbc200" ..
    "29c10f8c1602000081f96d0100000f830202000069c9140200008d9e2cd5bf0001cb0fb783940100003dc80000007605b8c8000000894538c7453c000000008b" ..
    "453c3b45380f8dcb0100000fbf1443ff453c6683faff0f84ba0100005289f1e82f5fe90085c074d789c70fb7470666a9004074cb0fb74f046683f9ff74c125ff" ..
    "0f00003b455475b783f833740c83f834741083f8357414eba6c7452016000000eb10c7452017000000eb07c745201800000066894d2c0fb7d131c981f92c0100" ..
    "000f8378ffffff3b8ee8ec5f000f8d6cffffff69c1240200008dbe802e550001c7663917740341ebd2837f5c030f854cffffff66837f4eff0f8541ffffff8b97" ..
    "1402000081e20000f80181fa000008000f8429ffffffc7453000000000c74534000000008d45345068e66f0e028d45305089f1e80716e90085c074048b00eb03" ..
    "8b4530508d452c50e8a10aed0083c40884c07542c7453000000000c74534010000008d45345068e66f0e028d45305089f1e8c915e90085c074048b00eb038b45" ..
    "30508d452c50e8630aed0083c40884c00f84a9feffff8d8630a5e400b9c80000008b55203910750e0fb7552c663950200f8489feffff83c0244975e5e803b163" ..
    "0172680fb796b0cbc200895524c74528000000008d4528506868bb4f026878bb4f028d452c508d4500508d4524508d4520506838bb4f028d8ef0dedd00e8116b" ..
    "7c00ff45508b45503b05387efc030f8c2bfeffffeb15ff4558e9ccfdffffff4d54837d54330f8db8fdffff837d5c017569c74510440000008d7d108d8630a5e4" ..
    "00b9c8000000833844750b8b501c3b15b8b16202744483c0244975eac7451400000000c74518000000008d45188d5d148d4d105068c4ee4f0268d4ee4f0268c4" ..
    "17100268b8b1620253516894ee4f028d8ef0dedd00e8796a7c0083c460833d307efc0300742ff7053c7efc0340000000742383bef4f9d50000751af786e804d6" ..
    "0001000000740783a6e804d600fe89f1e84e82c90061e85ef2e800c3837d38000f8e68010000f745480400000074248d8630a5e400b9c80000008b5520391075" ..
    "0c8b581c3b5d000f844101000083c0244975eac7452c00000000c7453000000000837d30460f83230100008b452c3b45380f8d170100008b5d348dbe3864d000" ..
    "69cbdc01000001cf4383fb46720231db895d34ff4530833d30ea4f02007508837f040074bceb170fb717663b152cea4f02750b8b57043b1530ea4f0274a3f745" ..
    "480100000074128b4f1c83f901749283f918748d83f9197488f7454802000000740b66837f0c000f8474fffffff745480800000074318b15647efc0385d27427" ..
    "ff7704ff3789f1e8bd58e90085c00f844dffffff0fb690c40000003b15647efc030f823affffff8d8630a5e400b9c80000008b5d20391875138b17395004750c" ..
    "8b57043950080f8415ffffff83c0244975e3e8adae630172358d4528508b453c85c075038d470c50ff7540ff75448d4500508d4524508d452050578d8ef0dedd" ..
    "00e8cd687c00ff452ce9d3feffffc38d8630a5e400b9c800000031d28138ff00000075014283c0244975f13b15607efc037702f9c3f8c3f7053c7efc03004000" ..
    "00741d8b450089c1c1e91081e1ff00000083f901741083f908740b83f9077418b801000000c3c1e81883f81f750aa16c7efc0385c074e9c3a1687efc0385c074" ..
    "dfc360833d307efc03000f849510d4fbf7053c7efc03010000000f848510d4fba1e003650285c00f847810d4fb8b703085f60f846d10d4fb83ec4089e56683be" ..
    "0006dd00ff0f855710d4fb8d450050e8dbf4befc83c4048b450089c381e3ffff000089c1c1e91081e1ff00000089c2c1ea184a0f85210ed4fb497506b90c0000" ..
    "004b89c8480fb690ceff9f0283f9020f85050ed4fb89d883e0030f85fa0dd4fb89d8894d08b96400000031d2f7f185d2750f89d8b99001000031d2f7f185d275" ..
    "0dba1d0000008b4d08e9cc0dd4fbba1c0000008b4d08e9bf0dd4fb89d8c1e11009c8c1e21809d0894504c74518000000008d7d1c8d5d185368c61710025789f1" ..
    "e805e5e1000fb77d1c85ff0f84d2010000c7452000000000c745240000000031db81fb282300000f8d7701000069c34c02000001f0054c156f000fb71081faff" ..
    "ff00000f84550100000fb7480666f7c100400f84460100000fb7480483f9380f843901000083f9390f843001000083f93a0f842701000083f9670f841e010000" ..
    "8b48083b4d040f85120100000fb7480c39f90f84060100000fb7481039f90f84fa00000089552cc74528010000000fb7480681e1ff0f000083f9357509814528" ..
    "b80b0000eb2d83f9347509814528d0070000eb1f83f9337509814528e8030000eb1183f930720c83f9327707814528900100008b8e7c33ed0085c90f848c0000" ..
    "0081f92c0100007605b92c010000894d388b480cc1e90e81e1ff3f0000746e894d308b4810c1e90e81e1ff3f0000745d894d34895d3c31c93b4d38734d8d94ce" ..
    "1c2aed008b0289c381e3ffff03008b520481e2ffff03003b5d3075053b5534740a3b5d3475213b5530751cc1e81b83e00f85c0750981452810270000eb0c8145" ..
    "2888130000eb0341ebae8b5d3c8b45283b452076098945208b452c89452443e97dfeffff837d200074398b5524a1e00365028b783485ff742a31db89d869c020" ..
    "05000005c03b05008b0407c1e8073cff740b0fb6c86689944e0006dd004383fb0272d883c44061e818c1e100c31f1c1f1e1f1e1f1f1e1f1e1f"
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

local PRESETS = {
    nextgen = {
        DIGEST_MAX = 24, DIGEST_DAYS = 3, RESERVE_SLOTS = 24,
        MAX_SIGNINGS = 15, MAX_BIDS = 8, MAX_BUZZ = 6, MAX_WATCH = 6,
        MAX_SURGE = 2, MAX_BREAK = 2, MAX_STARS = 15,
        BOOST_WINDOW = 2, BOOST_DEADLINE = 3,
    },
    ultra = {
        DIGEST_MAX = 40, DIGEST_DAYS = 5, RESERVE_SLOTS = 16,
        MAX_SIGNINGS = 25, MAX_BIDS = 15, MAX_BUZZ = 12, MAX_WATCH = 12,
        MAX_SURGE = 4, MAX_BREAK = 4, MAX_STARS = 25,
        BOOST_WINDOW = 2, BOOST_DEADLINE = 3,
    },
    balanced = {
        DIGEST_MAX = 12, DIGEST_DAYS = 1, RESERVE_SLOTS = 30,
        MAX_SIGNINGS = 10, MAX_BIDS = 3, MAX_BUZZ = 2, MAX_WATCH = 2,
        MAX_SURGE = 1, MAX_BREAK = 1, MAX_STARS = 3,
        BOOST_WINDOW = 1, BOOST_DEADLINE = 2,
    },
}

local function resolved_caps()
    local p = PRESETS[PRESET]
    if p then
        return {
            DIGEST_MAX = p.DIGEST_MAX,
            DIGEST_DAYS = p.DIGEST_DAYS,
            RESERVE_SLOTS = p.RESERVE_SLOTS,
            STAR_MIN_OVR = STAR_MIN_OVR,
            MAX_SIGNINGS = p.MAX_SIGNINGS,
            MAX_BIDS = p.MAX_BIDS,
            MAX_BUZZ = p.MAX_BUZZ,
            MAX_WATCH = p.MAX_WATCH,
            MAX_SURGE = p.MAX_SURGE,
            MAX_BREAK = p.MAX_BREAK,
            MAX_STARS = p.MAX_STARS,
            BOOST_WINDOW = p.BOOST_WINDOW,
            BOOST_DEADLINE = p.BOOST_DEADLINE,
        }
    end
    return {
        DIGEST_MAX = DIGEST_MAX,
        DIGEST_DAYS = DIGEST_DAYS,
        RESERVE_SLOTS = RESERVE_SLOTS,
        STAR_MIN_OVR = STAR_MIN_OVR,
        MAX_SIGNINGS = MAX_SIGNINGS,
        MAX_BIDS = MAX_BIDS,
        MAX_BUZZ = MAX_BUZZ,
        MAX_WATCH = MAX_WATCH,
        MAX_SURGE = MAX_SURGE,
        MAX_BREAK = MAX_BREAK,
        MAX_STARS = MAX_STARS,
        BOOST_WINDOW = BOOST_WINDOW,
        BOOST_DEADLINE = BOOST_DEADLINE,
    }
end

local function settings_fault()
    if PRESET ~= "custom" and not PRESETS[PRESET] then
        return "PRESET must be nextgen, ultra, balanced, or custom"
    end
    local bools = {
        { "WRITE", WRITE },
        { "ENABLE", ENABLE },
        { "WORLD_HEADLINE", WORLD_HEADLINE },
        { "DECISIVE_FIX", DECISIVE_FIX },
        { "LEADER_CARD", LEADER_CARD },
        { "SIGNINGS", SIGNINGS },
        { "STAFF_DAILY", STAFF_DAILY },
        { "DEADLINE_DAY", DEADLINE_DAY },
        { "RUMOR_QUEUE", RUMOR_QUEUE },
        { "RANKING_CARD", RANKING_CARD },
        { "TRANSFER_BIDS", TRANSFER_BIDS },
        { "MARKET_BUZZ", MARKET_BUZZ },
        { "DEPARTURE_WATCH", DEPARTURE_WATCH },
        { "PLAYER_SURGE", PLAYER_SURGE },
        { "BREAKOUT_WATCH", BREAKOUT_WATCH },
        { "RISING_STAR", RISING_STAR },
        { "TRANSFER_BOOST", TRANSFER_BOOST },
    }
    for _, item in ipairs(bools) do
        if type(item[2]) ~= "boolean" then
            return item[1] .. " must be true or false"
        end
    end
    local ranges = {
        { "THRESHOLD", THRESHOLD, 0, 1000 },
        { "DIGEST_MAX", DIGEST_MAX, 0, 60 },
        { "DIGEST_DAYS", DIGEST_DAYS, 1, 7 },
        { "RESERVE_SLOTS", RESERVE_SLOTS, 0, 100 },
        { "STAR_MIN_OVR", STAR_MIN_OVR, 0, 99 },
        { "MAX_SIGNINGS", MAX_SIGNINGS, 0, 40 },
        { "MAX_BIDS", MAX_BIDS, 0, 30 },
        { "MAX_BUZZ", MAX_BUZZ, 0, 30 },
        { "MAX_WATCH", MAX_WATCH, 0, 30 },
        { "MAX_SURGE", MAX_SURGE, 0, 10 },
        { "MAX_BREAK", MAX_BREAK, 0, 10 },
        { "MAX_STARS", MAX_STARS, 0, 40 },
        { "BOOST_WINDOW", BOOST_WINDOW, 1, 5 },
        { "BOOST_DEADLINE", BOOST_DEADLINE, 1, 6 },
    }
    for _, r in ipairs(ranges) do
        local fault = number(r[1], r[2], r[3], r[4])
        if fault then
            return fault
        end
    end
    return nil
end

local function feature_flags()
    local flags = 0
    if WORLD_HEADLINE  then flags = flags + 0x0001 end
    if DECISIVE_FIX    then flags = flags + 0x0002 end
    if LEADER_CARD     then flags = flags + 0x0004 end
    if SIGNINGS        then flags = flags + 0x0008 end
    if STAFF_DAILY     then flags = flags + 0x0010 end
    if DEADLINE_DAY    then flags = flags + 0x0020 end
    if RUMOR_QUEUE     then flags = flags + 0x0040 end
    if RANKING_CARD    then flags = flags + 0x0080 end
    if TRANSFER_BIDS   then flags = flags + 0x0100 end
    if MARKET_BUZZ     then flags = flags + 0x0200 end
    if DEPARTURE_WATCH then flags = flags + 0x0400 end
    if PLAYER_SURGE    then flags = flags + 0x0800 end
    if BREAKOUT_WATCH  then flags = flags + 0x1000 end
    if RISING_STAR     then flags = flags + 0x2000 end
    if TRANSFER_BOOST  then flags = flags + 0x4000 end
    return flags
end

local function build_image()
    local c = resolved_caps()
    local block = u32_bytes(ENABLE and 1 or 0)
        .. u32_bytes(THRESHOLD)
        .. u32_bytes(c.DIGEST_MAX)
        .. u32_bytes(feature_flags())
        .. u32_bytes(c.MAX_BIDS)
        .. u32_bytes(c.MAX_BUZZ)
        .. u32_bytes(c.MAX_WATCH)
        .. u32_bytes(c.MAX_STARS)
        .. u32_bytes(c.MAX_SIGNINGS)
        .. u32_bytes(c.MAX_SURGE)
        .. u32_bytes(c.MAX_BREAK)
        .. u32_bytes(c.DIGEST_DAYS)
        .. u32_bytes(c.RESERVE_SLOTS)
        .. u32_bytes(c.STAR_MIN_OVR)
        .. u32_bytes(c.BOOST_WINDOW)
        .. u32_bytes(c.BOOST_DEADLINE)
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
            if SITE + PATCH_LEN + rel == S1_ADDR then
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
            if SITE2 + PATCH_LEN + rel == AM_ADDR then
                log("RESULT: nothing written. The news hook is already installed "
                    .. "(MLNews.lua listed twice in sider.ini).")
                return
            end
        end
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    -- 2. All 5 cave segments must be empty.
    local cfg_bin = string.sub(image, 1, CODE_OFF)
    local p = CODE_OFF + 1
    local b1a = string.sub(image, p, p + S1_LEN - 1); p = p + S1_LEN
    local b1b = string.sub(image, p, p + S1_TAIL_LEN - 1); p = p + S1_TAIL_LEN
    local b2a = string.sub(image, p, p + S2_LEN - 1); p = p + S2_LEN
    local b2b = string.sub(image, p, p + S2_TAIL_LEN - 1)
    local segs = {
        { CAVE,         cfg_bin, "news config" },
        { S1_ADDR,      b1a,     "news block 1a" },
        { S1_TAIL_ADDR, b1b,     "news block 1b" },
        { AM_ADDR,      b2a,     "news block 2a" },
        { S2_TAIL_ADDR, b2b,     "news block 2b" },
    }
    local all_empty = true
    for _, seg in ipairs(segs) do
        local room = memory.read(seg[1], #seg[2])
        local empty = (room ~= nil and room == string.rep("\0", #seg[2]))
        log(string.format("check: %-18s at %08x  %s", seg[3], seg[1],
            empty and "empty" or "NOT EMPTY"))
        if not empty then all_empty = false end
    end
    if not all_empty then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write all cave segments first: nothing jumps to them until sites are patched.
    for i, seg in ipairs(segs) do
        memory.write(seg[1], seg[2])
        if memory.read(seg[1], #seg[2]) ~= seg[2] then
            for j = i, 1, -1 do
                memory.write(segs[j][1], string.rep("\0", #segs[j][2]))
            end
            log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
            return
        end
    end

    -- 4. Patch the site; on failure write the original call back and clear cave.
    local rel = S1_ADDR - (SITE + PATCH_LEN)
    local patch = "\232" .. u32_bytes(rel % 4294967296)
    memory.write(SITE, patch)
    local stuck = (memory.read(SITE, #patch) == patch)
    log(string.format("written: %-16s at %08x  %s", SITE_NAME, SITE, stuck and "ok" or "FAILED"))
    if not stuck then
        memory.write(SITE, expected)
        for j = #segs, 1, -1 do
            memory.write(segs[j][1], string.rep("\0", #segs[j][2]))
        end
        local restored = (memory.read(SITE, #expected) == expected)
        log("RESULT: a change did not go in. "
            .. (restored and "Site restored. " or "Site restore failed. ")
            .. "Quit the game, remove the module, send this log.")
        return
    end

    -- 5. Patch the After-match entry; on failure undo both sites and clear cave.
    local rel2 = AM_ADDR - (SITE2 + PATCH_LEN)
    local patch2 = "\232" .. u32_bytes(rel2 % 4294967296)
    memory.write(SITE2, patch2)
    local stuck2 = (memory.read(SITE2, #patch2) == patch2)
    log(string.format("written: %-16s at %08x  %s", SITE2_NAME, SITE2, stuck2 and "ok" or "FAILED"))
    if not stuck2 then
        memory.write(SITE2, expected2)
        memory.write(SITE, expected)
        for j = #segs, 1, -1 do
            memory.write(segs[j][1], string.rep("\0", #segs[j][2]))
        end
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

    local c = resolved_caps()
    log(string.format(
        "RESULT: installed. MLNews v4 [%s] active (gap %d, digest %d/%dd, reserve %d, "
        .. "flags 0x%04x, caps sig=%d bid=%d buzz=%d watch=%d surge=%d break=%d star=%d, "
        .. "boost %dx/%dx, minOVR %d).",
        PRESET, THRESHOLD, c.DIGEST_MAX, c.DIGEST_DAYS, c.RESERVE_SLOTS,
        feature_flags(), c.MAX_SIGNINGS, c.MAX_BIDS, c.MAX_BUZZ, c.MAX_WATCH,
        c.MAX_SURGE, c.MAX_BREAK, c.MAX_STARS,
        c.BOOST_WINDOW, c.BOOST_DEADLINE, c.STAR_MIN_OVR))
end

return m
