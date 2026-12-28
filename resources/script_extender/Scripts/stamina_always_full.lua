-- stamina_always_full.lua
-- Holds chosen wrestlers' stamina at full for the whole match by refilling it
-- about 60 times a second. Outside a match it does nothing. Switched off as
-- shipped (Scripts/disabled_scripts.txt, or the switch in Freedom Forge).
--
-- The game also has its own switch for everyone at once: Options > Gameplay >
-- Stamina Mode > Infinite (GP_StaminaMode = 0 in options.lua).

local W = wwe2k26

-- An extender from before the on/off switches ignores disabled_scripts.txt:
-- stay off there rather than run when switched off.
if not wwe2k26.on_unload then return end

local SLOTS   = {0}      -- which wrestlers: 0 = first (you in a 1v1), 1 = second, ... up to 7
local FULL    = 1000.0   -- stamina runs 0..1000

local active = false
W.on_tick(function()
    local any = false
    for _, slot in ipairs(SLOTS) do
        local cur = W.stamina(slot)
        if cur then
            any = true
            if cur < FULL then W.set_stamina(slot, FULL) end
        end
    end
    if any ~= active then
        active = any
        W.log(any and "stamina_always_full: match found, holding stamina at full"
                   or "stamina_always_full: match ended")
    end
end)
W.log("stamina_always_full: loaded, slots " .. table.concat(SLOTS, ","))
