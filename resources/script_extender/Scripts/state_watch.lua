-- state_watch.lua
-- Logs each wrestler's gameplay state number whenever it changes, with the cage
-- state beside it. Read-only. Used to learn which states the game runs for a
-- move (for example a dive from the top of the steel cage against a dive from
-- the top rope), so another script can reroute one to the other.
--
-- Where the numbers come from (game code, build 0x6b17b3ef):
--   wrestler + 0x26D8          the wrestler's state component
--   component + 0x70           its state machine
--   machine + 0x08             the state object running now; its number is the
--                              16-bit value at object + 0x18
--   machine + 0xA0 + n * 8     the state object for state number n
--   wrestler + 0x135C          cage state (set by the SetCageState animation
--                              event: 5 sitting on top, 10 standing to dive)
-- The game enters a state by calling 0x140FE4CF0(component, number).

local W = wwe2k26

local SLOTS     = {0, 1}     -- which wrestlers to log (0 = you in a 1v1)
local MAX_LINES = 2000       -- stop logging after this many lines per game start

local base = W.module_base()
local last = {}              -- slot -> "state/cage/class" last logged
local lines = 0

local function current(w)
    if not W.readable(w + 0x26D8, 8) then return nil end
    local comp = W.read_u64(w + 0x26D8)
    if comp == 0 or not W.readable(comp + 0x70, 8) then return nil end
    local machine = W.read_u64(comp + 0x70)
    if machine == 0 or not W.readable(machine + 8, 8) then return nil end
    local obj = W.read_u64(machine + 8)
    if obj == 0 or not W.readable(obj, 0x20) then return nil end
    local lo, hi = W.read_u8(obj + 0x18), W.read_u8(obj + 0x19)
    -- the object's class, as an address in the game's own numbering
    local class = W.read_u64(obj) - base + 0x140000000
    return lo + hi * 256, class
end

W.on_tick(function()
    if lines >= MAX_LINES or not W.in_match() then return end
    for _, slot in ipairs(SLOTS) do
        local w = W.wrestler(slot)
        if w and w ~= 0 then
            local state, class = current(w)
            if state then
                local cage = W.readable(w + 0x135C, 1) and W.read_u8(w + 0x135C) or -1
                local key = state .. "/" .. cage
                if last[slot] ~= key then
                    last[slot] = key
                    lines = lines + 1
                    W.log(string.format("state_watch: slot %d state %d (0x%X) class 0x%X cage %d",
                        slot, state, state, class, cage))
                end
            end
        end
    end
end)

W.log("state_watch: loaded")
