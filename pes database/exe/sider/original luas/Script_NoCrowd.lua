--- This script was specially made for SiderX - © Copyright 2025
-- fixed: replaced 399-branch if/elseif chain with O(1) numeric check,
--        removed global leaks (stadium_id, home_id, Data), guarded get_filepath
--        against stale/foreign keys, and normalized fileroot path.
local fileroot = ".\\content\\SiderX_NoCrowd"
local tid
local last_folder
local last_key

local function set_tournament_id(ctx, tournament_id)
    tid = tournament_id or nil
    return tournament_id
end

local function resolve_folder(ctx)
    local stadium_id = tonumber(ctx.stadium)
    if stadium_id and stadium_id >= 1 and stadium_id <= 399 and stadium_id == math.floor(stadium_id) then
        return tostring(stadium_id)
    end
    return nil
end

local function make_key(ctx, filename)
    last_folder = nil
    last_key = nil
    if tid and filename then
        local folder = resolve_folder(ctx)
        if folder then
            last_folder = folder
            last_key = string.format("%s:%s", folder, filename)
            return last_key
        end
    end
end

local function get_filepath(ctx, filename, key)
    if tid and last_folder and key ~= nil and key == last_key then
        return string.format("%s\\%s\\%s", fileroot, last_folder, filename)
    end
end

local function printlog(ctx)
    local folder = resolve_folder(ctx)
    if folder then
        log("fixdemo switching to: " .. folder)
    end
end

local function init(ctx)
    if fileroot:sub(1, 1) == "." then
        local base = ctx.sider_dir or ""
        if base:sub(-1) == "\\" or base:sub(-1) == "/" then
            base = base:sub(1, -2)
        end
        fileroot = base .. fileroot:sub(2)
    end
    ctx.register("set_tournament_id", set_tournament_id)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
    ctx.register("tournament_check_for_trophy", printlog)
end

return { init = init }
