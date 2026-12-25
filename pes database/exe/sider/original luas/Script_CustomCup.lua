local fileroot = ".\\content\\SiderX_CustomCup"

-- Define static tournament-to-path mapping
local TOURNAMENT_DATA = {
    [155] = "FC25",   -- Konami Cup final
    [154] = "FC25",   -- Konami Cup group stage
    [83]  = "FC25",   -- Konami League
}

-- Get the mapped folder path for current tournament
local function get_tournament_path(ctx)
    return TOURNAMENT_DATA[ctx.tournament_id]
end

-- Generate a LiveCPK cache key
local function make_key(ctx, filename)
    local path = get_tournament_path(ctx)
    if path then
        return string.format("%s:%s", path, filename)
    end
end

-- Build the full path to the asset
local function get_filepath(ctx, filename, key)
    local path = get_tournament_path(ctx)
    if path then
        return string.format("%s\\%s\\%s", fileroot, path, filename)
    end
end

-- Logging for debugging purposes
local function printlog(ctx)
    local path = get_tournament_path(ctx)
    if path then
        log(string.format("SiderX Custom Cups: switching to [%s] (Tournament ID: %d)", 
            path, ctx.tournament_id or 0))
    end
end

-- Module initialization
local function init(ctx)
    -- Normalize path if it's relative
    if fileroot:sub(1, 1) == '.' then
        fileroot = ctx.sider_dir .. fileroot:sub(2)
    end

    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
    ctx.register("tournament_check_for_trophy", printlog)

    log("SiderX Custom Cups module initialized ✅")
end

-- Return module
return {
    init = init,
    _get_tournament_path = get_tournament_path,
    _TOURNAMENT_DATA = TOURNAMENT_DATA
}
