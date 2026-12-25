-- Stadium switcher v1.3: assign the stadium for home team
-- Custom content is used, not LiveCPK/game: content\SiderX_Stadiums is the root
-- author: zlac, 2017
-- originally posted on evo-web
-- fixed: safe map loading, nil-safe random/competition/tid indexing, no stale key leaks
--        in get_filepath, removed undefined spt_home_fname, single randomseed in init(),
--        plain substring matching in is_it_stadium_file for lower CPU usage.

local new_stadium_path
local last_key
local stadiumroot = ".\\content\\SiderX_Stadiums\\"
local stadium_switched = false

local replay_stad_id = nil
local replay_source_stadium_map = nil
local replay_source_stadium_key = nil

local random_num_comp
local random_num_exhib
local rnd_server_or_cpk

local team_assignment_map = {}
local competition_assignment_map = {}
local all_stadiums_map = {}

-- BEGIN CUSTOMIZABLE LUA TABLE
local override_competitions = {
    0, 1, 2, 5,       -- Exhibition matches - regular, CL, EL, AFC
    39, 40, 84,       -- England 1st and 2nd div league and cup
    43, 44, 85,       -- Spain 1st and 2nd div league and cup
    47, 48, 86,       -- Italy 1st and 2nd div league and cup
    51, 52, 87,       -- France 1st and 2nd div league and cup
    54, 89,           -- Portugal league and cup
    53, 88,           -- Netherlands league and cup
    60, 95,           -- Argentina league and cup
    57, 92,           -- Brazil league and cup
    64, 96,           -- Chile league (first stage) and cup
    72, 111,          -- PEU league and cup
    74, 112,          -- PLA league and cup
    77, 114,          -- PAS league and cup
}
-- END CUSTOMIZABLE LUA TABLE

-- BEGIN CUSTOMIZABLE LUA TABLE
local teams_with_cpk_homegrounds = {
    108,  -- Barcelona (Camp Nou)
    119,  -- Internazionale (Giuseppe Meazza)
    121,  -- Milan (San Siro)
    1706, -- Basel (St. Jakob Park)
    1255, -- Sao Paulo (Estadio do Morumbi)
    1254, -- Santos (Estadio Urbano Caldeira)
    138,  -- River Plate (El Monumental)
    139,  -- Boca Juniors (Estadio Alberto J. Armando)
    147,  -- Urawa Red Diamonds (Saitama Stadium 2002)
}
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

local function tableLength(T)
    local count = 0
    for _ in pairs(T) do
        count = count + 1
    end
    return count
end

local function valueArrayExistsInTable(tbl, val)
    for _, value in pairs(tbl) do
        if val[1] == value[1] and val[2] == value[2] and val[3] == value[3] then
            return true
        end
    end
    return false
end

local function merge_maps()
    local idx = 1
    for _, row in pairs(team_assignment_map) do
        if row[1] and row[1] ~= "" and row[2] and row[2] ~= "" and row[3] and row[3] ~= "" and not valueArrayExistsInTable(all_stadiums_map, row) then
            all_stadiums_map[idx] = {row[1], row[2], row[3]}
            idx = idx + 1
        end
    end

    for _, value in pairs(competition_assignment_map) do
        for _, row in ipairs(value) do
            if row[1] and row[1] ~= "" and row[2] and row[2] ~= "" and row[3] and row[3] ~= "" and not valueArrayExistsInTable(all_stadiums_map, row) then
                all_stadiums_map[idx] = {row[1], row[2], row[3]}
                idx = idx + 1
            end
            if row[4] and row[4] ~= "" and row[5] and row[5] ~= "" and row[6] and row[6] ~= "" and not valueArrayExistsInTable(all_stadiums_map, {row[4], row[5], row[6]}) then
                all_stadiums_map[idx] = {row[4], row[5], row[6]}
                idx = idx + 1
            end
        end
    end
    log(string.format("%s unique stadiums available for random selection in exhibition modes.", tableLength(all_stadiums_map)))
end

