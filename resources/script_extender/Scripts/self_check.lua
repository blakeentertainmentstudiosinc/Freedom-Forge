-- self_check.lua
-- Logs whether the things the other scripts rely on are where they should be.
-- Read-only and independent of the other scripts.

local W = wwe2k26

local function line(ok, what) W.log(string.format("self_check: %s %s", ok and "ok  " or "FAIL", what)) end

local opts = W.options()
line(#opts == 165, string.format("%d option names known (expected 165)", #opts))

local mode = W.option("GP_StaminaMode")
if mode == nil then
    line(true, "settings object not created yet (normal on the title screen)")
else
    local diff = W.option("GP_Difficulty")
    line(mode >= 0 and mode <= 2 and diff >= 0 and diff <= 3,
        string.format("settings readable: GP_StaminaMode=%d GP_Difficulty=%d", mode, diff))
    local s = W.option("AI_Stamina_Rt")
    line(s >= 0 and s <= 100, string.format("balancing sliders readable: AI_Stamina_Rt=%d", s))
end

for _, name in ipairs({ "WRESTLER_array", "g_reversal_window_start", "fn_stamina_set" }) do
    local addr = W.resolve(W.offset(name))
    line(W.readable(addr, 8), string.format("%s at 0x%X is mapped", name, addr))
end

line(true, W.in_match() and string.format("in a match: slot 0 stamina %.1f", W.stamina(0))
                         or "not in a match")
