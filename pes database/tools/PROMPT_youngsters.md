# Prompt: update the under-19 players from real-world research (no FIFA/PES data)

Paste everything below the line into an agent that has this repository. It is written to be executed
as one task (`task54.py`) against `pes database/EDIT00000000 (pes 2017 updated)`.

---

## Task

Re-rate every player aged 18 and under in the PES 2017 edit file from **real-world 2026-27 evidence**,
and correct any ability that is physically implausible for the player's age. Do not use FIFA/EA FC,
Football Life, PES databases, SoFIFA or any other game's cards, at any step, not even for calibration
or cross-checking. Work from what real clubs, leagues, stat providers and journalists publish.

## Inputs

- `pes database/EDIT00000000 (pes 2017 updated)` — unpack with
  `python3 "pes database/exe/tools/savefile.py" unpack <file> <dir>`; edit `data.dat`, then
  `pack <file> <data.dat> <out>` (same size, hashes recomputed, `check` must print all `ok`).
- `pes database/tools/lib.py` (`P17`, `F17`, `pack17`, `POS`, `norm`), `rate.py`
  (`overall`, `retarget`), `pes database/exe/tools/overall.py` (the game's own formula, for arbitration).
- Read `pes database/tools/README.md` (tasks 43-53 did abilities, skills, positions, the physical layer
  and the rating scale) and `pes database/UPDATE_PLAN.md` §7 (hard constraints) before writing code.

## Sources — allowed

Transfermarkt (profile: age, position, market value, club, minutes), FBref (per-90 output), Wyscout or
Opta aggregates if present, club and league official announcements, and reputable press for role/standing.
Record for every player: the source, the URL, and the date it was read. Data cut-off: 1 January 2027.

## Sources — forbidden

Any game database (EA FC 24/25/26/27, Football Life 24-27, PES 2017-2021, SoFIFA, FIFA Index, PESDB,
eFootball). If a file in the repo was built from one of those (tasks 43-49 did exactly that), it is not
evidence for this task — real-world data replaces it where they disagree.

## Who counts as "young"

Every record with `age <= 18` in the file (881 players as of 2 January 2027). Age in the file counts at
the end of 2026, the same way Football Life does. A record whose age is more than one year away from the
player's real age is **not** that player — the name belongs to somebody else (the file's "Endrick" record
is a 31-year-old). Report those, never patch them.

## What may change

1. **Abilities** (the 23 fields inside the 35-byte block at record `+16`), moved with `rate.retarget`
   so the game's own formula lands on the target overall. Allowed range 40-99.
2. **Skills** only where a real per-90 figure supports the skill under the rules of `task48.py`
   (successful dribbles, accurate crosses, interceptions, duels, headed goals, free kicks). Never from a
   market value, a highlight clip or a reputation.
3. **Nothing else.** Age, height, weight, nation, positions, squad membership, shirt number, captain,
   appearance, identity and the edited flags stay byte-identical. Never invent a player id, never delete
   a record, never move a player between clubs in this task.

## Rating rules

- **A real-world standing, not a price tag.** Market value is a transfer price: it pays for what a player
  is today *and* for the resale ceiling of what he may become, and PES 2017 has no potential field. Use it
  as a **ceiling** on how far a raise may go, never as the rating. A first pass that read value as ability
  put 20-year-olds on 84-89 in a file whose median player is 68 — that was rejected.
- **Reference points in this file:** median overall 68; 85+ is 1.2% of the file (237 players); the senior
  scale reserves 90+ for a handful of world stars and 93-97 for the classic-team legends. An under-19
  above 80 needs exceptional evidence (a senior international with a full season of starts), and no
  under-19 goes above 85 whatever the price.
- **One pass, small steps:** at most +3 (raise) or -2 (correction) per player; nothing is lowered for
  form, only for a real scale or physical inconsistency.
- **Physique matures, endurance does not.** If an ability is implausible for the age, cap `phys`
  (Physical Contact: duels, shielding — muscle mass peaks mid-20s) by age: 62 at 15-16, 64 at 16,
  67 at 17, 70 at 18. Do **not** cap `stamina` — endurance is not body mass, teenagers cover adult
  distances; and do not cap `body_ctrl` (balance is exactly what a young winger has).
- **Evidence over symmetry.** If two players of the same age and price get different treatment, that is
  correct when the evidence differs. No formula may move a player the research did not cover.

## Process (this order, no shortcuts)

1. **Research** each player: club, position, 2026-27 minutes/starts, output, market value, national-team
   status, any injury. Keep the URL and the date per player.
2. **Propose** — write `pes database/tools/task54_young.tsv`, one row per player:
   `player_id, name, age, pos, club, ovr_before, ovr_after, abilities_moved, evidence, source, date`,
   print the affected count, the pyramid before/after and the 20 biggest moves. **Stop and show the list
   before touching `data.dat`.** No silent edits, ever.
3. **Apply** as `task54.py` after approval: only the 35-byte ability block of the listed records changes.
4. **Self-check** in the script: file size unchanged; header, team block and every untouched record
   byte-identical; age/positions/squad/appearance/identity unchanged for edited records; overall equal to
   the reported value; every ability in 40-99; rosters unchanged.
5. **Pack** with `savefile.py pack`, run `check` (all `ok`), unpack again and compare `data.dat` to the
   written file byte for byte.
6. **Document**: one block in `pes database/tools/README.md` (what changed, the sources and dates, the
   rejections and the reasons) and the status line in `pes database/UPDATE_PLAN.md`. Commit on the
   current branch with the task number in the message.

## Report at the end

- players researched / changed / left alone, with the reasons for the left-alone group;
- a table of every change (`name, age, club, overall before → after, which abilities moved, one line of
  evidence with its source and date`);
- what the research could not settle (no data, name collisions, disputed age) — listed, not guessed;
- the packed file's sha256 and confirmation that `check` passes.

## Anti-patterns (all of these were tried in this repository and rejected)

- Market value read as ability → teenagers on 84-89 in a 68-median file.
- Age caps on `stamina` → same "young = weaker" template, wrong for endurance.
- Skills inferred from price or reputation → task46/48's per-90 rules exist precisely to avoid this.
- Raising everyone in a cohort to keep a table tidy → changes without evidence are noise.
- Patching a name collision instead of reporting it.
