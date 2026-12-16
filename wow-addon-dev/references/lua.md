# Lua for WoW

WoW embeds Lua 5.1 with Blizzard changes. Code written from habits of 5.3/5.4, LuaJIT, or
standalone Lua fails in ways that only show up in game.

Contents: [The dialect](#the-dialect) · [Structure](#structure) · [Idioms](#idioms) ·
[Performance](#performance) · [Errors](#errors)

## The dialect

| Not available | Use |
|---|---|
| `goto`, integer division `//`, bitwise operators `& \| ~ << >>` | `bit.band`, `bit.bor`, `bit.bxor`, `bit.lshift`, `bit.rshift` |
| `table.unpack`, `table.pack`, `table.move` | `unpack(t)`, `select("#", ...)` and `{...}` |
| `utf8` library, `string.pack` | `strlenutf8`, `C_StringUtil.*`, `C_EncodingUtil.*` |
| `require`, `dofile`, `io`, `os`, `package`, `debug` (mostly) | Files load in TOC order and share the `...` namespace table; `date`, `time`, `GetTime`, `debugstack`, `debugprofilestop` |
| `load(str)` | `loadstring(str)` (taints; never run text from other players) |
| `#t` on tables with holes being reliable | Track counts yourself; never store `nil` in the middle of an array |
| `__gc` on tables, `__pairs`, `__len` on tables | Explicit release / pooling |
| Integer type | All numbers are doubles; `%d` with a fractional value errors, use `floor` first |

Blizzard additions worth using: `strsplit`, `strjoin`, `strtrim`, `format`
(alias of `string.format`), `tinsert`, `tremove`, `wipe(t)`, `tContains`, `CopyTable`,
`Mixin`, `CreateFromMixins`, `GenerateClosure`, `RunNextFrame`, `table.freeze` (12.0.5+),
`securecallfunction`, and the `C_*` namespaces. Strings are byte strings; player names and
localized text are UTF-8, so `#name` and `name:sub(1, 5)` can split a character
(`strlenutf8`, `strcmputf8i` exist for this).

Indexing is 1-based throughout the API; docs mark such parameters as `luaIndex`.

## Structure

One global table is shared by Blizzard's UI and every installed addon. That drives the
whole structure of a well-behaved addon:

```lua
local ADDON_NAME, ns = ...      -- same pair in every file listed in the TOC
```

- `ns` is the addon's private scope. Put modules, state, and cross-file functions on it.
- `local` everything else. A missing `local` creates a global that can collide with
  another addon or, worse, taint Blizzard code that reads a same-named global.
- Deliberate globals are only those the client looks up by name: saved variables,
  `SLASH_*`, `BINDING_*`, addon-compartment handlers, named frames for
  `UISpecialFrames`, and a public API table if other addons integrate. Prefix all of them
  with the addon name.
- File order is the TOC order. A file can use what earlier files put on `ns`; anything
  needed across files in both directions should be resolved at call time (inside
  functions), not at file scope.
- Saved variables do not exist until `ADDON_LOADED` fires for your addon. Player data
  (spec, bags, talents) is not reliable until `PLAYER_LOGIN` or `PLAYER_ENTERING_WORLD`.

For objects, use mixins as Blizzard does, instead of metatables-and-inheritance trees:

```lua
local RowMixin = {}
function RowMixin:Init(data) self.Text:SetText(data.name) end
function RowMixin:OnEnter() ... end

local row = Mixin(CreateFrame("Button", nil, parent), RowMixin)
row:SetScript("OnEnter", row.OnEnter)
```

## Idioms

**Event dispatch by table**, so each event is a named method and unhandled events are
impossible:

```lua
local f = CreateFrame("Frame")
f:SetScript("OnEvent", function(_, event, ...) return ns[event](ns, ...) end)
f:RegisterEvent("PLAYER_LOGIN")
function ns:PLAYER_LOGIN() ... end
```

Use `RegisterUnitEvent("UNIT_AURA", "player", "target")` for `UNIT_*` events: without it
the handler runs for every unit in a 40-player raid. Unregister events while the feature
or window using them is hidden.

**Asynchronous data.** Item and spell data loads on demand; `C_Item.GetItemInfo(id)`
returns nil the first time for an uncached item. Never loop-and-retry. Use
`Item:CreateFromItemID(id):ContinueOnItemLoad(fn)` (and `Spell:CreateFromSpellID`), or
`ContinuableContainer` for a batch, and render a placeholder meanwhile.

**Modern returns are tables.** `C_Spell.GetSpellInfo(id)` returns `{ name=, iconID=,
castTime=, ... }` or nil, not a tuple. Nil-check before indexing; spells and items can be
removed between patches.

**Timers.** `C_Timer.After(sec, fn)` for one-shot, `C_Timer.NewTicker(sec, fn, n)` for
repeating (keep the handle and `:Cancel()` it), `RunNextFrame(fn)` to coalesce. Avoid
`OnUpdate` for anything that is not per-frame animation.

**Coalescing bursts.** `BAG_UPDATE`, `UNIT_AURA`, and roster events arrive in bursts.
Set a dirty flag and do the work once on the next frame:

```lua
local dirty
local function Flush() dirty = nil; ns.Rebuild() end
function ns:BAG_UPDATE_DELAYED() if not dirty then dirty = true; RunNextFrame(Flush) end end
```

**Hooking.** `hooksecurefunc("GlobalFn", fn)` / `hooksecurefunc(tbl, "Method", fn)` for
functions, `frame:HookScript("OnShow", fn)` for scripts. Both run after the original and
cannot be removed, so gate the body with your own enabled flag. Never replace originals.

**Strings players see** go through the locale table (`ns.L`) or Blizzard's global strings
(`OKAY`, `CANCEL`, `SETTINGS`, `ITEM_QUALITY3_DESC`...), which are already translated into
every client language. Build sentences with `format(L.PATTERN, a, b)`, never by
concatenating fragments: word order differs between languages.

## Performance

The client is single-threaded and renders at the player's frame rate. A 16 ms budget is
shared with the game and every other addon, and it is tightest exactly when it matters:
raid combat with dozens of events per frame.

- **React to events; do not poll.** The right event almost always exists. Find it with
  `wowapi.py api <KEYWORD>` or `/etrace` in game.
- **No allocation in hot paths.** Each `{}`, closure, or string concatenation inside
  `OnUpdate`, `UNIT_AURA`, or `UNIT_HEALTH` handlers becomes garbage; the collector then
  causes frame hitches. Reuse tables (`wipe(t)`), define functions once at file scope,
  prefer `SetFormattedText(fmt, a, b)` over `SetText(format(fmt, a, b))`.
- **Throttle unavoidable `OnUpdate`** by accumulating `elapsed`, and clear the script
  (`SetScript("OnUpdate", nil)`) when idle. A hidden frame's `OnUpdate` does not run,
  which makes show/hide a cheap on/off switch.
- **Upvalue hot globals** (`local UnitHealth = UnitHealth`) only in measured hot loops;
  elsewhere it is noise.
- **Build UI lazily.** Create the options panel and windows on first open, not at login.
  Use `## LoadOnDemand: 1` for big optional modules.
- **Pool frames.** Frames are never garbage-collected. Creating one per item per refresh
  leaks until logout. Use `CreateFramePool`, or ScrollBox, which pools rows for you.
- **Update only what changed.** `UNIT_AURA` passes `updateInfo` with added/updated/removed
  instance IDs; a full rescan on every event is the classic raid-frame slowdown.
- **Skip work nobody sees.** `if not frame:IsVisible() then return end` at the top of
  refresh functions, then refresh in `OnShow`.
- **Saved variables are serialised on logout/reload.** Megabytes of history lengthen
  loading screens for every character; cap and prune stored data.

Measure, do not guess: `C_AddOnProfiler.GetAddOnMetric(name, Enum.AddOnProfilerMetric.RecentAverageTime)`
(also `PeakTime`, `EncounterAverageTime`, `CountTimeOver1Ms`; milliseconds) is always-on
and is what the addon list's performance column shows players. `debugprofilestop()`
brackets a block for microbenchmarks. `GetAddOnMemoryUsage` needs
`UpdateAddOnMemoryUsage()` first and is itself expensive; never call it on a timer.

## Errors

- An error in an event handler aborts that handler only; the addon keeps running in
  whatever half-updated state it was in. Validate inputs at the edges (slash commands,
  saved data from older versions, addon messages from other players) and keep handlers
  short.
- `pcall`/`xpcall` belong around genuinely untrusted input (deserialising a message or an
  import string). Wrapping everything hides bugs from the error reporters players use.
- `geterrorhandler()(msg)` reports without throwing. `error(msg, 2)` blames the caller,
  the right level for argument validation in a library API.
- Anything received from another player (`CHAT_MSG_ADDON`, import strings) is hostile
  input: check types, lengths, and ranges; never `loadstring` it; rate-limit replies.
