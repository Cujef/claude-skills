#!/usr/bin/env python3
"""Static pre-flight check for a WoW addon folder. Run it before calling work done.

    check_addon.py <addon-dir> [--retail-interface 120107]

It cannot run the addon (only the game client can), so it looks for the
mistakes that are cheap to catch on disk and expensive to find in game:

  ERROR  TOC problems that stop the addon loading or silently skip files
  ERROR  calls to globals Blizzard has removed from retail
  WARN   combat data used in ways that break on secret values (12.0+)
  WARN   accidental globals, missing SavedVariables declarations
  INFO   things worth a second look (legacy dropdowns, unthrottled OnUpdate)

If a wow-ui-source clone exists (see wowapi.py), the current Interface number
and the list of secret-returning APIs come from it; otherwise built-in
fallbacks are used. Exit code 1 if any ERROR was reported.
Standard library only.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

UI_ROOT = Path(os.environ.get("WOW_UI_SOURCE") or Path.home() / ".cache" / "wow-ui-source")

# Globals removed from the retail client (verified absent in 12.1.7). Classic
# flavors still have many of them, so this list is skipped for classic-only TOCs.
REMOVED = {
    "GetAddOnMetadata": "C_AddOns.GetAddOnMetadata", "IsAddOnLoaded": "C_AddOns.IsAddOnLoaded",
    "LoadAddOn": "C_AddOns.LoadAddOn", "GetNumAddOns": "C_AddOns.GetNumAddOns",
    "GetAddOnInfo": "C_AddOns.GetAddOnInfo", "EnableAddOn": "C_AddOns.EnableAddOn",
    "DisableAddOn": "C_AddOns.DisableAddOn",
    "GetSpellInfo": "C_Spell.GetSpellInfo (returns a table, not a tuple)",
    "GetSpellCooldown": "C_Spell.GetSpellCooldown (table; for display prefer C_Spell.GetSpellCooldownDuration)",
    "GetSpellTexture": "C_Spell.GetSpellTexture", "GetSpellCharges": "C_Spell.GetSpellCharges (table)",
    "GetSpellLink": "C_Spell.GetSpellLink", "GetSpellDescription": "C_Spell.GetSpellDescription",
    "GetSpellCount": "C_Spell.GetSpellCastCount", "GetSpellPowerCost": "C_Spell.GetSpellPowerCost",
    "IsUsableSpell": "C_Spell.IsSpellUsable", "IsSpellInRange": "C_Spell.IsSpellInRange",
    "GetSpellBookItemInfo": "C_SpellBook.GetSpellBookItemInfo", "GetSpellBookItemName": "C_SpellBook.GetSpellBookItemName",
    "UnitAura": "C_UnitAuras.GetAuraDataByIndex / AuraUtil.ForEachAura",
    "UnitBuff": "C_UnitAuras.GetBuffDataByIndex", "UnitDebuff": "C_UnitAuras.GetDebuffDataByIndex",
    "GetContainerItemInfo": "C_Container.GetContainerItemInfo (table)", "GetContainerNumSlots": "C_Container.GetContainerNumSlots",
    "GetContainerItemLink": "C_Container.GetContainerItemLink", "UseContainerItem": "C_Container.UseContainerItem",
    "PickupContainerItem": "C_Container.PickupContainerItem",
    "GetItemInfo": "C_Item.GetItemInfo", "GetItemCount": "C_Item.GetItemCount", "GetItemIcon": "C_Item.GetItemIconByID",
    "GetItemInfoInstant": "C_Item.GetItemInfoInstant", "GetItemQualityColor": "C_Item.GetItemQualityColor",
    "GetItemSpell": "C_Item.GetItemSpell", "GetDetailedItemLevelInfo": "C_Item.GetDetailedItemLevelInfo",
    "GetCurrencyInfo": "C_CurrencyInfo.GetCurrencyInfo (table)", "GetCoinTextureString": "C_CurrencyInfo.GetCoinTextureString",
    "SendAddonMessage": "C_ChatInfo.SendAddonMessage", "RegisterAddonMessagePrefix": "C_ChatInfo.RegisterAddonMessagePrefix",
    "IsQuestFlaggedCompleted": "C_QuestLog.IsQuestFlaggedCompleted", "GetQuestLogTitle": "C_QuestLog.GetInfo",
    "GetFactionInfo": "C_Reputation.GetFactionDataByIndex", "GetNumFactions": "C_Reputation.GetNumFactions",
    "GetMerchantItemInfo": "C_MerchantFrame.GetItemInfo", "BNGetFriendInfo": "C_BattleNet.GetFriendAccountInfo",
    "GetMouseFocus": "GetMouseFoci (returns a table of regions)",
    "InterfaceOptions_AddCategory": "Settings.RegisterCanvasLayoutCategory + Settings.RegisterAddOnCategory",
    "InterfaceOptionsFrame_OpenToCategory": "Settings.OpenToCategory(category:GetID())",
    "EasyMenu": "MenuUtil.CreateContextMenu",
    "CombatLogGetCurrentEventInfo": "nothing: addons can no longer read combat log events (12.0). "
                                    "Use unit events, C_DamageMeter, or the built-in systems",
    "getglobal": "_G[name]", "setglobal": "_G[name] = value",
}

# Used when no wow-ui-source clone is available to derive the list from.
SECRET_FALLBACK = {
    "UnitHealth", "UnitHealthMax", "UnitPower", "UnitPowerMax", "UnitHealthPercent",
    "UnitPowerPercent", "UnitGetTotalAbsorbs", "UnitGetIncomingHeals", "UnitName", "UnitGUID",
    "UnitIsUnit", "UnitCastingInfo", "UnitChannelInfo", "UnitThreatSituation",
    "UnitDetailedThreatSituation", "C_UnitAuras.GetAuraDataByIndex",
    "C_UnitAuras.GetAuraDataByAuraInstanceID", "C_UnitAuras.GetPlayerAuraBySpellID",
    "C_Spell.GetSpellCooldown", "C_Spell.GetSpellCharges",
}

TOC_KNOWN = {
    "interface", "title", "notes", "author", "version", "savedvariables",
    "savedvariablespercharacter", "savedvariablesmachine", "loadsavedvariablesfirst",
    "dependencies", "requireddeps", "dep", "optionaldeps", "loadondemand", "loadwith",
    "loadmanagers", "defaultstate", "icontexture", "iconatlas", "category", "group",
    "addoncompartmentfunc", "addoncompartmentfunconenter", "addoncompartmentfunconleave",
    "allowload", "allowloadgametype", "onlybetaandptr", "loadfirst", "allowaddontableaccess",
}
ALLOWED_GLOBAL = re.compile(r"^(SLASH_\w+|BINDING_(HEADER|NAME)_\w+|SlashCmdList)$")

findings = []


def report(level, path, line, msg):
    findings.append((level, str(path), line, msg))


# --- helpers ---------------------------------------------------------------

def strip_lua(src):
    """Blank out comments and string contents, keeping line/column positions."""
    out, i, n = [], 0, len(src)

    def blank(text):
        return "".join(c if c == "\n" else " " for c in text)

    while i < n:
        c = src[i]
        if src.startswith("--", i):
            m = re.match(r"--\[(=*)\[", src[i:])
            if m:
                end = src.find("]" + m.group(1) + "]", i)
                end = n if end < 0 else end + len(m.group(1)) + 2
            else:
                end = src.find("\n", i)
                end = n if end < 0 else end
            out.append(blank(src[i:end])); i = end
        elif c in "\"'":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            out.append(c + blank(src[i + 1:j]) + (c if j < n else "")); i = j + 1
        elif c == "[" and re.match(r"\[(=*)\[", src[i:]):
            m = re.match(r"\[(=*)\[", src[i:])
            end = src.find("]" + m.group(1) + "]", i)
            end = n if end < 0 else end + len(m.group(1)) + 2
            out.append(blank(src[i:end])); i = end
        else:
            out.append(c); i += 1
    return "".join(out)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def secret_apis():
    """Names of functions whose returns can be secret, from the clone's index."""
    idx = UI_ROOT / ".git" / "wowapi-index.json"
    if not idx.exists():
        return SECRET_FALLBACK, False
    names = set()
    for e in json.loads(idx.read_text())["entries"]:
        d = e["data"]
        if e["kind"] == "Function" and ":" not in e["full"] and (
                d.get("SecretReturns") or any(k.startswith("SecretWhen") for k in d)):
            names.add(e["full"])
    return names or SECRET_FALLBACK, bool(names)


