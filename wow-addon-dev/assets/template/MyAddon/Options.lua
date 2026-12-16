-- Options live in the game's own Settings panel (Esc > Options > AddOns) so they look,
-- search, and reset like every other setting. Each control is bound straight to a key in
-- the saved-variable table; the callback is where a change takes effect.
local _, ns = ...
local L = ns.L

local category

function ns.InitOptions()
    local db = ns.db
    category = Settings.RegisterVerticalLayoutCategory(L["ADDON_TITLE"])

    do
        local setting = Settings.RegisterAddOnSetting(category, "MyAddon_Enabled", "enabled", db,
            Settings.VarType.Boolean, L["OPT_ENABLED"], true)
        Settings.CreateCheckbox(category, setting, L["OPT_ENABLED_TIP"])
    end

    do
        local setting = Settings.RegisterAddOnSetting(category, "MyAddon_Scale", "scale", db,
            Settings.VarType.Number, L["OPT_SCALE"], 1.0)
        local options = Settings.CreateSliderOptions(0.6, 1.6, 0.05)
        options:SetLabelFormatter(MinimalSliderWithSteppersMixin.Label.Right, function(value)
            return FormatPercentage(value)
        end)
        Settings.CreateSlider(category, setting, options, L["OPT_SCALE_TIP"])
        setting:SetValueChangedCallback(function(_, value)
            ns.ApplyScale(value)
        end)
    end

    do
        local setting = Settings.RegisterAddOnSetting(category, "MyAddon_Sort", "sort", db,
            Settings.VarType.Number, L["OPT_SORT"], 1)
        local function GetOptions()
            local container = Settings.CreateControlTextContainer()
            container:Add(1, L["SORT_NAME"])
            container:Add(2, L["SORT_RECENT"])
            return container:GetData()
        end
        Settings.CreateDropdown(category, setting, GetOptions, L["OPT_SORT_TIP"])
        setting:SetValueChangedCallback(function()
            ns.RefreshMainFrame()
        end)
    end

    Settings.RegisterAddOnCategory(category)
end

function ns.OpenOptions()
    -- The Settings panel is protected while in combat.
    ns.RunOutOfCombat(function()
        Settings.OpenToCategory(category:GetID())
    end)
end
