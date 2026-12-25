-- NoReplayLogo.lua v1: Removes the broadcast replay wipe logo transition (.usm + sound)
-- Targets PES2017.exe builds:
--   1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
--   1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344)
--
-- How PES 2017 renders replay transition logos:
--   FadeManager (0x026c4a84) holds 5 fade objects per slot (0..4). Slot [4] is
--   fade::Wipe (vtable 0x02267f04), which loads and plays the competition wipe video
--   from cpk_dat/common/menu/fade/*wipe*.usm (WEPESwipe, UCLwipe, UELwipe, ACLwipe,
--   USCwipe, JCwipe, LG1wipe, LG2wipe) and triggers "SE_WIPE_IN_01".
--
-- What this module patches (27 bytes inline across 3 fade::Wipe methods, 0 cave bytes):
--   1. fade::Wipe::StartIn  (0x0410617e, __thiscall, 2 stack args -> ret 8):
--      Sets this->state (+0x04) = 2 (covered / complete), returns true (al = 1).
--      Skips opening/decoding the *wipe*.usm Sofdec2 movie file entirely.
--   2. fade::Wipe::StartOut (0x041061de, __thiscall, 1 stack arg -> ret 4):
--      Sets this->state (+0x04) = 0 (idle / complete), returns true (al = 1).
--      Skips movie player creation and "SE_WIPE_IN_01" sound trigger.
--   3. fade::Wipe::Update   (0x04106a16, __thiscall, 1 stack arg -> ret 4):
--      Immediate no-op return so no wipe frame/quad is ticked or drawn.
--
-- State-machine safety:
--   FadeManager::StartIn  (0x0410526a) enforces state == 0 (unless force != 0).
--   FadeManager::StartOut (0x041053d8 / 0x041054cd) enforces state == 2 (unless force != 0).
--   IsIdleOrCovered       (0x04105b03) returns 1 when state == 0 or state == 2.
--   All three methods are patched atomically as one unit (if any write fails, all
--   earlier writes are rolled back) so StartIn/StartOut state transitions never desync.
--
-- Compatibility:
--   Works in-memory regardless of LiveCPK wipe overrides (Script_Switcher.lua,
--   Script_CustomCup.lua, etc.) — no .usm files need to be deleted or replaced.
--   Zero effect on gameplay, physics, AI, Master League, or the replay HUD controls
--   (game2dReplay.bin). Also saves disk reads & Sofdec2 CPU decode on low-spec PCs.
--   0 byte overlap with all other Sider modules (incl. NoFoulReplay.lua & LowSpecBoost.lua).
--
-- Install: copy into sider/modules/ and add:
--     lua.module = "NoReplayLogo.lua"
--
-- Note: to also skip automatic free-kick/offside replays entirely, pair with NoFoulReplay.lua.
-- Uses only: log, memory.read, memory.write, string, ipairs, table, type.

local m = {}

-- ============================ settings ============================

local WRITE   = true   -- false = verify bytes and log only
local ENABLED = true   -- master switch

-- ======================= end of settings =========================

local SITES = {
    {
        name = "WIPE_START_IN",
        addr = 0x0410617e,
        -- push ebp; mov ebp, esp; fld [ebp+8]; push esi; push -1; push ecx; fstp [esp]
        orig = string.char(0x55, 0x89, 0xe5, 0xd9, 0x45, 0x08, 0x56, 0x6a, 0xff, 0x51, 0xd9, 0x1c),
        -- mov dword ptr [ecx+4], 2; mov al, 1; ret 8
        new  = string.char(0xc7, 0x41, 0x04, 0x02, 0x00, 0x00, 0x00, 0xb0, 0x01, 0xc2, 0x08, 0x00),
    },
    {
        name = "WIPE_START_OUT",
        addr = 0x041061de,
        -- push ebp; mov ebp, esp; fld [ebp+8]; push esi; push ecx; fstp [esp]; mov esi, ecx
        orig = string.char(0x55, 0x89, 0xe5, 0xd9, 0x45, 0x08, 0x56, 0x51, 0xd9, 0x1c, 0x24, 0x89),
        -- mov dword ptr [ecx+4], 0; mov al, 1; ret 4
        new  = string.char(0xc7, 0x41, 0x04, 0x00, 0x00, 0x00, 0x00, 0xb0, 0x01, 0xc2, 0x04, 0x00),
    },
    {
        name = "WIPE_UPDATE",
        addr = 0x04106a16,
        -- push ebp; mov ebp, esp
        orig = string.char(0x55, 0x89, 0xe5),
        -- ret 4
        new  = string.char(0xc2, 0x04, 0x00),
    },
}

local function hex(s)
    local out = {}
    for i = 1, #s do
        out[i] = string.format("%02x", string.byte(s, i))
    end
    return table.concat(out)
end

function m.init(ctx)
    log("NoReplayLogo v1: disables replay wipe logo (.usm + SE_WIPE_IN_01) via fade::Wipe")

    if type(WRITE) ~= "boolean" or type(ENABLED) ~= "boolean" then
        log("NoReplayLogo: INVALID CONFIG - WRITE and ENABLED must be boolean; nothing written")
        return
    end

    if not ENABLED then
        log("NoReplayLogo: disabled; nothing written")
        return
    end

    local plan = {}
    local already = 0
    for _, s in ipairs(SITES) do
        local cur = memory.read(s.addr, #s.orig)
        if not cur or #cur ~= #s.orig then
            log(string.format("NoReplayLogo: read failed at %s (0x%08x); nothing written", s.name, s.addr))
            return
        end
        if cur == s.new then
            already = already + 1
        elseif cur ~= s.orig then
            log(string.format(
                "NoReplayLogo: unexpected bytes at %s (0x%08x): got %s, expected %s; nothing written",
                s.name, s.addr, hex(cur), hex(s.orig)))
            return
        else
            plan[#plan + 1] = s
        end
    end

    if #plan == 0 then
        log(string.format("NoReplayLogo: already active (%d site(s) match); nothing to write", already))
        return
    end

    if already > 0 then
        log(string.format(
            "NoReplayLogo: partial state detected (%d already patched, %d pending); nothing written",
            already, #plan))
        return
    end

    if not WRITE then
        log(string.format("NoReplayLogo: WRITE = false; all checks passed (%d site(s) ready)", #plan))
        return
    end

    local written = {}
    for _, s in ipairs(plan) do
        memory.write(s.addr, s.new)
        local after = memory.read(s.addr, #s.new)
        written[#written + 1] = s
        if after ~= s.new then
            for i = #written, 1, -1 do
                local w = written[i]
                memory.write(w.addr, w.orig)
            end
            log(string.format(
                "NoReplayLogo: write verify failed at %s (0x%08x); rolled back %d write(s)",
                s.name, s.addr, #written))
            return
        end
    end

    log(string.format("RESULT: installed NoReplayLogo v1 (%d site(s), 27 bytes inline, 0 cave bytes)", #written))
end

return m
