--- This script was specially made for SiderX - © Copyright 2025 
local fileroot = ".\\content\\SiderX_Switcher"
local switch_map = {
    [0] = 33,	     -- 0: Exhibition
    [23] = 33,       -- 23: Copa Libertadores (ML Mode)
    [25] = 33,       -- 25: Copa Libertadores
    [32] = 33,       -- 32: AFC Champions League
    [33] = 33,       -- 33: AFC Champions League
    [39] = 33,       -- 39: Premier League
    [40] = 33,       -- 40: SkyBET Championship
    [43] = 33,       -- 43: Laliga Santander
    [44] = 33,       -- 44: Laliga SmartBank
    [47] = 33,       -- 47: Serie A
    [48] = 33,       -- 48: Serie BKT
    [51] = 33,       -- 51: Ligue 1
    [52] = 33,       -- 52: Ligue 2
    [53] = 33,       -- 53: Eredivisie
    [54] = 33,       -- 54: Liga NOS
    [57] = 33,       -- 57: Brasileiro
    [60] = 33,       -- 60: Superliga Argentina
    [64] = 33,       -- 64: Campeanato Scotiabank
    [72] = 33,       -- 72: Bundesliga
    [74] = 33,       -- 74: Liga BetPlay
    [77] = 33,       -- 77: Shopee Liga 1 / J1_League
    [83] = 33,       -- 83: Konami League
    [84] = 33,       -- 84: The FA Cup
    [85] = 33,       -- 85: Copa Del Rey
    [86] = 33,       -- 86: Coppa Italia
    [87] = 33,       -- 87: Coupe de la Ligue
	[88] = 33,	     -- 88: KNVB beker Cup
    [89] = 33,       -- 89: Taca de Portugal
    [92] = 33,       -- 92: Copa du Brasil
    [95] = 33,       -- 95: Copa Argentina
	[96] = 33, 	     -- 96: Copa de Chile
    [101] = 33,     -- 101: The FA Community Shield
    [102] = 33,     -- 102: Supercopa de España
    [103] = 33,     -- 103: Trophée des Champions
    [104] = 33,     -- 104: Supercoppa TIM
	[105] = 33,     -- 104: Johan Cruijff Schaal
    [106] = 33,     -- 106: SuperTaça Portugal
    [107] = 33,     -- 107: Supercopa Argentina
    [111] = 33,     -- 111: DFB-Pokal
    [112] = 33,     -- 112: Copa BetPlay
	[114] = 33,     -- 114: Piala Indonesia / J1_League Livain Cup
    [117] = 33,     -- 117: DFL-Supercup
	[119] = 33,     -- 119: Piala Presiden / J1_League Fuji Xerox Super Cup
    [120] = 33,     -- 120: FIFA Club World Cup
----[122] = 33,     -- 122: Euro Qualifying
----[124] = 33,     -- 124: FIFA World Cup Qualifyng
----[134] = 33,     -- 134: FIFA World Cup
----[135] = 33,     -- 135: FIFA World Cup
----[138] = 33,     -- 138: Euro Cup
----[139] = 33,     -- 139: Euro Cup
----[142] = 33,     -- 142: AFC Asian Cup
----[143] = 33,	    -- 143: AFC Asian Cup
----[144] = 33,     -- 144: Africa Cup of Nations
----[145] = 33,     -- 145: Copa America
----[154] = 33,     -- 154: ICC Cup
----[155] = 33,     -- 155: ICC Cup
}

-- current (actual) tournament id
-- nil, if we do not have it in switch_map
local tid

