# PES 2017 Master League: developer guide

Use this guide to find **what the stock game does**. For **what the mods change**, their settings and install order, start with the [Sider guide](sider/README.md). Addresses refer to the repository's 32-bit `PES2017.exe`, not to every PES 2017 build.

## Find a subsystem

The section numbers used in code comments and older notes are unchanged. Jump to a section below for native addresses, layouts, worked examples and the limits of the evidence.

| Sections | Reference | Use it for |
|---|---|---|
| 1–2 | [Verification](#1-what-is-proven) · [Runtime layout](#2-the-frame-mode-data-records-random-numbers) | Mode selector, record layouts, RNG, career start and checks 7–11 |
| 3–5 | [Day loop](#3-how-a-day-is-processed) · [Calendar](#4-the-year-plan-calendar) · [Fixtures](#5-fixtures-and-match-days) | Day loop vs Skip Match, event dates, match-day links, scores and league pairing algorithm |
| 6 | [Money](#6-money-salary-fee-wage-bill) | Salary, transfer fee, popularity, wage bill, prize tables and yearly budget step |
| 7–9 | [Negotiations](#7-negotiations-of-the-users-club) · [Scouts](#8-scouts) · [AI transfers](#9-transfers-of-the-computer-clubs) | User negotiations and contract years, scouts, AI squad plans, candidate filters, offers and deal completion |
| 10–13 | [Strength](#10-team-strength) · [Roles](#11-team-roles) · [Growth and Team Spirit](#12-growth-team-spirit-youth-retirement) · [Save layout](#13-the-master-league-save-file) | Team strength and roles, Team Spirit (§12.1), growth (§12.2), contracts and willingness (§12.4), save container and packed players (§13) |
| 14–15 | [Open questions](#14-not-found-not-read) · [Investigation commands](#15-how-to-go-on) | Unresolved meanings, candidate routines and how to follow a call |
| A–G | [Day steps](#appendix-a-steps-of-a-day) · [Career classes](#appendix-b-classes-of-the-career-modes) · [January calendar](#appendix-c-the-year-for-a-league-with-a-january-season) · [Season kinds](#appendix-d-season-kind-by-league-id) · [Role table](#appendix-e-role-table) · [Event callers](#appendix-f-who-asks-for-each-event) · [20-team rounds](#appendix-g-rounds-of-a-league-of-20-teams) | Day steps, career classes, January calendar, season kinds, roles, event callers and a full 20-team schedule |

## What to verify before using an offset

- **Check the mode.** `0x026503e0` points to the mode object; its `+0x30` points to mode data. The selector is separate: mode numbers 19 and 40 map to kind 12 (Master League). A valid pointer alone does not identify a career.
- **Distinguish IDs from slots.** A match lookup checks the record's own number (`0xffff` marks a free slot). A competition ID is **not** its array position. Look up clubs using the appropriate table mode; indexed tables can contain holes. Sider's home/away team numbers are already decoded, unlike packed career club IDs.
- **Use the right date and score fields.** In memory `+0xc2cbb0` is a **u16 day index** and `+0xc2cbb2` a **u16 year**. A fixture stores year/month/day; check bit 14 of its flags before treating the score as a result. An unplayed fixture is not a 0–0 draw.
- **Keep disk and memory layouts separate.** The ranking block has a known offset relationship; it is not a file-wide conversion. Player records in the four [sample saves](ML%20saves/) are compressed in chunks. Work on copies and check container hashes.

## What “proven” means here

The [reference checks](#1-what-is-proven) compare native machine code under emulation with independent Python implementations: salary (3,000 cases, excluding awards/title bonuses), transfer fee (3,000), calendar events (8,928 day cases), two-leg league pairings (2–24 teams), and the AI rating window (club levels 0–9). Matching these outputs does **not** establish which inputs a live career supplies. The notes distinguish **read** (C/disassembly inspected), **inferred** (purpose deduced) and **located** (routine identified only) from tested behavior. The live evidence is narrower: MLCheck matched six checks at the expected addresses, and [one player’s displayed fee matched the formula](#6-money-salary-fee-wage-bill). Neither establishes a whole-career result.

From `pes database/exe/tools`, with `unicorn` and `capstone` installed:

```sh
python3 check_findings.py /path/to/PES2017.exe '../../EDIT00000000 (pes 2017 updated)'
python3 find.py show salary
python3 find.py callers 0x038ac66e
```

Start with the [function index and decompiler limits](README.md) before interpreting guessed C types or missing virtual calls. For a new finding, record the build, address, assumptions, and a case that distinguishes the proposed rule from the old one.


## 1 What is proven

| Check in `tools/check_findings.py` | Reimplemented in `tools/` | Native entry points |
|---|---|---|
| 7 Salary | `money.salary` | `038ac66e` |
| 8 Transfer fee | `money.fee` | `038ab832` |
| 9 Year plan | `yearplan.events` | `038b0b21` |
| 10 League fixtures | `fixtures.plan` | `03774725`, `037741b4` |
| 11 AI rating window | `clubai.LEVEL_MIN`, `LEVEL_MAX` | `0365d12d`, `0365d08d` |

How the proof works: `emu.py` runs the function's machine code. The functions it would
call to fetch a player, a ranking place or a random number are answered with chosen
values (`Game.replace`), so the arithmetic that runs is the game's. What this does
**not** prove: that the inputs I name (rating, ranking place, …) are what the game feeds
in during a career. That part is read, not run. Each check was also tried
against a wrong formula (one event dropped, one fee rule dropped, one salary off by
1, the seventh-round rule of the fixtures dropped, one level limit off by 1) and
failed as it should.

## 2 The frame: mode data, records, random numbers

Level: **read**.

### 2.1 Where the mode lives

| what | where | note |
|---|---|---|
| mode object | pointer at `0x026503e0` (`mode_object`, `fcn_0381c0e5`, 3,003 callers) | `+0x30` = pointer to the **mode data**, one block of more than 15 MB |
| menu / mode selector | pointer at `0x0264f3e8` (`fcn_03808865`) | `+0x20` = number of the running mode, 0 to 69 |
| mode kind | `mode_kind` (`fcn_038093f1`): table `0x0251d408[mode number]` | **11 = League, 12 = Master League, 13 = Become a Legend**; the other values are the other modes |

Mode numbers 19 and 40 give kind 12; 18 and 39 give 11; 20 and 41 give 13. That 12 is
Master League is concluded from the code: the kind-12 branches are the ones that run
negotiations, scouts and club accounts, and kind 13 reads one player id at
`+0xe4a528` (the Become a Legend player).

### 2.2 The mode data (offsets from the pointer at `+0x30`)

| offset | size | what |
|---|---|---|
| `0x552e80` | 300 × `0x224` | competition records; count at `0x5fece8`; empty record at `0x5fe840` |
| `0x5fe320` | | empty team record (returned when a team id is not found) |
| `0x6f154c` | 9,000 × `0x24c` | match records (every fixture of the season) |
| `0xbfd52c` | 365 × `0x214` | **calendar**: one record per day of the year (section 4) |
| `0xc2cbb0` | u16 | today, as day number of the year, 0 to 364 |
| `0xc2cbb2` | u16 | the year (the first one comes from the set-up, section 2.5) |
| `0xcc84cc` | | club ranking: rows of `0x10` bytes, count at `+0x28a0`; `fcn_03138333(club)` returns the number stored for the club (taken to be its place) — the table, its build and its update: section 16 |
| `0xccb80c` | 851 × `0x118` | squad plan of each club (section 9); count at `0xd06434` |
| `0xd06438` | 70 × `0x1dc` | **deal records** of the user's club (section 7) |
| `0xd0f154` | 3 × `0x1e4` | three search slots with 16 results each; taken to be the scouts (section 8) |
| `0xdcb68c` | date | the first day of the career, written by the set-up (section 2.5); compared with today in many steps (what for ?) |
| `0xddce6d` | byte | when set, most Master League steps of the day are skipped (meaning ?) |
| `0xddcf02` | u16 | **seed of the mode's random numbers** |
| `0xddcf04` | u32 | when not 0, the transfer and report steps are skipped (meaning ?) |
| `0xdddef0` … `0xddf74c` | | club accounts; `0xddf74c` low 24 bits = a money figure set each day from `fcn_03878855`. Also `fcn_031538bf`'s base: the news records sit at its `+0x6c640`, see section 17 |
| `0xe4a528` | id | the Become a Legend player |
| `0xe4a530` | 200 × `0x24` | **news records**: kind u32 at `+0`, `0xff` = free; one poster writes them (`fcn_031538bf`), one builder per screen reads them (section 17) |
| `0xe4c150` | u32 | the place the ranking news compares against, stored by the event-31 armer `fcn_03676016` (section 17) |
| `0xed3620` | | empty player record |

A date is four bytes: year (u16), month, day. `today` (`fcn_038ae451`) builds it from
the day number with the month table at `0x0216bb60` (12 rows: month, first day number,
last day number; February has 28 days, there is no leap day).

### 2.3 Records

Look-up functions:

| function | returns |
|---|---|
| `player_record` (`fcn_03822835(id, id2)`, 502 callers) | player record; a player id is two numbers |
| `team_record` (`fcn_03822969(id)`, 500 callers) | team record; a team id has 14 low bits and a high part |
| `competition_record` (`fcn_03822ab9(id)`, 403 callers) | competition record |
| `match_record` (`fcn_03822b3f(number)`, 183 callers) | match record |
| `player_value` (`fcn_038278b0(field, out)`, 302 callers) | one of 98 packed fields of a player |

Fields seen in use (offsets inside the record; "?" = meaning not established):

| record | offset | what |
|---|---|---|
| player | `+0x2c`, `+0x30` | the id pair |
| player | `+0xb4` bits 0-3 | status: 0 for a normal player; 1 and 2 lead to the deal types 6 and 5 (taken to be players without a contract); 3 and 4 stop a deal; 6 is shut out of the pool (section 9) |
| player | `+0xb4` bits 4-5 | "in a deal" (bit 5 is set when a computer club picks the player) |
| player | `+0xb4` bits 6-10 | years at the club (`fcn_0364c9f7`; cleared by a transfer) |
| player | `+0xb4` bits 11-22 | **a number 0 to 4095, called `x` below**: it raises salary and fee. Meaning ? (candidates: fame, popularity) |
| player | `+0xb8` bits 26-27 | level of the team role, 0 to 3 |
| player | `+0xb8` bit 28 | a mark, called "own" bit below: players with it are left out of the wage bill, and it changes the fee (section 6.2). **Taken to be "on loan"**: the loan kind of `do_transfer` sets it, the return clears it, and the pool of section 9.5 leaves such players out |
| player | `+0xb8` bits 29, 30 | marks set by the squad planning of computer clubs: players the club lets go (section 9) |
| player | `+0xd0` | team id |
| player | `+0xdc` | day of the last transfer |
| player | `+0xc4` | team role, one byte (section 11) |
| player | `+0xcc` | **salary** (the wage bill sums it; the fee starts from it) |
| team | `+0x4a` | name |
| team | `+0xf8` | squad: 8 bytes (id pair) per player |
| team | `+0x328` bits 9-15 | number of players in the squad |
| team | `+0x514`, `+0x518`, `+0x51c` | **the three rivals** of the club (`fcn_035f5c69(record, n, &out)`: `n` 0 to 2, `n` 3 and more give `+0x514`; `fcn_03857dfb` asks it for two clubs and compares the ids shifted right 14). `0xffffffff` is "none": in the two saves of `ML saves/` every club record holds three of them |
| competition | `+0x21c` bits 30-31 | number of legs; more fields in section 5.1 |

Player fields used by the money and negotiation code (`player_value`): field `0x2b` =
age (the code tests it against 36, 37 and 45), field `0x20` ?, field `0x2e` ? (0 to 7). The numbering is the game's own, not that of the edit
file, so `output/edit_fields.tsv` does not name them.

### 2.4 Random numbers

`mode_random` (`fcn_03855998(&n)`, 141 callers) returns a number from 0 to n-1:

```
seed = u16 at mode data + 0xddcf02
srand(seed)
r    = (rand() * rand()) mod n            # the result
seed = ((r + 1) * n + seed) mod 65535     # stored back
```

Every chance in the mode goes through this one function and one 16-bit seed that is
part of the mode data. So the same save, continued the same way, draws the same
numbers. (Read; whether the seed is saved with the career is not checked.)

The 141 callers are a map of where chance enters the mode; the large ones are listed
in appendix A.

### 2.5 The year of a new career

The set-up of a new career (`career_setup`, `fcn_035f445b`; the same function for League
mode, Master League and Become a Legend, mode kinds 11, 12, 13) writes the year as a
constant, and the function it calls for the contracts (`career_contracts`,
`fcn_036651d4`) does the same. In the 1.04 exe the constant is **2024**; in 1.05 it
is **2016**. Eight instructions hold it (the table is 1.04's):

| address | instruction | what |
|---|---|---|
| `0x035f44b4` | `mov eax, 2024`, then stored as the year at `+0xc2cbb2` | year of the first day |
| `0x035f452e` | `mov [mode + 0xdcb68c], 1 January 2024` | first day, season from January |
| `0x035f458f` | `mov [mode + 0xdcb68c], 1 July 2024` | first day, season from July |
| `0x036653b3` | `lea ecx, [ebx + 2024]`, then 31 August of it | contract end, season from July (`ebx` = years) |
| `0x036653bf` | `mov [player + 0xd8], 1 July 2024` | contract start, season from July |
| `0x036653f2` | `lea ecx, [ebx + 2025]`, then 31 January of it | contract end, season from January |
| `0x036653fa` | `lea ecx, [ebx + 2024]` | the same, when the flag at `[ebp-0xa4c]` is set |
| `0x0366540c` | `mov [player + 0xd8], 1 January 2024` | contract start, season from January |

The 1.05 exe holds the same eight instructions with **2016** (and 2017 at
`0x036653f2`); at `0x035f458f` its two bytes after the year are `08 01`, so a new
career of a July season starts on **1 August 2016** there, while the contract start at
`0x036653bf` stays 1 July. `sider/MLYear.lua` accepts both builds and writes only the
two year bytes, so the month and day of the build stay as they are.

`sider/MLYear.lua` writes another year into these eight (`sider/test_year.py` runs the
eight instructions after the change). The eight were found by a search of the whole code
for the number 2024 and 2025 as a value or as the year of a date; every other hit is an
offset into a record or a jump distance.

The exe still holds **2016** (and 2017) at other places, so 2024 is taken to be a change
made to the exe before it came here, and these were left out of it. `MLYear.lua` leaves
them as they are too, so a career behaves as it does now, in another year:

- `0x036655f1`, `0x03665616`: the date 1 January or 1 August 2016, given to
  `fcn_0388b857`, which writes a date at player `+0xdc`: 1 July or 1 January of the
  year after, so 2017. It is taken to be the end of a loan the set-up makes:
  `fcn_036df464` looks for players with the loan mark (bit 28 of `+0xb8`) whose date is
  today. Three more functions give the date to `fcn_03135cea`, taken to be the days
  between two dates (`fcn_0389ec18`, `fcn_038a2b31`, `fcn_03649f1f`). What a date years
  back does to them is not worked out.
- `0x03665455`: contract end 31 August 2017 (31 January 2018) for the Become a Legend
  player.
- `0x03637c9c` (`fcn_03637bf2`, Master League, season from July): 1 July 2016 at `+0x18`
  of the 72 records at `0xd62a90` (meaning ?). The two saves hold 32 and 31 dates in 2016.
- `fcn_036cc580`: gives a date and 1 July 2016, then 1 January 2016, to `fcn_03121acc`
  (not read).
- "Is the year 2016?" in `fcn_035d8f79`, `fcn_0362579a`, `fcn_03629931`, `fcn_0363e8bb`,
  `fcn_036696e1`, `fcn_036960cc`, `fcn_036d0c58`, `fcn_03862262`, `fcn_0386285a`,
  `day_state` (`fcn_03877938`) and `fcn_038af05f`. Taken to be the exceptions of the
  first season; they were not read one by one. In a career that starts in 2024 or later
  none of them answers yes.
- `fcn_03635675` (called by the staff report at day end): in July a part of it runs only
  when the year minus 2017 is a multiple of four, so in 2017, 2021, 2025, 2029. What the
  part does is not read. It is the only place found where the year counts in fours.

What does not hang on the year: the age of a player is a 6-bit number in his record
(section 6.5), there is no year of birth. The date of a day (`date_of_day`,
`fcn_038ae3cc`) is the year and the month table; there is no leap day.

## 3 How a day is processed

Level: **read** for the frame; the steps themselves are **located** or **inferred**.

Four task classes (names from the exe's own type records) drive the career day:

| class | worker | body |
|---|---|---|
| `process::CmnUpdateDayBegin` | `process::UpdateDayBeginThread` | `day_begin` `fcn_0360a350` (531 lines) |
| `process::CmnUpdateDayEnd` | `process::UpdateDayEndThread` | `day_loop` `fcn_0360dbf0` → `day_end` `fcn_0360bf0c` (1,032 lines) |
| `process::CmnUpdatePreMatch` | | `fcn_03611910` → `fcn_03611277` (the matches of the day), then "skip" or "proceed" |
| `process::CmnUpdatePostMatch` | `process::UpdatePostMatchThread` | `fcn_03611162` → `fcn_036101d9` |
| `process::CmnUpdateSeasonEnd` | | `fcn_035feb08` (not read) |

The day-end worker also advances the days on which the user has nothing to do:

```
day_end()
while not day_loop_stop():        # fcn_0360b713: stops when day_state() == 2
    day_begin()                   # the next day
    after_matches_1()             # fcn_03611277
    after_matches_2()             # fcn_036101d9
    day_end()
```

`day_state` (`fcn_03877938`, 525 lines, 17 callers) is asked by almost every step. The
value 2 stops the loop, so it means "the user has to act today"; 0 and 1 are in
section 3.1. What makes a day a 2 is read in part only (a switch over 49 kinds of entry
of the day; in Master League also the state of the 70 squad players and four kinds of
news).

Each step is an object that is created, run once and freed. The steps that run only in
Master League (kind 12), in the order of the code:

**Day begin** (`fcn_0360a350`):

1. Each of the 70 deal records whose state is not 3 or 4 gets a new number from 1
   to 100 (`+0x1d4`); taken to be the record's chance number for the day.
2. On event 48 a byte (`+0xddce81`) is cleared. On event 1 (first day of the
   season): the year plan is written (`fcn_035d8b2e`, section 4) and `fcn_036336b0`
   runs.
3. `fcn_03640d19` (1,280 lines): the money step. It asks for events 3, 23, 25 and 49
   and uses the wage bill and team strength (not read). Then, for all modes,
   `fcn_0387585e(1)` when the test at `0x03671c55` says so (section 5).
4. On events 3 and 6 (a window opens): `fcn_0382e072`.
5. `fcn_03664a3d`; `negotiation_day_begin` (`fcn_0365c89a`) which on events 3 and 6
   runs the negotiation step once for all records; `fcn_03661f6b`; `fcn_036e20d2` (12.4);
   `fcn_036dfd10`; `fcn_03656fa5` (449 lines, uses random numbers, rating, salary,
   team strength); `fcn_0364b81c` (event 11).
6. On events 31 and 45: `fcn_03676016`.
7. `mode data + 0xddf74c` is set from `fcn_03878855`; `fcn_0362579a`; `fcn_036523fb`.

**Day end** (`fcn_0360bf0c`):

1. On events 5 and 8 (a window closes) a mark is set for the screens.
2. `fcn_036696e1` and `fcn_0362eb70` (events 41 to 44; they belong to the
   `process::SpecialTitle…` classes). Not read.
3. `fcn_03664d29` (event 9) → `fcn_0366365b` (769 lines; section 9.8).
4. `fcn_0365692c`, only when `day_state` is 2: for each deal record with state 2, 3
   or 12 that is not of kind `0x20`, thirteen numbers (26 to 38) are tried. Each has
   a chance in thousandths from `fcn_0365293e`, lowered by 150 (by 300 in April and
   October, by 1,000 in March and September); it passes if `rand(1000)` is not above
   the rest. What passes is collected and handed on (`fcn_03655628`, 203 lines, uses
   random numbers). What the 13 numbers stand for: not read.
5. `negotiation_day_end` (`fcn_0365cbbc`): on event 9 (a window day) the negotiation
   step runs (section 7). Then `fcn_036e2d84` (event 9) → `fcn_036e2557`.
6. `fcn_0365df66`, `fcn_036e1568`, `fcn_036e067a` (12.4), `fcn_0364c065`,
   `fcn_0366f4bb`.
7. `fcn_0366d620`, `fcn_03640686`, `scout_step` (`fcn_03652198`, section 8).
8. On event 8 (second window closes): `fcn_0385e248` builds a list for team **4971**
   and `move_players` (`fcn_0389734b`) runs on it. Team 4971 is the empty slot
   "The Old Boys" of the edit file. What is moved is not read.
9. `fcn_0363beba` (event 48, report), `fcn_03634561`.
10. On event 23 (last day of the season): the byte `+0xdd064d` is set and the
    season-end block follows (about 400 lines of the same function, not read; near
    its end the year plan is written again and `fcn_0387585e(1)` is called).

Appendix A lists every step with its size, the events it asks for and what it uses.

### 3.1 The two switches: "keep advancing" and "Skip Match"

Level: **read**. Nothing of this was seen in the game. `sider/MLSimToDate.lua` is built on it.

**The day end moves more than one day.** `day_end` asks `fcn_03879434` how many days to
go on: it walks the coming days and stops at the first whose `day_state` is not 0. So
0 = "nothing on this day" (the day is jumped over), 1 = "something to work off, no stop",
2 = "the user has to act". Then it sets the date (day number at `+0xc2cbb0`, 0 = 1 January;
the year at `+0xc2cbb2` goes up after day 364), and `fcn_038d5920` writes the user's match
of the new day into the match object (`[0x026503e0] + 0x34`, then `+0x537b8`: match id,
`0xffff` = none; competition at `+2`).

**The byte at mode data `+0xdcb6a0`: keep advancing.** Set to 1 in the main menu of
Master League (`fcn_031a502c`) and of Become a Legend (`fcn_03137118`) for menu item
`0xd`, which neither menu builder creates: the game's own way in is not there. 28
functions read it. While it is set:

- `day_loop_stop` (`fcn_0360b713`) answers with `fcn_0387a831` instead of `day_state`;
- `day_end` calls `fcn_0387a831` itself at its end, so the byte is normally 0 again
  before `day_loop_stop` asks, and that day goes the normal way;
- `fcn_0387a831` clears the byte and answers 1: on a day without a match of the user
  (or one of competition `0x38`) if event 23, 6, 3, 5 or 8 is on the day (last day of the
  season, a transfer window opens or closes); on a match day for certain kinds of
  competition (`fcn_0345e2ea` gives 0, 6, `0x1d`, `0x22`, `0x35`; a list at `0x0216adf8`
  and ids 7 and 14), for one of the three rival clubs (`fcn_03857dfb`), in some
  competitions if the user's team strength is not more than 5 above the opponent's
  (`fcn_03865b0a`), and by a table of club pairs (`fcn_0381e9c2`). Taken to be "an
  important match"; not worked out further;
- the pre-match step (`fcn_03611910`) and `CmnMatchInit` (`fcn_035fe39e`) answer "skip",
  the day-begin task opens a loading screen (`fcn_033f027e`) and about 19 report checks
  leave out their screen.

**The byte at `+0xdcb61c`: Skip Match.** `CmnUpdateSkipMatch` (`fcn_035fe56d`) sets it
to 1; the step before the main menu (`fcn_03612ef7`) clears it when it answers
"mainmenu" (it answers "userskip", the next day without the menu, when `day_state` is
not 2). `fcn_03611277` first calls `fcn_03708fd5`, which simulates every match of the
day that is not played, **except a match of the user while this byte is 0**. A match
goes through `fcn_03708de9`, or through `fcn_037064f5` when `fcn_0385cd11` says that a
side cannot field seven players. So the first switch alone would pass a match of the
user unplayed; with both set the match goes the Skip Match way. Nine functions read the
byte and all but one only ask whether it is 0 (`fcn_03623a38` asks for 1, and only while
the first switch is off).

A day of the task chain and a day inside the loop of the day-end worker call the same
four functions in the same order: `day_begin`, `fcn_03611277`, `fcn_036101d9`, `day_end`.
The tasks add screens and, after a played match, `fcn_0360fcbc` (two bytes at
`+0xe4c1da`).

`after_matches_2` (`fcn_036101d9`) leaves out the bookkeeping of a played match when
either switch is set and, in Master League with a match of the user, raises event `0x10`
(Skip Match set), `0xf` and `0xe` (`fcn_038551f2`).

## 4 The year plan (calendar)

Level: **proven** for the dates; the meaning of each event is **read** or **inferred**
as marked.

### 4.1 The calendar record

`mode data + 0xbfd52c` holds 365 records of `0x214` bytes, one per day:

| offset | what |
|---|---|
| `+0x000` | up to 200 match numbers (i16) played that day; `-1` = empty |
| `+0x190` | number of matches (u16) |
| `+0x194` | 16 event slots of 8 bytes: event number (u16), a mark (i16), a date; at most 9 are written per day |

`event_on_date` (`fcn_038ae7ca(&event, &date)`, 66 callers) and `event_on_day`
(`fcn_038558cc(&event, &day number)`, 31 callers) answer "is this event on that day".
All timed rules of the mode hang on these two questions.

### 4.2 Where the events come from

One table in the exe, `0x0216bc20`, 169 rows of `0x14` bytes:

| offset | what |
|---|---|
| `+0x00` | month (u8) |
| `+0x02` | day (u16) |
| `+0x04` | event number |
| `+0x08` | 1 = only in the career modes (Master League, Become a Legend) |
| `+0x09` | 1 = not in Become a Legend |
| `+0x0c` | a number written with the event (meaning ?) |
| `+0x10` | kind of season: 0 = season from 1 July, 1 = season from 1 January, 3 = both |

On the first day of a season (event 1) `year_plan_write` (`fcn_035d8b2e`) walks from
today to day 364 and on from day 0, and for each day calls
`year_plan_day` (`fcn_038b0b21`), which picks the rows of that date:

- the row's season kind is 3 or equals the season kind of the user's league;
- Master League takes every row; Become a Legend takes rows with `+0x09` = 0; all
  other modes take rows with `+0x08` = 0;
- event 29 only if the byte at mode data `+0xdcb686` is set;
- events 32 to 39 (draws) not if mode data `+0xdc9d78` is `0x56` (and, outside the career
  modes, not if the byte at `+0xdc9cbc` is 2 or more);
- events 19 and 20 not in May and June of a year with `year mod 4 = 1`;
- event 48 not in February and September if the byte at `+0xddce71` is set.

The season kind comes from `season_kind` (`fcn_0385adf6`): a table of 92 league ids at
`0x021687d0` (appendix D). Kind 0 = the season runs from 1 July to 30 June; any other
kind = from 1 January to 31 December. Outside the three career modes the January
season is always used.

`python3 yearplan.py <exe> july` (or `january`) prints the year.

### 4.3 The Master League year, season from 1 July

Event 9 is on every day of July, August and January.

| date | event | what |
|---|---|---|
| 1.7. | 1 | first day of the season: the year plan is written |
| 1.7. | 3 | first transfer window opens |
| 26.7. | 45 | asked by fcn_03676016 (section 16) |
| 4.8. | 10 | asked by fcn_0364c065 and the staff report (not read) |
| 20.8. | 19 | taken to be a national team day (six a year) |
| 21.8. | 20 | the day after event 19 |
| 26.8. | 42 | title step of fcn_0362eb70 (process::SpecialTitleSetUEFA, not read) |
| 27.8. | 32 | draw day (process::ProcessCmnLotCheck) |
| 27.8. | 27 | asked by fcn_0366f4bb and news functions (not read) |
| 30.8. | 4 | day before the first window closes (the daily scout step is left out) |
| 31.8. | 5 | first transfer window closes; renewals: `fcn_036e067a` (12.4) |
| 1.9. | 30 | day after a window closes: computer clubs plan their squads (fcn_036602e5) |
| 21.9. | 19 | taken to be a national team day (six a year) |
| 22.9. | 20 | the day after event 19 |
| 25.9. | 48 | report step fcn_0363beba (writes a staff report; not read) |
| 26.10. | 19 | taken to be a national team day (six a year) |
| 27.10. | 20 | the day after event 19 |
| 7.11. | 11 | asked by fcn_0364b81c (not read) |
| 10.12. | 33 | draw day (process::ProcessCmnLotCheck) |
| 10.12. | 34 | draw day (process::ProcessCmnLotCheck) |
| 12.12. | 11 | asked by fcn_0364b81c (not read) |
| 28.12. | 44 | title step of fcn_0362eb70, fcn_036696e1 (not read) |
| 29.12. | 43 | title step of fcn_0362eb70, fcn_036696e1 (not read) |
| 29.12. | 31 | asked by fcn_03676016 (section 16) |
| 29.12. | 11 | asked by fcn_0364b81c (not read) |
| 30.12. | 28 | asked by fcn_0366f4bb and news functions (not read) |
| 31.12. | 12 | half-year step of fcn_036e1665 (section 12.4) |
| 31.12. | 24 | asked by fcn_03649f1f, 616 lines (taken to be the closing of the accounts) |
| 31.12. | 15 | half-year step of fcn_036e067a, fcn_036e1568 (section 12.4) |
| 31.12. | 22 | asked by fcn_0314910f only (not read) |
| 1.1. | 25 | money step fcn_03640d19; asked by process::ProcessCmnFinanceReportCheck |
| 1.1. | 6 | second transfer window opens |
| 8.1. | 41 | title step of fcn_0362eb70, fcn_036696e1 (process::SpecialTitle, not read) |
| 11.1. | 26 | asked by fcn_0366f4bb and news functions (not read) |
| 30.1. | 7 | day before the second window closes (the daily scout step is left out) |
| 31.1. | 8 | second transfer window closes; renewals: `fcn_036e067a` (12.4) |
| 1.2. | 30 | day after a window closes: computer clubs plan their squads (fcn_036602e5) |
| 6.3. | 17 | asked by fcn_036f5728 (not read) |
| 7.3. | 16 | asked by the staff report and a transfer news function (not read) |
| 15.3. | 19 | taken to be a national team day (six a year) |
| 16.3. | 20 | the day after event 19 |
| 19.3. | 35 | draw day (process::ProcessCmnLotCheck) |
| 19.3. | 36 | draw day (process::ProcessCmnLotCheck) |
| 16.4. | 37 | draw day (process::ProcessCmnLotCheck) |
| 16.4. | 38 | draw day (process::ProcessCmnLotCheck) |
| 9.5. | 11 | asked by fcn_0364b81c (not read) |
| 25.5. | 19 | taken to be a national team day (six a year) |
| 26.5. | 20 | the day after event 19 |
| 28.5. | 39 | draw day (process::ProcessCmnLotCheck) |
| 13.6. | 11 | asked by fcn_0364b81c (not read) |
| 22.6. | 19 | taken to be a national team day (six a year) |
| 23.6. | 20 | the day after event 19 |
| 25.6. | 48 | report step fcn_0363beba (writes a staff report; not read) |
| 28.6. | 11 | asked by fcn_0364b81c (not read) |
| 28.6. | 31 | asked by fcn_03676016 (section 16) |
| 28.6. | 49 | money step fcn_03640d19 |
| 30.6. | 14 | half-year step of fcn_036e1665 (section 12.4) |
| 30.6. | 24 | asked by fcn_03649f1f, 616 lines (taken to be the closing of the accounts) |
| 30.6. | 13 | half-year step of fcn_036e067a, fcn_036e1568 (section 12.4) |
| 30.6. | 23 | last day of the season: season-end processing |

For a league with a January season the two halves change places: the first window is
1 to 31 January, the second 1 July to 31 August, the season ends on 31 December
(`yearplan.py <exe> january`).

### 4.4 What the dates say

- **Two transfer windows**: 1 July to 31 August and 1 to 31 January (events 3-5 and
  6-8), with the daily step (event 9) on every day inside them.
- **1 September and 1 February** (event 30), and the first day of the season
  (event 1): the computer clubs plan their squads and choose players (section 9.2).
  The deals close on window days.
- **30 June and 31 December** (events 12 to 15, 24): half-year steps. The marking,
  execution and renewal of contracts are read here (section 12.4); the closing of
  the accounts (event 24) is located, not read.
- **Six dates with a day after** (events 19, 20), dropped in May and June every
  fourth year: taken to be the national team days.
- **Eight draw days** (events 32 to 39, asked by `process::ProcessCmnLotCheck`) and
  four title days (41 to 44).
- **25 June and 25 September** (event 48): a report step.

Appendix F lists, for each event, the functions that ask for it. That table is the
map from a date to the code that acts on it.

## 5 Fixtures and match days

Level: the pairing table of a league is **proven** (check 10); the rest is **read**
or **located** as marked. `tools/fixtures.py` holds the rule.

### 5.1 The records

| record | where (mode data) | size, count | fields seen |
|---|---|---|---|
| competition | `+0x552e80`, count at `+0x5fece8` | `0x224` bytes, up to 300 | `+0x00` id; `+0x5c` kind (1 league, 3 and 4 other creators, 2 and 5 nothing to create); `+0x60` list of its match days (up to 58 numbers); `+0x148` team list, 4 bytes per team; `+0x214` bits 19-24 number of match days; `+0x218` bit 8 "fixtures are to be made"; `+0x21c` bits 16-22 number of teams, bits 30-31 number of legs |
| match day | `+0x632e6c` | `0x208` bytes, up to 1,500 | `+0x204` bits 26-31: number of the round inside its competition |
| match | `+0x6f154c` | `0x24c` bytes, up to 9,000 | `+0x00` own number (`0xffff` = free); `+0x04` competition id; `+0x06` bits 0-11 round, bit 13 set, **bit 14 "has been played"**; `+0x08` the date (a date, section 2.2); `+0x0c` first team; `+0x10` second team; **`+0x14` goals of the first team, `+0x17` goals of the second** (`+0x15`, `+0x16`, `+0x18`, `+0x19` are 0 but for a few matches: extra time or penalties ?) |

The four fields in bold were read from two saves of `ML saves/` (the same career before
and after 76 days of it): of the 1,931 records with bit 14 set every one has goals of 0
to 5 (1-0 404 times, 0-1 341, 0-0 251) and a goal or an event list after `+0x1c`, and of
the records without it not one has a goal. **Every round of a cup is in the records from
the day the cup is made**, both teams in it: in the earlier save a cup of 77 matches has
all six of its rounds (16, 32, 16, 8, 4 and 1 match) and none of them played.

#### A number is not a place

The number in `+0x00` of a match record is the one the game asks a record by
(`match_record`, `fcn_03822b3f(number)`, 183 callers): it goes to
`mode + 0x6f154c + number * 0x24c` and takes that record when the number in its own
`+0x00` is the one it was given, and only when it is not does it go looking in a second
table at `+0xbfd52c` (`fcn_038225a7`, the same function without the fall-back of
answering record 0). In the later of the two saves all 7,211 records that are in use hold
their own place in `+0x00`, so in a career the number of a record is its place.

A competition is answered the other way about: `fcn_03822ab9(id)` walks the competition
table and compares the id in `+0x00` of every record (and answers `+0x5fe840`, a dummy,
when it finds none), because **the place of a competition record is not its id**. The ids
are the numbers of the game's own list of competitions — 2, 3, 5, 8, 9, 11, 12, 15, 16,
23, 52, 59, 400 to 404, 600 to 607, 1000 to 1011, 1600 to 1605, 1800 to 1807, 3000 to
3007, 6800 to 6807, 7200 to 7207, 20000 to 20215 and so on — and a match record names the
competition it belongs to with one of those ids in `+0x04`, not with a place.

#### The match that is being played (mode data `+0x537b8`)

| field | what the game keeps there |
|---|---|
| `+0x00` word | the number of the match record (`match_record` is called with it) |
| `+0x02` word | the id of its competition (`fcn_03822ab9` is called with it) |
| `+0x04` byte | the leg less one (Sider's `ctx.match_leg` is this plus one) |
| `+0x08` byte | a match info; `0x37` for none (Sider's `ctx.match_info`) |

The getters and setters of `+0x00` and `+0x02` stand next to each other in the game
(`fcn_0382b2a8` and `fcn_0382b2b8`, `fcn_0382b2c8` and `fcn_0382b2d8`), and Sider reads
the same four fields for its `ctx`: `sider.dll` at `0x8770` takes the word at `+0x00` as
`ctx.match_id`, the byte at `+0x04` plus one as `ctx.match_leg` and the byte at `+0x08`
as `ctx.match_info` (**proven** for `match_id`: the same word the game gives to
`match_record`). What it names `ctx.tournament_id` is another number again: it is
`fcn_04062701(id of the competition)`, a function that holds a table of 282 competition
numbers and answers one number of its own for a whole group of them — 11 for 2 and for
400 to 404, 12 for 3 and for 600 to 607, 19 for 5 and for 1000 to 1011, 23 for 8 and for
1600 to 1605, 24 for 9 and for 1800 to 1807, 27 for 11 and for 2200 to 2215, 28 for 12
and for 2400 to 2415, 84 for 23, 77 for 52, 95 for 59, 122 for 7200 to 7207 — and 159
for a competition that is not in its table (run in the emulator). So `ctx.tournament_id`
is a number of its own, 11 to 159, and not one the match records carry.

### 5.2 Who makes the fixtures

`make_fixtures` (`fcn_0377111e(competition id)`) is reached from the day end
(`day_end` → `fcn_036f5728`, and `day_end` → `fcn_036f9395` → `fcn_036f928d`; both
go on to `fcn_036f5f90`) and from `fcn_03670351`. It does nothing unless bit 8 of `+0x218`
is set, then picks by the kind at `+0x5c`:

| kind | creator | level |
|---|---|---|
| 1 | `league_fixtures` (`fcn_03774725`, class `process::LeagueCreation`) | **proven** for two legs |
| 3 | `fcn_0377661c` (154 lines) | located; taken to be the knock-out rounds |
| 4 | `fcn_03775815` (101 lines) | located |
| 2, 5 | none | read |

For the competition ids 60, 61, 12600 and 12601, when the word at `+0xc2cbb2` is 0
(meaning ?), `fcn_03770d07` is tried first (not read). `fcn_036f5728` asks for event 17
(6 March in a July season) before it makes fixtures; why is not read.

### 5.3 The league table of rounds (proven)

`league_fixtures` builds one square table per pair of legs. Cell `[a][b]` holds the
round in which team `a` is the first team against team `b`; `a` and `b` are places
in the competition's team list (`+0x148`), so **the order of that list decides who
meets whom in which round**. The table is made in two steps:

1. **Circle method.** The teams stand in two rows: the first half of the list on
   top, the second half below. Each round pairs the teams standing above each
   other, top team first. Then every place but the first of the top row moves one
   step round the ring. With an odd number of teams the first place of the top row
   is empty and the team below it rests. The second half of the season repeats the
   first with the sides changed: round `r` comes back as round `r + R`, where `R`
   is the number of rounds of one half (`n − 1`, or `n` when `n` is odd).
2. **Change of sides** (`league_creation_pick`, `fcn_037741b4`, the class's second
   function, → `fcn_03774035`). After step 1 the team in the fixed place would be
   first team in every round of the first half. So **every third and every seventh
   round** (rounds 3, 6, 7, 9, 12, 14, 15, 18, 21, … counted from 1) changes place
   with its return match (`fcn_03773b11` swaps two round numbers in the whole
   table).

Exceptions:

- **Four teams**: step 2 is replaced by a fixed table (`fcn_03773791`). Rounds, with
  the teams numbered 1 to 4: 2-1 3-4, 1-3 4-2, 1-4 2-3, 4-1 3-2, 1-2 4-3, 3-1 2-4.
- Competition ids 600-607, 1000-1011 and 3000-3007 use that fixed table; ids
  1800-1807 and 15400-15407 use a second fixed table (`fcn_037738c1`); ids 6800-6807 use `fcn_037739f1` (one leg, three rounds) or
  the first table, by the number of legs. Which competitions carry these ids is not
  established (no competition table was read).
- **One leg, or three**: the last table is used for one half only and is balanced
  by another function (`fcn_03773cf6`). Read, not put into Python; the emulator
  gives the table (see below).
- If `fcn_038a7b83(competition)` says so (not read), the whole table is turned
  round: first and second team change in every match (`fcn_03773ec7`). Check 10
  covers this.

Then the matches are written: for each round, each cell with that round takes a free
match record and gets the competition id, the round, the first and the second team;
the match is hooked to the match day of the competition that carries the same round
number (`fcn_038e09f3`). That the first team is the home side is **inferred** (it is
stored first, and `fcn_03773ec7` exists to turn the sides); it was not seen in the
game.

```
python3 fixtures.py 20        # the 38 rounds of a league of 20 teams (appendix G)
```

What the proof covers: `check_findings.py` runs the game's `league_fixtures` on a
made-up competition of 2 to 24 teams with two legs and compares the whole table with
`fixtures.plan`, with and without the turn. It does not cover one and three legs,
the other creators, or the order of the team list.

### 5.4 Dates of the rounds

Level: **located**. The creator does not choose dates. A round is put on the match
day record that already carries its number, and the match day belongs to a day of
the calendar (section 4.1). Where the match days of a competition get their dates
was not found; no creator writes them, so they are taken to come with the
competition data when the career is created (`process::ModeDataCreationThread`).

### 5.5 Other things near the fixtures

- `process::CmnScheduleProcessCheck` (`fcn_03607db9`, `fcn_03607e8c`) and
  `process::CmnMonthlyScheduleCheck` belong to the schedule screens (not read).
- `fcn_0387585e` (1,085 lines, 9 callers, uses random numbers and `move_players`,
  called from the day begin, from the season end and from the creation of the
  career data) is not read. What it does is open.
- `fcn_038a7cf9(competition)` (37 callers) is asked before most competition steps;
  it walks the parent competitions (meaning ?).

## 6 Money: salary, fee, wage bill

Amounts are whole numbers; the largest is **99,999,900** (`0x5f5e09c`).
`money_text` (`fcn_03869870`) prints a 64-bit amount with thousands separators and no
scaling.

**The screens show 100 times the stored amount.** Not found in the code; taken from one
player of the user's career (Manchester United, Bruno Fernandes, rating 89): the screens
show a salary of 7,259,700 and a value of 36,743,200. With the salary 72,597 the fee
formula of 6.2 gives 367,432 for `x` = 955, and for no other rating from 60 to 99 is
there an `x` that gives it (`sider/test_money.py`, ok 5). So the value on the screen is
the fee of 6.2 without the random change, times 100. All four amounts the user read
(the two above, a transfer budget of 48,013,700 and a salary budget of 12,373,500) end
in 00. One player; the formula has no age term, and a player of 31 or 32 showed none.

### 6.1 Salary: `salary` = `fcn_038ac66e(player, club, …)`

Level: **proven** (check 7) for the formula below; the award and title bonuses are
**read**.

```
o  = overall rating of the player (best position, with condition)
x  = the 12-bit number of the player record (+0xb4, bits 11-22): popularity, see 6.5

A  = 30*o - 500
B  = 300*max(0, o-65) + 500*max(0, o-75) + 700*max(0, o-85)
X  = x
     + 2*(5*x - 4000)   if x > 800
     + 4*(5*x - 9000)   if x > 1800
R  = role bonus (below)
f  = 1 + 0.004*(251 - rank)   if rank <= 250, else 1
T  = (0, 0, 0, 1000, 3000, 5000, 10000, 15000)[band];  if T > 0: T += 20 * field 0x20
salary = trunc((R + X + B + A) * f) + T + awards        limited to 1 … 99,999,900
```

- `rank` is the place of the club in the mode's club ranking (`fcn_03138333`); 300 if
  the club is not in it. So the first club of the ranking pays twice what a club
  below place 250 pays for the same player.
- `R`, by the role byte (`+0xc4`) and the role level (1 to 3): roles 5, 6, 8 →
  1,000 / 2,000 / 3,000; roles 7, 9, 14 → 5,000 / 7,500 / 10,000; role 18 → 3,000;
  role 19 → 15,000; other roles → 0.
- `band` comes from `fcn_0385400e` (29 callers): field `0x2e` of the player, at most
  7; when that is 6 or 7 the band is counted from the rating against the steps 50,
  55, 60, 70, 80, 85, 88. Read; the exact count is not settled. In the proof the band
  was a free input from 0 to 7.
- `awards` (skipped for status 6): +10,000, +5,000, +5,000, +5,000 if the player holds
  one of four awards (`fcn_0318c209(0 … 3)` gives the holder's record, the ids are
  compared by `fcn_02bddabe`); this part **runs in the emulator** in
  `sider/test_money.py` with made-up holders. And +2,000 for each entry of his in the
  lists of finished competitions (`fcn_035e5fa7`): read, not run.
- Clubs whose league number (`fcn_03879e04`) is 60, 61 or 62, and in mode number 40
  players with status 3 (or status 2 and a certain mark) who have an entry number at
  `+0xbc`, use another formula, `fcn_038ab5ea`:
  `700*(o-70)` above rating 71,
  `(x-150) * club factor` above x = 500 (factor from `fcn_038aaad2`, table
  `0x0216b8f8` of 42 clubs with a tier 1 to 5), `10*o`, a ranking factor
  `1 + 0.01*(101 - rank)` up to place 100, and a band bonus
  (0, 0, 1,000, 2,000, 3,000, 5,000, 10,000, 20,000). Read, not run.

Worked example (rank 1, no role, band 0): rating 80, x = 0 →
`A = 1900`, `B = 4500 + 2500 = 7000`, `f = 2.0` → **17,800**. Rating 90, x = 2,000 →
`A = 2200`, `B = 7500 + 7500 + 3500 = 18,500`, `X = 2000 + 12,000 + 4,000 = 18,000`,
→ `38,700 * 2` = **77,400**.

### 6.2 Transfer fee: `transfer_fee` = `fcn_038ab832(player, &figure, &kind, &random, &flag)`

Level: **proven** (check 8).

```
base   = the figure handed in, or the player's salary (+0xcc) if it is 0
factor = 2.2 + 0.00027 * x
fee    = trunc(base * factor) + 9000 * max(0, o - 68)
if kind != 0 and the player's "own" bit is clear:  fee = base
if random:
    kind 1:  p = -rand(50)          # down by up to 49 %
    kind 2:  p = +rand(50)          # up by up to 49 %
    else:    p = +rand(20) or -rand(20), sign from rand(2)
    if p == 0: p = 1
    fee += trunc(fee * p / 100)
limited to 1 … 99,999,900
```

So the fee is the **salary times 2.2 to 3.3** (by `x`) plus **9,000 for every rating
point above 68**. With the two examples above: 17,800 → `39,160 + 108,000` =
**147,160**; 77,400 with x = 2,000 → `77,400 * 2.74 + 198,000` = **410,076**.
What `kind` stands for (values 0 to 3) is not established.

### 6.3 Wage bill: `wage_bill` = `fcn_038ad7a8(club, recompute)`

Level: **read**. Sum of the salaries (`+0xcc`) of the squad, leaving out players with
the "own" bit. For one club (the id comes from a setting; taken to be the user's
club) the players of deal records in state 13 are added.
With `recompute` the salary formula is run for each player instead of the stored
figure. 8 callers, among them the money step and the closing of the accounts.

### 6.4 Club money

Level: `budgets_from_squad` **run in the emulator** (`sider/test_money.py`, ok 0: 40
squads of 0 to 40 players); `season_income`, the amount by rank and the piece of
`club_money_setup` that makes `M` **run in the emulator** (the same test, with the
popularity, the ranking record and the wage bill made up); the rest of the three
functions below **read** (C and disassembly, not run). The names of the amounts are inferred. The rest **located**: `fcn_03640d19` (money step, events 3,
23, 25, 49; 1,280 lines), `fcn_03649f1f` (616 lines, event 24),
`process::ProcessCmnFinanceReportCheck` (`fcn_035e69ce`, event 25) and about twenty
small functions at `0x038aa000`-`0x038ab400` that add and read account lines. The
account of the user's club is at mode data `+0xdddfc4`. Prize money and the yearly
budget step are in 6.7; what the screens call each amount is **not read**.

- `club_money_setup` (`fcn_038adf0c(club, &with budgets)`), one caller chain, from
  `fcn_035f445b` in Master League (taken to be the set-up of a new career): balance
  (`+0xdddfe4`) = `M + N/2 + wage bill`, with
  `M = (15,000 + 165,000 * level) * (1 + p/100)`, `p` a random whole number from -10
  to +10, `level` the club's level 0 to 9 (byte `+0xe` of its record in the table at
  `+0xcc84cc`), and `N = season_income`. `M` is also stored at `+0xdddfec`, `N` at
  `+0xdddff0`.
- `season_income` (`fcn_038ade76(club)`) =
  `25 * max(150,000, V) - 670 * min(400, club field +4) - 3,451,330`, or 1,000 if that
  is below 1. `V = club_popularity` (`fcn_03878855`): 10,000 to 140,000 by the club's
  level (10, 15, 20, 25, 35, 50, 65, 80, 110, 140 thousand) plus twice the sum of the
  16 highest `x` of the squad. With `V` at least 150,000 and the field at most 400 the
  amount is never below 30,670, so the 1,000 is not reached. The function also calls
  `wage_bill` for the club, before `club_popularity` (`0x038adea5`), and does not use
  the result. `sider/MLMoney.lua` keeps that result and adds a share of it (6.6).
- `budgets_from_squad` (`fcn_038ad9c4(club)`), called by the set-up and in event 24 at
  what is taken to be a change of club: the fee of 6.2 (no random change) is computed
  for every player of the squad. **Transfer budget** (`+0xdddfc4`) += 2 x (sum of the
  16 highest fees / 16); **salary budget** (`+0xdddfdc`) += wage bill + 2 x (sum of the
  16 highest salaries / 16). So both budgets follow the values and salaries of the
  squad: a change of the fee or salary formula scales them in a new career.
  The two factors are in the code, not in data: `add esi, esi` at `0x038adc47` for the
  transfer budget and `lea esi, [ecx + eax*2]` at `0x038add08` for the salary budget
  (`ecx` = wage bill). A sum of 0 counts as 10,000; each amount added is kept within
  -99,999,999 to 99,999,999. The squad is the list of 8-byte player ids at `+0xf8` of
  the club record, its length the 7 bits at `+0x328`, bit 9. Worked from the squads of
  the edit file in this repository, with club part 300 for every club, on the screen's
  scale: Manchester United about 39 million transfer budget with the game's formulas,
  Real Madrid about 52, Burnley about 19. With the default tables of
  `sider/MLMoney.lua` (factor 3): about 107, 232 and 19 million. The user saw 70 million
  for Manchester United in a new career; whether a module was running then is not
  known.
- First day of a season (money step, event 3): `+0xdddfec` =
  `(403 - club rank) * 5,000`, at least 1,000, changed by -10 to +10 percent; `+0xdddff0`
  = `season_income`, changed the same way; three amounts of another record are added to
  the balance. For the first club of the ranking the first figure is about 2,000,000
  (200 million on the screen). The amount by rank is a function of its own
  (`fcn_038a9e6b`), the multiplication by 5,000 at `0x038a9e9c`.
  Neither amount looks at what the club pays. Worked from the squads of the edit file
  with guessed ranking places (`sider/README.md` has the table): the two amounts
  together are about 280 million for the strongest squads and 130 million for a second
  division club, against wage bills of 90 and 13 million with the game's salary
  formula.

The user's two budget figures (480,137 and 123,735 stored) are odd numbers, so they are
not the fresh results of `budgets_from_squad`; they are of the size it gives (twice
the mean fee, twice the mean salary of the best 16).

### 6.5 Popularity: the number `x`

Level: **read** (disassembly); the name is **inferred**.

`x` (player record `+0xb4`, bits 11-22) is kept between 0 and 3,000. It enters the
salary (6.1), the fee (6.2) and the club's popularity (6.4). It is set by
`popularity_start` (`fcn_0385a329`), which has three callers: `fcn_0366dc05`, a loop
over all players called from `fcn_035f445b` (taken to be the set-up of a new career: it
also sets the club's popularity and calls `club_money_setup`); `fcn_035f7c46`, which
also sets the band and the salary of one player; and `fcn_035e2b9d`.

```
x = club part + max(band part, 10 * (max(o, 50) - 50))
band part = (0, 110, 210, 310, 410, 510, 610, 810)[band]        band: section 6.1
club part = (0, 20, 40, 60, 80, 100, 150, 200, 250, 300)[k]
    k = the club's level 0 to 9 for status 0; 2 for status 2 and 6; 5 for status 1; else 0
```

During the career `fcn_0385944c(player, change)` adds to it (11 callers at
`0x0366dce3`-`0x0366f31e`, not read) and `fcn_035e241f` sets it. Bruno Fernandes had
955 in the user's career.

Age: the player record holds it in 6 bits at `+0x1c`, bits 7-12 (field `0x2b` of the
getter `fcn_038278b0`; the next field is the 5-bit playing style, as in the edit file,
where age is the only 6-bit field). The code tests it against 36, 37 and 45, the getter
is called with `0x2b` at 94 places (the byte pattern of `push 0x2b` followed by the
call), and at `0x038b585f` the setter `fcn_038281b0` writes 16 into it (taken to be a
new youth player).

Other fields of the player record used by `sider/MLMoney.lua`: the registered position,
4 bits at `+0x04`, bits 28-31 (field `0x00` of the same getter; the rating function
`fcn_0383899a` reads it this way and turns the edit file's order, 0 GK to 12 CF, into
the game's with `fcn_0383890b`); the player's id, a word at `+0x2c` and a dword at
`+0x30` (`fcn_0383899a` compares the two with a "no player" id before anything else;
in a list of ids the code compares the word and the dword the same way). The 98
fields of the getter were mapped by running it on records with one bit set.

### 6.6 A Sider module that changes values, salaries, budgets and prize money

Version 5 of the module adds a price ceiling to the transfers of the computer clubs
and version 6 lets it give way; since version 7 that part is a file of its own,
`sider/MLTransfers.lua`. It is described in 9.10.

`sider/MLMoney.lua` (version 7) replaces the rating part of the fee by `VALUE[rating] x
AGE[age] x POSITION[registered position] x (the player's own fixed factor) x (1 +
popularity bonus)`, the rating part of the salary by `SALARY[rating] x SALARY_AGE[age]`,
and the 2 of the two budget sums of 6.4 by settings. Version 3 adds: other amounts in
the cup table and in the two main league lists of 6.7, a share of every prize for the
transfer budget, a setting for the 0.004 of the club factor of 6.1, a factor on the
role, band and award bonuses of 6.1, and the contract limit of 7.3. What it writes and
why is in `sider/money_cave.py`. `sider/test_money.py` runs the game's salary, fee,
budget, prize and contract-limit code with the changes in the emulator and compares it
with the Python of `money_cave.py`, also with every setting at its limit.

Version 4 adds five things. A **talent bonus** on the value: the game keeps no
potential (section 12), so the rating a player has at his age stands for it; a table
gives the ordinary rating by age up to 23 and every point above it adds a percent.
A share of the **wage bill** in the yearly income: `season_income` already calls
`wage_bill`; the module keeps the result in the function's local at `[ebp - 4]`
(changed place `0x038adeaa`) and adds a percent of it at the end (`0x038adeee`). A
percent on the game's yearly amounts (`0x038adeee`, `0x038a9e9c`, and `0x038ae025` in
`club_money_setup`), off by default. **Prize lists by league**: the instruction at
`0x038aa2dd` becomes a call to a routine that compares the league number in `edi`
with up to 12 numbers and takes the amount from that league's list. The six amounts
for **cups without a row** (the immediates of six `mov edi` from `0x038aa43a`), and
television money added to the rows of a cup. The yearly budget step of 6.7 is left
alone: it follows the wage bill and the fees.

Seen in the game (version 2, the user's PC, a new career with Manchester United,
`SPREAD = 0`): Bruno Fernandes, rating 89, AMF, age 32, value 52,973,200, which is the
module's formula at popularity 910 exactly; transfer budget 106,925,700. This also
confirms that `+0xdddfc4` is the transfer budget of the screen. The parts added in
versions 3 and 4 have not run in the game.

### 6.7 Prize money and the yearly budget step

Level: the cup table and `cup_prize` **run in the emulator** (`tools/prize.py <exe>
check`: 330 pairs, none differs; `sider/test_money.py`: competitions 0 to 100, stages
0 to 12); `league_prize` **run in the emulator** for every list, place and half;
`balance_add`, `transfer_budget_add` and the two pieces of `prize_step` that pay a
prize **run in the emulator** on a made-up stack frame (`sider/test_money.py`); the
two pieces of the money step that turn a grade into the grants of 28 and 30 June **run
in the emulator** the same way (2,000 cases each against `money_cave.june_grants`);
the rest of this section **read** (disassembly, not run). Stage names and the names of the
competitions 2 to 8 are **inferred**. Nothing here was seen in a game.

**Who pays.** `prize_step` (`fcn_03640686`, in the day end, section 3) walks the
competitions of the user's club. For a league, on the day the club's place is final,
it calls `league_prize`; for a cup, when `cup_stage` (`fcn_038a9115`) says the club is
out or has won, it calls `cup_prize`. The amount goes to two places: the **balance**
(`+0xdddfe4`, through `fcn_038aadb7`; calls at `0x03640ac5` for leagues and
`0x03640b78` for cups) and one of ten 24-byte competition lines at `+0xdde000`
(competition, stage or place, amount, a "paid" byte at `+0x14`). Neither budget is
touched.

**Cups.** `cup_prize` (`fcn_038aa307(&competition, &stage, &club)`) searches a table
of 12-byte rows (competition, stage, amount) at `0x0216b178`, 73 rows, plain data:

| competition | amounts by stage (stored; the screens show 100 times as much) |
|---|---|
| 2 Champions League, 5 Libertadores, 8, 48 | winner 80,000; runner-up 40,000; semi-final 30,000; quarter-final 20,000; stage 7 10,000; stage 9 5,000 |
| 3 Europa League | 30,000; 20,000; 15,000; 10,000; stage 5 5,000; stage 7 3,000; stage 9 1,000 |
| 6, 91 | 30,000; 20,000; 15,000; 10,000; stage 7 5,000; stage 9 3,000; stage 10 1,000 |
| 4, 7 (super cups of the continents) | winner 35,000; loser 10,000 |
| 1 (Club World Cup) | 40,000; 20,000; 10,000; 5,000 for stages 0 to 3 |
| 73 to 79, 82, 83, 84 (national super cups) | winner 5,000; loser 3,000 |

A cup that is not in the table (the national cups) gets, by stage 0 to 6: 20,000,
10,000, 5,000, 5,000, 1,000, 500, 300 (switch at `0x038aa42b`; the six amounts are the
immediates at `0x038aa43a`, `...446`, `...452`, `...45e`, `...46a`, `...476`, stages 2
and 3 sharing one). Competitions 45, 46,
47, 54, 55, 70, 71, 72, leagues, and stage 11 get nothing. Game mode `0x28` uses a
second table (`0x0216b4e8`, 26 rows). Stages as `cup_stage` gives them: 0 winner, 1
runner-up, 2 third, 3 and 4 the semi-final and quarter-final, 5 and 6 the rounds
before (6 only with more than 32 clubs), 7 the first knock-out round, 8 and 9 the
group stage (9 = not gone on), 10 a league part, 11 still in, 12 not taking part.
So a Champions League win is 8 million on the screen and a group stage exit half a
million.

**Leagues.** `league_prize` (`fcn_038a9ebb(&club, &place, &half)`) writes four lists
to its stack (immediates in the code, not data) and picks one: competition 60, 61,
or by the two top bits of the league record's `+0x218` (2 or 3 = the short list,
taken to be a second division). First list, place 1 to 22: 150,000, 130,000,
100,000, 80,000, 60,000, 50,000, 45,000, 40,000, 35,000, 30,000, 27,000, 24,000,
21,000, 18,000, 15,000, 12,000, 9,000, 7,000, 5,000, 3,000, 3,000, 3,000. Second
list, place 1 to 24: 20,000 down to 250. The third argument is the half: 0 = a whole
season, the full amount; 1 = first half, paid only to the leagues `0x3458` and
`0x27d8`; 2 = second half, only to `0x3459` and `0x27d9`; a half pays half the amount,
any other league gets nothing for a half. The amount is in `eax` at `0x038aa2e4`,
before the halving. The league number comes from `fcn_03879e04(club)` and is kept in
16 bits (`movzx edi, ax` at `0x038aa206`); it is still in `edi` where the list is
read, which is what lets a module pay by league. After `0x038aa2e4` the function
loads `edx` and `ecx` anew before it uses them. `sider/MLMoney.lua` replaces the two instructions that read the
first and the second list (`0x038aa2dd`, `0x038aa2c6`), the three address operands of
the cup table in `cup_prize`, and the two calls of `balance_add` in `prize_step`
(6.6).

**What the budgets get each year** (money step `fcn_03640d19`). The balance and the
prize lines are *not* turned into budget. The step adds to both budgets twice, on
28 June (event 49) and on 30 June (event 23), from the squad and a grade:

```
W = wage bill (fcn_038ad7a8), rank = place of the club in the mode's ranking, kept within 1 to 200

28 June (code from 0x03642bab), k = 0.6
  S = W * g * k                                           added to the salary budget (+0xdddfdc)
  T = (sum of the 10 highest fees) * (W + S) / W / 5 * k   added to the transfer budget (+0xdddfc4)
  g = 0.1 + 0.007 * rank       grade 1
      0.07                     grade 2
      0.07 + 0.00215 * rank    grade 3
      0.05                     grades 4, 5
      0.02                     grade 6

30 June (code from 0x03642011), k = 0.4
  S = W * g * k, then S = S + S * a, then S = S + S * b    (a, b: two fractions, below)
  T = (sum of the 10 highest fees) * (B + S) / B / 5 * k   B = the salary budget before the grant
  g = 0.1 + 0.007 * rank       grade 1
      0.07 + 0.00215 * rank    grade 2
      0                        grades 3, 4
      0.05                     grade 5
      0.02                     grade 6
```

So the two days differ: 28 June sets the transfer grant against the wage bill, 30 June
against the salary budget, and the grades are numbered differently. `(W + S) / W` and
`(B + S) / B` are kept as 32-bit floats; each product is cut to a whole number by
`fcn_038e6c62`, which keeps the low 32 bits if the number is larger. An earlier
version of this section gave one formula for both days, with the salary budget in
both; the disassembly and the emulator run show the above.

On 30 June the grade comes from the year's result (the three incomes, the account
lines with the prize money and the transfers, less the costs; stored at `+0xdddfe8`)
against the figure of the year before: 15 percent more or better = grade 1, 5 percent
= 2, down to minus 5 percent = 5, below = 6. On 28 June it comes from a comparison
of two rankings (`fcn_0387cab5`, `fcn_03138333`) and a draw; that part is not read.
The two fractions of 30 June: `a` is (a number of the step - 59) / 100, `b` is 5
percent for each of a count that the step makes before (an earlier reading took it
to be the players with team role 18, at most 4); neither was followed to its data.
After `T`, the 30 June code adds the same two fractions to it and takes two sums
off; those are read as code only. The sum of the 10 highest fees is
`fcn_038acf42(club, 10)`, read from a decompile with gaps and replaced by a made-up
number in the emulator runs.

What follows:

- Prize money counts only through the 30 June grade. Winning the Champions League
  does not put its 8 million into the transfer budget.
- The yearly transfer money follows the fees of the squad, so a module that raises
  the fees (6.6) raises it in the same proportion; the yearly salary money follows
  the wage bill. Nothing in the two grants is a fixed amount of money, which is why
  `sider/MLMoney.lua` does not change this step.
- The factors `0.4`, `0.6`, `5.0` and the grade numbers are shared constants (12 to
  667 references each), except `0.007` and `0.00215` (2 each, this function only).
  A change has to give the instruction its own constant, not change the shared one.

## 7 Negotiations of the user's club

Level: **read** in part; arithmetic on fractions is lost in the C at several places,
so the numbers below are what could be followed. Not run.

### 7.1 The deal record

70 records of `0x1dc` bytes at `mode data + 0xd06438`. One record is one player the
user's club is dealing with. Dwords of the record:

| dword | what |
|---|---|
| 0, 1 | player id |
| 5, bits 0-3 | **state**, 0 to 13 |
| 5, bits 4-7 | kind of deal; `0x20` is treated apart (taken to be a loan) |
| 5, bits 8-11 | a small number from `fcn_0388a1be` (taken to be contract years) |
| 10, 11 | the two money figures of the club's answer |
| 14, 15, 16 | three extra figures, each made by `fcn_038a9dc5` from figure 11 |
| 18-21 | two more player ids (players offered in exchange) |
| 25 | date on which the other side answers |
| 28 | the `kind` handed to the fee formula |
| `+0xf8` | five entries of `0x20` bytes: other clubs in the same deal, each with a day counter |
| `+0x1d4` | the day's chance number, 1 to 100 |

### 7.2 The step

`negotiation_step` (`fcn_03659b50`, 1,621 lines) walks the 70 records. It runs at the
day end of every window day (event 9) and at the day begin of the days a window opens
(events 3, 6). On the daily run the day counters of the five other clubs go down by 1.
Then a switch on the state (13 cases). For state 2, when the answer date is reached:

1. The deal ends at once (state → 8) if the player's record has bit 31 of `+0xb4`
   set, if his status is 4, or if his age is 45 or more.
2. The salary formula is run for the player at the user's club, the fee formula for
   the fee, and `fcn_0388a1be` for the years.
3. `n` = how many of the five other-club entries are in use; a factor
   `0.9 + 0.1 * n` enters one of the figures. More clubs after the player, higher
   price.
4. If the player is in one of the 3 × 16 result lists at `+0xd0f154` (section 8), the
   first figure is cut to **70 %**.
5. Two scores from 0 to 100 are computed (`fcn_0389b3f8`, 352 lines, and
   `fcn_0389bd94`, 276 lines; both use rating, the squad and `fcn_0389a28a`); the
   lower one counts; both scores read in section 12.4. Below 100 it raises the
   first figure by `(100 - score) / 100` (the operand, read in section 12.4).
6. Unless the player's status is 2: three draws of `rand(100)` against
   `fcn_03896290`, `fcn_03896c26` and `fcn_0389675b` (three functions of 169 lines
   each; not read) decide whether the three extra figures are asked.
7. Two more draws of `rand(100)`. The first is compared with the score; if the score
   is 40 or less and the second draw is below 10, the marks `2` or `4` are set in
   dword `0x76` and a figure is raised. On the paths the C shows, the state becomes 5
   and the figures are stored. **What a draw above the score leads to cannot be told
   from the C** (the decompiler drops branches here); the disassembly was not read.
8. The figures are stored in dwords 10 and 11 after `money_clamp`
   (`fcn_038a9d95`), the years in dword 5.

States seen being set: 5 (with a "new" mark at `+0x1ce`, as for 6 and 11) and 8
(the mark is cleared). So 5 is taken to be "answer received" and 8 "ended". The other
cases of the switch are not read. In case 0, `fcn_03658eda` (422 lines) is called; it
tests events 5 and 8, reads the club plan records and uses the salary and fee
formulas. Case 3 follows the pattern of case 2 with `fcn_03657dcd` and
`fcn_03658371`. `fcn_03658821` (225 lines, event 9) calls `complete_transfer`.

The screens: `menu::MenuModeMLNegociationMenu`, `…List`, `…Detail`, `…Adjust`,
`…CountDown`, `…Dialog` (appendix B). `MenuModeMLNegociationDialog` calls
`fcn_0388d7fb` (633 lines) and `fcn_03898af6` (720 lines; uses salary, fee and
`complete_transfer`). `complete_transfer` (`fcn_0389840a`, 11 callers) →
`fcn_038913b5` (745 lines). Not read.

### 7.3 Years of a contract: `deal_years` = `fcn_0388a1be(&player, club, &flag)`

Level: **read** (disassembly of the first part; not run). 12 call sites.

```
n     = 7 bits of the player record at +0xb4, bit 23 (0 to 127; meaning ?)
years = 1 if age >= 35, else 1, 2, 3, 4, 5 for n below 30, 50, 70, 90, and above
years = years - 1 + (age + word at mode data +0xc2cbb0) mod 3
years = at most the limit by age (fcn_03887f5d): 1 from 35, 2 from 32, 3 below 24, else 5
years = at least 1; at most 2 from age 32
```

If the flag byte is 0, more follows (for game mode 13 the years are cut so that the
contract ends within 5 years of a date in the record; in some months 1 year becomes
2); that part is read from the decompile only. The limit of 3 years below age 24 is
one immediate in `years_limit` (`fcn_03887f5d(&player)`, 16 call sites, **run in the
emulator** for every age): `mov eax, 3` at `0x03887fc1`. `sider/MLMoney.lua` changes
that number (6.6).

### 7.4 The offers for the user's players

Level: **read** (disassembly of `fcn_03649f1f`, `fcn_0364c065`, `fcn_036497b5`,
`fcn_03658821`, `fcn_0315e472`, `fcn_036524ac`, `fcn_036582ac`, `fcn_03655628`,
`fcn_03652df0`, `fcn_0381e2eb`), and `fcn_03652df0` **run** in `tools/emu.py` on
made-up frames. This is the path a module would have to change to make the offers a club
receives for its own players realistic; it is written down here because it is not the
path of section 9.

**The list.** 70 records of `0x14` bytes at `mode data + 0xd0e660` (the gap between the
deal records and the scout slots). Only `fcn_03649f1f` and its two helpers read it in
Master League:

| offset | what |
|---|---|
| `+0` | first dword of an id pair; `fcn_0314a909` and `fcn_03649f1f` copy it with `fcn_03676372` and compare it with the user's club, so in Master League it holds a club |
| `+4` | the second dword of that pair (0 when there is none: `0x024fea2c`/`0x024fea30`) |
| `+8` | state, 1 to 7 (`fcn_03652df0` writes a club id here in the deal record, a different structure) |
| `+0xc` | a date in Master League: the day the approach arrived |
| `+0x10` | flags: bit `0x100000` is tested by `fcn_0314b223`; in Become a Legend the low part is the years (`fcn_036e2557` case 1) |

**The step.** `fcn_0364c065` runs at the day end and, in Master League only
(`fcn_038093f1` = 0xc), calls `fcn_03649f1f`. On the 10th of a month it also calls
`fcn_0364b1b6`, which makes the news for these records. `fcn_0364b81c` (day begin,
event 11) calls `fcn_036497b5`, which sends the messages of states 1, 3, 4, 5 and 7.

For a record in state 1 `fcn_03649f1f` does, in this order:

1. event `0x18` on this day → state 2 and message `0x3a`;
2. the date at `+0xc` must be 10 to 45 days old, else the record is left alone;
3. the club at `+0` and the user's club (key `0x02100846`) are looked up in the club
   ranking (`fcn_03138333`). If the user's club is worse placed, state 4 and message
   `0x39`; otherwise a chance of `100 + place(buyer) - place(user)` (at least 10) is
   drawn against `rand(100)`: state 4 and `0x39`, or state 2 and `0x3a`.

**No price, squad need, persona or rivalry is read.** The only thing that decides is
the two places in the ranking and one draw.

**The close.** `fcn_03658821` (called from `negotiation_step`, 0x03659b50) is handed a
deal record and calls `complete_transfer` (`fcn_0389840a`). The fee of such a move is
the one `do_transfer` computes (6.2), so it follows the value of `MLMoney.lua`; no
figure of the offer is used for it.

**The five suitors of a deal record.** The 70 deal records of 7.1 carry five entries of
`0x20` bytes at `+0xf0` (the `+0xf8` of 7.1 is the day counter inside an entry). The
accessor `fcn_0315e472(deal, out, i)` copies entry `i` (entry 0 when `i` is 5 or more);
`fcn_036582ac(deal, entry)` checks the club and calls `fcn_036524ac`, which looks the
club up among the five by its low 14 bits and, when it is not there, writes it into the
first empty entry; the routine then sends event `0x3d`. Inside `fcn_03658eda` the
attach call is at `0x03659325` (the accepted suitors) and `0x03659467` (the second
list), and again at `0x03659759` and `0x0365980b` once a figure has been computed.
Entry `i` is read before that, at `0x0365915e`-`0x036592f4`, so the routine works on
**the five entries the deal already holds**: it copies them out, tests them
(`fcn_02c7d227` is true when the club id is not the empty one at `0x024feac8`) and
attaches the ones that pass again.

**Where an offer is born.** The five entries are written by `fcn_03652df0`, whose only
caller is `fcn_03655628` (1603 bytes; the three call sites of that one are the message
pump). `fcn_03655628(player id pair, message)` is the handler of the messages a club
sends when it wants a player of the user's club:

* `*ecx` is a level. It becomes the window of club levels that may bid:
  `low = level - 2` (0 when `level < 3`), `high = level + 2` (9 when `level >= 7`);
  message codes `0x18` and `0x19` open it to `0..9`;
* `[message + 0x10]` is how many clubs are tried;
* it walks the per-club candidate lists (8-byte entries at `container + 8 + n*0x10`),
  drops the clubs already counted — `fcn_0388ba8a(&player, &club, &buf, &flag,
  message + 0x18)` returns the running count and the club is skipped when
  `[message + 0x18]` is already below it. **`[message + 0x18]` is the cap on the
  offers for a player.** It also drops the user's club (`0x024fea5c`) and, for code
  `0x1b`, clubs of another federation (`[+0x310]`);
* for message codes 1, `0x18` and `0x19` it then calls
  `fcn_03652df0(player, deal proto, &club)`.

`fcn_03652df0(player, proto, &club)` is the one that materialises an offer:

1. the room test on the **buying** club: `([buyer + 0x328] >> 9 & 0x7f) -
   fcn_03889077()` must be **more than 16**, unless `[player + 0x1c] == 1` (the direction
   is from the emulator run below, not from the reading);
2. `[proto + 8] = club`, the id pair into `+0`/`+4` and `+0xc`;
3. bits 4-7 of `[proto + 0x14]` = the role (`fcn_03652d7a`), bits 8-11 = a chance from
   `fcn_03855998(&age)` cut down to 1 when it is 0 or when a flag is set;
4. `fcn_036524ac(proto)` appends the club to the five entries of `proto`;
5. the salary is computed into the player at `+0x28`/`+0x2c`
   (`fcn_038ac66e`/`fcn_038ab832`, then `fcn_038a9d95`), and the news message `0x21`
   (roles 4 and 0xa) or `0x2c` is posted with `fcn_031538bf`.

**There is no transfer fee in this path.** The only figure is the salary
(`fcn_038a9d95`). The fee of an outgoing move is computed at the transfer itself
(`do_transfer`, 6.2), so it follows the value of the player, not an offer.

**What this means for a module.** The number of offers a player gets is
`min(cap in [message+0x18], clubs in the level window)`, and the clubs are then
checked one by one. Filtering there can only subtract. To *add* sensible offers, the
module has to call `fcn_03652df0` itself with a club it picked — the three arguments
are known, the room test, the salary and the news come with it — or widen the level
window / raise the cap, which adds the wrong clubs (a window is a range of levels, not
a judgement of need).

**Not read:** `fcn_036527f2`, which builds the `proto` that `fcn_03652df0` writes into
(the object is temporary: `fcn_03653bf9(&proto)` destroys it after the call, so the
persistent record is written inside one of them); what `fcn_0388ba8a` counts and what
it does with `message + 0x18`; which of the three callers of `fcn_03655628` runs in
Master League and with which level; the other states of `fcn_03649f1f`.

**Run, not just read: what `fcn_03652df0` writes.** `tools/emu.py` runs it with every
look-up it calls answered with a chosen value (`fcn_0381c0e5` → a block whose `+0x30`
points at mode data; `fcn_0381e2eb` writes `0x333` and zero; `fcn_03822835` → a club
record; `fcn_03822969` → a club record whose `+0x328` is the squad count; `fcn_03652d7a`
→ a block whose `+4` is the role; the six formula and news calls → numbers). The offer
writer `fcn_036524ac` and the routine itself are the game's own code. Two runs, with the
third argument pointing at `0x111`, the look-up answering `0x333`, and the third
argument of the *caller's* kind in the last field:

| written | value | where it comes from |
|---|---|---|
| `+8` | `0x333` | the routine's own look-up (`0x02100a66`), **not** an argument |
| `+0xc` | `0x111` | the second argument (low 14 bits) |
| `+0x14` | `0x0170` | bits 4-7 role `7`, bits 8-11 the chance `1` |
| `+0x28`, `+0x2c` | the figure | `fcn_038a9d95` |
| `+0x64` | `0x21` | the news code |
| `+0x70` | the third argument | written straight through |

and **the room test is `squad > 16`, not "at most 16 below the target"**: with a squad
count of 0 it wrote nothing but `+0x70` and returned; with 40 it wrote the rest.
`fcn_036524ac` left no readable id behind in the five slots at `+0xf0` in either run —
the ids are stored scrambled, so the emulator cannot show which slot took the club.

What this settles: the club that buys is the one the routine **looks up itself**, and
the second argument is a different club (it only reaches the low 14 bits of `+0xc`).
Redirecting the buyer therefore means changing what the look-up answers, that is the
global behind `0x02100a66` that the posting code filled, and not the argument of
`fcn_03652df0`. That global, and `fcn_036527f2` which runs just before the call, are
the places left to read.

**The byte the buyer comes from.** The key pushed at `0x03652e08` is `0x02100a66`
(the decompiler printed it a digit short), and `fcn_0381e2eb(ecx = mode data, &out,
key, &out2)` reads **one byte** there and answers a club id (`ret 0xc`):

* it walks the club table at `mode data + 0x481be0`, stride `0x520`, count
  `[mode data + 0x5fece0]` (up to 0x28d);
* it skips the club equal to `[0x0251f85c]` (the club of the player being handled) and,
  when `[[out2]] == 1`, the clubs whose `[+0x31e] & 7 == 1`;
* it takes the first club whose `[+0x314] >> 7` equals that byte and writes its id to
  `*out`; when none matches, `*out` gets `[0x0251f85c]`;
* the byte is only ever **pushed** (8 sites: `0x03652e08`, `0x036541c8`, `0x036547d2`,
  `0x03655cf5`, `0x03656a36`, `0x03656a76`, `0x036570ac`, `0x036570ec`) and never stored
  through a literal address, so what fills it does so indirectly, most likely the screen
  that opens the negotiation.

So the buying club is "the club at slot `n` of the competition in hand", `n` being that
byte, and the club record packs `n << 7` into `+0x314`. There are two ways to redirect
it: write a different `n`, or repoint that one `push` to a byte of the module's own and
fill it. The second is the clean one — `68 66 0a 10 02` is five bytes, so it can be
replaced on its own and the other seven readers of the byte stay untouched.

**What is done about it.** `sider/MLTransfers.lua` (version 8, `INCOMING`; version 9
gives it the rest of the rules) answers that
look-up itself, in the place of its prologue, for that one key. Version 7 only refused a
rival; version 8 keeps the club of the game's slot when it passes and otherwise answers the
club whose slot is **nearest** to the game's own among those that pass all four rules: no
rival of the player's club, a persona that wants him (the age band with `AGE_SHIFT`, the
ambition, the prestige, the strictness — the genes and the tables of the selling side, so
it is the same arithmetic as `ai_candidates`), a place in the buyer's own plan record
(`+0xccb80c`, `0x118` bytes, ranking order, count `+0xd06434`: a slot with `kind` whose
position is his and whose state is 0 or 7, or the position need written at `+0x109`), and
a price it can afford (the value `MLMoney.lua` gives the player, less `CEILING_FREE` or
`CEILING_LISTED`, at most `CEILING[level] x wealth x (1 + premium + panic)`, the club
passing when its level has no ceiling). The rule of version 7 that guessed the room of the
substitute from the squad count is gone: `fcn_03652df0` runs its own room test on the
answered club, and if it refuses, that is the game's decision. Nothing is written to the
mode data, so the slot space does not have to be known: the answer is a club id, not an
index. The fee is untouched (`MLMoney.lua` computes it at the transfer), and the module
answers the game's own club when no club passes, so it neither adds nor removes an offer by
its own choice.

**Version 9** adds what version 8 left out, so that the rules are those of `ai_candidates`
themselves (`money_cave.accepts`): scouting (`knows`, with `KNOWN_FROM` and `KNOWN_FAME`);
the place the club buys from (`free`, `listed`, `clubs`, with `THEN_1` for a club in want of
the position); the stretch of the ceiling above it (`CEILING_STRETCH`, `premium`, `fame`) in
place of the hard cut; and the day of the career in every draw (the word at
`mode data + 0xc2cbb0`, the year behind it), which is what keeps the same club from bidding
again and again. A club the position need marked for his position is a club in want of him:
it does not mind his age or the rating it makes of him, and it goes further for him.

`sider/test_offer.py` runs the real look-up at that place on a made-up mode data (club
table, plan records, club ranking, personas, rivals, the player's record) for 200 cases
against `money_cave.offer_pick`, the same rules in Python: 142 keep the game's club, 19
answer another club, 39 have no club at the game's slot. The source is `sider/incoming.c`,
assembled by `offer_source.py` into the 1,661 bytes at `0x047d6550` that the module ships.
`MLSimToDate.lua` version 3 used the same page, so the two could not be installed together;
version 4 moved its calendar block to `0x03fc8000`-`0x03fc88ff` in the unused `.trace` run
at `0x03fc7d9c`-`0x03fc9da0`, and the two install together now.

**Not read still.** `fcn_036527f2` (the object `fcn_03652df0` writes into, destroyed right
after), what `fcn_0388ba8a` counts, which of the three callers of `fcn_03655628` runs in
Master League with which level, what `+0x314` holds below bit 7, and the other states of
`fcn_03649f1f`.

**What blocks a patch here.** Three things, in the order they were found:

1. no fee. Settled: the fee of an outgoing move is computed at the transfer from the
   value of the player, so `MLMoney.lua` already owns it and an offer has no amount to
   write;
2. `[record + 8]` does not come from the third argument. `fcn_03652df0` fills it from its
   own look-up (`fcn_0381e2eb(&var_8, 0x02100a66, &var_10)` at `0x03652e08`), and that
   same value is what `fcn_03822969` turns into the buying club's squad count. The third
   argument (`[ebp + 0xc]`) only feeds the low 14 bits of `[record + 0xc]` and
   `fcn_03652d7a`. Swapping the club in the argument alone therefore leaves the room
   test, `[record + 8]` and the news on the club the game chose;
3. no free memory. The cave at `0x047d4200` is used to its last byte (`LAST_AT` is
   `0xde4` and holds seven numbers) and `NEED_CAVE` has 0x13 bytes left. Version 8 took the
   0x700 bytes after the need block, `0x047d6550`-`0x047d6c4f` (1,661 used), which hold
   zeros in the file; the module's own emptiness check is what keeps a wrong guess
   harmless. `MLSimToDate.lua` version 3 used `0x047d6550`-`0x047d6e4f` and the two modules
   refused each other; version 4 moved that block to `0x03fc8000` (an unused run of zeros
   in `.trace`, `0x03fc7d9c`-`0x03fc9da0`), so they no longer do. `MLTransfers.lua` version
   9 takes the next run after it, `0x03fc8900`-`0x03fc92ff` (0xa00 bytes), for `DEAL_MOOD`.

## 8 Scouts

Level: **inferred** that these are the scouts; the step is **read**.

`mode data + 0xd0f154` holds three records of `0x1e4` bytes: a player id pair, a byte
"in use" at `+0x1c`, 16 results of `0x1c` bytes from `+0x20`, and a date at `+0x1e0`.
Three slots with a list of 16 players each, a search that takes days, and the 30 %
cut in the negotiation fit the scouts of the menu (`menu::ModeMLScoutMenu`,
`ModeMLScoutingSettings`).

`scout_step` (`fcn_03652198`) runs at each day end when the byte `+0xdd0655` is set
and today is not the date at `+0xdcb68c`, except on the day before a window closes
(events 4, 7):

```
n = number of slots in use (1 to 3)
for each slot in use:
    if rand(1000) < 30 / n:          # 3 %, 1.5 % or 1 % a day
        scout_search(slot)           # fcn_0364f2ca
    else if 14 days or more have passed since the slot's date:
        (a second branch; what it does was not followed)
```

`scout_search` (`fcn_0364f2ca`, 1,381 lines) uses ratings, player fields, team
strength, the fee formula, `squad_needs` and random numbers, and writes a staff
report. Its selection rule is not read.

## 9 Transfers of the computer clubs

Level: **read** (C and disassembly), the two tables of 9.4 **proven** (check 11).
Meanings marked "taken to be" are **inferred**. The chain is now followed from the
plan to the closed deal; what a deal moves in money is still not read.

### 9.1 The plan record

`mode data + 0xccb80c`: up to 851 records of `0x118` bytes, one per club (count at
`+0xd06434`). The records are made when the career data is created
(`plan_setup`, `fcn_0365fb7d`, called by `process::ModeDataCreationThread`), for every
club that is not the user's and passes three tests on the team record, sorted
(`fcn_0365cd59` compares; order not read).

| offset | what |
|---|---|
| `+0x000` | club id |
| `+0x004` | kind 0 to 4. Set-up gives 1, 2 or 3 by the high part of the club id (1 for `0x72`, `0x78`, `0x7f`, `0xad`; 2 for 100 to 102, 108, 109; 3 for `0x10a9`; the rest of the switch is lost in the C). The kinds 1 and 4 change the search (9.5) |
| `+0x008` | 16 slots of `0x10` bytes, see below |
| `+0x108` | a byte: set to 0 when the slots are emptied (9.3), tested and set to 1 at `0x0365faa4` / `0x0365fb04` in `ai_candidates`. Meaning not read |
| `+0x109` | three spare bytes (9.3) |
| `+0x10c` | wait counter. Set-up: the running number of the club among the clubs of its level, divided by 10 |
| `+0x110` | "ready" byte |
| `+0x114` | **club level 0 to 9**: byte `+0xe` of the record `fcn_031b1c34(club)` returns. The number of clubs of each level is kept at `+0xd10118 + 4 × level` |

A slot: the player id pair at `+0`, a word at `+8`, a word at `+0xc`
(`0x630000` when empty).

| bits of the word at `+8` | what |
|---|---|
| 7-13 | position looked for; 13 = none |
| 14-21 | 1 = buy, 2 = **taken to be a loan** (it leads to deal type 2, which sets the player's loan mark) |
| 22-26 | state of the slot: 0 empty, 1 player chosen, 9 → 10 (a second way in, set outside the code read), 7 given up |

Set-up also marks players: in every club with more than 27 players that are not on
loan, up to three players of the sorted squad whose position field is not 0 (taken
to be: not goalkeepers) get a mark of `+0xb8`: mark 29 if a draw out of 13 is below
6, else mark 30.

### 9.2 When the steps run

`ai_transfer_step` (`fcn_03661f6b`, day begin, called by `fcn_0360a350`):

- **Planning and choosing** run on the stored date `+0xdcb68c`, on event 1 (first
  day of the season) and on event 30 (1 September, 1 February), if the byte
  `+0xdcb698` is set. In order: the wait counters (below), `ai_squad_counts`,
  `club_squad_plan`, `ai_pool`, `ai_fill_slots`.
- **Closing** runs on events 3 and 6 (the first day of each window) through
  `ai_close_slots(1)`, and from the day end (`fcn_0365df66`) on every day on which
  `day_state` is 2 or event 9 is on (window days) through `ai_close_slots(0)`.

Wait counters: every record is set ready. A club whose counter is 0 gets a new one
(the number of clubs of its level minus the count of such clubs so far); every other
counter goes down by one. `ai_fill_slots` serves only clubs whose counter is 0, and
**at most five clubs per call**. So the clubs of one level take turns. How often the
step is called again on such a day is not established, so the number of clubs that
shop per day is open.

### 9.3 Squad counts and the plan

`ai_squad_counts` (`fcn_0365cda9`) keeps one number per club: squad size minus the
players already promised away. `club_squad_plan` (`fcn_036602e5`, 392 lines) then
handles, per club:

1. The marks 29 and 30 of `+0xb8` are cleared for every player of the squad.
2. `squad_needs` (`fcn_0389440a`, 647 lines, read in part) copies the team and its
   tactics, takes out the players that carry a mark and have been at the club for
   more than 364 days and those with bit 31 of `+0xb4`, and returns entries of
   `0x10` bytes for the eleven positions of the formation (tactics record `+0x68`)
   and beyond: a player id and a position. Entries without a player are the
   positions the club lacks.
3. Surplus = squad size (`fcn_03888d9e`) − 23. While there is a surplus, players who
   are not in the list of step 2 and whose band (`fcn_0385400e`) is below 6 (below 8
   with a chance of 1 in 5 on the last day of a window) are marked: with a chance of
   1 in 5 mark 30, else mark 29. **Taken to be the club's list of players it lets
   go**; what tells the two marks apart is not established.
4. The positions without a player are written into empty slots of the plan record.
   Then, while squad size − marked players + new slots stays under 25, more
   positions from the list are added.

So a computer club aims at a squad of 23 to 25, keeps the players its plan names and
those of the top bands, and marks the rest.

More of the same function, from the disassembly (read for `MLTransfers.lua` version 6,
not run whole):

- It handles a club only if its wait counter (`+0x10c`) is 0, and at most five clubs
  per call, as `ai_fill_slots` does after it: the same clubs are planned and served.
- Before anything else `fcn_0365cc6d(plan, &1)` empties every slot whose state is not
  7, 9 or 10: no player, position 13, ages 0 to 99. It also sets the byte `+0x108` to
  0. So the slots of a club are made anew at every planning; a slot in state 1 from
  the time before is dropped.
- The list of step 2 is a vector at `[ebp-0x60]` (begin) and `[ebp-0x5c]` (end) of
  16-byte entries: player id pair at `+0`, a dword at `+8` with the **rating at the
  position in bits 0-6** and the **position in bits 7-13** (0 goalkeeper to 12 centre
  forward, the order of the edit file). The rating is put there by the loop at
  `0x03894bcf` with `fcn_03853b52(&id, &position, 2)`, the function `ai_pool` (9.5)
  calls with position 13 ("his own"): the same scale as the search lists. The first
  eleven entries are the eleven. An entry without a player holds the pair at
  `0x024feb04`.
- `0x036605a1`-`0x0366064c` copies the eleven without the goalkeeper to a second
  vector (`[ebp-0x48]`); `fcn_0365f4b8` at `0x03660985` sorts that copy by rating,
  lowest first. It is the list step 4 takes "more positions" from. **So the goalkeeper
  is never one of them**, and a club with 25 players or more gets no position at all
  unless a place of its eleven is empty.
- `0x0366085c`-`0x03660961`: the loop that writes the positions without a player into
  the first empty slots (run in the emulator on made-up frames, `sider/test_need.py`).
  A plan of kind 3 gets age 23 as the highest age of such a slot.
- Frame: `[ebp-0x50]` career data, `[ebp-0x4c]` the number of the club's plan record,
  `[ebp-0x20]` the record (reused as a pointer into the copy after `0x03660a04`). Both
  vectors are freed from `0x03660b93` on; `MLTransfers.lua` version 6 puts its call
  there.
- Spare bytes of the plan record: `+0x109` to `+0x10b` are 0 in all records of the
  four saves of `ML saves/`, and none of the 34 functions that use `0xccb80c` or
  `0xccb810` touches them (`plan_setup` and `ai_fill_slots` work on record `+ 4`, so
  their `+0x108` is the wait counter). `MLTransfers.lua` version 6 keeps a position
  + 1 and a rating in the first two.

### 9.4 The overall window by club level (proven)

| level | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| lowest overall looked for (`ai_min_overall`, `fcn_0365d12d`) | 47 | 51 | 55 | 59 | 63 | 67 | 70 | 73 | 76 | 83 |
| highest overall looked for (`ai_max_overall`, `fcn_0365d08d`) | 74 | 75 | 76 | 77 | 78 | 79 | 80 | 83 | 86 | 99 |

`tools/clubai.py`. The overall is the game's rating for the player's own position
(`overall`, kind 2). That the byte is a club level and where it comes from is read,
not proven.

### 9.5 The pool of players (`ai_pool`, `fcn_03661380`)

All players of the career are sorted into two sets of 60 lists, one list per
overall from 99 down to 40. A player enters only if

- he is not older than 36 (field `0x2b`; the test is made only for players whose id
  matches the pair at `+0xe4a528`, which is not understood further), and his status
  (`+0xb4` bits 0-3) is not 6;
- `fcn_03888145` allows him: status 0, 1 or 2; bit 31 of `+0xb4` clear; not on loan
  (bit 28 of `+0xb8`); his club keeps more than 16 players without the bit-31 ones;
  he is in none of the 70 deal records of the user (`+0xd06438`); he is in no other
  deal (bits 4-5 of `+0xb4`);
- **he does not play for the club fetched with `fcn_0381e2eb(…, 0x2100cc4)`, taken
  to be the user's club**: computer clubs do not pick the user's players on this
  way (offers for them go through the deal records of section 7);
- he has no club, or **his club's wait counter is 0 and it counts more than 23
  players** (disassembly at `0x0366176f`).

The overall used for sorting is lowered by 7 for a player who carries mark 29 or 30
(a listed player comes within reach of weaker clubs) and kept inside 40 to 99.

- **Set B**: players with status 1 or 2 (**taken to be players without a contract**;
  see the deal types in 9.7), and players whose overall is above the highest overall
  of their own club's level + 3 (never the case at a club of level 9).
- **Set A**: all the others.

Set B is searched first (9.6), so players who are too good for their club and
players of status 1 or 2 are offered before the rest.

### 9.6 Choosing (`ai_fill_slots`, `ai_candidates`, `ai_pick_candidate`)

`ai_fill_slots` (`fcn_03661b15`) goes through the slots of a club while squad +
open slots (states 1, 9, 10) is below **32** (`fcn_03889502`). For an empty slot
with a position it asks `ai_pick_candidate` (`fcn_03660c52`) with the window of 9.4
for the club's level; **if nobody is found and the slot asks for no status band**
(the low half of the slot word `+0xc` is 0), it asks again with the lowest overall 0
(the search then goes from 99 down to 41), ages 0 to 99 and no band. A slot that asks
for a band and finds nobody stays empty: there is no second search for it. A found
player is written into the slot with state 1 and "buy". (Corrected: an earlier text
said "no age limit was set"; the test at the second call is on the band.)

What asks for a band, from the plan function (`fcn_036602e5`, read, not run): a slot
of kind 1 gets band 6 on the last day of a window (31 January, 31 August), once per
club; a slot of another kind on that day becomes kind 1 with band 6 if the record's
`+0x114` is above 7 and a random test passes. Kind 2 sets the highest age 20, kind 3
sets 23. For the search a kind other than 0 is 4 with a chance of 50 in 100.

`ai_candidates` (`fcn_0365f5c2`) walks the lists from the highest allowed overall
down and takes **the first three** players who pass: not on loan, not of the two
clubs shut out for this search, not of the buying club, not in a deal, age inside
the two limits, position fits the slot (`fcn_0365d293`: the player's registered
position, or a position he can play), not already in a slot, and the two tests
`fcn_0388bce3` (by the leagues of the two clubs and the player's nationality:
taken to be the foreign-player rules; not read through) and `fcn_0388f107`. Set B
is searched first, then set A; clubs of kind 1 or 4 search only set A.

Four details, from the disassembly:

- The walk goes from the list of the highest overall down to the list **one above
  the lowest**; the list of the lowest overall itself is not searched (loop from
  `99 - highest` while below `99 - lowest`, `0x0365f643` and `0x0365fb69`). A level-0
  club so looks at 74 down to 48, and the second search at 99 down to 41. **Run in the
  emulator**: the whole function, entered through its two calls in
  `ai_pick_candidate`, with made-up lists (`sider/test_money.py`).
- In set A only (`0x0365f89e`-`0x0365f8ef`), with the status band of the player from
  `fcn_0385400e`: the band must not be below the number the slot asks for; if the
  slot asks for 7 or more, a player with a club must show 2 or more in `fcn_0364c9f7`
  (taken to be his years at the club); and **if the slot asks for nothing (0), a player with a
  club who has band 6 or more is left out unless he carries mark 29 or 30**. The
  second search always asks for 0, so it does not take the stars of other clubs from
  set A. Set B has none of these tests: players without a club, and players more
  than 3 points above their club's window, can be taken by any club in the second
  search.
- Goalkeepers only (`0x0365f920`-`0x0365fa4b`): if the slot's position is 0 and the
  player has a club, the function walks that club's squad (the club record from
  `fcn_03822969`; id pairs at `+0xf8`, count in bits 9-15 of `+0x328`) and counts the
  players whose registered position (`fcn_03117d0f`) is 0 and who are not in a deal
  (`+0xb4`, bits 4 and 5 clear). The player is skipped unless the count is **3 or
  more**: a club never gives up one of its last two goalkeepers. It is the only test
  that looks at the size of the selling club's squad by position; there is none for
  outfield players. (`sider/MLTransfers.lua` version 9 adds one for all four groups,
  `SQUAD_PRESSURE`.) Read from the disassembly, not run alone.
- `keeps` itself — how often the club refuses to let him go — is the same number for
  every day of the career and every buyer: nothing on this path reads a date for it.
  `MLTransfers.lua` version 9 draws the date in (`DEAL_MOOD`, the player, both clubs and
  the year and month of the search; 118 B at `0x03fc8910`, called from the module's own
  ceiling routine, no place of the game's code touched), so the same club does not answer
  the same way on two dates.
- No test reads a fee, a salary or a budget.

`ai_pick_candidate` puts the up to three candidates into a random order
(`fcn_0364d22e`, a shuffle with `rand`) and takes, in this order:

1. a player with mark 29 or 30;
2. a player with status 2;
3. a player with a mark for whom `fcn_0388cf3d` is true (never reached: 1 takes every
   marked player);
4. a player with status 1;
5. any other who has no club or whose club still has more than 23 counted players
   (the pool's count at `+0x7ac`, lowered with every player chosen), if
   - the list came from set B, or
   - the buying club is of level 9 and the slot asks for a band, or
   - the slot is of kind 1 and the buying club of level 8 or 9, or
   - the slot is of kind 4 and the player's band is below the buying club's level, or
   - the player's band is below 7 and the level of his club is below 8
     (`fcn_0365d775`: the level of his club; 0 without a club; 1 for status 2, 5 for
     status 1).

**If none of the three passes, nobody is taken** (the "no player" id of `0x24feb04`),
even when the lists hold more players further down: `ai_candidates` stopped at three.
So an ordinary player of a club of the first 20 (level 8 or 9) leaves on this way only
if he is listed, or to a slot of kind 1 or 4. Read in the decompiled code, not run.

The chosen player gets bit 5 of `+0xb4` ("in a deal", `fcn_0365d1cd`) and his club's
count goes down by one.

### 9.7 Closing (`ai_close_slots`, `ai_close_deal`)

`ai_close_slots` (`fcn_0365d9ca`) is skipped on the stored date `+0xdcb68c`. Called
with 0 (ordinary window days) it handles only the clubs whose wait counter is 0;
called with 1 (first day of a window) all clubs, but only the states 1 and 10. Per
slot, by its state:

| state | what happens |
|---|---|
| 1, 10 | `fcn_0365d3a3` gives the slot up (state 7) if the player's status became 3 or 4, if the squad would pass 31, or if the player is now in one of the user's deals (`fcn_03662383`, `fcn_03120625`). Otherwise the deal is closed if `fcn_0385a08a` is true (**taken to be: a transfer window is open**) |
| 9 | becomes 10; then as above, and closed at once on the last day of a window (31 January, 31 August; `fcn_0388c35c`) |
| 7 | the slot is emptied and the player's "in a deal" bits are cleared |

`ai_close_deal` (`fcn_0365d4a9`) sets the deal type and calls `complete_transfer`
(`fcn_0389840a(player, new club, &type)`):

| type | when | meaning |
|---|---|---|
| 2 | slot says 2 | loan (inferred) |
| 5 | player status 2 | signing of a player without a club (inferred) |
| 6 | player status 1 | the same for status 1 (inferred) |
| 11 | player status 4 | ? |
| 1 | else | transfer. The marks 29 and 30 of all players of the **selling** club are cleared if the player himself carried none |

Then the slot is emptied.

`complete_transfer` sends the news and messages when the user's club or one of the
user's deal records is touched, and hands the move to one of five functions; a move
between two computer clubs goes to `do_transfer` (`fcn_038913b5`, 745 lines, read in
part):

- **Fee, salary and years** come from the user's deal record if one exists for the
  player (`+0x28`, `+0x2c`, `+0x14` bits 8-11). Otherwise fee = `transfer_fee`
  (section 6.2, with its random change), salary = `salary` for the new club
  (section 6.1), years = `fcn_0388a1be` (section 7.3), at least 1.
- The player's years at the club (`+0xb4` bits 6-10) and his marks are cleared and
  the day is stored at `+0xdc`.
- By the kind of move (four cases): 1 transfer: out of the old squad
  (`fcn_03889d7e`), into the new one (`fcn_03889b6b`), team id `+0xd0`, salary
  `+0xcc`; 2 loan: the same and **bit 28 of `+0xb8` is set**; 4: bit 28 is cleared
  (return from a loan); 3: the player goes to the club id at `0x2521194` (taken to
  be "no club").
- `fcn_03889e24` is called around the move with the two clubs and the amounts. Read
  from the decompiled C: it books money only when the buying or the selling club is
  the club that `fcn_0381e2eb` returns for a fixed key (**taken to be the user's
  club**). Then `fcn_038aab52` writes one line (player id, amount with the sign of the
  side, kind) into a list of 100 lines of `0x28` bytes through `fcn_038a9c7a`. For a
  move between two computer clubs nothing is booked. No account, budget or balance of
  a computer club has turned up in any of the code read so far (the mode data was not
  searched for one): the one account known is the user's (`+0xdddfc4`, 6.4). `fcn_03888c69` works on a dated record of the player and was
  not read further.
- So, as far as read, **a computer club has no money**. Nothing in the choosing code of 9.5 and 9.6
  looks at a price: the choice goes by overall, level, age, position and squad size
  only, and the fee computed in `do_transfer` is paid by nobody and received by
  nobody unless the user's club is one of the two.

### 9.8 Other steps that end in `complete_transfer`

- `user_deal_step` (`fcn_0366365b`, 769 lines, day end, window days; 70 records of
  `0x1dc` bytes at `+0xd06438`, 11 states): read up to line 230. It sends messages
  to the user, so it is taken to work the user's deal list (offers for the user's
  players included). At the deadline of a deal: fail with 4 in 5 if the player's
  value at `+0xb4` bits 23-29 is below 30; fail if `fcn_0388cca1` < a draw from 0
  to 99; else success if a draw from 0 to 99 is below
  `{10, 30, 100}[class] + (5 − years at the club) × 10` (class from
  `fcn_038b1433`). On success the salary is the larger of the `salary` formula and
  the record's figure. The rest is not read.
- `fcn_036e2d84` → `fcn_036e2557` (320 lines; event 8; salary, `complete_transfer`)
  and `fcn_036e067a` (232 lines; runs every day-end; tests events 5, 13 and 15
  inside): read in part — section 12.4
  (the renewal write, the offer states 1 and 5).
- `move_players` (`fcn_0389734b`, 466 lines) is the only function found that writes
  the squad count of a team record together with the squad list. It has two callers:
  the day end (event 8, team 4971) and `fcn_0387585e`.

### 9.9 What this means in play

- A computer club has no account that was found (9.7). It shops by **level**, not by money: a level-9 club looks at overall
  83 to 99, a level-0 club at 47 to 74 (9.4). `sider/MLTransfers.lua` adds a
  highest value per level, which gives way for a club in need (9.10).
- It takes **the best three that fit** and prefers listed players and players
  without a club among them (9.6). In one window read from two saves 506 of 511
  signings were players without a contract (9.11).
- A player leaves a computer club on this way only if that club counts more than 23
  players; those more than 3 points above the top of their club's window are looked
  at first (9.5).
- Deals are chosen at the start of the season and on the day after each window, and
  close when the next window is open (9.2, 9.7). Squads end between 23 and 32.

### 9.10 A price ceiling by a module (`sider/MLTransfers.lua`; in `sider/MLMoney.lua` in versions 5 and 6)

The ceiling was written by `MLMoney.lua` in its versions 5 and 6. Since version 7 of
`MLMoney.lua` it is written by `MLTransfers.lua` (version 1), with the same bytes at the
same addresses as version 6; "version 6" below is that state. `MLTransfers.lua` runs
after `MLMoney.lua` and uses its value routine.

The module adds one test to `ai_candidates`, at `0x0365fb0d`, where a player who
passed everything is added to the list (`mov ecx, [ebp + 0x24]; push esi; call
0x041293c0`; only the jump at `0x0365fb02` leads there). The nine bytes become a call
to a routine in unused memory (version 6: `0x047d3c84`, at the end of section
`.xcode`; version 5: `0x047b0162`), which

1. takes the player record from the function's local `[ebp - 0x28]` (written at
   `0x0365f6e3`, read again at `0x0365fa51`);
2. looks at the return address of `ai_candidates`. Only if it is `0x03660d58` or
   `0x03660db9` (its two calls in `ai_pick_candidate`; no other call was found) it
   reads from that function's frame the club level (`[[ebp + 0x1c]]`, the number
   `ai_fill_slots` took from the club's ranking record, byte `+0xe`) and the byte
   `[ebp + 0x1b]`, which `ai_pick_candidate` sets to 1 when the lowest overall handed
   in is 0: the second search;
3. fetches the rating as the fee function does (`0x03853b42(record, &13, 2)`) and the
   value from the module's value routine;
4. in the second search refuses a rating above the top of the level's window (9.4);
5. refuses a value above the ceiling of the level (version 5), or above the club's
   limit for this player (version 6, below);
6. goes on to `0x041293c0` (taken) or drops its return address and jumps to
   `0x0365fb28`, where the game's own failed tests go (refused).

With a level outside 0 to 9 or another return address the player is taken as in the
game. Settings: `CEILING` (ten amounts by ranking group) and `CEILING_RATING` (step
4). **Run in the emulator**: `ai_candidates` whole, with and without the change,
against `money_cave.candidates`. **Not run**: `ai_pick_candidate`, `ai_fill_slots`
and everything above them, so that the level and the search byte are where step 2
reads them rests on the disassembly of `ai_pick_candidate` (`0x03660c83`-`0x03660caa`,
`0x03660d27`, `0x03660d88`) and on `ai_max_overall` reading the same argument at
`0x03660c88`. Not known: how often the first search finds nobody, and what the
ceiling does to squad sizes over seasons.

**Version 6.** Version 5, played by hand, gave fewer transfers than the game alone.
The cause was not found. Step 5 now compares a price with a limit, both made in the
routine (whole numbers, each division drops the remainder):

```
limit = ceiling of the level
in need:  limit = limit * (100 + CEILING_NEED) / 100
h     = ((player id, 16 bits) ^ (player id, 32 bits) * 0x01000193 ^ club id * 0x9e3779b1) * 0x85ebca6b >> 24
limit = limit + limit * (h * CEILING_STRETCH) / 25600
price = value * CEILING_FREE / 100      status 1 or 2
        value * CEILING_LISTED / 100    else, with mark 29 or 30
        value                           else
refused if price > limit
```

"In need" is the second search (the byte of step 2) or a slot that asks for a status
band (`[[ebp + 0x30]]` of `ai_candidates`, its last argument). The buying club is the
first number of the plan record (`[[ebp + 0x18]]`). `h` is 0 to 255 and fixed for a
player and a club, so the answer does not change from day to day and differs between
two clubs of one level. Defaults: stretch 50, need 30, listed 70, free 50; with 0, 0,
100, 100 the routine decides as version 5. Step 4 is not moved by any of this.
**Run in the emulator**: `ai_candidates` whole and `ai_pick_candidate` from its first
instruction to the end of its two searches (`0x03660dce`), against
`money_cave.candidates`. **Not run**: the choice among the three (9.6) and everything
above.

One thing the reading of 9.6 says about the lost transfers, not measured: when none
of the three candidates can leave his club, the game's second search starts at 99 and
meets other players; with step 4 it starts at the top of the club's own window again
and can meet the same three. `CEILING_RATING = false` switches step 4 off for every club; a persona with `rating = false` switches it off for itself (Galactico and Retirement team).

The module books no money. A computer club still has no account (9.7).

### 9.11 One window read from two saves, and version 2 of `sider/MLTransfers.lua`

Level: the counts are **read from two save files** of one career (Athletic Club, first
season, 1 July and 15 September 2024, `MLMoney.lua` 7 and `MLTransfers.lua` 1 in use;
`ML saves/`). The player records were compared in the unpacked mode data; the fields
are those of 13.

| | |
|---|---|
| signings by the 498 computer clubs | 511 |
| of them players without a contract | 506 |
| of them from another club | 5 |
| players with mark 29 or 30 before / after | 816 / 1,548 |
| marked players who moved | 0 |

(Two of the 511 and of the 5 were bought from the user's club.)

So nearly every signing is a free agent and the lists of 9.3 grow without being used.
The reading of 9.5 and 9.6 gives two causes; neither is the price ceiling:

- `ai_pick_candidate` searches the set of players without a contract and of players
  who outgrew their club first, and the other set only if the first gave nobody. After
  the end of the contracts the first set is never empty.
- For a player of the other set `ai_pick_candidate` asks after `ai_candidates` has
  listed three whether he may go: the buyer's level is 9 and the slot asks for a band,
  or the plan's kind is 1 and the level at least 8, or the kind is 4 and the level above
  the player's band, or his band is below 7 and his club's level below 8. If none of
  the three may go, nobody is signed for the slot.

Version 2 of `MLTransfers.lua` works at the same place as 9.10 (`0x0365fb0d`) with a
longer routine (1,413 bytes at `0x047d49d0`, tables from `0x047d4200`, in the unused
rest of the page of section `.data1`). Before the ceiling it

1. asks the question above, and the pool's count of more than 23, before the player is
   listed (`SELL_SIDE`), and lets the selling club keep a share of its players;
2. lets the buying club know only a share of the players (`SCOUTING`);
3. gives each club a persona (`PERSONA`): a draw from position, club and date says in
   which of three places it looks for that position on that day (no contract, marked
   29 or 30, other players of clubs) or that it does not buy; the second search looks
   in the next place; ages; a rating seen with an error; a lowest and a highest rating
   against the rating of its first eleven, which is worked out from the points of its
   ranking record (mean of the best eleven of the 499 ranked clubs of the save ≈
   0.0533 x points + 9.45);
4. before all of these, refuses a player with a contract whose club id and the buyer's
   club id are one of up to 64 pairs (`RIVALS`).

The persona is named per club id or drawn by level. All it needs beyond 9.10 is read
from the frame of `ai_candidates` (date `[ebp - 0x24]`, pool `[ebp - 0xc]`, mode data
`[ebp - 8]`, position `[ebp + 0x14]`) and with the game's own functions for a player's
club (`fcn_0382b087`), his band (`fcn_0385400e`) and the ranking record
(`fcn_031b1c34`, which returns the first record for a club that is not ranked). The
steps and every address are written out at the top of `sider/money_cave.py`;
`sider/README.md` has the settings.

**Run in the emulator** as in 9.10, against `money_cave.accepts`, and **in the game**:
a second pair of saves (`ML saves/2nd test/`, a new career with SSC Napoli, 1 July and
after the window, `MLMoney.lua` 7 and `MLTransfers.lua` 2 with the settings of the
file). `python3 sider/window_report.py <exe> <before> <after>` reads a pair; the
numbers below are its output for the two pairs. Computer clubs only; what they took
from the user's club is counted apart (2 and 4 players).

| | version 1 | version 2 |
|---|---|---|
| signings by the 498 computer clubs | 509 | 430 |
| players without a contract | 506 | 176 |
| listed (mark 29 or 30) | 0 | 40 |
| other players of clubs | 3 | 214 |
| clubs that signed / clubs that sold | 230 / 3 | 221 / 172 |
| marked players before / after | 816 / 1,548 | 816 / 1,288 |
| mean age / mean rating of the signed | 30.1 / 75.2 | 27.3 / 71.4 |
| rating minus the rating of the buyer's eleven, mean | +3.9 | +0.3 |
| the 19 or 20 players without a contract of 80 and more: signed by a computer club | 14 | 2 |
| signings by the first twenty clubs | 8 | 5 |
| clubs with fewer than 23 players before / after | 49 / 25 | 49 / 26 |

That the routine decided the second window is seen in the steps that need nothing but
the two clubs and the player. "By chance" is the number a club that does not look
would pass; the first window, played without these steps, is the control.

| step | version 2: passed | by chance | version 1 (control) |
|---|---|---|---|
| scouting, players without a contract | 176 of 176 | 75 | 241 of 506 (chance 248) |
| scouting, other players of clubs | 203 of 214 | 119 | |
| the seller keeps, signed in July | 95 of 98 | 75 | |
| prestige (rating not above eleven + `prestige`) | 430 of 430 | | 195 of 509 |
| price under the ceiling, club in need | 428 of 430 | | 381 of 509 |
| age outside the range | 42, all 42 at clubs under 23 players | | 234, 49 of them |
| a pair of `RIVALS` | 0 of 254 | 0 to 1 | |

16 of the 430 (4 %) fail scouting or the seller's share; all 16 had a contract and were
not marked on 1 July. The saves do not say why. Two readings fit: 724 players were
marked during the window and a marked player skips both steps; or the choosing code was
entered from a caller other than `ai_pick_candidate`, which the routine lets pass.
The last signing is dated 30 August, so the memory at `0x047d4200` held through the
window.

What the second window also shows:

- **Squads of 32.** 99 of the 498 computer clubs, 15 of the 19 among the first twenty,
  start with 32 players, the most a club holds. Such a club signed nobody in the first
  window (0 signings, 2 players lost). In the second these 99 clubs lost 88 players
  and signed 4. This is the database, not the routine.
- **No player of 85 or more moved** in either window. Of the 130 players of 84 and
  more on 1 July, 111 are at clubs of level 8 or 9, which the rule of 9.11 above does
  not let sell, 3 have no contract.
- **The best players without a contract stay without a club.** For a player of 84, 49
  clubs pass `prestige`, 35 of them the price, 24 of those know him, 12 of those have
  fewer than 32 players, 7 of those pass the age step; then come the draw of the place
  and the slots of the plan.
- 185 of the 254 moves between computer clubs go to a club lower in the ranking, 69 to
  a higher one; 25 sellers are of level 8 or 9.
- The 816 players marked on 1 July are weak (none above 74, 658 below 65), so only the
  lowest clubs take them: 31 of the 40 went to clubs of level 0.
- Donyell Malen went from AS Roma to FC Bayern München in both windows.

Not established: the winter signings; what the fees were (the saves were not read for
money); a second season.

**Version 3 of `MLTransfers.lua`** (emulator only, not played). Same place, routine of
1,520 bytes at `0x047d49d0`, five numbers at `0x047d4fec`; it now uses the page up to
`0x047d4fff`. Three additions, made because of the window above:

- Of the 254 players sold, 131 were among the best eleven of their club (42 more among
  places 12 to 18): the selling club kept every player with the same chance. Now
  `keeps` rises by 12 percent for each rating point a player stands above "eleven of
  his club minus 4", unless the buyer's eleven is 2 or more points better
  (`KEEP_BEST`). The rating of both elevens is worked out from the ranking points as
  before. On the save of 1 July the model lets a club part with 25 percent of its best
  eleven instead of 71.
- A player rated 80 or more skips the scouting step (`KNOWN_FROM`): for the 19 best
  players without a contract the clubs that pass every step that does not hang on a
  slot rise from 7.4 to 19.7 on average.
- The two ages of a persona are moved by -2 to +2 years, by a draw from the club's id
  (`AGE_SHIFT`).

Two personas were added and some numbers changed; `sider/README.md` lists them. Whether
a played window comes out as the model says is not known.

**Version 4 of `MLTransfers.lua`** (emulator only, not played). Routine of 1,555 bytes
at `0x047d49d0`, seven numbers at `0x047d4fe4`; one byte of the page is left. Two
additions to the routine:

- A player whose popularity (the 12 bits from bit 11 of `+0xb4`) is 700 or more skips
  the scouting step as well (`KNOWN_FAME`). In the save of 1 July the popularity runs
  from 0 to 1,110, the median is 250, and 395 players have 700 or more; 109 of them are
  rated under 80 and all of those have a club.
- For a player without a contract `strict` of the buyer's persona counts 50 percent
  (`STRICT_FREE`): he is refused for his age if 100 x the draw is below `strict` x 50.

`keeps` of the personas Galactico, State-backed and Old-money is 50 (was 70, 70, 60).
`sider/README.md` has what the model gives for these and why two other suggestions
were not taken.

## 10 Team strength

Level: **read**.

`team_strength_of` (`fcn_03865b0a(&club, &kind, …)`, 34 callers) collects one value
per player of the squad (up to 32) and hands them to `team_strength`
(`fcn_04067cfa`):

```
sort the values, highest first
s = sum of the first 11
kind 6 (overall):  s / 11, limited to 40 … 99
other kinds:       s / 11 (rounded up in one mode), limited to 1 … 9, times 10
```

For kind 6 the value of a player is his overall rating at his best position with the
condition arrow (`fcn_03838c18`, the rating code of `NOTES.md`); for the other kinds
`fcn_03865a43(player, kind) / 10`. So a club's strength is the **mean rating of its
eleven best players**, whatever their positions.

## 11 Team roles

Level: **read** in part.

The role of a player is the byte at `+0xc4` (1 to 22; 0 and 23 = none) with a level 1
to 3 in `+0xb8`. Table `0x0216f85c` has one row of `0x14` bytes per role: three effect
numbers (10 = none) and a kind (appendix E). `role_effects` (`fcn_038ba942`) lists the
effects of a role.

`role_multiplier` (`fcn_038bb0f0(club)`) returns a factor for a club, starting at 1.0.
For one player of the squad (the index is the byte `+0x271` of a second club
record, taken to be the captain) the effects of his role count:

- effect 3: × (1 + 0.05 × level) → 1.05, 1.10, 1.15;
- effect 4: × 1.3; effect 5: × 1.4;
- and for every player whose role has kind 6 (role 16) and who has an entry in a second table
  (`fcn_0329d8e5`): a 7-bit value below 51 → × 0.7; 56 to 60 → × 1.1; 61 to 65 → × 1.2;
  66 and up → × 1.3.

What the factor is applied to (one caller, `fcn_038b4368`) is not read. Roles also raise the salary (section 6.1).
`menu::ModeMLTeamRoleList` is the screen; `fcn_038bbe67` (222 lines) and
`fcn_038b9378` (191 lines, a table of dates at `0x0216f518`) assign roles. Not read.

## 12 Growth, team spirit, youth, retirement

Level: the growth system **read and run in the emulator** (November 2026, section
12.2); whether the game keeps a potential for a player **read** (below);
contracts and willingness **read** (section 12.4).

**No potential was found.** The player record of the edit file has no such field
(`output/edit_fields.tsv`); field `0x2e` of the mode's record is a status band. Age is
field `0x2b`; `fcn_036236a2` raises it once a year. Abilities are raised by
`fcn_03625c10` and `fcn_038b2fc4` in fixed amounts; the one byte argument of
`fcn_03625c10` that could have been a rate is a constant of its caller (`0x3c`). So
what a player becomes is a matter of his age and of what he plays, not of a stored
number, and a module cannot read "potential" from the game. `sider/MLMoney.lua` uses
the rating a player has at his age in its place (6.6). Of the functions named in the
table below, `fcn_038b805c`, `fcn_038679a9`, `fcn_0360e02f` and `fcn_0360f0fc` were
read far enough to see that they are not the growth arithmetic (nor is
`fcn_0360f928`); `fcn_038b9827` belongs to the match day and sets field `0x60`.

| topic | where to start |
|---|---|
| growth | `process::CmnGrowthCheck` (`fcn_0360f02d`, `fcn_0360f0fc`), `process::CmnSeasonGrowthCheck` (`fcn_0360df60`, `fcn_0360e02f`), `process::InfoNewsGrowth`; `menu::MenuModeGrowthReport`; `fcn_038b805c` (15 callers), `fcn_038679a9` (16 callers). Large bodies next to the role code, purpose not established: `fcn_038b9827` (736 lines; called from the day-end step `fcn_036365e6`; constants 0.5, 2, 3, 16; random numbers; tables `0x0216f510`, `0x0216f518`) and `fcn_038b765b` (156 lines; constants 0.7, 3.1, 100) |
| report day | event 48: `fcn_0363beba` |
| team spirit | read: section 12.1 |
| youth | strings `PlayerList::CreateObjectYouth` (`0x01f69540`), `ML/MLYouthMemberList` (`0x01f69560`); no class of its own in the type records; the rule that makes youth players is not found |
| retirement, new players | string `RETIREMENT_PLAYER` (`0x01f21500`); on the first day of a season the Become a Legend branch of the day begin sets a mark on the user's player from age 37 (from 36 with a condition); the Master League rule is not found |
| contracts | **read: section 12.4**; events 12 to 15 on 30 June and 31 December: `fcn_036e1665` (405 lines), `fcn_036e20d2`, `fcn_036e067a`, `fcn_036e1568`; string `PlayerList::CreateObjectUpdateContract`; years of a deal: `fcn_0388a1be` (96 lines, 9 callers) |
| draws, titles, awards | draws, events 32 to 39: `process::ProcessCmnLotCheck` (`fcn_035e6c9a`), `fcn_036cdb49`; titles, events 41 to 44: `fcn_0362eb70`, `fcn_036696e1`, `process::SpecialTitle…`; award holders: `fcn_0318c209` (12 callers); the player-of-the-year decision itself is staged by `fcn_03669c92` and widened to the user squad by `sider/SeasonAwards.lua` |
| news, staff reports | `process::InfoNews…`, `process::InfoStaffReportML`, `process::InfoEventML`; `fcn_031538bf(…)` posts a news record (section 17); `fcn_038551f2(&kind, &value)` was earlier called a news poster here — it is an 85-case career-stats counter switch, not news |

### 12.1 Team spirit

Level: **read** (November 2026, C and disassembly); the value function and the match
set-up were run in the emulator on a made-up player (`sider/test_spirit.py`). Nothing was
seen in the game. `sider/MLTeamSpirit.lua` switches it off for Master League.

**Where it counts.** `fcn_038ddff7` is the gate: the mode number is `0x13` (Master
League) or `0x34` to `0x3d` (kind 21, taken to be myClub: its branch uses the strings
`teamSpirit_full`, `teamSpirit_decrease` of the myClub screens). Outside it every value is 99.

**The value of a player**, `fcn_038df4c9(player, his 14 bytes, the club's tactic flags,
position, flag, formation, team, list)` -> 1 to 99:

- `fcn_038ddcd2`: the player has two bytes for each of the club's seven tactic settings,
  one per option; the byte of the option the club uses counts. In the emulator seven
  equal bytes `n` give `n`.
- `fcn_038dddae`: plus 10 for each setting where player field `0x3a` (taken to be the
  playing style) has a mark in table `0x02171450`.
- `fcn_038ddee8`: times 1.0, 0.8 or 0.5 for a position he plays at A, B or C.
- Master League (`mode_kind` 12) only: `fcn_038defb9` adds a list of numbers from the
  match object (`+0x4ec4` count, `+0x4ec8`) and one more number, each times a factor of
  1 to 5 that is larger for a low value; cap 97, or 98 / 99 when that last number is 5 or
  10 (`fcn_038b6e0d(8)`, `(9)`: taken to be role effects 8 and 9 of appendix E). What
  fills the list is not read. A flag byte per team (match object `+0x4dbc`, set by
  `fcn_038df8fe`) cuts the value to a tenth first; what it stands for is not read.
- Master League with a career loaded: **only a player of the user's club gets this
  value** (`fcn_03854677`: he is in the squad of the user's club, and the club in his
  match record, `+0xa8`, is that club); every other player gets 99. That branch starts at
  `0x038df6c1` (`mov eax, [ebp + 0x24]`, the first of the seven arguments of
  `fcn_038df383`), and it is reached from three places: from the test of the two flags at
  `0x038df6ab` and twice from the way of a mode without a career (`0x038df789`,
  `0x038df7b1`), which looks for the player among the two teams of the match. Version 2
  of `sider/MLTeamSpirit.lua` writes twelve bytes there: `mov al, <value>`, the three pops
  the branch owes (`pop ebx`, `pop edi`, and the `pop esi` at `0x038df7a5`, followed by
  `mov esp, ebp`, `pop ebp`, `ret`), and a jump to that `pop esi`. Version 1 jumped five
  bytes at `0x038df528`, before the flags are worked out, to the `return 99` at
  `0x038df7a1`.

**The team value** on the game plan screen (`fcn_0431a07c`, strings `gmPlanTeamSpirit`,
`gmPlanTeamSpiritValue`; arrows by `fcn_04319974`): `fcn_042f18d5` -> `fcn_042f1263`, the
mean of the values of the eleven lineup places (of three formations when
`fcn_042f8fd7(team)` says so). After a played match `fcn_0360fcbc` keeps it in the bytes
`+0xe4c1da` / `+0xe4c1db` (and team strength in `+0xe4c1dc` / `+0xe4c1dd`); the menu
(`fcn_0329dbd9`, `fcn_0329dd72`) reads them only to show a change. `fcn_0368ac2a`, a
news text builder, tests the value against 66; not read further.

**Played match.** The match set-up `fcn_04177a65` (callers `fcn_0417e90f`,
`fcn_0417f2fa`, `fcn_04192ea0`) stores the value for 3 formations x 13 positions at
team block `+0x56 + formation x 13 + position` (`fcn_02f7d861`; read by `fcn_02f7d891`).
`fcn_02f903a7` runs per player during the match: with value `v`,

```
t = 0.65 x clamp((v - 10) / 40, 0, 1) + 0.35 x clamp((v - 50) / 49, 0, 1)
factor = 0.70 + 0.30 x t          v <= 10: 0.70    50: 0.895    80: 0.96    99: 1.00
```

and 22 ability bytes of the match (indices 20 to 35, 37 to 42 of table `0x01f41a50`) are
multiplied by it and by five other factors, then kept inside 40 to 99
(`fcn_02f7e623`). By the tables `0x0256f6d8`, `0x021629f0`, `0x02164500` and the names of
`tools/overall.py` these are attack, defence, goalkeeping, dribbling, ball control,
finishing, low pass, lofted pass, header, ball winning, place kicking, swerve, reflexes,
catching, clearing, coverage, speed, body control, physical contact, kicking power,
explosive power and jump; stamina (index 43) is not among them. One player picked by
`fcn_0308ccf4` is spared; who that is, is not read. `fcn_0308d992` gives the mean value
of two players to six places of the match AI (limits 50 and 80); what they decide is not
read.

**Skipped match.** None of the simulation functions (`fcn_03708fd5`, `fcn_03708de9`,
`fcn_03707a1f`, `fcn_03705feb` and what they call) reaches a team spirit function; they
use `team_strength_of` (section 10).

**`sider/MLTeamSpirit.lua` version 2** answers a value of the club's own, 90 to 99, in the
place of the value of the branch: it walks the match records (section 5.1) for the last
five matches of the user's club, the highest round of its cup and the places in its
league, and sets the byte at `0x038df6c2` before every match from the rules at the top of
the module. Over 90 to 99 the factor is 0.981 to 1.00, so the effect is there and does not
bite. Which match it is, it is told by Sider: `ctx.match_id` is the number of the match
record (the same word the game gives `match_record`), so the record answers the
competition and the round of the match; the kind of that competition — a league or a cup —
is then read from the competition record that carries its number, as `fcn_03822ab9` does.
Sider's `ctx.tournament_id` is not used for it: that number is one of the game's own
(`fcn_04062701`, section 5.1) and the records do not carry it.

### 12.2 The growth system

Level: **read and run in the emulator** (November 2026, disassembly + `sider/growth_cave.py`,
`sider/test_growth.py`).

**Who grows.** The mode keeps a growth record for about fifty players only: the user
squad and the youth team. The records live in a 50-entry container at mode data
`+0xd10140` (entry stride `0x204` at `+0x493ec`). `fcn_0313b4b5(id_lo, id_hi)` with
`ecx` = the container answers whether a player has one; `fcn_031207c6` (same arguments)
returns it, or the dummy entry at the table base when he has none — it never returns 0,
so the test is `fcn_0313b4b5`. Every other player of the game (19,871 of 19,921 in the
test save) is frozen: he is never awarded anything.

**The record.** `exp int16[98]` at `+0x16` and `carry int16[98]` at `+0xda`, both
indexed by the field selector; pending growth events at `+0x19e` (a counter, filled
with 10); appearances of the current cycle at `+0x1a0`; cumulative appearances at
`+0x1a4`.

**The award.** `fcn_038b2fc4(rec, &field, &exp_f32, kind, news)`, cdecl. `exp` is a
float; guards: selectors `0x1e`/`0x2a` are special, the ability must be under 99, the
exp under 40 after scaling. The exp goes to `carry[field]`; `fcn_036216e9` turns carry
into levels (1000 exp = 1 level, the remainder stays in `exp[field]`); the ability is
set with `fcn_038281b0(field, value)` (`ecx` = record); `news` asks for an entry at
mode `+0xd5f9f4`. Run in the emulator: exp 1000, kind 0, news 1 → one level. Negative
exp is the game's decline award and removes levels the same way.

**The driver.** After a match `fcn_03626f8d` counts an appearance (`+0x1a0`,
`+0x1a4`) and, when `+0x19e` is not empty, calls the distributor `fcn_03625c10` once
and takes one event off. The distributor sorts the club's players by rating into
quartiles (band from `fcn_0329d810(&id)` age getter: `([age] / 0x3c) or 0`): a player
with a record gets tier exp through `fcn_038b2fc4` (under 0x38: 140/100/70/40; under
0x41: 210/140/100/70; else 250/210/140/100 by band), the user's second pass gives
`1000 - exp` to the top exp fields; a player without a record gets the direct setter
`+{2, 1, 1, 0}` by band, cap 99. The day step `fcn_0362752f` rolls the training table
`0x20fe140` (22 rows: age, gk flag, rate; gate selector `0x5e`) and fills `+0x19e`
with ten events, with a staff report: at 9 left the report is posted (news `0x31`), at
5 the setter gets `0x13`, at 0 the setters `0x12` and `0x13` run and `+0x1a0` is
cleared.

**The after-match training step.** For every player of a played match (event 13 of
the day, `fcn_03627f02`'s branch) the game runs, in order: `fcn_03879434` computes a
minutes factor; `fcn_038b4368` accumulates match data; then the three training
awards -- `fcn_036225f8` (individual focus, the setting at mode data `+0xd62a8c`,
a menu code 1-13 that `fcn_038547ee` maps to a training category), `fcn_0362274d`
(team focus, the coach setting at `+0xd62a88`, one of 0x42-0x5d) and `fcn_0362288c`
(the two regime meters, selectors `0x1e`/`0x2a`, capped 0-3) -- and finally
`fcn_03626f8d`, the appearance counter.  The focus paths scale their exp by the
player's position versatility (table `0x0216da18`, 13x13 rows of rate/10, factor
1.0-6.0, `fcn_038b12a2`) and by the coach level (byte at `+0xd62a83`, table
`0x0216dcf4`, `fcn_038b1393`), and turn it into levels with `fcn_036216e9`
directly -- the exp award is not involved.  `fcn_0362288c` awards
`0.3 x regime x minutes` to the meters through `fcn_038b2fc4` with kind 2 (no
news).  The exp award's own guards: selectors `0x1e`/`0x2a` accept values 0-3 only,
and a negative exp that would take an ability below 41 does not run at all -- the
vanilla decline never breaks the 41 floor.

**The season walk.** `fcn_036236a2` raises the age of every player once a season: it
walks the player array at mode data `+0` (stride `0xe0`, count at `+0x5fecdc`, a dummy
record follows at `+0xed3620`), skips records with id high word 0 (when
`[0x24fe518]` is 0), the two global club ids (`[0x24fe514]`, `[0x24fe518]`) and types
5 and 6 (`[+0xb4]` bits 0-3), and calls the setter with selector `0x2b` for each. The
`mov edx, [0x24fe518]` at `0x0362373a` is the last instruction of the loop body before
the branch back — the hook site of the module below (`esi` = the record).

**The player record of the mode** (the case handlers of the getter `fcn_038278b0`,
jump table `0x0382801c`; the setter `fcn_038281b0` writes the same slots, `ecx` =
record): 7-bit abilities packed four to a dword — `rec+0` bits 24-30 atk, bit 31
registered; `rec+4` top nibble position (0 CF … 12 GK), then def, gk, drib,
ball_ctrl; `rec+8` finish, lowpass, loftpass, header; `rec+0xc` ball_win, place_kick,
swerve, reflex; `rec+0x10` catching, clearing, cover, speed; `rec+0x14` body_ctrl,
phys, kick_pwr, exp_pwr; `rec+0x18` jump, stamina; `rec+0x1c` bits 7-12 age, bits 0-6
fitness; `rec+0x2c` the id (low, high). The overall rating of a record:
`fcn_03838c18(&id, &slot, 0)`, cdecl, result in `al`.

### 12.3 A Sider module that gives every player an age curve

`sider/MLGrowth.lua` (version 8) changes four places in the running game; what it
writes and why is in `sider/growth_cave.py` (its Python is the reference the test
compares the machine code with), `sider/test_growth.py` runs the game's own award,
training and season-walk code with the changes in the emulator, and
`sider/growth_twin.py` replays the season walk over the whole database for twenty
seasons and checks the outcomes the tables were solved for.

- **Hook A, the exp award** (`fcn_038b2fc4` entry, `0x038b2fc4`): before the function
  runs, the exp argument is multiplied by the age curve (x1.50 at 15-17, x1.25 at
  18-21, x1.00 at 22-24, x0.75 at 25-27, x0.50 at 28-29, x0.25 from 30), by the
  potential scale `min(1, (99 - rating [+4 when rating >= 75 and age <= 21]) /
  margin(age))` with margins 25/19/12/5/1 from 15/18/21/24/27 on (0 below 15 and from
  53 on: no growth), and, for a player with a growth record, by his playtime of the
  cycle (`0.5 + 0.5 x min(1, appearances / 20)`, 20 for a player without one). The
  rating is the game's own (`fcn_03838c18`). Negative exp (decline) is multiplied by
  0.25, except the physical fields — speed, body balance, physical contact, explosive
  power, jumping, stamina — from 31 on, which decline in full. Guards, carry, levels,
  news and reports run as before.
- **Hook B, the season walk** (after the age setter call, `0x0362373a`): every player
  without a growth record — the frozen 19,871 — gets a season of a factor model on the
  attributes his position is actually rated by (the game's own weight rows `SIX`),
  plus one decline point a season from each of five families. Everything is a pure
  function of `(player id, age)` — an LCG-style hash chain, no stored state:

      points = BASE(age, archetype) x TRAJ(form) x PLAY(role) x HEAD(ceiling)

  `BASE` is `PHASE[arch][age - 15]` in 16ths of a point (early / normal / late /
  limited archetypes; no season from 33 on); `TRAJ` turns an AR(2)-shaped form
  (`0.5 u(age-2) + 0.3 u(age-1) + 0.2 u(age)`) into eighths of a season, with a
  consolidation season after a breakout and a ceiling penalty for two slumps before
  20; `PLAY` is the season's role (starter to fringe) from the same byte; `HEAD` is
  `min(8, ((99 - value) x talent) >> 4)`, zero at the personal ceiling and, above
  86/89, for most draws (the scarcity gates). A per-attribute draw decides +2, +1 or
  nothing. Players with a record are left to hook A.
- **Version 2, hook A fix**: kind-2 awards (the regime meters of the after-match
  step, which the game already scales by minutes played) no longer get the playtime
  factor on top -- the minutes were counted twice.
A twenty-season replay of the hook B model over all 19,921 players of the test edit
(`python3 sider/growth_twin.py <exe> <edit> 20`) lands in the bands the tables were
solved for: career gain (first season to peak) +18 for the elite, +10 for the regular,
+6 for the squad and +3 for the limited; peak age 27; the elite (86+) 0.96-1.58 per cent
of the population at every season mark; and a league mean that moves 0.014 a season
from season 9 on. The ~50 players with growth records follow hook A instead, which
hangs on matches played and cannot be replayed from a save.

The module uses the free gaps `0x047d5b8c`-`0x047d5bdf` (the curve routine),
`0x047d6377`-`0x047d63f7` (the exp award), `0x047d6e50`-`0x047d6ec3` (the award
arithmetic), `0x047d6efe`-`0x047d6f4c` (the training scale), the `.trace` page behind
the day step `0x02e8b198`-`0x02e8b9b8` (the hash chain, the season walk and its
tables), and the `.text` page tail `0x0298c200`-`0x0298c2eb` (236 bytes of tables),
all zero-checked first; see the memory map in `sider/README.md`.

### 12.4 Contracts: renewal and willingness

Level: **read** in the C of `fcn_036e1665`, `fcn_036e20d2`, `fcn_036e1568`,
`fcn_036e0e1d`, `fcn_036e067a`, `fcn_036e2557`, `fcn_03664a3d`, `fcn_03663219`,
`fcn_03662f63`, `fcn_036623d3`, `fcn_038ace2a`, `fcn_0389b3f8`, `fcn_0389bd94`,
`fcn_0389c563` and `fcn_036e23e7`; not run. What sits behind `complete_transfer`
(`fcn_0389840a` → `fcn_038913b5`) is not read, so the kinds 1, 7, 8, 9 and 16
below are names only.

**Two fields this section uses.**

- **Bit 31 of `player + 0xb4`**: "leaves at the coming season end". Written only by
  `fcn_036e0db7` (41 bytes: `in_ECX` = player; the bit takes the argument). It ends
  deals at once (7.2 step 1), takes the player out of the pool of 9.5 and out of the
  squad counts, and is consumed at the next season end below.
- **The phase of a deal: `deal + 0x74`, low 5 bits.** Setter `fcn_03154619(&n)`;
  values seen 0, 2, 3, 4, 7, 9, 10; related marks at `deal + 0x1cf`, `deal + 0x98`,
  bit 22 of the same dword and bits 4-5 of the player's `+0xb4`. (`fcn_031545c9(&n)`
  writes a different field: the state in dword 5.) Phase 7 is "agreed" and is what
  `fcn_03649f1f` acts on.

**Marking, day begin, events 12 (31 December) and 14 (30 June): `fcn_036e1665`
(405 lines).** `fcn_036e20d2` calls it when one of the two events falls on the day
(date test `fcn_038ae7ca`); it re-tests the date per player. The walk covers every
player (stride `0xe0`, count at mode `+0x5fecdc`, the empty record at `+0xed3620`)
and skips a player whose bit 31 is already set. Two paths:

- **The age path.** Taken by the player whose id matches the pair at mode
  `+0xe4a528` (section 2.2: the Become a Legend player; section 9.5 meets the same
  pair in the pool test and leaves it not understood) and by entries with an id-high
  of 0 behind the sentinel branch. Which date applies comes from bits 23-25 of
  `+0xb8` — the season kind `fcn_0385506f` of the team at the signing
  (`career_contracts`): **0 → event 12, anything else → event 14**, so each
  player is tested on his own mid-season date. On that day: field `0x2b` (age) above
  **35** (event 12) or above **36** (event 14) → `fcn_036e0db7` sets bit 31 and
  a staff report follows (`fcn_031538bf`).
- **Everyone else.** Status (`+0xb4` bits 0-3) **0, 1 or 2** and age above **25**
  → the same date choice → then:
  - **In a deal** (`fcn_03662383`, record via `fcn_03120721`) whose state (dword 5,
    low 4 bits) is not 0, 7 or 8: the player is skipped. (A write of state 7,
    `fcn_031545c9(&7)`, sits in the same branch behind a bit-31 test the outer gate
    has already excluded; not read further.)
  - **Otherwise** (no deal, or deal state 0, 7 or 8), **not on loan** (bit 28 of
    `+0xb8` clear): age **below 45** leads to the draw; age 45 or more marks the
    player directly (`fcn_036e0db7(1)` plus the report below).
  - **The draw** (`code_r0x036e1d88`): field `0xd` read as a byte and clamped to at
    least 70; chance = `(2 × age + 20 − max(field 0xd, 70)) × 2`,
    raised to `× 10` when the context team's id matches the constant
    `0x042a4000` in its high bits and `fcn_02c7d227` passes; when the id tests allow
    (against the team fetched from key `0x21048b6`), `fcn_0389a28a` adjusts it and
    `−(30 + rand)` is added. `rand(100)` below the chance →
    `fcn_036e0db7(1)` — bit 31 set — and, when the same id tests pass, a
    staff report, news kind `0x15` when the mode is Master League
    (`fcn_038093f1() == 0xc`), and the day noted as `0x14`
    (`fcn_0382cc64(&id, 0x14)`). The path to the draw is gated by pair-equality id
    tests (`fcn_02c7d1f7`, `fcn_02c7d227`, section 2) and the word at mode
    `+0xc2cbb2`; a club-copy branch needs a count above 22 (`0x2c00` in a shifted
    field) and more than two countable players (`fcn_03117d0f`, not read) to reach
    it too. On loan (bit 28 set): nothing here — loan returns are event 10.

**Execution, day end, events 13 (30 June) and 15 (31 December): `fcn_036e1568`
(246 bytes) → `fcn_036e0e1d(half)`.** The half argument selects the leagues:
per player the season kind of the context team is `fcn_0385506f`, and the gate is
`kind == 6` or `fcn_03855172(&kind) == half` where `fcn_03855172` returns `kind != 0`
— so **event 13 processes season kinds 0 and 6, event 15 every kind but 0
(kind 6 in both)**. Then, per player:

- **status 3** with a field read by `fcn_038278b0` at least `0x14` (20): in no deal,
  or the deal's state is not 9 or 10 → `complete_transfer(kind 16)`; deal state
  9 or 10 → bit 30 of `+0xb4` is cleared and the player id is stored at the
  context's `+0x5c` / `+0x60` (when empty).
- **bit 31 set**: the player matching the id at mode `+0xe4a528` gets status bits 0-3
  set to **4** (the status that ends deals in 7.2 step 1); every other marked player
  goes through `complete_transfer` — **kind 9** when the context id equals the
  pair at `0x24ffb54`, else **kind 8** — with a staff report and
  `fcn_03618cc1(player, 1)` when an id test against the team of key `0x21048b6` passes
  (or the player is on loan to it).

**The renewal write, on 31 January and 31 August: `fcn_036e067a`.** The function
runs at every Master League day-end (the skip byte `+0xddce6d` clear) and gates its
walk on `window_last_day` (`fcn_03889a55`: true on 31 January and 31 August) and mode
`+0xddcf04 == 0` — the exact two dates every contract end in the saves of section 13
falls on, so that is when renewals happen in practice. For a player whose **contract end
`player + 0xb0` falls on today** (the first three bytes of the date, from
`fcn_038ae451`) and whose club passes — not on loan: a 7-bit field around bits
7-14 of `club + 0x314` is not all ones (the same dword `fcn_03649f1f` writes with
`0x7f80`); on loan: the pair test `fcn_02c7d1f7` against the team of key
`0x2104766` — with a deal record behind it (`fcn_03120721`):

```
player + 0xcc = deal + 0x7c                   -- the agreed salary
player + 0xb0 += ((deal + 0x74) >> 9) & 0xf   -- the agreed years, added to the year
fcn_036df404(deal)                            -- deal + 0x80 .. +0x8c move to
                                               -- +0xdc .. +0xe8 and are cleared
fcn_03662323(deal)                            -- state, years, figures and the date
                                               -- at +0xd8 are reset
```

The date matching with the club test failing → `complete_transfer(kind 7)` with
the key `0x24ffae8`. The post site is `fcn_03634e91` (day-end chain
`fcn_0360bf0c → fcn_036365e6 → fcn_03634e91`), and its gate is now read: a
record block at `mode+0xed3620` (count at `mode+0x5fecdc`) with the pair at
`+0x2c/+0x30` present, the global `0x24fe734` clear, and a kind-`0x5e` counter
cycle — `fcn_038278b0(0x5e, &n)`: `n == 0` skips, an incoming count below `n`
bumps it via `fcn_038281b0`, and only the overflow branch resets the counter to
0 and re-checks key `0x20feb56` against the looked-up id before posting kind 7
with `(pair, &0, 0x2629c48, 0x20feb54, 0x24fe770, 0x24fe760, &0)`. The parent
step `fcn_036365e6` has its own POST in the same function — the `0x27`–`0x2a`
staff family (table row `0x27`), same text quartet, dedup on the kind-`0x5f`
counter. The same function has a second post path: mode ML/BL, the loop count
`var_20h < 5`, the kind-`0x5f` counter below 100, then a roll of
`fcn_03855998` against `(3 − stat0x27) × ((100 − stat0x5f)/10 + arg)` — on a
pass it posts **kind 4** with the player pair from `+0x2c/+0x30`, texts
`0x20feb54`/`0x24fe770`, subject from `fcn_03676372` and the date from
`fcn_038ae451`; when the looked-up pair matches the configured key the same
path posts **kind 6** identically. The `0x17` visible here is the RNG bound
passed to `fcn_03855998`, not a kind. What happens
to a contract that ends with no deal behind it: not read. On **event 5's** day the same walk clears status bits 4-5 when both are
set, and — when the context team differs from the id at `0x24ffae8` — sets
bits 6-10 of `+0xb4` to `fcn_0364c9f7(today) + 1` (the years-at-club counter) and
sends news kind `0x51` with that value for the player matching `+0xe4a528` (or an
entry with an id-high of 0). The walk also drops stale deal records with
`fcn_03652562`.

**The same write, earlier: phase 7 in `fcn_03649f1f`.** The day-end step of 7.4
walks the deal records and, when `deal + 0x74` low 5 bits is 7, writes the same two
fields (`+0xcc` from `deal + 0x7c`, `+0xb0` extended by bits 9-12) and clears bits
4-5 of `+0xb4` when they read `0x20`. Which of the two sites runs first, and how a
second application is avoided, is not read.

**Where the agreed terms come from.**

- On the first day of the season (event 1) `fcn_03664a3d` → `fcn_03663219`: for
  every player whose contract ends within 366 days (`fcn_03135cea(&end, &today)`) and
  who is in a deal whose phase is not 1, 2, 5, 7, 8, 10 or 11, `fcn_03662f63(deal,
  …)` runs:
  - `years = fcn_0388a1be(…)` → `deal + 0x74` bits 9-12;
  - `deal + 0x7c = money_clamp(fcn_038ace2a(player))`, where
    `fcn_038ace2a = salary formula × (1 + (60 − value) / 200)` for a value
    (`+0xb4` bits 23-29, section 9.8) below 60;
  - the phase becomes 2, or 3 with bit 22 set; a player with bit 31 sends the deal
    to phase 9 and stops; deal state 9 or 10 gives phase 10;
  - **the candidacy test** `fcn_036623d3`: not bit 31, deal state not 9 or 10, and
    — when the club's count at `club + 0x328` bits 9-15 is above 16 — a
    value of at least 20 on event-3 days and at least 30 otherwise; a squad of 16 or
    fewer passes without the value test. Failure parks the deal in phase 4 (only when
    bit 31 is clear);
  - `+0xb4` bits 4-5 become `0x20`, `deal + 0x1cf` is set, and the terms archived at
    `+0xdc …` are restored into `+0x80 …`.
- `user_deal_step` (9.8) sets **phase 7** at its deadline (four places); the
  negotiation dialog `fcn_03898af6` sets phases too (values not read).

**Willingness: `fcn_0389b3f8` and `fcn_0389bd94`** (`names.tsv` `willingness_a` /
`willingness_b`; scores 0 to 100). Both take `(&club, &player, &out, &flag)`, leave
the score in the return register (the C shows void; the callers read it), and exit
early without one for the empty player `0x2521164` / `0x2521168`, the empty club
`0x2521194`, status 6, and `fcn_038583ac`. Both end with the same two tails:

1. in one of the 3 × 16 result lists at `mode + 0xd0f154` (section 8) → the
   score becomes `max(160 − field 0xd, score + 20)`;
2. in a deal record whose `+0x1cd` is not 0 → field `0xd` is read
   (`fcn_03853b42`; the value is dropped in the C).

`fcn_0389b3f8` sums: the fit `fcn_0389a28a × 100` (below 101 → −50,
above 249 → +35, else a draw), age below 24 → +20, mark 29 of `+0xb8`
→ +30, status 1 → +15 or a draw of −10 / −5 / +20 / +50,
`fcn_038b1433(club)` 2 → +30 or +40 by age (36), 1 → −10, else age
below 21 → −20, 21 to 23 → −10, older → a draw,
`fcn_0388cf3d` → +20, band `fcn_0385400e` 6 → −5, 7 and above
→ −15, team role `+0xc4` 1 or `0x13` → −20, `0x12`
→ −50, the user's own club → +15; a config test at `0x2521194` adds
the fit branch.

`fcn_0389bd94` starts from **50** and adds: two `fcn_0389a28a` fits (target club and
current club) with a draw difference scaled by `/10` and doubled below 131 (status 1
fixes the first draw at 150), the two wage tests `fcn_038897ed(player + 0xbc,
club + 0x310)` for target and current club (+10 / −5), the club byte at
`fcn_031b1c34(club) + 0xe` against `fcn_0388a05a(player)` —
`(difference × 10) < −19` costs a draw of 13, status 1 → +20 or
`50 − value` for a value below 51 (value = `+0xb4` bits 23-29), a loan under the
key `0x216a716` → `(deal + 0x18) / 2 − 10`, the target club being that key
→ the low 2 bits of mode `+0xbf` give +20 (3) or +5 (2), and the same team-role
penalties.

**Use.** `negotiation_step` takes the lower of the two scores (7.2 step 5). The
wrappers `fcn_0389c7cb`, `fcn_0389d135` and `fcn_0389d9d2` call them from
`user_deal_step`, from case 3 of the negotiation step (`fcn_03658371`) and from the
AI deal steps (`fcn_0389e053`, `fcn_0389e1e5`, `fcn_0389ec18`, `fcn_038a2b31`,
`fcn_03155e08`, `fcn_0389e2da`, `fcn_03291daa`).

**A separate chance: `fcn_036e23e7`.** It returns true when `fcn_0389c563(&club)`
is above 99, else when `rand(100)` is not above it. `fcn_0389c563` = fit
`fcn_0389a28a(user club, target)` + a draw (+50 up to 100, +30 up to 200, else 0) +
`fcn_038b1433(user club)` (kind 2 → −30 below age 36, −50 from it;
kind 1 → +10). `fcn_036e2557` (320 lines; event 8 through `fcn_036e2d84`,
window days; the offer records at mode `+0xd0e660`) uses it in case 1: the date
(`fcn_03889a55`) and window (`fcn_03889282 < 0x20`) gates, age below 37
(`fcn_03120473()`) and the chance true → state 4, with the figure from
`fcn_038ac66e` and the years from `fcn_0388a1be` in the record; otherwise state 2.
Case 5 closes with `complete_transfer(kind 1)` and writes the figure from the
record's `+4` into `+0xcc` of a record fetched with `fcn_03822663` (which record:
not read).

## 13 The Master League save file

Level: the table **read**; the content **seen in two saves of one career** (see below).

The save-kind table at `0x0213d1a8` (see `NOTES.md`) has Master League in **row 10**:
name `ML`, folder key `ml` (row 11 is `BL`, row 9 `LG`). The
container is the one `savefile.py` reads: same header, same cipher, same hashes. What
is inside was looked at in the two files of `ML saves/` (the same career on 1 July
and on 15 September of its first season). `python3 tools/savefile.py unpack <save>
<folder>` gives a `data.dat` of 13,253,312 bytes. Found in it, each by its content:

| file offset | what | how it was recognised |
|---|---|---|
| `0x50` | 626 team records of `0x520` bytes; the low 14 bits of a club id are the index in this table | names and ids |
| `0x92262c` | the club ranking: 499 records of 16 bytes: club id, place, points (twice, 16 bits each), 0, level (16 bits) | places 1 to 499 in order, levels as in 9.4 |
| `0x92596c` | 498 plan records of `0x118` bytes (9.1) | club ids in ranking order |

The ranking stands at mode data `+0xcc84cc` in the code, so for this part of the file
`file offset = mode-data offset - 0x3a5ea0`. That rule does **not** hold for the
whole file: **the player records are stored packed, as the last part of the data**
(seen in four saves; in all of them the numbers below start at `0xb24664` and the
block ends with the data). All numbers of the block are big-endian:

| | |
|---|---|
| `0x0047e3e0` | size of the records: 21,033 x `0xe0` |
| one dword | differs per save, close to the packed size; not used |
| per chunk: `0x00040000` | its size unpacked (the last chunk: the rest) |
| per chunk: one dword | its size packed |
| per chunk: one dword | a running offset; not used |
| per chunk | a zlib stream (`78 da`) |

18 chunks. `player_block` in `sider/window_report.py` unpacks it; `tools/season_outlook.py`
reads one save's season outlook from it (today, the bit-31 leavers, the contract
ends, the next `window_last_day`). This is why a search
of the data for player names or club ids finds nothing. The order and the offsets of
a record are those of the running game (`+0x2c` is the number of the record, `+0x30`
and `+0x34` the player id, the name from `+0x38`), so the game's own rating function
can be run on a record of a save (`Rater` in the same file).

Fields of a player record, **from the saves, not from the code**: club id at `+0xa8`
(`0xffffffff`: none); `+0xb4`: status in bits 0-3 (1 or 2: no contract), deal in bits
4-5 (3 after a signing in the window), popularity in bits 11-22; `+0xb8`: marks 29 and
30 (9.3), bit 28 loan (set in no record of the four saves); `+0xd8` the day the
contract began (the day of the signing), `+0xb0` its end. Age (`+0x1c`, bits 7-12)
and position (`+0x04`, bits 28-31) as in the code.

Three more places, again **from the saves** (`sider/window_transfers.py` reads them):

| where | what | how it was recognised |
|---|---|---|
| player record `+0xd0` | the club the player left, while the window is open; `0xffffffff` otherwise | in the save of 31 August it is the club of the save of 1 July for all 260 players who moved from a club, and empty for the 178 who had none and for every player who did not move. `do_transfer` writes a club id there in three of its cases. In the save of 15 September only 5 of 511 still carry it; what clears it was not found |
| file `0x75bea8` | today: day of the year (16 bits, 0 = 1 January), year (16 bits) | 181 / 2024 in both saves of 1 July, 242 in the save of 31 August, 257 in that of 15 September; the only place with those four values |
| file `0x868144` | the user's deals: 100 lines of `0x28` bytes: player id (8 bytes), amount at `+0x20` (minus: paid), kind at `+0x24` (1 bought, 5 sold) | the list of `fcn_038a9c7a` (9.7): eight lines for the eight deals of the user's club in that window, zero for the two players signed without a club. A line is written into the first empty place; when all 100 are used nothing is written. What empties the list was not found |

The deal bits of `+0xb4` are 3 for all 438 signings in the save of 31 August and 0 for
all 511 in the save of 15 September: the mark lasts as long as the window.

`do_transfer` also hands the fee to `fcn_038e5185` when the user's club is one of the
two: it puts player id, day, fee and a kind (1 transfer, 3 loan) on top of a list of
ten (`fcn_0382e61b`, object `+0xb74`, 20 bytes each, the oldest drops out). For a move
between two computer clubs the fee goes nowhere.

One consequence of section 2: a career keeps its own player and team records in the
mode data. That is read from the look-up functions (they search tables inside the mode
data), not checked with a save. It means a change of the edit file reaches a running
career only where the mode reads the database again; where that happens is not found.

## 14 Not found, not read

- Fixtures: where the match days get their dates; the creators of kind 3 and 4
  (knock-out rounds, `fcn_0377661c`, `fcn_03775815`); leagues with one or three
  legs in Python; which competitions carry the ids with a fixed table; the order of
  a competition's team list (section 5).
- Computer clubs: what a deal moves in money (`fcn_03889e24`, `fcn_03888c69`) and
  whether a budget limits a club; the years of the contract (`fcn_0388a1be`); the
  two tests `fcn_0388bce3` and `fcn_0388f107`; what tells mark 29 from mark 30;
  where a slot gets "loan" and the state 9; how often the choosing step is repeated
  on its days; the rest of `user_deal_step` and of `fcn_036e2557` (sections 9 and
  12.4).
- Growth, youth, retirement, new players (section 12); of team spirit the Master
  League bonuses and the six places of the match AI (12.1); of contracts (12.4) the
  kinds of `complete_transfer`, the cases of `fcn_036e2557` after 1 and 5, and the
  meaning of the id at `+0xe4a528` in Master League.
- What the screens call each amount of the account (sections 6.4, 6.7); the grade of
  28 June and the two sums taken off the yearly transfer money (6.7); `fcn_03649f1f`
  (event 24); where the screens multiply amounts by 100.
- What moves `x` during a career (section 6.5); the meaning of field `0x2e`, of the fee
  formula's `kind`, of the 13 deal states and of `day_state`.
- The other twelve cases of the negotiation step (in the one that was read, the
  willingness fraction raises the figure — section 12.4).
- Season end (`fcn_035feb08` and the event-23 block).
- Calls through tables of function pointers are not resolved in `calls.tsv.xz`.
  `output/classes.tsv.xz` (9,814 tables of 6,932 classes) gives the class and
  the slot of each such function, which is enough to follow a call by hand.

## 15 How to go on

```
cd "pes database/exe/tools"
python3 find.py show salary                  # C of a named function
python3 find.py callers 0x038ac66e           # who calls it
python3 x86dis.py <exe> 038ac66e 1940        # disassembly, for the fractions the C drops
python3 rtti.py <exe>                        # class names and their function tables
python3 yearplan.py <exe> july               # the year
python3 fixtures.py 20                       # rounds of a league of 20 teams
python3 -c "import money; print(money.salary(90, 2000, rank=1), money.fee(77400, 90, 2000))"
```

The pattern that worked for the two formulas: read the C, take the arithmetic from
the disassembly, write it in Python, then run the game's code in `emu.py` with the
look-up functions answered (`Game.replace`) and compare. The next candidates, in the
order of what they would explain: `fcn_0385400e` (band), `fcn_038ab5ea`,
`fcn_0388a1be` (years), `fcn_0389b3f8` / `fcn_0389bd94` (willingness),
`fcn_03896290` (fit to the squad), `fcn_0389440a` (squad needs), `fcn_03889e24`
(money of a deal), `fcn_0377661c` (knock-out fixtures), `fcn_038b9827` (growth).

Use the before/after career snapshots in `ML saves/` to compare candidate fields with known players. To confirm a screen label, obtain the matching in-game observation as well.

## 16 The club ranking

The **classement** of clubs: a table of every ranked club with its place, its points
and a level. The money formulas (section 6), the negotiations (section 7), the AI's
choice of slots (section 9) and the strength worked out for the two elevens (end of
section 9) all read it. Level: the table and the build and the update are read; the
combination behind the points and the display steps are not.

### The table

`mode + 0xcc84cc`, count at `+ 0xccad6c` (the save's file `0x92262c`, section 13),
rows of `0x10` bytes:

| offset | |
|---|---|
| `+0x00` | club id |
| `+0x04` | place, 1 to the count; `fcn_03138333(club)` returns it (300 when the club is not in the table) |
| `+0x08` | points, the base (u16) |
| `+0x0a` | points, the working value the sort uses (u16) |
| `+0x0c` | the last amount added (u16) |
| `+0x0e` | level (byte) |

### The build: career setup

`career_setup` (`fcn_035f445b`) calls `fcn_03675042` once. For every team that passes
its gates — not the empty key, byte `(team + 0x31e) & 7` 0, league field
`(team + 0x314) & 0x7f` not `0x52` (one team in each sample save is out), up to 650
rows — it writes a row with **both point fields = `fcn_03674dbf(team)`**: a walk over
the squad (count at `team + 0x328` bits 9-15, players from `+0xf8`), so the starting
score is the club's **squad strength** (the exact combination: read in part). Then:

- **Sort** — `fcn_03673ef9` copies the rows and calls `std::sort` with the comparator
  at `0x03672087`: a **signed compare of the high word of the dword at `+8`, that is
  the working points at `+0x0a`, greater first** (disassembly). The place becomes the
  row's index + 1.
- **Level from the place** — `fcn_036720d7`: place below 11 → 9, 21 → 8, 51 → 7,
  81 → 6, 121 → 5, 171 → 4, 221 → 3, 261 → 2, 301 → 1, else 0. The sample saves show
  exactly the levels 0 to 9, with 9 on the top ten. The same pass computes a second
  figure by place (40 to 90) and hands it to `fcn_03822723` (not read).

### The update: event 31, 28 June and 29 December

Day begin (`fcn_0360a350`) asks event 31 (section 4.3, "asked by `fcn_03676016`") and
`fcn_03676016` runs (both of its mode branches):

1. A snapshot first: for up to 32 clubs (and on the else-path the club of key
   `0x21017c6`) the place and the working points are stored, for the movement display
   — the per-club `fcn_03672359` and the six `fcn_03674460` calls: not read.
2. `fcn_03675b95(0)`:
   - every row: `+0x0c := 0`; the one team whose league marker
     `((team + 0x314) >> 7) & 0xff` is not `0xff` also gets `+0x0a := 0xffff` (the
     marker is `0xff` for 625 of the 626 teams in the saves — 127 is the normal case);
   - a list of (club, value) is gathered from the **competitions** (`+0x552e80`,
     section 9.1's records): kind 3 with the word at `+0x4e` equal `0xffff` → the two
     clubs `fcn_03863437` / `fcn_03863542` return (which two: not read) get the values
     of the **static table `0x2101890`** for kinds 1 and 2; leagues passing
     `fcn_0381e26b` and `fcn_038a4e3b(comp, 1)` → each slot of `fcn_0381e21b(comp)`
     (count `+0x844`, `0xc` bytes from `+0x34`) whose `(slot + 4) & 0x3f` is below 4
     gets the table's value for that kind. The table holds fixed numbers out of the
     exe — the first entries: kind 1 → 50, kind 2 → 40;
   - for each listed club: **`+0x0a := (+0x08 base) + value`** and `+0x0c := value`
     (the gate, in the C and in the disassembly: the team's league marker is `0xff` —
     the normal case);
   - `fcn_03673ef9` sorts again, so the places become the new order;
     `fcn_03674a22(0)` runs next (levels again? not read).
3. Event 45 is asked after (not read).

### What does not happen

- **The base at `+0x08` is written only by the build** — nothing in the day loop
  writes it. Transfers, growth and match results never change it, and the additions at
  event 31 are fixed numbers from the exe's table: the same for every career and every
  year, not depending on scores, opponents or goal difference.
- The four sample saves — all before the first event 31 of their careers — show
  `+0x0a == +0x08` on all 499 rows, `+0x0c == 0`, and **the same top rows in both
  careers**: the table exactly as career setup left it.

### Implemented

`sider/MLRanking.lua` adds a movement on top of this: the five bytes at
`0x03675fb3` (the `call fcn_03673ef9` at the end of `fcn_03675b95`, so only
event 31 is hooked) become a call to a cave in the tail of `.code` at
`0x02597400`. The cave credits every played fixture for both ranked clubs
(`result x 50 + goal difference x 10`, goal difference clamped to +/-3,
weighted by the opponent's place, divided by `SCALE`), writes `+0x0a` only -
the base at `+0x08` is never touched - and then runs that same vanilla sort,
so the places are still rewritten by the game. With `FORM` on (the default)
the cave reads today from the game's own day-begin call and halves each
fixture's credit for every year past the last two seasons, so old seasons
count less while the number stays a function of the fixtures - a reload
changes nothing, and a fixture with no date counts full weight. Right after
the sort the cave calls `fcn_036720d7` itself, so the levels follow the new
places in the same run: the AI's transfers, negotiations and money read the
cave's table, not last season's. Read and design notes in
`sider/ranking_cave.py`, tests in `sider/test_ranking.py`.

### Not read

`fcn_03674dbf`'s exact combination; which clubs `fcn_03863437` / `fcn_03863542`
return; the word `+0x4e` of a competition; `fcn_03674a22`, `fcn_03672359`,
`fcn_03674460`; the second figure of `fcn_036720d7` and `fcn_03822723`; the values of
the whole table `0x2101890`.

## 17 The news

Every item of news is a **record**, not text: two hundred slots of `0x24` bytes at
`0xe4a530` in the mode data, kind u32 at `+0`, `0xff` = the slot is free (so a fresh
table is filled `0xff`, not zeroed — a zeroed kind can never be posted into). One
function writes records: `fcn_031538bf` (stdcall, eight stack arguments, `ecx` =
`0xdddef0`, the table at its `+0x6c640`;30 callers across the game). One builder per
screen reads them: the builder scans for its kind, formats a text id with the
record's arguments (`fcn_033a3637(&buf, text_id, args)`) and posts the line to that
screen's feed. **The kind is the routing** — a record is seen only by the builders
that look for its kind, and each of those builders runs in exactly one screen
process.

### The ranking item (kind `0x44`)

Vanilla arms it in `fcn_03676016` (the day-begin step that asks events 31 and 45):
on event 31's day (`fcn_038558cc` against the day counter at `0xc2cbb0`, mode kind
≠ `0xb`) it posts kind `0x44` with eight fixed arguments — the id pair read from
`0x24fee94`, the kind, two zero locals, and the constants `0x262b1b8`, `0x21017c4`,
`0x24feed4`, `0x24feec4` — then stores the club's place at `0xe4c150` and rebuilds
the ranking. Two builders read `0x44`, and only two:

| builder | screen |
|---|---|
| `fcn_03685f6c` — only caller `fcn_0368e696`, the builder chain of **InfoNewsGeneral** | the daily news feed: compares the place now with `0xe4c150`, texts `0x11401c4`–`0x11401cb` (improved / worse / first / unchanged) with the two places as arguments |
| `fcn_036d0796` — callers `fcn_03682f42` (**InfoStaffReportML**) and `fcn_036d9140` (**InfoStaffReportBL**) | the staff-report side of the same item |

So a `0x44` record posted with the vanilla arguments lands on exactly the screens
vanilla puts it on — the general news feed and the staff report — because it *is*
vanilla's record, written by vanilla's poster, read by vanilla's builders.

### The boards (phase-1 catalog)

The news menu is seven screens; the class records name each one and its entry
method (from `output/classes.tsv.xz`), and each entry dispatches to its own
builders:

| screen (process::) | entry | builders | how it reads |
|---|---|---|---|
| InfoNewsGeneral | `fcn_0368e696` | 15 + finalizer | scans `0xe4a530` directly (`0x44`, `0x45`, one unidentified) + 11 state builders |
| InfoNewsCompe | `fcn_036b6a3a` | 14 | records of stride `0x24` through a pointer at `process+0x10`; kinds `0x16`, `0x17`, `0x18`, `0x19`, `0x20`, `0x35`, `0x36`. The poster caps `0x35` at ten entries, which only makes sense if this table is `0xe4a530` (confirmed by test in batch A) |
| InfoNewsGrowth | `fcn_036933f4` | 10 | kinds `0x30`, `0x31`, `0x37` (+ `0x32`/`0x33` candidates) + state builders |
| InfoNewsTransfer | `fcn_036a7949` | 29 | kinds `0x14`, `0x1a`, `0x1b`, `0x2b`, `0x2c`, `0x2e`, `0x2f` (+ `0x2d` candidate) + state builders |
| InfoNewsAfterMatch | `fcn_036c221d` | 7 | **state only** — walks recent results (source offset still to trace), no table scan |
| InfoNewsBeforeMatch | `fcn_036cd7f4` | 12 | state only (previews) |
| InfoStaffReportML / BL | `fcn_03682f42` / `fcn_036d9140` | — | kinds `0x38`, `0x31`, `0x44`, `0x45`, `0x42` and feed `0x4d` |

Also present, not yet walked: InfoNewsAfterMatchDetail (`fcn_036ba046`), the four
InfoEvent screens, and the menu-side readers in `.trace` (kind `0x15` is read at
`0x02a036cd` and friends).

### The record layout and the day tag (read in the builders)

The Compe builders receive the table through their parameter: `param+0x10` =
first record, `param+0x14` = end (count = (end−start)/`0x24`), `param+0x20` =
today's day counter — so a builder knows the same day the poster wrote. From
`fcn_036a91cc` and `fcn_036b0014`, the record fields are:

| offset | size | field |
|---|---|---|
| `+0` | u32 | kind (`0xff` = free) |
| `+4` | u16 | id pair low, from the poster's first argument (a global) |
| `+8` | u16 | id pair high, same global +4 |
| `+0xc` | u16 | poster arg1c (global) **& `0x3fff`** |
| `+0x10` | u16 | poster arg18 (global, low word) |
| `+0x14` | u32 | poster arg18 (global +4) |
| `+0x18` | u16 | **day-of-year tag = the day the item was armed** — `fcn_036a91cc` keeps a record only when `record+0x18 == param+0x20` (today), so every table item lives on exactly the day it was posted; a stale record is invisible, not deleted |
| `+0x1a` | u16 | poster arg20 (local, usually 0) |
| `+0x1c` | u32 | poster arg10 = today's packed date from `fcn_038ae451` |
| `+0x20` | u16 | **subject id** — poster arg14, resolved by the builder through `fcn_038e0ab4(&id, 0x33)` / club records, i.e. the id of the club/competition the sentence is about |

Two consequences for arming: (1) an item armed today shows today (the day tag
*is* the display condition — no clearer is needed for display, only for slot
reuse); (2) the subject id makes every kind world-capable — the record itself
carries which club/competition the story names.

### Kind → armer map (read in the C; every armer is a caller of `fcn_031538bf`)

| kind | posted by | board(s) reading it |
|---|---|---|
| `0x11` | `fcn_036fe37a` (kind arg unresolved) | Competition (candidate) |
| `0x14` | `fcn_0389a95a` only — the "arg check pending" on `fcn_036e1665` is resolved: all four of its sites push kind `1`, not `0x14` | Transfer (`fcn_036960cc`) |
| `0x15` | contract marking, `fcn_036e1665` region | menu-side `.trace` readers |
| `0x16`, `0x18` | **day end** `fcn_0360bf0c`, inside its skip-flag + ML/BL block: the calendar walk (`mode+0xbfd52c`, §4 — day index, 200 int16 slots) → `match_record` copy, fixture date == today (the `window_last_day` out), competition gates (`competition_record` of the `+4` id: full word `+0x5c` == 3, low word `+0x4e` == −1, `+0x214 & 0x1f80000 ≠ 0x80000`), stage word `(id >> 16) & 0xfff`: `0x33`→`0x16`, `0x34`→`0x17`, `0x35`→`0x18`; dedup on kind + `news+0x20` == id low word; posted with the pair global `0x24fbb38`, the kind local, the day index (the `+0x18` day tag) and today's date. The earlier "no poster" verdict decoded only the computed-kind callers (`fcn_03627a64`→`0x31`, `fcn_0367affd`→`3`, `fcn_036fe37a`→`0x0f`/`0x11`, `fcn_03705515`→echo, …) and missed this if/else chain — batch I: the cave mirrors this post at day begin (kinds `0x16`/`0x17`/`0x18`) | Competition (`fcn_036b0014` → `0x16`, `fcn_036b0ae8` → `0x18`, driven by the feed driver `fcn_036b6a3a`) |
| `0x17` | day end `fcn_0360bf0c`, stage word `0x34` of the same calendar walk as `0x16`/`0x18` (same gates and dedup); `fcn_03634e91` still does not post it — its `0x17` is an RNG bound for `fcn_03855998`, and its training posts are kinds `7`, `4`, `6` | Competition (`fcn_036b040e`, `fcn_036b4f6c`, `fcn_036b5ad8`, feed `fcn_036b6a3a`; the `0x17` card formats text `0x11601f4`) |
| `0x19` | `fcn_0360a350` (day begin) — **full recipe below** | Competition (`fcn_036a8bf7`, `fcn_036a91cc`) |
| `0x13`, `0x3b`, `0x3f` | negotiation steps `fcn_03659b50` (three calls) | still to find in the board chains — no news-stride `== 0x13`/`== 0x3f` reads exist; likely the negotiation dialog reads them menu-side |
| `0x1a` | `fcn_0388aeed` (three calls) | Transfer (`fcn_03697c5b`) |
| `0x1c` | `fcn_036dfd95` | staff (`fcn_036811ea` — news-stride walk, key compare via `fcn_03676372`/`fcn_0367bc26`) |
| `0x20` | `fcn_0366365b`, `fcn_036e067a` | Competition (`fcn_036a94d5`) |
| `0x22`, `0x2d` | `fcn_0364f2ca` | staff (`fcn_0367e16c` — one stride-`0x24` walk dispatching `0x22`, `0x2d` and also kinds `9`/`0x12`) |
| `0x23`, `0x24` | training focus `fcn_036225f8` / `fcn_0362274d` | BL staff (`fcn_036d7026` reads `0x23`, `fcn_036d733f` reads `0x24` — both news-stride) — verified |
| `0x25` | `fcn_0366365b` | staff (`fcn_03681900` — `int32_t*` walk, `+9` dwords = stride `0x24`) |
| `0x26` | `fcn_036e2557` | BL staff (`fcn_036d7d15` — news-stride, then a day-of-month gate `fcn_038ae7ca`) |
| `0x27` | day-end staff step `fcn_036365e6` (default branch of its `fcn_0385662c` class switch when `var_18h ≠ 0`): pair `0x24fe730`, `arg4 = &today` (packed date), texts `0x20feb54`/`0x24fe770`/`0x24fe760`, dedup = kind-`0x5f` pending < 100 | staff (`fcn_0367c341`, called from `InfoStaffReportML` — news-stride, `+0x1c` must equal today's packed date, text `0x1d020b` → wrapper `0x1120382` → feed `fcn_035d5060`) — **LIVE** |
| `0x28` | `fcn_0388aeed` (second branch) + `fcn_036365e6` (class `0x25`–`0x28`) | staff (`fcn_0367c341`, text `0x19024c`) |
| `0x29` | `fcn_036365e6` (class `0x29`–`0x2e`) | staff (`fcn_0367c341`, text `0x28100b4`) |
| `0x2a` | `fcn_036365e6` (class `0x22`/`0x23`) | staff (`fcn_0367c341` — via a `fcn_0313bd27` lookup, then resolves `0x23`) |
| `0x2b` | `fcn_03649f1f` | Transfer (`fcn_03696e16`) |
| `0x2c` | `fcn_03652df0` only — `fcn_03658eda` was misread: its arg2 local holds `0x21`, not `0x2c` (kind = arg2's local, proven by the 0x44 push-order check) | Transfer (`fcn_0369f8bc`, `fcn_036a06b0`) |
| `0x2e` | `fcn_03649f1f`, `fcn_0364b1b6`, `fcn_0364b81c` | Transfer (`fcn_036a5bee`) |
| `0x2f` | `fcn_0364b1b6` | Transfer (`fcn_03697308`) |
| `0x30`, `0x31` | appearance/training steps `fcn_03626f8d`, `fcn_0362752f`, `fcn_0362299a`; staff step `fcn_03627a64` also posts `0x31` (it dedup-scans the table for an existing `0x31` first) | Growth (`fcn_0368e749`, `fcn_0368eb03`) |
| `0x32`, `0x33` | rumor poster `fcn_03624b9b` | Growth: `fcn_0368f516` reads `0x32` (news-stride, pair `+4/+8`, subject `+0x18`), `fcn_0368fac5` reads `0x33` — both verified |
| `0x34` | deal step `fcn_0388c8e7` (poster caps it at 16): pair ≠ the configured key at `0x2521194`/`0x2521164`, player record present, then `mode+0xddcf04` picks the confidence threshold (≥ 90 clear, ≥ 75 with ≥ 6 kind-`0x2e` pending when set) | **dormant — no reader exists** (see below; the `0x036c` screen hits `fcn_036c1494`/`fcn_036c8068` dispatch on fixture `+4` fields, not kinds) |
| `0x35` | `fcn_031539af` (poster wrapper, cap 10) — **dead code**: the function has no callers and its address appears nowhere, so vanilla never posts `0x35`; waking it needs the `this` object its arg4 reads | **none — corrected batch K**: `fcn_036aa085`'s `0x35` is the *round word* (`(fixture+4 >> 16) & 0xfff == 0x35`, the final) on the focus channel, not a kind dispatch; word-bounded `== 0x35` greps find no news-stride reader anywhere, so the kind is reader-dormant like `0x34`/`0x43` |
| `0x36` | `fcn_0360bf0c` | Competition (`fcn_036acbc2`) |
| `0x37` | `fcn_03629107` | Growth (`fcn_03692729`) |
| `0x38` | report day `fcn_0363beba` | staff (`fcn_0367bc76`) |
| `0x39`, `0x3a` | `fcn_036497b5`, `fcn_03649f1f` | staff: `fcn_036823b8` reads `0x39` (news-stride + key compare), `fcn_036814d5` reads `0x3a` (news-stride, text `0x11100c9` → feed) — verified |
| `0x3b` | negotiation `fcn_03659b50` | candidate `fcn_036f4ab0` (int16 list-membership scan, not the news stride) — unconfirmed |
| `0x3d`, `0x3e` | `fcn_036582ac`, `fcn_0366365b` | still to find — the region hits are mode-id (`*(obj+0x20)`) and fixture-field checks, not kind reads |
| `0x40`, `0x41`, `0x1d` | contract `fcn_038913b5` (eight calls; `0x1d` seven times) | `fcn_03697c5b` (Transfer, the `0x1a` builder) dispatches `0x41` (pair resolve `fcn_03822835` + key `0x24ff384`) and tests `0x40` as a branch guard; `0x1d` still to find |
| `0x42` | `fcn_036838c8` | still to find — the only `== 0x42` in the C is a bit-mask (`& 0xffffc000 == 0x42a4000`) |
| `0x43` | day begin `fcn_0364b81c` (from `fcn_0360a350`): Master League only, day-of-month ≤ 10 (`fcn_038ae7ca(&10)`), once per day (`mode+0xdcb68c` ≠ today), pushed as `0x24fe8e0, &kind, &0, &today, 0x2100844, 0x24fe920, 0x24fe910, &0` | **dormant — no reader exists** (see below; candidates were the club comp-id field `club+0x314`, mode fields, and dead code `fcn_035e369f` — no callers) |
| `0x44`, `0x45` | event 31 / event 45 branches of `fcn_03676016` | General + staff (above) |
| `0x4d` | staff feed via `fcn_035d5060` | InfoStaffReportML |

The `0x45` armer being `fcn_03676016`'s second event branch matches its reader
texts (`0x11601bd`/`0x11601be`, the rank-1 walk): the game arms the "leader"
item on a different event day than the user club's `0x44`.

**Dormant kinds (`0x34`, `0x43`) — and `0x27` reversed.** Phase 4 first
concluded that `0x27`, `0x43`, `0x34` were all dormant; the follow-up pass
reversed the `0x27` half of that verdict and left the other two standing.
Method: every sub-builder of all four board chains was enumerated and its scan
constant extracted (General `fcn_0368e696`'s fifteen, Transfer
`fcn_036a7949`'s twenty-eight, the Competition and staff builders, the Growth
readers `fcn_0368e749`/`fcn_0368eb03`/`fcn_0368fac5`/`fcn_03692729`, and the
General finalizer `fcn_036c4ddb`), and the whole decompiled C was grepped with
**word-bounded** `== 0xNN` patterns — the first pass's punctuation-terminated
greps missed `fcn_0367c341`'s `== 0x27)`, which is how the false negative
slipped through.

- `0x27` is **LIVE**: armed by the day-end staff step `fcn_036365e6` (table
  row `0x27`) and read back by `fcn_0367c341` on the staff board — the card
  shows when its `+0x1c` date field equals today's packed date. The earlier
  "likely not a news kind" note was wrong.
- `0x34`: the armers can post it, but every candidate reader is a false
  positive — the `0x036c` detail screens (`fcn_036c1494`, `fcn_036c8068`)
  dispatch on fixture `+4` fields (competition/round), not news kinds; no
  stride-`0x24` walk anywhere compares a record kind to `0x34`. The
  menu-side greps agree: the `0x02xxxxxx` hits read record `+0x574` type
  fields and category sets, not news records.
- `0x43`: likewise dormant — the candidates resolve to the club comp-id field
  (`club+0x314 & 0x7f` in `fcn_035ee135`), mode-id checks (`*(obj+0x20)`), and
  dead code (`fcn_035e369f` has no callers). The `case 0x43` hits outside the
  board region are competition-id screen maps (`fcn_03613863`,
  `fcn_036216e9`), a bit-field state step (`fcn_036218eb`) and a masked flag
  byte in menu code — none walks the news table.

Waking `0x34`/`0x43`/`0x35` would need a *reader* hook (a board-builder patch
that formats an unrecognized kind), which is a different instrument from the
cave's armer-only pattern — recorded here as the next-level item rather than
half-built. (Batch K re-checked `0x35`: the previously cited reader
`fcn_036aa085` compares the focus fixture's *round* word to `0x35`, so no
kind dispatch exists and all three kinds sit in the same reader-dormant
class. The other content candidates stayed rejected on their gates:
`0x14`/`0x40`/`0x41` execute `do_transfer`, `0x28`/`0x29`/`0x2b`/`0x2f`
and the staff/transfer step kinds need string ids that live in the runtime
CPKs (not in the exe, not in `pes.7z`), and `0x38` is natively armed by
the report-day step `fcn_0363beba` — the cave would only double it.)

**Reader-search residues.** Findings that do not fit a table row: kinds `9`
and `0x12` are read by `fcn_0367e16c` alongside `0x22`/`0x2d` (no armers
identified); `fcn_03611fd4` dispatches `0x22`/`0x23`/`0x24`/`0x25` but has no
callers (dead); `fcn_036d3f84` is a generic news card (stride-`0x24` walk,
packed-id key test at `+0x1c` against the context, exclusion set
`{0x22,0x29,0x2c,0x38,0x39,0x3a,0x67}` read from `+0x20`) that formats
whatever record matches minus the specialized kinds; kind `0x06` has no
`== 0x6`/`== 6` comparison anywhere in the board region — likely not a news
kind; `fcn_03705515`'s kind argument is `*(event_obj+0xc)` (via
`fcn_031afcf9`, which copies `*(ECX+0xc)`), so it echoes whatever event type
arrives — dynamic by construction; and `fcn_036e1665`'s four posts all carry
kind `1`, which is why its `0x14` attribution was dropped from the table.

**No rhythm digest.** The plan's Phase 5 asked for a "rhythm digest" story *if
identified*. It was not: the pipeline's candidates all resolve to something
else — kind 7 is `complete_transfer` (above), `0x43` is the dormant monthly
card, and no armer anywhere posts a form/summary record (the Growth board's
`0x23`/`0x24` are training-focus items read by the growth screens, not news
digests). The phase closes as not-identified rather than forced.

### The kind `0x19` recipe (batch A's first mirror)

`fcn_0360a350` is the day-begin master; for each competition (records of stride
`0x224`, count at `[mode+0x5fece8]`) it posts `0x19` when **the competition's
decisive fixture is still in the future**:

* the competition's word at `+0x208` equals 1 (writers of this flag not yet
  found — treat it as vanilla's eligibility gate; the only literal
  `+0x208 = 1` writes in the exe are an unrelated refcount-container
  routine, `fcn_03dd1e2f`/`fcn_03dd34ee`/`fcn_03dd354e`, and the field
  otherwise travels with record copies; within this flow the flag is read
  through `fcn_0360ff0c` → `fcn_0360fcbc`, which folds
  `competition_record(id) + 0x208 == 1` into a validation key);
* a fixture scan of all 9000 fixtures (stride `0x24c`): `(u16+6) & 0xfff ==
  0x35` (the decisive round code) **and** the fixture belongs to this
  competition (`fcn_0385662c` on both ids) **and** the fixture date
  (`u16+8`, copied) **plus 30 days is strictly after the cutoff `var_24h`**
  — `var_24h` is today's packed date, filled once by `fcn_038ae451` at
  entry (`lea [ebp-0x20]` in the asm), and `fcn_03135c6a(&30)` adds N days
  to the copy (day advance over a month-length table, year carry, no-op
  when the date equals the fixed sentinel at `0x25c0a98`): the card shows
  while the decisive fixture is in the future or at most 29 days past — a
  30-day look-back, not a ±30 window.

The post (disassembly at `0x0360ac35`–`0x0360ac90`, pushes right-to-left):

| push | value | lands in |
|---|---|---|
| 8th | `0x24fba78` (global id pair) | `+4`, `+8` |
| 7th | `&local = 0x19` | `+0` kind |
| 6th | `&local = mode+0xc2cbb0` (day of year) | `+0x18` day tag |
| 5th | `eax` = `fcn_038ae451` return (today) | `+0x1c` packed date |
| 4th | `&local = competition id` | `+0x20` subject |
| 3rd | `0x24fbab8` (global) | `+0x10` / `+0x14` |
| 2nd | `0x24fbaa8` (global) | `+0xc` (masked) |
| 1st | `&local = 0` | `+0x1a` |

with `ecx = mode+0xdddef0`. Mirroring these eight pushes under a condition we
compute ourselves (same fixture scan, our own cutoff) arms a story the game's
own builder `fcn_036a91cc` will show on the Competition board on the day it is
armed — the day tag and subject id both come from vanilla's own convention.

**State-built boards need a different technique.** InfoNewsAfterMatch and
InfoNewsBeforeMatch never consult the table — their builders format sentences
straight from result/fixture state. Adding a story there means adjusting a
condition inside the builder (the vanilla-first delta pattern), and the screen
guarantee comes from the builder running only inside its own process.

### Second channel: the entry queue at `0xd5f9f4`

A separate list (count at `0xd5f9f4`, entries from `0xd5f9f8`, stride `0x1c`,
cap 100, states 1/2/3/4/7) feeds detail lines: `fcn_038b2fc4`'s growth award
asks it for an entry, the training step and the rumor poster `fcn_03624b9b`
write it, and readers sit in `CmnStaffReportCheck` (`fcn_03606cfd`),
`MonthlyBestElevenCheck` (`fcn_0360f0fc`) and `fcn_03621fab`. It is not the
record table; batch D reads it before anything touches it.

### Still open (phase-1 remainder)

The full reader set of every kind (each `== 0xNN` scan across all C files,
including `.trace` menu code); **who clears records** (no clear found — but the
day tag means an item shows only on its armed day, so batch A v1 can arm with
dedup-if-present, the same spam-proof strategy MLNews v1 uses); the result list
InfoNewsAfterMatch walks; text-id meanings (the language file); the InfoEvent
screens and AfterMatchDetail; the queue's display path; the writers of the
flag at competition `+0x208` (the `0x19` recipe records what is known of its
readers; the recipe's cutoff `var_24h` is resolved — today's packed date,
with `fcn_03135c6a(&30)` adding 30 days to the fixture date).

### Implemented

`sider/MLNews.lua` posts the ranking trigger when it is news. Its cave sits in the
`.code` tail at `0x02597700` (0x63 bytes after MLRanking's cave), installed by
rewriting the five bytes at `0x03676021` — `fcn_03676016`'s own first call,
`call fcn_0381c0e5` — into a call to the cave; the cave runs its checks, then
replays that same call and returns into `fcn_03676016`, so the day-begin step runs
either way. Every run it checks, in order: `ENABLE`; a mode object; Master League
(`fcn_038093f1` = `0xc`); **any day** (batch I lifted the first-of-month
gate — `fcn_038ae451` still supplies the packed date for the record);
**not** event 31's day (`fcn_038558cc` — that day vanilla arms `0x44` itself, and
two records would be two items); a set reference at `0xe4c150`; a gap of at least
`THRESHOLD` (default 3) between the place now (`fcn_0381e2eb`, key `0x21017c6` →
`fcn_03138333` over `0xcc84cc`) and that reference; and no `0x44` record already
pending (`fcn_0313844f` over the table). Only then does it call `fcn_031538bf` with
the vanilla arguments — the record is byte for byte the record the event-31 armer
writes, asserted in `sider/test_news.py` against the constants read back from the
executable. Nothing is stored anywhere: the gap, the day and the pending check are
recomputed from the mode object each run, so the same save arms the same news, and
once the game drops the record the next qualifying day arms again.
`ENABLE = false` writes nothing. Design and addresses: `sider/news_cave.py`.

Seven more stories ride the same cave (same file, same `ENABLE`, one
hooked call each):

* **The Competition board's decisive-fixture item (kind `0x19`, batch A).**
  Any day, in any mode with a mode object: for every competition the game
  itself would name — never ids `0x38/0x39/0x3a/0x67`, host club grade 5
  when a host is named, `fcn_038a7cf9`, the flag at `+0x208` = 1 — whose
  round-`0x35` fixture is still ahead of today (packed dates compared
  chronologically) and which has no `0x19` record pending for that subject
  (the dedup `fcn_0360a350` itself performs), the cave posts the record
  with `fcn_0360a350`'s own eight pushes at `0x0360ac35`, through the
  game's own poster — so `fcn_036a91cc` / `fcn_036a8bf7`
  (InfoNewsCompe) read it exactly as they read vanilla's. Test proof:
  the real builder formats text `0x11601cd` from the cave's record.
* **The After-match screen's world story (batch B).** The entry
  `fcn_036c221d` formats the match in focus at `mode+0xdd0600`
  (day-begin clears it, day-end writes the user's match). The cave's
  second block hangs on that entry's own first call at `0x036c2225`: if
  the channel is empty it writes yesterday's finished world match —
  never one of the user's own fixtures, never the four excluded
  competitions — into the channel and replays the call, and the game's
  own builders format it (test proof: `fcn_036bad39` emits
  `0x11400e7`/`0xe8`/`0xe9` into the feed). The channel is a small
  slot list, not one cell: vanilla's writer (`fcn_036101d9`) loops two
  screen contexts and writes the id to slot
  `*(u32*)(*(mode_obj+0x34) + 0x53bc0 + ctx*0x520) >> 7` (low byte,
  `0xff` = that context has no slot); the cave mirrors that loop
  exactly, though every reader in the exe reads slot 0, so the default
  config collapses to the one cell. The write lives exactly as
  long as vanilla's own: the next day-begin clear or day-end overwrite.
* **The rumor queue (batch D).** The rumor poster `fcn_03624b9b`
  appends to the entry queue at `mode+0xd5f9f4` only while bit 0 of
  `mode+0xd604e8` is clear, and nothing in the game clears that bit —
  after the first rumor entry of a save the queue dried up. On day
  begin, when the queue count is 0, the cave clears bit 0 (never bit 1,
  the training step's) and the game's own poster feeds the queue again
  on the next rumor. No counters anywhere; `test_news.py` asserts every
  gate.

* **The General board's leader card (kind `0x45`, batch E).** Vanilla's
  day-begin makes a second post next to the ranking record, with kind
  `0x45` and the same eight arguments; its builders (`fcn_036866a1`,
  `fcn_03686a42`, InfoNewsGeneral) never read the record's arguments --
  they name the live leader from mode state on every render, so the
  record is only the trigger. The cave posts it once, after the
  competition walk, only while no `0x45` record is pending, with
  vanilla's byte-identical pushes through the game's own poster; one
  arm stays true forever. `should_arm_leader` is the Python mirror, and
  `test_cave_leader` / `test_reader_general` assert the record and run
  both real builders against it (texts `0x11601bd` / `0x11601be` reach
  the feed).

* **The Transfer board's signing card (kind `0x2c`, batch F).** The
  "club X signed player Y" item: vanilla's armer is `fcn_03652df0`
  (called from the user's deal step with pair, buyer and packed date;
  `fcn_03658eda`, once listed here as an armer, posts `0x21`). The cave
  walks the 70 deal records at `mode+0xd06438` (stride `0x1dc`) on day
  begin and, for every deal at step 1/`0x18`/`0x19` whose pair is not
  the configured user pair (`0x24fea30`/`0x24fea2c`), posts `0x2c`
  through the game's own poster with `fcn_03652df0`'s own eight
  pushes — pair, kind, buyer, the two record constants and the packed
  date from `fcn_038ae451` (the cave pushes the out-pointer, not the
  function's unreliable return) — with inline kind+pair dedup, one card
  per pair. One delta: the vanilla marker gate (club `+0x328` bits 9-15
  through `fcn_0381e2eb`) is not mirrored — it needs the event context
  the day-begin step does not carry — so the reader's own gates decide
  display. `should_arm_deal` is the Python mirror; `test_cave_deal` /
  `test_reader_deal` assert the record byte-for-byte and run the real
  Transfer builder against it (texts `0x114023c`+`0x114023d`, or
  `+0x114023e`/`0x114023f` under the other `mode_random` bucket, reach
  the feed).

* **The Competition board's deadline-day card (kind `0x36`, batch G).**
  Vanilla arms it from day_end (`fcn_0360bf0c`, post at `0x0360c4e2`)
  only on the window's own last day — the packed date's month byte in
  `{1, 8}` and day byte `0x1f` (31 Jan / 31 Aug) — in Master League or
  Business League, with the day's news skip flag (`mode+0xddcf04`)
  clear and no `0x36` record pending. The cave mirrors that post
  through the game's own poster with day_end's own eight constant
  arguments (pair `0x24fbb38`, subject `0x2624040`, the record
  globals `0x24fbb78`/`0x24fbb68`, two zero locals). One nuance for
  the reader: `fcn_036acbc2`'s card branch keys on the focus match's
  round (`+6 & 0xfff == 0x36`), not on the news kind — the record is
  the board's trigger, the round is the card's subject. Its gates
  (focus channel `mode+0xdd0600`, the round, the played bit, the
  team-extraction chain through `fcn_036c22a0`) decide display, and
  it formats `0x11402c7` (team, goal sums, team), `0x114035d` (the
  two names) and a `mode_random`-bucketed tail `0x114035e`-`0x60`.
  `should_arm_window` is the Python mirror; `test_cave_window` /
  `test_reader_window` assert the record byte-for-byte and run the
  real Competition builder against it.

* **The Competition board's matchday digest (kinds `0x16`/`0x17`/`0x18`,
  batch I).** Vanilla posts these three from day_end (`fcn_0360bf0c`,
  loop at `0x0360c82a`) for yesterday's finished matches: a League
  (stage round `& 0xfff ≤ 0x33` → `0x16`), a Cup (`0x34` → `0x17`) and a
  Continental final (`0x35` → `0x18`), one card per competition, subject
  = the competition id, day tag = yesterday's packed date. The cave
  mirrors that post inside its day-begin run: yesterday's calendar
  record at `mode+0xbfd52c + (C-1)*0x214` (counter `mode+0xc2cbb0`,
  capped at `CAL_DAY_MAX` = 365, and the record must exist), then every
  fixture with the played bit (`fix+6 & 0x4000`) and a real competition
  (`fix+4 != 0xffff`); the competition itself is found by walking the
  mode's own table inline — grade `+0x5c == 3`, no club (`+0x4e ==
  -1`), the flag word `+0x214` without `0x80000` — the same table
  `fcn_03822ab9` searches, and the cave does not call that function
  because it also resolves clubs (the story arm's host-grade read). The
  game's member test follows (`fcn_0385d79a`, id `0x20e6fe6` through
  the key lookup, both slots), then kind+subject dedup and the cap
  (`mode+0xe4c458 < 6` per day), and the card goes out through
  `fcn_031538bf` with day_end's own eight pushes — pair `0x24fbb38`,
  the record globals `0x24fbb78`/`0x24fbb68`, subject = comp id, day
  tag = yesterday — with `ecx` = the news table. The card lands on the
  Competition board's own builders (`fcn_036b0014` / `fcn_036b040e` /
  `fcn_036b0ae8`), the same readers that format vanilla's card.
  `should_arm_digest` is the Python mirror; `test_cave_digest` asserts
  the arm byte-for-byte, the stage→kind map, every gate, the cap and
  the cross-run dedup.

* **The standing ranking card and the daily floor (batch J).** Vanilla
  never posts kind `0x44` for a gap of one or two places (the movement
  post needs `abs(place - ref) >= THRESHOLD`, and no other function
  posts the ranking kind between refreshes), so on a quiet day the cave
  now backfills the top table itself: after the rank-top block decides
  not to post (gap below the threshold, or an unset reference that it
  records from the very first card), the day's flow ends at `leave__`
  and, if nothing is pending for the kind, one standing record goes out
  through `fcn_031538bf` with the rank card's own eight pushes — the
  `0x44` subject = the user's club, the pair global, today's date, the
  place `fcn_0381e2eb` returns — never ahead of the story, never when
  the day already carried a movement card, and never twice a day. The
  queue block also calls the game's own rumor step (`fcn_036250cf`,
  the no-argument wrapper of `fcn_03624b9b` that the after-match
  `fcn_036101d9` → `fcn_03627f98` day-end chain calls) while its
  queue is empty and bit 0 is clear, so the Growth board's rumor card
  and the rest of the native day-end feed keep arriving on days with
  nothing to report. Together with the story, the leader card, the
  staff card and the digest, a day with results carries at least five
  cards from the cave itself; a quiet day carries three plus the
  rumor step (`test_cave_floor`). Two contracts the assembly learned
  the hard way: `fcn_0313844f` returns its flag in **AL only** (the
  upper EAX bits are the caller's leftovers — every call site tests
  the byte), and the backfill sits after `leave__: add esp, 0x60`
  because the digest's gates jump straight to that label. The mirrors
  are `should_arm` (now the movement card's own gate, reference
  included), `should_arm_standing` and `should_run_rumor_step`;
  `test_cave` covers the standing post's both cards and the
  reference restore, `test_cave_story` the four- and five-record
  days, and `test_cave_queue` the step's three conditions.

* **Same-day dedup: the floor survives the calendar (batch K).** The
  news table is never cleared — `fcn_031538bf` only fills `0xff`
  slots, and every writer of `ecx+0x6c640` / `mode+0xe4a530` in the
  decompiled C is the poster, a record copy or a reader — so a
  kind-only pending check posted each daily card exactly once *ever*:
  after the first day the staff card (its reader
  `fcn_0367c341` compares `+0x1c` against today), the leader card,
  the ranking cards and the next year's deadline day were all
  disarmed for the rest of the career. Every daily block now walks
  the table itself and compares the record's date field against
  **its own post's date source** — the staff block `[ebp+0]` (the
  packed today its arg4 stamps), the rank/leader/standing blocks
  `*(0x262b1b8)`, the window block `*(0x2624040)` — so one card per
  day, yesterday's records never block, and the deadline day comes
  back the next January. The readers split cleanly along this line:
  the ranking (`fcn_03685f6c`, first match, then *live*
  `fcn_03138333`/reference queries), leader and story builders are
  flag-style — one record renders current data forever — while the
  staff board date-gates and needs the daily stamp. The cave no
  longer calls `fcn_0313844f` at all (its AL-only contract is kept
  as a note); `World.rollover` + `test_cave_floor`'s second day
  prove the quiet day and the match day both refill, and
  `test_cave_staff`/`test_cave_window` gained the paired
  old-record-doesn't-block cases.

`sider/test_news.py` covers all of it (generator/Lua/site agreement,
install and rollback for both hooked sites, every gate, the reader
proofs, the digest's record, the five-card floor and its second
day); `sider/test_safety.py` covers the writes.

## Appendix A: steps of a day

Steps called from the four bodies of section 3 (60 C lines and more), in the order of
the code. "events asked" = the event numbers the function itself tests.

| function | called from | C lines | events asked | uses |
|---|---|---|---|---|
| `fcn_035d8b2e` | day begin | 181 | - | - |
| `fcn_03640d19` | day begin | 1280 | 3, 23, 25, 49 | random, wage bill, team strength |
| `fcn_03664a3d` | day begin | 111 | 1, 3, 6 | - |
| `fcn_0365c89a` | day begin | 177 | 3, 6 | day state, negotiation step |
| `fcn_03661f6b` | day begin | 144 | 1, 3, 6, 30 | day state |
| `fcn_036e20d2` | day begin | 114 | 1, 3, 6, 12, 14 | - |
| `fcn_03656fa5` | day begin | 449 | - | random, rating, salary, team strength, day state |
| `fcn_0364b81c` | day begin | 302 | 11 | random, staff report |
| `fcn_03676016` | day begin | 115 | 31, 45 | staff report |
| `fcn_0362579a` | day begin | 174 | 3, 6 | rating |
| `fcn_03632aa8` | day begin | 89 | - | - |
| `fcn_0363e8bb` | day begin | 930 | - | - |
| `fcn_035f51fe` | day end | 81 | - | - |
| `fcn_036fc11a` | day end | 240 | - | - |
| `fcn_03701dd5` | day end | 306 | - | - |
| `fcn_036696e1` | day end | 233 | 41, 43, 44 | - |
| `fcn_0362eb70` | day end | 139 | 41, 42, 43, 44 | - |
| `fcn_03664d29` | day end | 77 | 9 | day state |
| `fcn_0365692c` | day end | 266 | - | random, rating, team strength, day state |
| `fcn_0365cbbc` | day end | 86 | 9 | day state, negotiation step |
| `fcn_036e067a` | day end | 232 | 5, 13, 15 | complete transfer, staff report, news |
| `fcn_036fbe88` | day end | 115 | - | - |
| `fcn_0366f4bb` | day end | 60 | 6, 19, 23, 26, 27, 28, 29 | - |
| `fcn_0366d620` | day end | 228 | 23 | - |
| `fcn_03640686` | day end | 276 | 23 | - |
| `fcn_03652198` | day end | 111 | 4, 7 | random, scout search |
| `fcn_0363beba` | day end | 77 | 48 | staff report |
| `fcn_03634561` | day end | 85 | - | - |
| `fcn_03633690` | day end | 372 | - | - |
| `fcn_036f9395` | day end | 566 | - | - |
| `fcn_036f5728` | day end | 145 | 17 | - |
| `fcn_03621fab` | day end | 66 | - | - |
| `fcn_0360b189` | day end | 107 | - | - |
| `fcn_036e469b` | day end | 218 | - | - |
| `fcn_036365e6` | day end | 379 | - | staff report |
| `fcn_03708fd5` | after matches 1 | 128 | - | - |
| `fcn_03705515` | after matches 2 | 339 | - | random, staff report |
| `fcn_03637230` | after matches 2 | 167 | - | team strength |
| `fcn_0363c32e` | after matches 2 | 1400 | - | - |
| `fcn_036e3f46` | after matches 2 | 258 | - | - |
| `fcn_0370403e` | after matches 2 | 156 | - | - |
| `fcn_036793c1` | after matches 2 | 73 | - | - |
| `fcn_0364418c` | after matches 2 | 206 | - | - |
| `fcn_0362af8a` | after matches 2 | 284 | - | team strength |
| `fcn_03633f22` | after matches 2 | 222 | - | - |
| `fcn_03631f2d` | after matches 2 | 313 | - | - |
| `fcn_03627f98` | after matches 2 | 385 | - | rating |

Large functions (250 C lines and more) called by these steps:

| function | called by | C lines | events asked | uses |
|---|---|---|---|---|
| `fcn_03623a38` | `fcn_03627f98` | 489 | - | random |
| `fcn_0362636e` | `fcn_03627f98` | 583 | - | random |
| `fcn_0362e2bd` | `fcn_0362eb70` | 359 | - | rating |
| `fcn_03634e91` | `fcn_036365e6` | 270 | - | random, staff report |
| `fcn_03635675` | `fcn_036365e6` | 548 | - | - |
| `fcn_03638a08` | `fcn_0363beba` | 657 | - | - |
| `fcn_036435a7` | `fcn_0364418c` | 374 | - | wage bill |
| `fcn_0364692a` | `fcn_0364b81c` | 1202 | - | random |
| `fcn_03651767` | `fcn_03652198` | 416 | - | - |
| `fcn_0364f2ca` | `fcn_03652198` | 1381 | - | random, rating, fee, team strength, squad needs, staff report |
| `fcn_03653d49` | `fcn_0365692c` | 426 | - | - |
| `fcn_03654736` | `fcn_03656fa5` | 539 | - | random, rating |
| `fcn_03655c6b` | `fcn_03656fa5` | 334 | - | - |
| `fcn_03659b50` | `fcn_0365c89a` | 1621 | - | random, salary, fee, staff report |
| `fcn_03661380` | `fcn_03661f6b` | 304 | - | rating |
| `fcn_036602e5` | `fcn_03661f6b` | 392 | 30 | random, squad needs |
| `fcn_0366365b` | `fcn_03664d29` | 769 | 5, 8 | random, salary, complete transfer, staff report |
| `fcn_03668ee8` | `fcn_036696e1` | 310 | - | random |
| `fcn_0366e79f` | `fcn_0366f4bb` | 455 | - | - |
| `fcn_03672359` | `fcn_03676016` | 261 | - | - |
| `fcn_036dfd95` | `fcn_036e067a` | 366 | - | staff report |
| `fcn_036e1665` | `fcn_036e20d2` | 405 | 12, 14 | random, rating, staff report, news |
| `fcn_036fb5de` | `fcn_036fbe88` | 445 | - | - |
| `fcn_037010dc` | `fcn_03701dd5` | 517 | - | - |
| `fcn_0362c6ad` | `fcn_03705515` | 1125 | - | random |

## Appendix B: classes of the career modes

From the exe's type records (`rtti.py`, `output/classes.tsv.xz`). "Functions of its
own" = entries of the class's function table that no other class has; the first is
usually the destructor.

| class | table | functions of its own |
|---|---|---|
| `menu::AccountingPayment` | `0x01fb3fcc` | `0x03199488` `0x0319ac5b` `0x031985fd` `0x03197cdc` |
| `menu::MainMenuML` | `0x01fb604c` | `0x031a25cc` `0x031a4b83` `0x031a2204` `0x031a502c` `0x031a4ee7` `0x031a269b` … (7 in all) |
| `menu::MatchFromSchedule` | `0x020370ac` | `0x0335e134` `0x0335dde7` `0x0335e164` `0x0335f1e8` `0x0335e249` |
| `menu::MenuModeGrowthReport` | `0x01fb1d94` | `0x03183faa` `0x0318c016` `0x031827a6` `0x03182557` |
| `menu::MenuModeMLCoachEdit` | `0x01fb5424` | `0x0319fba9` `0x0319fbd9` `0x0319fe1d` `0x031a0876` `0x031a0916` `0x0319fd15` … (8 in all) |
| `menu::MenuModeMLCoachHallOfFame` | `0x01faf924` | `0x03176a83` `0x03179283` `0x03171d39` `0x03179018` `0x03177b0d` `0x03175a97` … (9 in all) |
| `menu::MenuModeMLCoachMenu` | `0x01fb01ec` | `0x0317c519` `0x0317c5d5` `0x0317c12a` `0x0317bec1` `0x0317bd68` |
| `menu::MenuModeMLCoachSeasonResult` | `0x01fafd6c` | `0x0317a692` `0x0317bcb2` `0x0317adb2` `0x0317bc06` `0x0317bc5c` |
| `menu::MenuModeMLCoachTitleCollection` | `0x01fae9e4` | `0x0316d746` `0x0316e695` `0x0316c99e` `0x0316d38b` `0x0316f3a5` `0x0316db23` … (8 in all) |
| `menu::MenuModeMLMoneyReport` | `0x01fb4fc4` | `0x0319eb57` `0x0319ec13` |
| `menu::MenuModeMLNegociationAdjust` | `0x01fab85c` | `0x03158ce5` `0x031592fc` `0x03154b6f` `0x03155957` `0x03154799` `0x031591cc` |
| `menu::MenuModeMLNegociationCountDown` | `0x01fae024` | `0x0316a843` `0x0316aeaf` `0x0316a206` `0x03169e47` `0x03169e17` |
| `menu::MenuModeMLNegociationDetail` | `0x01fac2dc` | `0x0315d3fe` `0x0315ce0a` `0x031597df` `0x0315c98a` `0x0315cb2f` `0x0315d65a` … (9 in all) |
| `menu::MenuModeMLNegociationDialog` | `0x02004264` | `0x032ab2d7` `0x032ab39c` `0x032ad02a` `0x032abdee` |
| `menu::MenuModeMLNegociationList` | `0x01fad60c` | `0x031646b0` `0x03167916` `0x0315e4c2` `0x031667be` `0x0316714e` `0x0315ef13` … (14 in all) |
| `menu::MenuModeMLNegociationMenu` | `0x01fadacc` | `0x031694f8` `0x03169528` `0x03168ce0` `0x031685c7` `0x031684bc` |
| `menu::MenuModeMLNickName` | `0x01fb0a3c` | `0x0317e805` `0x0317e95c` `0x0317e626` `0x0317e686` |
| `menu::MenuModeMLPlayerManagement` | `0x01fab21c` | `0x03153dcd` `0x03153f17` `0x03154371` `0x03153b5c` `0x031539af` `0x03153c22` |
| `menu::MenuModeMLPlayerSearchConcept` | `0x01faa0cc` | `0x0315099d` `0x031506d9` `0x031507ad` `0x0315089d` `0x031508fd` |
| `menu::MenuModeMLPlayerSearchRole` | `0x01fa9bc4` | `0x0315051e` `0x031502b8` `0x03150398` `0x0315048e` `0x031504de` |
| `menu::MenuModeMLTrainingSelect` | `0x01fb3c24` | `0x03196da1` `0x03197786` `0x03197a86` `0x031975c8` `0x031973ec` `0x03197558` |
| `menu::MenuModeMLTrainingSkill` | `0x01fb3474` | `0x031949e6` `0x03194b5b` `0x03196b65` `0x03195773` `0x031955d0` `0x03196cb5` … (7 in all) |
| `menu::MenuModeMonthlySchedule` | `0x01fe08b4` | `0x03223e65` `0x032251f3` `0x032238a1` `0x032235be` |
| `menu::MenuModeNationalSchedule` | `0x01fb061c` | `0x0317e447` `0x0317e52a` `0x0317d296` `0x0317cd9d` |
| `menu::MenuModeOfferList` | `0x01fb287c` | `0x0318f369` `0x0318f129` `0x0318e40a` `0x0318f0f9` |
| `menu::MenuModeTeamRoleDialog` | `0x020025bc` | `0x032a78d4` `0x032a7db2` `0x032a762a` |
| `menu::ModeMLAccountingClubBS` | `0x01fb44ec` | `0x0319af7e` `0x0319b259` `0x0319b106` |
| `menu::ModeMLDivisionExchange` | `0x01fb0ecc` | `0x0317f12e` `0x0317fac0` `0x0317f05e` |
| `menu::ModeMLGeneralSettings` | `0x01fb58dc` | `0x031a15e0` `0x031a1768` `0x031a13d4` `0x031a15c0` |
| `menu::ModeMLInputMoney` | `0x0203e524` | `0x03379553` `0x03379e4a` `0x03379e9a` `0x03379eca` `0x033793d6` `0x03379396` |
| `menu::ModeMLPhilosophy` | `0x01fae454` | `0x0316bac2` `0x0316b851` `0x0316bb77` `0x0316b227` |
| `menu::ModeMLPlayerGameData` | `0x01fa9264` | `0x0314bf0a` `0x0314d0ae` `0x0314c688` `0x0314d27f` `0x0314d2bf` |
| `menu::ModeMLRangeSetDialogMoney` | `0x02004a34` | `0x032aec5a` `0x032af58a` `0x032af7f9` `0x032aece9` `0x032aeb93` |
| `menu::ModeMLScoutMenu` | `0x01faadd4` | `0x03152e83` `0x031526cf` `0x0315259f` `0x03153690` `0x03152f12` `0x0315264f` |
| `menu::ModeMLScoutingSettings` | `0x01faa824` | `0x0315164c` `0x031522cf` `0x03150a6c` `0x0315137d` `0x03151f32` |
| `menu::ModeMLSeasonRecord` | `0x01fa6a2c` | `0x031387b8` `0x0313b17e` |
| `menu::ModeMLTeamRoleList` | `0x01fb2dfc` | `0x0318fb2a` `0x03194621` `0x03192c2d` `0x03191045` `0x031945f1` `0x0318fa08` … (8 in all) |
| `menu::ModeOfferAccept` | `0x01fa84c4` | `0x03149286` `0x031488da` `0x03146838` `0x03148fff` `0x03148a2a` `0x03148aec` … (7 in all) |
| `menu::Schedule` | `0x01fe367c` | `0x0322fc09` `0x03231f09` `0x03231b45` `0x03231bf6` `0x0322ff8a` `0x03231a59` … (7 in all) |
| `menu::ScheduleBase` | `0x0203931c` | `0x03367fa2` |
| `menu::ScheduleProgress` | `0x01fe3bcc` | `0x032321fb` `0x03231f19` `0x03234067` `0x03233c6b` |
| `menu::SquadNumberSet_ML` | `0x01f9f014` | `0x031191c1` `0x03117e08` |
| `menu::SquadNumberSet_ML_National` | `0x01f9f154` | `0x031191f1` `0x03117e4e` |
| `menu::SquadNumberSettingSel_ML` | `0x01f9f754` | `0x03119e3a` `0x03119e6a` |
| `menu::TeamSelectDefaultTeamML` | `0x020036c4` | `0x032aa340` `0x032aa28b` |
| `menu::TeamSelectRequestML` | `0x02003de4` | `0x032aaa96` `0x032aaac6` `0x032aadc0` |
| `process::CmnAchievementCheck` | `0x020e0524` | `0x035e5e39` `0x035e5f1e` `0x035e6107` |
| `process::CmnAutoSaveCheck` | `0x020e5f84` | `0x036083b1` `0x03608480` |
| `process::CmnAutoSaveCheckFlow` | `0x020e4cdc` | `0x035ff620` `0x035ff6ef` |
| `process::CmnAutoSaveIdleFlow` | `0x020e4b34` | `0x035ff089` `0x035fefd4` `0x035ff2d8` `0x035fef05` |
| `process::CmnAutoSaveSettingIdle` | `0x020e1134` | `0x035e7417` |
| `process::CmnAutoSystemSaveIdleFlow` | `0x020e161c` | `0x035e7a7a` `0x035e78ed` `0x035e78ad` |
| `process::CmnCheckCompeIndex` | `0x020e8934` | `0x03611ae8` `0x03611c86` |
| `process::CmnCheckCompeRegulation` | `0x020e8c1c` | `0x03611f05` `0x03611fd4` |
| `process::CmnCheckJoinCompe` | `0x020e89ac` | `0x03611b18` `0x03611dc6` |
| `process::CmnCoopSettingsCheck` | `0x020dffd4` | `0x035e5670` `0x035e580e` |
| `process::CmnEyeCatchCheck` | `0x020e657c` | `0x036092d3` `0x03609303` |
| `process::CmnGrowthCheck` | `0x020e7e94` | `0x0360f02d` `0x0360f0fc` |
| `process::CmnHallPlayerCheck` | `0x020e7cec` | `0x0360edda` `0x0360eea9` |
| `process::CmnInfoAccumulation` | `0x020e1d04` | `0x035f5515` `0x035f55e4` |
| `process::CmnLeagueRankingSel` | `0x020e0384` | `0x035e5bea` `0x035e5cb9` |
| `process::CmnLoadIdle` | `0x020e219c` | `0x035f88ed` `0x035f9aa2` `0x035fa42c` `0x035f9b22` `0x035fa45c` |
| `process::CmnLoadTeamDataIdle` | `0x020deb24` | `0x035e24af` `0x035e26c3` `0x035e2693` `0x035e2733` `0x035e2b9d` |
| `process::CmnMatchInit` | `0x020e40ec` | `0x035fe2cf` `0x035fe39e` |
| `process::CmnMatchOnlyDataCopy` | `0x020e34b4` | `0x035fd5af` `0x035fd67e` |
| `process::CmnMatchReportMenuReturn` | `0x020e6734` | `0x03609529` `0x036095f8` |
| `process::CmnMatchResultCheck` | `0x020e746c` | `0x0360dc3c` `0x0360dd0b` |
| `process::CmnModeClubGamePlanCreation` | `0x020e371c` | `0x035fd7fe` `0x035fd8cd` |
| `process::CmnModeInit` | `0x020e91b4` | `0x0361251d` `0x036125ec` |
| `process::CmnModeLiveDataAttach` | `0x020dfe14` | `0x035e536d` `0x035e4598` `0x035e5492` |
| `process::CmnModeMainMenuGamePlanCreation` | `0x020e3bfc` | `0x035fdd83` `0x035fde52` |
| `process::CmnModeMainMenuGamePlanRelease` | `0x020e3e6c` | `0x035fe113` `0x035fe1e2` |
| `process::CmnModeNationalGamePlanCreation` | `0x020e398c` | `0x035fda7e` `0x035fdb4d` |
| `process::CmnMonthlyBestElevenCheck` | `0x020e79a4` | `0x0360e645` `0x0360e714` |
| `process::CmnMonthlyCheck` | `0x020e7b54` | `0x0360ea9e` `0x0360eb6d` |
| `process::CmnMonthlyScheduleCheck` | `0x020e77cc` | `0x0360e261` `0x0360e330` |
| `process::CmnMyDataCheck` | `0x020e4e8c` | `0x035ff85e` `0x03606652` |
| `process::CmnOffModeGate` | `0x020df9bc` | `0x035e411b` `0x035e430f` |
| `process::CmnOfferListGamePlanCreation` | `0x020e30ac` | `0x035fd211` `0x035fd2e0` |
| `process::CmnOfferListGamePlanRelease` | `0x020e331c` | `0x035fd3f3` `0x035fd4c2` |
| `process::CmnOfferTeamInfoReturn` | `0x020e27c4` | `0x035fc8d8` `0x035fc9a7` |
| `process::CmnOpCheck` | `0x020e8ebc` | `0x0361234e` `0x0361241d` |
| `process::CmnPostCompeMenuReturn` | `0x020e46f4` | `0x035fe8d9` `0x035fe9a8` |
| `process::CmnPostCompeSelReturn` | `0x020e4534` | `0x035fe696` `0x035fe765` |
| `process::CmnPostLoadModeCheck` | `0x020e6c7c` | `0x03609b23` `0x03609bf2` |
| `process::CmnPostMatchUserCheck` | `0x020e81f4` | `0x0360f859` `0x0360f928` |
| `process::CmnPostMenuReturn` | `0x020e68ec` | `0x03609728` `0x036097f7` |
| `process::CmnPostSaveModeCheck` | `0x020e6ab4` | `0x03609927` `0x036099f6` |
| `process::CmnPromoDemoCheck` | `0x020e62bc` | `0x03608719` `0x036087e8` |
| `process::CmnReportEventCheck` | `0x020e579c` | `0x0360732e` `0x036073da` |
| `process::CmnReportEventFadeWaiting` | `0x020e5514` | `0x03606ef9` `0x03606fde` `0x0360702e` |
| `process::CmnRequestTeamInfoReturn` | `0x020e2954` | `0x035fcae9` `0x035fcbb8` |
| `process::CmnResetInit` | `0x020dda4c` | `0x035e1811` `0x035e1841` `0x035e1a7b` |
| `process::CmnReturnCoopSettingsCheck` | `0x020e004c` | `0x035e56a0` `0x035e592b` |
| `process::CmnReturnMemberList` | `0x020e06b4` | `0x035e61d4` `0x035e62a3` |
| `process::CmnRoleReportCheck` | `0x020e529c` | `0x03606c2e` `0x03606cfd` |
| `process::CmnSaveDataSaveCancel` | `0x020e5964` | `0x03607bae` `0x03607c7d` |
| `process::CmnSaveIdle` | `0x020e10bc` | `0x035fc2e9` |
| `process::CmnScheduleProcessCheck` | `0x020e5c64` | `0x03607db9` `0x03607e8c` |
| `process::CmnSeasonGrowthCheck` | `0x020e7614` | `0x0360df60` `0x0360e02f` |
| `process::CmnSetBGSave` | `0x020ea91c` | `0x036149ca` `0x03614a99` |
| `process::CmnStaffReportCheck` | `0x020e5104` | `0x036068f8` `0x03606ae2` |
| `process::CmnStandingsCheck` | `0x020e8054` | `0x0360f475` `0x0360f544` |
| `process::CmnStorageCheckOP` | `0x020e5df4` | `0x03608215` `0x036082e4` |
| `process::CmnSystemSaveIdle` | `0x020e13a4` | `0x035e781d` `0x035e76a0` `0x035e7680` |
| `process::CmnTeamDataSaveIdle` | `0x020e2624` | `0x035fc838` `0x035fc6bb` `0x035fc5f3` `0x035fc69b` |
| `process::CmnTeamInfoGamePlanCreation` | `0x020e2bbc` | `0x035fcca5` `0x035fcd74` |
| `process::CmnTeamInfoGamePlanRelease` | `0x020e2e44` | `0x035fcf1e` `0x035fd00d` |
| `process::CmnTeamSelCancel` | `0x020e0f2c` | `0x035e722b` `0x035e72fa` |
| `process::CmnUpdateAutoSaveSetting` | `0x020e6114` | `0x0360856d` `0x0360863c` |
| `process::CmnUpdateDayBegin` | `0x020e6f24` | `0x03609e57` `0x03609d22` `0x03609ec7` |
| `process::CmnUpdateDayEnd` | `0x020e71bc` | `0x0360b7af` `0x0360b08e` `0x0360b8ca` |
| `process::CmnUpdatePostAutoSave` | `0x020e1e94` | `0x035f5a7d` `0x035f5b4c` |
| `process::CmnUpdatePostMatch` | `0x020e847c` | `0x0360feac` `0x0360fa6e` `0x0360ff0c` |
| `process::CmnUpdatePreMatch` | `0x020e872c` | `0x03611182` `0x03611910` |
| `process::CmnUpdateSeasonEnd` | `0x020e48ac` | `0x035feb08` `0x035febd7` |
| `process::CmnUpdateSkipMatch` | `0x020e435c` | `0x035fe49e` `0x035fe56d` |
| `process::CompePDSelCancel` | `0x020ea0cc` | `0x03613f0b` `0x03613fda` |
| `process::CompePostUsersCheck` | `0x020ea3f4` | `0x03614329` `0x036143f8` |
| `process::CompePreUsersCheck` | `0x020ea264` | `0x036140d7` `0x036141a6` |
| `process::CompeTeamSelCancel` | `0x020e9f34` | `0x03613d5f` `0x03613e2e` |
| `process::InfoEvent` | `0x021022dc` | `0x0367bb17` |
| `process::InfoEventBL` | `0x021041c8` | `0x036d9543` `0x036daecb` |
| `process::InfoEventLeague` | `0x021022e8` | `0x0367bb47` `0x0367ba4c` |
| `process::InfoEventML` | `0x021027bc` | `0x036832fd` `0x03685083` |
| `process::InfoNews` | `0x02102a24` | - |
| `process::InfoNewsAfterMatch` | `0x02103588` | `0x036c221d` |
| `process::InfoNewsAfterMatchDetail` | `0x02103384` | `0x036b9f94` `0x036ba046` |
| `process::InfoNewsBeforeMatch` | `0x021039a4` | `0x036cd7f4` |
| `process::InfoNewsCompe` | `0x0210315c` | `0x036b6a3a` |
| `process::InfoNewsGeneral` | `0x02102a30` | `0x0368e696` |
| `process::InfoNewsGrowth` | `0x02102c30` | `0x036933f4` |
| `process::InfoNewsTransfer` | `0x02102e78` | `0x036a7949` |
| `process::InfoStaffReport` | `0x021025a8` | `0x03682b67` |
| `process::InfoStaffReportBL` | `0x02103db0` | `0x036d9061` `0x036d9140` |
| `process::InfoStaffReportML` | `0x021025b4` | `0x03682b97` `0x03682f42` |
| `process::KnockOutCreation` | `0x02138bf0` | `0x0376ee12` |
| `process::LeagueCreation` | `0x02138c00` | `0x0376f475` `0x037741b4` |
| `process::LeaguePreUsersCheck` | `0x020df5bc` | `0x035e3c6c` `0x035e3dad` |
| `process::LeagueTeamInfoUserNumCheck` | `0x020df74c` | `0x035e3f7f` `0x035e404e` |
| `process::MLProcessCoachEdit` | `0x020dee0c` | `0x035e3129` `0x035e31f8` |
| `process::ModeDataCreation` | `0x020e1a94` | `0x035e8ba8` `0x035ef91e` `0x035e90eb` `0x035e95c3` |
| `process::ModeDataCreationThread` | `0x020e191c` | `0x035e8b48` `0x035f4b87` |
| `process::OfflineNegociateReturn` | `0x020df0bc` | `0x035e3350` `0x035e341f` |
| `process::PlayerSearch` | `0x020d99c0` | `0x035d7f9c` |
| `process::PracticeCompeCreation` | `0x02138bf8` | `0x0376efdd` |
| `process::ProcessCmnFinanceReportCheck` | `0x020e0bac` | `0x035e68ff` `0x035e69ce` |
| `process::ProcessCmnLotCheck` | `0x020e0d74` | `0x035e6bcb` `0x035e6c9a` |
| `process::ProcessCmnMainMenuSelector` | `0x020e9454` | `0x036129d3` `0x03612a88` |
| `process::ProcessCmnModeTmpWork` | `0x020d9630` | `0x035d4e01` |
| `process::ProcessCmnModeTmpWork::NewsTexture` | `0x020d9628` | `0x035d3dfb` |
| `process::ProcessCmnNationalResultCheck` | `0x020e085c` | `0x035e6370` `0x035e643f` |
| `process::ProcessCmnPreMainCheck` | `0x020e9754` | `0x03612c40` `0x03612c80` `0x03612d35` |
| `process::ProcessCmnSeasonResultCheck` | `0x020e09fc` | `0x035e66df` `0x035e67ae` |
| `process::SpecialCoachTitleSet` | `0x02101168` | `0x036662b8` |
| `process::SpecialTitle` | `0x02101080` | `0x036661c8` |
| `process::SpecialTitleSetAFC` | `0x021010f8` | `0x0366c735` `0x0366691d` `0x0366a4ed` `0x0366696d` `0x03666999` `0x036668dd` |
| `process::SpecialTitleSetCONMEBOL` | `0x021010c0` | `0x0366a3d8` `0x0366689d` |
| `process::SpecialTitleSetUEFA` | `0x02101088` | `0x036667f1` `0x0366662d` |
| `process::SpecialTitleSetWorld` | `0x02101130` | `0x0366a602` `0x0366bd92` `0x03666b95` `0x03666a99` `0x03666b55` `0x036661f8` … (7 in all) |
| `process::UpdateDayBeginThread` | `0x020e6f90` | `0x03609e27` `0x0360b06e` |
| `process::UpdateDayEndThread` | `0x020e7228` | `0x0360b6e3` `0x0360dbf0` |
| `process::UpdatePostMatchThread` | `0x020e84e8` | `0x0360fe7c` `0x03611162` |

## Appendix C: the year for a league with a January season

| date | event | what |
|---|---|---|
| 1.1. | 1 | first day of the season: the year plan is written |
| 1.1. | 3 | first transfer window opens |
| 8.1. | 41 | title step of fcn_0362eb70, fcn_036696e1 (process::SpecialTitle, not read) |
| 11.1. | 26 | asked by fcn_0366f4bb and news functions (not read) |
| 30.1. | 4 | day before the first window closes (the daily scout step is left out) |
| 31.1. | 5 | first transfer window closes; renewals: `fcn_036e067a` (12.4) |
| 1.2. | 30 | day after a window closes: computer clubs plan their squads (fcn_036602e5) |
| 15.2. | 48 | report step fcn_0363beba (writes a staff report; not read) |
| 15.3. | 19 | taken to be a national team day (six a year) |
| 16.3. | 20 | the day after event 19 |
| 19.3. | 35 | draw day (process::ProcessCmnLotCheck) |
| 19.3. | 36 | draw day (process::ProcessCmnLotCheck) |
| 16.4. | 37 | draw day (process::ProcessCmnLotCheck) |
| 16.4. | 38 | draw day (process::ProcessCmnLotCheck) |
| 9.5. | 11 | asked by fcn_0364b81c (not read) |
| 25.5. | 19 | taken to be a national team day (six a year) |
| 26.5. | 20 | the day after event 19 |
| 28.5. | 39 | draw day (process::ProcessCmnLotCheck) |
| 13.6. | 11 | asked by fcn_0364b81c (not read) |
| 22.6. | 19 | taken to be a national team day (six a year) |
| 23.6. | 20 | the day after event 19 |
| 28.6. | 11 | asked by fcn_0364b81c (not read) |
| 28.6. | 31 | asked by fcn_03676016 (section 16) |
| 30.6. | 14 | half-year step of fcn_036e1665 (section 12.4) |
| 30.6. | 24 | asked by fcn_03649f1f, 616 lines (taken to be the closing of the accounts) |
| 30.6. | 13 | half-year step of fcn_036e067a, fcn_036e1568 (section 12.4) |
| 30.6. | 22 | asked by fcn_0314910f only (not read) |
| 1.7. | 25 | money step fcn_03640d19; asked by process::ProcessCmnFinanceReportCheck |
| 1.7. | 6 | second transfer window opens |
| 26.7. | 45 | asked by fcn_03676016 (section 16) |
| 4.8. | 10 | asked by fcn_0364c065 and the staff report (not read) |
| 20.8. | 19 | taken to be a national team day (six a year) |
| 21.8. | 20 | the day after event 19 |
| 26.8. | 42 | title step of fcn_0362eb70 (process::SpecialTitleSetUEFA, not read) |
| 27.8. | 32 | draw day (process::ProcessCmnLotCheck) |
| 27.8. | 27 | asked by fcn_0366f4bb and news functions (not read) |
| 30.8. | 7 | day before the second window closes (the daily scout step is left out) |
| 31.8. | 8 | second transfer window closes; renewals: `fcn_036e067a` (12.4) |
| 1.9. | 30 | day after a window closes: computer clubs plan their squads (fcn_036602e5) |
| 18.9. | 17 | asked by fcn_036f5728 (not read) |
| 19.9. | 16 | asked by the staff report and a transfer news function (not read) |
| 21.9. | 19 | taken to be a national team day (six a year) |
| 22.9. | 20 | the day after event 19 |
| 26.10. | 19 | taken to be a national team day (six a year) |
| 27.10. | 20 | the day after event 19 |
| 7.11. | 11 | asked by fcn_0364b81c (not read) |
| 10.12. | 33 | draw day (process::ProcessCmnLotCheck) |
| 10.12. | 34 | draw day (process::ProcessCmnLotCheck) |
| 12.12. | 11 | asked by fcn_0364b81c (not read) |
| 20.12. | 49 | money step fcn_03640d19 |
| 24.12. | 48 | report step fcn_0363beba (writes a staff report; not read) |
| 28.12. | 44 | title step of fcn_0362eb70, fcn_036696e1 (not read) |
| 29.12. | 43 | title step of fcn_0362eb70, fcn_036696e1 (not read) |
| 29.12. | 31 | asked by fcn_03676016 (section 16) |
| 29.12. | 11 | asked by fcn_0364b81c (not read) |
| 30.12. | 28 | asked by fcn_0366f4bb and news functions (not read) |
| 31.12. | 12 | half-year step of fcn_036e1665 (section 12.4) |
| 31.12. | 24 | asked by fcn_03649f1f, 616 lines (taken to be the closing of the accounts) |
| 31.12. | 15 | half-year step of fcn_036e067a, fcn_036e1568 (section 12.4) |
| 31.12. | 23 | last day of the season: season-end processing |

## Appendix D: season kind by league id

Table `0x021687d0` (92 rows). Kind 0 = season from 1 July; every other kind = season
from 1 January. The ids are the game's league ids (`fcn_0385662c` gives the league of
a competition); their names are not looked up.

| kind | league ids |
|---|---|
| 0 | 17, 20, 18, 21, 19, 22, 50, 79, 80, 81, 82, 99, 2, 3, 4, 5, 6, 7, 23, 26, 24, 27, 25, 28, 53, 36, 41, 42, 83, 84, 85, 86, 87, 88, 89, 90, 91, 95 |
| 1 | 29, 30, 67, 13400, 13401, 51, 10200, 10201, 8, 9, 10, 76, 77, 78, 11, 12, 13, 100, 101, 102, 14, 29, 68, 59, 54, 38, 92 |
| 2 | 52, 15, 16, 55, 39, 44, 45, 97 |
| 3 | 60, 61, 62, 63, 64, 65, 66, 75, 74 |
| 4 | 40, 46 |
| 5 | 37, 43 |
| 6 | 1, 35, 34, 47, 48, 56 |

## Appendix E: role table

Table `0x0216f85c`, one row of `0x14` bytes per role, raw: three effect numbers
(10 = none, shown as "-") and the number at `+0x0c` ("kind") that `role_multiplier`
tests for 6. Effects 3, 4 and 5 are the ones `role_multiplier` uses; the others are
not followed. The role names are not looked up.

| role | effect 1 | effect 2 | effect 3 | kind |
| --- | --- | --- | --- | --- |
| 0 | - | - | - | - |
| 1 | - | - | - | 0 |
| 2 | - | - | - | 0 |
| 3 | - | - | - | - |
| 4 | 8 | 6 | - | - |
| 5 | - | - | - | - |
| 6 | - | - | - | - |
| 7 | 1 | - | - | - |
| 8 | - | - | - | - |
| 9 | 3 | - | - | - |
| 10 | 1 | - | - | - |
| 11 | 8 | 6 | - | - |
| 12 | 3 | - | - | - |
| 13 | 8 | 7 | - | - |
| 14 | 0 | - | - | 7 |
| 15 | 2 | - | - | 8 |
| 16 | 4 | - | - | 6 |
| 17 | 9 | - | - | 9 |
| 18 | 8 | 7 | 2 | 2 |
| 19 | 8 | 7 | 4 | 1 |
| 20 | - | - | - | 3 |
| 21 | - | - | - | 4 |
| 22 | - | - | - | 5 |

## Appendix F: who asks for each event

For each event number, the functions whose C tests it with `event_on_date` or
`event_on_day` (found by script: the number assigned just before the call). A class
name in brackets = the function is in that class's table.

| event | asked by |
|---|---|
| 1 | `fcn_031a502c` (menu::MainMenuML), `fcn_0360a350`, `fcn_03661f6b`, `fcn_03664a3d`, `fcn_036d7d15`, `fcn_036d9140` (process::InfoStaffReportBL), `fcn_036daecb` (process::InfoEventBL), `fcn_036e20d2` |
| 3 | `fcn_0360a350`, `fcn_0362579a`, `fcn_03640d19`, `fcn_0365c89a`, `fcn_03661f6b`, `fcn_036623d3`, `fcn_03664a3d`, `fcn_036800a9`, `fcn_03682f42` (process::InfoStaffReportML) … (15 in all) |
| 4 | `fcn_03652198` |
| 5 | `fcn_03137118` (menu::MainMenuBL), `fcn_031a502c` (menu::MainMenuML), `fcn_0329c6cf` (menu::MainMenuBL), `fcn_03609ec7` (process::CmnUpdateDayBegin), `fcn_0360bf0c`, `fcn_03658eda`, `fcn_0366365b`, `fcn_03682f42` (process::InfoStaffReportML), `fcn_03695b10` … (13 in all) |
| 6 | `fcn_031a502c` (menu::MainMenuML), `fcn_0360a350`, `fcn_0362579a`, `fcn_0365c89a`, `fcn_03661f6b`, `fcn_03664a3d`, `fcn_0366f4bb`, `fcn_036800a9`, `fcn_03682f42` (process::InfoStaffReportML) … (14 in all) |
| 7 | `fcn_03652198` |
| 8 | `fcn_03137118` (menu::MainMenuBL), `fcn_03156db0`, `fcn_0315916c`, `fcn_0315a7b6`, `fcn_0315f11b`, `fcn_031a502c` (menu::MainMenuML), `fcn_0329c6cf` (menu::MainMenuBL), `fcn_03609ec7` (process::CmnUpdateDayBegin), `fcn_0360bf0c` … (17 in all) |
| 9 | `fcn_03658821`, `fcn_0365cbbc`, `fcn_0365df66`, `fcn_03664d29`, `fcn_036e2d84`, `fcn_0388d1c3` |
| 10 | `fcn_0364c065`, `fcn_03682f42` (process::InfoStaffReportML), `fcn_0385477f` |
| 11 | `fcn_0364b81c`, `fcn_036823b8`, `fcn_036a69e1`, `fcn_038aee47` |
| 12 | `fcn_036e1665`, `fcn_036e20d2` |
| 13 | `fcn_0367affd`, `fcn_036e067a`, `fcn_036e1568` |
| 14 | `fcn_036e1665`, `fcn_036e20d2` |
| 15 | `fcn_0367affd`, `fcn_036e067a`, `fcn_036e1568` |
| 16 | `fcn_03682f42` (process::InfoStaffReportML), `fcn_0369655a`, `fcn_036d9140` (process::InfoStaffReportBL) |
| 17 | `fcn_036f34be`, `fcn_036f5728` |
| 19 | `fcn_031a502c` (menu::MainMenuML), `fcn_0360a350`, `fcn_0366f4bb`, `fcn_0367b994`, `fcn_03681aeb`, `fcn_038703cc` |
| 20 | `fcn_035fde52` (process::CmnModeMainMenuGamePlanCreation), `fcn_0367d797`, `fcn_036893b3`, `fcn_0368bc98`, `fcn_036d68df`, `fcn_036d6b8f`, `fcn_036da4d0`, `fcn_038700b7`, `fcn_038703cc` |
| 22 | `fcn_0314910f` |
| 23 | `fcn_0314910f`, `fcn_0329ae56` (menu::MainMenuBL), `fcn_032b5298` (menu::MainMenuChoiceLeague), `fcn_0360bf0c`, `fcn_03612ef7` (process::PreMainCheckThread), `fcn_03640686`, `fcn_03640d19`, `fcn_0366d620`, `fcn_0366f4bb` … (14 in all) |
| 24 | `fcn_031a502c` (menu::MainMenuML), `fcn_03649f1f`, `fcn_0364c065`, `fcn_03682f42` (process::InfoStaffReportML) |
| 25 | `fcn_035e69ce` (process::ProcessCmnFinanceReportCheck), `fcn_03640d19` |
| 26 | `fcn_03606928`, `fcn_03631bb6`, `fcn_0366f4bb`, `fcn_03683d47`, `fcn_036d0c58`, `fcn_036d9b56` |
| 27 | `fcn_03631bb6`, `fcn_0366f4bb`, `fcn_03683d47`, `fcn_036d0c58`, `fcn_036d9b56` |
| 28 | `fcn_03631bb6`, `fcn_0366f4bb`, `fcn_03683d47`, `fcn_036d0c58`, `fcn_036d9b56` |
| 29 | `fcn_03631bb6`, `fcn_0366f4bb`, `fcn_03683d47`, `fcn_036d0c58`, `fcn_036d9b56` |
| 30 | `fcn_036602e5`, `fcn_03661f6b` |
| 31 | `fcn_0360a350`, `fcn_03676016`, `fcn_03682f42` (process::InfoStaffReportML), `fcn_036d0796` |
| 32 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 33 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 34 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 35 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 36 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 37 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 38 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 39 | `fcn_035e6c9a` (process::ProcessCmnLotCheck), `fcn_036cdb49` |
| 41 | `fcn_0362eb70`, `fcn_036696e1` |
| 42 | `fcn_0362eb70`, `fcn_0366638e`, `fcn_036667f1` (process::SpecialTitleSetUEFA) |
| 43 | `fcn_0362eb70`, `fcn_036696e1` |
| 44 | `fcn_0362eb70`, `fcn_036696e1` |
| 45 | `fcn_0360a350`, `fcn_03676016` |
| 47 | `fcn_036523fb` |
| 48 | `fcn_031a269b` (menu::MainMenuML), `fcn_031a502c` (menu::MainMenuML), `fcn_0329ce18` (menu::MainMenuBL), `fcn_0360a350`, `fcn_0363beba`, `fcn_03682f42` (process::InfoStaffReportML) |
| 49 | `fcn_03640d19` |

## Appendix G: rounds of a league of 20 teams

From `pes database/exe`, run `python3 tools/fixtures.py 20` to print all 38 rounds. Teams are numbered by their position in the competition list, starting at 1. The first team in each pair is inferred to be the home side. For example:

```text
round  1: 1-11  2-12  3-13  4-14  5-15  6-16  7-17  8-18  9-19  10-20
```

Rounds 20–38 reverse the pairings of rounds 1–19. Every third and seventh round exchanges places with its return match (section 5.3).