local function load_map_txt(filename)
    local path = stadiumroot .. filename
    local file = io.open(path, "r")
    if not file then
        log("WARNING: " .. filename .. " not found in " .. path .. " (skipping)")
        return
    end
    log(filename .. " found in " .. path)

    local first = true
    for raw_line in file:lines() do
        local line = raw_line
        if first then
            line = string.gsub(line, "^\239\187\191", "") -- strip UTF-8 BOM
            first = false
        end
        line = trim(line)
        if #line > 0 and line:sub(1, 1) ~= "#" then
            local fields = split(line, ",")
            if #fields > 1 and fields[1] and fields[1] ~= "" then
                local id = tonumber(fields[1])
                if id ~= nil then
                    if filename == "map_teams.txt" and fields[2] and fields[3] and fields[4] then
                        team_assignment_map[id] = {fields[2], fields[3], fields[4]}
                        log(string.format(" ==> %s stadium assignment::  team_id: %s -> stadium_id: %s, stadium: %s (%s)",
                            filename, fields[1], fields[2], fields[4], fields[3]))
                    elseif filename == "map_competitions.txt" and fields[2] and fields[3] and fields[4] and fields[5] and fields[6] and fields[7] then
                        if competition_assignment_map[id] ~= nil then
                            table.insert(competition_assignment_map[id], {fields[2], fields[3], fields[4], fields[5], fields[6], fields[7]})
                        else
                            competition_assignment_map[id] = { {fields[2], fields[3], fields[4], fields[5], fields[6], fields[7]} }
                        end
                        log(string.format(" ==> %s stadium assignment::  competition: %s -> stadium_id: %s, stadium: %s (%s) (finals: %s %s (%s))",
                            filename, fields[1], fields[2], fields[4], fields[3], fields[5], fields[7], fields[6]))
                    end
                else
                    log("WARNING: ignoring invalid id in " .. filename .. ": " .. line)
                end
            end
        end
    end
    file:close()
end

local function has_value(tab, val)
    for _, value in ipairs(tab) do
        if value == val then
            return true
        end
    end
    return false
end

local function select_random_stadium(ctx)
    local tid = tonumber(ctx.tournament_id)
    random_num_exhib = nil
    random_num_comp = nil
    if not tid then return end

    if tid <= 5 and rnd_server_or_cpk == 1 then
        local tblLen = #all_stadiums_map
        if tblLen == 1 then
            random_num_exhib = 1
        elseif tblLen > 1 then
            random_num_exhib = math.random(1, tblLen)
            log(string.format("Selecting random stadium from stadium server for exhibition mode: %s (%s) ",
                all_stadiums_map[random_num_exhib][1], all_stadiums_map[random_num_exhib][2]))
        end
    end

    if tid > 5 and competition_assignment_map[tid] ~= nil then
        local count = #competition_assignment_map[tid]
        if count == 1 then
            random_num_comp = 1
        elseif count > 1 then
            random_num_comp = math.random(1, count)
            log("Selecting random stadium for competition ID " .. tostring(tid) .. ": Stadium no. " .. tostring(random_num_comp) .. " (from " .. tostring(count) .. " stadium(s) available)")
        end
    end
end

local function home_team_selected(ctx, team_id)
    rnd_server_or_cpk = math.random(1, 2)
    log("If 'Random' in-game setting will be used in exhibition modes:: Source of random stadiums - either stadium server (1) or from .cpk (2): " .. tostring(rnd_server_or_cpk))
end

