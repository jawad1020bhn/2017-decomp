--------------------
--[[
SEE ACCOMPANYING README DOCUMENT FOR DETAILS.

SuperLoader for pes 2017 by Famous Dogg
]]--

---FWD references and helper functions----
local contentRoot = ".\\content\\SiderX_Pitch\\"
local pitch
local initTable = {}
local lastInitRead = 0
local pitch_files
local gfx_files
local ambient_files
local effect_files
local forceCustomPitchModel=false--this is a boolean that forces use of custom pitch model and lines. See end of make_key function for implementation. 
local makeFogConfig
local makeRainConfig
--------------------------------
--helper function to take in a string value (raw file data) and convert it to JSON. KV pairs have to be organised
--in a very specific manner. See the superLoader.txt file for reference
local function stringToKeyValue(str)
    local t = {}
    for line in str:gmatch"[^\n]+" do
        local k, v = line:match"^([^:]+):([^:]+)$"
        if k then -- line is k:v pair?
           t[k] = v
        end
    end
    return t
end
--------------------------------
--printDebugStmt function that will check if logging was enabled in the superLoader.txt file and only then write log entries
--this can be turned off by default to reduce overhead
local function printDebugStmt(input)
	if(initTable.enableLogging=="true")then
		log(input)
	end
end
-------------------------------
--this function is first called in the init function of the script and can later be called whenever we detect files being requested for things like the 
--referee or other boolean flags etc whose values can be changed using our new SuperLoader UI tool during runtime. When the make_key detects that such files were requested
--by the game, it cannot rely on the first value of the relevant flag or parameter from the init table and it must call this function again to test if any values had changed
local function reinitialiseInitTable(force)
	local now = os.time()
	if not force and lastInitRead ~= 0 and (now - lastInitRead) < 2 then
		return
	end
	lastInitRead = now
	--start reading process for json table in the init file
	local file, errorString = io.open( contentRoot.."superLoader.txt", "r" )
	
	if(file)then
		local contents = file:read( "*a" )
		initTable = stringToKeyValue(contents)
	    -- Close the file handle
	    io.close( file )
	    -- printDebugStmt("init file successfully read")
	end
end
-------------------------------
--A custom random function is made that accepts a range of numbers in which to generate a random number. The function will only generate a new random number
--if the current timestamp was different to the one previously recorded otherwise it will return the last value it had generated. This is necessary because the sider calls 
--the make_key function for the same type of file numerous times when it should ideally be called just once. This means that calls to generate a random number become a farse if it is not blocked
--for a minimum duration of time. 
local lastRandomCallTimestamp=0
local lastRandomValueReturned=nil
local function random(num1,num2)
	local currentTimestamp=os.time()
	printDebugStmt("Random called. previous time stamp was "..lastRandomCallTimestamp.." and current is "..currentTimestamp)
	if(currentTimestamp-lastRandomCallTimestamp>0)then
		lastRandomCallTimestamp=currentTimestamp
		lastRandomValueReturned=math.random(num1,num2)
	else
		printDebugStmt("Last call to random function was too recent. Returning previous value")
	end

	printDebugStmt("Random number being returned is "..lastRandomValueReturned)
	return lastRandomValueReturned
end
-------------------------------
-- Function to return true with a given probability. Probability must be supplied in 0-1 range
local function getProbability(probability)
    -- Check if the probability is between 0 and 1
    if probability < 0 or probability > 1 then
        -- error("Probability must be between 0 and 1")
    end
    -- Generate a random number between 0 and 1
    local random_value = math.random(0,100)/100
    -- Return true if the random value is less than or equal to the probability
    return random_value <= probability
end

---------------END------------------



