"""One cave, one trigger: the ranking news the game already knows how to show.

The daily news is not free text. Every item is a *record* in one table inside
the mode object: two hundred slots of 36 bytes at `mode + 0xe4a530`, kind
u32 at +0, `0xff` marking a free slot (so the table must be filled with
`0xff`, not zeroed, or nothing can ever be posted). Records are written by
one poster, `fcn_031538bf` -- stdcall, eight stack arguments, `ecx` =
`mode + 0xdddef0` -- and read by per-kind builders, each of which lives in
exactly one screen process. The builder for a kind formats a text id with
the record's arguments and posts it to that screen's feed; the kind is the
routing. That is the whole news system: one table, one poster, one builder
per screen.

The ranking item's kind is `0x44`. Its vanilla armer is `fcn_03676016`,
the day-begin step that asks events 31 and 45: on event 31's day (the
calendar day counter at `mode + 0xc2cbb0`, checked by `fcn_038558cc`) it
posts `0x44` with eight fixed arguments, stores the club's place at
`mode + 0xe4c150` (the "from" number the text compares against), then
rebuilds the ranking. The record is consumed in two places, and only two:

  * `fcn_03685f6c`, called only by `fcn_0368e696` -- the builder chain of
    **InfoNewsGeneral** (the daily news screen). It compares the club's
    current place with `mode + 0xe4c150` and formats texts
    `0x11401c4..0x11401cb` (improved / worse / first / unchanged) with the
    two places as arguments.
  * `fcn_036d0796`, called by `fcn_03682f42` (InfoStaffReportML) and
    `fcn_036d9140` (InfoStaffReportBL) -- the staff-report screens also
    consult `0x44`.

So arming `0x44` with the vanilla arguments lands the item on the screens
vanilla puts it on -- the general news feed and the staff report -- because
it *is* vanilla's trigger, posted by vanilla's own poster, read by
vanilla's own builders. Nothing new is routed anywhere.

This cave makes that trigger fire more often, and only when it is news.
The site is `fcn_03676016 + 0xb`: the function's own first call
(`call fcn_0381c0e5`, five bytes at `0x03676021`), on the unconditional
path of every day-begin step in every mode. The patch keeps the call and
moves its target to the cave; the cave does its work, calls the very same
`fcn_0381c0e5`, and returns into `fcn_03676016`, so vanilla's day-begin
runs exactly as before, with the mode object in `eax` like it left it.

On every run the cave checks, in order: ENABLE; a mode object exists; the
mode kind is Master League (`fcn_03808865` + `fcn_038093f1 == 0xc`); event
31 does not fire today (`fcn_038558cc` with the same locals vanilla uses --
on its day vanilla arms `0x44` itself, and two records would be two items);
and no `0x44` record is pending (`fcn_0313844f` over the table). The club's
place now comes from `fcn_0381e2eb` key `0x21017c6` -> `fcn_03138333` over
the ranking rows at `mode + 0xcc84cc`. Two posts share those gates (batch
J): when the gap against the reference at `mode + 0xe4c150` reaches
THRESHOLD the **movement card** posts at the top of the run and stores the
place back into the reference -- the write vanilla's own event-31 armer
performs, so the next render starts from the new number; when the gap is
below THRESHOLD (including a reference of 0, which the run initializes
with the place first) the **standing card** posts at the end of the run as
the day's backfill, and the reader renders whatever the live gap is --
"unchanged", one place up, one place down -- from state. Either way the
record is the byte-identical push sequence `fcn_03676016` uses
(`0x24fee94`, kind `0x44`, zero, `0x262b1b8`, `0x21017c4`, `0x24feed4`,
`0x24feec4`, zero), so the record the builders read is the record vanilla
writes on event 31's day.

Everything is recomputed from the mode object each run: no counter, no
state of ours, the same save arms the same news. The pending-record check
is the game's own table -- if the game still holds the record, the cave
stays quiet; once it is gone the next run arms again. THRESHOLD = 0 makes
every gap a movement (a gap can never be below zero); 0 < THRESHOLD = 3
splits the big moves (card + reference store) from the quiet days
(standing card), so the General board gets a ranking line every day.

The second story, kind 0x19 (batch A). The Competition board's builders
(`fcn_036a91cc`, `fcn_036a8bf7`) read one more kind: `0x19`, the item
"a competition's decisive fixture is still ahead". Its vanilla armer is
`fcn_0360a350`, the day-begin master; the cave mirrors that armer's own
post -- the byte-identical eight pushes at `0x0360ac35` (id pair
`0x24fba78`, kind, the day counter at `mode+0xc2cbb0`, today, the
competition id as subject, the globals `0x24fbab8` / `0x24fbaa8`, a zero)
-- under the same record-quality gates (never competitions `0x38/0x39/
0x3a/0x67`, the host club's record grade 5 when a host is named,
`fcn_038a7cf9`, the competition's flag at `+0x208` = 1) but without
vanilla's rare trigger `fcn_03877938(...) == 2`, so it can arm any day;
and the same dedup vanilla performs itself: no second `0x19` record for a
competition that already has one (kind + subject at `+0x20`, the table
scanned directly). The condition is vanilla's own fixture scan: a fixture
of this competition whose `round & 0xfff` is `0x35` and whose packed date
(year u16, month u8, day u8 -- compared chronologically) lies after
today. One record per competition for as long as the game holds it; the
day tag at `+0x18` is today, so the item shows the day it arms and goes
quiet after, exactly like vanilla's. The block runs in Master League and
Business League alike (vanilla's armer has no mode gate either) and is
independent of the ranking block's first-of-month gate.

The After-match block (batch B). The After-match screen holds no
records: its entry `fcn_036c221d` formats "the match in focus", a
fixture id the game keeps at `mode+0xdd0600` -- day-begin clears it,
day-end writes the user's match. The cave's second block is hooked into
that entry's own first call (site2, `0x036c2225`), so it runs only when
that screen builds its news: if the channel is still empty, it scans the
fixture pool for yesterday's finished result (round bit 14 set) that is
not one of the user's own games and not competitions `0x38/0x39/0x3a/
0x67`, writes that fixture's own number into the channel, and replays
the entry's call. The channel is a small slot list, not one cell: the
vanilla writer (`fcn_036101d9`) loops the two screen contexts and
writes the id to slot `*(u32*)(*(mode_obj+0x34) + 0x53bc0 + ctx*0x520)
>> 7` (low byte, `0xff` = that context has no slot), and the cave
mirrors that loop exactly -- every reader in the exe reads slot 0, so
the default config (both fields zero) collapses to slot 0 and the
upgrade only changes setups whose config maps a context elsewhere. The
entry then continues exactly as vanilla and its
own builders -- `fcn_036bad39` and the rest -- format the story with
the game's own texts (proven: the builder emits `0x11400e7`/`0xe8`/
`0xe9` into the feed). The write lives as long as vanilla's own match
id lives: the next day-begin clears it, or day-end replaces it with the
user's match. Yesterday is today minus one day with month and year
rolling over, computed in the block itself; `should_am_fill` is the
Python mirror of every gate.

The rumor queue (batch D). The rumor poster `fcn_03624b9b` appends to
the entry queue at `mode+0xd5f9f4` (count, entries from `+4`, stride
`0x1c`, cap 100) only when bit 0 of `mode+0xd604e8` is clear -- and
nothing in the game ever clears that bit: after the first rumor entry of
a save the poster still posts its record, but the queue never receives
another rumor entry, so the detail lines the queue feeds (staff report,
growth award) dry up. The cave's queue check sits in the day-begin path
itself: when ENABLE is on, the queue count is 0 (nothing pending) and
bit 0 is still set, it clears bit 0 -- never bit 1, which belongs to the
training step -- and then (batch J) the cave calls the game's own rumor
step `fcn_036250cf` while the queue is empty, so Growth's kind-0x32 card
and a fresh queue entry land that morning instead of whenever the
after-match day-end step next runs it. No counter, no state of ours: the
decision reads the live queue count and the live flag;
`should_retune_rumor_queue` and `should_run_rumor_step` are the Python
mirrors.

The leader card (kind 0x45, batch E). `fcn_03676016` makes two posts on
event 31's day: the ranking record this cave already mirrors, and a
second one with kind 0x45 at the same eight arguments. Its builders,
`fcn_036866a1` and `fcn_03686a42` (InfoNewsGeneral), do not read the
record's arguments at all -- they name the live leader from mode state
(the standing rows and the user's own club) on every render -- so the
record is only the trigger: the cave posts it once, after the
competition walk, on the first day-begin with ENABLE on and only while
no 0x45 record is pending (`should_arm_leader` is the Python mirror),
and one arm stays true forever. The readers prove it:
test_reader_general runs both builders against the cave's record and
gets texts 0x11601bd / 0x11601be into the feed. The block zeroes EAX
before fcn_0313844f because that helper only defines AL.

The signing card (kind 0x2c, batch F). The Transfer board's item is the
"club X signed player Y" news: vanilla's armer is fcn_03652df0, called
from the user's own deal step with the pair, the buyer and the packed
date (fcn_03658eda, once thought the armer, posts kind 0x21). The cave
mirrors that recipe over the70 deal records negotiation_step walks
(mode data + 0xd06438, stride 0x1dc): for every deal whose step is
1, 0x18 or 0x19 and whose pair is not the configured user pair
(0x24fea30 / 0x24fea2c), it pushes fcn_03652df0's own eight arguments
-- pair, kind, buyer, the two record constants and the packed date from
fcn_038ae451 -- through fcn_031538bf. Dedup is inline: a pending
kind+pair record is skipped, so one arm stays one card. The reader
proves it: test_reader_deal runs the Transfer board's own builder
fcn_036a06b0 against the cave's record and gets texts 0x114023c +
0x114023d (or + 0x114023e/0x114023f, the other mode_random bucket)
into the feed. One delta: the vanilla marker gate (club +0x328 bits
9-15 through fcn_0381e2eb) is not mirrored -- it needs the event
context the day-begin step does not carry -- so the reader's own gates
(state nibble 6, the <=10 count, the user-club skip) decide display.

The deadline-day card (kind 0x36, batch G). The Competition board's
"deadline day" item: vanilla arms it from day_end (fcn_0360bf0c) only
on the window's own last day -- 31 Jan / 31 Aug, the packed date's
month byte in {1, 8} and day byte 0x1f -- in Master League or Business
League, with the day's news skip flag (mode + 0xddcf04) clear and no
kind-0x36 record pending. The cave mirrors day_end's own post at
0x0360c4e2: fcn_031538bf with the window's eight arguments, all
constants (pair 0x24fbb38, subject 0x2624040, the two record globals
0x24fbb78 / 0x24fbb68, the two zero locals). The reader proves it:
test_reader_window runs the Competition board's own builder
fcn_036acbc2 against the cave's record and gets texts 0x11402c7
(team, goals, team), 0x114035d (the names) and 0x114035e (the
mode_random tail) into the feed. One note for the reader: its card
branch keys on the focus match's round (+6 & 0xfff == 0x36), not on
the news kind -- the record is the board's trigger, the round is the
card's subject.

Sider Lua constraints: one file, one `init`, only `log`, `memory`, string /
table / math functions; no pcall, no ffi, no bit, no require. The module
writes ENABLE/THRESHOLD settings into the image each run and installs one
`call rel32` at the site.

Self-check: `python3 news_cave.py` prints the layout, assembles the cave
and checks it fits; `build` re-derives CODE_HEX and compares.
"""

from keystone import KS_ARCH_X86, KS_MODE_32, Ks
try:                                    # keystone 0.9.2
    from keystone import KS_ASSEMBLER_SYNTAX_INTEL as _SYNTAX_INTEL
except ImportError:                      # keystone 0.9.1
    from keystone import KS_OPT_SYNTAX_INTEL as _SYNTAX_INTEL

# ---------------------------------------------------------------- config ---
# v4 keeps the cave at 0x02600000 in the verified zero run of .code
# (moved past 0x02597400..0x02599fff where some exe builds store runtime data/code),
# leaving ~3.7 MB of room up to 0x0298BE00.
# v4 relocated out of live .code BSS (0x02600000 collided with 0x02600170!)
# into 5 verified zero-BSS, non-overlapping slots (zero overlap with all 14
# other modules on both PES 2017 1.04 and 1.05):
CAVE = 0x03FC7E30             # 64 B config header (.trace RWX hole A)
CAVE_END = 0x03FC8000         # end of .trace hole A (exclusive)
S1_ADDR = 0x0298C2EC          # SITE1 main (3343 B, .text tail past vsz)
S1_END = 0x0298D000
S1_TAIL_ADDR = 0x03FC7E70     # check_reserve__ + calc_boost__ (115 B, .trace RWX hole A)
S1_TAIL_END = 0x03FC8000
AM_ADDR = 0x06CBEF24          # SITE2 main (217 B, .data RWX tail past vsz)
AM_END = 0x06CBF000
S2_TAIL_ADDR = 0x029FFDBC     # am_pack__..end (542 B, .idata tail past vsz)
S2_TAIL_END = 0x02A00000
OFF_ENABLE = 0x00             # u32: 0 -> check and log, write nothing
OFF_THRESHOLD = 0x04          # u32: place gap (absolute) that arms the news
OFF_DIGEST_MAX = 0x08         # u32: max matchday digest cards (0..60)
OFF_FLAGS = 0x0C              # u32: per-feature enable bitfield (15 bits)
OFF_MAX_BIDS = 0x10           # u32: max 0x2b transfer bid cards/day (0..30)
OFF_MAX_BUZZ = 0x14           # u32: max 0x2e transfer buzz cards/day (0..30)
OFF_MAX_WATCH = 0x18          # u32: max 0x2f departure watch cards/day (0..30)
OFF_MAX_STARS = 0x1C          # u32: max 0x37 rising star candidates/day (0..40)
OFF_MAX_SIGNINGS = 0x20       # u32: max 0x2c AI signing cards/day (0..40)
OFF_MAX_SURGE = 0x24          # u32: max 0x30 player surge cards/day (0..10)
OFF_MAX_BREAK = 0x28          # u32: max 0x31 breakout watch cards/day (0..10)
OFF_DIGEST_DAYS = 0x2C        # u32: multi-day digest lookback days (1..7)
OFF_RESERVE_SLOTS = 0x30      # u32: keep >= N free slots in 200-slot table (0..100)
OFF_STAR_MIN_OVR = 0x34       # u32: optional min OVR filter for 0x30/0x31/0x37 (0..99)
OFF_BOOST_WINDOW = 0x38       # u32: transfer-window cap multiplier (Jan/Jul/Aug, 1..5)
OFF_BOOST_DEADLINE = 0x3C     # u32: deadline-day cap multiplier (31 Jan/Aug, 1..6)
CODE_OFF = 0x40               # code follows the 64-byte config header

