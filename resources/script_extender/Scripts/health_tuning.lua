-- health_tuning.lua
-- Holds chosen wrestlers' health layers at fixed values. Off until you fill in HOLD.
--
-- Health is three layers, each 0..100. Layer 1 takes damage first and
-- regenerates; layers 2 and 3 go down once layer 1 is empty and do not
-- regenerate with time.
--
--   HOLD = { [0] = {100, 100, 100} }      slot 0 (player one) cannot be worn down
--   HOLD = { [1] = {0, 20, nil} }         opponent: layer 1 empty, layer 2 at 20,
--                                         layer 3 left alone

local W = wwe2k26

local HOLD = { }

if next(HOLD) == nil then
    W.log("health_tuning: nothing set")
    return
end

local told = {}
W.on_tick(function()
    for slot, v in pairs(HOLD) do
        if W.health(slot) then
            local ok = W.set_health(slot, v[1], v[2], v[3])
            if not told[slot] then
                told[slot] = true
                W.log(string.format("health_tuning: slot %d held at %s/%s/%s%s", slot,
                    tostring(v[1]), tostring(v[2]), tostring(v[3]), ok and "" or " (REFUSED: values must be 0..100)"))
            end
        else
            told[slot] = nil
        end
    end
end)
W.log("health_tuning: loaded")
