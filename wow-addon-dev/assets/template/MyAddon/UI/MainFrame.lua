-- Main window. Built lazily on first open (no cost at login), dressed in Blizzard's own
-- panel template so it matches the default UI, and it behaves like a native window:
-- drag to move, Esc to close, remembers its position, stays on screen.
local _, ns = ...
local L = ns.L

local ROW_HEIGHT = 22
local frame

local function SavePosition(self)
    local point, _, _, x, y = self:GetPoint(1)
    local w = ns.db.window
    w.point, w.x, w.y = point, x, y
end

local function InitRow(row, entry)
    -- Rows are pooled and reused while scrolling: create children once, then only update.
    if not row.Text then
        row.Text = row:CreateFontString(nil, "ARTWORK", "GameFontHighlight")
        row.Text:SetPoint("LEFT", 8, 0)
        row.Text:SetPoint("RIGHT", -8, 0)
        row.Text:SetJustifyH("LEFT")
        row.Text:SetWordWrap(false)
        local hl = row:CreateTexture(nil, "HIGHLIGHT")
        hl:SetAllPoints()
        hl:SetColorTexture(1, 1, 1, 0.08)
    end
    row.Text:SetText(entry.name)
end

local function Build()
    -- A global name is required for UISpecialFrames (Esc to close).
    frame = CreateFrame("Frame", "MyAddonMainFrame", UIParent, "DefaultPanelTemplate")
    frame:SetSize(360, 420)
    frame:SetTitle(L["ADDON_TITLE"])
    frame:SetFrameStrata("MEDIUM")
    frame:SetToplevel(true)
    frame:SetClampedToScreen(true)
    frame:Hide()
    tinsert(UISpecialFrames, frame:GetName())

    local close = CreateFrame("Button", nil, frame, "UIPanelCloseButtonDefaultAnchors")
    frame.CloseButton = close

    frame:SetMovable(true)
    frame:EnableMouse(true)
    frame:RegisterForDrag("LeftButton")
    frame:SetScript("OnDragStart", frame.StartMoving)
    frame:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        SavePosition(self)
    end)
    frame:SetScript("OnShow", function()
        PlaySound(SOUNDKIT.IG_CHARACTER_INFO_OPEN)
        ns.RefreshMainFrame()
    end)
    frame:SetScript("OnHide", function()
        PlaySound(SOUNDKIT.IG_CHARACTER_INFO_CLOSE)
    end)

    local w = ns.db.window
    frame:SetPoint(w.point, UIParent, w.point, w.x, w.y)
    frame:SetScale(ns.db.scale)

    -- Virtualised list: only the visible rows exist, so 10 entries and 10,000 cost the same.
    local scrollBar = CreateFrame("EventFrame", nil, frame, "MinimalScrollBar")
    scrollBar:SetPoint("TOPRIGHT", -10, -32)
    scrollBar:SetPoint("BOTTOMRIGHT", -10, 12)

    local scrollBox = CreateFrame("Frame", nil, frame, "WowScrollBoxList")
    scrollBox:SetPoint("TOPLEFT", 10, -28)
    scrollBox:SetPoint("BOTTOMRIGHT", scrollBar, "BOTTOMLEFT", -6, 0)

    local view = CreateScrollBoxListLinearView()
    view:SetElementExtent(ROW_HEIGHT)
    view:SetElementInitializer("Button", InitRow)
    ScrollUtil.InitScrollBoxListWithScrollBar(scrollBox, scrollBar, view)
    frame.ScrollBox = scrollBox

    -- Empty state: say what the window is for instead of showing a blank box.
    local empty = frame:CreateFontString(nil, "ARTWORK", "GameFontDisableLarge")
    empty:SetPoint("CENTER", scrollBox)
    empty:SetWidth(260)
    empty:SetText(L["EMPTY_STATE"])
    frame.EmptyText = empty
end

function ns.RefreshMainFrame()
    if not frame or not frame:IsShown() then
        return -- nothing visible to update; OnShow refreshes when it opens
    end
    local list = {}
    for i, entry in ipairs(ns.db.entries) do
        list[i] = entry
    end
    if ns.db.sort == 1 then
        table.sort(list, function(a, b) return a.name < b.name end)
    else
        table.sort(list, function(a, b) return a.time > b.time end)
    end
    frame.ScrollBox:SetDataProvider(CreateDataProvider(list), ScrollBoxConstants.RetainScrollPosition)
    frame.EmptyText:SetShown(#list == 0)
end

function ns.ApplyScale(scale)
    if frame then
        frame:SetScale(scale)
    end
end

function ns.ToggleMainFrame()
    if not ns.db.enabled then
        return
    end
    if not frame then
        Build()
    end
    frame:SetShown(not frame:IsShown())
end
