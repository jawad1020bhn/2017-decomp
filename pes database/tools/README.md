# Edit-file tools

Scripts used to update `EDIT00000000 (pes 2017 updated)`. They work on the decrypted `data.dat`.
The next round (tasks 37+, freeze 3 February 2027 recommended) is planned in
[`../UPDATE_PLAN.md`](../UPDATE_PLAN.md).

Sources expected under `$PES_WORK` (default `/home/user/pes-work/`):

- `pesXdecrypter/` — `git clone https://github.com/the4chancup/pesXdecrypter`, then per tool
  `gcc -O2 -std=gnu99 -DUSE_PES17_MASTER_KEY -o dec17 src/decrypter.c src/crypt.c src/mt19937ar.c src/masterkey.c -Wl,--allow-multiple-definition`
  (`encrypter.c` for `enc17`, `-DUSE_PES21_MASTER_KEY` for `dec21`; the Football Life save also needs its key file).
- `src/pesforge` (Binz120/pesforge), `src/flko` (choepd/FL27-player-names-ko), `src/fc27repo`
  (narendradarel/Praktikum-Dataset-EAFC27), `src/fc26.csv` (`data/players.csv` of ismailoksuz/EAFC26-DataHub).
- `src/mouhbnms_football-player-scouting` (mouhbnms/football-player-scouting): `Data/players.csv`, EA's complete FC 27
  list (17,849 men, ratings 47–91, snapshot 2026-09-12). Used by task 12.
- `src/fpl` (olbauday/FPL-Core-Insights): Premier League 2026/27 player statistics per gameweek. Used by task 14 and task 15.
- `src/wyscout` (btgriff/Wyscout_Data, `git clone --depth 1`, 1.3 GB): Wyscout exports per league and season, state of
  12 November 2026. Used by tasks 30 to 33 through `wyscout.py`.
- `src/optiscout-football-dss`, `src/asta-fantacalcio` (FBref / Understat tables of task 23; task 33 reads the first).

Files:

- `lib.py` — readers for the PES 2017 edit file and the Football Life 27 save.
- `fldb.py` — Football Life 27 player database.
- `wyscout.py` — Wyscout league tables of 2026-27: loader, link to the file players, club map.
- `rate.py` — PES 2017 overall formula and FC 27 / FC 26 tables. Self-check: `python3 rate.py <data.dat>`.
- `task11.py` — missing players, youngsters, wing starters, managers and tactics.
  `python3 task11.py <in data.dat> <FL data.dat> <out data.dat>`; ends with a self-check of the written file.
- `task12.py` — players aged 23 or under: EA FC 27 rating and Football Life 27 info. Run it on the output of `task11.py`:
  `python3 task12.py <in data.dat> <out data.dat>`; ends with a self-check of the written file.
- `task13.py` — five classic teams (World Cup Heroes, Modern Champions, FC Icons, UCL Legends, Cult Heroes) from the
  Football Life 27 classic players the file lacks. Run it on the output of `task12.py`:
  `python3 task13.py <in data.dat> <out data.dat>`; ends with a self-check of the written file.
- `task12.py --older` — the same for players aged 24 or over (EA FC 27 rating where EA lists the player, no estimate;
  nationality only where the national squad or EA agrees with Football Life 27). Run it on the output of `task13.py`:
  `python3 task12.py <in data.dat> <out data.dat> --older`.
- `task14.py` — realism pass: duplicates, five national managers, national squads, estimates for older club players
  without an EA rating, form values, registered positions of starters, Premier League form rises and nine hand-built
  legends. Run it on the output of `task12.py --older`:
  `python3 task14.py <in data.dat> <out data.dat>`; ends with a self-check of the written file.
- `task15.py` — squads and line-ups, no rating of an existing player changes: transfers (Football Life 27 squads, the
  "has joined" notes of the fantasy data, EA FC 27 for clubs FL 27 lacks), missing players written into unused records,
  Premier League line-ups from minutes, starters out of position at top-five clubs, Premier League set-piece takers and
  shirt numbers as in FL 27. Run it on the output of `task14.py`:
  `python3 task15.py <in data.dat> <out data.dat>`; ends with a self-check of the written file.
- `task16.py` — more missing players. A record may be overwritten if it is a free agent, no source knows its name, it is
  rated 69 or lower, and the player written into it is rated 70 or higher. Football Life 27 squad members join their
  club (starting elevens stay), the others become free agents. It runs the set-up part of `task15.py` from its source,
  so both files must stay in this folder. Run it on the output of `task15.py`:
  `python3 task16.py <in data.dat> <out data.dat>`; ends with a self-check of the written file.
- `task17.py` — appearance of every player that was written into another player's record (skin colour, face shape,
  facial hair, hair, build) from `PlayerAppearance` of the Football Life 27 database (`pesdb.py` of pesforge reads it),
  and the "edited" flags of those records. It needs the original save decrypted too, to see who each record used to be:
  `dec17 "pes database/EDIT00000000 (pes 2017)" orig`. Run it on the output of `task16.py`:
  `python3 task17.py <in data.dat> <orig/data.dat> <out data.dat>`; ends with a self-check of the written file.
  Scanned faces are files of the game tied to the player id; an edit file cannot add them.