DEFAULT_THRESHOLD = 3         # three places off the reference = news
DEFAULT_DIGEST_MAX = 24       # next-gen rolling matchday digest cap (0..60)
DEFAULT_MAX_BIDS = 8          # active transfer bids (0x2b, 0..30)
DEFAULT_MAX_BUZZ = 6          # transfer target buzz (0x2e, 0..30)
DEFAULT_MAX_WATCH = 6         # contract / departure watch (0x2f, 0..30)
DEFAULT_MAX_STARS = 15        # rising star candidates (0x37, 0..40; reader picks top OVR)
DEFAULT_MAX_SIGNINGS = 15     # completed AI signings (0x2c, 0..40)
DEFAULT_MAX_SURGE = 2         # player surge spotlight (0x30, 0..10)
DEFAULT_MAX_BREAK = 2         # breakout watch (0x31, 0..10; Growth + Staff)
DEFAULT_DIGEST_DAYS = 3       # multi-day digest lookback (1..7)
DEFAULT_RESERVE_SLOTS = 24    # always preserve 24 free slots for native events
DEFAULT_STAR_MIN_OVR = 0      # 0 = off (all valid non-user players eligible)
DEFAULT_BOOST_WINDOW = 2      # 2x transfer cards in Jan / Jul / Aug
DEFAULT_BOOST_DEADLINE = 3    # 3x transfer cards on 31 Jan / 31 Aug

# Per-feature bits inside OFF_FLAGS (all 15 enabled by default: 0x7FFF).
FLAG_WORLD_HEADLINE = 0x0001  # smart scored After-match world headline picker
FLAG_DECISIVE_FIX   = 0x0002  # Competition board 0x19 decisive fixture
FLAG_LEADER_CARD    = 0x0004  # General board 0x45 leader / title race
FLAG_SIGNINGS       = 0x0008  # Transfer board 0x2c AI signings
FLAG_STAFF_DAILY    = 0x0010  # ML Staff Report 0x27 daily card
FLAG_DEADLINE_DAY   = 0x0020  # Competition board 0x36 deadline day card
FLAG_RUMOR_QUEUE    = 0x0040  # rumor queue bit-0 unstick + fcn_036250cf step
FLAG_RANKING_CARD   = 0x0080  # General board 0x44 ranking / standing card
FLAG_TRANSFER_BIDS  = 0x0100  # Transfer board 0x2b active bids & interest
FLAG_MARKET_BUZZ    = 0x0200  # Transfer board 0x2e target buzz (4 headlines)
FLAG_DEPART_WATCH   = 0x0400  # Transfer board 0x2f contract / departure watch
FLAG_PLAYER_SURGE   = 0x0800  # Growth board 0x30 player surge spotlight
FLAG_BREAKOUT_WATCH = 0x1000  # Growth + Staff 0x31 breakout watch
FLAG_RISING_STAR    = 0x2000  # Growth board 0x37 world rising star (23 texts)
FLAG_TRANSFER_BOOST = 0x4000  # Transfer-window (2x) & deadline-day (3x) boost
DEFAULT_FLAGS       = 0x7FFF

# Read-only Player* lookup for optional STAR_MIN_OVR filtering:
# __thiscall(ecx=mode, pair_lo, pair_hi) -> Player* (ret 8), OVR = *(u8*)(p + 0xC4).
FCN_PLAYER_PTR = 0x03822835
OFF_PLAYER_OVR = 0xC4

# New v3 card kinds (verified native readers in 036.c.xz)
KIND_BID   = 0x2B             # InfoNewsTransfer fcn_03696e16
KIND_BUZZ  = 0x2E             # InfoNewsTransfer fcn_036a5bee
KIND_WATCH = 0x2F             # InfoNewsTransfer fcn_03697308
KIND_SURGE = 0x30             # InfoNewsGrowth   fcn_0368e749
KIND_BREAK = 0x31             # InfoNewsGrowth   fcn_0368eb03 + Staff 0367e7ad/eb58
KIND_STAR  = 0x37             # InfoNewsGrowth   fcn_03692729 (23 texts!)

# Growth global constants from vanilla fcn_0362299a (0x30/0x31)
GROWTH_ARG5 = 0x20FDBE4       # record +0x20 (masked 0x3fff)
GROWTH_ARG6 = 0x24FE554       # record +0x10/+0x14
GROWTH_ARG7 = 0x24FE544       # record +0xc (buyer slot)

# Real derby / rivalry table verified from fcn_0381e9c2 + fcn_0384fb19:
# mode_data + 0xed2a1c, stride 8, count at mode_data + 0xed337c.
# Entry dword0: bits 0..17 = club A, bits 27..30 = kind (0=classic derby).
# Entry dword1: bits 0..17 = club B.
# Club ids from match_record dwords (+0x0c/+0x10) are (dw >> 14) & 0x3fff,
# matching fcn_03822d77(dw >> 14) bit for bit.
OFF_DERBIES = 0xED2A1C
OFF_DERBY_COUNT = 0xED337C
DERBY_REC = 8
DERBY_MAX_SCAN = 300
SCORE_BASE = 1
SCORE_R16 = 400               # rounds 0x30..0x32
SCORE_QF = 1000               # round 0x33
SCORE_SF = 2000               # round 0x34
SCORE_FINAL = 3000            # round 0x35
SCORE_RIVALRY = 5000          # derby table entry, kind != 0
SCORE_DERBY = 10000           # derby table entry, kind == 0

SITE = 0x03676021             # fcn_03676016's own first call (fcn_0381c0e5)
SITE_BYTES = bytes.fromhex("e8bf601a00")
SITE2 = 0x036C2225            # fcn_036c221d's own first call (fcn_0381c0e5)
SITE2_BYTES = bytes.fromhex("e8bb9e1500")
PATCH_LEN = 5

FCN_REPLAY = 0x0381C0E5       # the call the site holds; the cave calls it too
FCN_RUMOR_STEP = 0x036250CF   # void: the game's own rumor step -- the wrapper
                              # that walks the candidates and calls the poster
                              # fcn_03624b9b; the queue block runs it while the
                              # queue is empty so Growth's rumor card and the
                              # queue entry land the same morning (batch J)

MODE_OBJ = 0x026503E0         # the mode object (same one MLRanking reads)
OFF_MODE_DATA = 0x30          # its +0x30 is the mode data
MODE_KIND_ML = 0x0C           # fcn_038093f1: 0xc = Master League
MODE_KIND_BL = 0x0D           # fcn_038093f1: 0xd = Business League

# batch B: the After-match entry (InfoNewsAfterMatch, fcn_036c221d) reads
# "the match in focus" from mode+0xdd0600; day-begin clears it, day-end
# writes the user's match. The cave fills it with yesterday's world match
# when nothing else claims it, and the game's own builders do the rest.
AM_CHANNEL = 0xDD0600         # u16 slot0 = the match id the builders read
# batch B v2: vanilla's writer (fcn_036101d9) fills the channel as a
# two-context slot list -- for ctx in {0,1} the slot is the low byte of
# *(u32*)(*(mode_obj+0x34) + SLOT_CFG + ctx*SLOT_STRIDE) >> 7, 0xff =
# that context has no slot; every reader in the exe reads slot0 only.
SLOT_CFG = 0x53BC0           # ctx0's config field, from *(mode_obj+0x34)
SLOT_STRIDE = 0x520           # one context's step (the object's stride)
FX_OWN = 0x00                 # fixture word: its own number (the id space)
FX_COMP = 0x04                # fixture word: competition id
FX_ROUND = 0x06               # fixture word: round, bit 14 = has been played
FX_DATE = 0x08                # fixture dword: packed date (year|month|day)
FX_HOME = 0x0C                # fixture word: first team
FX_AWAY = 0x10                # fixture word: second team
PLAYED_BIT = 0x4000           # round bit 14: the score is a real result

# batch D: the rumor queue the poster fcn_03624b9b feeds. Its append to
# the queue is gated on bit 0 of mode+0xd604e8, which nothing in the game
# ever clears -- after the first rumor entry of a save the poster posts
# its record but can never feed the queue again. The cave clears that bit
# only while the queue is empty (no detail line pending), so the game's
# own poster keeps feeding it; bit 1 (the training step's) is untouched.
OFF_QUEUE_COUNT = 0xD5F9F4   # i32: entries live from +4, stride 0x1c, cap 100
OFF_RUMOR_FLAG = 0xD604E8    # bit 0 = poster's once-flag, bit 1 = training's

# batch F: the70 deal records negotiation_step walks (mode data + 0xd06438,
# stride 0x1dc). The step at +0x1c is what fcn_03655628 writes just before
# its fcn_03652df0 call -- the values1, 0x18 and 0x19 are the ones that
# post kind 0x2c (the Transfer board's "club X signed player Y").
OFF_DEALS = 0xD06438        # the deal records' base in mode data
DEAL_REC = 0x1DC            # bytes per deal record
DEAL_COUNT = 70              # entries0..0x45 (negotiation_step's bound)
OFF_DEAL_PAIR_LO = 0         # u32 low dword of the player id pair
OFF_DEAL_PAIR_HI = 4         # u32 high dword of the player id pair
OFF_DEAL_BUYER = 0xC         # the buying club (record +0xc takes it & 0x3fff)
OFF_DEAL_STEP = 0x1C          # the step fcn_03655628 stored
DEAL_ARG5 = 0x2100A64        # fcn_03652df0's arg5 (record +0x20's source)
DEAL_ARG6 = 0x24FEA6C        # fcn_03652df0's arg6 (record +0x10/+0x14)
USER_PAIR_LO = 0x24FEA2C     # fcn_03652df0's skipped pair, low u16
USER_PAIR_HI = 0x24FEA30     # ... high u32;0 means "only skip empty pairs"

OFF_EVENT_DAY = 0xC2CBB0      # u16 career day counter fcn_038558cc checks
OFF_REF = 0xE4C150            # u32 the vanilla armer stores the place into
OFF_ROWS = 0xCC84CC           # the ranking rows (club_rank's ecx base)
OFF_COUNT = 0xCCAD6C          # = OFF_ROWS + 0x28a0 (club_rank reads it)

OFF_NEWS_SELF = 0xDDDEF0      # the poster's `this` (table at +0x6c640)
OFF_NEWS = 0xE4A530           # = OFF_NEWS_SELF + 0x6c640, the record table
NEWS_REC = 0x24               # bytes per record
NEWS_SLOTS = 200              # fixed slot count
KIND_FREE = 0xFF              # a slot with any other kind is taken
KIND_RANK = 0x44              # the ranking item's kind
KIND_LEADER = 0x45            # the leader item's kind (batch E)
KIND_DEAL = 0x2C              # the Transfer board's signing item (batch F)
KIND_WINDOW = 0x36            # the deadline-day match card (batch G)
KIND_STAFF = 0x27             # the staff board's daily card (batch H)
KIND_STORY = 0x19             # the Competition board's decisive-fixture item
KIND_DAY16 = 0x16             # batch I: the matchday digest's three kinds,
KIND_DAY17 = 0x17             # the stage word of the finished fixture picks
KIND_DAY18 = 0x18             # one: 0x33 / 0x34 / 0x35

# batch I: the matchday digest. day_end (fcn_0360bf0c) arms the
# Competition board's matchday cards for the fixtures of the day it
# runs, so vanilla's record only lives on the match day itself. The
# cave re-posts them at day-begin for YESTERDAY's calendar slot: the
# game's own record table then carries yesterday's results into today,
# with day_end's own eight pushes (the focus-pair global, the kind
# local, the career-day counter, today, the competition as subject,
# the two globals, a zero) and day_end's own gates: the skip flag,
# Master League / Business League, the competition's three tests, the
# member check through fcn_0385d79a (the two key-0x20e6fe6 lookups
# against the comp's +0x148 list), kind+subject dedup, and a played
# fixture -- the readers format only results.
OFF_CAL = 0xBFD52C            # calendar: day-indexed records in mode data
CAL_STRIDE = 0x214            # bytes per day record (0x10a int16 units)
CAL_COUNT = 0x194             # u16: fixture-id slots in the day record
CAL_SLOTS = 200               # vanilla's bound on those slots
CAL_DAY_MAX = 0x16D           # 365: the calendar's year (vanilla's bound)
KEY_DIGEST = 0x20E6FE6        # day_end's lookup key for the member test
DIGEST_ARG1 = 0x24FBB38       # record +4/+8: the focus pair global
DIGEST_ARG6 = 0x24FBB78       # record +0x10 (u16) / +0x14 (u32 at +4)
DIGEST_ARG7 = 0x24FBB68       # record +0xc (the buyer slot)
DIGEST_MAX = 6                # cards one morning may add, bounded walk
KIND_DIGEST = (KIND_DAY16, KIND_DAY17, KIND_DAY18)

