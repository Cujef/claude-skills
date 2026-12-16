# UI and UX design for WoW addons

An addon's interface lives inside someone else's game, on a screen the player has already
arranged, and is often read in under a second during a fight. Design for that, not for a
web page. Read this before building or restyling any window, bar, list, options page,
alert, or other visible element.

Contents: [Stance](#stance) · [Look native](#look-native) · [Layout](#layout) ·
[Text and colour](#text-and-colour) · [Interaction](#interaction) ·
[Combat displays](#combat-displays) · [States](#states) · [Options design](#options-design) ·
[Motion and sound](#motion-and-sound) · [Accessibility](#accessibility) · [Review checklist](#review-checklist)

## Stance

1. **Guest, not owner.** The player's screen, keybinds, chat, and attention belong to
   them. Take the minimum of each. Nothing appears at login unless asked for; nothing
   prints to chat on every login; nothing claims a key or covers the character.
2. **Works with zero configuration.** Defaults must be right for most players. Every
   option added is a decision pushed onto the user; add one only when players genuinely
   differ.
3. **One job, done visibly.** A player should be able to tell what the addon is doing and
   why within a few seconds of first use. Surprising or silent behaviour gets it disabled.
4. **Feels like the game.** Matching the default UI's look and conventions means there is
   nothing to learn. A custom visual identity is a cost the player pays.
5. **Honest about limits.** When combat restrictions (see `secrets-and-taint.md`) stop a
   feature working, say so in the UI at the point of use. Do not show stale or blank data
   as if it were real.

## Look native

Build from Blizzard's templates, fonts, colours, atlases, and sounds. They are already
scaled, localised, colour-blind aware, and familiar. Confirm any name with
`wowapi.py exists <Name>` and read its definition with `wowapi.py grep 'name="<Name>"'`.

| Need | Use |
|---|---|
| Standard window with title bar | `DefaultPanelTemplate` (+ `UIPanelCloseButtonDefaultAnchors`), `frame:SetTitle(text)` |
| Window with portrait icon and inset | `PortraitFrameTemplate`, `ButtonFrameTemplate` (`ButtonFrameTemplate_HidePortrait`) |
| Recessed content area | `InsetFrameTemplate` |
| Push button | `UIPanelButtonTemplate` (22 high; width to fit text + 24) |
| Checkbox, slider | `UICheckButtonTemplate`, `MinimalSliderWithSteppersTemplate` |
| Text input, search field | `InputBoxTemplate`, `SearchBoxTemplate` (has clear button and placeholder) |
| Dropdown | `DropdownButton` with `WowStyle1DropdownTemplate` |
| Tabs | `TabSystemTemplate`, `PanelTabButtonTemplate` |
| Scrolling list / long text | `WowScrollBoxList` + `MinimalScrollBar`; `ScrollingEditBoxTemplate` |
| Tooltip-style floating panel | `TooltipBackdropTemplate` |
| Custom bordered box | `BackdropTemplate` with `SetBackdrop`, or `NineSliceUtil.ApplyLayoutByName` |
| Confirmation prompt | `StaticPopupDialogs` + `StaticPopup_Show` |
| Stacking children automatically | `VerticalLayoutFrame`, `HorizontalLayoutFrame`, `GridLayoutFrame`, `ResizeLayoutFrame` |

Icons and art: prefer atlases (`texture:SetAtlas("name", true)`) and game icons by file ID
over shipping images. Browse in game with `/tinspect`, `/fstack` on Blizzard UI, or the
TextureAtlasViewer addon. Custom art must be TGA or BLP with power-of-two dimensions.

A deliberately non-native skin (flat, minimal) is acceptable when the addon is itself a
UI replacement or the user asks for it. Then apply it to every element consistently and
let the player choose fonts and bar textures through LibSharedMedia.

## Layout

- **Anchor relationally.** Position elements relative to each other and the parent's
  edges (`SetPoint("TOPLEFT", prev, "BOTTOMLEFT", 0, -8)`), not by absolute coordinates.
  The layout then survives resizing, scaling, and longer translated strings.
- **Use a spacing scale.** 4 / 8 / 12 / 16 / 24. Window padding 12-16, between related
  controls 8, between groups 16-24, list rows 20-24 tall. Consistent rhythm is most of
  what makes a panel look designed.
- **Group by proximity and a heading**, not boxes within boxes. One level of framing
  (window, optional inset) is usually enough.
- **Hierarchy through size and colour.** One primary action per view, placed bottom-right
  or where the eye ends; secondary actions quieter.
- **Respect UI scale.** Sizes are in scaled units; players run from 0.64 to 1.15 and at
  4K. Never assume screen pixels. For hairlines and crisp borders use
  `PixelUtil.SetSize` / `PixelUtil.SetPoint`. Offer a per-addon scale slider for
  information displays (the Settings panel handles its own scale).
- **Movable anything persistent.** Drag by title bar or in an explicit unlock mode, save
  the position, `SetClampedToScreen(true)`, and offer a reset command so a window lost
  off-screen after a resolution change can be recovered. Save the anchor point with the
  offsets, not just x/y.
- **Resizable when content varies**: `SetResizable(true)`, `SetResizeBounds(minW, minH, maxW, maxH)`,
  a visible grip, and saved size.
- **Strata and level.** Windows `MEDIUM` or `HIGH`, combat HUD elements `LOW`/`MEDIUM`,
  `DIALOG` only for real dialogs, `TOOLTIP` only for tooltips. `SetToplevel(true)` raises a
  window on click. Do not sit above Blizzard dialogs or the game menu.
- **Leave the centre alone.** The middle third of the screen is the character and the
  fight. Default positions go to the sides or lower third unless the element is a
  deliberately central alert.
- **Text will be longer than you think.** German and Russian run about 30% longer than
  English. Give labels room, `SetWordWrap(true)` on body text with a set width,
  `SetWordWrap(false)` on single-line rows so they truncate with an ellipsis, and show
  the full text in a tooltip when `fontString:IsTruncated()`.

## Text and colour

Use font objects, never raw font paths and sizes: they follow the client locale (CJK and
Cyrillic need different font files) and the player's font settings.

| Role | Font object | Colour |
|---|---|---|
| Window title, section heading | `GameFontNormal` / `GameFontNormalLarge` | gold `NORMAL_FONT_COLOR` |
| Body text, values | `GameFontHighlight` / `GameFontHighlightSmall` | white `HIGHLIGHT_FONT_COLOR` |
| Secondary, captions | `GameFontNormalSmall`, `GameFontDisableSmall` | gold / grey |
| Disabled, empty state | `GameFontDisable`, `GameFontDisableLarge` | grey `DISABLED_FONT_COLOR` |
| Numbers in tight spaces (stacks, counts) | `NumberFontNormal` | white |
| Errors / success | `GameFontRed` / `GameFontGreen` | `RED_FONT_COLOR` / `GREEN_FONT_COLOR` |

- Colour carries meaning the player already knows: gold labels, white values, grey
  disabled, red danger, green good, item-quality and class colours. Do not repurpose them
  decoratively.
- Class colours from `C_ClassColor.GetClassColor(classFile)`; item quality colours from
  `ColorManager.GetColorDataForItemQuality(quality)`. Both follow the player's colour
  overrides. Hard-coded hex values do not.
- Colour a string with `color:WrapTextInColorCode(text)`; inline icons with
  `CreateAtlasMarkup` / `CreateTextureMarkup`.
- **Never signal by colour alone.** About 1 in 12 men cannot tell red from green. Pair
  colour with an icon, a word, a shape, or position. When
  `C_CVar.GetCVarBool("colorblindMode")` is true, add the text label Blizzard would.
- Text sits over a 3D world of any brightness: keep the font object's shadow, or put a
  dark backdrop (55-80% alpha) behind text. Thin unshadowed text on transparency is
  unreadable in snow zones.
- Numbers: `BreakUpLargeNumbers(n)` for exact, `AbbreviateNumbers(n)` for compact, both
  locale-aware. Durations with `SecondsToTime` or a `SecondsFormatter`. Right-align
  numeric columns.
- Write labels in the player's words ("Show cooldown numbers"), sentence case, no
  developer terms, no trailing colons on checkboxes. Buttons are verbs ("Reset position").

## Interaction

- **Every control answers.** Hover highlight, pressed state, disabled look, and a click
  sound (`PlaySound(SOUNDKIT.IG_MAINMENU_OPTION_CHECKBOX_ON)`; templates do this already).
  A custom button with no hover state reads as a label.
- **Tooltips explain consequences**, not names. Title in the control's own words, one
  or two body lines on what changes, then an instruction line for non-obvious gestures
  ("Right-click for options"). A disabled control's tooltip says why and how to enable it.
- **Follow the game's click conventions.** Left-click primary; right-click context menu;
  Shift-click links the item/spell into chat (`HandleModifiedItemClick`); Ctrl-click
  previews; drag moves. Do not invent meanings for these.
- **Esc closes windows**: `tinsert(UISpecialFrames, frame:GetName())`. An edit box clears
  focus on Esc and Enter; never trap keyboard focus, and never grab the keyboard during
  combat (movement keys must keep working: `SetPropagateKeyboardInput(true)` for frames
  that listen to keys).
- **Changes apply immediately.** No Apply buttons, no "requires /reload" unless the engine
  truly demands it, in which case say so next to the option and offer the reload button.
- **Destructive actions confirm or undo.** Deleting a profile or wiping data goes through
  a `StaticPopup` naming exactly what is lost. Prefer undo where practical.
- **Targets at least 20-24 units** tall with spacing between; tiny icon-only buttons are
  hard to hit at low UI scale and impossible on a handheld.
- **Don't interrupt.** No pop-ups on login, no modal dialogs during combat, no chat line
  per event. A first-run hint is one chat line, once ever, with the slash command.

## Combat displays

Information shown during a fight competes with the fight itself.

- **Glanceable in under a second.** Few elements, large, high contrast, position-coded.
  A bar's length or an icon's presence beats a number; a number beats a sentence.
- **Stable positions.** An element that moves or reorders makes the player re-search.
  Reserve slots; fade instead of removing when space must be kept.
- **Peripheral, then central.** Routine status near the edges or by the unit frames the
  player already watches; only urgent, actionable alerts near the centre, briefly.
- **Rank alerts.** If everything flashes, nothing does. One visual channel per severity,
  optional sound for the top tier only, and a per-alert off switch.
- **Fade out of combat** (or hide) so the screen is clean while questing; `[combat]`
  state drivers or `PLAYER_REGEN_*` events drive it.
- **Build with secret-safe widgets from the start** (`StatusBar`, `Cooldown`, duration
  objects, curves). A design that needs the raw number to decide layout will not survive
  contact with a raid.
- **Provide a test mode.** Combat-only UI cannot be configured in combat. A "Show test
  bars / Unlock" toggle that displays realistic dummy data out of combat is required for
  the player to position and style it.

## States

Design every view for more than the happy path:

- **Empty**: a line of grey text saying what will appear here and how to make it appear.
- **Loading**: item and spell data arrive asynchronously; show a placeholder icon
  (question mark, `134400`) and fill in via `ContinueOnItemLoad`, without resizing rows.
- **Unavailable**: feature blocked by combat or restrictions; show a short reason in place,
  and restore automatically when it lifts.
- **Error**: bad import string or invalid input gets an inline red line next to the field
  saying what is wrong, not a Lua error and not silence.
- **Overflow**: 0, 1, 10, and 5,000 rows; names at the 12-character minimum and with a
  realm suffix; numbers in the billions.
- **First run vs. returning**: no saved data, old-schema data, and data from a newer
  version (downgrade) all load without errors.

## Options design

- Put options in the game's Settings panel using its standard controls
  (`api-patterns.md`). Players look there first.
- Order by how often they are changed. The top of the page is the two or three things
  most people adjust; rarities go under an "Advanced" subcategory.
- Each option: a plain label, a default that suits most players, and a tooltip stating
  the effect. If two options only make sense together, make the second dependent
  (`initializer:SetParentInitializer(parent)`), so it greys out.
- Prefer one good behaviour to a toggle. Prefer a dropdown of three named presets to
  four independent sliders.
- Positioning and sizing are done by direct manipulation (drag, resize in unlock mode),
  with numeric fields only as a precision supplement.
- Provide "Reset to defaults" per page (the Settings panel offers this when settings are
  registered with defaults) and a slash command that resets window position.
- Profiles and import/export only once the configuration is complex enough that losing
  it hurts.

## Motion and sound

- Animate with `AnimationGroup` (`frame:CreateAnimationGroup()`, `"Alpha"`, `"Translation"`,
  `"Scale"`), which runs in the engine. Do not animate from `OnUpdate`, and avoid
  `UIFrameFadeIn/Out` on anything near protected frames (taint).
- Purposeful and short: 0.15-0.25 s fades for show/hide, ease-out. No idle loops, no
  bouncing. Looping glows only on things that need action now.
- No full-screen flashes or rapid strobing (photosensitivity). Any screen shake respects
  the player's `ShakeStrengthUI` setting.
- Sounds: built-in `SOUNDKIT` entries for UI feedback; alert sounds are optional, on the
  correct channel (`PlaySound(id, "Master")` only if the player chose it), individually
  mutable, and never on a loop.

## Accessibility

- Scale option for information displays; text never below the size of `GameFontNormalSmall`.
- Colour is never the sole carrier of meaning (see above); test with the client's
  colour-blind filters (Options > Accessibility > Colorblind Mode).
- Every hover-only affordance has a click or keyboard equivalent.
- Offer audio for visual alerts and visual for audio ones. Spoken alerts can use the
  game's text-to-speech: `C_VoiceChat.SpeakText(voiceID, text, rate, volume)` with the
  player's voice from `C_TTSSettings.GetVoiceOptionID`.
- Every string localisable; no text baked into textures.
- Motion can be turned off.

## Review checklist

Before presenting UI work, walk through it as a player would:

1. Fresh install: does anything appear or print unprompted? Is the way in discoverable
   (addon list icon, compartment entry, `/command`, Settings)?
2. Is it obvious what each visible element means without reading documentation?
3. Does it look like part of the game at a glance? Same fonts, golds, borders, spacing?
4. At UI scale 0.64 and 1.15, and in German: anything clipped, overlapping, or tiny?
5. Empty, loading, one item, thousands of items, blocked-by-combat: all designed?
6. Move it, close with Esc, reopen, `/reload`: position and state kept?
7. Enter combat with it open: no errors, nothing blocked, nothing covering the fight?
8. With colours removed (imagine greyscale), is every state still distinguishable?
9. Can every option be explained in one tooltip sentence, and is each one needed?
10. Is there one clear way back to defaults?
