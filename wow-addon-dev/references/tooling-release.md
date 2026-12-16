# Tooling, testing, and release

Contents: [Editor and lint](#editor-and-lint) · [In-game tools](#in-game-tools) ·
[Test plan](#test-plan) · [Packaging](#packaging) · [Patch-day maintenance](#patch-day-maintenance)

## Editor and lint

Lua has no compiler to catch a typo; a misspelled API name is a nil error at runtime, in
front of the user. Static tooling is the only safety net outside the client.

- **luacheck** with the `.luacheckrc` in `assets/template/MyAddon/`: `std = "lua51"`, a
  short `globals` list of what the addon defines on purpose, and `read_globals` for client
  API it uses. Any other global access is then an error: this catches missing `local`s
  (the top source of taint and cross-addon bugs) and misspelled API names.
  Install: `luarocks install luacheck`. Run: `luacheck .` in the addon folder.
- **LuaLS (lua-language-server)** with the WoW API annotations (VS Code extension
  "WoW API" by ketho) gives completion, signatures, and deprecation strikethroughs. Set
  `"Lua.runtime.version": "Lua 5.1"`.
- **StyLua** for formatting if the project wants one (`column_width = 120`,
  `indent_type = "Spaces"`, `indent_width = 4`); match whatever the existing code uses.
- **`scripts/check_addon.py <folder>`** for the WoW-specific mistakes linters miss (TOC
  vs. disk, removed globals, secret-value misuse). Run it before handing work over.
- If no Lua 5.1 interpreter is installed, a syntax check is still possible with Python:
  `pip install lupa` then `lupa.lua51.LuaRuntime().eval("loadstring")(source)`; it returns
  nil plus a message on a syntax error. Never claim more than "parses" from this.

## In-game tools

| Command | Use |
|---|---|
| `/reload` | Reload the UI after editing files. New files or TOC changes need a full client restart. |
| `/console scriptErrors 1` | Show Lua errors. BugSack + BugGrabber are better: stacks, locals, history. |
| `/dump <expr>` | Print any value: `/dump C_Spell.GetSpellInfo(116)`, `/dump select(4, GetBuildInfo())` |
| `/fstack` | Frame stack under the cursor: names, strata, parentage. Alt cycles, Ctrl inspects. |
| `/tinspect <table or frame>` | Table inspector; with no argument inspects the frame under the cursor. |
| `/etrace` | Live event log with payloads. The fastest way to find which event to register. |
| `/api <text>` | Search the in-client API documentation (same data `wowapi.py` reads). |
| `/console taintLog 1` | Log taint to `Logs/taint.log` (2 = verbose). |
| Addon list (Esc > AddOns) | Per-addon CPU from the built-in profiler; look at your addon during a fight. |

When the user reports an error, ask for the full BugSack text: the first line names the
file and line, the stack shows the path, and "Locals" often shows the offending value.

## Test plan

Claude cannot launch the game. Be explicit that code is untested in the client, and hand
the user a short, specific list to run, covering the paths most likely to break:

1. Fresh install (delete the addon's file under `WTF/Account/<acct>/SavedVariables/`),
   log in: no errors, nothing unexpected on screen.
2. Open every entry point: slash command, compartment entry, Settings page.
3. Change each option; confirm it applies at once and survives `/reload`.
4. Move/resize windows, `/reload`, relog: position kept. Change UI scale: still on screen.
5. Enter combat (training dummy) with the UI open and with it closed; trigger every
   combat-time feature; leave combat with a deferred action pending.
6. For anything reading unit/aura/cooldown data: repeat step 5 with restrictions forced
   or in a dungeon boss fight (see `secrets-and-taint.md`, Testing).
7. `/console taintLog 1`, play a few minutes including map, talents, and Edit Mode in
   combat, log out, search `taint.log` for the addon name.
8. If multi-flavor: steps 1-5 on each client the TOC claims to support.
9. With a second locale if strings are localised (launcher > game settings > language).

Offer to interpret whatever errors come back; iterate on real output, not on guesses.

## Packaging

Standard pipeline: a Git tag triggers the BigWigsMods packager (GitHub Action), which
builds the zip and uploads to CurseForge, Wago Addons, WoWInterface, and GitHub Releases.
Files are in `assets/template/MyAddon/`: `.pkgmeta` and `.github/workflows/release.yml`.

- `## Version: @project-version@` in the TOC is replaced with the tag at build time.
- Project IDs go in the TOC (`## X-Curse-Project-ID:`, `## X-Wago-ID:`, `## X-WoWI-ID:`);
  upload tokens go in repository secrets (`CF_API_KEY`, `WAGO_API_TOKEN`,
  `WOWI_API_TOKEN`). Never commit tokens.
- Libraries are declared as `externals` in `.pkgmeta` and fetched at build time. For
  local development without the packager, clone them into `Libs/` (git-ignored).
- Tag `v1.2.3` for releases; tags containing `alpha` or `beta` are published to those
  channels.
- Keep a `CHANGELOG.md` written for players: what changed for them, not commit subjects.
- The zip must contain one top-level folder named exactly as the TOC. Manual install is
  that folder dropped into `_retail_/Interface/AddOns/` (or `_classic_`, `_classic_era_`).

## Patch-day maintenance

Every content patch bumps the Interface number; major ones change or remove API.

1. `wowapi.py sync --branch ptr2` (or `ptr`, `beta`) as soon as a test build exists, then
   `wowapi.py version`.
2. Run `check_addon.py`. Then check every API the addon calls:
   `wowapi.py exists <name> ...` for globals, `wowapi.py api <name>` for flags. Compare
   flags with the `live` branch for functions that touch combat data; new `Secret*`
   flags are the usual breakage.
3. Read the new `Blizzard_Deprecated/**/Deprecated_<version>.lua`: each line maps an old
   name to its replacement. Shims only load when the `loadDeprecationFallbacks` CVar is
   on and vanish a patch or two later, so migrate now.
4. Diff Blizzard's implementation of anything hooked:
   `git -C ~/.cache/wow-ui-source diff origin/live origin/ptr2 -- Interface/AddOns/Blizzard_<Thing>`.
5. Add the new Interface number to the TOC alongside the current one
   (`## Interface: 120107, 120200`) so one release works on both sides of patch day.
6. `wowapi.py sync --branch live` when finished, so later lookups reflect what players run.

Community references when the source is not enough: warcraft.wiki.gg (API pages, patch
API change summaries, "Secret Values"), the WoWUIDev Discord, and the WoWUIBugs GitHub
tracker. Treat third-party guides and AI-written API summaries as leads to verify: during
research for this skill, a widely linked guide listed a function that does not exist in
the client.
