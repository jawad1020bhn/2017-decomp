--- This script was specially made for SiderX - © Copyright 2025 
local fileroot = ".\\content\\SiderX_Switcher\\"
local tid

--- Special made for SiderX by JDPROUZ
--- Tournament ids and their paths

local TOURNAMENT_PATHS = {
--- Europa
    -- England
    [39] = "England\\Premier League",
    [40] = "England\\Championship",
    [84] = "England\\FA Cup",
    [101] = "England\\FA Community Shield",
    -- Spain
    [43] = "Spain\\LaLiga",
    [44] = "Spain\\LaLiga Segunda",
    [85] = "Spain\\Copa del Rey",
    [102] = "Spain\\Super Cup",
    -- Italy
    [47] = "Italy\\Serie A",
    [48] = "Italy\\Serie B",
    [86] = "Italy\\Coppa Italia",
    [104] = "Italy\\Super Cup",
    -- France
    [51] = "France\\Ligue 1",
    [52] = "France\\Ligue 2",
    [87] = "France\\Coupe de France",
    [103] = "France\\Super Cup",
    -- Netherlands
    [53] = "Netherlands\\Eredivisie",
    [88] = "Netherlands\\KNVB Beker",
    [105] = "Netherlands\\Johan Cruyff Shield",
    -- Portugal
    [54] = "Portugal\\Liga Portugal",
    [89] = "Portugal\\Taça de Portugal",
    [106] = "Portugal\\Super Cup",
    -- Germany
    [72] = "Germany\\Bundesliga",
    [111] = "Germany\\DFB Pokal",
    [117] = "Germany\\Super Cup",

--- South America
    -- Brazil
    [57] = "Brazil\\Brasileirão",
    [92] = "Brazil\\Copa do Brasil",
    -- Argentina
    [60] = "Argentina\\Primera División",
    [95] = "Argentina\\Copa Argentina",
    [107] = "Argentina\\Supercopa Argentina",
    -- Chile
    [64] = "Chile\\Liga de Primera",
    [96] = "Chile\\Copa Chile",
    -- Colombia
    [74] = "Colombia\\Primera A",
    [112] = "Colombia\\Copa Colombia",

--- Asia
    -- Japan
    [77] = "Japan\\J1 League",
    [114] = "Japan\\Emperors Cup",
    [119] = "Japan\\Super Cup",

--- Club Competitions
   -- UEFA Competitions
    [1] = "Club Competitions\\UEFA Champions League",
    [11] = "Club Competitions\\UEFA Champions League",
    [12] = "Club Competitions\\UEFA Champions League",
    [13] = "Club Competitions\\UEFA Champions League",
    [2] = "Club Competitions\\UEFA Europa League",
    [19] = "Club Competitions\\UEFA Europa League",
    [20] = "Club Competitions\\UEFA Europa League",
    [21] = "Club Competitions\\UEFA Super Cup",
    -- CONMEBOL Competitions
    [23] = "Club Competitions\\CONMEBOL Libertadores",
    [24] = "Club Competitions\\CONMEBOL Libertadores",
    [25] = "Club Competitions\\CONMEBOL Libertadores",
    -- AFC Competitions
    [5] = "Club Competitions\\AFC Champions League",
    [32] = "Club Competitions\\AFC Champions League",
    [33] = "Club Competitions\\AFC Champions League",
    -- FIFA Competitions
    [120] = "Club Competitions\\FIFA Club World Cup",

--- National Team Competitions
    -- UEFA Competitions
    [122] = "National Team Competitions\\UEFA European Qualifiers",
    [138] = "National Team Competitions\\UEFA Euro",
    [139] = "National Team Competitions\\UEFA Euro",
    -- CAF Competitions
    [123] = "National Team Competitions\\CAF African Qualifiers",
    [144] = "National Team Competitions\\CAF Africa Cup of Nations",
    -- AFC Competitions
    [129] = "National Team Competitions\\AFC Asian Qualifiers",
    [142] = "National Team Competitions\\AFC Asian Cup",
    [143] = "National Team Competitions\\AFC Asian Cup",
    -- CONMEBOL Competitions
    [124] = "National Team Competitions\\CONMEBOL Qualifiers",
    [145] = "National Team Competitions\\CONMEBOL Copa America",
    -- FIFA Competitions
    [124] = "National Team Competitions\\FIFA World Cup",
    [134] = "National Team Competitions\\FIFA World Cup",
    [135] = "National Team Competitions\\FIFA World Cup",
}