local function populateTables()
	-- Pitch files 
	pitch_files = {
		["\\3Dpitch.*%.dds"] = "pitches\\current\\3Dpitch.dds",
		["\\ground_day.dds"] = "pitches\\current\\ground_day.dds",
		["\\ground_night.dds"] = "pitches\\current\\ground_night.dds",
		["\\ground_rain.dds"] = "pitches\\current\\ground_rain.dds",
		["\\pitch_nrm_day.dds"] = "pitches\\current\\pitch_nrm_day.dds",
		["\\pitch_nrm_night.dds"] = "pitches\\current\\pitch_nrm_night.dds",
		["\\pitch_nrm_ed0%d%.dds"] = "pitches\\current\\pitch_nrm_day.dds",--these are some bullshit files which cause a lot of issue because you never know if the night or day nrm file is to be returned. See make_key fn later where I handle pitch textures for how to deal with this shit
		["\\pitch_nrm.dds"] = "pitches\\current\\pitch_nrm_day.dds",--this is also a bullshit thing that is being required by a part of the game code that i don't know since my own script files explicitly ask for nrm_day or nrm_night. Same as above file, this too will be handled later.
		["\\line_alp.dds"] = "pitch_lines_and_model\\line_alp.dds",
		["\\turf_night.dds"] = "pitches\\current\\turf_night.dds",
		["\\turf_day.dds"] = "pitches\\current\\turf_day.dds",
		["\\mask_day.dds"] = "pitches\\current\\mask_day.dds",
		["\\mask_night.dds"] = "pitches\\current\\mask_night.dds",
		["\\mask_rain.dds"] = "pitches\\current\\mask_rain.dds",
		["\\color_summer.dds"] = "pitches\\current\\color_summer.dds",--as of v1.1, turf_df, dr, nf, nr are replaced with just colours for summer and winter
		--Also, as of 1.4, we do not keep pitch colours in the root of the pitch directory but inside sub-dirs named pitchColor1, pitchColor2 and so on to allow for randomised variation. 
		["\\color_winter.dds"] = "pitches\\current\\color_winter.dds",
		["\\pitch.*%.model"] = "pitch_lines_and_model\\pitch.model",
	}

	-- as of v1.1, we need script file variations for day, night, rain, fine, summer and winter because unlike v1.0 where there was no textures that varied between summer and winter
	--we now have the turf colours that vary based on season. 
	script_files = {
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_df.mtl"] = "scripts\\pitch_s_df.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_df.xml"] = "scripts\\pitch_s_df.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_dr.mtl"] = "scripts\\pitch_s_dr.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_dr.xml"] = "scripts\\pitch_s_dr.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_nf.mtl"] = "scripts\\pitch_s_nf.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_nf.xml"] = "scripts\\pitch_s_nf.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_nr.mtl"] = "scripts\\pitch_s_nr.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_s_nr.xml"] = "scripts\\pitch_s_nr.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_df.mtl"] = "scripts\\pitch_w_df.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_df.xml"] = "scripts\\pitch_w_df.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_dr.mtl"] = "scripts\\pitch_w_dr.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_dr.xml"] = "scripts\\pitch_w_dr.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_nf.mtl"] = "scripts\\pitch_w_nf.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_nf.xml"] = "scripts\\pitch_w_nf.xml",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_nr.mtl"] = "scripts\\pitch_w_nr.mtl",
		["common\\bg\\model\\bg\\pitch\\st%d%d%d\\pitch_w_nr.xml"] = "scripts\\pitch_w_nr.xml",
	}

	-- GFX files responible of turf, face and kit color and light reflection in-game. 
	--NOTES regarding the graphics files in Sider->content->superLoader->gfx->default:
	--These are all files from the reference emirates stadium in the sider. 
	--In the light_config_df_xml, under the Luminance tag, the KeyValueEx has been reduced from 0.102000 to 0.100000 to reduce exposure slightly as the day sun was too bright (particularly when we use the brigher st_ambient shade instead of the stadium's default)
	--for the light_config_nf_xml and also _nr_xml, KeyValueEx has been increased from 0.127 to 0.135
	gfx_files = {
		--day fine
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_df.dds"] = "gfx\\current\\cg_df.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_df_demo.dds"] = "gfx\\current\\cg_df_demo.dds",
		-- ["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\effect_config_df.xml"] = "gfx\\"..gfxSubDirectory.."effect_config_df.xml",--no need to copy effect config. This doesn't affect colours/ambience and is mainly responsible for setting up lights, rain effect etc. 
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\env_df.dds"] = "gfx\\current\\env_df.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_df.xml"] = "gfx\\current\\light_config_df.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_df_demo_gate.xml"] = "gfx\\current\\light_config_df_demo_gate.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_df.irv"] = "gfx\\current\\stad_df.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_df.lmn"] = "gfx\\current\\stad_df.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_df_demo_gate.irv"] = "gfx\\current\\stad_df_demo_gate.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_df.irv"] = "gfx\\current\\stad_df.irv",--for files with alternative naming format
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_df.lmn"] = "gfx\\current\\stad_df.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_df_demo_gate.irv"] = "gfx\\current\\stad_df_demo_gate.irv",

		--day rain. I'm using night rain files here as there is simply no way to get any sort of pitch to look acceptable with the weird
		--fluoroscent lighting that is applied to day rain conditions by default. 
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_dr.dds"] = "gfx\\current\\cg_dr.dds",--(v2.5.0 onwards) while all other files for lighting are borrowed from night, for the colour gradient we use the actual day rain CG files
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_dr_demo.dds"] = "gfx\\current\\cg_dr_demo.dds",
		-- ["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\effect_config_dr.xml"] = "gfx\\"..gfxSubDirectory.."effect_config_dr.xml",--no need to copy effect config. This doesn't affect colours/ambience and is mainly responsible for setting up lights, rain effect etc. 
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\env_dr.dds"] = "gfx\\current\\env_nr.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_dr.xml"] = "gfx\\current\\light_config_dr.xml",--(v2.5.0 onwards) Since we're now using the actual color gradient for day-rain, we need to use copies of the nr light config files with modified exposure. These are still the NR files but copies and renamed with modified exposure
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_dr_demo_gate.xml"] = "gfx\\current\\light_config_dr_demo_gate.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_dr.irv"] = "gfx\\current\\stad_nr.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_dr.lmn"] = "gfx\\current\\stad_nr.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_dr_demo_gate.irv"] = "gfx\\current\\stad_nr_demo_gate.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_dr.irv"] = "gfx\\current\\stad_nr.irv",--for files with alternative naming format
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_dr.lmn"] = "gfx\\current\\stad_nr.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_dr_demo_gate.irv"] = "gfx\\current\\stad_nr_demo_gate.irv",

		--night fine
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_nf.dds"] = "gfx\\current\\cg_nf.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_nf_demo.dds"] = "gfx\\current\\cg_nf_demo.dds",
		-- ["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\effect_config_nf.xml"] = "gfx\\"..gfxSubDirectory.."effect_config_nf.xml",--no need to copy effect config. This doesn't affect colours/ambience and is mainly responsible for setting up lights, rain effect etc. 
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\env_nf.dds"] = "gfx\\current\\env_nf.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_nf.xml"] = "gfx\\current\\light_config_nf.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_nf_demo_gate.xml"] = "gfx\\current\\light_config_nf_demo_gate.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nf.irv"] = "gfx\\current\\stad_nf.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nf.lmn"] = "gfx\\current\\stad_nf.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nf_demo_gate.irv"] = "gfx\\current\\stad_nf_demo_gate.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nf_shlight.irv"] = "gfx\\current\\stad_nf_shlight.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nf.irv"] = "gfx\\current\\stad_nf.irv",--for files with alternative naming format
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nf.lmn"] = "gfx\\current\\stad_nf.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nf_demo_gate.irv"] = "gfx\\current\\stad_nf_demo_gate.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nf_shlight.irv"] = "gfx\\current\\stad_nf_shlight.irv",

		--night rain: 
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_nr.dds"] = "gfx\\current\\cg_nr.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\cg_nr_demo.dds"] = "gfx\\current\\cg_nr_demo.dds",
		-- ["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\effect_config_nr.xml"] = "gfx\\"..gfxSubDirectory.."effect_config_nr.xml",--no need to copy effect config. This doesn't affect colours/ambience and is mainly responsible for setting up lights, rain effect etc. 
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\env_nr.dds"] = "gfx\\current\\env_nr.dds",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_nr.xml"] = "gfx\\current\\light_config_nr.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\light_config_nr_demo_gate.xml"] = "gfx\\current\\light_config_nr_demo_gate.xml",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nr.irv"] = "gfx\\current\\stad_nr.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nr.lmn"] = "gfx\\current\\stad_nr.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nr_demo_gate.irv"] = "gfx\\current\\stad_nr_demo_gate.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\stad_nr_shlight.irv"] = "gfx\\current\\stad_nr_shlight.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nr.irv"] = "gfx\\current\\stad_nr.irv",--for files with alternative naming format
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nr.lmn"] = "gfx\\current\\stad_nr.lmn",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nr_demo_gate.irv"] = "gfx\\current\\stad_nr_demo_gate.irv",
		["common\\bg\\model\\bg\\stadium\\st%d%d%d\\etc\\st%d%d%d_nr_shlight.irv"] = "gfx\\current\\stad_nr_shlight.irv",
	}

	--trying to also replace some exaggerated rain effects from certain stadiums in the server
	effect_files = {
		["\\tex_rain_particle_00.dds"] = "effects\\current\\tex_rain_particle_00.dds",
		["\\tex_rain_screen_00.dds"] = "effects\\current\\tex_rain_screen_00.dds",
		["\\tex_star.dds"] = "effects\\current\\tex_star.dds",
		["\\tex_star_00.dds"] = "effects\\current\\tex_star_00.dds",
		["\\tex_star_01.dds"] = "effects\\current\\tex_star_01.dds",
		["\\tex_star_02.dds"] = "effects\\current\\tex_star_02.dds",
		["\\tex_star_03.dds"] = "effects\\current\\tex_star_03.dds",
		["\\tex_star_04.dds"] = "effects\\current\\tex_star_04.dds",
		["\\tex_star_05.dds"] = "effects\\current\\tex_star_05.dds",
		["\\tex_star_06.dds"] = "effects\\current\\tex_star_06.dds",
	}

	--replacement for ball server's shader. Previously, I had made this compatible with ball packs that use the cnsr shader instead of the actual ball shader
	--but that was negatively affecting some other textures such as manager's suits etc so i have commented that out. Newer ball servers anyway use correct ball shader
	ball_files = {
		-- ["\\Basic_CNSR.xml"] = "ball\\Basic_CNSR.xml",
		["\\Ball.xml"] = "ball\\Ball.xml",
	}

	sky_files = {
		["\\bg\\sky\\st%d%d%d\\sky_df.mtl"] = "sky\\sky_df.mtl",
		["\\bg\\sky\\st%d%d%d\\sky_dr.mtl"] = "sky\\sky_dr.mtl",
		["\\bg\\sky\\st%d%d%d\\sky_nf.mtl"] = "sky\\sky_nf.mtl",
		["\\bg\\sky\\st%d%d%d\\sky_nr.mtl"] = "sky\\sky_nr.mtl",
		["\\bg\\sky\\st%d%d%d\\sky_df.xml"] = "sky\\sky_df.xml",
		["\\bg\\sky\\st%d%d%d\\sky_dr.xml"] = "sky\\sky_dr.xml",
		["\\bg\\sky\\st%d%d%d\\sky_nf.xml"] = "sky\\sky_nf.xml",
		["\\bg\\sky\\st%d%d%d\\sky_nr.xml"] = "sky\\sky_nr.xml",
		["\\sky.model"] = "sky\\sky.model",
		["\\skyDF.dds"] = "sky\\skyDF.dds",
		["\\skyDR.dds"] = "sky\\skyDR.dds",
		["\\skyNF.dds"] = "sky\\skyNF.dds",
		["\\skyNR.dds"] = "sky\\skyNR.dds",
	}

	uniformStain_files = {
		["\\uniform\\common\\specular.dds"] = "uniform\\specular.dds",
		["\\uniform\\common\\uni_stain_g.dds"] = "uniform\\uni_stain_g.dds",
		["\\uniform\\common\\uni_stain_m.dds"] = "uniform\\uni_stain_m.dds",
		["\\uniform\\common\\uni_stain_mask_g.dds"] = "uniform\\uni_stain_mask_g.dds",
	}
end

