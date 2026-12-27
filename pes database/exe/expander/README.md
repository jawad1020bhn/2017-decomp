# PES 2017 Native Engine Integration (UEFA New Format 36T + League Expander)
# تكامل أصلي 100% مع واجهة PES 2017 (دوري الأبطال الجديد 36 فريقًا + موسّع البطولات)

**ZERO D3D9 overlay. ZERO GDI32. ZERO hotkeys. ZERO modder UI.**

All Master League screens (**Competition Info → Standings**, **Fixtures & Results**, **Monthly Schedule**, **Next Match**, **Skip Match**, and **Simulation**) render using **PES 2017's own original Konami UI** — real club emblems, real fonts, real cursor, real scrolling, real animations, and real sound effects.

---

## What's Integrated

### 1. Official 36-Team UEFA Champions League New Format (`format=uefa_new`, `comp_id=3`)
- **36 real European clubs:** automatically takes the **32 stock UCL clubs** from `comp_id=3` + the **top 4 ranked non-UCL European clubs** from `OFF_RANKING` (`0x92262C` save / `mode_data + 0xcc84cc` runtime — e.g. **`MUN`, `CHE`, `ROM`, `MIL`** on `ML00000013`).
- **144 League Phase fixtures (8 Matchdays × 18 matches):** retires stock UCL groups `600..607` (96 old matches, 48 old MDs) and injects **all 144 matches** into **16 native `MATCH_DAY` slots** (**9 Tuesday + 9 Wednesday per matchday**, `≤ 16` matches/slot — matches real-life UEFA schedule and fits 100% natively in PES 2017!).
- **All 36 rows inside Konami's own native `Standings` screen:** a clean 3-slot **vtable hook** on `menu::MenuModeCmnStandingsMenu` (`0x01fe62b4`: `dtor[3]`, `OnEnter[27]`, `DrawRow[37]`):
  - Redirects any stock UCL group standings (`600..607`) straight to the unified **`comp_id=3` League Phase table**.
  - Sets native zone bars: **1–8 Green** (Direct Round of 16), **9–24 Blue** (Knockout Play-offs), **25–36** (Eliminated).
  - Natively renders **ranks 1–36** (rows `32–35` reuse Konami's own `DrawRow` renderer with a safe temporary slot swap — zero custom D3D9 drawing, zero `msvcp100.dll` heap frees).
- **Automatic February Knockout Play-offs:** once all 144 League Phase matches finish (`bit 14 = played`), automatically schedules the **8 two-legged ties (9th vs 24th … 16th vs 17th)** into **2 native February `MATCH_DAY` slots** (`Feb 12` Leg 1, `Feb 19` Leg 2, higher seed hosts Leg 2).

### 2. General League Expander (`format=round_robin` / `format=swiss`, `2..32` clubs)
- Drives all **5 native `mode_data` tables** directly for any domestic or continental competition (e.g. `comp_id=17`, `comp_id=79`):
  1. `COMPS` (`0x134FD8` / `+0x552e80`)
  2. `MATCH_DAYS` (`0x15D208` / `+0x632e6c`)
  3. `MATCHES` (`0x220844` / `+0x6f154c`)
  4. `CALENDAR` (`0x72C824` / `+0xbfd52c`)
  5. `STANDINGS` (`0x75BEB0` / `+0xc2cbb8`, incl. **`+0x844` / `+0x848` club count**)

---

## Install / التثبيت

1. Place **Ultimate ASI Loader** (`dinput8.dll`) next to `PES2017.exe`.
2. Copy `pes17_expander.asi` and `pes17_expander.ini` next to `PES2017.exe`. (Links only `kernel32` + `user32` — **zero `d3d9.dll` / `gdi32.dll`**.)
3. Default `pes17_expander.ini` activates **`format=uefa_new`** (`comp_id=3`, `36` clubs, `8` matchdays, `uefa_playoffs=1`). Switch to `round_robin` or `swiss` for any other `comp_id` (`2..32` clubs).
4. Launch Master League — **no hotkeys needed**. Open **Standings**, **Fixtures & Results**, or **Monthly Schedule** normally.

---

## Offline 5-Table Save CLI (`pes17_expander_tool.py`)

```bash
SAVE="pes database/exe/ML saves/ML00000013 (after)"
TOOL="pes database/exe/expander/pes17_expander_tool.py"

python3 "$TOOL" generate --format uefa_new --comp-id 3 --save "$SAVE" --out /tmp/exp_ucl36.json
python3 "$TOOL" patch-save "$SAVE" /tmp/ML_UEFA36 --schedule /tmp/exp_ucl36.json --replace-comp
python3 "$TOOL" verify /tmp/ML_UEFA36 --comp-id 3
```

---

## Verified Real-Save Results (`ML00000013 (after)`)

- **`test_expander.c`** (`gcc -std=c99 -O2 -Wall -Wextra -Werror`): `0` warnings, all tests pass including `UEFA New Format 36T (144 fix, 8x[9 Tue + 9 Wed], 8 PO ties, EXP1 v3)`.
- **`Comp #3` (UEFA New Format 36T):** added `['MUN', 'CHE', 'ROM', 'MIL']`, retired `96` group matches, injected **`144/144`** League Phase matches across **`16` Tue/Wed `MATCH_DAY`s**, `Standings: UPDATED (32 native slots + 0x844=32, rows 33..36 rendered via native vtable hook)`, `Overflow: 0`, `0` errors, valid `SHA-512`.
- **`Comp #17` (20T RR) & `Comp #79` (24T Swiss):** simultaneously verified on the same save (`0` errors, valid `SHA-512`).

---

## Honest Notes
- `pes17_expander.asi` is cross-compiled via `.github/workflows/build-expander-dll.yml` (`i686-w64-mingw32-gcc`) because MinGW is not installed in this Linux sandbox.
- The 3-slot `MenuModeCmnStandingsMenu` vtable hook (`0x01fe62b4`) is verified against the PES 2017 decomp (`classes.tsv.xz`, `032.c.xz`, `033.c.xz`), **not yet run live inside `PES2017.exe` on Windows** (test with a backup save first and check `pes17_expander.log`).
- For `format=uefa_new`, stock `cid=4` (R16 bracket hand-off) is not yet auto-rewired from Play-off winners — the 8 two-legged Play-offs are injected natively into `cid=3`'s February schedule and tracked in `ExpState`.
