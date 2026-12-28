-- call_watch.lua: log when the game calls chosen functions.
--
-- Switched off as shipped (Scripts/disabled_scripts.txt, or the switch in
-- Freedom Forge). List names in WATCH. Names come from
-- Scripts/data/hooks.json (wwe2k26.hookable() lists them):
--   director actions (Comm_SayLine, RA_SayLine, Variable_Set, ...): the hook swaps
--     a pointer in the game's action table; `args` are the numbers the action got.
--   animation-event handlers (ADEF_<Event>): the hook rewrites the first bytes of
--     the function. That changes game code and is refused unless ALLOW_CODE is
--     true. On 2026-12-14 the game closed itself as a match loaded with one of
--     these in place. Since 2026-12-21 the extender only keeps them in place
--     while a match is running and takes them out when it ends; that has not
--     yet been through a match load in the game.
-- Director hooks ran through a live match on 2026-12-14 without trouble.
-- An extender from before the on/off switches ignores disabled_scripts.txt:
-- stay off there rather than run when switched off.
if not wwe2k26.on_unload then return end

local ALLOW_CODE = false
local ALL_DIRECTOR = false   -- also watch every director action (pointer swaps only)
local WATCH = { "Comm_SayLine", "RA_SayLine", "HighlightSystem_RequestSaveHighlight" }

if ALL_DIRECTOR then
    local listed = {}
    for _, n in ipairs(WATCH) do listed[n] = true end
    for _, h in ipairs(wwe2k26.hookable()) do
        if h.kind == "director" and not listed[h.name] then WATCH[#WATCH + 1] = h.name end
    end
end

for _, name in ipairs(WATCH) do
    local id, why = wwe2k26.on_call(name, function(new, args, rcx, rdx)
        local parts = {}
        for i, v in ipairs(args) do parts[i] = string.format("%g", v) end
        local last = #parts > 0 and table.concat(parts, ", ") or string.format("rcx=%X rdx=%X", rcx, rdx)
        wwe2k26.log(string.format("%s called %d time(s); last: (%s)", name, new, last))
    end, ALLOW_CODE)
    wwe2k26.log(id and ("watching " .. name) or ("cannot watch " .. name .. ": " .. tostring(why)))
end