# batch A: the competition records and the fixture pool the game's own
# kind-0x19 armer (fcn_0360a350) walks, all inside the mode data
OFF_COMP = 0x552E80           # competition records, stride COMP_REC
COMP_REC = 0x224              # bytes per competition record
OFF_COMP_COUNT = 0x5FECE8     # how many competition slots are live
OFF_COMP_ALT = 0x5FE840       # the record the walk uses past index 299
OFF_FIXTURES = 0x6F154C       # the fixture pool, stride FIXTURE_REC
FIXTURE_REC = 0x24C           # bytes per fixture
FIXTURES = 9000               # the pool the armer scans
ROUND_DECISIVE = 0x35         # (fixture round u16 & 0xfff): the decisive one
HOST_OFF = 0x4E               # competition word: its host club (0xffff = none)
FLAG_OFF = 0x208              # competition dword: 1 = in the story window
EXCLUDED = (0x38, 0x39, 0x3A, 0x67)   # competitions vanilla never names
HOST_GRADE = 5                # the host club record's +0x5c when it counts

EVENT31 = 0x1F                # the event the vanilla armer asks
KEY_USER = 0x21017C6          # the key fcn_0381e2eb resolves to the user club

# the vanilla armer's fixed arguments, from fcn_03676016's own pushes
POST_ARG4 = 0x24FEE94         # record +4/+8: the id pair read from here
POST_ARG10 = 0x262B1B8        # record +0x10
POST_ARG14 = 0x21017C4        # record +0x14
POST_ARG18 = 0x24FEED4        # record +0x18 (u16) and +0x1c (u32 at +4)
POST_ARG1C = 0x24FEEC4        # record +0x20 (masked 0x3fff)

# batch A: the kind-0x19 armer's own pushes, from fcn_0360a350's post at
# 0x0360ac35 (id pair, kind, day, today, subject, two globals, zero)
POST_A_ARG4 = 0x24FBA78       # record +4/+8
POST_A_ARG18 = 0x24FBAB8      # record +0x10 (u16) / +0x14 (u32 at +4)
POST_A_ARG1C = 0x24FBAA8      # record +0xc (the poster's read-modify-write)

# batch G: the deadline-day armer's own pushes, from day_end's post at
# 0x0360c4e2 (the window's own pair, kind, subject, two globals, zeros)
WINDOW_ARG1 = 0x24FBB38       # record +4/+8: the focus pair read from here
WINDOW_ARG4 = 0x2624040       # record +0x1c
WINDOW_ARG5 = 0x20E6FE4       # record +0x20 (masked 0x3fff)
WINDOW_ARG6 = 0x24FBB78       # record +0x10 (u16) / +0x14 (u32 at +4)
WINDOW_ARG7 = 0x24FBB68       # record +0xc (the buyer slot)
STAFF_ARG1 = 0x24FE730        # record +4/+8: the pair fcn_036365e6 posts
STAFF_ARG5 = 0x20FEB54        # record +0x20 (masked 0x3fff)
STAFF_ARG6 = 0x24FE770        # record +0x10 (u16) / +0x14 (u32 at +4)
STAFF_ARG7 = 0x24FE760        # record +0xc (the buyer slot)
# staff arg4 is &[ebp+0], the packed today -- not a global like the
# window's arg4 (fcn_036365e6 passes its date out-param there)
OFF_SKIP_FLAG = 0xDDCF04      # u32 in mode data: the day's news skip flag

FCN_MODEINFO = 0x03808865     # cdecl, no args, returns the mode-kind object
FCN_MODEKIND = 0x038093F1     # ecx = that object, returns the kind in eax
FCN_TODAY = 0x038AE451        # cdecl, packed date u16 year, u8 month, u8 day
FCN_EVENT_ON_DAY = 0x038558CC  # cdecl (&event, &day counter), al = fires
FCN_LOOKUP = 0x0381E2EB       # stdcall (&out, key, &flag), ecx = mode data
FCN_CLUB_RANK = 0x03138333    # stdcall (&club), ecx = the ranking rows
FCN_HAS_KIND = 0x0313844F     # stdcall (&kind), ecx = mode + 0xdddef0
FCN_POST = 0x031538BF         # stdcall (8 args), ecx = mode + 0xdddef0
FCN_COMP_VALID = 0x038A7CF9   # cdecl1 (comp id), al = the competition counts
FCN_CLUB_REC = 0x03822AB9     # __thiscall (id), ecx = mode data, eax = the record (ret 4)
FCN_NORM_ID = 0x0385662C      # cdecl1 (&id), eax = the comparable id
FCN_MATCH_REC = 0x03822B3F    # stdcall1 (fixture id), ecx = mode data,
                              # eax = the fixture record (batch I)
FCN_MEMBER = 0x0385D79A       # cdecl2 (&comp id, value), al = the value
                              # sits in the comp's +0x148 list (batch I)