local STADIUM_SUBSTRS = {
    "common\\bg\\model\\bg\\ad",
    "common\\bg\\model\\bg\\audi",
    "common\\bg\\model\\bg\\bigflag",
    "common\\bg\\model\\bg\\bill",
    "common\\bg\\model\\bg\\cheer",
    "common\\bg\\model\\bg\\cornerflag",
    "common\\bg\\model\\bg\\effect",
    "common\\bg\\model\\bg\\goal",
    "common\\bg\\model\\bg\\pitch",
    "common\\bg\\model\\bg\\scarecrow",
    "common\\bg\\model\\bg\\sky",
    "common\\bg\\model\\bg\\stadium",
    "common\\bg\\model\\bg\\staff",
    "common\\bg\\model\\bg\\tv",
    "common\\character1\\model\\character",
    "common\\demo\\anime\\behavior\\fixdemo\\animations",
    "common\\demo\\fixdemo\\change",
    "common\\demo\\fixdemo\\end",
    "common\\demo\\fixdemo\\ent",
    "common\\demo\\fixdemo\\goal",
    "common\\demo\\fixdemo\\result",
    "common\\demo\\fixdemoobj\\passage",
    "common\\demo\\light",
    "common\\demo\\mob\\mob_",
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

    if tid and not ctx.is_replay_gallery then
        local team_row = ctx.home_team and team_assignment_map[ctx.home_team] or nil
        local comp_list = competition_assignment_map[tid]
        if rnd_server_or_cpk == 1 and tid <= 5 and random_num_exhib ~= nil and all_stadiums_map[random_num_exhib] then
            local row = all_stadiums_map[random_num_exhib]
            stadium_path, custom_name, custom_st_id = row[3], row[2], row[1]
        elseif comp_list == nil and team_row ~= nil then
            stadium_path, custom_name, custom_st_id = team_row[3], team_row[2], team_row[1]
        elseif comp_list ~= nil and team_row ~= nil and has_value(override_competitions, tid) and ctx.match_info ~= 53 then
            stadium_path, custom_name, custom_st_id = team_row[3], team_row[2], team_row[1]
        elseif tid > 5 and comp_list ~= nil then
            local idx = random_num_comp or (#comp_list >= 1 and 1 or nil)
            local row = idx and comp_list[idx] or nil
            if row then
                if ctx.match_info == 53 and row[4] ~= "" and row[5] ~= "" and row[6] ~= "" then
                    stadium_path, custom_name, custom_st_id = row[6], row[5], row[4]
                elseif row[1] ~= "" and row[2] ~= "" and row[3] ~= "" then
                    stadium_path, custom_name, custom_st_id = row[3], row[2], row[1]
                end
            end
        end
    elseif ctx.is_replay_gallery == true then
        if replay_source_stadium_map == "all_stadiums_map" and all_stadiums_map[replay_source_stadium_key] then
            local row = all_stadiums_map[replay_source_stadium_key]
            stadium_path, custom_name, custom_st_id = row[3], row[2], row[1]
        elseif replay_source_stadium_map == "team_assignment_map" and team_assignment_map[replay_source_stadium_key] then
            local row = team_assignment_map[replay_source_stadium_key]
            stadium_path, custom_name, custom_st_id = row[3], row[2], row[1]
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
            -- ctx.stadium_choice --> sider 3.4.0+ required
            if ctx.stadium_choice then
                return
            end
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

local function set_stadium(ctx, options)
    random_num_exhib = nil
    random_num_comp = nil
    new_stadium_path = nil
    last_key = nil

    if ctx.is_edit_mode == nil and ctx.tournament_id then
        stadium_switched = false
        local tid = tonumber(ctx.tournament_id)
        if not tid then
            get_new_stadium_path(ctx)
            return
        end
        local custom_st_id

        -- ctx.stadium_choice --> sider 3.4.0+ required
        if ctx.stadium_choice and ctx.stadium_choice ~= 253 and ctx.stadium_choice ~= 254 then
            get_new_stadium_path(ctx)
            return
        elseif ctx.stadium_choice and ctx.stadium_choice == 253 and has_value(teams_with_cpk_homegrounds, ctx.home_team) then
            get_new_stadium_path(ctx)
            return
        elseif ctx.stadium_choice and ctx.stadium_choice == 254 then
            if rnd_server_or_cpk and rnd_server_or_cpk == 2 then
                get_new_stadium_path(ctx)
                return
            else
                select_random_stadium(ctx)
                if random_num_exhib and all_stadiums_map[random_num_exhib] then
                    custom_st_id = all_stadiums_map[random_num_exhib][1]
                    stadium_switched = true
                    log("Switching to stadium with ID " .. custom_st_id .. " (random stadium selection in exhibition mode)")
                    get_new_stadium_path(ctx)
                    return { stadium = tonumber(custom_st_id) }
                end
                get_new_stadium_path(ctx)
                return
            end
        end

        local team_row = ctx.home_team ~= nil and team_assignment_map[ctx.home_team] or nil
        local comp_list = competition_assignment_map[tid]
        if team_row ~= nil and comp_list == nil then
            custom_st_id = team_row[1]
            stadium_switched = true
            log("Switching to stadium with ID " .. custom_st_id .. " (basic home team assignment)")
            get_new_stadium_path(ctx)
            return { stadium = tonumber(custom_st_id) }
        elseif team_row ~= nil and comp_list ~= nil and has_value(override_competitions, tid) and ctx.match_info ~= 53 then
            custom_st_id = team_row[1]
            stadium_switched = true
            log("Switching to stadium with ID " .. custom_st_id .. " (team overrides competition)")
            get_new_stadium_path(ctx)
            return { stadium = tonumber(custom_st_id) }
        elseif tid > 5 and comp_list ~= nil then
            select_random_stadium(ctx)
            local row = random_num_comp and comp_list[random_num_comp] or nil
            if row then
                if ctx.match_info == 53 and row[4] ~= "" and row[5] ~= "" and row[6] ~= "" then
                    custom_st_id = row[4]
                    stadium_switched = true
                    log("Switching to stadium with ID " .. custom_st_id .. " (final match of the competition)")
                    get_new_stadium_path(ctx)
                    return { stadium = tonumber(custom_st_id) }
                elseif has_value(teams_with_cpk_homegrounds, ctx.home_team) == false and row[1] ~= "" and row[2] ~= "" and row[3] ~= "" then
                    custom_st_id = row[1]
                    stadium_switched = true
                    log("Switching to stadium with ID " .. custom_st_id .. " (pre-finals stage of the competition)")
                    get_new_stadium_path(ctx)
                    return { stadium = tonumber(custom_st_id) }
                end
            end
        end
    end
    get_new_stadium_path(ctx)
end

local function enter_replay_gallery(ctx)
    replay_stad_id = nil
    replay_source_stadium_map = nil
    replay_source_stadium_key = nil
end

local function exit_replay_gallery(ctx)
    replay_stad_id = nil
    replay_source_stadium_map = nil
    replay_source_stadium_key = nil
end

local function stadiumIdExists(stID)
    for key, row in pairs(all_stadiums_map) do
        if tonumber(row[1]) == tonumber(stID) then
            return true, key
        end
    end
    return false, nil
end

local function set_stadium_for_replay(ctx, options)
    stadium_switched = false
    replay_source_stadium_map = nil
    replay_source_stadium_key = nil
    new_stadium_path = nil
    last_key = nil

    local initial_stad_id = tonumber(options and options.stadium)
    local stadium_exists, stadium_key = stadiumIdExists(initial_stad_id)
    log(string.format("(Replay) stadiumIdExists(%s): %s", tostring(initial_stad_id), tostring(stadium_exists)))

    if ctx.home_team ~= nil and team_assignment_map[ctx.home_team] ~= nil then
        local team_sid = tonumber(team_assignment_map[ctx.home_team][1])
        if has_value(teams_with_cpk_homegrounds, ctx.home_team) == false and initial_stad_id == team_sid then
            replay_stad_id = initial_stad_id
            stadium_switched = true
            replay_source_stadium_map = "team_assignment_map"
            replay_source_stadium_key = ctx.home_team
            log("(Replay) Switching to stadium with ID " .. tostring(replay_stad_id) .. " (basic home team assignment)")
        elseif initial_stad_id ~= team_sid then
            if stadium_exists and stadium_key ~= nil and has_value(teams_with_cpk_homegrounds, ctx.home_team) == false then
                replay_stad_id = all_stadiums_map[stadium_key][1]
                stadium_switched = true
                replay_source_stadium_map = "all_stadiums_map"
                replay_source_stadium_key = stadium_key
                log("(Replay) Switching to stadium with ID " .. tostring(replay_stad_id) .. " (first stadium with matching ID from the list of all stadiums)")
            end
        end
    elseif stadium_exists and stadium_key ~= nil then
        replay_stad_id = all_stadiums_map[stadium_key][1]
        stadium_switched = true
        replay_source_stadium_map = "all_stadiums_map"
        replay_source_stadium_key = stadium_key
        log("(Replay) Switching to stadium with ID " .. tostring(replay_stad_id) .. " (first stadium with matching ID from the list of all stadiums)")
    end

    if stadium_switched == true then
        return { stadium = tonumber(replay_stad_id) }
    end
end

local function change_stadium_name(ctx, stadium_name, stadium_id)
    if ctx.is_edit_mode == nil then
        local tid = tonumber(ctx.tournament_id)
        if not stadium_switched or (ctx.stadium_choice and tid and tid <= 5) then
            return
        end
        local _, _, new_stadium_name = get_new_stadium_path(ctx)
        if new_stadium_name ~= nil and new_stadium_name ~= "" then
            log(string.format("switching stadium-name: %s --> %s", tostring(stadium_name), new_stadium_name))
            stadium_switched = true
            return new_stadium_name
        end
    end
end

local function init(ctx)
    math.randomseed(os.time())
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
    merge_maps()
    ctx.register("set_stadium", set_stadium)
    ctx.register("set_stadium_for_replay", set_stadium_for_replay)
    ctx.register("get_stadium_name", change_stadium_name)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
    ctx.register("set_home_team", home_team_selected)
    ctx.register("enter_replay_gallery", enter_replay_gallery)
    ctx.register("exit_replay_gallery", exit_replay_gallery)
end

return { init = init }