def live_interface(override):
    if override:
        return override
    v = UI_ROOT / "version.txt"
    if v.exists():
        a, b, c = (int(x) for x in v.read_text().split(".")[:3])
        return a * 10000 + b * 100 + c
    return None


def make_syntax_checker():
    """Return (check(src, name) -> error or None, description), or (None, why not)."""
    try:
        import importlib
        rt = importlib.import_module("lupa.lua51").LuaRuntime()
        load = rt.eval("function(s, n) local f, e = loadstring(s, '=' .. n) return e end")
        return (lambda src, name: load(src, name)), "Lua 5.1 via lupa"
    except Exception:
        pass
    import shutil
    import subprocess
    luac = shutil.which("luac5.1") or shutil.which("luac51")
    if luac:
        def check(src, name):
            r = subprocess.run([luac, "-p", "-"], input=src, text=True, capture_output=True)
            return r.stderr.strip() or None if r.returncode else None
        return check, "luac5.1"
    return None, "not run (pip install lupa, or install luac5.1, to enable)"


# --- TOC -------------------------------------------------------------------

def check_toc(toc, addon_dir, live):
    meta, files = {}, []
    raw = toc.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    for no, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"##\s*([^:]+?)\s*:\s*(.*)$", s)
        if m:
            key = m.group(1)
            meta[key.lower()] = (m.group(2).strip(), no)
            base = re.sub(r"-[a-z]{2}[A-Z]{2}$", "", key).lower()
            if base not in TOC_KNOWN and not base.startswith("x-") and not base.startswith("interface-"):
                report("WARN", toc, no, f"unknown TOC field '{key}' (typo? custom fields need an X- prefix)")
            continue
        if s.startswith("#"):
            continue
        files.append((re.sub(r"\s*\[[^\]]*\]\s*$", "", s), no))

    if "interface" not in meta and not any(k.startswith("interface-") for k in meta):
        report("ERROR", toc, 1, "no '## Interface:' line; the client will flag the addon out of date")
    else:
        nums = [int(x) for k, (v, _) in meta.items() if k.startswith("interface")
                for x in re.findall(r"\d+", v)]
        retail = [x for x in nums if x >= 110000]
        if live and retail and max(retail) < live:
            report("WARN", toc, meta.get("interface", ("", 1))[1],
                   f"highest retail Interface is {max(retail)} but the live build is {live}; "
                   f"players must tick 'Load out of date AddOns'")
        elif not live:
            report("INFO", toc, 1, "could not verify the Interface number (no wow-ui-source clone; "
                                   "run wowapi.py sync, or check /dump select(4, GetBuildInfo()) in game)")
    if "title" not in meta:
        report("WARN", toc, 1, "no '## Title:'; the addon list will show the folder name")
    if toc.stem.split("_")[0].split("-")[0] != addon_dir.name and toc.stem != addon_dir.name:
        report("ERROR", toc, 1, f"TOC name '{toc.name}' must match the folder name '{addon_dir.name}' "
                                f"(optionally with a _Mainline/_Vanilla/... suffix) or the addon is not found")

    listed = set()
    for rel, no in files:
        rel_norm = rel.replace("\\", "/")
        if "[" in rel_norm:  # [Family]/[Game] path variables cannot be resolved on disk
            continue
        p = addon_dir / rel_norm
        listed.add(rel_norm.lower())
        ci = None
        if not p.exists() and p.parent.is_dir():
            ci = next((x for x in p.parent.iterdir() if x.name.lower() == p.name.lower()), None)
        if ci or (p.exists() and p.name not in [x.name for x in p.parent.iterdir()]):
            report("WARN", toc, no, f"case mismatch: TOC says {rel}, disk has {(ci or p).name}. "
                                    f"Loads on Windows, silently skipped on case-sensitive installs")
        elif not p.exists():
            report("ERROR", toc, no, f"listed file not found: {rel} (the client skips it without an error)")
    return meta, listed


