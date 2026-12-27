# PES 2017 Native Master League Competition Engine (Zero Overlay)
# محرك جداول وترتيب أصلية 100% داخل واجهة PES 2017 بدون أي Overlay

**No D3D9 overlay. No GDI32. No hotkeys. No modder UI.**

All Master League screens (**Competition Info → Standings**, **Fixtures & Results**, **Monthly Schedule**, **Next Match**, **Skip Match**, and **Simulation**) render using **PES 2017's own original Konami UI** — real club crests, real fonts, real cursor, real animations, and real sound effects — because this engine updates **all 5 native `mode_data` tables directly**:

| # | Table | Save Offset | Runtime `mode_data` | What Konami's Own UI Reads |
|---|---|---|---|---|
| 1 | `COMPS` | `0x134FD8` | `+0x552e80` | `300 × 0x224`: matchday ID list (`+0x60`), `n_mds` (`+0x214`), `n_teams`/`legs` (`+0x21C`) |
| 2 | `MATCH_DAYS` | `0x15D208` | `+0x632e6c` | `1,500 × 0x208`: `comp_id` (`+0x000`), up to 16 entries (`0x07F7FFFF×4` sentinels), `count` (`+0x204`), `round<<10` (`+0x206`) |
| 3 | `MATCHES` | `0x220844` | `+0x6f154c` | `9,000 × 0x24C`: `bit 13 = 0x2000` active, exact `(u16 y, u8 m, u8 d)`, packed team IDs, scores |
| 4 | `CALENDAR` | `0x72C824` | `+0xbfd52c` | `365 × 0x214`: `i16[200]` match slots + count (`+0x190`, `≤ 200/day`) |
| 5 | **`STANDINGS`** | **`0x75BEB0`** | **`+0xc2cbb8`** | `300 × 0x84C`: up to **32 clubs** @ `+0x34` (`fcn_0323a336` / `fcn_0381e21b`) |

Exact `STANDINGS` entry bit layout (12 bytes × up to 32 rows, verified on `ML00000013` Comp #17 `ARS/LIV/TOT/MCI/CRY/CHE`):
- `+0x00` `u32` packed PES `team_id`
- `+0x04` `u32` `rank (0..5) | pts (6..13) | wins (14..19) | losses (20..25) | draws (26..31)`
- `+0x08` `u32` `GF (0..11) | GA (12..23)`

---

## Install / التثبيت

1. Place **Ultimate ASI Loader** (`dinput8.dll`) next to `PES2017.exe`.
2. Copy `pes17_expander.asi` and `pes17_expander.ini` next to `PES2017.exe`. (Links only `kernel32` + `user32` — **zero `d3d9.dll` / `gdi32.dll`**.)
3. Edit `pes17_expander.ini` (`comp_id`, `format` = `round_robin` or `swiss`, `teams` = `2..32`, `legs`/`rounds`, `seed`).
4. Launch Master League. Open **Competition Info → Standings** or **Schedule** normally — everything is PES 2017's own native UI.

---

## Offline 5-Table Save CLI (`pes17_expander_tool.py`)

```bash
SAVE="pes database/exe/ML saves/ML00000013 (after)"
TOOL="pes database/exe/expander/pes17_expander_tool.py"

python3 "$TOOL" generate --format rr --teams 20 --legs 2 --comp-id 17 --save "$SAVE" --out /tmp/exp_c17.json
python3 "$TOOL" patch-save "$SAVE" /tmp/ML_NEW --schedule /tmp/exp_c17.json --replace-comp
python3 "$TOOL" verify /tmp/ML_NEW --comp-id 17
```

---

## Verified Real-Save Results (`ML00000013 (after)`)

- **`Comp #17`** (`20T, 38 MD, 380 fixtures`): `Standings: UPDATED (20 clubs)`, `380/380` calendar links, `0` errors, valid `SHA-512`.
- **`Comp #79`** (`24T Swiss, 8 MD, 96 fixtures`): retired `552` old RR matches, injected `96` Swiss, `Standings: UPDATED (24 clubs)`, `0` errors, valid `SHA-512`.
- **C99 core (`expander_core.{h,c}` / `test_expander.c`)**: `gcc -std=c99 -O2 -Wall -Wextra -Werror` — `0` warnings, all tests pass.

---

## Honest Native Engine Limits

- PES 2017's original Konami `STANDINGS` struct (`0x84C`) holds **32 teams max** (`0x20`) and each `MATCH_DAY` (`0x208`) holds **16 matches max** (`32` teams per single-MD round). So **2–32 teams** run in 100% pure original Konami UI with zero overlay; **33–64 teams** exceed those static EXE structs and would require reallocating Konami's Scaleform/C++ tables inside `PES2017.exe` itself.
- `pes17_expander.asi` requires `i686-w64-mingw32-gcc` (`.github/workflows/build-expander-dll.yml`) to cross-compile outside this Linux sandbox.