- `task18.py` — the 22 clubs whose main formation had three centre-backs with a full-back on one side and a winger on
  the other: both wide men become RMF / LMF at the same depth (RB / LB where Football Life 27 plays full-backs), and a
  starter not rated A for the new role is raised to A. Needs the decrypted Football Life 27 save
  (`dec21 EDIT00000000 fl FL_key.bin`). Run it on the output of `task17.py`:
  `python3 task18.py <in data.dat> <out data.dat> <fl/data.dat>`; ends with a self-check of the written file.
- `task19.py` — registered positions set by hand (table `NAMED`: Gnabry and Karl of Bayern to RMF); the overall stays.
  Run it on the output of `task18.py`: `python3 task19.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task20.py` — 15 free agents go back to the club they last belonged to (table `NAMED`): Real Zaragoza, Bari, Spezia,
  Amiens and AVS, clubs that Football Life 27 and EA FC 27 no longer carry. Evidence: FC 26 and the Transfermarkt
  profiles of `salimt/football-datasets` (both September 2025), no other club in either 2026/27 source.
  Run it on the output of `task19.py`: `python3 task20.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task21.py` — 10 free agents join their real 2026/27 club (table `NAMED`, from a web check in November 2026 of the
  best-rated free agents). In a full squad the weakest reserve is released.
  Run it on the output of `task20.py`: `python3 task21.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task22.py` — check of player skills, playing styles and COM playing styles, with corrections: the two goalkeeper
  skills (bit 18 is Low Punt Trajectory, bit 20 is GK Long Throw; the source save had them crossed) are swapped on every
  record, and Orchestrator (stored as Anchor Man) or Creative Playmaker on a player who plays CMF or AMF becomes
  Classic No. 10, the style PES 2017 switches on there. Prints the comparison with Football Life 27 and the styles
  that still have no effect. Later tasks must call `fldb.to17(q, fixed=True)`.
  Run it on the output of `task21.py`: `python3 task22.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task23.py` — playing styles, skills and COM styles from real matches of 2025-26 and 2026-27, for the 264 club
  players of the five leagues whose style PES 2017 never switches on where they play. It applies `task23.tsv` (one row
  per player with the figures that decided): 136 new styles, 89 skills and 28 COM styles on 155 players; nothing is
  removed. `task23_research.py <task22 data.dat> <out tsv>` wrote the table and holds the rules; it needs, under
  `$PES_WORK/src`, `lucianomurr/asta-fantacalcio` (FBref and Understat 2025-26), `turkensar/optiscout-football-dss`
  (FBref 2026-27) and `mouhbnms/football-player-scouting` (EA FC 27 PlayStyles).
  Run it on the output of `task22.py`: `python3 task23.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task24.py` — club managers as of 12 November 2026 (table `NAMED`): all clubs of the Premier League, La Liga,
  Serie A, Bundesliga and Ligue 1 were compared with the Transfermarkt 2026/27 manager lists and the Wikipedia
  "managerial changes" tables, the second divisions of the same five countries in part. 32 clubs change (14 in the
  five leagues, 18 below); name and nationality are written into the club's manager record. A club without a head
  coach keeps the last one (Manchester United, Crystal Palace, Lens).
  Run it on the output of `task23.py`: `python3 task24.py <in data.dat> <out data.dat>`; ends with a self-check.
- Tasks 25 to 28 take what is worth taking from `EDIT00000000 (another save i found online)`, for the five leagues.
  That save was built on our first upload, so it was compared with that upload (commit `9968a9c`), not with the
  current file. Each item is kept only where a 2026/27 source confirms it; `fotmob.py` reads the FotMob first-team
  squads of 12 November 2026 (numbers, positions played) from `src/xr-football` (Savowai/xr-football, commit `13dbadf`)
  and matches them to the squads of the file. Not taken: ratings, ages, managers, line-ups, playing styles, stadium
  names, form (older than ours or not verifiable).
