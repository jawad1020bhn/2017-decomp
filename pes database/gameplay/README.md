# RealGameplay.cpk v3.0 — Structural Behavior-Tree, Playbook & Physics Overhaul

**Zero `.exe` edits. Zero runtime FPS cost.** All assets are loaded once by `PES2017.exe` at match start.

## What Makes v3.0 More Than Parameter Tweaks
v3.0 modifies **52 assets** (+ 2 junk removed) across **all 4 real pure-CPK engine layers** — including **compiled behavior trees**, **live coordinate-expression team playbook scripts**, **3 dribble AI brains**, **6 skill-move AI engines**, and **11-man tactical zone graphs**:

1. **20 Real Team Playbooks (`common/match/team_action/team_id_*.bin`, 34 live expression scripts)**
   - Same-byte-length patches inside live Konami `SupportDist(...)`, `EnemyLastLine() +/- DefenceSide() * N`, and `EnemyOffsideLine() +/- DefenceSide() * N` expressions (e.g., `team_id_01080.bin` `SupportDist(12.0) -> SupportDist(10.0)` and deeper runs behind the back line). Zero decompressed size shift, zero pointer shift.
2. **3 Compiled Behavior-Tree Archives (`common/match/selector/*.bin`) + Synced XMLs**
   - **`selector_match.bin::CoachAttackLevelChange.o` + `CoachAttackLevelChange.xml`:** patches `Shape8` (`+0x0cc`) `DEFENSIVE (0x486) → BALANCE (0x49a)` in `fl27`/`balanced` (stops early 2nd-half park-the-bus; `sim_slow` keeps `DEFENSIVE`).
   - **`selector_player.bin::offenceGk.o` + `offenceGk.xml`:** patches `CheckKeepTime` (`+0x374`) `5s → 8s` (`fl27`), `7s` (`balanced`), `9s` (`sim_slow`) so goalkeepers pause to pick short build-up passes instead of blind long hoofs.
   - **`selector_sub.bin::IsCounter.o`, `IsChanceCounter.o` & `IsCheckedTight.o`:** patches `CheckAttackTimer` `5s → 9s` (`fl27`), `7s` (`balanced`), `8s` (`sim_slow`), and `CompareDistPlayer` tight-marking trigger `5m → 6m` (`fl27`/`sim_slow`).
3. **1v1 Skill-Move Engines, 3 Dribble Brains, Finishing & Avoidance**
   - **`ballplayerFeint.json` (16 keys across all 6 skill-move engines):** opens `ScissorsOut`, `Doubletouch`, `Eracico` (Elastico), `Roulette`, `StepKick`, and `Onetime` cones (`checkEnemyGoalAngle: 45→68`, `EnemyDistFar: 1.5–2.25→2.6–3.0`, `countBpSafetyCount: 2→3`).
   - **`ballplayerDribble.json` (10 keys across `Nomal`, `Offensive`, `Safety`):** earlier 1v1 engagement (`distThikStart: 40→48`), wider scan (`enemySearchAngle: 60→78`), sharper lane commitment & turn deceleration (`gearDownMoveAngleSub: 45→38`), calmer under distant pressure (`Safety`).
   - **`ballplayerShoot.json` (3 top + 6 nested `LoopInfo` / `CourseEvaluateInfo` keys):** unlocks realistic chip/loop shots (`distShooterToGoalMin/Max: 15/25 → 12/29`, `distGkCheckSector: 10→13`, `angleGkCheckSector: 30→40`) and better angle/distance weighting.
   - **`avoid.json` (5 keys):** tighter off-ball body dodging and walk/run/dash transition speeds (`distRun: 3→2.4`, `distDash: 5→4.2`, `majorAngle: 70→60`, `offenceSwitchTime: 5→3.5`).