# ------------------------------------------------------------------ asm ----
# cdecl, entered with the game's return address on the stack (the patched
# `call` at the site jumps here). It pushes everything it uses; the last
# two instructions replay the site's own call and return into
# fcn_03676016, so eax carries fcn_0381c0e5's result like vanilla.
#
# Three independent stories share this cave:
#   * the ranking item (0x44), gated on Master League and the first of
#     the month -- v1, unchanged in its pushes;
#   * the decisive-fixture item (0x19) for the Competition board, gated
#     on the competition's own state only, so it can arm any day, in any
#     mode, exactly the way fcn_0360a350 does;
#   * the leader item (0x45) for the General board -- batch E -- armed
#     once with fcn_03676016's own second post, never gated on a day:
#     the record is only the trigger, the readers name the live leader
#     from mode state on every render, so one arm stays true forever.
#   * the signing item (0x2c) for the Transfer board -- batch F -- armed
#     over the70 deal records with fcn_03652df0's own eight pushes (the
#     packed date comes from a mid-push fcn_038ae451 call, whose return
#     is unreliable in the emulator: the cave pushes the out-pointer
#     itself). Steps1/0x18/0x19 only, user pair skipped, kind+pair dedup
#     inline; the vanilla marker gate is left to the reader.
#   * the deadline-day card (0x36) for the Competition board -- batch G
#     -- armed only on31 Jan / 31 Aug in Master League / Business League
#     with day_end's own eight pushes (all constants, no call mid-push):
#     the window's pair global, kind, subject, two globals and the two
#     zero locals. The day's skip flag (mode+0xddcf04) and a pending
#     kind-0x36 record each stop the arm, so the card lands once and
#     vanilla's own reader (fcn_036acbc2) picks it up from the board.
# Scratch is one 0x60 block shared by the sequential blocks: the ranking
# block keeps today's packed date at [ebp+0] and works in [ebp+0..0x2f],
# the story block in [ebp+0x3c..0x54], the leader block reuses
# [ebp+0x10..0x18] after the ranking post is done, the deal walk takes
# [ebp+0x20..0x34] (its date scratch at [ebp+0x34]), the staff block
# reuses [ebp+0x20..0x28] after the deal loop is done (kind local at
# [ebp+0x20], text locals at +0x24/+0x28), and the window block
# reuses [ebp+0x20..0x28] after the staff block is done.
# The leader block zeroes EAX before fcn_0313844f: that helper only
# defines AL (xor al, al) and leaves the caller's upper EAX bytes, so the
# comp loop's leftover mode pointer would read as "found" otherwise.
ASM = """
    pushad
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_ENABLE:X}], 0
    je replay__
    mov eax, [0x{MODE_OBJ:X}]
    test eax, eax
    je replay__
    mov esi, [eax + 0x{OFF_MODE_DATA:X}]
    test esi, esi
    je replay__
    sub esp, 0x60
    mov ebp, esp
    mov dword ptr [ebp + 0x5C], 0
    lea eax, [ebp]
    push eax
    call 0x{FCN_TODAY:X}
    add esp, 4
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_RANKING_CARD:X}
    jz after_rank__
    call 0x{FCN_MODEINFO:X}
    test eax, eax
    jz after_rank__
    mov ecx, eax
    call 0x{FCN_MODEKIND:X}
    cmp eax, 0x{MODE_KIND_ML:X}
    jne after_rank__
    mov dword ptr [ebp + 0x10], 0x{EVENT31:X}
    movzx eax, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    mov dword ptr [ebp + 0x14], eax
    lea edi, [ebp + 0x14]
    lea ebx, [ebp + 0x10]
    push edi
    push ebx
    call 0x{FCN_EVENT_ON_DAY:X}
    add esp, 8
    test al, al
    jnz after_rank__
    mov dword ptr [ebp + 0x18], 0
    lea edi, [ebp + 0x1c]
    lea ebx, [ebp + 0x18]
    push ebx
    push 0x{KEY_USER:X}
    push edi
    mov ecx, esi
    call 0x{FCN_LOOKUP:X}
    lea edi, [ebp + 0x1c]
    push edi
    lea ecx, [esi + 0x{OFF_ROWS:X}]
    call 0x{FCN_CLUB_RANK:X}
    test eax, eax
    jle after_rank__
    cmp eax, 0x28a
    ja after_rank__
    mov dword ptr [ebp + 0x1c], eax
    mov ecx, [esi + 0x{OFF_REF:X}]
    test ecx, ecx
    jnz ref_ok__
    mov dword ptr [esi + 0x{OFF_REF:X}], eax
    mov ecx, eax
ref_ok__:
    sub eax, ecx
    jns gap_pos__
    neg eax
gap_pos__:
    cmp eax, dword ptr [0x{CAVE:X} + 0x{OFF_THRESHOLD:X}]
    jge rank_move__
    mov dword ptr [ebp + 0x5C], 1
    jmp after_rank__
rank_move__:
    mov dword ptr [ebp + 0x10], 0x{KIND_RANK:X}
    lea edi, [ebp + 0x10]
    # same-day dedup: the table is never cleared, so only a record
    # stamped with this post's own date source -- the global the post
    # below reads for +0x1c -- blocks today's card; yesterday's never
    # does, and a second run of the same day still sees its own card
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
rank_day__:
    cmp dword ptr [eax], 0x{KIND_RANK:X}
    jne rank_day_a__
    mov edx, dword ptr [eax + 0x1c]
    cmp edx, dword ptr [0x{POST_ARG10:X}]
    je after_rank__
rank_day_a__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz rank_day__
    mov eax, dword ptr [ebp + 0x1c]
    mov dword ptr [esi + 0x{OFF_REF:X}], eax
    mov dword ptr [ebp + 0x14], 0
    mov dword ptr [ebp + 0x18], 0
    lea eax, [ebp + 0x18]
    lea ebx, [ebp + 0x14]
    lea ecx, [ebp + 0x10]
    push eax
    push 0x{POST_ARG1C:X}
    push 0x{POST_ARG18:X}
    push 0x{POST_ARG14:X}
    push 0x{POST_ARG10:X}
    push ebx
    push ecx
    push 0x{POST_ARG4:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
after_rank__:
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_DECISIVE_FIX:X}
    jz leader_entry__
    xor ebx, ebx
comp_loop__:
    cmp ebx, dword ptr [esi + 0x{OFF_COMP_COUNT:X}]
    jge leader_entry__
    cmp ebx, 0x12c
    jl rec_normal__
    lea edi, [esi + 0x{OFF_COMP_ALT:X}]
    jmp rec_ready__
rec_normal__:
    imul eax, ebx, 0x{COMP_REC:X}
    lea edi, [esi + 0x{OFF_COMP:X}]
    add edi, eax
rec_ready__:
    movzx eax, word ptr [edi]
    cmp ax, 0x38
    je comp_next__
    cmp ax, 0x39
    je comp_next__
    cmp ax, 0x3a
    je comp_next__
    cmp ax, 0x67
    je comp_next__
    movzx ecx, word ptr [edi + 0x4e]
    cmp cx, 0xffff
    je host_ok__
    push ecx
    mov ecx, esi
    call 0x{FCN_CLUB_REC:X}
    test eax, eax
    jz comp_next__
    cmp word ptr [eax + 0x5c], 5
    jne comp_next__
host_ok__:
    movzx eax, word ptr [edi]
    push eax
    call 0x{FCN_COMP_VALID:X}
    add esp, 4
    test al, al
    jz comp_next__
    cmp dword ptr [edi + 0x208], 1
    jne comp_next__
    movzx edx, word ptr [edi]
    lea eax, [esi + 0x{OFF_NEWS:X}]
    xor ecx, ecx
dedup_loop__:
    cmp ecx, 0x{NEWS_SLOTS:X}
    jge dedup_done__
    cmp dword ptr [eax], 0x{KIND_STORY:X}
    jne dedup_adv__
    cmp word ptr [eax + 0x20], dx
    je comp_next__
dedup_adv__:
    add eax, 0x{NEWS_REC:X}
    inc ecx
    jmp dedup_loop__
dedup_done__:
    mov dword ptr [ebp + 0x34], 0
fixture_loop__:
    mov eax, dword ptr [ebp + 0x34]
    cmp eax, 0x{FIXTURES:X}
    jge comp_next__
    imul ecx, eax, 0x{FIXTURE_REC:X}
    lea edx, [esi + 0x{OFF_FIXTURES:X}]
    add edx, ecx
    movzx eax, word ptr [edx + 6]
    and eax, 0xfff
    cmp eax, 0x{ROUND_DECISIVE:X}
    jne fixture_next__
    movzx eax, word ptr [edx + 4]
    mov dword ptr [ebp + 0x30], eax
    lea eax, [ebp + 0x30]
    push eax
    call 0x{FCN_NORM_ID:X}
    add esp, 4
    mov dword ptr [ebp + 0x54], eax
    movzx ecx, word ptr [edi]
    mov dword ptr [ebp + 0x38], ecx
    lea eax, [ebp + 0x38]
    push eax
    call 0x{FCN_NORM_ID:X}
    add esp, 4
    cmp eax, dword ptr [ebp + 0x54]
    jne fixture_next__
    mov eax, dword ptr [ebp + 0x34]
    imul ecx, eax, 0x{FIXTURE_REC:X}
    lea edx, [esi + 0x{OFF_FIXTURES:X}]
    add edx, ecx
    mov eax, dword ptr [edx + 8]
    mov ecx, eax
    and eax, 0xffff
    shl eax, 0x10
    shr ecx, 0x10
    ror cx, 0x8
    and ecx, 0xffff
    or eax, ecx
    mov ecx, dword ptr [ebp]
    mov edx, ecx
    and ecx, 0xffff
    shl ecx, 0x10
    shr edx, 0x10
    ror dx, 0x8
    and edx, 0xffff
    or ecx, edx
    cmp eax, ecx
    jbe fixture_next__
    jmp post_19__
fixture_next__:
    add dword ptr [ebp + 0x34], 1
    jmp fixture_loop__
post_19__:
    movzx eax, word ptr [edi]
    mov dword ptr [ebp + 0x48], eax
    movzx ecx, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    mov dword ptr [ebp + 0x40], ecx
    mov dword ptr [ebp + 0x44], 0
    mov dword ptr [ebp + 0x3c], 0x{KIND_STORY:X}
    lea eax, [ebp + 0x44]
    push eax
    push 0x{POST_A_ARG1C:X}
    push 0x{POST_A_ARG18:X}
    lea eax, [ebp + 0x48]
    push eax
    lea eax, [ebp]
    push eax
    lea eax, [ebp + 0x40]
    push eax
    lea eax, [ebp + 0x3c]
    push eax
    push 0x{POST_A_ARG4:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
    jmp comp_next__
comp_next__:
    inc ebx
    jmp comp_loop__
leader_entry__:
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_LEADER_CARD:X}
    jz deal_entry__
    mov dword ptr [ebp + 0x10], 0x{KIND_LEADER:X}
    lea edi, [ebp + 0x10]
    # same-day dedup, the rank block's own recipe: one leader card per
    # day, whatever older records the never-cleared table still holds
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
leader_day__:
    cmp dword ptr [eax], 0x{KIND_LEADER:X}
    jne leader_day_a__
    mov edx, dword ptr [eax + 0x1c]
    cmp edx, dword ptr [0x{POST_ARG10:X}]
    je deal_entry__
leader_day_a__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz leader_day__
    mov dword ptr [ebp + 0x14], 0
    mov dword ptr [ebp + 0x18], 0
    lea eax, [ebp + 0x18]
    lea ebx, [ebp + 0x14]
    lea ecx, [ebp + 0x10]
    push eax
    push 0x{POST_ARG1C:X}
    push 0x{POST_ARG18:X}
    push 0x{POST_ARG14:X}
    push 0x{POST_ARG10:X}
    push ebx
    push ecx
    push 0x{POST_ARG4:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
deal_entry__:
    # v4: compute transfer-window intensity multiplier once (1x normal,
    # OFF_BOOST_WINDOW in Jan/Jul/Aug, OFF_BOOST_DEADLINE on 31 Jan/Aug).
    call calc_boost__
    mov dword ptr [ebp + 0x4c], eax
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_SIGNINGS:X}
    jz v3_cards_entry__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_SIGNINGS:X}]
    imul eax, dword ptr [ebp + 0x4c]
    mov dword ptr [ebp + 0x50], eax
    mov dword ptr [ebp + 0x54], 0
    xor ebx, ebx
deal_loop__:
    mov eax, dword ptr [ebp + 0x54]
    cmp eax, dword ptr [ebp + 0x50]
    jge v3_cards_entry__
    lea eax, [esi + 0x{OFF_DEALS:X}]
    imul ecx, ebx, 0x{DEAL_REC:X}
    add eax, ecx
    cmp dword ptr [0x{USER_PAIR_HI:X}], 0
    jne deal_check_user__
    cmp dword ptr [eax + 0x{OFF_DEAL_PAIR_HI:X}], 0
    je deal_next__
    jmp deal_step__
deal_check_user__:
    movzx edx, word ptr [eax + 0x{OFF_DEAL_PAIR_LO:X}]
    cmp dx, word ptr [0x{USER_PAIR_LO:X}]
    jne deal_step__
    mov edx, dword ptr [eax + 0x{OFF_DEAL_PAIR_HI:X}]
    cmp edx, dword ptr [0x{USER_PAIR_HI:X}]
    je deal_next__
deal_step__:
    mov ecx, dword ptr [eax + 0x{OFF_DEAL_STEP:X}]
    cmp ecx, 1
    je deal_post__
    cmp ecx, 0x18
    je deal_post__
    cmp ecx, 0x19
    jne deal_next__
deal_post__:
    mov edi, eax
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
deal_dedup__:
    cmp dword ptr [eax], 0x{KIND_DEAL:X}
    jne deal_dedup_next__
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_LO:X}]
    cmp dword ptr [eax + 4], edx
    jne deal_dedup_next__
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_HI:X}]
    cmp dword ptr [eax + 8], edx
    je deal_next__
deal_dedup_next__:
    add eax, 0x24
    dec ecx
    jnz deal_dedup__
    call check_reserve__
    jc v3_cards_entry__
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_LO:X}]
    mov dword ptr [ebp + 0x20], edx
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_HI:X}]
    mov dword ptr [ebp + 0x24], edx
    mov dword ptr [ebp + 0x28], 0x{KIND_DEAL:X}
    mov dword ptr [ebp + 0x2c], 0
    mov dword ptr [ebp + 0x30], 0
    lea eax, [ebp + 0x30]
    push eax
    lea eax, [edi + 0x{OFF_DEAL_BUYER:X}]
    push eax
    push 0x{DEAL_ARG6:X}
    push 0x{DEAL_ARG5:X}
    lea eax, [ebp + 0x34]
    push eax
    call 0x{FCN_TODAY:X}
    add esp, 4
    lea eax, [ebp + 0x34]
    push eax
    lea eax, [ebp + 0x2c]
    push eax
    lea eax, [ebp + 0x28]
    push eax
    lea eax, [ebp + 0x20]
    push eax
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
    inc dword ptr [ebp + 0x54]
deal_next__:
    inc ebx
    cmp ebx, 0x{DEAL_COUNT:X}
    jb deal_loop__
v3_cards_entry__:
    # v4: six real-data story families fed from the live non-user deal pool
    # via the shared helper post_pool__, rotating daily by event_day % 70,
    # with transfer-window boost ([ebp+0x4c]), reserve-slot guard, and
    # optional live OVR filter (STAR_MIN_OVR via fcn_03822835).
    movzx eax, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    mov dword ptr [ebp + 0x24], eax
    mov dword ptr [ebp + 0x28], 0
    # 1) 0x2b Transfer Bids (skip completed=1 | req buyer=2 => 3), boosted!
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_TRANSFER_BIDS:X}
    jz v3_buzz__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_BIDS:X}]
    imul eax, dword ptr [ebp + 0x4c]
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x20], 0x{KIND_BID:X}
    mov eax, dword ptr [ebp + 0x24]
    xor edx, edx
    mov ecx, 0x{DEAL_COUNT:X}
    div ecx
    mov dword ptr [ebp + 0x34], edx
    mov dword ptr [ebp + 0x3c], 0
    mov dword ptr [ebp + 0x40], 0x{DEAL_ARG6:X}
    mov dword ptr [ebp + 0x44], 0x{DEAL_ARG5:X}
    mov dword ptr [ebp + 0x48], 3
    call post_pool__
v3_buzz__:
    # 2) 0x2e Market Buzz (req buyer=2), boosted!
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_MARKET_BUZZ:X}
    jz v3_watch__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_BUZZ:X}]
    imul eax, dword ptr [ebp + 0x4c]
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x20], 0x{KIND_BUZZ:X}
    mov eax, dword ptr [ebp + 0x24]
    imul eax, eax, 5
    xor edx, edx
    mov ecx, 0x{DEAL_COUNT:X}
    div ecx
    mov dword ptr [ebp + 0x34], edx
    mov dword ptr [ebp + 0x3c], 0
    mov dword ptr [ebp + 0x40], 0x{DEAL_ARG6:X}
    mov dword ptr [ebp + 0x44], 0x{DEAL_ARG5:X}
    mov dword ptr [ebp + 0x48], 2
    call post_pool__
v3_watch__:
    # 3) 0x2f Departure Watch (req buyer=2), boosted!
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_DEPART_WATCH:X}
    jz v3_surge__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_WATCH:X}]
    imul eax, dword ptr [ebp + 0x4c]
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x20], 0x{KIND_WATCH:X}
    mov eax, dword ptr [ebp + 0x24]
    imul eax, eax, 11
    add eax, 3
    xor edx, edx
    mov ecx, 0x{DEAL_COUNT:X}
    div ecx
    mov dword ptr [ebp + 0x34], edx
    mov dword ptr [ebp + 0x3c], 0
    mov dword ptr [ebp + 0x40], 0x{DEAL_ARG6:X}
    mov dword ptr [ebp + 0x44], 0x{DEAL_ARG5:X}
    mov dword ptr [ebp + 0x48], 2
    call post_pool__
v3_surge__:
    # 4) 0x30 Growth Player Surge (same-day=4 | ovr filter=8 => 0xC)
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_PLAYER_SURGE:X}
    jz v3_break__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_SURGE:X}]
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x20], 0x{KIND_SURGE:X}
    mov eax, dword ptr [ebp + 0x24]
    imul eax, eax, 3
    xor edx, edx
    mov ecx, 0x{DEAL_COUNT:X}
    div ecx
    mov dword ptr [ebp + 0x34], edx
    mov dword ptr [ebp + 0x3c], 0x{GROWTH_ARG7:X}
    mov dword ptr [ebp + 0x40], 0x{GROWTH_ARG6:X}
    mov dword ptr [ebp + 0x44], 0x{GROWTH_ARG5:X}
    mov dword ptr [ebp + 0x48], 0x0C
    call post_pool__
v3_break__:
    # 5) 0x31 Growth + Staff Breakout Watch (same-day=4 | ovr filter=8 => 0xC)
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_BREAKOUT_WATCH:X}
    jz v3_star__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_BREAK:X}]
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x20], 0x{KIND_BREAK:X}
    mov eax, dword ptr [ebp + 0x24]
    imul eax, eax, 7
    add eax, 13
    xor edx, edx
    mov ecx, 0x{DEAL_COUNT:X}
    div ecx
    mov dword ptr [ebp + 0x34], edx
    mov dword ptr [ebp + 0x3c], 0x{GROWTH_ARG7:X}
    mov dword ptr [ebp + 0x40], 0x{GROWTH_ARG6:X}
    mov dword ptr [ebp + 0x44], 0x{GROWTH_ARG5:X}
    mov dword ptr [ebp + 0x48], 0x0C
    call post_pool__
v3_star__:
    # 6) 0x37 Growth World Rising Star candidates (ovr filter=8)
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_RISING_STAR:X}
    jz staff_entry__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_STARS:X}]
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x20], 0x{KIND_STAR:X}
    mov eax, dword ptr [ebp + 0x24]
    imul eax, eax, 13
    add eax, 7
    xor edx, edx
    mov ecx, 0x{DEAL_COUNT:X}
    div ecx
    mov dword ptr [ebp + 0x34], edx
    mov dword ptr [ebp + 0x3c], 0x{GROWTH_ARG7:X}
    mov dword ptr [ebp + 0x40], 0x{GROWTH_ARG6:X}
    mov dword ptr [ebp + 0x44], 0x{GROWTH_ARG5:X}
    mov dword ptr [ebp + 0x48], 0x08
    call post_pool__
staff_entry__:
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_STAFF_DAILY:X}
    jz window_entry__
    # batch H: the staff board's daily card (kind 0x27) -- armed every
    # day in Master League only, unlike the window card: the reader
    # fcn_0367c341 lives on that board alone.  arg4 points at the
    # packed today in [ebp+0], so the record's +0x1c date field
    # stamps it with the day it was armed.
    call 0x{FCN_MODEINFO:X}
    test eax, eax
    jz window_entry__
    mov ecx, eax
    call 0x{FCN_MODEKIND:X}
    cmp eax, 0x{MODE_KIND_ML:X}
    jne window_entry__
    cmp dword ptr [esi + 0x{OFF_SKIP_FLAG:X}], 0
    jne window_entry__
    mov dword ptr [ebp + 0x20], 0x{KIND_STAFF:X}
    lea edi, [ebp + 0x20]
    # same-day dedup against [ebp+0] -- the packed today this block's
    # own post stamps into +0x1c, which the staff reader compares
    # against today as well: without the daily repost the date-gated
    # card would vanish from the board after its first day
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
staff_day__:
    cmp dword ptr [eax], 0x{KIND_STAFF:X}
    jne staff_day_a__
    mov edx, dword ptr [eax + 0x1c]
    cmp edx, dword ptr [ebp + 0x0]
    je window_entry__
staff_day_a__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz staff_day__
    mov dword ptr [ebp + 0x24], 0
    mov dword ptr [ebp + 0x28], 0
    lea eax, [ebp + 0x28]
    push eax
    push 0x{STAFF_ARG7:X}
    push 0x{STAFF_ARG6:X}
    push 0x{STAFF_ARG5:X}
    lea eax, [ebp]
    push eax
    lea eax, [ebp + 0x24]
    push eax
    push edi
    push 0x{STAFF_ARG1:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
window_entry__:
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_DEADLINE_DAY:X}
    jz after_window__
    call 0x{FCN_MODEINFO:X}
    test eax, eax
    jz after_window__
    mov ecx, eax
    call 0x{FCN_MODEKIND:X}
    cmp eax, 0x{MODE_KIND_ML:X}
    je window_mode_ok__
    cmp eax, 0x{MODE_KIND_BL:X}
    jne after_window__
window_mode_ok__:
    cmp dword ptr [esi + 0x{OFF_SKIP_FLAG:X}], 0
    jne after_window__
    mov eax, dword ptr [ebp]
    mov ecx, eax
    shr ecx, 0x10
    and ecx, 0xff
    cmp ecx, 1
    je window_day_ok__
    cmp ecx, 8
    jne after_window__
window_day_ok__:
    shr eax, 0x18
    cmp eax, 0x1f
    jne after_window__
    mov dword ptr [ebp + 0x20], 0x{KIND_WINDOW:X}
    lea edi, [ebp + 0x20]
    # same-day dedup against the window post's own +0x1c source: last
    # January's card must not block this January's deadline day
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
window_day__:
    cmp dword ptr [eax], 0x{KIND_WINDOW:X}
    jne window_day_a__
    mov edx, dword ptr [eax + 0x1c]
    cmp edx, dword ptr [0x{WINDOW_ARG4:X}]
    je after_window__
window_day_a__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz window_day__
    mov dword ptr [ebp + 0x24], 0
    mov dword ptr [ebp + 0x28], 0
    lea eax, [ebp + 0x28]
    push eax
    push 0x{WINDOW_ARG7:X}
    push 0x{WINDOW_ARG6:X}
    push 0x{WINDOW_ARG5:X}
    push 0x{WINDOW_ARG4:X}
    lea eax, [ebp + 0x24]
    push eax
    push edi
    push 0x{WINDOW_ARG1:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
after_window__:
    # batch I: the matchday digest. day_end's arm of the Competition
    # board's matchday cards (kinds 0x16/0x17/0x18) only lives on the
    # match day itself, so at day-begin the cave re-posts them for
    # YESTERDAY's calendar slot: yesterday's results ride into today
    # on day_end's own eight pushes and gates, and the board's readers
    # (fcn_036b0014 / fcn_036b040e / fcn_036b0ae8) format them from
    # the subject alone, exactly as they format day_end's records.
    call 0x{FCN_MODEINFO:X}
    test eax, eax
    jz leave__
    mov ecx, eax
    call 0x{FCN_MODEKIND:X}
    cmp eax, 0x{MODE_KIND_ML:X}
    je digest_mode_ok__
    cmp eax, 0x{MODE_KIND_BL:X}
    jne leave__
digest_mode_ok__:
    cmp dword ptr [esi + 0x{OFF_SKIP_FLAG:X}], 0
    jne leave__
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_DIGEST_MAX:X}], 0
    je leave__
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_DIGEST_DAYS:X}], 0
    je leave__
    movzx eax, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    test eax, eax
    jz leave__
    dec eax
    cmp eax, 0x{CAL_DAY_MAX:X}
    jae leave__
    mov dword ptr [ebp + 0x50], 0
    # v4: 3-pass stage priority (Finals 0x35 > Semi-finals 0x34 > Quarter-finals 0x33)
    # across a rolling multi-day lookback window (1 .. OFF_DIGEST_DAYS days back).
    # So a Final from 2 days ago still outranks a Quarter-final from yesterday!
    mov dword ptr [ebp + 0x54], 0x35
digest_pass__:
    mov dword ptr [ebp + 0x58], 1
digest_day_loop__:
    mov eax, dword ptr [ebp + 0x58]
    cmp eax, dword ptr [0x{CAVE:X} + 0x{OFF_DIGEST_DAYS:X}]
    ja digest_next_pass__
    movzx ecx, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    sub ecx, eax
    jl digest_next_pass__
    cmp ecx, 0x{CAL_DAY_MAX:X}
    jae digest_next_day__
    imul ecx, ecx, 0x{CAL_STRIDE:X}
    lea ebx, [esi + 0x{OFF_CAL:X}]
    add ebx, ecx
    movzx eax, word ptr [ebx + 0x{CAL_COUNT:X}]
    cmp eax, 0x{CAL_SLOTS:X}
    jbe digest_cnt_ok__
    mov eax, 0x{CAL_SLOTS:X}
digest_cnt_ok__:
    mov dword ptr [ebp + 0x38], eax
    mov dword ptr [ebp + 0x3c], 0
digest_slot__:
    mov eax, dword ptr [ebp + 0x3c]
    cmp eax, dword ptr [ebp + 0x38]
    jge digest_next_day__
    movsx edx, word ptr [ebx + eax*2]
    inc dword ptr [ebp + 0x3c]
    cmp dx, -1
    je digest_next_day__
    push edx
    mov ecx, esi
    call 0x{FCN_MATCH_REC:X}
    test eax, eax
    jz digest_slot__
    mov edi, eax
    movzx eax, word ptr [edi + 0x6]
    test ax, 0x{PLAYED_BIT:X}
    jz digest_slot__
    movzx ecx, word ptr [edi + 0x4]
    cmp cx, 0xffff
    je digest_slot__
    and eax, 0xfff
    cmp eax, dword ptr [ebp + 0x54]
    jne digest_slot__
    cmp eax, 0x33
    je digest_k16__
    cmp eax, 0x34
    je digest_k17__
    cmp eax, 0x35
    je digest_k18__
    jmp digest_slot__
digest_k16__:
    mov dword ptr [ebp + 0x20], 0x{KIND_DAY16:X}
    jmp digest_comp__
digest_k17__:
    mov dword ptr [ebp + 0x20], 0x{KIND_DAY17:X}
    jmp digest_comp__
digest_k18__:
    mov dword ptr [ebp + 0x20], 0x{KIND_DAY18:X}
digest_comp__:
    # the competition record comes from the mode's own table, walked
    # inline the way the story block walks it: fcn_03822ab9 resolves
    # clubs and comps alike, and the test harness replaces it for the
    # story arm's host-grade read, so the digest must not call it.
    mov word ptr [ebp + 0x2c], cx
    movzx edx, cx
    xor ecx, ecx
digest_comp_loop__:
    cmp ecx, 0x12c
    jae digest_slot__
    cmp ecx, dword ptr [esi + 0x{OFF_COMP_COUNT:X}]
    jge digest_slot__
    imul eax, ecx, 0x{COMP_REC:X}
    lea edi, [esi + 0x{OFF_COMP:X}]
    add edi, eax
    cmp word ptr [edi], dx
    je digest_comp_ok__
    inc ecx
    jmp digest_comp_loop__
digest_comp_ok__:
    cmp dword ptr [edi + 0x5c], 3
    jne digest_slot__
    cmp word ptr [edi + 0x4e], -1
    jne digest_slot__
    mov edx, dword ptr [edi + 0x214]
    and edx, 0x1f80000
    cmp edx, 0x80000
    je digest_slot__
    mov dword ptr [ebp + 0x30], 0
    mov dword ptr [ebp + 0x34], 0
    lea eax, [ebp + 0x34]
    push eax
    push 0x{KEY_DIGEST:X}
    lea eax, [ebp + 0x30]
    push eax
    mov ecx, esi
    call 0x{FCN_LOOKUP:X}
    test eax, eax
    jz digest_val1_out__
    mov eax, dword ptr [eax]
    jmp digest_val1__
digest_val1_out__:
    mov eax, dword ptr [ebp + 0x30]
digest_val1__:
    push eax
    lea eax, [ebp + 0x2c]
    push eax
    call 0x{FCN_MEMBER:X}
    add esp, 8
    test al, al
    jnz digest_dedup__
    mov dword ptr [ebp + 0x30], 0
    mov dword ptr [ebp + 0x34], 1
    lea eax, [ebp + 0x34]
    push eax
    push 0x{KEY_DIGEST:X}
    lea eax, [ebp + 0x30]
    push eax
    mov ecx, esi
    call 0x{FCN_LOOKUP:X}
    test eax, eax
    jz digest_val2_out__
    mov eax, dword ptr [eax]
    jmp digest_val2__
digest_val2_out__:
    mov eax, dword ptr [ebp + 0x30]
digest_val2__:
    push eax
    lea eax, [ebp + 0x2c]
    push eax
    call 0x{FCN_MEMBER:X}
    add esp, 8
    test al, al
    jz digest_slot__
digest_dedup__:
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
digest_dedup_loop__:
    mov edx, dword ptr [ebp + 0x20]
    cmp dword ptr [eax], edx
    jne digest_dedup_next__
    movzx edx, word ptr [ebp + 0x2c]
    cmp word ptr [eax + 0x20], dx
    je digest_slot__
digest_dedup_next__:
    add eax, 0x24
    dec ecx
    jnz digest_dedup_loop__
    call check_reserve__
    jc leave__
    movzx edx, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    mov dword ptr [ebp + 0x24], edx
    mov dword ptr [ebp + 0x28], 0
    lea eax, [ebp + 0x28]
    push eax
    push 0x{DIGEST_ARG7:X}
    push 0x{DIGEST_ARG6:X}
    lea eax, [ebp + 0x2c]
    push eax
    lea eax, [ebp]
    push eax
    lea eax, [ebp + 0x24]
    push eax
    lea eax, [ebp + 0x20]
    push eax
    push 0x{DIGEST_ARG1:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
    inc dword ptr [ebp + 0x50]
    mov eax, dword ptr [ebp + 0x50]
    cmp eax, dword ptr [0x{CAVE:X} + 0x{OFF_DIGEST_MAX:X}]
    jl digest_slot__
    jmp leave__
digest_next_day__:
    inc dword ptr [ebp + 0x58]
    jmp digest_day_loop__
digest_next_pass__:
    dec dword ptr [ebp + 0x54]
    cmp dword ptr [ebp + 0x54], 0x33
    jge digest_pass__
leave__:
    # batch J's standing card: every path converges here while the 0x60-byte
    # frame at [ebp+0x00..0x5f] is still live above esp, so fcn_031538bf cannot
    # overwrite [ebp+0x10..0x18] or race with an exception/APC.
    cmp dword ptr [ebp + 0x5C], 1
    jne queue_entry__
    mov dword ptr [ebp + 0x10], 0x{KIND_RANK:X}
    lea edi, [ebp + 0x10]
    # same-day dedup on the standing card too: a movement card posted
    # earlier today still suppresses it, an old one never does
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
stand_day__:
    cmp dword ptr [eax], 0x{KIND_RANK:X}
    jne stand_day_a__
    mov edx, dword ptr [eax + 0x1c]
    cmp edx, dword ptr [0x{POST_ARG10:X}]
    je queue_entry__
stand_day_a__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz stand_day__
    mov dword ptr [ebp + 0x14], 0
    mov dword ptr [ebp + 0x18], 0
    lea eax, [ebp + 0x18]
    lea ebx, [ebp + 0x14]
    lea ecx, [ebp + 0x10]
    push eax
    push 0x{POST_ARG1C:X}
    push 0x{POST_ARG18:X}
    push 0x{POST_ARG14:X}
    push 0x{POST_ARG10:X}
    push ebx
    push ecx
    push 0x{POST_ARG4:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
queue_entry__:
    add esp, 0x60
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_ENABLE:X}], 0
    je replay__
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_RUMOR_QUEUE:X}
    jz replay__
    cmp dword ptr [esi + 0x{OFF_QUEUE_COUNT:X}], 0
    jne replay__
    test dword ptr [esi + 0x{OFF_RUMOR_FLAG:X}], 1
    jz rumor_step__
    and dword ptr [esi + 0x{OFF_RUMOR_FLAG:X}], 0xfffffffe
rumor_step__:
    mov ecx, esi
    call 0x{FCN_RUMOR_STEP:X}
replay__:
    popad
    call 0x{FCN_REPLAY:X}
    ret

# Reusable pool poster for v3 card families (0x2b, 0x2e, 0x2f, 0x30, 0x31, 0x37).
# Inputs via [ebp]:
#   +0x00 packed today       +0x20 kind u32         +0x24 event_day u32
#   +0x28 zero u32           +0x34 start idx 0..69  +0x38 max_posts
#   +0x3c arg7_ptr (0 -> edi+buyer)  +0x40 arg6_ptr +0x44 arg5_ptr
#   +0x48 mode_flags (bit0: skip step 1/0x18/0x19, bit1: buyer!=0, bit2: same-day dedup)
post_pool__:
    cmp dword ptr [ebp + 0x38], 0
    jle pp_done__
    # If mode_flags & 4 (same-day dedup), bail immediately if kind+today exists
    test dword ptr [ebp + 0x48], 4
    jz pp_begin__
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
    mov edx, dword ptr [ebp + 0x20]
pp_day_chk__:
    cmp dword ptr [eax], edx
    jne pp_day_nxt__
    mov ebx, dword ptr [eax + 0x1c]
    cmp ebx, dword ptr [ebp]
    je pp_done__
pp_day_nxt__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz pp_day_chk__
pp_begin__:
    mov dword ptr [ebp + 0x2c], 0
    mov dword ptr [ebp + 0x30], 0
pp_loop__:
    cmp dword ptr [ebp + 0x30], 0x{DEAL_COUNT:X}
    jae pp_done__
    mov eax, dword ptr [ebp + 0x2c]
    cmp eax, dword ptr [ebp + 0x38]
    jge pp_done__
    mov ebx, dword ptr [ebp + 0x34]
    lea edi, [esi + 0x{OFF_DEALS:X}]
    imul ecx, ebx, 0x{DEAL_REC:X}
    add edi, ecx
    # Advance rotating index for next iteration
    inc ebx
    cmp ebx, 0x{DEAL_COUNT:X}
    jb pp_idx_ok__
    xor ebx, ebx
pp_idx_ok__:
    mov dword ptr [ebp + 0x34], ebx
    inc dword ptr [ebp + 0x30]
    # Skip empty / user pair (same gate as 0x2c deal_loop__)
    cmp dword ptr [0x{USER_PAIR_HI:X}], 0
    jne pp_chk_user__
    cmp dword ptr [edi + 0x{OFF_DEAL_PAIR_HI:X}], 0
    je pp_loop__
    jmp pp_chk_step__
pp_chk_user__:
    movzx edx, word ptr [edi + 0x{OFF_DEAL_PAIR_LO:X}]
    cmp dx, word ptr [0x{USER_PAIR_LO:X}]
    jne pp_chk_step__
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_HI:X}]
    cmp edx, dword ptr [0x{USER_PAIR_HI:X}]
    je pp_loop__
pp_chk_step__:
    test dword ptr [ebp + 0x48], 1
    jz pp_chk_buyer__
    mov ecx, dword ptr [edi + 0x{OFF_DEAL_STEP:X}]
    cmp ecx, 1
    je pp_loop__
    cmp ecx, 0x18
    je pp_loop__
    cmp ecx, 0x19
    je pp_loop__
pp_chk_buyer__:
    test dword ptr [ebp + 0x48], 2
    jz pp_chk_ovr__
    cmp word ptr [edi + 0x{OFF_DEAL_BUYER:X}], 0
    je pp_loop__
pp_chk_ovr__:
    # Optional live OVR filter (mode_flags & 8 and OFF_STAR_MIN_OVR > 0)
    test dword ptr [ebp + 0x48], 8
    jz pp_dedup__
    mov edx, dword ptr [0x{CAVE:X} + 0x{OFF_STAR_MIN_OVR:X}]
    test edx, edx
    jz pp_dedup__
    push dword ptr [edi + 0x{OFF_DEAL_PAIR_HI:X}]
    push dword ptr [edi + 0x{OFF_DEAL_PAIR_LO:X}]
    mov ecx, esi
    call 0x{FCN_PLAYER_PTR:X}
    test eax, eax
    jz pp_loop__
    movzx edx, byte ptr [eax + 0x{OFF_PLAYER_OVR:X}]
    cmp edx, dword ptr [0x{CAVE:X} + 0x{OFF_STAR_MIN_OVR:X}]
    jb pp_loop__
pp_dedup__:
    # v4: ALWAYS run per-pair dedup so multi-card daily spotlights (e.g.
    # MAX_SURGE=2, MAX_BREAK=2) never emit the same player twice.
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
    mov ebx, dword ptr [ebp + 0x20]
pp_dedup_loop__:
    cmp dword ptr [eax], ebx
    jne pp_dedup_nxt__
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_LO:X}]
    cmp dword ptr [eax + 4], edx
    jne pp_dedup_nxt__
    mov edx, dword ptr [edi + 0x{OFF_DEAL_PAIR_HI:X}]
    cmp dword ptr [eax + 8], edx
    je pp_loop__
pp_dedup_nxt__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz pp_dedup_loop__
pp_post__:
    call check_reserve__
    jc pp_done__
    lea eax, [ebp + 0x28]
    push eax
    mov eax, dword ptr [ebp + 0x3c]
    test eax, eax
    jnz pp_arg7_ok__
    lea eax, [edi + 0x{OFF_DEAL_BUYER:X}]
pp_arg7_ok__:
    push eax
    push dword ptr [ebp + 0x40]
    push dword ptr [ebp + 0x44]
    lea eax, [ebp]
    push eax
    lea eax, [ebp + 0x24]
    push eax
    lea eax, [ebp + 0x20]
    push eax
    push edi
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
    inc dword ptr [ebp + 0x2c]
    jmp pp_loop__
pp_done__:
    ret

# Returns CF=1 if free slots in the 200-slot news table <= OFF_RESERVE_SLOTS.
check_reserve__:
    lea eax, [esi + 0x{OFF_NEWS:X}]
    mov ecx, 0x{NEWS_SLOTS:X}
    xor edx, edx
cr_loop__:
    cmp dword ptr [eax], 0x{KIND_FREE:X}
    jne cr_nxt__
    inc edx
cr_nxt__:
    add eax, 0x{NEWS_REC:X}
    dec ecx
    jnz cr_loop__
    cmp edx, dword ptr [0x{CAVE:X} + 0x{OFF_RESERVE_SLOTS:X}]
    ja cr_ok__
    stc
    ret
cr_ok__:
    clc
    ret

# Returns transfer-window intensity multiplier in eax (clamped >= 1).
# Jan/Jul/Aug -> OFF_BOOST_WINDOW; 31 Jan / 31 Aug -> OFF_BOOST_DEADLINE.
calc_boost__:
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_TRANSFER_BOOST:X}
    jz cb_one__
    mov eax, dword ptr [ebp]
    mov ecx, eax
    shr ecx, 0x10
    and ecx, 0xff
    cmp ecx, 1
    je cb_jan_aug__
    cmp ecx, 8
    je cb_jan_aug__
    cmp ecx, 7
    je cb_window__
cb_one__:
    mov eax, 1
    ret
cb_jan_aug__:
    shr eax, 0x18
    cmp eax, 0x1f
    jne cb_window__
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_BOOST_DEADLINE:X}]
    test eax, eax
    jz cb_one__
    ret
cb_window__:
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_BOOST_WINDOW:X}]
    test eax, eax
    jz cb_one__
    ret
"""