- `task25.py` — shirt numbers: every squad member found in his club's FotMob list gets the number of the list (115
  numbers at 43 clubs, Real Madrid's eleven checked against the club's official list); a team-mate outside the list who
  wore that number moves to the lowest free one from 30 up.
  Run it on the output of `task24.py`: `python3 task25.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task26.py` — positions (tables `REG`, `PLAY`): 19 reserves get the registered position they play in 2026/27
  (FotMob and the EA FC 27 card agree; overall kept as in task 19), 10 players get extra playable positions.
  Starters are not moved.
  Run it on the output of `task25.py`: `python3 task26.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task27.py` — skills (table `SKILLS`): of the 196 skills the other save adds, the 23 that pass the rules of
  `task23_research.py` (19 players); none is removed. Goal celebrations of Mbappé and Vinícius Júnior (`CELEB`).
  Run it on the output of `task26.py`: `python3 task27.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task28.py` — squads (table `NAMED`): 13 free agents that the other save and FotMob both have at a club of the five
  leagues join it as reserves; in a full squad the weakest reserve outside the FotMob list is released (9). Kendry
  Páez, left without a club by mistake, joins River Plate (on loan for 2026).
  Run it on the output of `task27.py`: `python3 task28.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task29.py` — the rest of the other save, all leagues, after a quality check of each kind of difference (figures in
  the docstring): 56 playable positions on 50 players that EA FC 27 or FotMob list (`PLAY`), 16 playing styles where
  ours had no effect at the player's position and the task 23 rule gives the other save's style (`STYLE`), 2 shirt
  numbers (`NUM`). Its shirt numbers outside the five leagues are last season's and are not taken.
  Run it on the output of `task28.py`: `python3 task29.py <in data.dat> <out data.dat>`; ends with a self-check.
- Tasks 30 to 33 bring the clubs outside the five leagues up to November 2026 with `wyscout.py`: the Wyscout tables of
  2026-27 (and 2026 for calendar-year leagues) list every player with league minutes this season, his team, minutes,
  positions and set-piece counts; 202 competitions, 83,330 players, no shirt numbers, no Colombia or Iran. file players
  are tied to a Wyscout player by name, age, height and nationality, and 471 of the 496 clubs to a Wyscout team.
  Checked on the web before use: Vavro (Plzeň), Tavernier, Ounahi, Vasilj, Cillessen, Jullien, Jenz, Ander Herrera,
  Gastón Suárez: Wyscout was right each time, the EA FC 27 card twice out of date.
- `task30.py` — squads: 736 players leave their club (67 with minutes there and now at another team, 643 with minutes
  for other teams only, 21 aged 38 or more whom no source has at the club, 5 Leicester players by web check); 283 join
  the club they play for (137 of the leavers, 146 free agents such as Cillessen, Ander Herrera, Cavani); 19 reserves
  are released for them, 27 joins find no room. Where a starter leaves, the best-fitting reserve steps in.
  Run it on the output of `task29.py`: `python3 task30.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task31.py` — missing goalkeepers and short squads: every club is filled to two goalkeepers and 20 players from the
  Wyscout list of the club (most minutes first), then EA FC 27, then Football Life 27. 45 players are built (15
  goalkeepers; Empoli, Kayserispor, Viborg, Huesca, Mirandés, Dender among the clubs) into unused records, most of
  them the game's made-up free agents. Abilities of a Wyscout-only player are those of the nearest file player of his
  position, rated at the median of his club: an estimate. Left: Al Zawraa with one goalkeeper (no source has a second).
  Run it on the output of `task30.py`: `python3 task31.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task32.py` — line-ups, takers and captains outside the Premier League: 862 starters change at 384 clubs (180
  minutes more than the starter, at most 3 rating points less), set-piece takers from the Wyscout counts at 415 clubs,
  captains of the four other big leagues from the table `CAPTAIN` (press lists of August and September 2026): 46 were
  right, 7 are set, 7 are reserves in the file and 7 are at another club in the file; no change for those 14.
  Run it on the output of `task31.py`: `python3 task32.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task33.py` — playing styles outside the five leagues: the rules of `task23_research.py` with Wyscout figures in
  place of FBref and Understat. Wyscout counts lower than those two (shot assists 0.67 per 90 where Understat has 0.94
  key passes for the same 756 players), so each figure is multiplied by a factor fitted on the five-league players
  both sources have: key passes 1.33, xA 1.30, xG without penalties 1.15, shots 1.13, crosses 1.19, goals 1.07. After
  that the two sources put 93 to 99 % of those players on the same side of the thresholds the rules use (crosses and
  tackles + interceptions 88 to 91 %, on 100 and 34 players). Of 1,467 squad members whose style is None or never
  switches on where they play, 596 get one (142 of them on the EA card alone, under 450 minutes); 376 have no
  evidence and 495 are centre-backs the rules leave alone, as in task 23. Only the style is set, no skills.
  Run it on the output of `task32.py`: `python3 task33.py <in data.dat> <out data.dat>`; ends with a self-check.
- `rate.match_cards` breaks equal scores by player id since task 30 (before, the order of a Python set decided, so
  two runs could differ by a player).
- `task34.py` — the classic players are removed again: the 130 of task 13 and the nine hand-built legends of task 14.
  The five slots hold what they held before task 13 ("The Old Boys" empty, "Pleasure Horn", the three Master League
  default teams with their own players); 32 records are unused free agents again. The seven classic teams the save
  came with stay. The old content is read from the file of commit `d5341d7` (the state before task 13), decrypted.
  Run it on the output of `task33.py`: `python3 task34.py <in data.dat> <before/data.dat> <out data.dat>`; ends with
  a self-check. `task13.py` and step 9 of `task14.py` stay in the folder: the chain needs them to rebuild the file.
