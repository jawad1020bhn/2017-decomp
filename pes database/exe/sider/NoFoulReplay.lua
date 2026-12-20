-- NoFoulReplay.lua: no automatic replay after a foul inside the match
-- (Sider Lua module, all game modes - exhibition, Master League, cups, ...).
-- Made for the PES2017.exe builds 1.04 (sha256 44b0caaac6703459f1a674ab7defc98d39613008b9254646f2543431fa9d954f)
-- and 1.05 (sha256 910993c9603b4b8efa5ec285b29e0d3656795d56021b7e47f220bfc119dd6344).
--
-- What it changes, in the running game only (no file is touched):
--   When a stoppage awards a free kick - the restart a foul (or an offside)
--   gives - the game would start its automatic in-match replay and break the
--   rhythm of the match. This module makes that replay never start: the
--   trigger function returns before it sends the replay messages, and play
--   continues straight into the free kick.
--
--   What still replays: goals, shots saved or out for a goal kick or a
--   corner, penalty-kick decisions and everything reached from the pause
--   menu's replay. The module only stops a FREE_KICK (5) stoppage that
--   carries neither of the two set-piece flags the game uses to mark a
--   penalty, so a penalty decision - which the game also records as a free
--   kick - always keeps its replay.
--
-- How it is done (addresses all from the decompiled source, see foulreplay_cave.py):
--   * The automatic replay starts in fcn_02c1fe65 at 0x02c1fe65: it is case
--     0x1b of the moment dispatcher fcn_02c30421, called each tick by the
--     scene step fcn_02c02e47. The function sends 0x1050033, 0x1050004 and
--     0x105000b through fcn_03db9cb5 (message 0x105000b is the one the match
--     scene fcn_03619a84 answers with the "match_replay" cut) and calls
--     fcn_038090f9(2). Both of its exit paths return 1 (stdcall, ret 4).
--   * The module rewrites the first 9 bytes of that function - "push ebp;
--     mov ebp,esp; mov ecx,[0x025aafe0]", a 5-byte jmp plus 4 NOPs - to jump
--     into a cave in the unused run of zeros at 0x02598300 (68 bytes, after
--     MLNews.lua's cave, which ends at 0x02598103).
--   * The cave walks the restart chain
--         status = *(*(0x025a9e68) + 0x124)
--         restart = *(status + 0x150c)
--     (the same chain the replay classifier fcn_02c049ea reads), null-checks
--     every step, and returns 1 without sending anything only when the
--     restart kind is FREE_KICK (5: NONE, KICK_OFF, THROW_IN, GOAL_KICK,
--     CORNER, FREE_KICK, PENALTY, TIME_UP) AND the stoppage is an ordinary
--     one, i.e. both set-piece markers are clear:
--         *(status + 0x1520) ~= 1      (dword; fcn_0308c87d compares it
--                                        with 1)
--         *(s8 *)(status + 0x153d) == 0 (byte 1 of +0x153c)
--     The game's own predicate fcn_0308c87d - match play, restart 5,
--     +0x1520 == 1 and +0x153d ~= 0 - is what five match-logic sites use to
--     recognise a penalty decision, and the scene pusher fcn_02c206ac and
--     the scheduler fcn_02c266d7 split restart 5 on exactly those same two
--     flags, treating a flagged free kick as the static goal-kick-like path
--     instead of an ordinary one. Both flags are read when the very moment
--     is built (classifier fcn_02c049ea), so they are correct at trigger
--     time. Otherwise the cave replays the patched bytes and jumps back to
--     0x02c1fe6e, so every other moment behaves exactly as in the game.
--     Recording, highlights and the manual replay menu do not go through
--     this function and are untouched.
--   * A broken chain (globals not there yet, other module in the way) falls
--     through to the vanilla path - the module can only ever make the game
--     skip a replay, never change anything else.
--
-- Known limits: a goal scored directly from a free kick can lose its replay
-- (the restart kind is still FREE_KICK when the moment fires); offside
-- replays are skipped together with fouls - both award the same free-kick
-- stoppage and the moment carries no separate offside flag; a penalty keeps
-- its replay because it sets +0x1520 == 1 and/or +0x153d, but so does any
-- other flagged free kick - the module only ever skips, never changes
-- anything else.
--
-- The module first checks that the game holds the expected bytes at the site
-- and that the cave is empty. If anything differs, it writes nothing and
-- logs why in sider.log; a failed site write restores the original bytes.
--
-- Install: copy this file into the "modules" folder next to sider.exe and add
--     lua.module = "NoFoulReplay.lua"
-- to sider.ini (in any order relative to the other modules).
--
-- Uses only: log, memory.read, memory.write, string, math, table, ipairs,
-- tonumber, type, tostring.

local m = {}

-- ============================ settings ============================

-- Set to false to run all safety checks and log without writing anything to memory.
local WRITE = true

-- Master switch: false keeps every replay exactly as the game shows it.
local ENABLED = true

-- ======================= end of settings =========================

local CAVE = 0x02598300            -- zero run after MLNews.lua's cave (ends 0x02598103)

-- push ebp; mov ebp,esp; mov ecx,[0x025aafe0]  (9 bytes, an instruction boundary)
local SITE = 0x02c1fe65
local SITE_HEX = "5589e58b0de0af5a02"

-- The cave, generated by foulreplay_cave.py (test_foulreplay.py checks that
-- it matches foulreplay_cave.assemble() byte for byte).
local CODE_HEX =
    "a1689e5a0285c0742d8b802401000085c0742383b80c15000005751a83b82015" ..
    "000001741180b83d150000007508b801000000c204005589e58b0de0af5a02e9" ..
    "2a7b6800"

local function hex(data)
    local out = {}
    for i = 1, #data do
        out[i] = string.format("%02x", string.byte(data, i))
    end
    return table.concat(out)
end

local function unhex(text)
    local out = {}
    for i = 1, #text, 2 do
        out[#out + 1] = string.char(tonumber(string.sub(text, i, i + 1), 16))
    end
    return table.concat(out)
end

local function u32_bytes(v)
    local out = {}
    for i = 1, 4 do
        out[i] = string.char(v % 256)
        v = math.floor(v / 256)
    end
    return table.concat(out)
end

local function settings_fault()
    if type(WRITE) ~= "boolean" then
        return "WRITE must be true or false"
    end
    if type(ENABLED) ~= "boolean" then
        return "ENABLED must be true or false"
    end
    return nil
end

function m.init(ctx)
    log("NoFoulReplay: the automatic replay after an ordinary free-kick stoppage "
        .. "(foul, offside) is skipped; penalty decisions keep theirs")

    local fault = settings_fault()
    if fault then
        log("RESULT: nothing written. Settings: " .. fault)
        return
    end
    if not ENABLED then
        log("RESULT: nothing written. ENABLED = false: every replay shows as in the game.")
        return
    end

    local code = unhex(CODE_HEX)
    if #code == 0 then
        log("RESULT: nothing written. The module file is damaged (cave image).")
        return
    end

    -- 1. The site must still be the game's own entry of fcn_02c1fe65.
    local expected = unhex(SITE_HEX)
    local got = memory.read(SITE, #expected)
    local same = (got ~= nil and got == expected)
    log(string.format("check: %-18s at %08x  %s", "replay trigger", SITE,
        same and "as expected" or ("DIFFERENT: " .. (got and hex(got) or "not readable"))))
    if not same then
        if got ~= nil and string.sub(hex(got), 1, 10) == "5589e58b0d" then
            log("RESULT: nothing written. The replay trigger is damaged; send this log.")
        elseif got ~= nil and string.sub(hex(got), 1, 2) == "e9" then
            log("RESULT: nothing written. The replay hook is already modified "
                .. "(another module or NoFoulReplay.lua listed twice in sider.ini).")
        else
            log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        end
        return
    end

    -- 2. The cave must be empty.
    local room = memory.read(CAVE, #code)
    local empty = (room ~= nil and room == string.rep("\0", #code))
    log(string.format("check: %-18s at %08x  %s", "free memory", CAVE,
        empty and "empty" or "NOT EMPTY"))
    if not empty then
        log("RESULT: nothing written. This game does not hold what the module expects; send this log.")
        return
    end

    if not WRITE then
        log("RESULT: nothing written (WRITE = false). All checks passed.")
        return
    end

    -- 3. Write the cave first: nothing jumps to it until the site is patched.
    memory.write(CAVE, code)
    if memory.read(CAVE, #code) ~= code then
        log("RESULT: the cave could not be written; the game's code is unchanged. Send this log.")
        return
    end

    -- 4. Patch the site: jmp to the cave over the 9 bytes, NOPs after it.
    local rel = (CAVE - (SITE + 5)) % 4294967296
    local new = "\233" .. u32_bytes(rel) .. "\144\144\144\144"
    memory.write(SITE, new)
    local stuck = (memory.read(SITE, #new) == new)
    log(string.format("written: %-16s at %08x  %s", "replay trigger", SITE,
        stuck and "ok" or "FAILED"))
    if not stuck then
        memory.write(SITE, expected)
        local restored = (memory.read(SITE, #expected) == expected)
        log("RESULT: a change did not go in. "
            .. (restored and "Hooks restored. " or "Hook restore failed. ")
            .. "Quit the game, remove the module, send this log.")
        return
    end

    log("RESULT: installed. Ordinary foul and offside replays no longer interrupt "
        .. "the match; goals, shots, corners, penalty decisions and every flagged "
        .. "free kick keep theirs.")
end

return m
