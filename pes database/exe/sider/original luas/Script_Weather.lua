--- This script was specially made for SiderX - © Copyright 2025 
function set_conditions(ctx, options)
 daynight = math.random(1,20)
 fine =  math.random(1,20)
 
    if ctx.match_info == 53 then -- all the finals are of night  
	   if daynight <= 14 and fine <= 17 then
          return { timeofday = 1, weather = 0 }
       elseif daynight <= 14 and fine >= 18 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
       elseif daynight >= 15  and fine <= 17 then
          return { timeofday = 1, weather = 0 }
       elseif daynight >= 15  and fine >= 18 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
 if ctx.tournament_id == 43 or ctx.tournament_id == 44 or ctx.tournament_id == 45 then --Liga & Liga 123 & Playoff
   if daynight <= 14 and fine <= 15 then
   log("setting weather to Day/Fine")
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 16 then
   log("setting weather to Day/Rain")
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15 and fine <= 15 then
   log("setting weather to Night/Fine")
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15 and fine >= 16 then
   log("setting weather to Night/Rain")
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 47 or ctx.tournament_id == 48 or ctx.tournament_id == 49 then --Serie A & Serie B & Playoff
   if daynight <= 14 and fine <= 14 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 15 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 14 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 15 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 51 or ctx.tournament_id == 52 or ctx.tournament_id == 53 then --Ligue 1 & Ligue 2 & Playoff
   if daynight <= 14 and fine <= 13 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 14 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 13 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 14 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 39 or ctx.tournament_id == 40 or ctx.tournament_id == 41 or ctx.tournament_id == 84 then --Premiership & Championship & Playoff & FA Cup
   if daynight <= 13 and fine <= 10 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 13 and fine >= 11 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 14  and fine <= 10 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 14  and fine >= 11 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }    
   end
  end
  
  if ctx.tournament_id == 53 or ctx.tournament_id == 72 then --Eredivise & Bundesliga
   if daynight <= 14 and fine <= 13 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 14 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 13 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 14 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 74 or ctx.tournament_id == 75 or ctx.tournament_id == 112 then --PLA (MEXICO or MLS) 1st & 2nd Stage & Cup
   if daynight <= 14 and fine <= 17 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 18 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 17 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 18 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end

  if ctx.tournament_id == 57 or ctx.tournament_id == 60 or ctx.tournament_id == 92 or ctx.tournament_id == 95 then --Brasilerao & Primera Argentina & Copa do Brasil & Copa Argentina
   if daynight <= 14 and fine <= 17 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 18 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 17 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 18 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 53 then --PAS league (J-league or CSL)
   if daynight <= 14 and fine <= 16 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 17 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 16 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 17 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 54 then --Liga NOS
   if daynight <= 14 and fine <= 13 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 14 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 13 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 14 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 64 or ctx.tournament_id == 65 then --Chilean League 1st & 2nd stage
   if daynight <= 14 and fine <= 17 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 18 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 17 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 18 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 134 or ctx.tournament_id == 135 then -- World Cup
   if daynight <= 14 and fine <= 13 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 14 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 13 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 14 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
    
  if ctx.tournament_id == 138 or ctx.tournament_id == 139 then -- EURO
   if daynight <= 14 and fine <= 13 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 14 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 13 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 14 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
  if ctx.tournament_id == 145 then -- Copa America
   if daynight <= 14 and fine <= 17 then
          return { timeofday = 0, weather = 0 }
   elseif daynight <= 14 and fine >= 18 then
          return { timeofday = 0, weather = 1, weather_effects = 2 }  
   elseif daynight >= 15  and fine <= 17 then
          return { timeofday = 1, weather = 0 }
   elseif daynight >= 15  and fine >= 18 then
          return { timeofday = 1, weather = 1, weather_effects = 2 }  
   end
  end
  
end


function init(ctx)
    math.randomseed(os.time()) -- seed random generator
    ctx.register("set_conditions", set_conditions)
end

return { init = init }