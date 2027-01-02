# Updating `EDIT00000000 (pes 2017 updated)` — research and plan

Written 2026-12-26, on top of commit `d470f32`. This is a plan, not the update itself:
the January window has not happened yet, so writing transfers now would only lock in
rumours. The code tasks below (37+) should run after the freeze date chosen in §4.

**Status 2027-01-02:** task 51 (injury resistance by age, match animations from FL 27, height / weight / foot /
weak foot checked) and task 52 (41 under-21 players re-rated from real market data, Transfermarkt 26 November 2026 + Golden Boy
2026 — Estêvão 80→83, Bouaddi 80→83, Zaïre-Emery 83→85, mean +2.9, nobody young above 85: the first attempt at
market-value-as-ability put teenagers on 84–89 and was rolled back) and task 53 (the top of the scale re-scaled: classic teams keep the 93–97 legends' tier, current players
capped at 92 with the 88+ tail compressed — Yamal 94→92, Haaland/Mbappé/Doué 90, the nine ex-90s to 89) are done
and packed into the file.

**Status 2026-12-26 (later the same day):** tasks 37–41, 43, 44, 45, 46, 47, 48, 49 and 50 are done and packed into
the file — club and national managers as of 26 Dec, Richarlison → Trabzonspor, the
Vancouver exits, the formations of the four clubs whose new manager's shape is
confirmed by a December line-up (Manchester United, Union Berlin, Rennes, Strasbourg;
task40), formations plus advanced tactics for the 135 clubs whose three presets
shared a single formation, derived from Wyscout 2026-27 team data and calibrated on
the clubs that were already set up (task41; 12 clubs without adequate Wyscout data
skipped), and a full re-rating from EA FC 27 / Football Life 27 with SoFIFA December
potentials encoded as bounded trajectory bonuses (task43; PES 2017 has no potential
field), and playing styles for the players tasks 23/33 had left without evidence,
now judged on December Wyscout figures, FL27 uploaded styles and EA FC 27 cards
(task44), and then every player's style, skills and COM styles evaluated against the
same evidence with nobody skipped (task45; every club/free-agent player now carries a
style that switches on where he plays — centre-backs the passing evidence cannot
confirm default to Build Up), and skills/COM styles synced from the FL27 and EA FC 27
databases with an enrichment-validated PlayStyle map (task46; 8,592 added). Side find:
tasks 44/45's EA matching matched nobody (wrong gender values and column name), so
their style decisions read the file's own abilities instead of EA substats. Per the
real-data-only direction, task48 then re-derived styles and skills purely from open
Wyscout/FBref figures (percentile substats and per-90 thresholds; task46's game-derived
skill additions were left in place, additive as everywhere else), and potentials were
re-derived the same way - Wyscout two-season trajectories and age-peer percentiles with
published peak ages, task43's SoFIFA bonus stripped (task49)), and advanced tactics for
all 496 clubs from Wyscout team data, extending task41's calibration beyond its 135
target clubs (task50; 5 clubs without Wyscout evidence keep their tactics). Task51 then
did the one layer no task had touched — injury resistance now falls with age instead of
being flat (mean 1.05 under 21 to 0.63 over 36), and the seven match animations are
copied from FL 27 wherever its value fits a 2017 field (4,048 set, 2,526 too wide and
kept) — after checking, not rewriting, height / weight / foot / weak foot: the 1,906
players at 180 cm are FL 27's own values (1,437 of them; 180 cm is its modal height too)
and the file agrees 100% with FL 27 on all four for same-person records. The rest
(§5; the January window is task42) still waits for the 3 February freeze.

## Recommendation in one paragraph

Do one more round in the established style — small, numbered `taskN.py` scripts in
`tools/`, each taking the previous `data.dat` and ending with a self-check that only
the intended bytes changed — starting from the current file as the new base, aimed at
**3 February 2027** (after the Premier League, Bundesliga, Ligue 1, Serie A and La Liga
windows close), with an optional short patch for the windows that close 5–9 February.
Do not chase December EA promo cards as ratings, do not copy other people's option
files wholesale, and do not invent player ids. Everything needed already exists in
`tools/` (`task15`/`task30` squad machinery, `task24` managers, `task31`–`33`, `task35`,
`task36`, `exe/tools/savefile.py`); the new round is mostly new *snapshots* of the same
sources plus three small code adjustments (§6).

