# Secret values, taint, and combat lockdown

The three security systems that decide what an addon is allowed to do. Almost every
"works out of combat, explodes in a raid" bug comes from one of them. Read this before
touching unit health/power, auras, cooldowns, cast bars, nameplates, unit frames, action
buttons, or anything that reacts to combat.

Contents: [Secret values](#secret-values-120) · [Designing around secrets](#designing-around-secrets) ·
[What is gone](#what-is-gone-for-good) · [Taint](#taint) · [Combat lockdown](#combat-lockdown) ·
[Secure templates](#secure-templates) · [Testing](#testing)

Everything here was checked against build 12.1.7. The rules have moved in every 12.x
patch, so confirm the specific function with `scripts/wowapi.py api <name>` before
relying on it. Its flags are the ground truth; this page explains how to read them.

## Secret values (12.0+)

Since Midnight (12.0), Blizzard hides real-time combat information from addon logic while
still letting addons display it. A function that reveals combat state returns a *secret
value*: an opaque wrapper around the real number, string, or boolean.

Addon code may store a secret, pass it along, and hand it to certain widget methods.
It may not look inside. Each of these raises a Lua error when the operand is secret:

```lua
local hp = UnitHealth("target")           -- secret while restrictions are active
if hp < 1000 then end                     -- error: compare
local pct = hp / UnitHealthMax("target")  -- error: arithmetic
local s = "HP " .. hp                     -- error: concatenate
local t = {}; t[hp] = true                -- error: table key
if UnitIsUnit("target", "focus") then end -- error: boolean test on a secret
```

These work, because the widget does the reading on the C side:

```lua
healthBar:SetMinMaxValues(0, UnitHealthMax("target"))
healthBar:SetValue(UnitHealth("target"))
nameText:SetText(UnitName("target"))
countText:SetText(C_UnitAuras.GetAuraApplicationDisplayCount(unit, auraInstanceID))
```

### When values are secret

Secrecy is state-dependent. `Enum.AddOnRestrictionType` lists the states: `Combat`,
`Encounter`, `ChallengeMode`, `PvPMatch`, `Map`, `Chat`. Query one with
`C_RestrictedActions.IsAddOnRestrictionActive(Enum.AddOnRestrictionType.Combat)` and
react to changes with the `ADDON_RESTRICTION_STATE_CHANGED` event (fires before a
restriction activates and after it lifts). `C_Secrets` has finer predicates
(`ShouldAurasBeSecret()`, `ShouldCooldownsBeSecret()`, `ShouldSpellCooldownBeSecret(id)`,
`ShouldUnitHealthMaxBeSecret(unit)`, and more).

The same call can therefore return a plain number in town and a secret on a boss. Code
that only gets tested out of combat will pass every test and then error for every user.
Treat a secret-capable return as secret always, unless a guard proves otherwise:

```lua
local hp = UnitHealth(unit)
if not issecretvalue(hp) then
    -- plain number here; logic is allowed
end
```

`issecretvalue(v)` and `canaccessvalue(v)` are globals. `InCombatLockdown()` is not a
substitute guard: secrecy and lockdown are different states with different triggers.

### Reading the flags

`wowapi.py api <name>` prints the flags from Blizzard's documentation:

| Flag | Meaning for addon code |
|---|---|
| `SecretReturns`, `SecretWhen...Restricted` | Return value can be secret. Display only. |
| `SecretPayloads` (events) | Event arguments can be secret. |
| `SecretArguments=AllowedWhenTainted` | Safe sink: accepts secrets from addons. |
| `SecretArguments=AllowedWhenUntainted` | Only Blizzard code may pass secrets. Addons passing one get an error. |
| `SecretArguments=NotAllowed` | Never accepts secrets (e.g. `C_ChatInfo.SendAddonMessage`). |
| `SecretArgumentsAddAspect=...` | The widget remembers it holds a secret; its matching getter (`GetValue`, `GetText`, `GetAlpha`) then returns a secret too. |
| `SecretWhenCurveSecret` | Result is secret if the curve you passed was built from secrets. |
| `RequiresNonSecretAura` | Lookup only succeeds while that aura is not secret; otherwise it returns nil, which looks identical to "not present". |
| `Environment=SecureOnly` | Not callable by addons at all. |

The second row is the one that surprises people: most of the API (about 3,700 functions)
rejects secret arguments from addons. A secret can go to a display sink and nowhere else.

### Safe sinks worth knowing

- Text: `FontString:SetText`, `:SetFormattedText`, `:SetTextColor`
- Bars: `StatusBar:SetValue`, `:SetMinMaxValues`, `:SetStatusBarColor`
- Textures: `Texture:SetTexture`, `:SetAtlas`, `:SetVertexColor`, `:SetDesaturated`, `:SetTexCoord`
- Visibility by secret boolean: `Region:SetAlpha`, `:SetAlphaFromBoolean(bool, alphaIfTrue, alphaIfFalse)`,
  `:SetVertexColorFromBoolean(bool, colorIfTrue, colorIfFalse)`
- Formatting to a (still secret) string: `AbbreviateNumbers`, `AbbreviateLargeNumbers`,
  `BreakUpLargeNumbers`, `C_StringUtil.TruncateWhenZero`, `C_StringUtil.WrapString`,
  `WrapTextInColorCode`
- Spell lookups by secret ID: most of `C_Spell.*` (`GetSpellName`, `GetSpellTexture`, `GetSpellInfo`)
- Identity for display: `UnitName`, `GetPlayerInfoByGUID`, `C_ClassColor.GetClassColor`
- Speech: `C_VoiceChat.SpeakText`

## Designing around secrets

Blizzard added purpose-built APIs so common displays never need the raw number. Reach for
these first; falling back to "skip the feature when secret" should be the last resort.

**Percent bars and threshold colours.** `UnitHealthPercent(unit, usePredicted, curve)` and
`UnitPowerPercent(unit, powerType, unmodified, curve)` do the division engine-side. Pass a
curve to map the percentage to something displayable. `CurveConstants.ScaleTo100`,
`.ZeroToOne`, `.Reverse`, `.ReverseTo100` are prebuilt; build custom ones once at load:

```lua
-- Built once at load. A Step curve does no interpolation: the result is the value of the
-- last point whose x is <= the input ("points promote on exact matches"), so exactly 30%
-- is already green here. Input is a fraction, 0 to 1.
local hpColor = C_CurveUtil.CreateColorCurve()
hpColor:SetType(Enum.LuaCurveType.Step)
hpColor:AddPoint(0.0, CreateColor(0.9, 0.1, 0.1))   -- below 30%: red
hpColor:AddPoint(0.3, CreateColor(0.1, 0.8, 0.1))   -- 30% and above: green

local function UpdateHealth(bar, unit)
    bar:SetMinMaxValues(0, UnitHealthMax(unit))
    bar:SetValue(UnitHealth(unit))                                   -- length
    local color = UnitHealthPercent(unit, true, hpColor)             -- colour object
    bar:GetStatusBarTexture():SetVertexColor(color:GetRGB())
    bar.Text:SetFormattedText("%d%%",                                -- "42%"
        UnitHealthPercent(unit, true, CurveConstants.ScaleTo100))
end
```

"Turn red below 30%" is a step curve, not an `if`: the decision happens in the engine and
Lua never sees the number. Leave the curve type at its default (linear) for a smooth
gradient instead. `SetFormattedText` is flagged as accepting secret arguments, so the
format happens engine-side; `"%d"` truncates, which keeps the text consistent with the
threshold. Blizzard's own UI has no caller that combines a colour curve with
`UnitHealthPercent`, so list "colour and text update correctly in combat" first in the
user's test steps for code like this.

**Missing health / deficit text.** `UnitHealthMissing(unit)` instead of max minus current.

**Durations: auras, cooldowns, casts.** Never compute `expirationTime - GetTime()`. Get a
duration object and give it to a widget, which animates it without Lua seeing the numbers:

```lua
local dur = C_UnitAuras.GetAuraDuration(unit, auraInstanceID)
cooldownFrame:SetCooldownFromDurationObject(dur)      -- swipe
statusBar:SetTimerDuration(dur)                       -- draining/filling bar
local cd = C_Spell.GetSpellCooldownDuration(spellID)  -- same idea for spell cooldowns
```

For countdown text, `C_DurationUtil.CreateDurationTextBinding()` keeps a FontString
updated from a duration object. `duration:EvaluateRemainingPercent(curve)` drives
colour/alpha from time left.

**Auras.** Fields of `AuraData` (`spellId`, `name`, `duration`, `applications`,
`expirationTime`) can be secret, so Lua-side filtering by name or spell ID stops working
in combat. Filter in the engine instead: pass filter strings (`"HELPFUL|PLAYER"`,
`"HARMFUL|RAID"`) to `C_UnitAuras.GetUnitAuraInstanceIDs(unit, filter, maxCount, sortRule)`
or `GetAuraDataByIndex`, then display by instance ID: icon through `SetTexture(aura.icon)`,
stacks through `GetAuraApplicationDisplayCount`, time through `GetAuraDuration`.
`C_UnitAuras.IsAuraFilteredOutByInstanceID` tests an aura against a filter string.

Tracking one known buff by ID (`C_UnitAuras.GetPlayerAuraBySpellID(id)`,
`GetUnitAuraBySpellID`) is flagged `RequiresNonSecretAura`: while that aura is secret the
call returns nil even if the buff is up. Whether a given spell's aura is ever hidden is a
per-spell property: ask `C_Secrets.ShouldSpellAuraBeSecret(spellID)` at the time of the
check. If it says true, the honest display is "unknown" (keep the last known state, dim
the icon), never "missing".

**Show/hide on a secret condition.** A frame cannot be `Show()`n based on a secret
boolean, because `if` cannot test it. Use `SetAlphaFromBoolean` instead.

**Out-of-combat logic stays possible.** Snapshot what you need while values are readable
(talents, known spells, max health at rest), and make in-combat code pure display.

**Product honesty.** If a requested feature is "decide something from live combat data"
(rotation helpers, automatic callouts from enemy casts, custom damage parsing), the client
now forbids it by design. Say so plainly and offer what is possible: display-only versions,
the built-in Cooldown Viewer / damage meter / encounter timeline data
(`C_CooldownViewer`, `C_DamageMeter`, `C_EncounterTimeline`), or out-of-combat analysis.
Do not write code that pretends to work.

## What is gone for good

- `COMBAT_LOG_EVENT_UNFILTERED` and `CombatLogGetCurrentEventInfo()`: addons can no
  longer read combat log events (`C_CombatLog.IsCombatLogRestricted()`; the reader moved
  to a secure-only namespace). Use unit events (`UNIT_HEALTH`, `UNIT_AURA`,
  `UNIT_SPELLCAST_*`) for display and `C_DamageMeter` for totals.
- Addon messages during restricted chat states: check
  `C_ChatInfo.InChatMessagingLockdown()`; messages cannot carry secrets in any state.
- All pre-11.0 global shims (`GetSpellInfo`, `UnitAura`, `GetItemInfo`,
  `IsAddOnLoaded`, ...). `scripts/check_addon.py` flags them with replacements.

## Taint

Every value and every execution path is either *secure* (originated in Blizzard code) or
*tainted* (touched by addon code). Taint spreads: when secure code reads a value an addon
wrote, that execution becomes tainted and will be refused by protected functions. The
visible symptom is "Interface action failed because of an AddOn" or an
`ADDON_ACTION_BLOCKED` event, often blamed on an innocent addon and often far from the cause.

How addons spread taint, and what to do instead:

| Don't | Why | Do |
|---|---|---|
| Replace a Blizzard function (`OldFn = Fn; Fn = function...`) | Every later caller runs tainted | `hooksecurefunc(tbl, "Fn", postHook)`: runs after, cannot change the result, does not taint |
| Write fields onto Blizzard frames or tables (`PlayerFrame.myFlag = true`) | Secure code reading the field becomes tainted | Keep your state in your own table keyed by the frame |
| `frame:SetScript` on a Blizzard frame | Replaces the secure handler | `frame:HookScript("OnShow", fn)` |
| Reparent, re-anchor, or hide protected Blizzard frames | Protected-frame operations taint and are blocked in combat | Build your own frame, or use Edit Mode / documented systems |
| Call `UIDropDownMenu_*` on shared dropdowns | Classic taint source | `MenuUtil.CreateContextMenu` and `Menu.ModifyMenu` |
| Leak a global whose name Blizzard uses (`text`, `name`, `_`, `info`, `button`) | Secure code reads your tainted global | `local` everything; lint for globals |

Accidental globals are the most common cause, which is why the checker and `.luacheckrc`
treat every unintended global as a defect and not a style issue.

Debug with `/console taintLog 1` (writes `Logs/taint.log` on logout; `2` is verbose),
then search the log for the blocked action and read upward to the first addon named.

## Combat lockdown

While `InCombatLockdown()` is true (from `PLAYER_REGEN_DISABLED` to
`PLAYER_REGEN_ENABLED`), addon code cannot, on *protected* frames (secure buttons, unit
frames, anything inheriting a `Secure*` template, and frames anchored to them): `Show`,
`Hide`, `SetPoint`, `SetSize`, `SetParent`, `SetAttribute`, or create new ones.
Unprotected frames (your own windows, text, bars) are unaffected.

Pattern: do protected work out of combat, defer if asked during combat.

```lua
local pending
local function ApplyLayout() ... end             -- touches secure frames

local function RequestLayout()
    if InCombatLockdown() then pending = true return end
    ApplyLayout()
end
-- on PLAYER_REGEN_ENABLED: if pending then pending = nil; ApplyLayout() end
```

Tell the player when something is deferred; silent no-ops read as bugs.

Anchoring an unprotected frame *to* a protected one is fine. Anchoring a protected frame
to an unprotected one makes the unprotected frame implicitly protected, which then breaks
`Show`/`Hide` on your own UI in combat. Keep the two trees separate.

## Secure templates

For clickable things that cast, target, or use items, Blizzard runs the action for you
from attributes set out of combat:

```lua
local btn = CreateFrame("Button", "MyAddonCastButton", UIParent, "SecureActionButtonTemplate")
btn:RegisterForClicks("AnyDown", "AnyUp")
btn:SetAttribute("type", "spell")      -- also "item", "macro", "target", "focus"
btn:SetAttribute("spell", 116)         -- IDs survive localisation; names do not
```

- Visibility that must change in combat: `RegisterStateDriver(frame, "visibility",
  "[combat] show; hide")` using macro conditionals, set up out of combat.
- Unit frames: `SecureUnitButtonTemplate` with `unit` attribute plus
  `RegisterUnitWatch(frame)`; group frames use `SecureGroupHeaderTemplate`.
- In-combat reactive logic: `SecureHandlerStateTemplate` /
  `SecureHandlerAttributeTemplate` run restricted Lua snippets (`_onstate-*`,
  `SetFrameRef`). The restricted environment has no access to game state beyond what
  attributes and state drivers give it. It is hard to get right; search Blizzard's code
  for a working example first (`wowapi.py grep 'SecureHandler' -g '*.lua'`).

## Testing

Out-of-combat testing proves nothing about combat code.

- `/console scriptErrors 1` so errors show. Recommend BugSack + BugGrabber to users
  reporting problems; they capture full stacks and locals.
- Force restrictions without a boss. These CVars are reported by addon authors and are
  not in the UI source, so confirm they exist in the current client
  (`/dump C_CVar.GetCVar("secretCombatRestrictionsForced")` returning non-nil):
  `/console secretCombatRestrictionsForced 1`, `/console secretEncounterRestrictionsForced 1`.
  Set back to 0 afterwards.
- Otherwise: a training dummy for Combat, a normal dungeon boss for Encounter, a key for
  ChallengeMode. Test the transitions too (enter combat with the window open, leave with a
  deferred action queued, `/reload` mid-combat).
- `/dump issecretvalue(UnitHealth("target"))` in each state tells you what your code faces.
- Check the taint log after a session that included opening the map, the talent frame,
  and the Edit Mode screen, in combat, with the addon loaded.
