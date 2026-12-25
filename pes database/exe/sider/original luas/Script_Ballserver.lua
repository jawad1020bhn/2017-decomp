--- This script was specially made for SiderX - © Copyright 2025
-- fixed: safe map loading, nil-safe parsing, no stale key leaks in get_filepath,
--        single lowercase per lookup and clean path normalization.
local new_ball_path
local last_key
local ballroot = ".\\content\\SiderX_BallServer\\"

local team_assignment_map = {}
local competition_assignment_map = {}

-- BEGIN CUSTOMIZABLE LUA TABLE
local override_competitions = {0,}
-- END CUSTOMIZABLE LUA TABLE

local function trim(s)
    return s:gsub("^%s*(.-)%s*$", "%1")
end

local function split(s, inSplitPattern)
    local outResults = {}
    local theCommentStart = string.find(s, "#", 1, true)
    local data = s
    if theCommentStart ~= nil then
        data = string.sub(s, 1, theCommentStart - 1)
    end

    local theStart = 1
    local theSplitStart, theSplitEnd = string.find(data, inSplitPattern, theStart, true)
    while theSplitStart do
        outResults[#outResults + 1] = trim(string.sub(data, theStart, theSplitStart - 1))
        theStart = theSplitEnd + 1
        theSplitStart, theSplitEnd = string.find(data, inSplitPattern, theStart, true)
    end
    outResults[#outResults + 1] = trim(string.sub(data, theStart))
    return outResults
end

local function to_lines(s)
    local t = {}
    local function helper(line)
        line = trim(line)
        if #line > 0 and line:sub(1, 1) ~= "#" then
            t[#t + 1] = line
        end
        return ""
    end
    helper((s:gsub("(.-)\r?\n", helper)))
    return t
end

local function load_map_txt(filename)
    local path = ballroot .. filename
    local file = io.open(path, "r")
    if not file then
        log("WARNING: " .. filename .. " not found in " .. path .. " (skipping)")
        return
    end
    log(filename .. " found in " .. path)
    local data = trim(file:read("*all") or "")
    file:close()
    data = string.gsub(data, "^\239\187\191", "") -- strip UTF-8 BOM

    for _, line in ipairs(to_lines(data)) do
        local fields = split(line, ",")
        if #fields > 1 and fields[1] ~= nil and fields[1] ~= "" then
            local id = tonumber(fields[1])
            if id ~= nil then
                if filename == "map_teams.txt" and fields[2] then
                    team_assignment_map[id] = fields[2]
                    log(string.format(" ==> %s ball assignment::   %s: %s", filename, fields[1], fields[2]))
                elseif filename == "map_competitions.txt" and fields[2] and fields[3] and fields[4] then
                    competition_assignment_map[id] = {fields[2], fields[3], fields[4]}
                    log(string.format(" ==> %s ball assignment::   %s: %s (for final match: %s | for winter matches: %s)",
                        filename, fields[1], fields[2], fields[3], fields[4]))
                end
            else
                log("WARNING: ignoring invalid id in " .. filename .. ": " .. line)
            end
        end
    end
end

local function has_value(tab, val)
    for _, value in ipairs(tab) do
        if value == val then
            return true
        end
    end
    return false
end

local function which_ball_model(lfn)
    return string.match(lfn, "render\\model\\ball\\ball%d+\\(ball.*%..+)")
end

local function which_ball_preview_tex(lfn)
    return string.match(lfn, "render\\thumbnail\\ball\\(ball_%d+%.dds)")
end

local function get_new_ball_path(ctx)
    local tid = tonumber(ctx.tournament_id)
    local ball_path
    if tid then
        local team_ball = ctx.home_team and team_assignment_map[ctx.home_team] or nil
        local comp_row = competition_assignment_map[tid]
        if comp_row == nil and team_ball ~= nil then
            ball_path = team_ball
        elseif comp_row ~= nil and team_ball ~= nil and has_value(override_competitions, tid) then
            ball_path = team_ball
        elseif comp_row ~= nil then
            if ctx.match_info == 53 and comp_row[2] ~= "" then
                ball_path = comp_row[2]
            elseif ctx.season == 1 and comp_row[3] ~= "" then
                ball_path = comp_row[3]
            else
                ball_path = comp_row[1]
            end
        end
    end
    return ball_path
end

local function make_key(ctx, filename)
    new_ball_path = nil
    last_key = nil
    if ctx.is_edit_mode == nil and filename then
        local lfn = string.lower(filename)
        local bm_fname = which_ball_model(lfn)
        if bm_fname then
            local bp = get_new_ball_path(ctx)
            if bp then
                new_ball_path = bp
                last_key = bp .. "\\" .. bm_fname
                return last_key
            end
        end
        local bpt_fname = which_ball_preview_tex(lfn)
        if bpt_fname then
            local bp = get_new_ball_path(ctx)
            if bp then
                new_ball_path = bp
                last_key = bp .. "\\preview.dds"
                return last_key
            end
        end
    end
end

local function nil2str(value)
    if value ~= nil then
        return value
    else
        return "N/A"
    end
end

local function get_filepath(ctx, filename, key)
    if ctx.is_edit_mode == nil and key ~= nil and new_ball_path ~= nil and key == last_key then
        log(string.format("Ball assignment for team ID %s (competition ID %s) - %s%s",
            nil2str(ctx.home_team), nil2str(ctx.tournament_id), ballroot, key))
        return ballroot .. key
    end
end

local function change_ball_name(ctx, ballname)
    if ctx.is_edit_mode == nil then
        local s = get_new_ball_path(ctx)
        if s then
            s = s:sub(1, 139) -- possible ball name length limit (from Ball.bin)
            log(string.format("switching ball-name: %s --> %s", tostring(ballname), s))
            return s
        end
    end
end

local function init(ctx)
    if ballroot:sub(1, 1) == "." then
        local base = ctx.sider_dir or ""
        if base:sub(-1) ~= "\\" and base:sub(-1) ~= "/" then
            base = base .. "\\"
        end
        ballroot = base .. ballroot:gsub("^%.\\", "")
    end
    if ballroot:sub(-1) ~= "\\" and ballroot:sub(-1) ~= "/" then
        ballroot = ballroot .. "\\"
    end
    load_map_txt("map_teams.txt")
    load_map_txt("map_competitions.txt")
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
    ctx.register("get_ball_name", change_ball_name)
end

return { init = init }
