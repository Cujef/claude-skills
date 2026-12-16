-- Core: namespace, saved variables, events, slash command, minimap compartment entry.
-- `...` gives every file in the TOC the same (addonName, namespace) pair. The namespace
-- table is the addon's private scope; nothing here leaks into the shared global table
-- except the names the client itself must look up (saved variables, slash commands,
-- compartment handlers).
local ADDON_NAME, ns = ...
local L = ns.L

-- Defaults double as the schema. New keys added in later versions are filled in on load;
-- keys the user already set are never overwritten.
local DEFAULTS = {
    schema = 1,
    enabled = true,
    scale = 1.0,
    sort = 1,
    window = { point = "CENTER", x = 0, y = 0 },
    entries = {},
}

local function ApplyDefaults(dst, src)
    for key, value in pairs(src) do
        if type(value) == "table" then
            if type(dst[key]) ~= "table" then
                dst[key] = {}
            end
            ApplyDefaults(dst[key], value)
        elseif dst[key] == nil then
            dst[key] = value
        end
    end
    return dst
end

local function Migrate(db)
    -- Change stored data shape here, one step per schema bump, never by wiping the table:
    -- if db.schema < 2 then ... db.schema = 2 end
end

-- Work that touches protected frames cannot run in combat. Queue it and replay on regen.
local afterCombat = {}
function ns.RunOutOfCombat(fn)
    if InCombatLockdown() then
        afterCombat[#afterCombat + 1] = fn
        print(L["IN_COMBAT"])
    else
        fn()
    end
end

local events = CreateFrame("Frame")
events:SetScript("OnEvent", function(self, event, ...)
    return ns[event](ns, ...)
end)

function ns:ADDON_LOADED(name)
    if name ~= ADDON_NAME then
        return
    end
    events:UnregisterEvent("ADDON_LOADED")

    -- Saved variables exist only from this event onward; reading them at file scope
    -- sees nil on a fresh install and stale data never.
    MyAddonDB = ApplyDefaults(MyAddonDB or {}, DEFAULTS)
    Migrate(MyAddonDB)
    ns.db = MyAddonDB

    ns.InitOptions()
end

function ns:PLAYER_REGEN_ENABLED()
    for i = 1, #afterCombat do
        afterCombat[i]()
        afterCombat[i] = nil
    end
end

events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("PLAYER_REGEN_ENABLED")

-- Slash command -----------------------------------------------------------------------
SLASH_MYADDON1 = "/myaddon"
SlashCmdList.MYADDON = function(msg)
    msg = strtrim(msg or ""):lower()
    if msg == "options" or msg == "config" then
        ns.OpenOptions()
    elseif msg == "" then
        ns.ToggleMainFrame()
    else
        print(L["SLASH_HELP"])
    end
end

-- Addon compartment (the minimap dropdown). The client calls these by global name, so
-- they are the few deliberate globals, prefixed with the addon name.
function MyAddon_OnAddonCompartmentClick(_, buttonName)
    if buttonName == "RightButton" then
        ns.OpenOptions()
    else
        ns.ToggleMainFrame()
    end
end

function MyAddon_OnAddonCompartmentEnter(_, menuButton)
    GameTooltip:SetOwner(menuButton, "ANCHOR_LEFT")
    GameTooltip:SetText(L["ADDON_TITLE"])
    GameTooltip:AddLine(L["COMPARTMENT_TIP"], 1, 1, 1, true)
    GameTooltip:Show()
end

function MyAddon_OnAddonCompartmentLeave()
    GameTooltip:Hide()
end
