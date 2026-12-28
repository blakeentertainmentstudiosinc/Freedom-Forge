-- game_data.lua
-- Reads and changes values inside the game's own data files while they sit in
-- its memory. The game loads these files (damage tables, AI tuning, match
-- rules...) unchanged from its archives, so a value changed here is what the
-- game uses the next time it reads it.
--
-- To find a value: decode the file with  python tools\jsfb.py FILE.jsfb
-- (decoded copies of the gameplay files are in GameData\). Each number there
-- has a key like "f0@360": the part after @ is the offset to use here, in hex.
-- Kinds: "u8", "u16", "i32", "u32", "f32".
--
--   WATCH: logged at load and whenever the value changes
--   SET:   held at the given value (re-applied about once a second, because the
--          game reloads some files between matches)

local W = wwe2k26

local WATCH = {
    -- first two entries of the HP damage preset table (40 and 60 in the shipped game)
    { "MoveData/HPDamagePresets.jsfb", 0x360, "f32" },
    { "MoveData/HPDamagePresets.jsfb", 0x350, "f32" },
}

local SET = {
    -- { "MoveData/HPDamagePresets.jsfb", 0x360, "f32", 20.0 },
}

if #WATCH == 0 and #SET == 0 then
    W.log("game_data: nothing to watch or set")
    return
end

local last, told = {}, {}
local function check()
    for i, e in ipairs(WATCH) do
        local v = W.file_get(e[1], e[2], e[3])
        if v ~= last[i] then
            W.log(string.format("game_data: %s +0x%X = %s", e[1], e[2], v and tostring(v) or "(file not loaded)"))
            last[i] = v
        end
    end
    for i, e in ipairs(SET) do
        local now = W.file_get(e[1], e[2], e[3])
        if now and now ~= e[4] then
            local ok = W.file_set(e[1], e[2], e[3], e[4])
            if told[i] ~= ok then
                told[i] = ok
                W.log(string.format("game_data: %s +0x%X %s -> %s%s", e[1], e[2], tostring(now), tostring(e[4]),
                    ok and "" or " (REFUSED: value does not fit that kind)"))
            end
        end
    end
end

check()
local frame = 0
W.on_tick(function()
    frame = frame + 1
    if frame % 60 == 0 then check() end
end)