4. **Tactical Shape, Combinations, Zone Defence, Physics & Repaired Ratings**
   - **`basePosition.json` (20 keys)** — compact 11-man block, active counter-press, faster recompute, modern GK goal-kick build-up.
   - **`combination.json` (11 zones × 2 sides)** — replaces invalid `kind=14`, byline shoot `13`, and midfield cross `9` with cutbacks, wedges, fullback overlaps, decoys, and side switches.
   - **`lineBreak.json` (7), `passSupport.json` (7), `spaceRun.json` (5), `defence.json` (9 incl. `matchUp*`), `defenceCover.json` (4), `defenceMark.json` (3), `ballplayerClear.json` (4), `ballplayerPass.json` (4), `throughpass.json` (2), `centering.json` (4), `cpuLevel.json` (`dfPassCourseCut`/`bpDribbleMatchUp`/`dfSlidingTackle` restored, `is_cheat=0`), `stamina.json` (7), `injury.json` (4), `cursor.json` (3), `ball.json` (15)**.
   - **Repaired `rating.json`**, **`press.json`**, **`offence/foul.json`**; **removed junk** `/?></@#b.txt` & `/Youtube..URL`.
   - **Binary `constant_*.bin` tables (94 float32 slots):** `constant_match.bin::ball.o` (34), `constant_player.bin` (48), `constant_team.bin` (12 exact JSON-verified offsets).

## Files
- `RealGameplay.cpk` — Ready-to-drop **`fl27`** preset (**883,200 bytes**, **425 files**, `Sorted=1`, `Align=512`, 35/35 valid JSON, 40/40 valid `WESYS`, 0 junk).
- `pes17_gameplay_tool.py` — Pure-Python stdlib-only builder/patcher/verifier (`fl27`, `balanced`, `sim_slow`, `--livecpk`).
- `test_gameplay.py` — 6-suite verification (`ALL TESTS PASSED!`).

## Install (Offline — Zero EXE Touch)
1. Copy `RealGameplay.cpk` into `PES2017/download/`.
2. Enable it at the **bottom** of **DpFileList Generator** (after `dt18_win.cpk`) and click **Generate**.
3. Set in-game **Game Speed to `-1`**.
4. *(Optional)* Pairs cleanly with `pes database/exe/sider/MatchAI.lua` for extra RAM cooldown patches on top — zero file conflict.

**Sider `livecpk` alternative:**
```bash
python3 "pes database/gameplay/pes17_gameplay_tool.py" extract \
  "pes database/gameplay/RealGameplay.cpk" "Sider/livecpk/RealGameplay"
```

## Build / Verify Commands
```bash
python3 "pes database/gameplay/pes17_gameplay_tool.py" build \
  --base "pes database/Realistic Gameplay Update.cpk" \
  --out "pes database/gameplay/RealGameplay.cpk" \
  --preset fl27   # fl27 | balanced | sim_slow

python3 "pes database/gameplay/test_gameplay.py"
```

## التثبيت السريع (عربي)
1. انسخ `RealGameplay.cpk` إلى `PES2017/download/` وفعّله في **آخر قائمة DpFileList Generator** واضغط **Generate**.
2. اضبط سرعة المباراة على **`-1`**.
3. لا يلمس ملف `PES2017.exe` نهائياً، وبصفر تأثير على الـ FPS.
4. **v3.0** يعدّل 52 ملفاً فعلياً بما فيها **20 خطة لعب حقيقية (`team_action/team_id_*.bin`)**، **3 ملفات Behavior Trees مترجمة (`selector_match.bin`, `selector_player.bin`, `selector_sub.bin`)**، **6 محركات مهارات (`ballplayerFeint.json`)**، **3 عقول مراوغة (`ballplayerDribble.json`)**، إضافة إلى الفيزياء والتكتيك وتصحيح التقييمات.

## Limitations & Verification Scope
- All CPK structure, TOC ordering, `WESYS`/zlib round-trip, `CRILAYLA` extraction, `ball.o` pointer integrity, compiled behavior-tree patches, exact-size `team_action` script patches, and 35/35 JSON validity checks pass offline in Linux (`test_gameplay.py`).
- No live `PES2017.exe` match test is possible in this sandbox; test 2–3 matches in-game (especially inferred float offsets in `constant_player.bin` and the aggression of `team_action` / `ballplayerFeint.json`) and switch to `--preset balanced` or `--preset sim_slow` if needed.
- Raw x86 opcodes from `MatchAI.lua` and hardcoded EXE referee foul thresholds still cannot be placed inside a `.cpk` without touching `PES2017.exe` or using Sider/ASI.