## 1. What the file is today (audited 2026-12-26)

Unpacked with `exe/tools/savefile.py` (the game's own checks pass, all five hashes
correct; since `task36` this replaces `pesXdecrypter`):

| part | value |
|---|---|
| file | 5,295,839 bytes, sha256 `63a203e2…c5e1` |
| `data.dat` | 5,266,180 bytes (0x505b04), layout as in `exe/NOTES.md` §2 |
| players | 20,157 records of 21,000 allocated (843 zero-filled slots past the count) |
| teams | 636 records: 496 clubs + 126 nations (23 players each) + 7 classics + ML defaults etc. |
| managers | 636 distinct manager ids linked from team records |
| club squads | 20–32 players, 99 clubs full at 32; every club ≥20 players and ≥2 goalkeepers except Al Zawraa (1 GK) |
| free agents | 4,579 players in no squad at all (incl. nations); only 8 all-lowercase made-up names remain |
| top modern overalls | Mbappé 91, Haaland 91, then a 90 group (Courtois, Kane, Dembélé, Rodri…) |

## 2. How it got here

Tasks 11–36 in `tools/` rebuilt the uploaded file to a **12 November 2026** snapshot:
EA FC 27 base ratings (September snapshot), Football Life 27 squads/abilities,
Wyscout 2026-27 minutes to 12 Nov, FotMob five-league squads of 12 Nov
(`Savowai/xr-football@13dbadf`), FPL form, managers to 12 Nov (task 24). The chain is
sequential — task *n* reads task *n−1*'s `data.dat` — and every step re-checks the
written file. Known deliberate leftovers from that round are listed in `tools/README.md`;
the ones that matter for a new round are collected in §3.4.

## 3. What is stale or has changed since 12 November

### 3.1 Club managers (verified against the file, team record +4)

| club | in file | now | since |
|---|---|---|---|
| Manchester United | Michael Carrick | Mauricio Pochettino | sacked 12 Nov, appointed 18 Nov |
| Crystal Palace | Pierre Sage | Thomas Frank | sacked 12 Nov, appointed 16 Nov |
| Stade Rennais | Franck Haise | Walid Regragui | sacked 27 Nov, appointed 14 Dec |
| RC Strasbourg | Hugo Oliveira | Vitor Matos | 18 Nov |
| Havre AC | Jaïr Karam (interim) | Valérien Ismaël | appointed 12 Nov — borderline, verify he is still there |
| Elche CF | Martín Anselmi | Pepe Contreras | 7 Dec (verify) |
| Málaga CF | Juan Funes | Francisco Bravo | Dec (sources disagree on the sacking date) |
| Ipswich Town | Gary O'Neil | — sacked 20 Dec, successor not yet announced at 21 Dec | open |
| 1. FC Union Berlin | Mauro Lustrinelli | **conflicting sources**: Jess Thorup (30 Nov table) vs Didier Digard | must resolve from the club before writing |

Man Utd and Palace are exactly the two clubs task 24 left untouched because they had
no head coach on 12 Nov. Task 24's write-in-place mechanism (name + nationality into
the club's own manager record) plus the `task36` edited-flag fix is all that is needed;
Pochettino's record already exists (he is the USA manager in the file, see §3.2).

### 3.2 National-team managers: half updated

Post-World-Cup replacements already in the file: France (Zidane), Germany (Klopp),
Portugal (Jorge Jesus), Ecuador (Gallardo). Still stale in the file, per FIFA's
24 Dec 2026 review of post-World-Cup coaches:

Netherlands (Koeman → Xavi Hernández), Belgium (Rudi Garcia → Mark van Bommel),
USA (Pochettino → Roberto Martínez), Czechia (Koubek → Santi Denia), Scotland
(Clarke → Pocognoli), Korea Republic (Hong Myung-bo → Robert Moreno), Mexico
(Aguirre → Rafael Márquez), Ghana (Queiroz → interim Kim Lars Björkegren, Oct),
Croatia (Dalić stepped down; successor to confirm).

