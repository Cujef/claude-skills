# Addon structure and modern API patterns

How an addon is put together and which built-in systems to use for common jobs. Each
pattern names the Blizzard source file that is the authoritative example; open it with
`scripts/wowapi.py grep` when you need details beyond what is here.

Contents: [TOC file](#toc-file) · [Lifecycle events](#lifecycle-events) ·
[Saved variables](#saved-variables) · [Settings panel](#settings-panel) · [Menus](#menus) ·
[Lists](#lists) · [Tooltips](#tooltips) · [Entry points](#entry-points) ·
[Addon communication](#addon-communication) · [Libraries](#libraries) ·
[Multiple game versions](#multiple-game-versions) · [Blizzard's own guides](#blizzards-own-guides)

## TOC file

`MyAddon/MyAddon.toc`: folder and file name must match exactly. Metadata lines start
with `## `, then files load top to bottom.

```
## Interface: 120107
## Title: MyAddon
## Notes: One sentence a player reads in the addon list.
## Author: Name
## Version: @project-version@
## Category: Utilities
## IconTexture: Interface\Icons\INV_Misc_Gear_01
## SavedVariables: MyAddonDB
## SavedVariablesPerCharacter: MyAddonCharDB
## OptionalDeps: LibStub, LibSharedMedia-3.0
## AddonCompartmentFunc: MyAddon_OnAddonCompartmentClick

Libs\LibStub\LibStub.lua
Locales\enUS.lua
Core.lua
```

- **Interface** must equal the live build's number or players see "out of date". Get it
  from `wowapi.py version`, never from memory. Several values may be comma-separated to
  support multiple game versions from one file.
- **Category** groups the addon in the list; `Group` nests companion addons under a parent.
- **LoadOnDemand: 1** plus `C_AddOns.LoadAddOn("MyAddon_Options")` keeps heavy optional
  parts out of login time. **Dependencies** hard-requires another addon; **OptionalDeps**
  only orders loading.
- Custom fields need an `X-` prefix (`## X-Website:`); read with `C_AddOns.GetAddOnMetadata`.
- A listed file that does not exist is skipped silently, and a file not listed never
  loads. `scripts/check_addon.py` catches both, plus path-case mismatches that work on
  Windows and break elsewhere.
- XML files may be listed too (templates, `Bindings.xml`). Prefer Lua for building frames;
  use XML when you need a named virtual template for ScrollBox rows or Settings controls.

## Lifecycle events

| Event | What is ready | Do here |
|---|---|---|
| file scope | Only the API and earlier files | Define functions, create the event frame |
| `ADDON_LOADED` (arg1 == your name) | Your saved variables | Apply defaults, migrate, register settings |
| `PLAYER_LOGIN` | Player identity, most game state; fires once | One-time setup needing player data |
| `PLAYER_ENTERING_WORLD(isInitialLogin, isReloadingUi)` | World, fires on every loading screen | Refresh zone-dependent state |
| `PLAYER_LOGOUT` | Last chance before variables are written | Final cleanup of saved data |

`EventUtil.ContinueOnAddOnLoaded("Blizzard_Collections", fn)` runs code when a
load-on-demand Blizzard addon appears, the safe way to hook UI that may not exist yet.
`EventRegistry:RegisterFrameEventAndCallback("EVENT", fn, owner)` is a frameless
alternative to an event frame.

## Saved variables

- Declared in the TOC, they are plain globals that the client fills in before
  `ADDON_LOADED` and serialises at logout/reload. Only tables, strings, numbers, and
  booleans survive: no functions, frames, or metatables.
- Keep one table per scope (`MyAddonDB` account-wide, `MyAddonCharDB` per character).
  Offer profiles only if players will really want different setups per character.
- Fill defaults by walking a defaults table and setting only missing keys (see
  `assets/template/MyAddon/Core.lua`). That way new options appear after an update and
  the player's choices are never overwritten.
- Store a `schema` number and migrate stepwise when the shape changes. Never wipe user
  data to fix a bug; a player who loses a configured UI uninstalls.
- Do not store what can be recomputed, anything sensitive, or unbounded logs.
- AceDB-3.0 is the standard library answer when profiles, per-spec/per-class/per-realm
  scopes, and defaults stripping are all needed.

## Settings panel

Register options in the game's Settings UI (Esc > Options > AddOns). Players expect to
find them there; it gives search, defaults buttons, and consistent controls for free.

```lua
local category = Settings.RegisterVerticalLayoutCategory("MyAddon")

local setting = Settings.RegisterAddOnSetting(category,
    "MyAddon_ShowIcons",      -- unique variable id
    "showIcons", MyAddonDB,   -- key and table the value is stored in
    Settings.VarType.Boolean, "Show icons", true)   -- type, label, default
Settings.CreateCheckbox(category, setting, "Tooltip explaining the consequence.")
setting:SetValueChangedCallback(function(_, value) ns.Refresh() end)

Settings.RegisterAddOnCategory(category)
-- later: Settings.OpenToCategory(category:GetID())
```

- Sliders: `Settings.CreateSliderOptions(min, max, step)`, optional
  `options:SetLabelFormatter(MinimalSliderWithSteppersMixin.Label.Right, fn)`, then
  `Settings.CreateSlider(category, setting, options, tooltip)`.
- Dropdowns: `Settings.CreateDropdown(category, setting, GetOptions, tooltip)` where
  `GetOptions` returns `container:GetData()` from `Settings.CreateControlTextContainer()`
  filled with `container:Add(value, label)`.
- Values not stored in a table (computed, or needing validation): `Settings.RegisterProxySetting(category, id, type, label, default, getter, setter)`.
- Subpages: `Settings.RegisterVerticalLayoutSubcategory(category, "Advanced")`.
- A fully custom page: build a frame and `Settings.RegisterCanvasLayoutCategory(frame, name)`.
  Reserve this for things the standard controls cannot express (a list editor, a preview).
- Register in `ADDON_LOADED`, after the saved table exists, since the setting binds to it.
- `Settings.OpenToCategory` calls `C_SettingsUtil.OpenSettingsPanel`, which is flagged
  `HasRestrictions` and does nothing when refused. Treat it as unavailable in combat:
  defer and tell the player.

Authoritative walkthrough: `Blizzard_Settings_Shared/Blizzard_ImplementationReadme.lua`.

## Menus

Context menus and dropdowns use the Menu system (11.0+). `UIDropDownMenu_*` still exists
but is the best-known source of taint, and `EasyMenu` is gone.

```lua
MenuUtil.CreateContextMenu(ownerFrame, function(owner, root)
    root:CreateTitle("MyAddon")
    root:CreateButton("Open window", function() ns.ToggleMainFrame() end)
    root:CreateCheckbox("Lock position",
        function() return ns.db.locked end,
        function() ns.db.locked = not ns.db.locked end)
    root:CreateDivider()
    local sub = root:CreateButton("Sort by")
    for value, label in ipairs({ "Name", "Recent" }) do
        sub:CreateRadio(label,
            function() return ns.db.sort == value end,
            function() ns.db.sort = value; ns.Refresh() end)
    end
end)
```

- A dropdown control: `CreateFrame("DropdownButton", nil, parent, "WowStyle1DropdownTemplate")`
  then `dropdown:SetupMenu(generator)`; the button text follows the selected radio.
- Element descriptions take `:SetEnabled(bool)`, `:SetTooltip(fn)`, `:AddInitializer(fn)`;
  long menus take `root:SetScrollMode(maxHeight)`.
- Add entries to Blizzard's menus (unit right-click and others) without taint via
  `Menu.ModifyMenu("MENU_UNIT_SELF", function(owner, root, contextData) ... end)`. Find
  tag names with `wowapi.py grep 'SetTag\("MENU_'`.

Authoritative walkthrough: `Blizzard_Menu/11_0_0_MenuImplementationGuide.lua`.

## Lists

Any list that can exceed a screenful uses ScrollBox: it creates only the visible rows and
recycles them, so cost does not grow with the data.

```lua
local scrollBox = CreateFrame("Frame", nil, parent, "WowScrollBoxList")
local scrollBar = CreateFrame("EventFrame", nil, parent, "MinimalScrollBar")
local view = CreateScrollBoxListLinearView()
view:SetElementExtent(22)                                 -- row height
view:SetElementInitializer("Button", function(row, data)  -- or a template name
    ...                                                   -- create children once, then update
end)
ScrollUtil.InitScrollBoxListWithScrollBar(scrollBox, scrollBar, view)
scrollBox:SetDataProvider(CreateDataProvider(arrayOfRows), ScrollBoxConstants.RetainScrollPosition)
```

- Rows are reused, so the initializer must set every visual property each time (including
  resetting ones a previous row changed).
- Mutate through the data provider (`:Insert`, `:Remove`, `:SetSortComparator`) and the
  list updates itself; do not rebuild it for one changed row.
- Variants: `CreateScrollBoxListGridView` (icon grids), `CreateTreeDataProvider` +
  `CreateScrollBoxListTreeListView` (collapsible groups), `ScrollUtil.AddSelectionBehavior`.
- `FauxScrollFrame` and `HybridScrollFrame` are legacy; do not start new code on them.

## Tooltips

- Your own widgets: `GameTooltip:SetOwner(self, "ANCHOR_RIGHT")`, then
  `GameTooltip_SetTitle(GameTooltip, title)`, `GameTooltip_AddNormalLine(GameTooltip, body, true)`
  (`true` wraps), `GameTooltip_AddInstructionLine` for "Click to..." hints,
  `GameTooltip_AddErrorLine` for why something is disabled, `GameTooltip:Show()`; hide in `OnLeave`.
- Game objects: `GameTooltip:SetItemByID`, `:SetSpellByID`, `:SetHyperlink(link)` so the
  player sees the real tooltip, with other addons' additions.
- Adding lines to item/spell/unit tooltips:
  `TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Item, function(tooltip, data) ... end)`.
  The old `OnTooltipSetItem` script hooks no longer fire. Keep the callback fast (it runs
  on every hover) and check `tooltip == GameTooltip` if you only mean the main tooltip.
  Unit tooltip data can be secret in combat.

## Entry points

Give players more than one way in, all optional:

- **Slash command**: `SLASH_MYADDON1 = "/myaddon"`; `SlashCmdList.MYADDON = function(msg) end`.
  Bare command toggles the main UI; unknown input prints short help.
- **Addon compartment** (the minimap dropdown): the three `AddonCompartmentFunc*` TOC
  fields name global functions called as `(addonName, buttonName)` for click and
  `(addonName, menuButtonFrame)` for enter/leave. No library, no minimap clutter.
- **Minimap button**: only as an opt-out extra, via LibDataBroker-1.1 + LibDBIcon-1.0, so
  broker displays and minimap-button collectors handle it.
- **Keybindings**: a `Bindings.xml` in the TOC plus `BINDING_HEADER_*` / `BINDING_NAME_*`
  globals; bindable actions appear in the game's Keybindings UI.
- **Settings panel** entry, as above.

## Addon communication

`C_ChatInfo.RegisterAddonMessagePrefix(prefix)` (16 chars max), send with
`C_ChatInfo.SendAddonMessage(prefix, text, "PARTY" | "RAID" | "GUILD" | "WHISPER", target)`,
receive on `CHAT_MSG_ADDON(prefix, text, channel, sender)`.

- Messages are capped at 255 bytes and throttled per prefix by the server; excess is
  dropped, and `SendAddonMessage` returns a result enum worth checking. Use AceComm-3.0 /
  ChatThrottleLib for anything chatty or multi-part.
- Serialise with the built-ins: `C_EncodingUtil.SerializeCBOR` → `CompressString` →
  `EncodeBase64` (also used for import/export strings). These replace bundling
  LibSerialize/LibDeflate in new retail-only addons.
- Sending is restricted in instances and combat-related states since 12.0
  (`C_ChatInfo.InChatMessagingLockdown()`), and messages can never contain secret
  values. Design sync to happen out of combat and to tolerate loss.
- Everything received is untrusted input from another player. Validate it.

## Libraries

Embed with LibStub in `Libs/`, fetched by the packager (`.pkgmeta` externals), not
committed. Add a library when it removes real work, not by default.

| Need | Library |
|---|---|
| Profiles and scoped saved variables | AceDB-3.0 (+ AceDBOptions-3.0) |
| Large declarative options trees | AceConfig-3.0 (registers into Settings) |
| Shared fonts / bar textures / sounds chosen by the player | LibSharedMedia-3.0 |
| Minimap button and broker feeds | LibDataBroker-1.1, LibDBIcon-1.0 |
| Throttled, multi-part addon messages | AceComm-3.0, ChatThrottleLib |
| Movable frames integrated with Edit Mode | LibEditMode |
| Unit frames | oUF (framework; already secret-aware) |

A small addon needs none of these: the template in `assets/template/` is dependency-free.
Check that a library has a release supporting the current Interface before depending on
it; several older ones were not updated for 12.0.

## Multiple game versions

Retail and the Classic flavors have different APIs and Interface numbers. Decide scope
first; retail-only is a legitimate answer and halves the test burden.

- One TOC with `## Interface: 120107, 50504, 11509` (numbers from `wowapi.py sync --branch
  classic` etc. then `version`), or per-flavor files `MyAddon_Mainline.toc`,
  `MyAddon_Mists.toc`, `MyAddon_Vanilla.toc`, which win over the plain TOC on that client.
- Per-file conditions inside a TOC: `Compat\Classic.lua [AllowLoadGameType vanilla, tbc, wrath, cata, mists]`,
  `Retail.lua [AllowLoadGameType mainline]`.
- In code, branch on capability, not version: `if C_Secrets and C_Secrets.HasSecretRestrictions() then`,
  `if Settings and Settings.RegisterAddOnSetting then`. `WOW_PROJECT_ID == WOW_PROJECT_MAINLINE`
  and `LE_EXPANSION_LEVEL_CURRENT` exist for the rare flavor-specific case.
- Verify each API on each target branch: `wowapi.py sync --branch classic_era` then
  `wowapi.py exists <name>`. Sync back to `live` afterwards.

## Blizzard's own guides

The UI source contains implementation notes written for addon authors. They outrank any
third-party tutorial:

- `Blizzard_Settings_Shared/Blizzard_ImplementationReadme.lua` (settings)
- `Blizzard_Menu/11_0_0_MenuImplementationGuide.lua` (menus and dropdowns)
- `Blizzard_Deprecated/11_0_0_SpellBookAPITransitionGuide.lua` (old spell API → `C_Spell` / `C_SpellBook`)
- `Blizzard_Deprecated/**/Deprecated_*.lua` (each patch's renamed functions, with the new name on the right-hand side)
- `Blizzard_APIDocumentationGenerated/` (every documented function, event, enum, and structure)

Read one with e.g. `git -C ~/.cache/wow-ui-source show HEAD:Interface/AddOns/Blizzard_Menu/11_0_0_MenuImplementationGuide.lua`
or open the file in the clone directly.
