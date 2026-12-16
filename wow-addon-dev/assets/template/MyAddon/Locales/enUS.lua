-- Every player-facing string lives here so translators touch one file.
-- Other locales copy this file, guard with `if GetLocale() ~= "deDE" then return end`,
-- and overwrite keys. Missing keys fall back to the key itself (see metatable).
local _, ns = ...

local L = setmetatable({}, {
    __index = function(t, key)
        rawset(t, key, key)
        return key
    end,
})
ns.L = L

L["ADDON_TITLE"] = "MyAddon"
L["OPT_ENABLED"] = "Enable MyAddon"
L["OPT_ENABLED_TIP"] = "Turn every feature of MyAddon on or off."
L["OPT_SCALE"] = "Window scale"
L["OPT_SCALE_TIP"] = "Size of the MyAddon window, relative to your UI scale."
L["OPT_SORT"] = "Sort order"
L["OPT_SORT_TIP"] = "How entries in the window are ordered."
L["SORT_NAME"] = "By name"
L["SORT_RECENT"] = "Most recent first"
L["EMPTY_STATE"] = "Nothing here yet.\nEntries appear as you play."
L["COMPARTMENT_TIP"] = "Left-click to open the window.\nRight-click for options."
L["IN_COMBAT"] = "MyAddon: that will happen when you leave combat."
L["SLASH_HELP"] = "/myaddon - toggle window, /myaddon options - open settings"
