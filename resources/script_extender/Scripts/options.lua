-- options.lua
-- Reads, watches and optionally forces every option value the game keeps:
--   GP_*   gameplay options          TG_*   targeting options
--   PR_*   presentation options      AI_*   balancing sliders (0..100)
--   ADV_*  advanced pin / submission / referee tuning (0..100)
-- 165 values in all; the names are the game's own (see Scripts/data/*.json).
--
--   At load         every value is logged.
--   While running   any value that changes is logged as "name: old -> new".
--                   Change something in the game's menus, press Save, and read
--                   the log to learn what each value means.
--   FORCE           values listed here are rewritten whenever they differ.
--                   The game's options menu shows forced values, and saves
--                   them with your options if you then press Save.
--
-- Known values: GP_StaminaMode 1 = Normal, 0 = Infinite. GP_Difficulty 3 = Legend.

local W = wwe2k26

-- Example: local FORCE = { GP_StaminaMode = 0, AI_Stamina_Recovery_Rt = 100 }
local FORCE = { }

local LOG_ALL_AT_LOAD = true

local names = {}
for _, o in ipairs(W.options()) do names[#names + 1] = o.name end

local known = {}
for _, name in ipairs(names) do known[name] = true end
for name in pairs(FORCE) do
    if not known[name] then
        W.log("options: FORCE names an unknown option: " .. tostring(name))
        FORCE[name] = nil
    end
end

local last = nil        -- name -> last value seen; nil until the settings object exists
local warned = {}       -- forced options whose write was refused (logged once)

local function check()
    if W.option(names[1]) == nil then return end       -- settings object not there yet
    if not last then
        last = {}
        W.log(string.format("options: %d values", #names))
        for _, name in ipairs(names) do
            last[name] = W.option(name)
            if LOG_ALL_AT_LOAD then
                W.log(string.format("options:   %-48s = %d", name, last[name]))
            end
        end
    end
    for _, name in ipairs(names) do
        local v = W.option(name)
        if v ~= nil then
            if v ~= last[name] then
                W.log(string.format("options: %s: %d -> %d", name, last[name], v))
                last[name] = v
            end
            local want = FORCE[name]
            if want ~= nil and v ~= want then
                if W.set_option(name, want) then
                    last[name] = want
                    W.log(string.format("options: forced %s: %d -> %d", name, v, want))
                elseif not warned[name] then
                    warned[name] = true
                    W.log(string.format("options: cannot force %s to %s (out of range?)", name, tostring(want)))
                end
            end
        end
    end
end

check()
local countdown = 0
W.on_tick(function()
    countdown = countdown - 1
    if countdown > 0 then return end
    countdown = 15          -- about 4 checks a second
    check()
end)