- `task35.py` — ratings outside the five leagues, checked and corrected. Of 10,942 club players there, 6,292 have an
  EA FC 27 card and 6,275 already carried its rating; 15 more get it now: six built by task 31 at the median of their
  club although EA rates them (Seghetti 68 to 61, Hübel 64 to 52; his card was checked on fut.gg and ea.com), seven
  matched since, and two whose card is at the club they left this season (Sevikyan, Matías Pérez: Wyscout has their
  minutes for both clubs). Two cards belong to namesakes and are left alone.
  The 4,650 without a card are compared with what their share of the club's Wyscout minutes and their age suggest, a
  fit on the rated players that misses a held-out one by 3.4 points. No group stands out: the mean gap is +0.3. 21
  regulars (45 % of the minutes of the club's most-used player) are rated 7 or more below the expectation; 19 of them
  rise to its lower edge, capped by the Football Life 27 estimate and at +5 (Vavassori 60 to 64, Julloux 61 to 66,
  Sangalli 66 to 69), two stay because Football Life 27 rates them no higher. Nobody is lowered, and a player with a
  card keeps EA's rating whatever he plays. Limits: 2,942 of the players without a card are at clubs with fewer than
  6 rated players, where the level is that of their own squad (a club rated too high or too low as a whole does not
  show); 683 players are at clubs without a Wyscout team. Run it on the output of `task34.py`:
  `python3 task35.py <in data.dat> <out data.dat>`; ends with a self-check; the list of gaps is in `<out>.log.pkl`.
- `task36.py` — renamed players and managers are marked as edited. The game takes a name from the edit file only when
  the record's "edited" flag is 1 (read from `PES2017.exe` and run in an emulator: `../exe/NOTES.md`, "Names and the
  edited flags"). Task 17 set the flags of the players it renamed; the 46 players built since (task 31 and later:
  Seghetti, Hübel, Kauê) and all 439 renamed managers (tasks 11, 14, 24: Postecoglou, Iñigo Pérez) lacked them, so
  the game would have shown the old name with the new abilities. Only these flag bits change. Run it on the output of
  `task35.py`: `python3 task36.py <in data.dat> <upload data.dat> <out data.dat>`; ends with a self-check. The upload
  is the user's original file (`git show "9968a9c:pes database/EDIT00000000 (pes 2017 updated)"`). Since this task
  the save is unpacked and packed with `../exe/tools/savefile.py` (`unpack`, `pack`), which also writes fresh hashes;
  `pesXdecrypter` is no longer needed.
- `task37.py` — club managers as of 26 December 2026 (table `NAMED`, the mechanism of task 24 plus the edited
  flag task 36 had to add afterwards): Manchester United (Pochettino), Crystal Palace (Frank), Rennes
  (Regragui), Strasbourg (Matos), Le Havre (Ismaël), Elche (Contreras, interim), Málaga (Francis Bravo,
  interim), Union Berlin (Thorup) and Ipswich (Aluko, interim; no permanent successor announced).
  `python3 task37.py <in data.dat> <out data.dat>` on the output of `task36.py`; ends with a self-check.
- `task38.py` — national-team managers as of 26 December 2026 (table `NAMED`): the post-World-Cup appointments
  of FIFA's review of 24 December 2026 that the file still lacked (Netherlands, Belgium, Scotland, Czechia,
  Croatia, Türkiye, Algeria, Cabo Verde, Côte d'Ivoire, Senegal, South Africa, Tunisia, Egypt, Ghana, Jordan,
  Korea Republic, Uruguay, Mexico, Haiti), plus Roberto Martínez for the USA (U.S. Soccer, 21 Dec 2026).
  Squads are not touched. `python3 task38.py <in data.dat> <out data.dat>`; ends with a self-check.
- `task39.py` — the confirmed moves known on 26 December 2026, no rating changes: Richarlison from Tottenham
  to Trabzonspor (announced 24 Dec, joins 1 Jan 2027; the weakest Trabzonspor reserve is released and he gets
  the lowest free number from 12, no number being announced), and the Vancouver Whitecaps exits of their
  21 Dec 2026 roster update (Laborda out of contract, Veselinović/Adekugbe/Djordjevic options declined;
  Bovalina and Pierre were already free agents in the file). N'Guessan to Liverpool on loan at Brest is no
  change. `python3 task39.py <in data.dat> <out data.dat>`; ends with a self-check. The file was then packed
  with `../exe/tools/savefile.py pack` (same size, fresh hashes, `check` passes). The January-window round
  of `../UPDATE_PLAN.md` (freeze 3 February 2027) is still to do.
