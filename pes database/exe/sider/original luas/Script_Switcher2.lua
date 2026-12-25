--- This script was specially made for SiderX - © Copyright 2025 
local m = {}

local pattern =
    "\x42\x67\x55\x65\x6C\x00\x00\x00\x42\x67\x43\x63\x6C\x00\x00\x00"
	


function nullterm(s)
    local finish = s:find("\x00")
    if finish then
        return s:sub(1, finish-1)
    end
    return s
end

function m.init(ctx)
    local addr = memory.search(pattern, 0x400000, 0x4000000)
    if addr then
        -- version should be write after the pattern
        
        log(string.format("found version info at address: %08x", addr))
        memory.write(0x02053c30, "\x42\x67\x55")
 
	
    else
        log("Pattern not found. Unknown game version")
    end
end

return m
