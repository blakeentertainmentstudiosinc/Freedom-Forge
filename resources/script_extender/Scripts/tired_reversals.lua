-- tired_reversals.lua
-- Slowed animations start at 30% stamina, and on empty you can still reverse
-- but with no prompt and a much shorter window. The two changes:
--
--   1. Slowed animations start at 30% stamina instead of the game's 10%.
--      (The game's stamina table, field f11; see MECHANICS.md.)
--
--   2. While you are at 10% or less, on empty, or in the empty-bar special
--      state:
--        * the on-screen reversal prompt is switched off, and
--        * your reversal timing window is cut down (by 75% as shipped).
--      Both go back to normal when you recover, and when the match ends.
--
--   3. You can still reverse in that zone. The game keeps reversal stocks for
--      each wrestler ([wrestler + 0x2760]: up to 10 meters at +0x90, how many
--      at +0xB8) and refuses a reversal when none is full (check at
--      0x14114DA20). While you are in the zone this script keeps yours full.
--      Read from the code, not yet seen working in a match: the zone logs its
--      state once a second (DIAGNOSE) so a match shows whether it holds.
--
-- How it works
--   Prompt: the game's own option PR_ReversalPrompt is set to 0 while you are
--           in the zone and put back to what it was afterwards.
--   Skill:  when a reversal window opens the game places its start
--           g_reversal_window_start ticks (30 in the game) before its end
--           (code at 0x1411501F0). This script scales that number down. It is
--           shared by everyone in the match, so the shorter window applies to
--           any window that opens while you are in the zone.
--
-- Settings
local PLAYER_SLOT   = 0       -- 0 = first wrestler (you in a 1v1)
local SLOW_BELOW    = 30      -- percent: slowed animations at or below this (game: 10); nil = leave alone
local ZONE_BELOW    = 10      -- percent: the zone is at or below this ...
local ZONE_EXIT     = 12      -- ... and ends above this (a little higher, so it does not flicker)
local SKILL_CUT     = 0.75    -- 0.75 = reversal window 75% shorter
local HIDE_PROMPT   = true
local KEEP_STOCKS   = true    -- keep reversal stocks full in the zone, so you can still reverse
local DIAGNOSE      = true    -- log state once a second while in the zone

local W = wwe2k26

local FULL = 1000             -- the game's stamina scale
local start_addr = W.resolve(W.offset("g_reversal_window_start"))
local table_root = W.resolve(0x144A525A0)     -- [this] + 0x298 -> the stamina table

local function u16(addr)
    local lo, hi = W.read_u8(addr), W.read_u8(addr + 1)
    if not lo or not hi then return nil end
    return lo + hi * 256
end

-- Address of a one-byte field of the stamina table, or nil if it is not there.
local function stamina_table_field(index)
    if not W.readable(table_root, 8) then return nil end
    local group = W.read_u64(table_root)
    if not group or group == 0 or not W.readable(group + 0x298, 8) then return nil end
    local tbl = W.read_u64(group + 0x298)
    if not tbl or tbl == 0 or not W.readable(tbl, 4) then return nil end
    local vt = tbl - W.read_i32(tbl)
    if not W.readable(vt, 4) then return nil end
    local slot = 4 + 2 * index
    local size = u16(vt)
    if not size or size <= slot or not W.readable(vt + slot, 2) then return nil end
    local off = u16(vt + slot)
    if not off or off == 0 or not W.readable(tbl + off, 1) then return nil end
    return tbl + off
end

-- The game's value is 10. Only ever replace 10 (or our own earlier value), so a
-- changed table layout cannot make this write somewhere wrong.
local slow_logged = false
local function apply_slow_threshold()
    if not SLOW_BELOW then return end
    local addr = stamina_table_field(11)
    if not addr then return end
    local now = W.read_u8(addr)
    if now == SLOW_BELOW then return end
    if now ~= 10 then
        if not slow_logged then
            slow_logged = true
            W.log("tired_reversals: slow-animation threshold reads " .. tostring(now) ..
                  ", expected 10; left alone")
        end
        return
    end
    if W.write_u8(addr, SLOW_BELOW) then
        W.log(string.format("tired_reversals: slow-animation threshold 10%% -> %d%%", SLOW_BELOW))
    end
end

-- Player's wrestler and stamina object, checked the same way the extender does.
local function stamina_object()
    local w = W.wrestler(PLAYER_SLOT)
    if not w or w == 0 or not W.readable(w + 0x2618, 8) then return nil end
    local vit = W.read_u64(w + 0x2618)
    if not vit or vit == 0 or not W.readable(vit + 0x310, 8) then return nil end
    local obj = W.read_u64(vit + 0x310)
    if not obj or obj == 0 or not W.readable(obj, 0x40) then return nil end
    if W.read_u64(obj + 8) ~= w then return nil end
    return obj, w
end

-- The player's reversal stock object and how many stocks it has, or nil.
local function reversal_stocks(w)
    if not W.readable(w + 0x2760, 8) then return nil end
    local s = W.read_u64(w + 0x2760)
    if not s or s == 0 or not W.readable(s + 0x80, 0x48) then return nil end
    if W.read_u64(s + 0x80) ~= w then return nil end
    local count = W.read_u32(s + 0xB8)
    if count < 1 or count > 10 then return s, 0 end
    return s, count
end

local stocks_logged = false
local function fill_stocks(w)
    local s, count = reversal_stocks(w)
    if not s or count == 0 then return end
    local filled = 0
    for i = 0, count - 1 do
        local addr = s + 0x90 + 4 * i
        if W.read_f32(addr) < 1.0 and W.write_f32(addr, 1.0) then filled = filled + 1 end
    end
    if filled > 0 and not stocks_logged then
        stocks_logged = true
        W.log(string.format("tired_reversals: refilled %d of %d reversal stocks", filled, count))
    end
end

local tired = false           -- in the zone right now
local saved_prompt = nil      -- PR_ReversalPrompt before we turned it off
local base_window = nil       -- the game's window number for this match
local short_window = nil
local ticks = 0
local diag_lines = 0

local function restore(why)
    if saved_prompt ~= nil then
        W.set_option("PR_ReversalPrompt", saved_prompt)
        saved_prompt = nil
    end
    if base_window and W.in_match() and W.read_i32(start_addr) == short_window then
        W.write_i32(start_addr, base_window)
    end
    if tired then
        W.log("tired_reversals: back to normal (" .. why .. ")")
    end
    tired = false
end

local function diagnose(obj, w, percent)
    if not DIAGNOSE or diag_lines >= 240 then return end
    diag_lines = diag_lines + 1
    local line = string.format(
        "tired_reversals: diag stamina %.1f%% special=%d ratemod=%d emptied=%d",
        percent, W.read_u8(obj + 0x28) or -1, W.read_u8(obj + 0x29) or -1,
        W.read_u8(obj + 0x3C) or -1)
    if W.readable(w + 0xE0C, 4) then
        line = line .. string.format(" flags=%08X", W.read_u32(w + 0xE0C))
    end
    local s, count = reversal_stocks(w)
    if s then
        line = line .. string.format(" stocks=%d free=%d:", count, W.read_u8(s + 0xC0))
        for i = 0, count - 1 do
            line = line .. string.format(" %.2f", W.read_f32(s + 0x90 + 4 * i))
        end
    else
        line = line .. " stocks: none"
    end
    if W.readable(w + 0x2768, 8) then
        local rev = W.read_u64(w + 0x2768)
        if rev and rev ~= 0 and W.readable(rev + 0xB8, 0x20) then
            line = line .. string.format(" reversal: state=%d can=%d blocked=%d result=%d",
                W.read_i32(rev + 0xCC), W.read_u8(rev + 0xC8), W.read_u8(rev + 0xC9),
                W.read_u8(rev + 0xD4))
        else
            line = line .. " reversal: none"
        end
    end
    W.log(line)
end

W.on_tick(function()
    ticks = ticks + 1
    if ticks % 60 == 1 then apply_slow_threshold() end

    if not W.in_match() then
        if tired or saved_prompt ~= nil then restore("match over") end
        base_window, short_window, diag_lines, stocks_logged = nil, nil, 0, false
        return
    end

    local obj, w = stamina_object()
    if not obj then return end
    local percent = W.read_f32(obj + 0x10) / FULL * 100
    local special = W.read_u8(obj + 0x28) == 1

    -- Remember the game's own window number while we are not changing it.
    if not tired then
        local now = W.read_i32(start_addr)
        if now and now > 0 and now ~= base_window then
            base_window = now
            short_window = math.max(1, math.floor(now * (1 - SKILL_CUT) + 0.5))
        end
    end

    if not tired and (percent <= ZONE_BELOW or special) then
        tired = true
        if HIDE_PROMPT then
            local prompt = W.option("PR_ReversalPrompt")
            if prompt and prompt ~= 0 then
                saved_prompt = prompt
            end
        end
        W.log(string.format(
            "tired_reversals: stamina %.0f%%%s, prompt off, reversal window %s -> %s",
            percent, special and " (special state)" or "",
            tostring(base_window), tostring(short_window)))
    elseif tired and percent > ZONE_EXIT and not special then
        restore(string.format("stamina %.0f%%", percent))
        return
    end

    if tired then
        -- Held every tick: the game or another script may put the values back.
        if saved_prompt ~= nil and W.option("PR_ReversalPrompt") ~= 0 then
            W.set_option("PR_ReversalPrompt", 0)
        end
        if short_window and W.read_i32(start_addr) ~= short_window then
            W.write_i32(start_addr, short_window)
        end
        -- Logged before refilling, so the line shows what the game had done.
        if ticks % 60 == 0 then diagnose(obj, w, percent) end
        if KEEP_STOCKS then fill_stocks(w) end
    end
end)

-- Switched off while the game runs: put everything back as the game had it.
if W.on_unload then W.on_unload(function()
    restore("switched off")
    local addr = SLOW_BELOW and stamina_table_field(11)
    if addr and W.read_u8(addr) == SLOW_BELOW and W.write_u8(addr, 10) then
        W.log("tired_reversals: slow-animation threshold back to 10%")
    end
end) end

W.log(string.format(
    "tired_reversals: loaded (slot %d, slow at %s%%, zone at %d%% or empty, window cut %d%%, prompt %s)",
    PLAYER_SLOT, tostring(SLOW_BELOW), ZONE_BELOW, math.floor(SKILL_CUT * 100 + 0.5),
    HIDE_PROMPT and "hidden" or "left alone"))