- `task40.py` — preset-1 formations of four clubs that changed manager after task37, from their confirmed
  December 2026 line-ups (task18 style: all three forms of preset 1, presets 2–3, line-ups and settings
  untouched, a starter raised to A for his new role when needed): Manchester United 4-2-3-1 under Pochettino
  (Tielemans CMF→DMF), Union Berlin 3-5-2 under Thorup (coordinates of OGC Nice's identical preset in the
  file; Trimmel CB and Jeong CMF raised), Rennes 4-3-3 under Regragui (Szymański AMF→CMF), Strasbourg 4-2-3-1
  under Matos (El Mourabet CMF→AMF, raised). Crystal Palace already have Frank's 3-4-2-1; Le Havre already
  have a back three and the reports conflict; Elche/Málaga/Ipswich are interim or unpublished.
  `python3 task40.py <in data.dat> <out data.dat>` on the output of `task39.py`; ends with a self-check.
  Packed afterwards as task39 (sha256 `ca8cec4e…59ebf`, `check` passes, roundtrip identical).
- `task41.py` — formations and advanced tactics for the 135 clubs whose three presets shared one formation
  (never set up), from their Wyscout 2026-27 team data (needs `$PES_WORK/src/wyscout` as task32; 12 clubs
  without an adequate Wyscout team are skipped and listed). Formation (preset 1): minutes-weighted position
  mix snapped to the nearest formation already in the file, same eleven starters re-slotted by position
  rating, raised to A where needed (109 clubs changed; the shape is unchanged for 14). Advanced tactics
  (all presets): the seven instruction flags (attacking style, build-up, attacking zone, positioning,
  defensive style, containment area, pressure — byte order and meanings as in the4chancup/4ccEditor's
  `pes17.cpp`/`editor.h`) and the five sliders (`support_range`, `numbers_in_attack`, `defensive_line`,
  `compactness`, `numbers_in_defense`), each calibrated on the 344 already-set-up clubs: possession ~
  passes per match, short-pass build-up ~ low long-pass share, all-out defence ~ defensive duels minus box
  touches, etc., thresholded at the set-up clubs' prevalence; sliders by matching percentile (support has
  no measurable correlate there, |r| ≤ 0.15, and takes short-pass volume). Presets 2–3 keep their
  formations; squads, takers, captain and join untouched. `python3 task41.py <in data.dat> <out data.dat>`
  on the output of `task40.py`; ends with a self-check. Packed afterwards as task39
  (sha256 `fd6828b8…7339e44`, `check` passes, roundtrip identical).
- `task43.py` — re-rates every matched player from FC 27 / Football Life 27 (task42 stays reserved for the
  January window). Needs `$PES_WORK/src/` with `mouhbnms_football-player-scouting` (EA FC 27 ratings),
  `flko` (choepd's FL27 cpk + name lists; the v1.2 name lists are used over the s26271 cpk, the full
  s26272 cpk being a release asset) and `pesforge` providing `pesdb` for `fldb.py`. FL-matched players get
  the FL stat line (`fldb.to17(fixed=True)`) retargeted to the EA overall (SoFIFA's 3 Dec 2026 overall
  overrides for 45 players); FL-only players take the calibrated estimate, moved at most 5 (task14);
  EA matches >7 from current are distrusted unless FL or the club corroborates (namesake guard).
  Potentials: PES 2017 has no potential field, so verified SoFIFA potentials (Dec 2026 tables, ~50
  players) become a bounded bonus on the target overall (+1 per 3 gap, max +4, age ≤23; 46 players).
  Position ratings, play styles, skills and everything non-ability are preserved.
  `PES_WORK=… python3 task43.py <in data.dat> <out data.dat>` on the output of `task41.py`; self-checked.
  Packed afterwards as task39 (sha256 `dced89fd…bc16`, `check` passes, roundtrip identical).
- `task44.py` — playing styles for everyone whose style is None or has no effect where he plays
  (1,755 club/free-agent players; the tasks 23/33 leftovers, regrown by the roster work), using task23's
  `style()`/`extras()` rules unchanged on December 2026 Wyscout figures (task33's scaling: its printed
  factors, kp 1.33 / xA 1.30 / xG 1.15 / shots 1.13 / crosses 1.19 / goals 1.07, reused because the
  Understat source repo is gone, plus the refitted defensive-actions mapping), EA FC 27 cards, and FL27's
  own uploaded style where it converts to one that switches on (76 players; 410 on match figures, 1 goalkeeper from FL27).
  487 styles given (182 of them centre-backs to Build Up on passing evidence), 97 skills and 20 COM styles
  added, nothing removed; 1,181 still carry a dead style (937 centre-backs the rules leave alone — PES
  2017 has no stopper style at CB) and 87 remain None (25 of them goalkeepers with no FL27 match).
  Only `play_style`, skill and COM bits change. `PES_WORK=… python3 task44.py <in data.dat> <out data.dat>`
  on the output of `task43.py`; self-checked. Packed afterwards as task39
  (sha256 `6aec81aa…86ef`, `check` passes, roundtrip identical).
