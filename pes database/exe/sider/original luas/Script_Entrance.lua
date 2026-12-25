--- This script was specially made for SiderX - © Copyright 2025
-- fixed: O(1) NATIONAL_TEAMS lookup table, guarded get_filepath against stale/foreign
--        keys, normalized fileroot path, simplified `if tid or nil`.
local fileroot = ".\\content\\SiderX_Switcher"
local switch_map = {
    [0] = 33,   -- Exhibition
    [23] = 33,  -- Copa Libertadores (ML Mode)
    [25] = 33,  -- Copa Libertadores
    [32] = 33,  -- AFC Champions League
    [33] = 33,  -- AFC Champions League
    [39] = 33,  -- Premier League
    [40] = 33,  -- SkyBET Championship
    [43] = 33,  -- LaLiga Santander
    [44] = 33,  -- LaLiga SmartBank
    [47] = 33,  -- Serie A
    [48] = 33,  -- Serie BKT
    [51] = 33,  -- Ligue 1
    [52] = 33,  -- Ligue 2
    [53] = 33,  -- Eredivisie
    [54] = 33,  -- Liga NOS
    [57] = 33,  -- Brasileiro
    [60] = 33,  -- Superliga Argentina
    [64] = 33,  -- Campeonato Scotiabank
    [72] = 33,  -- Bundesliga
    [74] = 33,  -- Liga BetPlay
    [77] = 33,  -- Shopee Liga 1 / J1_League
    [83] = 33,  -- Konami League
    [84] = 33,  -- The FA Cup
    [85] = 33,  -- Copa Del Rey
    [86] = 33,  -- Coppa Italia
    [87] = 33,  -- Coupe de la Ligue
    [88] = 33,  -- KNVB Beker Cup
    [89] = 33,  -- Taca de Portugal
    [92] = 33,  -- Copa do Brasil
    [95] = 33,  -- Copa Argentina
    [96] = 33,  -- Copa de Chile
    [101] = 33, -- The FA Community Shield
    [102] = 33, -- Supercopa de Espana
    [103] = 33, -- Trophee des Champions
    [104] = 33, -- Supercoppa TIM
    [105] = 33, -- Johan Cruijff Schaal
    [106] = 33, -- SuperTaca Portugal
    [107] = 33, -- Supercopa Argentina
    [111] = 33, -- DFB-Pokal
    [112] = 33, -- Copa BetPlay
    [114] = 33, -- Piala Indonesia / J1_League Levain Cup
    [117] = 33, -- DFL-Supercup
    [119] = 33, -- Piala Presiden / J1_League Fuji Xerox Super Cup
    [120] = 33, -- FIFA Club World Cup
}

local NATIONAL_TEAMS = {
    [1165]=true, [21]=true, [9]=true, [1170]=true, [27]=true, [24]=true, [13]=true, [15]=true,
    [5]=true, [8]=true, [14]=true, [28]=true, [22]=true, [1175]=true, [1]=true, [1164]=true,
    [12]=true, [10]=true, [2]=true, [16]=true, [19]=true, [6]=true, [26]=true, [31]=true,
    [3]=true, [1550]=true, [20]=true, [23]=true, [7]=true, [17]=true, [11]=true, [29]=true,
    [30]=true, [4]=true, [1040]=true, [1044]=true, [36]=true, [1051]=true, [1033]=true, [34]=true,
    [1034]=true, [1058]=true, [1059]=true, [1035]=true, [1067]=true, [32]=true, [35]=true, [38]=true,
    [37]=true, [1036]=true, [33]=true, [1037]=true, [1083]=true, [1038]=true, [42]=true, [43]=true,
    [41]=true, [40]=true, [1113]=true, [39]=true, [50]=true, [1128]=true, [45]=true, [47]=true,
    [44]=true, [51]=true, [48]=true, [46]=true, [49]=true, [1129]=true, [57]=true, [5083]=true,
    [5084]=true, [54]=true, [5172]=true, [5171]=true, [5085]=true, [55]=true, [1010]=true, [52]=true,
    [1011]=true, [1013]=true, [5086]=true, [56]=true, [1015]=true, [5087]=true, [5088]=true, [1141]=true,
    [1012]=true, [1022]=true, [5089]=true, [1026]=true, [5090]=true, [53]=true, [1029]=true, [1031]=true,
    [5091]=true, [1032]=true, [1184]=true, [5092]=true,
}

local tid
local last_key

local function switch_tournament(ctx, tournament_id)
    local rep_id = switch_map[tournament_id]
    tid = rep_id and tournament_id or nil
    if rep_id then
        log(string.format("switching tournament_id: %d --> %d", tournament_id, rep_id))
    else
        log(string.format("tournament_id: %d", tournament_id))
    end

    if NATIONAL_TEAMS[ctx.home_team] and tournament_id == 0 then
        return nil
    end
    return rep_id or tournament_id
end

local function make_key(ctx, filename)
    last_key = nil
    if tid and filename then
        last_key = string.format("%d:%s", tid, filename)
        return last_key
    end
end

local function get_filepath(ctx, filename, key)
    if tid and key ~= nil and key == last_key then
        return string.format("%s\\%d\\%s", fileroot, tid, filename)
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
    ctx.register("tournament_check_for_trophy", switch_tournament)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
end

return { init = init }
