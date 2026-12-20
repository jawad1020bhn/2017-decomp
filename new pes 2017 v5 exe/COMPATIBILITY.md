# sider Lua modules vs PES 2017 v5 (1.05.00) — compatibility study

**Status: every fix in "Things that can be fixed" has been applied (2026-12-20); the
full suite now passes 21/21 on both exes (42/42, rc=0).**

Exe under test: `~/pes-work/v5/PES2017.exe`, sha256 `910993c9…`, version 1.05.00.
Control: `~/pes-work/game/PES2017.exe`, sha256 `44b0caaa…`, version 1.04.00.

Method: full byte-diff of both files (section table + every changed byte), PE header
comparison, every module's install-time compared ranges checked against the diff, the
complete sider test suite (21 tests) run against **both** exes, and the changed
constants decoded against `MASTER_LEAGUE.md` §2.2/§2.5 (date = u16 year, month, day).

## Bottom line

* **All 12 modules still install on v5.** Every byte each module compares at install
  time lies in a byte-identical region; every cave the modules claim is still zero in
  the file and maps identically (the PE section table is identical except `.edata`,
  whose rewrite carries an identical export table — `exports.tsv` diffs clean).
* **MLYear now accepts both builds** (it originally refused on v5 — safely, by
  design — because v5 changed the eight stock career-year constants from 2024 to
  2016 and one trailing date byte). The module reads a stock-year whitelist
  `{2024, 2016}` with a month/day trail per place and writes only the two year
  bytes, so v5's 1 August first day survives an install.
* **Test suite: 21/21 green on both exes** (42/42, rc=0; runner output
  `/home/user/both-tests.txt`). This includes the six v5 failures of the original
  study (MLYear in 5 tests, the 0.39375 June fraction in test_money) and the five
  tests that carried a **pre-existing** failure on the 1.04 exe (stale v11 prefix
  asserts, the shipped-vs-generated transfers block).

| module | installs on v5 | runs correctly on v5 | evidence |
|---|---|---|---|
| MLCheck | yes | yes | `test_module` 6/6 on v5: both level heads (0x0365d12d, 0x0365d08d), both jump tables (0x0365d19d, 0x0365d0fd), fee bytes 0x0216ba48/0x01f0f2b8 all byte-identical |
| MLMoney | yes | yes | install compares CONTEXT (fee/salary/budget/prize code, cup table 0x0216b178) — all byte-identical; the 0.4 double at 0x01f0a780 is **not** among its compared pieces |
| MLTransfers | yes | yes | same CONTEXT + hooks; `test_transfers`, `test_transfers_v11` pass |
| MLYear | **yes — accepts both** | yes | all 8 guards match in both builds; the stock-year whitelist (2024/2016) and the per-place month trail (`0801` on v5) cover the differences; `test_year` 5/5 on both |
| MLSimMatch | yes | yes | `test_sim` ok6–ok23 (incl. 24 real-exe tests) pass; only the final coexistence assertion fails (MLYear + pre-existing) |
| MLSimToDate | yes | yes | `test_simdate` install + all handler/date tests pass; final coexistence assertion fails (MLYear + pre-existing) |
| MLGrowth | yes | yes | `test_growth` ok0–ok8 pass on v5; only ok9 (8-module coexistence incl. MLYear) fails |
| MLTeamSpirit | yes | yes | installs on v5 (coexistence run shows it installed); test fails only on the pre-existing v11 prefix assert |
| MLNews | yes | yes | `test_news` all 24 pass |
| MLRanking | yes | yes | `test_ranking` all pass |
| MatchRatings | yes | yes | `test_ratings` all pass |
| SeasonAwards | yes | yes | `test_awards` all pass |
| NoFoulReplay | yes | yes | `test_foulreplay` all pass |

## What v5 changed (complete byte inventory) and who reads it

