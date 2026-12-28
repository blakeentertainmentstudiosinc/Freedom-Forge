-- stamina_tuning.lua
-- Sets each wrestler's stamina recovery and drain multipliers (both are 1.0 in
-- the game). Slots: 0 = first wrestler (you in a 1v1), 1 = second, up to 7.
--
-- Examples:
--   local DRAIN    = { [0] = 0.5 }   -- you tire half as fast
--   local DRAIN    = { [0] = 0 }     -- you never tire
--   local RECOVERY = { [1] = 0 }     -- the opponent never recovers
-- Empty tables leave the game's values alone.

local W = wwe2k26

local RECOVERY = { }
local DRAIN    = { }

if next(RECOVERY) == nil and next(DRAIN) == nil then
    W.log("stamina_tuning: nothing set")
    return
end

local slots = {}
for slot in pairs(RECOVERY) do slots[slot] = true end
for slot in pairs(DRAIN) do slots[slot] = true end

local applied = {}      -- slot -> wrestler the values were last logged for
W.on_tick(function()
    for slot in pairs(slots) do
        local rec, drain = W.stamina_mult(slot)
        if rec then
            local want_rec, want_drain = RECOVERY[slot], DRAIN[slot]
            if (want_rec and rec ~= want_rec) or (want_drain and drain ~= want_drain) then
                W.set_stamina_mult(slot, want_rec, want_drain)
                local who = W.wrestler(slot)
                if applied[slot] ~= who then
                    applied[slot] = who
                    W.log(string.format("stamina_tuning: slot %d recovery x%s, drain x%s", slot,
                        want_rec and string.format("%.2f", want_rec) or "unchanged",
                        want_drain and string.format("%.2f", want_drain) or "unchanged"))
                end
            end
        end
    end
end)
-- Switched off while the game runs: multipliers back to the game's 1.0.
if W.on_unload then W.on_unload(function()
    for slot in pairs(slots) do
        if W.stamina_mult(slot) then W.set_stamina_mult(slot, RECOVERY[slot] and 1.0, DRAIN[slot] and 1.0) end
    end
end) end
W.log("stamina_tuning: loaded")
