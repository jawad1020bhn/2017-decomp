--- This script was specially made for SiderX - © Copyright 2025
-- fixed: eliminated global leaks (daynight, fine), removed duplicate/dead
--        tournament_id == 53 from Ligue 1 block (53 is Eredivisie), simplified
--        redundant finals branches, and added nil guard on ctx.
local function roll(day_max, fine_max, log_msg)
    local daynight = math.random(1, 20)
    local fine = math.random(1, 20)
    local tod = (daynight <= day_max) and 0 or 1
    if fine <= fine_max then
        if log_msg then
            log(tod == 0 and "setting weather to Day/Fine" or "setting weather to Night/Fine")
        end
        return { timeofday = tod, weather = 0 }
    else
        if log_msg then
            log(tod == 0 and "setting weather to Day/Rain" or "setting weather to Night/Rain")
        end
        return { timeofday = tod, weather = 1, weather_effects = 2 }
    end
end

local function set_conditions(ctx, options)
    if not ctx then return end

    if ctx.match_info == 53 then -- all finals are at night
        local fine = math.random(1, 20)
        if fine <= 17 then
            return { timeofday = 1, weather = 0 }
        else
            return { timeofday = 1, weather = 1, weather_effects = 2 }
        end
    end

    local tid = ctx.tournament_id
    if tid == 43 or tid == 44 or tid == 45 then -- Liga & Liga 123 & Playoff
        return roll(14, 15, true)
    elseif tid == 47 or tid == 48 or tid == 49 then -- Serie A & Serie B & Playoff
        return roll(14, 14)
    elseif tid == 51 or tid == 52 then -- Ligue 1 & Ligue 2 (removed duplicate tid 53 = Eredivisie)
        return roll(14, 13)
    elseif tid == 39 or tid == 40 or tid == 41 or tid == 84 then -- Premiership & Championship & Playoff & FA Cup
        return roll(13, 10)
    elseif tid == 53 or tid == 72 then -- Eredivisie & Bundesliga
        return roll(14, 13)
    elseif tid == 74 or tid == 75 or tid == 112 then -- PLA 1st & 2nd Stage & Cup
        return roll(14, 17)
    elseif tid == 57 or tid == 60 or tid == 92 or tid == 95 then -- Brasileirao & Argentina & Cups
        return roll(14, 17)
    -- NOTE: original script also had an unreachable duplicate `tid == 53` block labeled "PAS league"
    elseif tid == 54 then -- Liga NOS
        return roll(14, 13)
    elseif tid == 64 or tid == 65 then -- Chilean League 1st & 2nd stage
        return roll(14, 17)
    elseif tid == 134 or tid == 135 then -- World Cup
        return roll(14, 13)
    elseif tid == 138 or tid == 139 then -- EURO
        return roll(14, 13)
    elseif tid == 145 then -- Copa America
        return roll(14, 17)
    end
end

local function init(ctx)
    math.randomseed(os.time())
    ctx.register("set_conditions", set_conditions)
end

return { init = init }
