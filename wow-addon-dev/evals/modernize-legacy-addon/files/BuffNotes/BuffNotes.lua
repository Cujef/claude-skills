BuffNotesDB = BuffNotesDB or { enabled = true, spellID = 1459 }
local version = GetAddOnMetadata("BuffNotes", "Version")

local icon = CreateFrame("Button", "BuffNotesIcon", UIParent)
icon:SetSize(40, 40)
icon:SetPoint("CENTER", 0, -150)
icon.tex = icon:CreateTexture(nil, "ARTWORK")
icon.tex:SetAllPoints()
icon:RegisterForClicks("RightButtonUp")

local function Update()
    local name, _, tex = GetSpellInfo(BuffNotesDB.spellID)
    icon.tex:SetTexture(tex)
    found = false
    for i = 1, 40 do
        local buffName, _, _, _, _, _, _, _, _, id = UnitBuff("player", i)
        if not buffName then break end
        if id == BuffNotesDB.spellID then found = true end
    end
    icon.tex:SetDesaturated(not found)
    icon:SetAlpha(found and 1 or 0.4)
    icon:SetShown(BuffNotesDB.enabled)
end

local menuFrame = CreateFrame("Frame", "BuffNotesMenu", UIParent, "UIDropDownMenuTemplate")
icon:SetScript("OnClick", function(self)
    local menu = {
        { text = "BuffNotes v" .. version, isTitle = true, notCheckable = true },
        { text = "Enabled", checked = BuffNotesDB.enabled, func = function()
            BuffNotesDB.enabled = not BuffNotesDB.enabled; Update() end },
        { text = "Options", notCheckable = true, func = function()
            InterfaceOptionsFrame_OpenToCategory("BuffNotes") end },
    }
    EasyMenu(menu, menuFrame, "cursor", 0, 0, "MENU")
end)

local panel = CreateFrame("Frame")
panel.name = "BuffNotes"
local cb = CreateFrame("CheckButton", nil, panel, "InterfaceOptionsCheckButtonTemplate")
cb:SetPoint("TOPLEFT", 16, -16)
cb.Text:SetText("Enable BuffNotes")
cb:SetScript("OnClick", function(self) BuffNotesDB.enabled = self:GetChecked(); Update() end)
panel:SetScript("OnShow", function() cb:SetChecked(BuffNotesDB.enabled) end)
InterfaceOptions_AddCategory(panel)

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("UNIT_AURA")
f:SetScript("OnEvent", function(self, event, unit)
    if event == "UNIT_AURA" and unit ~= "player" then return end
    Update()
end)