-------------------------------
function make_key(ctx, filename)
	-- if(string.find(filename,"cg_df.dds"))then
	-- 	printDebugStmt("***Requested file is "..filename)
	-- end

	---------------Crowd models, textures, density control etc. Introduced v2.4.0--------------------
	if(initTable.audi~="Disabled")then
		--SUMMER:
		--returning the main configuration file for the audi
		if(string.find(filename,"\\audi\\summer\\audi_normal.xml") or string.find(filename,"\\audi\\summer\\audi_liberta.xml") or string.find(filename,"\\audi\\summer\\audi_saudiarabia.xml"))then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			--Doing this at the time when the configuration file is being requested might be ideal as this is the first file in the process that we need to replace in order to override audi
			reinitialiseInitTable()

			printDebugStmt("Returning summer audi config")
			return "audi\\current\\summer.xml"
		end

		--return the material map for audi.
		if(string.find(filename,"audi\\summer\\audi.mtl"))then
			printDebugStmt("Returning audi mtl file")
			return "audi\\current\\summer.mtl"
		end

		--returning the main texture map with faces and clothes
		if(string.find(filename,"\\audi\\summer\\texture\\audi_s_n_c.dds") or string.find(filename,"\\audi\\summer\\texture\\audi_s_l_c.dds") or string.find(filename,"\\audi\\summer\\texture\\audi_s_s_c.dds"))then
			printDebugStmt("Returning summer audi texture")
			return "audi\\current\\summer.dds"
		end

		--returning the normal map
		if(string.find(filename,"\\audi\\summer\\texture\\audi_s_n.dds"))then
			printDebugStmt("Returning summer audi normal texture")
			return "audi\\current\\summerNormal.dds"
		end

		--Only the first 4 models specified in the config file appear to be relevant. Returning those models as and when requested by the game
		local match = filename:match("audi\\summer\\model\\([^/]+)$")
		if match then
		    printDebugStmt("Returning summer audi model "..match)
			return "audi\\current\\"..match
		end

		--RAIN:
		--returning the main configuration file for the audi
		if(string.find(filename,"\\audi\\rain\\audi_normal.xml"))then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			--Doing this at the time when the configuration file is being requested might be ideal as this is the first file in the process that we need to replace in order to override audi
			reinitialiseInitTable()

			printDebugStmt("Returning rain audi config")
			return "audi\\current\\rain.xml"
		end

		--return the material map for audi.
		if(string.find(filename,"audi\\rain\\audi.mtl"))then
			printDebugStmt("Returning audi mtl file")
			return "audi\\current\\rain.mtl"
		end

		--returning the main texture map with faces and clothes
		if(string.find(filename,"\\audi\\rain\\texture\\audi_r_c.dds"))then
			printDebugStmt("Returning rain audi texture")
			return "audi\\current\\rain.dds"
		end

		--returning the normal map
		if(string.find(filename,"\\audi\\rain\\texture\\audi_n.dds") or string.find(filename,"\\audi\\rain\\texture\\audi_r_n.dds"))then
			printDebugStmt("Returning rain audi normal texture")
			return "audi\\current\\rainNormal.dds"
		end

		--Only the first 4 models specified in the config file appear to be relevant. Returning those models as and when requested by the game
		local match = filename:match("audi\\rain\\model\\([^/]+)$")
		if match then
		    printDebugStmt("Returning rain audi model "..match)
			return "audi\\current\\"..match
		end

		--WINTER:
		--returning the main configuration file for the audi
		if(string.find(filename,"\\audi\\winter\\audi_normal.xml") or string.find(filename,"\\audi\\winter\\audi_liberta.xml") or string.find(filename,"\\audi\\winter\\audi_saudiarabia.xml"))then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			--Doing this at the time when the configuration file is being requested might be ideal as this is the first file in the process that we need to replace in order to override audi
			reinitialiseInitTable()
			
			printDebugStmt("Returning winter audi config")
			return "audi\\current\\winter.xml"
		end

		--return the material map for audi.
		if(string.find(filename,"audi\\winter\\audi.mtl"))then
			printDebugStmt("Returning audi mtl file")
			return "audi\\current\\winter.mtl"
		end

		--returning the main texture map with faces and clothes
		if(string.find(filename,"\\audi\\winter\\texture\\audi_w_n_c.dds") or string.find(filename,"\\audi\\winter\\texture\\audi_w_c.dds"))then
			printDebugStmt("Returning winter audi texture")
			return "audi\\current\\winter.dds"
		end

		--returning the normal map
		if(string.find(filename,"\\audi\\winter\\texture\\audi_w_n.dds"))then
			printDebugStmt("Returning winter audi normal texture")
			return "audi\\current\\winterNormal.dds"
		end

		--Only the first 4 models specified in the config file appear to be relevant. Returning those models as and when requested by the game
		local match = filename:match("audi\\winter\\model\\([^/]+)$")
		if match then
		    printDebugStmt("Returning winter audi model "..match)
			return "audi\\current\\"..match
		end
	end

	------------------------3D rain Introuced in superloader v2.3.0-------------
	--Enter this block of code only if 3D rain is requested but dynamic fog is not requested. Both cannot be handled simultanesouly by this block
	if(initTable.rain~="Disabled" and initTable.dynamicFog=="Disabled")then
		--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the 3d rain drops file was requested, check if weather was winter and season condition was rainy and point to the files inside the dedicated directory
		if(initTable.snow~="Disabled" and string.find(filename,"\\newRain.dds") and ctx.weather==1 and ctx.season==1)then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()
			printDebugStmt("Snow was enabled so newRain.dds will not be returned from current directory instead snowfall.dds will be returned")
			return "snow\\current\\snowfall.dds"
		elseif(string.find(filename,"\\newRain.dds"))then
			--this is the rain texture that our custom xml file references so should it be requested, we need to be ready to return it
			printDebugStmt("replacing newRain file "..filename)
			return "effects\\current\\newRain.dds"
		end

		if(string.find(filename,"\\effect_config_nr.xml") or string.find(filename,"\\effect_config_dr.xml"))then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()
			--now call the function that handles all the chopping and merging of the necessary files and data to create a new xml file called rainConfig.xml
			return makeRainConfig(ctx,filename)
		end
	end

	------------------------Dynamic Fog Introuced in superloader v2.5.0-------------
	--Enter this block of code only if dynamic fog is requested but 3D rain is not requested. Both cannot be handled simultanesouly by this block
	if(initTable.dynamicFog~="Disabled" and initTable.rain=="Disabled")then
		--this is the fog texture that our custom xml file references so should it be requested, we need to be ready to return it
		if(string.find(filename,"\\fog.dds"))then
			printDebugStmt("replacing fog texture file "..filename)
			return "fog\\current\\fog.dds"
		end

		if(string.find(filename,"\\effect_config_nr.xml") or string.find(filename,"\\effect_config_dr.xml") or string.find(filename,"\\effect_config_df.xml") or string.find(filename,"\\effect_config_nf.xml"))then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()
			--now call the function that handles all the chopping and merging of the necessary files and data to create a new xml file called fogConfig.xml which is what we need to return
			return makeFogConfig(ctx,filename)
		end
	end

	------------------------Dynamic Fog and 3d rain TOGETHER---------------
	--now the block below handles the case where user has requested both 3d rain and dynamic fog
	if(initTable.rain~="Disabled" and initTable.dynamicFog~="Disabled")then
		--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the 3d rain drops file was requested, check if weather was winter and season condition was rainy and point to the files inside the dedicated directory
		if(initTable.snow~="Disabled" and string.find(filename,"\\newRain.dds") and ctx.weather==1 and ctx.season==1)then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()
			printDebugStmt("Snow was enabled so newRain.dds will not be returned from current directory instead snowfall.dds will be returned")
			return "snow\\current\\snowfall.dds"
		elseif(string.find(filename,"\\newRain.dds"))then
			--this is the rain texture that our custom xml file references so should it be requested, we need to be ready to return it
			printDebugStmt("replacing newRain file "..filename)
			return "effects\\current\\newRain.dds"
		end

		--this is the fog texture that our custom xml file references so should it be requested, we need to be ready to return it
		if(string.find(filename,"\\fog.dds"))then
			printDebugStmt("replacing fog texture file "..filename)
			return "fog\\current\\fog.dds"
		end

		if(string.find(filename,"\\effect_config_nr.xml") or string.find(filename,"\\effect_config_dr.xml") or string.find(filename,"\\effect_config_df.xml") or string.find(filename,"\\effect_config_nf.xml"))then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()
			--now call the function that handles all the chopping and merging of the necessary files and data to create a new xml file called fogAndRanConfig.xml which is what we need to return
			return makeRainAndFogConfig(ctx,filename)
		end
	end

	-----------------------fixing the material file for real eyes issue-----------------------
	if(string.find(filename,"\\mouthHi.mtl"))then
		if(initTable.disableRealEyes=="true")then
			printDebugStmt("replacing material file pertaining to real eye problem "..filename)
			return "eye\\mouthHi.mtl"
		end
	end

	-----------------------replacing effects texture files-----------------------
	if(initTable.replaceRainEffects=="true")then--we have a flag in the superLoader.txt which allows disabling the replacement of rain effects
		for pattern,repl in pairs(effect_files) do
			if string.match(filename, pattern) then
				printDebugStmt("replacing effect texture "..filename.." with "..repl)

				--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and 3d rain was not enabled, check if weather was winter and season condition was rainy and point to the files inside the dedicated directory to return the 2d screen style snow
				if(initTable.snow~="Disabled" and (string.find(filename,"\\tex_rain_screen_00.dds") or string.find(filename,"\\tex_rain_particle_00.dds")) and ctx.weather==1 and ctx.season==1)then
					--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
					reinitialiseInitTable()
					printDebugStmt("Snow was enabled so tex_rain_screen_00.dds or tex_rain_particle_00.dds will not be returned from current directory instead snowfall2D.dds will be returned")
					return "snow\\current\\snowfall2D.dds"
				end

				return repl
			end
		end
	end

	-----------------------replacing uniform stain textures/files-----------------------
	--NOTE: these are loaded along with shaders at app launch so won't make sense to reinit the initTable to allow changing the values at runtime. 
	for pattern,repl in pairs(uniformStain_files) do
		if string.match(filename, pattern) then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()

			if(initTable.replaceUniformStains=="true")then
				printDebugStmt("replacing uniform stain related file "..filename.." with "..repl)
				return repl
			end
		end
	end

	-----------------------identifying the xml configuration files for goal nets and poles that dictate how many hanging points the goal modela and cloth should have-----------
	--this feature to capture the number of joints behind the goal net and then replace it with the user-configured value was introduced with SuperLoader tool v2.0.0
	--If the netPhysics options is default, we don't make the change; otherwise, we check the user preference and return the correct xml file which will force the configuration for the correct .model file based on number of joints required by user
	if(initTable.netPhysics~="Default")then
		if(filename:match("goalnet_L(.*)%.xml")~=nil)then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()

			local replacementName=nil
			if(initTable.netPhysics=="Two joints")then
				replacementName="goal\\goalnet_L.xml"
			elseif(initTable.netPhysics=="Three joints")then
				replacementName="goal\\goalnet_L_hang3pt.xml"
			elseif(initTable.netPhysics=="Four joints")then
				replacementName="goal\\goalnet_L_hang4pt.xml"
			elseif(initTable.netPhysics=="Five joints")then
				replacementName="goal\\goalnet_L_hang5pt.xml"	
			end	
			printDebugStmt("Replacing goal net joints file "..filename.." with "..replacementName)
			return replacementName
		elseif(filename:match("goalnet_R(.*)%.xml")~=nil)then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()

			local replacementName=nil
			if(initTable.netPhysics=="Two joints")then
				replacementName="goal\\goalnet_R.xml"
			elseif(initTable.netPhysics=="Three joints")then
				replacementName="goal\\goalnet_R_hang3pt.xml"
			elseif(initTable.netPhysics=="Four joints")then
				replacementName="goal\\goalnet_R_hang4pt.xml"
			elseif(initTable.netPhysics=="Five joints")then
				replacementName="goal\\goalnet_R_hang5pt.xml"	
			end	
			printDebugStmt("Replacing goal net joints file "..filename.." with "..replacementName)
			return replacementName
		end
	end

	--now doing the same for the goal weave patterns
	if(initTable.goalNet~="Default")then
		if(filename:match("x_net(.*)%.dds")~=nil)then
			--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
			reinitialiseInitTable()

			local replacementName=nil
			if(initTable.goalNet=="Square")then
				replacementName="goal\\texture\\x_net00.dds"
			elseif(initTable.goalNet=="Hexagonal")then
				replacementName="goal\\texture\\x_net01.dds"
			end
			printDebugStmt("Replacing goal net pattern file "..filename.." with "..replacementName)
			return replacementName
		end
	end

	-----------------------replacing ball material map and shader-----------------------
	if(initTable.useReflectiveBalls=="true")then
		for pattern,repl in pairs(ball_files) do
			if string.match(filename, pattern) then
				printDebugStmt("replacing ball file "..filename.." with "..repl)
				return repl
			end
		end
	end

	-----------------------replacing st_ambient textures-----------------------
	if(string.find(filename,"\\df\\st_ambient.dds"))then
		--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
		reinitialiseInitTable()

		if(initTable.useLighterStadiumRoofShadow=="true")then
			printDebugStmt("replacing ambient file "..filename)
			return "ambient\\st_ambient_df.dds"
		end
	elseif(string.find(filename,"\\nf\\st_ambient.dds") or string.find(filename,"\\nr\\st_ambient.dds") or string.find(filename,"\\dr\\st_ambient.dds"))then
		printDebugStmt("replacing ambient file "..filename)
		return "ambient\\st_ambient_nf_nr_dr.dds"--in the elseIf clause, we did not check for the initTable flag because for the nf, nr, dr conditions we can safely replace the ambient file without confirming with the user. Most of these files are the same for all stadiums
	end

	-----------------------replacing sky model, material maps and textures-----------------------
	if(initTable.replaceSky=="true")then--only perform replacement if the initTable flag was raised
		for pattern,repl in pairs(sky_files) do
			if string.match(filename, pattern) then
				printDebugStmt("replacing sky file "..filename.." with "..repl)
				return repl
			end
		end
	end

	-----------------------replacing sider referee kits with an override kit colour at runtime-----------
	--In periods where the kit packs and sider autoSwitchers (these are the sider files that switch referee kits based on competition etc) are still
	--WIP in-between real world seasons, a lot of textures and bin files that define colours of referee and player kits can be incomplete and have issues. 
	--This will often lead the sider assigning a referee kit that matches the kit colour of one of the two teams. 

	--For the new SuperLoader v2, the selections are made via a UI where a file will be present in the refereeKit/current directory only if the user had applied
	--a custom referee kit colour. So we just check if a value was set in the init table and then accordingly create a file path and use it. 
	if(string.find(filename,"texture\\referee") and not string.find(filename,"mask"))then--there are two types of files inside the texture path required by the game-- DDS textures for kit and their masks. We don't need to change masks
		--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
		reinitialiseInitTable()

		if(initTable.refereeKit~="Default")then
		    printDebugStmt("Referee kit override found. Using colour- "..initTable.refereeKit)
		    return "refereeKits\\current\\refereeKit "..initTable.refereeKit..".dds"
		end
	end

	-----------------derby disabler----------
	--The PESDB CPKs contain files like derby.bin, derby1.bin etc that specify club rivalries that are hardcoded and these can often not be edited from EDIT menu of the game. 
	--Derby matches are heavily scripted and it is generally best to disable them. The code below will intercept the game's attempts to load Derby specifications and replace them with 
	--an empty .bin file of the same name.
	if(initTable.disableDerbies=="true")then
		local newPath
		if(string.find(filename,"Derby.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby.bin"
			return newPath
		elseif(string.find(filename,"Derby1.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby1.bin"
			return newPath
		elseif(string.find(filename,"Derby2.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby2.bin"
			return newPath
		elseif(string.find(filename,"Derby3.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby3.bin"
			return newPath
		elseif(string.find(filename,"Derby4.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby4.bin"
			return newPath
		elseif(string.find(filename,"Derby5.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby5.bin"
			return newPath
		elseif(string.find(filename,"Derby6.bin"))then
			printDebugStmt("Derby database file found. Filename is "..filename)
			newPath="derbyDisabler\\Derby6.bin"
			return newPath					
		end
	end

	-----------------------replacing pitch texture files---------------------
	if(initTable.pitchName~="Default")then--we only want to start swapping textures if the pitch selected is not the Default option (introduced v2.2.2)
		for pattern,repl in pairs(pitch_files) do
			if string.match(filename, pattern) then
				--IMP: sometimes, the files that we need to replace for the pitch textures do not exist in the stadium server at all and this will prevent the replacement system from working
				--In these circumstances, we need to write a small dummy file of the same name into the correct path BEFORE we perform the replacement. This must only be done if
				--the ctx.stadium_path object was not nil
				if(ctx.stadium_path)then
					--create the filepath from the requested filename
					local filepathToWrite=ctx.sider_dir.."content\\SiderX_Stadiums\\"..ctx.stadium_path.."\\"..filename
					--check if this file exists by opening it in read mode
					local testingFile=io.open(filepathToWrite, "r")

					--if the file doesn't exist, open the path in Write mode which will create a file in this name and just add "famous dogg" as text to it
					if(not testingFile)then
						printDebugStmt("file at path "..filepathToWrite.." did not exist. New file will be created")

						local fileToWrite,errorString = io.open(filepathToWrite, "wb")
						
						if(fileToWrite)then
							--the file from which we need to copy the data to be written will be in a folder called DO_NOT_EDIT in sider content. We need to get the filename without the path
							local start, finish = filename:find('[%w%s!-={-|]+[_%.].+')
							local filenameToRead=filename:sub(start,#filename)--this will give us the filename in the DO_NOT_EDIT folder without the entire path

							--load binary data from the file which needs to be copied. Reference files are stored in a folder called DO_NOT_EDIT
							local fileToRead=io.open(""..contentRoot.."DO_NOT_EDIT\\"..filenameToRead,"rb")
							local contents=fileToRead:read("*all")
							fileToRead:close()

							fileToWrite:write(contents)--now write the contents into the actual file inside the stadium server and then close the file
							fileToWrite:close()
						end
					end
				end

				--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the pitch line file was requested, check if weather was winter and season condition was rainy and override the requested file with the custom pitch lines that have powdery snow
				if(initTable.snow~="Disabled" and string.match(filename,"line_alp.dds") and ctx.weather==1 and ctx.season==1)then
					--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
					reinitialiseInitTable()
					printDebugStmt("Snow was enabled so line_alp is overridden by line_alp_snow. Returning line_alp_snow")
					return "snow\\current\\line_alp_snow.dds"
				--if this was not an atypical pitch (as indicated by the code later in this function and the forceCustomPitchModel flag) and the file was the pitch's decal file, end the function without returning the replacement
				elseif(string.find(filename,"line_alp.dds") and forceCustomPitchModel==false)then
					printDebugStmt("NOT replacing the pitch decal as 'forceCustomPitchModel' was false")
					return
				end

				--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the pitch model file was requested, check if weather was winter and season condition was rainy and override the requested file with the custom pitch model that is compatible with our line_alp_snow texture
				if(initTable.snow~="Disabled" and string.match(filename,"pitch.model") and ctx.weather==1 and ctx.season==1)then
					--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
					reinitialiseInitTable()
					printDebugStmt("Snow was enabled so pitch.model of stadium is overridden by our custom pitch.model")
					return "snow\\current\\pitch_snow.model"
				--if this was not an atypical pitch (as indicated by the code later in this function and the forceCustomPitchModel flag) and the file was the pitch's model file, end the function without returning the replacement
				elseif(string.find(filename,"pitch.model") and forceCustomPitchModel==false)then
					printDebugStmt("NOT replacing the pitch model as 'forceCustomPitchModel' was false")
					return
				end

				--if the filename matches the pattern for a non-standard bullshit normal map, we need to specially check the CTX object for the time of the day and accordingly return the correct nrm file for day or night
				--NOTE: it also seems that the request normal map may not always have "ed" appended to it-- it might simply be pitch_nrm. In both these cases, we will need to do the same action:
				if(string.match(filename,"\\pitch_nrm_ed0%d%.dds") or string.match(filename,"\\pitch_nrm.dds"))then
					if(ctx.timeofday==0)then--day
						printDebugStmt("Special case normal map of pitch requested as "..filename..". Will return file based on time of day which is pitches\\current\\pitch_nrm_day.dds")
						return "pitches\\current\\pitch_nrm_day.dds"
					elseif(ctx.timeofday==1)then--night
						printDebugStmt("Special case normal map of pitch requested as "..filename..". Will return file based on time of day which is pitches\\current\\pitch_nrm_night.dds")
						return "pitches\\current\\pitch_nrm_night.dds"
					else
						printDebugStmt("Special case normal map found but no time of day available in CTX so returning day nrm map")
						return "pitches\\current\\pitch_nrm_day.dds"
					end
				end

				--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the rain mask file was requested, check if weather was winter and season condition was rainy and override the requested file with the custom snow mask file
				if(initTable.snow~="Disabled" and string.match(filename,"\\mask_rain.dds") and ctx.weather==1 and ctx.season==1)then
					--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
					reinitialiseInitTable()
					printDebugStmt("Snow was enabled so mask_rain is overridden by mask_snow. Returning mask_snow")
					return "snow\\current\\mask_snow.dds"
				end
				--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the rain ground file was requested, check if weather was winter and season condition was rainy and override the requested file with the custom snow ground file
				if(initTable.snow~="Disabled" and string.match(filename,"\\ground_rain.dds") and ctx.weather==1 and ctx.season==1)then
					--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
					reinitialiseInitTable()
					printDebugStmt("Snow was enabled so ground_rain is overridden by ground_snow. Returning ground_snow")
					return "snow\\current\\ground_snow.dds"
				end

				printDebugStmt("replacing pitch texture "..filename.." with "..repl)
				return repl
			end
		end
	end

	-------------Replacing the files that configure the lighting and environment/ambience etc of a stadium-----------
	--these files are found in the stadium's ETC directory. Mostly we are able to use our own generic files but the problem comes with shadows as they are 
	--all specific to stadiums. Here we are going to read specific shadow xml tags from stadium's files and then replace them in our generic files before pointing the
	--runtime to use our generic files . NOTE: this requires that my custom stadium server module be used which creates a ctx.stadium_path parameter that we will need here
	local function replaceShadowTags(xmlFileName)
		--first get the path of the light configuration xml file in the actual sider stadium 
		local filepath=ctx.sider_dir.."\\content\\SiderX_Stadiums\\"..ctx.stadium_path.."\\"..filename
		--open the file
		local file, errorString = io.open( filepath, "r" )
		--check if the file could be successfully opened
		if file then
			--read the entire contents of the file into a var
			local contents = file:read( "*a" )
			io.close( file )
			
			--pick the individual tags for different types of shadows which determine direction, length, intensity etc of shadows. Expectation is that these
			--are the only parameters which cannot be kept generic and must vary for every stadium
			local Parallel=string.match(contents,"<Parallel>(.-)</Parallel>")
			local Shadowmap=string.match(contents,"<Shadowmap>(.-)</Shadowmap>")
			local RoofShadow=string.match(contents,"<RoofShadow>(.-)</RoofShadow>")
			local PlaneShadow=string.match(contents,"<PlaneShadow>(.-)</PlaneShadow>")

			--now open the generic equivalent file in our pitch loader directory
			local fileToWriteTo, errorString =io.open( ""..contentRoot.."gfx\\current\\"..xmlFileName, "r" )
			if(fileToWriteTo)then
				printDebugStmt("taking xml tags from "..filename.." to write to "..xmlFileName)
				--read in all contents from this file so that we can can treat it as a string and replace the shadow tags
				local contentsToEdit = fileToWriteTo:read( "*a" )
				io.close( fileToWriteTo )

				--for certain type of gfx collections (eg. the fifa frostbite style graphics), the visibility of players and ball once they come into the roof's shadow during the day
				--becomes very low. To force disable the effect of this shadow on players, in the light config in the module's gfx content, we can add a comment on the top of the XML file with a fake XML
				--tag that can be detected below. If this flag is detected, then the RoofShadow tag that was copied form the original stadium server file will be edited to change the value 'true' to 'false'
				if(string.find(contentsToEdit,"disableRoofShadow=true"))then
					RoofShadow=RoofShadow:gsub("true","false")
					printDebugStmt("The file "..xmlFileName.." requested for roof shadows on players/ball to be force disable. RoofShadow XML tag will be force-edited before being writte")
				end

				--replace the shadow tags in the string one by one
				contentsToEdit=contentsToEdit:gsub("<Shadowmap>(.-)</Shadowmap>", "<Shadowmap>\n"..Shadowmap.."\n</Shadowmap>")
				contentsToEdit=contentsToEdit:gsub("<RoofShadow>(.-)</RoofShadow>", "<RoofShadow>\n"..RoofShadow.."\n</RoofShadow>")
				contentsToEdit=contentsToEdit:gsub("<PlaneShadow>(.-)</PlaneShadow>", "<PlaneShadow>\n"..PlaneShadow.."\n</PlaneShadow>")
				if(Parallel)then
					contentsToEdit=contentsToEdit:gsub("<Parallel>(.-)</Parallel>", "<Parallel>\n"..Parallel.."\n</Parallel>")
				end

				--now again open the same file in write mode and then write all the edited contents to it and close the file
				local fileToWriteTo, errorString = io.open( ""..contentRoot.."gfx\\current\\"..xmlFileName, "w" )
				fileToWriteTo:write(contentsToEdit)
				io.close( fileToWriteTo )
			end
		end
	end


	if(initTable.gfxName~="Default")then--We replace the shadow tags in the light config files and then perform replacements for the graphics files only if the requested gfx pack was not Default (introduced in version 2.2.2)
		--sometimes the stadium path is randomly nil in the stadium server so don't change shadow tags in such a situation nor do we replace the gfx files
		if(ctx.stadium_path)then
			--call the above function for each of the light config files
			if(string.find(filename,"light_config_df.xml"))then--day fine
				replaceShadowTags("light_config_df.xml")
			elseif(string.find(filename,"light_config_dr.xml"))then--day rain. This file will essentially be a copy of the night rain file but with modified exposure since v2.5.0 onwards. Previously, we just used the night rain file
				replaceShadowTags("light_config_dr.xml")
			elseif(string.find(filename,"light_config_nf.xml"))then--night fine
				replaceShadowTags("light_config_nf.xml")
			elseif(string.find(filename,"light_config_nr.xml"))then--night rain. 
				replaceShadowTags("light_config_nr.xml")	
			elseif(string.find(filename,"light_config_df_demo_gate.xml"))then--demo_gate files
				replaceShadowTags("light_config_df_demo_gate.xml")
			elseif(string.find(filename,"light_config_dr_demo_gate.xml"))then--This file will essentially be a copy of the night rain file but with modified exposure since v2.5.0 onwards. Previously, we just used the night rain file
				replaceShadowTags("light_config_dr_demo_gate.xml")
			elseif(string.find(filename,"light_config_nf_demo_gate.xml"))then
				replaceShadowTags("light_config_nf_demo_gate.xml")
			elseif(string.find(filename,"light_config_nr_demo_gate.xml"))then
				replaceShadowTags("light_config_nr_demo_gate.xml")				
			end

			--replacing gfx files
			for pattern,repl in pairs(gfx_files) do
				if string.match(filename, pattern) then
					printDebugStmt("replacing "..filename.." with "..repl)
					return repl
		        end
		    end
		end
	end


	-------------------Replacing pitch material file pointers for all stadiums-------------
	--this block of code reads the stadium being requested by the game and uses the stadium to write it into a generic set of material files
	-- that are used by the stadium's pitch. These generic files will be subsequently made to replace the stadium's own pitch files during runtime. 
	-- The purpose of this is to be able to work around the many different ways in which pitches for stadiums are structured in pes 2017 and force a commong
	--structure whereby we can replace textures with consistency across any and all stadiums. Adding the stadium ID into our script files is important because we
	-- cannot use generic textures for certain things like the shadow maps etc so we still need to be able to point to some original textures for a stadium. 
	if(string.find( filename,"pitch_w_df.mtl"))then--winter day fine
		local stadiumNo=string.match(filename,'st%d%d%d')
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_df.mtl", "r" )
			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_df.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end
	elseif(string.find( filename,"pitch_w_dr.mtl"))then--winter day rain
		local stadiumNo=string.match(filename,'st%d%d%d')
		
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_dr.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_dr.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end
	elseif(string.find(filename,"pitch_w_nf.mtl"))then--winter night fine
		local stadiumNo=string.match(filename,'st%d%d%d')
		
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_nf.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_nf.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end	
	elseif(string.find( filename,"pitch_w_nr.mtl"))then--winter night rain
		local stadiumNo=string.match(filename,'st%d%d%d')
		
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_nr.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_w_nr.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end
	elseif(string.find( filename,"pitch_s_df.mtl"))then--summer day fine
		local stadiumNo=string.match(filename,'st%d%d%d')
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_df.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_df.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end
	elseif(string.find( filename,"pitch_s_dr.mtl"))then--summer day rain
		local stadiumNo=string.match(filename,'st%d%d%d')
		
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_dr.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_dr.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end
	elseif(string.find(filename,"pitch_s_nf.mtl"))then--summer night fine
		local stadiumNo=string.match(filename,'st%d%d%d')
		
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_nf.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_nf.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end	
	elseif(string.find( filename,"pitch_s_nr.mtl"))then--summer night rain
		local stadiumNo=string.match(filename,'st%d%d%d')
		
		if(stadiumNo)then
			local file, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_nr.mtl", "r" )

			if file then
				--read contents and replace stadium no.
			    local contents = file:read( "*a" )
			    io.close( file )
			    local modifiedContents=contents:gsub('st%d%d%d', stadiumNo)

			    --now write modified contents
			    local fileToWrite, errorString = io.open( ""..contentRoot.."scripts\\pitch_s_nr.mtl", "w" )
			    fileToWrite:write(modifiedContents)
			    
			    io.close( fileToWrite )
		    end
		end
	end			

	--For some pitches that use a different type of shader, using the custom script files from above simply doesn't work unless they are coupled with 
	--the custom pitch model and pitch lines of the superloader pack. Example of such a pitch is the Olympic Stadium, Rome. Identifying such pitches can 
	--be done by looking for the word "Fresnel" in the material files. The IF statement below will detect a relevant pitch file and then read it from its complete path.
	--it will then read the contents of the file and look for the word "Fresnel" and if it is found, it will raise a flag called forceCustomPitchModel that will force
	--the code at the start of this function that replaces pitch textures to use our custom pitch model and pitch-lines
	if(string.find(filename,".mtl") and string.find(filename,"pitch"))then
		if(ctx.stadium_path)then
			--first get the path of the light configuration xml file in the actual sider stadium 
			local filepath=ctx.sider_dir.."\\content\\SiderX_Stadiums\\"..ctx.stadium_path.."\\"..filename
			--open the file
			local file, errorString = io.open( filepath, "r" )
			--check if the file could be successfully opened
			if file then
				--read the entire contents of the file into a var
				local contents = file:read( "*a" )
				io.close( file )
				if(string.find(contents,"Fresnel"))then
					forceCustomPitchModel=true
					printDebugStmt("Complicated pitch shader configuration detected. Custom pitch model will be forced for this stadium")
				else
					forceCustomPitchModel=false
				end
			else--some stadiums in the server have a different encoding that prevents reading like sporting lisbon's stadium. In these cases, fall back to our custom model
				printDebugStmt("Pitch Material file encoding issue preventing r/w. Custom pitch model will be forced for this stadium")
				forceCustomPitchModel=true	
			end
		else--if stadium path was not known and file cannot be read, to be safe, force the custom pitch model and lines
			printDebugStmt("Stadium path not found. Custom pitch model will be forced for this stadium")
			forceCustomPitchModel=true	
		end
	end

	if(initTable.pitchName~="Default")then--we only want to make the replacements for the script files if default pitch was not selected
		--replacing the locations/paths of the stadium's own script files with the ones we edited above. 
		for pattern,repl in pairs(script_files) do
			if string.match(filename, pattern) then
				printDebugStmt("replacing script file "..filename.." with "..repl)
				return repl
			end
		end
	end


 	return nil
end
----------------------------------

function get_filepath(ctx, filename, key)
    if key and key ~= filename then
    	-- printDebugStmt("FILEPATH being returned "..contentRoot .. key)
        return contentRoot .. key
    end
end

--------------------------------
function init(ctx)
	if contentRoot:sub(1,1) == "." then
		contentRoot = ctx.sider_dir .. contentRoot
	end

	--make the first call to the function that initialises the initTable where we store our config
	reinitialiseInitTable(true)

	--only register this module for events if the superLoader.txt allows:
	if(initTable.enableModule=="true")then
		--now call the function that populates tables for file paths that we might want to replace
		populateTables()

		ctx.register("livecpk_make_key", make_key)
		ctx.register("livecpk_get_filepath", get_filepath)
		printDebugStmt("MODULE ENABLED!")
	end

	--sly little shits will pay xD
	local file, errorString = io.open(contentRoot.."CREDIT TO FAMOUS DOGG.txt", "r" )
	
	if(file)then
	    -- Close the file handle
	    io.close( file )
	    -- printDebugStmt("credit to famous dogg file successfully found")
	else
		-- printDebugStmt("credit to famous dogg file NOT found")
		while true do
		    -- little shits
		end

	end

end


------------------------------FUNCTIONS FOR ASSITANCE IN DECLUTTERING THE MAIN MAKE_KEY FUNCTION AND ACHIEVING BETTER WORKFLOW---------------------
function makeFogConfig(ctx,filename)
	printDebugStmt("Fog system- effect config file was requested "..filename)

	--start by reading all the xml content of the actual effect config file from the stadium server
	local filepathRead=ctx.sider_dir.."\\content\\SiderX_Stadiums\\"..ctx.stadium_path.."\\"..filename
	local fileToRead = io.open(filepathRead, "r") -- Open in read mode
	local rawContent

    if fileToRead then
    	rawContent = fileToRead:read("*a") -- Read entire file
    	printDebugStmt("Fog system- Content successfully read for effect config")

   		fileToRead:close()
    else
    	printDebugStmt("Fog system- effect config cannot be read. Aborting")
    	return
    end

    --now, we need to open our custom fog.xml file where we have all the emitter data that we need to merge with the xml data that we collected above
    local fogFile = io.open(""..contentRoot.."fog\\current\\fog.xml", "r")
    local fogContent

    if fogFile then
    	fogContent = fogFile:read("*a")
    	printDebugStmt("Fog system- fog data extracted from fog.cml")
    	fogFile:close()
    else
    	printDebugStmt("Fog system- Superloader's fog.xml could not be read. Aborting")
    	return
    end

    --at this stage, we have data from the stadium server in rawContent and data of our fog in fogContent. We now need to create merged data before writing it to a file:
   	local mergedContent
    local tagStart = rawContent:find("</effect>", 1, true)--we will be inserting data in the rawContent table just before the closing </effect> tag

    if not tagStart then
        printDebugStmt("Fog system- Proper XML tags not found in content. Aborting ")
    	return
    end
    -- Insert content before the closing tag
    local beforeTag = rawContent:sub(1, tagStart - 1)
    local afterTag = rawContent:sub(tagStart)
    mergedContent=beforeTag .. fogContent .. "\n" .. afterTag
    printDebugStmt("Fog system- fog content successfully merged with original stadium server content. Ending </effect> tag was found at "..tagStart)

    --finally, we are going to open our own file in the superloader resources where we will combine the data from the stadium server's effect file with the custom fog emitters that we have made
    local filepathWrite=""..contentRoot.."fog\\current\\fogConfig.xml"
	local fileToWrite = io.open(filepathWrite, "w")
    if fileToWrite then
        fileToWrite:write(mergedContent) -- Write content
        printDebugStmt("Fog system- Final merged content successfully written to fogConfig.xml")
	    fileToWrite:close()
    else
    	printDebugStmt("Fog system- Target file fogConfig.xml could not be read. Aborting")
    	return
    end

    return "fog\\current\\fogConfig.xml"
end
------------------------------------------------------

function makeRainConfig(ctx,filename)
	printDebugStmt("Rain system- NR or DR effect config file was requested "..filename)

	--start by reading all the xml content of the actual effect_config_nr or _dr file from the stadium server
	local filepathRead=ctx.sider_dir.."\\content\\SiderX_Stadiums\\"..ctx.stadium_path.."\\"..filename
	local fileToRead = io.open(filepathRead, "r") -- Open in read mode
	local rawContent
	local contentWithout2DRain={}--this table will be used to hold the content of the stadium server's effect xml file after removing any parts from it that pertain
	--to creation of the 2D rain which we do not wish to use

    if fileToRead then
    	rawContent = fileToRead:read("*a") -- Read entire file
    	printDebugStmt("Rain system- Content successfully read for effect_config_nr or dr.xml")

    	--block of code will add content to the contentWithout2DRain table line by line while skipping the xml tags that add the 2d rain to the effects
    	for line in rawContent:gmatch("[^\r\n]+") do
	        if not line:match('<create type="MultiUvScrollScreen"') 
	           and not line:match('<create type="RainDemo"') then
	            table.insert(contentWithout2DRain, line)
	        end
	    end
	    contentWithout2DRain=table.concat(contentWithout2DRain, "\n")
	    printDebugStmt("Rain system- 2D rain related data removed from content")

   		fileToRead:close()
    else
    	printDebugStmt("Rain system- effect_config_nr or dr could not be read. Aborting")
    	return
    end

    local pathBasedOnSnowMod
	--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the configuration xml file for the 3d rain was requested, do not return the currently selected rain xml but instead return the snowfall config from the dedicated folder
	if(initTable.snow~="Disabled" and ctx.weather==1 and ctx.season==1)then
		--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
		reinitialiseInitTable()
		printDebugStmt("Rain System- Snow was enabled so newRain.xml config will not be returned from current directory instead snowfall.xml will be returned")
		pathBasedOnSnowMod= "snow\\current\\snowfall.xml"
	else
		pathBasedOnSnowMod= "effects\\current\\newRain.xml"
	end

    --now, we need to open our custom newRain.xml file where we have all the emitter data that we need to merge with the xml data that we collected above
    local newRainFile = io.open(""..contentRoot..pathBasedOnSnowMod, "r")
    local newRainContent

    if newRainFile then
    	newRainContent = newRainFile:read("*a")
    	printDebugStmt("Rain system- 3d rain data was extracted from newRain.xml")
    	newRainFile:close()
    else
    	printDebugStmt("Rain system- Superloader's newRain.xml could not be read. Aborting")
    	return
    end

    --at this stage, we have data from the stadium server in contentWithout2DRain and data of our 3D rain in newRainContent. We now need to create merged data before writing it to a file:
   	local mergedContent
    local tagStart = contentWithout2DRain:find("</effect>", 1, true)--we will be inserting data in the contentWithout2DRain table just before the closing </effect> tag

    if not tagStart then
        printDebugStmt("Rain system- Proper XML tags not found in content. Aborting ")
    	return
    end
    -- Insert content before the closing tag
    local beforeTag = contentWithout2DRain:sub(1, tagStart - 1)
    local afterTag = contentWithout2DRain:sub(tagStart)
    mergedContent=beforeTag .. newRainContent .. "\n" .. afterTag
    printDebugStmt("Rain system- 3d rain content successfully merged with original stadium server content. Ending </effect> tag was found at "..tagStart)

    --finally, we are going to open our own file in the superloader resources where we will combine the data from the stadium server's effect file with the custom 3d rain emitters that we have made
    local filepathWrite=""..contentRoot.."effects\\current\\rainConfig.xml"
	local fileToWrite = io.open(filepathWrite, "w")
    if fileToWrite then
        fileToWrite:write(mergedContent) -- Write content
        printDebugStmt("Rain system- Final merged content successfully written to rainConfig.xml")
	    fileToWrite:close()
    else
    	printDebugStmt("Rain system- Target file rainConfig.xml could not be read. Aborting")
    	return
    end

    return "effects\\current\\rainConfig.xml"
end

------------------------------------------------------

--need a dedicated function that will be called for injecting emitters for 3D rain and dynamic fog into the effect files. This cannot be handled individually
--by the above two functions as the effects file from the stadium server that needs to be manipulated is the same so we need to do those steps sequentially in a clear and orderly fashion.
function makeRainAndFogConfig(ctx,filename)
	printDebugStmt("Rain+Fog system- effect config file was requested "..filename)

	--start by reading all the xml content of the actual effect_config file from the stadium server
	local filepathRead=ctx.sider_dir.."\\content\\SiderX_Stadiums\\"..ctx.stadium_path.."\\"..filename
	local fileToRead = io.open(filepathRead, "r") -- Open in read mode
	local rawContent
	--this table will be used to hold the content of the stadium server's effect xml file after removing any parts from it that pertain
	--to creation of the 2D rain which we do not wish to use. NOTE that we don't need to really check if the weather is rainy because even if it wasn't the only thing that can happen
	--is that the code that identifies and removes the lines with the rain will just not find them in the file. 
	local contentWithout2DRain={}

    if fileToRead then
    	rawContent = fileToRead:read("*a") -- Read entire file
    	printDebugStmt("Rain+Fog system- Content successfully read for effect_config")

    	--block of code will add content to the contentWithout2DRain table line by line while skipping the xml tags that add the 2d rain to the effects
    	for line in rawContent:gmatch("[^\r\n]+") do
	        if not line:match('<create type="MultiUvScrollScreen"') 
	           and not line:match('<create type="RainDemo"') then
	            table.insert(contentWithout2DRain, line)
	        end
	    end
	    contentWithout2DRain=table.concat(contentWithout2DRain, "\n")
	    printDebugStmt("Rain+Fog system- 2D rain related data removed from content")

   		fileToRead:close()
    else
    	printDebugStmt("Rain+Fog system- effect_config could not be read. Aborting")
    	return
    end

    local pathBasedOnSnowMod
	--SNOW MOD (v2.6.0 onwards) if the user requested for snow to be enabled and the configuration xml file for the 3d rain was requested, do not return the currently selected rain xml but instead return the snowfall config from the dedicated folder
	if(initTable.snow~="Disabled" and ctx.weather==1 and ctx.season==1)then
		--since the user might have changed the selection using the superloader UI tool during runtime, we must reinitialise the init table:
		reinitialiseInitTable()
		printDebugStmt("Snow was enabled so newRain.xml config will not be returned from current directory instead snowfall.xml will be returned")
		pathBasedOnSnowMod= "snow\\current\\snowfall.xml"
	else
		pathBasedOnSnowMod= "effects\\current\\newRain.xml"
	end

    --now, we need to open our custom newRain.xml file where we have all the emitter data that we need to merge with the xml data that we collected above
    local newRainFile = io.open(""..contentRoot..pathBasedOnSnowMod, "r")
    local newRainContent

    if newRainFile then
    	newRainContent = newRainFile:read("*a")
    	printDebugStmt("Rain+Fog system- 3d rain data was extracted from newRain.xml")
    	newRainFile:close()
    else
    	printDebugStmt("Rain+Fog system- Superloader's newRain.xml could not be read. Aborting")
    	return
    end

    --at this stage, we have data from the stadium server in contentWithout2DRain and data of our 3D rain in newRainContent. We now need to create merged data before writing it to a file:
   	local mergedContentWithRain
    local tagStart = contentWithout2DRain:find("</effect>", 1, true)--we will be inserting data in the contentWithout2DRain table just before the closing </effect> tag

    if not tagStart then
        printDebugStmt("Rain+Fog system- Proper XML tags not found in content. Aborting ")
    	return
    end

    -- Insert the rain content before the closing tag only if the conditions were rainy
    if(string.find(filename,"\\effect_config_nr.xml") or string.find(filename,"\\effect_config_dr.xml"))then
	    local beforeTag = contentWithout2DRain:sub(1, tagStart - 1)
	    local afterTag = contentWithout2DRain:sub(tagStart)
	    mergedContentWithRain=beforeTag .. newRainContent .. "\n" .. afterTag
	    printDebugStmt("Rain+Fog system- 3d rain content successfully merged with original stadium server content. Ending </effect> tag was found at "..tagStart)
	else
		printDebugStmt("Rain+Fog system- weather conditions for rain not met. Will now check if fog conditions were met")
		--if the conditions were not rainy, we will not inject our 3d rain emitters into the contentWithout2DRain and simply proceed to checking if fog was requested in the next steps
		mergedContentWithRain=contentWithout2DRain
	end

    local finalMergedContent--this is where we will merge the fog content into the existing effects content that we merged with our 3d rain content above

    --now, before adding in our content for handling of the fog, we need to ensure that the match conditions are appropriate for fog:
    if(string.find(filename,"\\effect_config_nr.xml") or string.find(filename,"\\effect_config_dr.xml") or string.find(filename,"\\effect_config_df.xml") or string.find(filename,"\\effect_config_nf.xml"))then
    	--we open our fog file and store all its content into the fogContent table
    	local fogFile = io.open(""..contentRoot.."fog\\current\\fog.xml", "r")
	    local fogContent

	    if fogFile then
	    	fogContent = fogFile:read("*a")
	    	printDebugStmt("Rain+Fog system- fog data extracted from fog.cml")
	    	fogFile:close()
	    else
	    	printDebugStmt("Rain+Fog system- Superloader's fog.xml could not be read. Aborting")
	    	return
	    end

	    --at this stage, we have a table called mergedContentWithRain that will have the original effects content as well as the 3d rain. We now need to further inject our fog content to it
	    local tagStart = mergedContentWithRain:find("</effect>", 1, true)--we will be inserting data in the contentWithout2DRain table just before the closing </effect> tag

	    if not tagStart then
	        printDebugStmt("Rain+Fog system- Proper XML tags not found in content. Aborting ")
	    	return
	    end
	    -- Insert content before the closing tag
	    local beforeTag = mergedContentWithRain:sub(1, tagStart - 1)
	    local afterTag = mergedContentWithRain:sub(tagStart)
	    finalMergedContent=beforeTag .. fogContent .. "\n" .. afterTag
	    printDebugStmt("Rain+Fog system- fog content successfully merged with original stadium server content + 3d rain content. Ending </effect> tag was found at "..tagStart)
    else
    	printDebugStmt("Rain+Fog system- weather conditions for fog not met. Proceeding with only 3d rain if it was requested")
    	--if the conditions for adding fog were not met, we will declare the mergedContentWithRain to be our finalMergedContent to be writtent to final file
    	finalMergedContent=mergedContentWithRain
    end
    	
    --finally, we are going to open our own file in the superloader resources where we will combine the data from the stadium server's effect file with the custom 3d rain + fog emitters that we have made
    --The decision as to where the write this file is between our directories for rain effect Vs. the directory for fog effects. Since fog was written to the merged content later, we are just writing the final file there
    local filepathWrite=""..contentRoot.."fog\\current\\rainAndFogConfig.xml"
	local fileToWrite = io.open(filepathWrite, "w")
    if fileToWrite then
        fileToWrite:write(finalMergedContent) -- Write content
        printDebugStmt("Rain+Fog system- Final merged content successfully written to fog/current/rainAndFogConfig.xml")
	    fileToWrite:close()
    else
    	printDebugStmt("Rain+Fog system- Target file fog/current/rainAndFogConfig.xml could not be read. Aborting")
    	return
    end

    return "fog\\current\\rainAndFogConfig.xml"
end

return { init = init }