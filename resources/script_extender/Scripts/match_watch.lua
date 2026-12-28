-- match_watch.lua
-- Logs when a match starts and ends, who is in each slot, and each wrestler's
-- stamina and health as they change (at most once a second each). Read-only.
-- Health is three layers, each 0..100: the first takes damage first and
-- regenerates; the second and third go down once the first is empty.

local W = wwe2k26

local known   = {}     -- slot -> wrestler address currently logged
local stamina = {}     -- slot -> stamina last logged
local health  = {}     -- slot -> {layer1, layer2, layer3} last logged
local count   = 0
local frame   = 0

W.on_tick(function()
    frame = frame + 1
    if frame % 60 ~= 0 then return end        -- once a second
    local now = 0
    for slot = 0, 7 do
        local st = W.stamina(slot)
        if st then
            now = now + 1
            local who = W.wrestler(slot)
            local hp = { W.health(slot) }
            for i = 1, 3 do hp[i] = hp[i] or -1 end
            if known[slot] ~= who then
                known[slot], stamina[slot], health[slot] = who, st, hp
                local rec, drain = W.stamina_mult(slot)
                W.log(string.format(
                    "match_watch: slot %d wrestler 0x%X: stamina %.1f, health %.0f/%.0f/%.0f, recovery x%.2f, drain x%.2f",
                    slot, who, st, hp[1], hp[2], hp[3], rec or 0, drain or 0))
            else
                if math.abs(st - stamina[slot]) > 1 then
                    W.log(string.format("match_watch: slot %d stamina %.1f -> %.1f", slot, stamina[slot], st))
                    stamina[slot] = st
                end
                local old = health[slot]
                if math.abs(hp[1] - old[1]) > 2 or math.abs(hp[2] - old[2]) > 1 or math.abs(hp[3] - old[3]) > 1 then
                    W.log(string.format("match_watch: slot %d health %.0f/%.0f/%.0f -> %.0f/%.0f/%.0f",
                        slot, old[1], old[2], old[3], hp[1], hp[2], hp[3]))
                    health[slot] = hp
                end
            end
        else
            known[slot] = nil
        end
    end
    if now ~= count then
        W.log(now == 0 and "match_watch: match ended"
                        or string.format("match_watch: %d wrestler(s) in the match", now))
        count = now
    end
end)
W.log("match_watch: loaded")