# ---- block 2: the After-match entry (site2), assembled separately ----
# Entered from fcn_036c221d's first call, so it runs only when the
# After-match screen builds its news. If nothing claims the match in
# focus (day-begin cleared mode+0xdd0600 and no user match was played),
# it looks for yesterday's finished world match -- never one of the
# user's own fixtures, never a special competition -- and writes that
# fixture's own number into the channel; the entry then continues
# exactly as vanilla and its own builders format the story. The write
# lives only until the next day-begin clear or day-end overwrite, the
# same life vanilla gives the user's match.
ASM_AM = """
    pushad
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_ENABLE:X}], 0
    je am_replay__
    test dword ptr [0x{CAVE:X} + 0x{OFF_FLAGS:X}], 0x{FLAG_WORLD_HEADLINE:X}
    jz am_replay__
    mov eax, [0x{MODE_OBJ:X}]
    test eax, eax
    je am_replay__
    mov esi, [eax + 0x{OFF_MODE_DATA:X}]
    test esi, esi
    je am_replay__
    sub esp, 0x40
    mov ebp, esp
    cmp word ptr [esi + 0x{AM_CHANNEL:X}], 0xffff
    jne am_leave__
    lea eax, [ebp]
    push eax
    call 0x{FCN_TODAY:X}
    add esp, 4
    mov eax, [ebp]
    mov ebx, eax
    and ebx, 0xffff
    mov ecx, eax
    shr ecx, 0x10
    and ecx, 0xff
    mov edx, eax
    shr edx, 0x18
    dec edx
    jnz am_pack__
    dec ecx
    jnz am_month__
    mov ecx, 0xc
    dec ebx
am_month__:
    mov eax, ecx
    dec eax
    movzx edx, byte ptr [am_dim__ + eax]
    cmp ecx, 2
    jne am_pack__
    mov eax, ebx
    and eax, 3
    jnz am_pack__
    mov eax, ebx
    mov [ebp + 8], ecx
    mov ecx, 0x64
    xor edx, edx
    div ecx
    test edx, edx
    jnz am_leap__
    mov eax, ebx
    mov ecx, 0x190
    xor edx, edx
    div ecx
    test edx, edx
    jnz am_noleap__
am_leap__:
    mov edx, 0x1d
    mov ecx, [ebp + 8]
    jmp am_pack__
am_noleap__:
    mov edx, 0x1c
    mov ecx, [ebp + 8]
am_pack__:
    mov eax, ebx
    shl ecx, 0x10
    or eax, ecx
    shl edx, 0x18
    or eax, edx
    mov [ebp + 4], eax
    mov dword ptr [ebp + 0x18], 0
    lea edi, [ebp + 0x1c]
    lea ebx, [ebp + 0x18]
    push ebx
    push 0x{KEY_USER:X}
    push edi
    mov ecx, esi
    call 0x{FCN_LOOKUP:X}
    movzx edi, word ptr [ebp + 0x1c]
    test edi, edi
    jz am_leave__
    # Smart scored headline picker: scan every played world match from
    # yesterday and keep the highest-scoring one (classic derby > rivalry
    # > final > semi-final > quarter-final > R16 > regular league match).
    mov dword ptr [ebp + 0x20], 0
    mov dword ptr [ebp + 0x24], 0
    xor ebx, ebx
am_loop__:
    cmp ebx, 0x{FIXTURES:X}
    jge am_commit__
    imul eax, ebx, 0x{FIXTURE_REC:X}
    add eax, esi
    add eax, 0x{OFF_FIXTURES:X}
    movzx edx, word ptr [eax + 0x{FX_OWN:X}]
    cmp edx, 0xffff
    je am_next__
    movzx ecx, word ptr [eax + 0x{FX_ROUND:X}]
    test cx, 0x{PLAYED_BIT:X}
    jz am_next__
    movzx ecx, word ptr [eax + 0x{FX_COMP:X}]
    cmp ecx, 0x38
    je am_next__
    cmp ecx, 0x39
    je am_next__
    cmp ecx, 0x3a
    je am_next__
    cmp ecx, 0x67
    je am_next__
    mov ecx, [eax + 0x{FX_DATE:X}]
    cmp ecx, [ebp + 4]
    jne am_next__
    movzx ecx, word ptr [eax + 0x{FX_HOME:X}]
    cmp ecx, edi
    je am_next__
    movzx ecx, word ptr [eax + 0x{FX_AWAY:X}]
    cmp ecx, edi
    je am_next__
    mov dword ptr [ebp + 0x2c], edx
    mov dword ptr [ebp + 0x28], 0x{SCORE_BASE:X}
    movzx ecx, word ptr [eax + 0x{FX_ROUND:X}]
    and ecx, 0xfff
    cmp ecx, 0x35
    jne am_chk_sf__
    add dword ptr [ebp + 0x28], 0x{SCORE_FINAL:X}
    jmp am_chk_derby__
am_chk_sf__:
    cmp ecx, 0x34
    jne am_chk_qf__
    add dword ptr [ebp + 0x28], 0x{SCORE_SF:X}
    jmp am_chk_derby__
am_chk_qf__:
    cmp ecx, 0x33
    jne am_chk_r16__
    add dword ptr [ebp + 0x28], 0x{SCORE_QF:X}
    jmp am_chk_derby__
am_chk_r16__:
    cmp ecx, 0x30
    jb am_chk_derby__
    cmp ecx, 0x32
    ja am_chk_derby__
    add dword ptr [ebp + 0x28], 0x{SCORE_R16:X}
am_chk_derby__:
    # Check real derby / rivalry table (mode + 0xed2a1c, count + 0xed337c)
    # using the same club-id normalization as fcn_0381e9c2 + fcn_03822d77.
    mov ecx, dword ptr [esi + 0x{OFF_DERBY_COUNT:X}]
    test ecx, ecx
    jz am_compare__
    cmp ecx, 0x{DERBY_MAX_SCAN:X}
    jbe am_d_cnt_ok__
    mov ecx, 0x{DERBY_MAX_SCAN:X}
am_d_cnt_ok__:
    mov dword ptr [ebp + 0x38], ecx
    mov ecx, dword ptr [eax + 0x{FX_HOME:X}]
    shr ecx, 0xe
    and ecx, 0x3fff
    jz am_compare__
    mov dword ptr [ebp + 0x30], ecx
    mov ecx, dword ptr [eax + 0x{FX_AWAY:X}]
    shr ecx, 0xe
    and ecx, 0x3fff
    jz am_compare__
    mov dword ptr [ebp + 0x34], ecx
    mov dword ptr [ebp + 0x3c], ebx
    xor ecx, ecx
am_derby_loop__:
    cmp ecx, dword ptr [ebp + 0x38]
    jae am_derby_done__
    lea edx, [esi + ecx*8 + 0x{OFF_DERBIES:X}]
    mov eax, dword ptr [edx]
    mov ebx, eax
    and ebx, 0x3ffff
    mov edx, dword ptr [edx + 4]
    and edx, 0x3ffff
    cmp ebx, dword ptr [ebp + 0x30]
    jne am_derby_swap__
    cmp edx, dword ptr [ebp + 0x34]
    je am_derby_hit__
am_derby_swap__:
    cmp ebx, dword ptr [ebp + 0x34]
    jne am_derby_next__
    cmp edx, dword ptr [ebp + 0x30]
    jne am_derby_next__
am_derby_hit__:
    shr eax, 0x1b
    and eax, 0xf
    test eax, eax
    jnz am_rival_hit__
    add dword ptr [ebp + 0x28], 0x{SCORE_DERBY:X}
    jmp am_derby_done__
am_rival_hit__:
    add dword ptr [ebp + 0x28], 0x{SCORE_RIVALRY:X}
    jmp am_derby_done__
am_derby_next__:
    inc ecx
    jmp am_derby_loop__
am_derby_done__:
    mov ebx, dword ptr [ebp + 0x3c]
am_compare__:
    mov eax, dword ptr [ebp + 0x28]
    cmp eax, dword ptr [ebp + 0x20]
    jbe am_next__
    mov dword ptr [ebp + 0x20], eax
    mov eax, dword ptr [ebp + 0x2c]
    mov dword ptr [ebp + 0x24], eax
am_next__:
    inc ebx
    jmp am_loop__
am_commit__:
    cmp dword ptr [ebp + 0x20], 0
    je am_leave__
    mov edx, dword ptr [ebp + 0x24]
    mov eax, [0x{MODE_OBJ:X}]
    mov edi, [eax + 0x34]
    test edi, edi
    jz am_leave__
    xor ebx, ebx
am_slot_loop__:
    mov eax, ebx
    imul eax, 0x{SLOT_STRIDE:X}
    add eax, 0x{SLOT_CFG:X}
    mov eax, [edi + eax]
    shr eax, 7
    cmp al, 0xff
    je am_slot_next__
    movzx ecx, al
    mov [esi + ecx*2 + 0x{AM_CHANNEL:X}], dx
am_slot_next__:
    inc ebx
    cmp ebx, 2
    jb am_slot_loop__
am_leave__:
    add esp, 0x40
am_replay__:
    popad
    call 0x{FCN_REPLAY:X}
    ret
am_dim__:
    .byte 0x1f, 0x1c, 0x1f, 0x1e, 0x1f, 0x1e, 0x1f, 0x1f, 0x1e, 0x1f, 0x1e, 0x1f
"""


