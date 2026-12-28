-- reversal_window.lua
-- Changes how wide reversal windows are.
--
-- When a reversal window opens, the game computes (code at 0x1411503F0):
--     window = move's window parameter - g_reversal_window_start
--     if window < g_reversal_window_min then window = g_reversal_window_min end
-- Both globals are whole numbers; the game's own values are 30 and 10. A smaller
-- START or a larger MIN gives wider windows for everyone, human and AI alike.
--
-- Set the values you want; nil leaves the game's value alone. The values are
-- absolute, so loading this twice does not stack.
--   local START = 15     -- half the subtraction: wider windows
--   local MIN   = 20     -- no window shorter than 20

local W = wwe2k26

local START = nil
local MIN   = nil

local start_addr = W.resolve(W.offset("g_reversal_window_start"))
local min_addr   = W.resolve(W.offset("g_reversal_window_min"))

W.log(string.format("reversal_window: game values start=%d min=%d",
    W.read_i32(start_addr), W.read_i32(min_addr)))

if START == nil and MIN == nil then return end

-- The game may reset these when it reloads its tuning, so keep them in place.
local logged = false
local countdown = 0
local game_start, game_min = W.read_i32(start_addr), W.read_i32(min_addr)
-- Switched off while the game runs: put the game's own numbers back.
if W.on_unload then W.on_unload(function()
    if START and game_start and game_start > 0 then W.write_i32(start_addr, game_start) end
    if MIN and game_min and game_min > 0 then W.write_i32(min_addr, game_min) end
end) end
W.on_tick(function()
    countdown = countdown - 1
    if countdown > 0 then return end
    countdown = 30
    local changed = false
    if START and W.read_i32(start_addr) ~= START then changed = W.write_i32(start_addr, START) or changed end
    if MIN and W.read_i32(min_addr) ~= MIN then changed = W.write_i32(min_addr, MIN) or changed end
    if changed and not logged then
        logged = true
        W.log(string.format("reversal_window: set start=%d min=%d",
            W.read_i32(start_addr), W.read_i32(min_addr)))
    end
end)