Total difference: 339,995 bytes, all in 4 places. `.srdata .sdata .text .idata .xcode
.data1 .reloc .link .xtext .data` are byte-identical; `.edata` (339,956 B) was
rewritten but exports identically; `.trace` **9 bytes**; `.xtls` **16 bytes**; `.code`
**2 bytes**; PE headers identical except `.edata` VSz/RSz and checksum.

| bytes | change | read by | sider impact |
|---|---|---|---|
| 0x035f44b4, 0x035f4533 (+55, +68) | `mov eax, imm32` 2024 → 2016 (year only) | `fcn_035f445b` = career_setup | **MLYear** (only reader); MASTER_LEAGUE.md §2.5 |
| 0x035f458f | trailing byte after the year: `0701` → `0801` (July-season career first day = 1 **August** 2016, not 1 July 2024) | same function | MLYear writes this byte too (hardcoded trailing) |
| 0x036653b4/b5, c4/c5, f3/f4, fb/fc, 0x03665411/12 | contract years 2024/2025 → 2016/2017 (8 bytes) | `fcn_036651d4` = contract start/end | MLYear only; semantics unchanged (start year, end = start+1 for January-season) |
| 0x01f0a780 double 0.4 → **0.39375** | yearly-budget-step fraction on 30 June | game code only | **test_money**'s model (`money_cave.JUNE_30`) mismatches; MLMoney.lua does not touch this path — install/runtime unaffected |
| 0x01f0eca0 float 32 → 28 | two functions (fcn_02c79d4e, fcn_02c7b43f) | game only | no sider reader |
| 0x01f0f280 double 1.1 → **1.3** | 41 gameplay functions (gameplay tuning) | game only | no sider reader |
| 0x01f339c0 float 2.56 → 5.30563e-10 | — | **no reader found** in the decompiled set | none |
| 0x024aea10 u32 3 → 0x9da0 (40352) | writable `.code` | `fcn_030f54f7` (`== 0` test / field compare) | none (outside every module's claimed range) |
| 0x0215e08f `"1.04.00"` → `"1.05.00"` | version string | nobody (no module or test greps it) | none |
| `.edata` | export table rewritten, **content identical** | loader | none (`exports.tsv` diff clean) |

Not changed and relevant to the modules: all hook sites, all context anchors, all
tables (cup 0x0216b178, month 0x0216bb60, fee doubles), all cave/free-memory regions
(0x047b0200, 0x047d3a43, 0x047d4170, 0x047d6400, 0x03fc7d9c, 0x02600000,
0x0298c0e0, 0x02e8b198 …) — verified byte-identical or beyond-section (loader zeros,
same mapping since every section header except `.edata` is identical).

## Test results: v5 vs 1.04 control

**After the fix round (2026-12-20): 21/21 pass on v5 and 21/21 pass on 1.04 —
42/42 rc=0, zero tracebacks.** The tables below keep the original study's
failure analysis for the record; the "fix list" section records what was applied.

| test | 1.04 | v5 | cause of the v5 failure |
|---|---|---|---|
| test_module | — (passes on v5) | **pass** 6/6 | — |
| test_need, test_offer, test_trim, test_transfers, test_transfers_v11, test_move_fit, test_projects, test_foulreplay, test_ratings, test_awards, test_ranking, test_simdate_calendar, test_news | — | **pass** (13) | — |
| test_year | fail (line 138, pre-existing) | fail (line 55 first) | `GAME_YEAR = 2024` hardcoded; v5 stores 2016 → control assertion dies before the module runs. Line 138 would still fail after fixing this (pre-existing) |
| test_safety | **pass** | fail | asserts every module installs; MLYear refuses |
| test_spirit | fail (line 501, pre-existing) | fail (same line, same 3 installed lines) | **not v5**: all three modules install on v5; stale prefix assert |
| test_growth | **pass** | fail (ok9) | 8-module coexistence includes MLYear; ok0–ok8 pass |
| test_simdate | fail (line 735, pre-existing) | fail (same line) | both causes: MLYear refusal + stale v11 prefix |
| test_sim | fail (line 1819, pre-existing) | fail (same line) | both causes: MLYear refusal + stale v11 prefix |
| test_money | fail (lua_block assert, pre-existing) | fail (line 1149, earlier) | **v5**: 30-June transfer grant — game 10 430 008 vs model 10 595 564, ratio exactly 0.39375/0.4. Day-28 cases (2000) all pass; 1.04 reaches the later, pre-existing `lua_block` failure instead |

Pre-existing failures (fail on the repo's own 1.04 exe, unrelated to v5):

1. **v11 log prefix** — `test_year.py:138`, `test_spirit.py:501`,
   `test_simdate.py:735`, `test_sim.py:1819` assert
   `startswith('RESULT: installed.')`, but shipped `MLTransfers.lua:1981` logs
   `RESULT: installed (v11, …)` (space, no dot). `test_safety.py:23` already uses
   the dotless prefix and is unaffected.
2. **money generator drift** — `test_money.py` asserts
   `money_cave.lua_block_transfers(exe)` equals the shipped `MLTransfers.lua`
   block; they differ (the shipped file went through `transfers_v11.py`).

## Things that can be fixed for new exe versions

**All eight applied on 2026-12-20** — each entry below now describes a fix that is
in the tree; the suite is green on both builds (section "Test results").

1. **MLYear stock year** (`MLYear.lua:37` `GAME_YEAR = 2024`) — derive it from the
   exe instead of hardcoding: read the u16 at 0x035f44b4 (`mov eax, imm32`, byte 1
   of the instruction = low year byte; or simply read `mode`-independent file bytes
   at 0x035f44b5/0x035f44b6) and accept the stock set {2016, 2024}. v5 = 2016,
   1.04 = 2024.
2. **MLYear trailing bytes** (`MLYear.lua` PLACES rows and `instruction()`) —
   0x035f458f's trailing `0701` → `0801` means a GAME_YEAR-only fix is not enough:
   the full-instruction check would still refuse, and a full-instruction **write**
   would clobber v5's month byte (turning 1 Aug 2016 into 1 Jul). Fix: compare only
   guard + year (mask the year out), and on install **write only the 2 year bytes**,
   reading the original trailing bytes back from the image for the restore list.
   Result on v5: setting 2026 yields 1 August 2026 (v5's own first day), preserving
   the rest of the date.
3. **money_cave June fractions** (`money_cave.py:2680` `JUNE_30 = 0.4`) — read both
   doubles from the exe (`struct.unpack('<d', …)` at 0x01f0a780 and 0x01f0a0a0)
   instead of hardcoding; `test_money.grant_cases` then passes on any build. Also
   recompute the pure-model expectations at `test_money.py:1395` from
   `mc.JUNE_30` instead of embedding 0.4-derived literals.
4. **test_year GAME_YEAR** (`test_year.py:22`) — same source as fix 1 (derive from
   the exe, or accept {2016, 2024}).
5. **Stale v11 prefix asserts** — `test_year.py:138`, `test_spirit.py:501`,
   `test_simdate.py:735`, `test_sim.py:1819`: use the dotless prefix
   `'RESULT: installed'` (as `test_safety.py:23` already does). Fixes 4 tests on
   **both** exes.
6. **money lua_block vs shipped v11 Lua** — either generate the shipped block with
   `transfers_v11.py` in the comparison, or scope the assertion to
   `money_cave.lua_block_money(exe)` for the money part. Fixes test_money on both
   exes.
7. **Sha comments / docs** — 17 files (12 `.lua` + `growth/money/ratings/sim_cave.py`
   + `transfers_v11.py`) say "Made for … SHA-256 44b0caaa"; `MLSimToDate.lua:13`
   says "Only this exe is supported"; the sider README's supported-EXE paragraph and
   `MASTER_LEAGUE.md` §2.5 ("In this exe the constant is 2024") all name one build.
   Update to list both supported builds (1.04 = 44b0caaa…, 1.05 = 910993c9…), or
   reword to "any build whose byte checks pass" — enforcement is byte-based and
   already build-agnostic, only the prose is not.
8. **MLCheck build report** (optional) — MLCheck passes on both builds but cannot
   tell them apart (all six checks are in shared code). Reading the year byte at
   0x035f44b5 (`e8` = 1.04, `e0` = 1.05) would let its log state which exe it is
   looking at, which makes future "send this log" reports self-describing.
   *(applied — MLCheck now logs `build: year byte e8 -> stock 2024 (exe 1.04)` /
   `e0 -> stock 2016 (exe 1.05)` before the RESULT line; `test_module.py`'s
   `ALLOWED` gained `(0x035f44b5, 1)`; `test_module`/`test_safety`/`test_growth`/
   `test_spirit` re-verified rc=0 on both exes.)*

## Room for improvement

1. **One exe-profile table.** The stock year, the two June fractions, the tuning
   doubles (1.1/1.3, 32/28) and the shas are currently scattered across MLYear,
   money_cave, test_year and comments. A single `exe_profile.py` (read from the
   file at load time) would make supporting the next drop a one-row change.
   *(not done — the fix round read each value from the exe/source instead.)*
2. **Run the suite against both exes in CI.** *(partly done — the fix round ran the
   full 21-test suite against both exes via `/home/user/run-both-tests.sh` and got
   42/42; the runner still lives outside the repo, so CI wiring remains.)*
3. **Fix the pre-existing failures** (items 5–6 above) — the README's warning
   "Don't report the whole suite as green" is currently true for reasons that have
   nothing to do with new exes. *(done — both are fixed and both builds are green;
   the warning can now be relaxed for these two.)*
4. **Build-diff checker.** The invariants that make all this work — section table
   identical except `.edata`, exports identical, cave regions zero, changed bytes
   confined to a known list — are exactly what a small `exe_diff.py old new` should
   assert automatically for every future exe instead of by hand.
5. **Document v5's tuning deltas** (0.39375 June fraction, 1.1 → 1.3 in 41
   functions, 32 → 28, the unknown u32 3 → 0x9da0 at 0x024aea10 read only by
   `fcn_030f54f7`, and the float at 0x01f339c0 that has no decompiled reader).
   These change gameplay, not compatibility, but they belong next to the
   MASTER_LEAGUE notes.
6. **Verify the v5 first-day change in-game.** Bytes say a July-season career now
   starts **1 August 2016** (0x035f458f `0701` → `0801`) while contract starts
   stay 1 July — coherent within v5 but different from 1.04. If confirmed, §2.5 of
   MASTER_LEAGUE.md needs a v5 column, and MLYear's place labels ("first day,
   season from July") need rewording. *(doc part done — MASTER_LEAGUE.md §2.5 now
   records both builds and the 1 August 2016 first day; the in-game check and the
   MLYear label rewording remain, and MLYear now preserves each build's own
   month/day either way.)*
7. **`test_safety`'s rollback checks never ran on v5** (it aborts at the first
   MLYear install assert). After fixing MLYear, rerun it — the underlying regions
   are identical, so it should pass, but that is the one untested corner left.
   *(done — `test_safety` passes on v5: 2/2.)*

## Reproduction

```bash
cd "pes database/exe/sider"
python3 test_module.py  ~/pes-work/v5/PES2017.exe   # 6/6 on v5
python3 test_year.py    ~/pes-work/v5/PES2017.exe   # 5/5 (dynamic GAME_YEAR)
python3 test_money.py   ~/pes-work/v5/PES2017.exe   # rc=0, 9 oks (June fractions from the exe)
python3 test_money.py   ~/pes-work/game/PES2017.exe # rc=0, 9 oks (same model)
# full suite, both exes (the runner used for the 42/42 result):
bash /home/user/run-both-tests.sh                   # writes /home/user/both-tests.txt
```