def _asm_am():
    return ASM_AM.format(
        CAVE=CAVE, OFF_ENABLE=OFF_ENABLE, OFF_FLAGS=OFF_FLAGS,
        FLAG_WORLD_HEADLINE=FLAG_WORLD_HEADLINE,
        MODE_OBJ=MODE_OBJ,
        OFF_MODE_DATA=OFF_MODE_DATA, FCN_TODAY=FCN_TODAY, KEY_USER=KEY_USER,
        FCN_LOOKUP=FCN_LOOKUP, FCN_REPLAY=FCN_REPLAY,
        AM_CHANNEL=AM_CHANNEL, SLOT_CFG=SLOT_CFG, SLOT_STRIDE=SLOT_STRIDE,
        FIXTURES=FIXTURES, FIXTURE_REC=FIXTURE_REC,
        OFF_FIXTURES=OFF_FIXTURES, FX_OWN=FX_OWN, FX_COMP=FX_COMP,
        FX_ROUND=FX_ROUND, FX_DATE=FX_DATE, FX_HOME=FX_HOME, FX_AWAY=FX_AWAY,
        PLAYED_BIT=PLAYED_BIT,
        OFF_DERBIES=OFF_DERBIES, OFF_DERBY_COUNT=OFF_DERBY_COUNT,
        DERBY_MAX_SCAN=DERBY_MAX_SCAN,
        SCORE_BASE=SCORE_BASE, SCORE_R16=SCORE_R16, SCORE_QF=SCORE_QF,
        SCORE_SF=SCORE_SF, SCORE_FINAL=SCORE_FINAL,
        SCORE_RIVALRY=SCORE_RIVALRY, SCORE_DERBY=SCORE_DERBY)


