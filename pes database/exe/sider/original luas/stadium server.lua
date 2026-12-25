-- Stadium switcher: assign the stadium for home team
-- Custom content is used, not LiveCPK/game: content\stadium server is the root
-- author: zlac, 2017
-- originally posted on evo-web
-- fixed: safe map loading, nil-safe parsing, no stale key leaks in get_filepath,
--        single lowercase + plain substring matching for lower CPU usage.

local new_stadium_path
local last_key
local stadiumroot = ".\\content\\stadium server\\"
local stadium_switched = false

local team_assignment_map = {}
local competition_assignment_map = {}

-- override_competitions contains comma-separated ID's of the competitions that allow for team-assigned stadiums to have precedence before competiton-assigned stadiums
-- .. e.g. you've assigned a home stadium for ALL exhibition mode matches (tid 0) in map_competitions.txt, but you still want to use
-- .. custom home-team stadium for those teams that have it assigned in map_teams.txt -> add 0 in override_competitions
-- initially, only Exhibition mode matches are included in competition overrides
-- BEGIN CUSTOMIZABLE LUA TABLE
local override_competitions = {0,}
-- END CUSTOMIZABLE LUA TABLE

-- remove trailing and leading whitespace from string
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
    local path = stadiumroot .. filename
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
                if filename == "map_teams.txt" and fields[2] and fields[3] and fields[4] then
                    team_assignment_map[id] = {fields[2], fields[3], fields[4]}
                    log(string.format(" ==> %s stadium assignment::  team_id: %s -> stadium_id: %s, stadium: %s (%s)",
                        filename, fields[1], fields[2], fields[4], fields[3]))
                elseif filename == "map_competitions.txt" and fields[2] and fields[3] and fields[4] and fields[5] and fields[6] and fields[7] then
                    competition_assignment_map[id] = {fields[2], fields[3], fields[4], fields[5], fields[6], fields[7]}
                    log(string.format(" ==> %s stadium assignment::   competition: %s -> stadium_id: %s, stadium: %s (%s) (finals: %s %s (%s))",
                        filename, fields[1], fields[2], fields[4], fields[3], fields[5], fields[7], fields[6]))
                end
            else
                log("WARNING: ignoring invalid id in " .. filename .. ": " .. tostring(line))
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

local STADIUM_SUBSTRS = {
    "common\\bg\\model\\bg\\ad",
    "common\\bg\\model\\bg\\audi",
    -- comment-out only next line if you want only .cpk-configured adboards
    "common\\bg\\model\\bg\\bill",
    "common\\bg\\model\\bg\\cheer",
    "common\\bg\\model\\bg\\effect",
    "common\\bg\\model\\bg\\pitch",
    "common\\bg\\model\\bg\\scarecrow",
    "common\\bg\\model\\bg\\sky",
    "common\\bg\\model\\bg\\stadium",
    "common\\bg\\model\\bg\\staff",
    "common\\bg\\model\\bg\\tv",
    "common\\demo\\fixdemo\\end",
    "common\\demo\\fixdemo\\ent",
    "common\\render\\model\\bg\\hit\\bill",
    "common\\render\\model\\bg\\hit\\stadium",
}

local function is_it_stadium_file(lfn)
    for i = 1, #STADIUM_SUBSTRS do
        if string.find(lfn, STADIUM_SUBSTRS[i], 1, true) then
            return true
        end
    end
    return false
end

local function which_stadium_preview_tex(lfn)
    return string.match(lfn, "common\\render\\thumbnail\\stadium\\(st%d+%.dds)")
end

local function get_new_stadium_path(ctx)
    local tid = tonumber(ctx.tournament_id)
    local stadium_path, custom_st_id, custom_name

    if tid then
        local team_row = ctx.home_team and team_assignment_map[ctx.home_team] or nil
        local comp_row = competition_assignment_map[tid]
        if comp_row == nil and team_row ~= nil then
            stadium_path, custom_name, custom_st_id = team_row[3], team_row[2], team_row[1]
        elseif comp_row ~= nil and team_row ~= nil and has_value(override_competitions, tid) then
            stadium_path, custom_name, custom_st_id = team_row[3], team_row[2], team_row[1]
        elseif comp_row ~= nil then
            if ctx.match_info == 53 and comp_row[4] ~= "" and comp_row[5] ~= "" and comp_row[6] ~= "" then
                stadium_path, custom_name, custom_st_id = comp_row[6], comp_row[5], comp_row[4]
            elseif comp_row[1] ~= "" and comp_row[2] ~= "" and comp_row[3] ~= "" then
                stadium_path, custom_name, custom_st_id = comp_row[3], comp_row[2], comp_row[1]
            end
        end
    end
    ctx.stadium_path = stadium_path
    return stadium_path, custom_st_id, custom_name