local function switch_tournament(ctx, tournament_id)
    local rep_id = switch_map[tournament_id]
    tid = rep_id and tournament_id or nil
    if rep_id then
        log(string.format(
            "switching tournament_id: %d --> %d", tournament_id, rep_id))
    else
        -- do not switch, but log the tournament id so that
        -- we can add this information to tournaments.txt and
        -- eventually have a complete list of ids
        log(string.format("tournament_id: %d", tournament_id))
    end

	--Disable National Teams Scenes, and this is using default scene from KOMAMI and work national anthem from Game(Not from switcher) (Exhibition Mode).
	--Notes: If your choose National team and scenes using from sider or anthem using from switcher, you can add the ID of national team below to disable(Exhibition Mode).
    if ctx.home_team == 1165 or ctx.home_team == 21 or ctx.home_team == 9 or ctx.home_team == 1170 or ctx.home_team == 27 or ctx.home_team == 24 or ctx.home_team == 13 or ctx.home_team == 15 or ctx.home_team == 5 or ctx.home_team == 8 or ctx.home_team == 14 or ctx.home_team == 28 or ctx.home_team == 22 or ctx.home_team == 1175 or ctx.home_team == 1 or ctx.home_team == 1164 or ctx.home_team == 12 or ctx.home_team == 10 or ctx.home_team == 2 or ctx.home_team == 16 or ctx.home_team == 19 or ctx.home_team == 6 or ctx.home_team == 26 or ctx.home_team == 31 or ctx.home_team == 3 or ctx.home_team == 1550 or ctx.home_team == 20 or ctx.home_team == 23 or ctx.home_team == 7 or ctx.home_team == 17 or ctx.home_team == 11 or ctx.home_team == 29 or ctx.home_team == 30 or ctx.home_team == 4 or ctx.home_team == 1040 or ctx.home_team == 1044 or ctx.home_team == 36 or ctx.home_team == 1051 or ctx.home_team == 1033 or ctx.home_team == 34 or ctx.home_team == 1034 or ctx.home_team == 1058 or ctx.home_team == 1059 or ctx.home_team == 1035 or ctx.home_team == 1067 or ctx.home_team == 32 or ctx.home_team == 35 or ctx.home_team == 38 or ctx.home_team == 37 or ctx.home_team == 1036 or ctx.home_team == 33 or ctx.home_team == 1037 or ctx.home_team == 1083 or ctx.home_team == 1038 or ctx.home_team == 42 or ctx.home_team == 43 or ctx.home_team == 41 or ctx.home_team == 40 or ctx.home_team == 1113 or ctx.home_team == 39 or ctx.home_team == 50 or ctx.home_team == 1128 or ctx.home_team == 45 or ctx.home_team == 47 or ctx.home_team == 44 or ctx.home_team == 51 or ctx.home_team == 48 or ctx.home_team == 46 or ctx.home_team == 49 or ctx.home_team == 1129 or ctx.home_team == 57 or ctx.home_team == 5083 or ctx.home_team == 5084 or ctx.home_team == 54 or ctx.home_team == 5172 or ctx.home_team == 5171 or ctx.home_team == 5085 or ctx.home_team == 55 or ctx.home_team == 1010 or ctx.home_team == 52 or ctx.home_team == 1011 or ctx.home_team == 1013 or ctx.home_team == 5086 or ctx.home_team == 56 or ctx.home_team == 1015 or ctx.home_team == 5087 or ctx.home_team == 5088 or ctx.home_team == 1141 or ctx.home_team == 1012 or ctx.home_team == 1022 or ctx.home_team == 5089 or ctx.home_team == 1026 or ctx.home_team == 5090 or ctx.home_team == 53 or ctx.home_team == 1029 or ctx.home_team == 1031 or ctx.home_team == 5091 or ctx.home_team == 1032 or ctx.home_team == 1184 or ctx.home_team == 5092 then
	    if tournament_id == 0 then
	       return nil
		else
	       return rep_id or tournament_id
		end
	else
	    return rep_id or tournament_id
    end
end

local function make_key(ctx, filename)
    if tid or nil then
        return string.format("%d:%s", tid, filename)
    end
end

local function get_filepath(ctx, filename, key)
    if tid or nil then
        return string.format("%s\\%d\\%s", fileroot, tid, filename)
    end
end

local function init(ctx)
    if fileroot:sub(1,1)=='.' then
        -- assume relative to sider dir
        fileroot = ctx.sider_dir .. fileroot
    end
    ctx.register("tournament_check_for_trophy", switch_tournament)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
end

return { init = init }