def _asm():
    return ASM.format(
        CAVE=CAVE, OFF_ENABLE=OFF_ENABLE, OFF_THRESHOLD=OFF_THRESHOLD,
        OFF_DIGEST_MAX=OFF_DIGEST_MAX, OFF_FLAGS=OFF_FLAGS,
        OFF_MAX_BIDS=OFF_MAX_BIDS, OFF_MAX_BUZZ=OFF_MAX_BUZZ,
        OFF_MAX_WATCH=OFF_MAX_WATCH, OFF_MAX_STARS=OFF_MAX_STARS,
        OFF_MAX_SIGNINGS=OFF_MAX_SIGNINGS, OFF_MAX_SURGE=OFF_MAX_SURGE,
        OFF_MAX_BREAK=OFF_MAX_BREAK, OFF_DIGEST_DAYS=OFF_DIGEST_DAYS,
        OFF_RESERVE_SLOTS=OFF_RESERVE_SLOTS, OFF_STAR_MIN_OVR=OFF_STAR_MIN_OVR,
        OFF_BOOST_WINDOW=OFF_BOOST_WINDOW, OFF_BOOST_DEADLINE=OFF_BOOST_DEADLINE,
        FLAG_DECISIVE_FIX=FLAG_DECISIVE_FIX, FLAG_LEADER_CARD=FLAG_LEADER_CARD,
        FLAG_SIGNINGS=FLAG_SIGNINGS, FLAG_STAFF_DAILY=FLAG_STAFF_DAILY,
        FLAG_DEADLINE_DAY=FLAG_DEADLINE_DAY, FLAG_RUMOR_QUEUE=FLAG_RUMOR_QUEUE,
        FLAG_RANKING_CARD=FLAG_RANKING_CARD,
        FLAG_TRANSFER_BIDS=FLAG_TRANSFER_BIDS, FLAG_MARKET_BUZZ=FLAG_MARKET_BUZZ,
        FLAG_DEPART_WATCH=FLAG_DEPART_WATCH, FLAG_PLAYER_SURGE=FLAG_PLAYER_SURGE,
        FLAG_BREAKOUT_WATCH=FLAG_BREAKOUT_WATCH, FLAG_RISING_STAR=FLAG_RISING_STAR,
        FLAG_TRANSFER_BOOST=FLAG_TRANSFER_BOOST,
        FCN_PLAYER_PTR=FCN_PLAYER_PTR, OFF_PLAYER_OVR=OFF_PLAYER_OVR,
        KIND_FREE=KIND_FREE,
        KIND_BID=KIND_BID, KIND_BUZZ=KIND_BUZZ, KIND_WATCH=KIND_WATCH,
        KIND_SURGE=KIND_SURGE, KIND_BREAK=KIND_BREAK, KIND_STAR=KIND_STAR,
        GROWTH_ARG5=GROWTH_ARG5, GROWTH_ARG6=GROWTH_ARG6, GROWTH_ARG7=GROWTH_ARG7,
        MODE_OBJ=MODE_OBJ, OFF_MODE_DATA=OFF_MODE_DATA,
        MODE_KIND_ML=MODE_KIND_ML, MODE_KIND_BL=MODE_KIND_BL,
        KIND_WINDOW=KIND_WINDOW, OFF_SKIP_FLAG=OFF_SKIP_FLAG,
        WINDOW_ARG1=WINDOW_ARG1, WINDOW_ARG4=WINDOW_ARG4,
        WINDOW_ARG5=WINDOW_ARG5, WINDOW_ARG6=WINDOW_ARG6,
        WINDOW_ARG7=WINDOW_ARG7,
        KIND_STAFF=KIND_STAFF,
        STAFF_ARG1=STAFF_ARG1, STAFF_ARG5=STAFF_ARG5,
        STAFF_ARG6=STAFF_ARG6, STAFF_ARG7=STAFF_ARG7,
        FCN_MODEINFO=FCN_MODEINFO,
        FCN_MODEKIND=FCN_MODEKIND, FCN_TODAY=FCN_TODAY,
        OFF_EVENT_DAY=OFF_EVENT_DAY, EVENT31=EVENT31,
        FCN_EVENT_ON_DAY=FCN_EVENT_ON_DAY, KEY_USER=KEY_USER,
        OFF_ROWS=OFF_ROWS, OFF_REF=OFF_REF, KIND_RANK=KIND_RANK,
        KIND_LEADER=KIND_LEADER, KIND_DEAL=KIND_DEAL,
        OFF_DEALS=OFF_DEALS, DEAL_REC=DEAL_REC, DEAL_COUNT=DEAL_COUNT,
        OFF_DEAL_PAIR_LO=OFF_DEAL_PAIR_LO, OFF_DEAL_PAIR_HI=OFF_DEAL_PAIR_HI,
        OFF_DEAL_BUYER=OFF_DEAL_BUYER, OFF_DEAL_STEP=OFF_DEAL_STEP,
        DEAL_ARG5=DEAL_ARG5, DEAL_ARG6=DEAL_ARG6,
        USER_PAIR_LO=USER_PAIR_LO, USER_PAIR_HI=USER_PAIR_HI,
        OFF_QUEUE_COUNT=OFF_QUEUE_COUNT, OFF_RUMOR_FLAG=OFF_RUMOR_FLAG, OFF_NEWS_SELF=OFF_NEWS_SELF, POST_ARG4=POST_ARG4,
        POST_ARG10=POST_ARG10, POST_ARG14=POST_ARG14,
        POST_ARG18=POST_ARG18, POST_ARG1C=POST_ARG1C,
        FCN_LOOKUP=FCN_LOOKUP, FCN_CLUB_RANK=FCN_CLUB_RANK,
        FCN_HAS_KIND=FCN_HAS_KIND, FCN_POST=FCN_POST,
        FCN_REPLAY=FCN_REPLAY, FCN_RUMOR_STEP=FCN_RUMOR_STEP,
        KIND_STORY=KIND_STORY, OFF_COMP=OFF_COMP, COMP_REC=COMP_REC,
        OFF_COMP_COUNT=OFF_COMP_COUNT, OFF_COMP_ALT=OFF_COMP_ALT,
        OFF_FIXTURES=OFF_FIXTURES, FIXTURE_REC=FIXTURE_REC,
        FIXTURES=FIXTURES, ROUND_DECISIVE=ROUND_DECISIVE,
        OFF_NEWS=OFF_NEWS, NEWS_REC=NEWS_REC, NEWS_SLOTS=NEWS_SLOTS,
        POST_A_ARG4=POST_A_ARG4, POST_A_ARG18=POST_A_ARG18,
        POST_A_ARG1C=POST_A_ARG1C, FCN_COMP_VALID=FCN_COMP_VALID,
        FCN_CLUB_REC=FCN_CLUB_REC, FCN_NORM_ID=FCN_NORM_ID,
        KIND_DAY16=KIND_DAY16, KIND_DAY17=KIND_DAY17, KIND_DAY18=KIND_DAY18,
        OFF_CAL=OFF_CAL, CAL_STRIDE=CAL_STRIDE, CAL_COUNT=CAL_COUNT,
        CAL_SLOTS=CAL_SLOTS, CAL_DAY_MAX=CAL_DAY_MAX,
        KEY_DIGEST=KEY_DIGEST, DIGEST_ARG1=DIGEST_ARG1,
        DIGEST_ARG6=DIGEST_ARG6, DIGEST_ARG7=DIGEST_ARG7,
        DIGEST_MAX=DIGEST_MAX, FCN_MATCH_REC=FCN_MATCH_REC,
        FCN_MEMBER=FCN_MEMBER, PLAYED_BIT=PLAYED_BIT)


def assemble(text=None, addr=None):
    if text is None:
        text = _asm_s1_main()
    if addr is None:
        addr = S1_ADDR
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    ks.syntax = _SYNTAX_INTEL
    addr, _ = ks.asm(text, addr=addr)
    return bytes(addr)


def _build_split_segments():
    s1 = _asm()
    s1_main_src, s1_tail_src = s1.split("check_reserve__:", 1)
    s1_tail_src = "check_reserve__:\n" + s1_tail_src
    b_s1_tail = assemble(s1_tail_src, S1_TAIL_ADDR)
    b_cr = assemble(s1_tail_src.split("calc_boost__:", 1)[0], S1_TAIL_ADDR)
    cb_addr = S1_TAIL_ADDR + len(b_cr)
    s1_main_fixed = (s1_main_src
                     .replace("call check_reserve__", f"call 0x{S1_TAIL_ADDR:X}")
                     .replace("call calc_boost__", f"call 0x{cb_addr:X}"))
    b_s1_main = assemble(s1_main_fixed, S1_ADDR)

    s2 = _asm_am()
    s2_main_src, s2_tail_src = s2.split("am_pack__:", 1)
    s2_tail_src = "am_pack__:\n" + s2_tail_src
    b_s2_tail = assemble(s2_tail_src, S2_TAIL_ADDR)

    def _lbl(lbl):
        suf = assemble(f"{lbl}:\n" + s2_tail_src.split(f"{lbl}:", 1)[1], S2_TAIL_ADDR)
        return S2_TAIL_ADDR + len(b_s2_tail) - len(suf)

    am_pack = S2_TAIL_ADDR
    am_leave = _lbl("am_leave__")
    am_replay = _lbl("am_replay__")
    am_dim = _lbl("am_dim__")
    s2_main_fixed = s2_main_src
    for lbl, val in (("am_leave__", am_leave), ("am_replay__", am_replay),
                     ("am_pack__", am_pack), ("am_dim__", am_dim)):
        s2_main_fixed = s2_main_fixed.replace(lbl, f"0x{val:X}")
    s2_main_fixed += f"\n    jmp 0x{am_pack:X}\n"
    b_s2_main = assemble(s2_main_fixed, AM_ADDR)

    return b_s1_main, b_s1_tail, b_s2_main, b_s2_tail, s1_main_fixed


S1_MAIN_BYTES, S1_TAIL_BYTES, S2_MAIN_BYTES, S2_TAIL_BYTES, _S1_MAIN_SRC = _build_split_segments()
S1_LEN = len(S1_MAIN_BYTES)
S1_TAIL_LEN = len(S1_TAIL_BYTES)
S2_LEN = len(S2_MAIN_BYTES)
S2_TAIL_LEN = len(S2_TAIL_BYTES)
SITE1_LEN = S1_LEN + S1_TAIL_LEN


def _asm_s1_main():
    return _S1_MAIN_SRC


def build_code():
    return S1_MAIN_BYTES + S1_TAIL_BYTES + S2_MAIN_BYTES + S2_TAIL_BYTES


def segments(cfg=None):
    if cfg is None:
        cfg = config_image()
    return [
        (CAVE, cfg, "news config"),
        (S1_ADDR, S1_MAIN_BYTES, "news block 1a"),
        (S1_TAIL_ADDR, S1_TAIL_BYTES, "news block 1b"),
        (AM_ADDR, S2_MAIN_BYTES, "news block 2a"),
        (S2_TAIL_ADDR, S2_TAIL_BYTES, "news block 2b"),
    ]


# the exact bytes the module writes; the tests and MLNews.lua compare
CODE_HEX = build_code().hex()


# -------------------------------------------------------------- reference --
def should_arm(enable, ml_kind, event31_fires, place, ref,
               threshold, has_kind):
    """The cave's movement decision, in Python: True -> post at the top.

    batch I lifted the first-of-month gate; batch J splits the arm in
    two: a gap of at least THRESHOLD posts the movement card here (and
    the cave stores the place back into the reference, the write
    vanilla's event-31 armer performs); a smaller gap posts the
    standing card instead through `should_arm_standing`.  A reference
    of 0 behaves like ref = place -- the cave initializes it with the
    place first, so the first run's gap is zero.
    """
    if not enable:
        return False
    if ml_kind != MODE_KIND_ML:
        return False
    if event31_fires:
        return False
    if place <= 0 or place > 0x28A:
        return False
    if ref == 0:
        ref = place
    if abs(place - ref) < threshold:
        return False
    if has_kind:
        return False
    return True


def should_arm_standing(enable, ml_kind, event31_fires, place, ref,
                        threshold, has_kind):
    """The cave's standing card, in Python: True -> post at the end.

    The backfill runs on every path that leaves the frame: same gates
    as the movement card, but for a gap below THRESHOLD (a reference
    of 0 has already been initialized with the place, so its gap reads
    0).  The record is the same vanilla record; the reader renders the
    live gap -- unchanged, one up, one down -- from state.
    """
    if not enable:
        return False
    if ml_kind != MODE_KIND_ML:
        return False
    if event31_fires:
        return False
    if place <= 0 or place > 0x28A:
        return False
    if ref == 0:
        ref = place
    if abs(place - ref) >= threshold:
        return False
    if has_kind:
        return False
    return True