--- Clubs id section (Exhibition matches)

local TEAM_LEAGUES = {
    ["England\\Premier League"] = {
        4071, 101, 107, 4180, 377, 378, 102, 382, 177, 178,
        104, 103, 173, 100, 106, 389, 396, 179, 105, 208
    },
    ["England\\Championship"] = {
        176, 1760, 207, 379, 4183, 383, 1589, 386, 4363, 205,
        387, 388, 5086, 4364, 4365, 4192, 1327, 4194, 394, 395,
        204, 1909, 398, 399
    },
    ["Spain\\LaLiga"] = {
        4145, 258, 172, 108, 195, 259, 362, 2187, 361, 366,
        261, 263, 370, 194, 109, 196, 265, 110, 4260, 267
    },
    ["Spain\\LaLiga Segunda"] = {
        4302, 357, 4247, 4308, 4309, 4395, 359, 111, 4146, 364,
        4988, 1765, 2188, 4272, 260, 2616, 266, 4259, 264, 363,
        4147, 268
    },
    ["Italy\\Serie A"] = {
        234, 186, 320, 4219, 4220, 124, 323, 336, 119, 120,
        122, 4237, 121, 1919, 327, 123, 125, 333, 190, 4241
    },
    ["Italy\\Serie B"] = {
        319, 187, 4218, 4233, 1362, 1920, 4928, 4229, 4234, 2517,
        4379, 237, 238, 235, 4225, 4244, 240, 4914, 1600, 4228
    },
    ["France\\Ligue 1"] = {
        403, 180, 1329, 413, 182, 213, 181, 113, 112, 4123,
        216, 217, 114, 414, 218, 4211, 4213, 221
    },
    ["France\\Ligue 2"] = {
        209, 4200, 5685, 210, 405, 407, 4206, 4370, 211, 412,
        1330, 5884, 215, 418, 5099, 4212, 4372, 420, 5097, 5100
    },
    ["Netherlands\\Eredivisie"] = {
        116, 1598, 242, 117, 345, 346, 244, 245, 349, 246,
        247, 256, 118, 254, 351, 250, 251, 255
    },
    ["Portugal\\Liga Portugal"] = {
        2380, 5954, 191, 4323, 1974, 5633, 2383, 5844, 5028, 4086,
        2387, 2388, 1944, 192, 1979, 2391, 193, 1804
    },
    ["Germany\\Bundesliga"] = {
        4124, 128, 127, 126, 225, 226, 4139, 227, 5009, 5719,
        436, 5010, 231, 4126, 4140, 4128, 185, 232
    },
    ["Brazil\\Brasileirão"] = {
        1245, 2453, 1246, 2454, 1247, 274, 1248, 1249, 5143, 1250,
        1252, 5137, 5767, 137, 2459, 1254, 1255, 1936, 136, 1937
    },
    ["Argentina\\Primera División"] = {
        2717, 1236, 2719, 1927, 5657, 2536, 139, 4995, 2722, 5366,
        1238, 1239, 1924, 1922, 1240, 2726, 2727, 1929, 1241, 5454,
        1237, 138, 1242, 1243, 1925, 2730, 5046, 1926, 2538, 1244
    },
    ["Chile\\Liga de Primera"] = {
        2192, 2553, 1256, 2707, 2543, 2544, 5980, 2208, 2545, 2699,
        2541, 2548, 2360, 2546, 2191, 2209
    },
    ["Colombia\\Primera A"] = {
        1257, 1258, 2193, 2195, 2210, 2284, 2285, 2361, 2650,
        2651, 2652, 2653, 2654, 2655, 2657, 5207, 5208, 5210,
        5370, 5371
    },
    ["United States\\Major League Soccer"] = {
        5736, 5740, 4156, 5832, 4150, 4151, 4152, 5737, 4153, 5738,
        5741, 4155, 5742, 5061, 4158, 5062, 4160, 4161, 4163, 4166
    },
    ["Indonesia\\Super League"] = {
        1480, 502, 503, 507, 512, 501, 1339, 4945, 5589, 1579, 
        505, 511, 509, 508, 506, 1338, 504, 510
    },
    ["Japan\\J1 League"] = {
        167, 169, 168, 1881, 157, 146, 149, 163, 156, 2372,
        155, 159, 153, 165, 150, 151, 147, 158, 164, 152
    },
    ["Saudi Arabia\\Pro League"] = {
        1349, 9003, 1902, 5940, 1489, 1350, 9005, 9012,
        2577, 9007, 9013, 9008, 9002, 1348, 2580, 1351
    }
}

