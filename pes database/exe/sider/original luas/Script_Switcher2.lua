--- This script was specially made for SiderX - © Copyright 2025
-- fixed: matches both vanilla "BgUel\0\0\0BgCcl\0\0\0" and post-Script_Switcher1
--        "BgDis\0\0\0BgCcl\0\0\0" (fixes load-order bug where Script_Switcher1 ran
--        first and broke pattern matching!), verifies target bytes ("BgAcl"/"Discl")
--        before writing, and writes to addr + 0x10 instead of hardcoded 0x02053c30.
local m = {}

local PAT_ORIG = string.char(0x42,0x67,0x55,0x65,0x6c,0x00,0x00,0x00,0x42,0x67,0x43,0x63,0x6c,0x00,0x00,0x00) -- "BgUel\0\0\0BgCcl\0\0\0"
local PAT_SW1  = string.char(0x42,0x67,0x44,0x69,0x73,0x00,0x00,0x00,0x42,0x67,0x43,0x63,0x6c,0x00,0x00,0x00) -- "BgDis\0\0\0BgCcl\0\0\0"
local EXPECTED_1 = "BgAcl"
local EXPECTED_2 = "Discl"
local PATCH_BGU  = string.char(0x42, 0x67, 0x55) -- "BgU" -> "BgUcl"

function m.init(ctx)
    local addr = memory.search(PAT_ORIG, 0x400000, 0x4000000)
    if not addr then
        addr = memory.search(PAT_SW1, 0x400000, 0x4000000)
    end
    if not addr then
        log("Script_Switcher2: pattern not found. Unknown game version")
        return
    end

    local target = addr + 0x10
    local cur = memory.read(target, 5)
    if cur == "BgUcl" then
        log(string.format("Script_Switcher2: already patched at %08x", target))
        return
    end
    if cur ~= EXPECTED_1 and cur ~= EXPECTED_2 then
        log(string.format("Script_Switcher2: unexpected bytes at %08x; nothing written", target))
        return
    end

    memory.write(target, PATCH_BGU)
    log(string.format("Script_Switcher2: patched BgAcl/Discl -> BgUcl at %08x", target))
end

return m