def should_arm_digest(enable, mode_kind, skip_flag, day_counter,
                      fixture_ids, fixtures, comp, member_ok,
                      pending):
    """The batch-I matchday decision, in Python: True -> post.

    `fixture_ids` are yesterday's calendar slots (the ids vanilla's
    day_end walk would see one day earlier); `fixtures` maps a fixture
    id to its (comp_id, round, played) triple; `comp` is the
    competition record's (cls, host, flag214) triple; `member_ok` is
    the fcn_0385d79a result for either lookup; `pending` is a set of
    (kind, subject) already in the table. The gates mirror the cave:
    skip flag clear, a season day to walk back from, a played fixture
    of a stage-0x33/34/35 round in a competition passing day_end's
    three tests, the member check, and no equal kind+subject pending.
    """
    if not enable:
        return False
    if mode_kind not in (MODE_KIND_ML, MODE_KIND_BL):
        return False
    if skip_flag:
        return False
    if not day_counter or day_counter - 1 >= CAL_DAY_MAX:
        return False
    for fid in fixture_ids:
        if fid == -1:
            break
        if fid not in fixtures:
            continue
        cid, rnd, played = fixtures[fid]
        if not played:
            continue
        if cid == 0xFFFF:
            continue
        stage = rnd & 0xFFF
        if stage not in (0x33, 0x34, 0x35):
            continue
        kind = {0x33: KIND_DAY16, 0x34: KIND_DAY17, 0x35: KIND_DAY18}[stage]
        cls, host, flag214 = comp
        if cls != 3 or host != -1 or (flag214 & 0x1F80000) == 0x80000:
            continue
        if not member_ok:
            continue
        if (kind, cid) in pending:
            continue
        return True
    return False


def should_arm_story(enable, comp_id, host_grade, valid, flag, already_armed,
                     fixtures, today):
    """The batch-A decision, in Python: True -> post the kind-0x19 record.

    `fixtures` is the list of (comp_id, round, packed_date) this
    competition owns; the cave scans the whole pool instead, but the
    gates are the same ones fcn_0360a350 applies: the competition is
    never one of the four vanilla leaves unnamed, its host club (if any)
    has grade 5, the competition counts, its flag is 1, no 0x19 record
    for this subject is pending, and at least one decisive fixture of
    this competition still lies after today.
    """
    if not enable:
        return False
    if comp_id in EXCLUDED:
        return False
    if host_grade is not None and host_grade != HOST_GRADE:
        return False
    if not valid:
        return False
    if flag != 1:
        return False
    if already_armed:
        return False
    return any(c == comp_id and rnd == ROUND_DECISIVE and date > today
               for c, rnd, date in fixtures)


def score_am_fixture(rnd, home_dw, away_dw, derbies=()):
    """Score one played yesterday world match for After-match headline priority.

    Matches ASM_AM's exact weighting: classic derby > rivalry > final >
    semi-final > quarter-final > R16/late knockout > regular match.
    `derbies` is an iterable of (club_a, club_b, kind) where kind 0 = derby.
    """
    score = SCORE_BASE
    stage = rnd & 0xFFF
    if stage == 0x35:
        score += SCORE_FINAL
    elif stage == 0x34:
        score += SCORE_SF
    elif stage == 0x33:
        score += SCORE_QF
    elif 0x30 <= stage <= 0x32:
        score += SCORE_R16
    hid = (home_dw >> 14) & 0x3FFF
    aid = (away_dw >> 14) & 0x3FFF
    if hid and aid and derbies:
        for a, b, kind in derbies[:DERBY_MAX_SCAN]:
            a &= 0x3FFFF
            b &= 0x3FFFF
            if (hid == a and aid == b) or (hid == b and aid == a):
                score += SCORE_DERBY if (kind & 0xF) == 0 else SCORE_RIVALRY
                break
    return score


def should_am_fill(enable, channel, fixtures, today, user_id, derbies=(),
                   world_headline=True):
    """The block-2 decision, in Python: which fixture id to write (or None).

    `fixtures` is the list of (own, comp, round, packed_date, home, away)
    for the whole pool; the cave scans all 9000 the same way and picks the
    highest-scoring match (classic derby > rivalry > final > semi-final >
    quarter-final > R16 > regular match). Earlier slot breaks ties.
    """
    if not enable or not world_headline:
        return None
    if channel != 0xFFFF:
        return None
    yesterday = _day_before(today)
    best_score, best_own = 0, None
    for own, comp, rnd, date, home, away in fixtures:
        if own == 0xFFFF:
            continue
        if not (rnd & PLAYED_BIT):
            continue
        if comp in EXCLUDED:
            continue
        if date != yesterday:
            continue
        if user_id is not None and user_id in (home & 0xFFFF, away & 0xFFFF):
            continue
        s = score_am_fixture(rnd, home, away, derbies=derbies)
        if s > best_score:
            best_score, best_own = s, own
    return best_own


def _day_before(packed):
    """packed date (year u16 | month u8<<16 | day u8<<24) minus one day."""
    year, month, day = packed & 0xFFFF, (packed >> 16) & 0xFF, packed >> 24
    day -= 1
    if day == 0:
        month -= 1
        if month == 0:
            month, year = 12, year - 1
        dim = (31, 29 if (year % 4 == 0 and (year % 100 != 0 or
                                              year % 400 == 0)) else 28,
               31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[month - 1]
        day = dim
    return year | (month << 16) | (day << 24)


def should_retune_rumor_queue(enable, queue_count, rumor_flag):
    """The queue block's decision, in Python: clear the poster's once-bit.

    Only while the queue holds nothing pending (count 0) and only bit 0
    of mode+0xd604e8 -- bit 1 belongs to the training step and is never
    touched. ENABLE off, a non-empty queue or an already-clear bit all
    mean the cave writes nothing.
    """
    if not enable:
        return False
    if queue_count != 0:
        return False
    return bool(rumor_flag & 1)


def should_run_rumor_step(enable, queue_count):
    """The queue block's step call: run the game's rumor step now.

    Whenever ENABLE is on and the queue holds nothing pending, the cave
    calls the game's own wrapper fcn_036250cf after re-arming the bit --
    the same function the after-match day-end step calls -- so Growth's
    kind-0x32 rumor card and a fresh queue entry land that morning
    instead of whenever the poster next runs.  A pending queue, ENABLE
    off or a non-master-league day mean no call.
    """
    return bool(enable) and queue_count == 0


def should_arm_leader(enable, has_45):
    """Batch E's decision, in Python: arm the leader card once.

    The record is only the trigger -- the General board's readers name
    the live leader from mode state on every render -- so the cave arms
    it when it is missing and never touches it again. ENABLE off or the
    record already pending mean nothing is written.
    """
    if not enable:
        return False
    return not has_45


def should_arm_deal(enable, step, pair_lo, pair_hi, user_pair_lo,
                   user_pair_hi, pending_same_pair):
    """Batch F's decision, in Python: post one rival-signing record.

    Mirrors the two vanilla gates the cave can evaluate from the deal
    record alone: fcn_03652df0's pair returns (an empty pair when no
    user pair is configured, the configured pair never) and
    fcn_03655628's step values 1, 0x18 and 0x19 -- the ones whose
    fcn_03652df0 call posts kind 0x2c. `user_pair_lo/hi` are the values
    of the globals at USER_PAIR_LO/HI; a record with the same player
    pair already pending means this deal has been posted.
    """
    if not enable:
        return False
    if user_pair_hi == 0:
        if pair_hi == 0:
            return False
    elif (pair_lo & 0xffff) == (user_pair_lo & 0xffff) and \
            pair_hi == user_pair_hi:
        return False
    if step not in (1, 0x18, 0x19):
        return False
    return not pending_same_pair


def should_arm_window(enable, mode_kind, packed_date, skip_flag,
                      has_window):
    """Batch G's decision, in Python: post one deadline-day record.

    Mirrors the vanilla armer's gates the cave can evaluate from the
    mode state alone: Master League or Business League, the window's
    own last day (31 Jan / 31 Aug -- the packed date's month and day
    bytes, year | month << 16 | day << 24), the day's news skip flag
    at OFF_SKIP_FLAG clear, and no kind-0x36 record already pending.
    The board and the reader pick the record up from there.
    """
    if not enable:
        return False
    if mode_kind not in (MODE_KIND_ML, MODE_KIND_BL):
        return False
    if skip_flag:
        return False
    month = (packed_date >> 16) & 0xff
    day = (packed_date >> 24) & 0xff
    if month not in (1, 8) or day != 0x1F:
        return False
    return not has_window


def should_arm_staff(enable, mode_kind, skip_flag, has_staff):
    """Batch H's decision, in Python: post one daily staff record.

    Mirrors the writer's gates: Master League only (the reader
    fcn_0367c341 lives on that board alone, unlike the window card's
    two-board reader), the day's news skip flag at OFF_SKIP_FLAG
    clear, and no kind-0x27 record already pending.  Every day
    qualifies -- the record's own +0x1c date field keeps it on the
    day it was armed.
    """
    if not enable:
        return False
    if mode_kind != MODE_KIND_ML:
        return False
    if skip_flag:
        return False
    return not has_staff


# ------------------------------------------------------------------ build --
def config_image(enable=1, threshold=DEFAULT_THRESHOLD,
                 digest_max=DEFAULT_DIGEST_MAX, flags=DEFAULT_FLAGS,
                 max_bids=DEFAULT_MAX_BIDS, max_buzz=DEFAULT_MAX_BUZZ,
                 max_watch=DEFAULT_MAX_WATCH, max_stars=DEFAULT_MAX_STARS,
                 max_signings=DEFAULT_MAX_SIGNINGS, max_surge=DEFAULT_MAX_SURGE,
                 max_break=DEFAULT_MAX_BREAK, digest_days=DEFAULT_DIGEST_DAYS,
                 reserve_slots=DEFAULT_RESERVE_SLOTS,
                 star_min_ovr=DEFAULT_STAR_MIN_OVR,
                 boost_window=DEFAULT_BOOST_WINDOW,
                 boost_deadline=DEFAULT_BOOST_DEADLINE):
    vals = (enable, threshold, digest_max, flags,
            max_bids, max_buzz, max_watch, max_stars,
            max_signings, max_surge, max_break, digest_days,
            reserve_slots, star_min_ovr, boost_window, boost_deadline)
    return b"".join(int(v).to_bytes(4, "little") for v in vals)


def build_image(enable=1, threshold=DEFAULT_THRESHOLD,
                digest_max=DEFAULT_DIGEST_MAX, flags=DEFAULT_FLAGS,
                max_bids=DEFAULT_MAX_BIDS, max_buzz=DEFAULT_MAX_BUZZ,
                max_watch=DEFAULT_MAX_WATCH, max_stars=DEFAULT_MAX_STARS,
                max_signings=DEFAULT_MAX_SIGNINGS, max_surge=DEFAULT_MAX_SURGE,
                max_break=DEFAULT_MAX_BREAK, digest_days=DEFAULT_DIGEST_DAYS,
                reserve_slots=DEFAULT_RESERVE_SLOTS,
                star_min_ovr=DEFAULT_STAR_MIN_OVR,
                boost_window=DEFAULT_BOOST_WINDOW,
                boost_deadline=DEFAULT_BOOST_DEADLINE):
    return config_image(
        enable, threshold, digest_max, flags,
        max_bids, max_buzz, max_watch, max_stars,
        max_signings, max_surge, max_break, digest_days,
        reserve_slots, star_min_ovr, boost_window, boost_deadline
    ) + build_code()


def patched_site():
    rel = S1_ADDR - (SITE + PATCH_LEN)
    assert -2 ** 31 <= rel < 2 ** 31, "cave out of rel32 range of the site"
    return b"\xe8" + rel.to_bytes(4, "little", signed=True)


def patched_site2():
    rel = AM_ADDR - (SITE2 + PATCH_LEN)
    assert -2 ** 31 <= rel < 2 ** 31, "cave out of rel32 range of site2"
    return b"\xe8" + rel.to_bytes(4, "little", signed=True)


def cave_end():
    return S1_TAIL_ADDR + S1_TAIL_LEN


def main():
    print("config: ENABLE@+%#x THRESHOLD@+%#x (at %#x)"
          % (OFF_ENABLE, OFF_THRESHOLD, CAVE))
    for addr, data, label in segments():
        print("  %-14s %#x..%#x (%d B)" % (label, addr, addr + len(data), len(data)))
    assert CAVE + CODE_OFF <= S1_TAIL_ADDR
    assert S1_ADDR + S1_LEN <= S1_END, "S1_MAIN overflow"
    assert S1_TAIL_ADDR + S1_TAIL_LEN <= S1_TAIL_END, "S1_TAIL overflow"
    assert AM_ADDR + S2_LEN <= AM_END, "S2_MAIN overflow"
    assert S2_TAIL_ADDR + S2_TAIL_LEN <= S2_TAIL_END, "S2_TAIL overflow"
    print("site:  %#x  %s" % (SITE, SITE_BYTES.hex()))
    print("patch: %s" % patched_site().hex())
    print("site2: %#x  %s" % (SITE2, SITE2_BYTES.hex()))
    print("patch2: %s -> block2 @ %#x" % (patched_site2().hex(), AM_ADDR))
    code = build_code()
    print("code:  %d bytes" % len(code))
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        print("CODE_HEX:")
        for i in range(0, len(code), 64):
            print('    "%s" ..' % code[i:i + 64].hex())
        return
    print("hex:   %s" % code.hex())


import sys                                              # noqa: E402

if __name__ == "__main__":
    main()