def xml_includes(addon_dir):
    inc = set()
    for x in addon_dir.rglob("*.xml"):
        for m in re.finditer(r'<(?:Script|Include)\s+file="([^"]+)"', x.read_text("utf-8", "replace")):
            inc.add(((x.parent / m.group(1).replace("\\", "/")).resolve().relative_to(addon_dir.resolve())
                     .as_posix().lower()) if (x.parent / m.group(1).replace("\\", "/")).exists() else m.group(1).lower())
    return inc


# --- Lua -------------------------------------------------------------------

def check_lua(path, rel, src, ctx):
    code = strip_lua(src)

    if ctx["retail"]:
        for m in re.finditer(r"(?<![.:\w])([A-Za-z_]\w*)\s*\(", code):
            name = m.group(1)
            if name in REMOVED and not re.search(rf"\blocal\s+(function\s+)?{name}\b", code):
                report("ERROR", rel, line_of(code, m.start()),
                       f"{name}() was removed from retail; use {REMOVED[name]}")
        if "COMBAT_LOG_EVENT" in src:
            m = re.search(r"COMBAT_LOG_EVENT\w*", src)
            report("WARN", rel, line_of(src, m.start()),
                   "combat log events are restricted for addons since 12.0; this handler will not "
                   "receive usable data. See references/secrets-and-taint.md")

    # Secret-capable values used in arithmetic / comparison / concatenation on the same statement.
    for m in re.finditer(r"(?<![.:\w])((?:C_\w+\.)?[A-Za-z_]\w*)\s*\(", code):
        name = m.group(1)
        if name not in ctx["secret"]:
            continue
        start = code.rfind("\n", 0, m.start()) + 1
        end = code.find("\n", m.end()); end = len(code) if end < 0 else end
        stmt = code[start:end]
        depth, j = 1, m.end()
        while j < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[j], 0); j += 1
        after = code[j:end]
        before = code[start:m.start()]
        risky = (re.match(r"\s*(\.\.|[-+*/%^]|[<>]=?|[~=]=)", after)
                 or re.search(r"(\.\.|[-+*/%^]|[<>]=?|[~=]=)\s*$", before)
                 or re.search(r"\b(if|elseif|while|until|not)\s*$", before)
                 or re.match(r"\s*(then|and|or)\b", after)
                 or re.search(r"\b(tostring|tonumber|format|floor|ceil|max|min)\s*\(\s*$", before))
        if risky and "issecretvalue" not in stmt and "canaccessvalue" not in stmt:
            report("WARN", rel, line_of(code, m.start()),
                   f"{name}() can return a secret value in combat; comparing, doing maths on, "
                   f"or concatenating it raises an error. Pass it straight to a widget, "
                   f"or guard with issecretvalue()")

    # Accidental globals: column-0 definitions not declared local anywhere in the file.
    locals_ = set(re.findall(r"\blocal\s+function\s+([A-Za-z_]\w*)", code))
    for m in re.finditer(r"\blocal\s+([A-Za-z_][\w\s,]*?)(?:=|\n|$)", code):
        locals_.update(x.strip() for x in m.group(1).split(","))
    for m in re.finditer(r"^(?:function\s+([A-Za-z_]\w*)\s*\(|([A-Za-z_]\w*)\s*=[^=])", code, re.M):
        name = m.group(1) or m.group(2)
        if name in locals_ or ALLOWED_GLOBAL.match(name) or name in ctx["declared_globals"]:
            continue
        if ctx["addon_name"].lower() in name.lower() and len(name) > len(ctx["addon_name"]):
            continue  # deliberately namespaced, e.g. MyAddon_OnClick
        report("WARN", rel, line_of(code, m.start()),
               f"'{name}' is created as a global. All addons share one global table: make it "
               f"local, put it on the addon namespace, or prefix it with the addon name")

    for m in re.finditer(r'SetScript\(\s*"OnUpdate"', src):
        body = code[m.end():m.end() + 600]
        if not re.search(r"elapsed|throttle|GetTime|\bt\s*[<>]", body):
            report("INFO", rel, line_of(src, m.start()),
                   "OnUpdate runs every rendered frame; throttle it by accumulating elapsed, "
                   "or use an event / C_Timer.NewTicker instead")
    if re.search(r"\bUIDropDownMenu_\w+\s*\(", code) and ctx["retail"]:
        m = re.search(r"\bUIDropDownMenu_\w+\s*\(", code)
        report("INFO", rel, line_of(code, m.start()),
               "UIDropDownMenu is the legacy, taint-prone menu system; prefer MenuUtil / DropdownButton")
    for m in re.finditer(r"\b(loadstring|setfenv|RunScript)\s*\(", code):
        report("INFO", rel, line_of(code, m.start()),
               f"{m.group(1)}() executes dynamic code; never feed it text from other players or imports")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("addon_dir")
    ap.add_argument("--retail-interface", type=int, help="override the live retail Interface number")
    a = ap.parse_args()
    addon = Path(a.addon_dir).resolve()
    if not addon.is_dir():
        sys.exit(f"not a directory: {addon}")
    tocs = sorted(addon.glob("*.toc"))
    if not tocs:
        sys.exit(f"no .toc file in {addon}; point this at the addon folder itself")

    live = live_interface(a.retail_interface)
    listed, meta_all, retail = set(), {}, False
    for toc in tocs:
        meta, files = check_toc(toc, addon, live)
        listed |= files
        meta_all.update(meta)
        nums = [int(x) for k, (v, _) in meta.items() if k.startswith("interface") for x in re.findall(r"\d+", v)]
        retail = retail or any(x >= 110000 for x in nums) or not nums

    included = listed | xml_includes(addon)
    declared = set()
    for key in ("savedvariables", "savedvariablespercharacter", "savedvariablesmachine",
                "addoncompartmentfunc", "addoncompartmentfunconenter", "addoncompartmentfunconleave"):
        if key in meta_all:
            declared.update(x.strip() for x in meta_all[key][0].split(",") if x.strip())

    secret, from_clone = secret_apis()
    ctx = {"retail": retail, "secret": secret, "declared_globals": declared, "addon_name": addon.name}
    all_src = ""
    syntax, syntax_how = make_syntax_checker()
    for f in sorted(addon.rglob("*.lua")):
        rel = f.relative_to(addon).as_posix()
        if re.search(r"(^|/)(libs?|libraries|externals?|\.release|\.git)/", rel, re.I):
            continue
        src = f.read_text("utf-8", "replace")
        all_src += src
        if rel.lower() not in included:
            report("WARN", rel, 1, "file is not listed in any TOC or XML include, so it never loads")
        if syntax:
            err = syntax(src, rel)
            if err:
                m = re.search(r":(\d+):\s*(.*)", str(err))
                report("ERROR", rel, int(m.group(1)) if m else 1,
                       "Lua 5.1 syntax error: " + (m.group(2) if m else str(err)))
        check_lua(f, rel, src, ctx)

    for key in ("savedvariables", "savedvariablespercharacter"):
        if key in meta_all:
            for var in (x.strip() for x in meta_all[key][0].split(",")):
                if var and not re.search(rf"\b{re.escape(var)}\b", all_src):
                    report("WARN", tocs[0], meta_all[key][1], f"SavedVariable '{var}' is declared but never used in Lua")
    for m in re.finditer(r"^([A-Z]\w*(?:DB|Saved|Settings|Config|Data))\s*=\s*\1\s+or\b", all_src, re.M):
        if m.group(1) not in declared:
            report("WARN", tocs[0], 1, f"'{m.group(1)}' looks like saved data but is not in ## SavedVariables, so it resets every login")

    order = {"ERROR": 0, "WARN": 1, "INFO": 2}
    findings.sort(key=lambda f: (order[f[0]], f[1], f[2]))
    for level, path, line, msg in findings:
        print(f"{level:<5} {Path(path).name if os.path.isabs(path) else path}:{line}: {msg}")
    counts = {k: sum(1 for f in findings if f[0] == k) for k in order}
    print(f"\n{counts['ERROR']} error(s), {counts['WARN']} warning(s), {counts['INFO']} note(s). "
          f"Interface checked against: {live or 'unknown'}. "
          f"Secret-API list: {'wow-ui-source clone' if from_clone else 'built-in fallback'}. "
          f"Syntax check: {syntax_how}.")
    print("Static checks only. The addon still has to be loaded in the client with "
          "/console scriptErrors 1 before it can be called working.")
    sys.exit(1 if counts["ERROR"] else 0)


if __name__ == "__main__":
    main()