National *squads* (126 × 23) are World Cup squads; the previous round only ever
*added* FL27 squad members (task 14 step 3), never refreshed them by Nations League
call-ups. Refreshing all squads is a scope decision (§4), not a routine rerun.

### 3.3 Transfers and windows

- **Confirmed already:** Richarlison, Tottenham → Trabzonspor on 1 Jan 2027
  (announced 24 Dec; in the file he is still Tottenham #9, overall 78).
  Trabzonspor's squad is full (32) and its #9 is Franculino Djú, so this needs the
  task 28 full-squad rule and a number from the freeze squad list — a good first
  concrete test case for the January task.
- **Confirmed but no squad change:** Djylian N'Guessan → Liverpool in January, on loan
  at Brest for the rest of the season. In the file he is already at Brest; leave him.
- **Not confirmed — do not write:** Paulos Abraham → Frosinone ("medical imminently",
  22 Dec; he is not in the file at all), Napoli talks for André / Lucca → Genoa /
  Rao recall, Laborda → Pumas ("reportedly"). These are candidates only if a club
  confirms by the freeze.
- **Calendar leagues already finished:** MLS Cup was 19 Dec (Vancouver champions);
  Vancouver's 21 Dec roster update declines options for Adekugbe, Veselinović etc.
  (all still in the file at Vancouver) and Laborda is out of contract. Brazil/Argentina
  2026 seasons are likewise over — Wyscout's `2026` tables at the freeze are final.
- **Window dates are staggered** (sources in §7): Serie A opens early, **28 Dec 2026**,
  closes 1 Feb 20:00. Premier League / Bundesliga / Ligue 1: 1 Jan – 1 Feb (19:59–23:00).
  La Liga: 2 Jan – 2 Feb (one source says 1 Feb). Eredivisie to 2 Feb, Süper Lig to
  5 Feb, Liga Portugal to ~6 Feb (sources disagree), Saudi Arabia 3–31 Jan,
  Mexico to 9 Feb, MLS expected late Jan–April. A single global freeze before
  10 Feb will miss the late windows; §4 deals with that explicitly.

### 3.4 Sources: what refreshed, what did not (checked on GitHub, 2026-12-26)

| source (used by) | state | action |
|---|---|---|
| `Savowai/xr-football` (tasks 25–29, `fotmob.py`) | auto-refreshes daily; same five `squads_<league>_2026-27.json` files still present | pin the freeze commit (was `13dbadf`, 12 Nov); re-check the assert of 93 clubs |
| `btgriff/Wyscout_Data` (tasks 30–33, 35) | pushed 22 Dec (minutes to ~21 Dec); `Main App/*.csv` layout unchanged | re-clone at freeze; no loader change expected (`wyscout.py` docstring date only) |
| `choepd/FL27-player-names-ko` (all tasks, `fldb.py`) | **v1.2.0, 1 Dec, for FL27 1.2 (`data_s26272`, 27,003 players)** — the file was built on `data_s26271` | bump `fldb.py` (CPK name, `…_v14_1.2패치용.csv`, `FL2712_players.txt`) and test that `pesdb` still parses the new CPK before anything else reads it |
| `turkensar/optiscout-football-dss` (task 23) | data update 24 Dec, pushed 26 Dec | clone at freeze |
| `lucianomurr/asta-fantacalcio` (task 23) | **repository returns 404** | investigate (renamed?) or replace its FBref/Understat role with optiscout/Wyscout, as task 33 already does outside the five leagues |
| `mouhbnms/football-player-scouting` + `narendradarel/Praktikum-Dataset-EAFC27` (task 12 ratings) | last push Oct / 2 Nov — **no winter EA base-rating snapshot exists** | keep the September cards; December "Winter Wildcards"/TOTY items are promo cards, *not* base ratings, and must not be used as overall targets (TOTY had no confirmed date at 17–22 Dec) |
| `Binz120/pesforge` (`fldb.py` reader) | pushed 16 Dec (UI changes) | pin it; verify `PlayerTable` on `data_s26272` |
| `olbauday/FPL-Core-Insights` (tasks 14–15) | per-gameweek data, refresh at freeze | as before |
| `gvoze32/fldailyedit` (new) | v1.2.2, 22 Dec; MIT; daily FotMob transfers checked against Transfermarkt/Wikipedia — but only for FL27/FL26/PES 2021 saves, needs a game folder, never creates players, line-ups are best-rated (ignores injuries/minutes) | **do not run it on this file.** Borrow only its transfer *list* as a candidate/second source during the January task; keep this repo's minutes-based rules |
| other PES 2017 option files (T99Patch v20, RZ Patch 2027) | Aug–Sep 2026 snapshots, headline-only or patch-DB structures | older than the current file; at most a candidate diff under the task 25–29 protocol (accept only what a 2026/27 source confirms), expected yield near zero |

Deliberate leftovers from the Nov round that a rerun naturally revisits: Al Zawraa's
single goalkeeper, 27 January joins that found no room (task 30), clubs without a
Wyscout team (683 rated-gap players, task 35), captains left alone where Aug/Sep press
lists disagreed (task 32), and the style leftovers of tasks 23/33 — closed by tasks
44/45 (no club/free-agent player is left with None or a dead style; 867 centre-backs
without passing evidence carry a default Build Up, which a future evidence round can
refine).

## 4. Decision needed: freeze date and scope

| option | what it means | verdict |
|---|---|---|
| **A. Immediate patch (26 Dec)** | managers (§3.1/3.2) + Richarlison only | useful as task 37 if users play daily, but the January work then duplicates its setup; the chain makes it cheap to include anyway |
| **B. Freeze 3 Feb 2027 (recommended)** | full round below; optional one-task patch after 10 Feb for Turkey/Portugal/Mexico | one coherent snapshot, five-league windows complete, Wyscout/FotMob January tables settled |
| **C. Wait for summer 2027** | 2027/28 season: ages +1, promotions/relegations, World Cup squads replaced | a rebuild on the task 11 scale, not an update; only if a new season is wanted |

Scope questions bundled with B: (1) national *squads* refreshed, or only national
*managers*? (previous round = managers + FL27 additions only; full refresh needs a
Nations League squad source the toolchain does not have) (2) MLS after the late-January
window opens — in B, or in the 10 Feb patch, or left at season-end rosters?

## 5. Proposed task chain (37+, on the current file as base)

Each step: `python3 taskN.py <in data.dat> <out data.dat>`, self-check confined to the
intended bytes, report printed, one block added to `tools/README.md`. Setup parts are
reused the way tasks 30–33/exec from `task15.py` — keep `task15.py` in the folder,
do not refactor it.

| task | change | rules reused | self-check emphasis |
|---|---|---|---|
| **37. Club managers** | table `NAMED` for §3.1 + full Transfermarkt/Wikipedia sweep of the five leagues + second divisions (as task 24); write name/nationality into the club's manager record; set the manager edited flag (bit 0, byte 8) in the same task | task 24 (+36 flag lesson) | only manager name/nat/flag bytes move; no two clubs share a record; vacant post → keep last coach |
| **38. National managers** (+ optional FL27 squad additions) | §3.2 list; if scope allows, add FL27 1.2 national-squad members missing from the 23, no removals | task 14 steps 2–3 | edited flags; squad ≤32; one national squad per player (already true) |
| **39. January transfers, five leagues** | confirmed deals only (club announcement or FotMob freeze list); loans/returns included; full squad → release weakest reserve outside the FotMob list; shirt numbers from FotMob freeze | task 15 place/join, task 28, task 25 | nobody gains a new rating; nobody in two club squads; Richarlison test case explicit in the report |
| **40. January transfers, rest of world** | Wyscout `now` at freeze + FL27 1.2 squads; MLS/Brazil/Argentina season-end exits (options declined, free agents); late-window leagues per §4 | task 30 leave/join rules, `wyscout.second()` | ≥16 players and ≥1 GK kept per squad during leaves; age-38+ rule unchanged |
| **41. Missing players / short squads** | fill every club to 2 GK + 20 players: Wyscout (most minutes) → EA card at club → FL27 1.2 squad; build into spare records only (free agent, no source knows the name, rating caps as tasks 15/16); appearance + edited flags from FL27 in the same task | task 31 + task 17 | spare-record criteria asserted per player; abilities via `become()`/`retarget()`; Al Zawraa-type exceptions logged, not hidden |
| **42. Line-ups, takers, captains, numbers** | minutes-based elevens at freeze (PL from latest FPL gameweeks), set-piece takers and captains rechecked (press lists refreshed), numbers everywhere from FotMob/FL27 1.2 | task 32 + task 15 (PL), task 25 | >180-minutes and ≤3-rating rules; captain must start; plan indices valid after roster edits |
| **43. Styles/skills/positions delta** | rerun task 23/33 rules on freeze minutes only for players whose style still never switches on where they play; skills only where the rules support them | `task23_research.py` rules, `fldb.to17(q, fixed=True)` mandatory | nothing removed; CB/no-evidence left-alone counts reported as before |
| **44. Ratings + form check** | (a) moved players keep ratings; (b) no-card players outside the five leagues: task 35 fit on freeze Wyscout minutes, raise-only ≤5 and ≥7 below expectation, capped by FL27 1.2 estimate; (c) form values from FL27 1.2 for linked players. **No lowering, no promo cards** | task 35, task 14 step 5 | EA-card players keep EA rating exactly (Sept snapshot); fit RMS reported |
| **45. Integrity + pack** | task 36 rerun (edited flags vs the original upload at `9968a9c`), duplicate-record check, roster/backstop audit, then `savefile.py pack` rewrites the binary with fresh hashes | task 36, `exe/tools/savefile.py` | `savefile.py check` all `ok`; byte-diff vs current file confined to the listed categories |
| 46. (optional) late windows | Turkey (5 Feb), Portugal (~6 Feb), Mexico (9 Feb) deals only, same rules as 39/40 | task 39/40 | only those leagues' rosters move |

Ages do **not** change mid-season (FL27/EA count age at end of 2026; the file already
carries those ages). Faces/kits/stadiums are CPK-side and out of scope — an edit file
cannot add scanned faces (task 17 note), and `Realistic Gameplay Update.cpk` is untouched.

## 6. Setup before task 37 (the only code changes besides the tasks)

1. Recreate `$PES_WORK/src` clones at pinned commits (§3.4 table): pesforge, flko,
   xr-football, wyscout (~470 MB repo — the big one), optiscout, mouhbnms, fc27repo,
   fc26.csv, fpl. Total ≈ 600 MB, GitHub-only traffic. Resolve the `asta-fantacalcio` 404.
2. `fldb.py`: switch CPK `data_s26271.cpk` → `data_s26272.cpk`, names CSV v11 → v14,
   `FL2710_players.txt` → `FL2712_players.txt`. Test: `fldb.load()` parses, player count
   ≈ 27,003, spot-check 10 known ids against the current file before any task uses it.
3. `fotmob.py`: confirm the freeze files still give exactly 93 clubs (assert already
   there); update the docstring commit pin. `wyscout.py`: docstring date only.
   `rate.py`: unchanged unless a new EA base snapshot appears before the freeze.
4. Snapshot the base: unpack current binary (`savefile.py unpack`), keep `data.dat`
   + sha256 in the task 37 report; `git show d470f32:` remains the rollback.

## 7. Hard constraints (from `exe/NOTES.md`, do not relearn)

- Player/team/manager **ids are never invented**: the game only applies records whose
  id its database knows (or created-player ids / `uD=1` "new" flag, never proven in-game).
  New players are written into *existing spare records*, keeping the record's id.
  The 843 zero slots past the count stay unused — raising the count is unproven.
- A renamed player/manager without its edited flag shows the *old* name in game
  (task 36). Set flags in the task that renames.
- Abilities must be 40–99; out-of-range fields are silently ignored by the game.
  The 35 known out-of-range motion values from the original upload stay as they are.
- `savefile.py pack` requires the same `data.dat` size; hashes are recomputed there.
  The v5 (1.05) exe differs from 1.04 only in MLYear/tuning constants
  (`new pes 2017 v5 exe/COMPATIBILITY.md`), so one packed file serves both — but
  nothing has ever been loaded in the real game (NOTES.md), so §8 matters.

## 8. Acceptance test (on a PC with the game, both exes if available)

1. `savefile.py check` passes; replace `EDIT00000000` in the save folder (back up first).
2. Edit mode: spot-check Man Utd / Palace / Rennes managers, Richarlison at Trabzonspor,
   one January signing at a five-league club, one built player from task 41.
3. New Master League: squads/line-ups sane, no missing-name regressions (the task 36 trap).
4. National teams: §3.2 managers show the new names.
5. Rollback = restore the `d470f32` binary (git).

## 9. Risks and open questions

- **Manager-source conflicts** (Union Berlin, Málaga dates, Ipswich successor, Croatia):
  club announcement wins; if none, keep the file's manager (task 24 precedent).
- **La Liga / Liga Portugal closing dates disagree between sources** (1/2 Feb, 1/6 Feb):
  the 3 Feb freeze + optional task 46 covers both readings.
- **MLS window** runs to April: in option B, MLS is a season-end snapshot, not a
  January-window snapshot. Say so in the release note.
- **EA ratings stay September-frozen** for another round. Acceptable (same limitation
  as tasks 11–36) but worth stating wherever the update is published.
- **`asta-fantacalcio` 404**: if unrecoverable, task 43 for the five leagues runs on
  optiscout + Wyscout-scaled rules (task 33 method) instead of FBref/Understat.

## Sources (accessed 2026-12-26)

- Premier League January 2027 window dates and confirmed deals (Richarlison out;
  N'Guessan in, loan at Brest): https://www.premierleague.com/en/news/4508636/january-2026-transfer-window-opens-all-you-need-to-know and EPLNews deal table updated 24 Dec 2026, https://eplnews.com/january-transfer-window-2027/
- Richarlison → Trabzonspor, 1 Jan, €8m: Reuters, 24 Dec 2026, https://www.reuters.com/sports/soccer/spurs-richarlison-joins-trabzonspor-links-up-with-salah-fabinho-2026-12-24/
- Window dates per league (Serie A opens 28 Dec; PL/BL/Ligue 1 close 1 Feb; La Liga 2 Feb; Eredivisie 2 Feb; Süper Lig 5 Feb): ESPN, 1 Dec 2026, https://global.espn.com/football/story/_/id/50683044/january-transfer-window-close-premier-league-serie-laliga-bundesliga-ligue-1 ; FIGC early Serie A opening, 22–23 Dec 2026 reports
- Managerial changes to December (Man Utd → Pochettino, Palace → Frank, Rennes → Regragui, Strasbourg → Matos, Elche, Málaga, Ipswich → O'Neil out 20 Dec, Union Berlin conflict): footballtransfers.com sacked-managers list, 15 Dec 2026; All Football/TuttoMercatoWeb summaries, 11–14 Dec 2026; NUFC The Mag, 21 Dec 2026
- Post-World-Cup national coaches (Xavi/NED, Van Bommel/BEL, Martínez/USA, Zidane, Klopp, Jesus…): FIFA, 24 Dec 2026, https://www.fifa.com/en/tournaments/mens/worldcup/2030/articles/new-coaches-performances
- MLS season end and Vancouver roster decisions, 19–21 Dec 2026: https://www.mlssoccer.com/news/vancouver-whitecaps-roster-update-mathias-laborda-out-of-contract
- EA FC 27 in December = promo campaigns (Winter Wildcards 18 Dec–1 Jan), no base-rating refresh, TOTY undated: Swisher Post patch tracker, 17 Dec 2026; league/press reports 19–22 Dec 2026
- FL27 1.2 database update (27.1.2, 24 Nov 2026) and `data_s26272`: https://pessmokepatch.com/2026/11/up11.html and https://github.com/choepd/FL27-player-names-ko (v1.2.0, 1 Dec 2026)
- FL Daily Edit v1.2.2 (22 Dec 2026), scope and limits: https://github.com/gvoze32/fldailyedit
- Source freshness (commit dates, Wyscout/xr-football structures): GitHub API for the repos in §3.4, 2026-12-26
