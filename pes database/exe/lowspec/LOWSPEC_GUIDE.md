# PES 2017 Low-Spec Optimization Guide

Tailored to your exact in-game telemetry:

| Component | Your Hardware | In-Game Load | Verdict |
|---|---|---|---|
| **CPU** | Intel Celeron B815 (Sandy Bridge, 2C/2T, 1.60 GHz) | **100.0%** | **#1 bottleneck** (everything waits on CPU) |
| **RAM** | 4.00 GB DDR3-1067 (`3.5 / 3.9 GB` used, `367 MB` free) | **~90% / 6 GB commit** | **#2 bottleneck** (heavy pagefile swapping) |
| **Disk** | WDC WD3200BPVT (5400 RPM HDD) | **18.2% active** | **#3 bottleneck** (stutters when Windows pages) |
| **GPU** | Intel HD Graphics (128 MB ded., 1.59 GB shared, driver `9.17.10.4459`) | **18.8%** | **Idle** (waiting on CPU) |

---

## 1. Install `LowSpecBoost.lua` (+ disable heavy cosmetic Sider modules)

Copy `pes database/exe/sider/LowSpecBoost.lua` into your `sider/modules/` folder.

In `sider.ini`:
```ini
debug = 0
lookup-cache.enabled = 1
address-cache.enabled = 1

; Low-spec performance modules
lua.module = "LowSpecBoost.lua"     ; freezes crowd & sideline mob CPU updates (0 cave bytes, v4 & v5)
lua.module = "NoFoulReplay.lua"     ; skips automatic foul/offside replay stutters
;lua.module = "Script_NoCrowd.lua"  ; uncomment this if you already have Script_NoCrowd.lua!

; Disable cosmetic modules that cost CPU/RAM on a 2-core Celeron:
;lua.module = "Script_Entrance.lua"
;lua.module = "Script_Weather.lua"
;lua.module = "Script_Pitch.lua"
;lua.module = "Script_Scorex.lua"
;lua.module = "Script_Stadiums.lua"
```

*What `LowSpecBoost.lua` changes:* only **6 bytes** total (`ret 8` at `0x02f7f411` `match::mob::Main::Update` and `0x02f7f677` `match::mob::PropMain::Update`). Crowd and sideline mobs freeze instead of animating every frame. **Zero effect** on gameplay, ball physics, player AI, Master League, or saves.

---

## 2. Run the 1-Click Windows Optimizer (Safe & Reversible)

- **Before/while playing:** double-click `Optimize_PES2017_LowSpec.bat` (right-click → *Run as administrator* if you also want `WSearch` and `DiagTrack` temporarily paused while playing).
- **It automatically:**
  1. Backs up your original settings to `%LOCALAPPDATA%\PES2017_LowSpec\backup_state.json`.
  2. Switches Windows power plan to **High Performance** (keeps Celeron B815 locked at 1.59–1.60 GHz).
  3. Turns off **Xbox Game Bar / Game DVR** background capture (big CPU + RAM saver).
  4. Disables **Fullscreen Optimizations** for `PES2017.exe` (reduces DWM compositing overhead on Intel HD Graphics).
  5. Prompts before closing optional RAM hogs (browsers, Discord, OneDrive, Teams, Steam WebHelper, etc.) — freeing **~1 GB+ of RAM** on a 4 GB system!
  6. Sets `PES2017.exe` priority to **High** (never `Realtime`) with both CPU cores enabled (`0x3`).
  7. **Auto-restores everything** when `PES2017.exe` exits (or anytime via `Restore_PES2017_Defaults.bat`).

---

## 3. `Settings.exe` Recommended Values

Because your CPU is pegged at **100%** while GPU is at **18.8%**:
- **Screen Mode:** Full Screen (always faster than Windowed on Intel HD Graphics)
- **Resolution:** `1280×720` (if still stuttery, try `1024×576` or `800×600` — mostly reduces GPU/memory-bandwidth share from the 4 GB RAM!)
- **Picture Quality:** **Low** (cuts shadow/crowd/post-processing CPU draw calls dramatically)
- **Frame Rate:**
  - Try **60 fps (In-Game) / 30 fps (Replays)** first with `LowSpecBoost.lua` + closed background apps.
  - If the game still oscillates between 20–45 fps (slow-motion feel on Celeron B815!), lock **30 fps** or enable Wait for VSync at 30 Hz — **a locked 30 fps** feels much smoother than fluctuating 22–42 fps!
- **Disable Wait for VSync?** Only if frame rate is consistently near 60; otherwise leave on or cap to 30 fps to prevent tearing and extra CPU spin.

---

## 4. Fix the 4 GB RAM + 5400 RPM HDD Stutter (Windows)

1. **Close browsers/Discord/OneDrive** before launching — your screenshot showed `3.5 / 3.9 GB` used (`367 MB` free, `3.9 / 6.0 GB` committed!). That forces Windows to swap to your 5400 RPM HDD mid-match.
2. **Set a fixed Pagefile** (`System → Advanced → Performance Settings → Advanced → Virtual Memory`):
   - Uncheck *Automatically manage paging file size*.
   - Set **Custom size** on `C:`: **Initial = `4096` MB, Maximum = `4096` MB** (stops Windows from dynamically resizing the pagefile on the slow WD3200BPVT HDD).
3. **Avoid installing heavy stadium/face/kit CPKs** on a 4 GB RAM + 5400 RPM HDD setup.
4. **MatchAI v5 note:** `MatchAI.lua` v5 reduces AI cooldowns slightly; on a 100%-CPU Celeron, if matches still hitch after applying steps 1–3, try `ENABLE_COMBOS = false` or `PRESET = "vanilla"` to test whether the AI check frequency matters on your CPU.

---

## 5. Honest Hardware Reality Check

Software tweaks will cut stutter and recover noticeable responsiveness, but the **Intel Celeron B815 (1.6 GHz dual-core)** is well below PES 2017's minimum CPU (`Core 2 Duo 1.8 GHz / recommended i3-530`). If you ever upgrade this laptop cheaply:
- **+4 GB DDR3-1067/1333 SODIMM** (8 GB dual-channel total) → **doubles memory bandwidth** for Intel HD Graphics AND eliminates paging!
- **240 GB SATA SSD** replacing the 5400 RPM HDD → eliminates loading & streaming micro-stutters.