end

local function make_key(ctx, filename)
    new_stadium_path = nil
    last_key = nil
    if ctx.is_edit_mode == nil and stadium_switched == true and filename then
        local lfn = string.lower(filename)
        if is_it_stadium_file(lfn) then
            local sp = get_new_stadium_path(ctx)
            if sp then
                new_stadium_path = sp
                last_key = sp .. "\\" .. filename
                return last_key
            end
        end
        if which_stadium_preview_tex(lfn) then
            local sp, custom_st_id = get_new_stadium_path(ctx)
            if sp and custom_st_id then
                new_stadium_path = sp
                last_key = string.gsub(sp .. "\\" .. filename, "\\st%d%d%d%.dds", string.format("\\st%s.dds", custom_st_id))
                return last_key
            end
        end
    end
end

local function get_filepath(ctx, filename, key)
    if ctx.is_edit_mode == nil and key ~= nil and new_stadium_path ~= nil and key == last_key then
        return stadiumroot .. key
    end
end

-- since sider 3.3.4 this event allows only stadium_id to be changed in options!! other params are read-only (day/weather/season)
local function set_stadium(ctx, options)
    new_stadium_path = nil
    last_key = nil
    if ctx.is_edit_mode == nil and ctx.tournament_id then
        stadium_switched = false
        local tid = tonumber(ctx.tournament_id)
        if not tid then return end
        local team_row = ctx.home_team ~= nil and team_assignment_map[ctx.home_team] or nil
        local comp_row = competition_assignment_map[tid]
        local custom_st_id

        if team_row ~= nil and comp_row == nil then
            custom_st_id = team_row[1]
            stadium_switched = true
            log("Switching to stadium with ID " .. custom_st_id .. " (basic home team assignment)")
            return { stadium = tonumber(custom_st_id) }
        elseif team_row ~= nil and comp_row ~= nil and has_value(override_competitions, tid) then
            custom_st_id = team_row[1]
            stadium_switched = true
            log("Switching to stadium with ID " .. custom_st_id .. " (team overrides competition)")
            return { stadium = tonumber(custom_st_id) }
        elseif comp_row ~= nil then
            if ctx.match_info == 53 and comp_row[4] ~= "" and comp_row[5] ~= "" and comp_row[6] ~= "" then
                custom_st_id = comp_row[4]
                stadium_switched = true
                log("Switching to stadium with ID " .. custom_st_id .. " (final match of the competition)")
                return { stadium = tonumber(custom_st_id) }
            elseif comp_row[1] ~= "" and comp_row[2] ~= "" and comp_row[3] ~= "" then
                custom_st_id = comp_row[1]
                stadium_switched = true
                log("Switching to stadium with ID " .. custom_st_id .. " (pre-finals stage of the competition)")
                return { stadium = tonumber(custom_st_id) }
            end
        end
    end
end

local function change_stadium_name(ctx, stadium_name, stadium_id)
    if ctx.is_edit_mode == nil then
        local _, _, new_stadium_name = get_new_stadium_path(ctx)
        if new_stadium_name ~= nil and new_stadium_name ~= "" then
            log(string.format("switching stadium-name: %s --> %s", tostring(stadium_name), new_stadium_name))
            stadium_switched = true
            return new_stadium_name
        end
    end
end

local function init(ctx)
    if stadiumroot:sub(1, 1) == "." then
        local base = ctx.sider_dir or ""
        if base:sub(-1) ~= "\\" and base:sub(-1) ~= "/" then
            base = base .. "\\"
        end
        stadiumroot = base .. stadiumroot:gsub("^%.\\", "")
    end
    if stadiumroot:sub(-1) ~= "\\" and stadiumroot:sub(-1) ~= "/" then
        stadiumroot = stadiumroot .. "\\"
    end
    load_map_txt("map_teams.txt")
    load_map_txt("map_competitions.txt")
    ctx.register("set_stadium", set_stadium)
    ctx.register("get_stadium_name", change_stadium_name)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
end

return { init = init }