- `task45.py` — styles, skills and COM styles for everybody (tasks 23/33/44 only ever touched players
  with no working style): all 18,330 club/free-agent players are evaluated with task23's rules on
  December Wyscout figures / EA FC 27 cards, top-5 league clubs (93, by Wyscout competition) first in
  the report. The evidence style replaces the current one even when it already switches on (4,443 style
  changes: 3,175 on match figures, 376 on the file's own abilities for players with neither figures nor
  a card, 867 centre-backs defaulted to Build Up and 25 goalkeepers to Defensive Goalkeeper so that
  nobody is left with a dead or empty style; Extra Frontman is still given to nobody). Skills and COM
  styles from `extras()` are added for every player with evidence, never removed, capped at 10/5:
  545 Pinpoint Crossing, 451 Track Back, 16 Heading, 550 Early Cross (COM); the other skills were
  already present from task22's FL27 conversion or the rules do not support them. Known quirk: deep
  creators whose Wyscout shot assists understate their key passes (Modrić, Pedri, Vitinha) fall below
  the Classic No. 10 threshold and become Box-to-Box. Only `play_style`, skill and COM bits change.
  `PES_WORK=… python3 task45.py <in data.dat> <out data.dat>` on the output of `task44.py`; self-checked
  (every evaluated player ends with a style that switches on where he plays). Packed afterwards as
  task39 (sha256 `b8961920…c086`, `check` passes, roundtrip identical).
- `task46.py` — skills and COM styles from the real games' databases: FL27 sync of every matched card's
  skills (718 added), EA FC 27 PlayStyles mapped to PES skills for the 10,255 EA-matched players
  (7,469 added; the mapping keeps a style only where FL27 gives the skill to its holders at ≥2.5x the
  base rate on the 9,800 players both games know — Intercept/Slide Tackle/Anticipate/Bruiser/Jockey ->
  Man Marking 985 in all, Dead Ball -> Knuckle Shot + Pinpoint Crossing, Inventive -> Marseille Turn,
  Gamechanger -> Super-sub, every goalkeeper PlayStyle -> both goalkeeper skills), EA skill moves
  (5-star -> Scissors Feint + Cut Behind & Turn; 311) and FotMob 2026-27 dribbles at elite volume/success
  calibrated on FL27 holders (94). 8,592 skills/COM styles added to 4,265 players, additive only, capped
  at 10/5; all 35 skill types received additions. The EA matching here is fixed: tasks 44/45 matched no EA
  card at all (they filtered on gender values the table does not use and read `birth_date` for
  `birthdate`), so their style decisions used the file's own abilities where an EA card was meant to be
  read — styles are not revisited here. `PES_WORK=… python3 task46.py <in data.dat> <out data.dat>` on
  the output of `task45.py`; self-checked. Packed afterwards as task39
  (sha256 `34fb8112…667de8`, `check` passes, roundtrip identical).
- `task47.py` — the last deterministic skill leftovers: Captaincy for every gameplan captain who lacks
  it (429 players changed together with the next rule) and Heading for players with 3+ Wyscout headed
  goals (78 given, 1 skipped at the cap). Audited and deliberately not done: blanket goalkeeper skills
  (FL27 gives Low Punt to 33% and GK Long Throw to 25% of its keepers, so there is no convention to
  copy), and a Wyscout dribble rule (everyone past the thresholds already holds Cut Behind & Turn).
  The remaining ~4,500 skill-less players are the ones both real games also leave without skills — FL27
  cards with no skills, no EA PlayStyles, no elite dribble/heading figures — and 106 players are at the
  10-skill cap. `PES_WORK=… python3 task47.py <in data.dat> <out data.dat>` on the output of
  `task46.py`; self-checked. Packed afterwards as task39
  (sha256 `9e3e6ccb…407439b`, `check` passes, roundtrip identical).
