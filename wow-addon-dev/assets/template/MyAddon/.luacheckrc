-- luacheck config: WoW runs Lua 5.1 and every addon shares one global table, so the
-- most valuable lint is "you created or read a global you did not mean to".
std = "lua51"
max_line_length = 120
exclude_files = { "Libs/", ".release/" }
ignore = {
    "212/self", -- unused self in methods
    "212/_.*",  -- unused arguments named _ or _something
}

-- Globals this addon defines on purpose.
globals = {
    "MyAddonDB",
    "SLASH_MYADDON1",
    "SlashCmdList",
    "MyAddon_OnAddonCompartmentClick",
    "MyAddon_OnAddonCompartmentEnter",
    "MyAddon_OnAddonCompartmentLeave",
}

-- Client globals this addon reads. Add names as you use them; a typo then shows up as
-- "accessing undefined variable" instead of a nil error in game.
read_globals = {
    -- Lua extensions
    "strtrim", "strsplit", "tinsert", "tremove", "wipe", "format", "date", "time",
    -- frames and widgets
    "CreateFrame", "UIParent", "GameTooltip", "UISpecialFrames", "PlaySound", "SOUNDKIT",
    -- shared utilities
    "Settings", "MinimalSliderWithSteppersMixin", "FormatPercentage",
    "CreateScrollBoxListLinearView", "ScrollUtil", "ScrollBoxConstants", "CreateDataProvider",
    "MenuUtil", "EventRegistry", "EventUtil", "Mixin", "CreateFromMixins",
    -- API
    "InCombatLockdown", "GetLocale", "GetTime", "C_Timer", "C_AddOns",
    "issecretvalue", "canaccessvalue",
}