-- Convert team arrays to lookup tables for faster access
for league, teams in pairs(TEAM_LEAGUES) do
    local lookup = {}
    for _, team_id in ipairs(teams) do
        lookup[team_id] = true
    end
    TEAM_LEAGUES[league] = lookup
end

function set_tournament_id(ctx, tournament_id)
    tid = tournament_id or nil
    return tournament_id
end

local function is_team_in_league(team_id, league)
    return TEAM_LEAGUES[league] and TEAM_LEAGUES[league][team_id] or false
end

local function get_league_by_teams(home_team, away_team)
    for league, _ in pairs(TEAM_LEAGUES) do
        if is_team_in_league(home_team, league) and is_team_in_league(away_team, league) then
            return league
        end
    end
    return nil
end

local function get_exhibition_path(ctx)
    if ctx.season == 0 and ctx.timeofday == 0 then
        return "Exhibition Random\\EA Sports FC25"
    elseif ctx.season == 1 and ctx.timeofday == 1 then
        return "Exhibition Random\\eFootball 2025"
    elseif ctx.season == 0 and ctx.timeofday == 1 then
        return "Exhibition Random\\EA Sports FC25"
    elseif ctx.season == 1 and ctx.timeofday == 0 then
        return "Exhibition Random\\eFootball 2025"
    end
    return nil
end

local function make_key(ctx, filename)
    local Data
    
    -- First check tournament_id mappings
    if ctx.tournament_id then
        Data = TOURNAMENT_PATHS[ctx.tournament_id]
        
        -- Special case for Champions League Final
        if ctx.tournament_id == 1 or ctx.tournament_id == 11 or ctx.tournament_id == 12 or ctx.tournament_id == 13 then
            if ctx.match_info == 53 then
                Data = "Club Competitions\\UEFA Champions League Final"
            else
                Data = "Club Competitions\\UEFA Champions League"
            end
        end
    end
    
    -- If no tournament_id mapping found, check team-based leagues
    if not Data and ctx.tournament_id == 0 and ctx.home_team and ctx.away_team then
        Data = get_league_by_teams(ctx.home_team, ctx.away_team)
    end
    
    -- Fallback to exhibition matches
    if not Data then
        Data = get_exhibition_path(ctx)
    end
    
    if tid and Data then
        return string.format("%s:%s", Data, filename)
    end
    return nil
end

local function get_filepath(ctx, filename, key)
    local Data
    
    -- First check tournament_id mappings
    if ctx.tournament_id then
        Data = TOURNAMENT_PATHS[ctx.tournament_id]
        
        -- Special case for Champions League Final
        if ctx.tournament_id == 1 or ctx.tournament_id == 11 or ctx.tournament_id == 12 or ctx.tournament_id == 13 then
            if ctx.match_info == 53 then
                Data = "Club Competitions\\UEFA Champions League Final"
            else
                Data = "Club Competitions\\UEFA Champions League"
            end
        end
    end
    
    -- If no tournament_id mapping found, check team-based leagues
    if not Data and ctx.tournament_id == 0 and ctx.home_team and ctx.away_team then
        Data = get_league_by_teams(ctx.home_team, ctx.away_team)
    end
    
    -- Fallback to exhibition matches
    if not Data then
        Data = get_exhibition_path(ctx)
    end
    
    if tid and Data then
        return string.format("%s\\%s\\%s", fileroot, Data, filename)
    end
    return nil
end

local function init(ctx)
    if fileroot:sub(1,1)=='.' then
        fileroot = ctx.sider_dir .. fileroot
    end
    ctx.register("set_tournament_id", set_tournament_id)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
end

return { init = init }