- `task48.py` — styles and skills from real-world open data only (Wyscout 2026-27 aggregates, FBref 2026-27;
  no EA/FL database is read). Styles: task23's rules with the substats replaced by percentile ranks of the
  player's real per-90 figures within his position group (accurate short/long passes, interceptions, duels,
  shot assists + xA, accurate crosses, sliding tackles), so tasks 44/45's file-ability stand-ins are gone;
  744 styles updated (largest: Creative Playmaker -> Prolific Winger 239 on real interception/crossing
  figures, Extra Frontman -> Build Up 50). Skills: 4,205 added from real thresholds/off position-group
  percentiles (successful dribbles -> Cut Behind & Turn/Scissors Feint/Marseille Turn/Scotch Move/Flip Flap,
  accurate long passes -> Low Lofted Pass 688, accurate through/smart passes -> Weighted Pass, fouls suffered
  -> Malicia, shots blocked -> Acrobatic Clear, duels -> Fighting Spirit, free kicks/shots -> Long Range
  Drive, headed/aerial -> Heading, long-pass share -> Low Punt Trajectory for goalkeepers); the FBref
  Super-sub rule found no new takers. Knuckle Shot, Acrobatic Finishing, First-time Shot, Outside Curler,
  Rabona, Sombrero, Heel Trick, Long Throw and GK Long Throw have no open-data stat and are not assigned
  here. Additive only (task46's game-derived additions are not removed). `PES_WORK=… python3 task48.py
  <in data.dat> <out data.dat>` on the output of `task47.py`; self-checked. Packed afterwards as task39
  (sha256 `b20e042f…183fc`, `check` passes, roundtrip identical).
- `task49.py` — potentials from real open data (PES 2017 has no potential/growth field to write, rechecked
  in lib.py, the exe notes and 4ccEditor, so potential stays a bounded overall bonus via `rate.retarget`,
  capped at +4 as task43). Task43's SoFIFA bonus is stripped first (recomputed from its POT/POT_ID tables,
  gated on its matching; 45 players, one net-zero). The real bonus needs 450+ Wyscout minutes in 2026-27 and
  age at most peak-2 (peak ages by position from the published curves: Macro-Football top-5 GAM - wingers
  26.1, CBs 27.5, strikers 28.5, overall 27.4; Swedish hierarchical study - forwards 25.1 to GKs 26.6;
  rounded to GK 28, CB 27, FB 26, DMF/CMF 27, wide/AMF/SS 26, CF 28): trajectory (2026-27 minus 2025-26
  per-90 output index, ranked in his group: top 5% +2, top 15% +1) and age-peer percentile (97th +2, 90th
  +1). 623 players bonused (+1 x352, +2 x157, +3 x64, +4 x50; Yamal 91->94, Doué 89->91, Güler, Vandevoordt,
  Rutter +4). The trade-off is visible: prospects without 450 minutes this season lose their task43 bonus
  and get nothing (Estêvão 83->80, Camarda 70->66, Endrick, Quenda, Pietuszewski, Jeltsch, Seys) - no
  minutes, no evidence, no bonus. Only ability fields change. `PES_WORK=… python3 task49.py
  <in data.dat> <out data.dat>` on the output of `task48.py`; self-checked. Packed afterwards as task39
  (sha256 `91e323ea…c591`, `check` passes, roundtrip identical).
- `task50.py` — advanced tactics for every club from Wyscout 2026-27 team data (task41's derivation,
  extended from its 135 target clubs to all 496): flags thresholded at the prevalence of the same 344
  calibration clubs task41 used (set-up clubs with 10+ matches; identified again by presets not all
  identical, which excludes task41's own clubs), sliders percentile-matched into those clubs' own
  distributions, applied to all three presets. The two weak flags there (positioning ~ progressive runs,
  pressure ~ interceptions + defensive actions; 55-56% agreement against 65-84% for the other five) are
  applied only at the trait extremes. Coverage is the club's Wyscout team rows (4+ matches) or its linked
  players' rows aggregated (2+ matches-equivalent): 491 of 496 clubs; Esteghlal, Atlético Nacional,
  Junior, Tractor and Nakhon Ratchasima have neither and keep their tactics. Only the flag (7) and slider
  (5) bytes of each club preset change - formations, line-ups, takers, captain and national teams are
  byte-identical, verified by the self-check. `PES_WORK=… python3 task50.py <in data.dat> <out data.dat>`
  on the output of `task49.py`; self-checked. Packed afterwards as task39
  (sha256 `b3c91ea5…6c52e`, `check` passes, roundtrip identical).
- `task51.py` — the match-realism layer nothing had touched: injury resistance by age and the animation set from
  FL 27, plus a check of height / weight / foot / weak foot. Those four are already real: for the 14,470 records
  whose id *and* name are the same person in FL 27, height and weight agree 100%, foot / weak foot usage / weak
  foot accuracy 100% (task 14 wrote them via `fldb.to17` + `identity()`), so the "1,906 players at 180 cm" are not
  untouched defaults - 1,437 of them are FL 27's own value (180 cm is its modal height too, 9.3% there vs 9.5%)
  and 463 have no FL 27 record of the same name. The task therefore only fills a default when FL 27 disagrees:
  6 heights, 7 weights (50 heights / 83 weights kept because the file value is not the default, i.e. already set).
  Left-footed share by position stays FL 27's own: GK 11% CB 25% LB 93% **RB 1%** DMF 12% CMF 18% LMF 44% RMF 24%
  AMF 28% LWF 15% RWF 43% SS 21% CF 14% - real right-backs are more often left-footed than 1%, but no source in
  the sandbox has per-player feet, so feet are not invented here. Injury resistance was flat (14/77/9% at every
  age from 15 to 50, because FL 27 stores it flat too); it is durability (2 = most durable) and real football
  injures older players more, so durability now falls with age: the fragile share (0) rises from 8% at 21 and
  under to 46% at 36 and over, the durable share falls from 13% to 9%, mean 1.05 -> 0.63 across the file. A player
  FL 27 already calls fragile stays fragile; everything else is placed by age band, deterministically from the
  player id (4,470 written, a second run is byte-identical). Motion: FL 27 stores the same seven animations one
  higher and the file confirms it (65-91% of same-person records already hold FL 27's value minus one), but FL 27
  numbers them wider than the 2017 fields (free kick to 20 in a 4-bit field, penalty to 8 in a 2-bit one), so only
  values that fit a 2017 field are copied, and only where FL 27 has a specific animation - never to clear one: 331
  free kick, 366 corner, 98 penalty, 775 dribbling arm, 636 running arm, 843 dribbling hunching, 999 running
  hunching; 2,526 values are wider than the 2017 field and keep what the file has. The 48-93% still at 0 are
  players FL 27 gives no animation either. Only the `height`/`weight` bytes and the 35-byte ability block
  (`injury` and `mo_*` bits inside it) change, 8,355 bytes; self-checked against every untouched record.
  `PES_WORK=… python3 task51.py <in data.dat> <out data.dat>` on the shipped `data.dat`; packed afterwards
  (sha256 `854a6cb9…e887a`, `check` passes, roundtrip identical).
- `task52.py` — the under-21 players re-rated from real market data (January 2027), not from a game's cards. Two
  public real-world sources, both fetched 2 January 2027: Transfermarkt/Transfer Tracker's U21 table of 26 November
  2026 (market value, age, club; league minutes, goals and assists for the top three) and the Golden Boy 2026 final
  list (Tuttosport, 5 October) with the award to Pau Cubarsí (9 November). Market value is a transfer price, not
  ability — it pays for what a player is today *and* for the resale ceiling of what he may become, which PES 2017
  cannot store (no potential field). Read as ability it over-rates every teenager: a first attempt that used it
  directly pushed Diomande to 89, Estêvão and Bouaddi to 85 and Rayan to 84, which is top-250 territory in a file
  whose median player is 68 and where only 237 of 20,157 players (1.2%) sit at 85 or above — rejected as unrealistic.
  So the value ladder `76 + 18 ln(value/20) / ln(331/20)` (anchored on Yamal, EUR 331m, the file's best young player
  at 94, and Xavi Espart, EUR 20m, a fringe Barcelona debutant at 76) is used only as a **ceiling**, clamped twice:
  an under-21 is never put above **85**, and no pass raises anyone by more than **3**. Nothing is lowered, so
  Cubarsí (86, the Golden Boy), Diomande (84) and the players tasks 43-49 rated above the ladder (Doué 91, João
  Neves 88, Güler 87, Yamal 94) keep their rating. 51 players checked, **41 raised, mean +2.9**: Estêvão 80->83,
  Bouaddi 80->83, Zaïre-Emery 83->85, Rayan 79->82, Kroupi 80->83, Ngumoha 76->79, Mastantuono 78->81, Karl 77->80,
  Miley 77->80, Mbaye 76->79, Mainoo 81->84, Pio Esposito 79->82, Vušković 81->84, Espart 67->70, Gadou 68->71.
  Ten are left alone: eight already at or above their ceiling and _Endrick_, whose record is a 31-year-old with the
  same name — the real Endrick is 20 and has no record of his own in the file. Abilities move with `rate.retarget`
  (the ones that count at the registered position, until the game's own overall formula hits the target); skills
  are not touched, because neither source carries the per-90 figures task48's skill rules need and a price tag is
  not evidence of a skill. Only the 35-byte ability block changes (466 bytes); age, positions, squad, appearance and
  identity are asserted unchanged. `python3 task52.py <in data.dat> <out data.dat>` on the output of `task51.py`;
  self-checked. Packed afterwards (sha256 `b039c78d…0b75`, `check` passes, roundtrip identical).
- `task53.py` — the top of the rating scale, audited and compressed. Every task from 43 on was raise-only and task52
  put 41 under-21 players on the real market ladder, so the top drifted: Lamine Yamal (19) stood at 94, level with
  Pelé and above every legend but three, Désiré Doué (21) at 91, and 13 current players plus 78 classic-team legends
  shared 88-94. Classic teams keep the legends' 93-97 tier untouched (Zidane 95, Maradona 97, Platini 97, Pelé 94).
  Every other player is a current one (clubs, national teams, free agents) and gets a hard cap of 92 plus a
  compression of the 88+ tail, `new = 88 + round((old - 88) * 0.6)`: Yamal 94->92, Haaland 92->90, Mbappé 91->90,
  Doué 91->90, and the nine players on 90 (Courtois, Kane, Dembélé, Raphinha, Rodri, Olise, Bellingham, Pedri,
  Vitinha) to 89; nothing below 88 moves and the tail's order is kept. The current pyramid becomes 92 x1, 90 x3,
  89 x14, 88 x13 — "95+ only a handful of legends, current stars 88-92". This is the first pass that lowers
  ratings; it is a scale correction, not a form update, and the report prints every player it moves so the list can
  be checked. Abilities move with `rate.retarget`; age, positions, squad, appearance, skills and identity are
  asserted unchanged (117 bytes). `python3 task53.py <in data.dat> <out data.dat>` on the output of `task52.py`;
  self-checked. Packed afterwards (sha256 `d8c590eb…7c31`, `check` passes, roundtrip identical).
