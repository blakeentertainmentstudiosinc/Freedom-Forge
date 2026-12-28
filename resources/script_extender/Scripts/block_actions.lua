-- block_actions.lua: stop the game's director from running chosen actions.
--
-- The director is the game's own rule script: on each game event its rules run
-- actions such as Comm_SayLine (commentary), RA_SayLine (ring announcer) or
-- Wwise_Crowd_TriggerEvent (crowd sounds). Blocking an action turns off every
-- rule that uses it. Names come from Scripts/data/hooks.json (kind "director");
-- GameData/Director/*.json shows which rules call what, with which arguments.
--
-- Two ways to choose what is blocked:
--   1. The manager's Actions tab, which keeps Scripts/blocked_actions.txt (one
--      name per line). This script re-reads that file about once a second, so
--      switching an action off or on there applies while the game runs.
--   2. The BLOCK table below, for rules on an argument:
--        ["Comm_SayLine"] = true                 block every call
--        ["Comm_SayLine"] = { 1, { 525800 } }    block calls whose 1st argument is
--                                                525800 (up to 8 values)
-- Nothing is blocked until one of those names something. This only swaps a
-- pointer in the game's action table; it changes no game code and stays safe
-- across match loads.
local BLOCK = {
    -- ["Comm_SayLine"] = true,
}
local REPORT_SECONDS = 30

local W = wwe2k26
local LIST = W.scripts_dir and (W.scripts_dir .. "/blocked_actions.txt")
local ids, from_file = {}, {}

-- rule: true (every call), { n, { values } }, or false (let calls through again)
local function set(name, rule)
    local id, why = ids[name], nil
    if not id then id, why = W.hook(name) end
    local ok
    if id then
        ids[name] = id
        if rule == false then ok, why = W.block(id, false)
        elseif rule == true then ok, why = W.block(id)
        else ok, why = W.block(id, rule[1], rule[2]) end
    end
    if not ok then W.log("block_actions: cannot change " .. name .. ": " .. tostring(why))
    else W.log("block_actions: " .. name .. (rule == false and " back on" or " blocked")) end
    return ok
end

for name, rule in pairs(BLOCK) do set(name, rule) end

local function sync()
    local want = {}
    local f = LIST and io.open(LIST, "r")
    if f then
        for line in f:lines() do
            local name = line:match("^%s*([%w_]+)%s*$")
            if name and BLOCK[name] == nil then want[name] = true end
        end
        f:close()
    end
    for name in pairs(want) do if not from_file[name] then set(name, true) end end
    for name in pairs(from_file) do if not want[name] then set(name, false) end end
    from_file = want
end

if not LIST and next(ids) == nil then return end
sync()

local ticks, seen = 0, {}
W.on_tick(function()
    ticks = ticks + 1
    if LIST and ticks % 60 == 0 then sync() end
    if ticks % (REPORT_SECONDS * 60) ~= 0 then return end
    for name, id in pairs(ids) do
        local n = W.hook_blocked(id) or 0
        if n ~= (seen[name] or 0) then
            W.log(string.format("block_actions: %s stopped %d time(s) of %d call(s)", name, n, W.hook_calls(id) or 0))
            seen[name] = n
        end
    end
end)
