#!/usr/bin/env python3
"""Look up the real WoW API in Blizzard's own UI source instead of guessing.

Works against a local clone of github.com/Gethe/wow-ui-source (a mirror of the
FrameXML Blizzard ships with each build). The generated API documentation in
that repo carries signatures plus the flags that matter since patch 12.0:
which functions return secret values, which accept them, which are protected.

    wowapi.py sync [--branch live]     clone/update the mirror, print the build
    wowapi.py version                  build + Interface number for the TOC
    wowapi.py api <name> [-x]          signatures and flags for functions/events
    wowapi.py grep <regex> [-g GLOB]   search Blizzard's Lua/XML for real usage
    wowapi.py exists <name>...         is this global / template / font defined?

Branches: live (retail), ptr, ptr2, beta, classic, classic_era,
classic_anniversary, and others (see `git branch -r` in the clone).
Clone location: $WOW_UI_SOURCE, else ~/.cache/wow-ui-source.
Standard library only.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = "https://github.com/Gethe/wow-ui-source"
ROOT = Path(os.environ.get("WOW_UI_SOURCE") or Path.home() / ".cache" / "wow-ui-source")
DOCS = "Interface/AddOns/Blizzard_APIDocumentationGenerated"

# Flags worth showing. Anything starting with Secret/Requires is shown too.
SHOWN_FLAGS = (
    "IsProtectedFunction", "HasRestrictions", "MayReturnNothing", "SecureHooksAllowed",
    "ReturnsNeverSecret", "ConstSecretAccessor", "ChecksForbiddenAspects",
    "SynchronousEvent", "UniqueEvent", "CallbackEvent", "Environment", "FailureMode",
)


def git(*args, check=True, capture=True):
    r = subprocess.run(["git", "-C", str(ROOT), *args], text=True,
                       capture_output=capture)
    if check and r.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed:\n{r.stderr or ''}")
    return (r.stdout or "").strip()


def need_clone():
    if not (ROOT / ".git").exists():
        sys.exit(f"No clone at {ROOT}. Run: wowapi.py sync")


# --- sync / version --------------------------------------------------------

def interface_number(version):
    """12.1.7.71423 -> 120107 ; 1.15.9.x -> 11509"""
    major, minor, patch = (int(p) for p in version.split(".")[:3])
    return major * 10000 + minor * 100 + patch


def read_version():
    f = ROOT / "version.txt"
    if not f.exists():
        sys.exit(f"{f} is missing: the clone is incomplete (interrupted or concurrent sync?). "
                 f"Run `wowapi.py sync` again; if it keeps failing, delete {ROOT} and resync.")
    return f.read_text().strip().splitlines()[0]


def cmd_sync(a):
    # Two sessions syncing the same cache at once collide on git's lock files.
    locks = []
    for _ in range(4):
        locks = list((ROOT / ".git").glob("*.lock")) if (ROOT / ".git").exists() else []
        if not locks:
            break
        time.sleep(5)
    if locks:
        sys.exit(f"Another git process holds a lock in {ROOT}/.git ({locks[0].name}). "
                 f"If none is running, delete the lock file and retry.")
    if not (ROOT / ".git").exists():
        ROOT.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--filter=blob:none",
                            "-b", a.branch, REPO, str(ROOT)])
        if r.returncode != 0:
            sys.exit("clone failed (network? the host must allow github.com)")
    else:
        git("fetch", "--quiet", "--depth", "1", "origin",
            f"+refs/heads/{a.branch}:refs/remotes/origin/{a.branch}", capture=False)
        git("checkout", "-q", "-B", a.branch, f"origin/{a.branch}")
    cmd_version(a)


def cmd_version(a):
    need_clone()
    v = read_version()
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    print(f"branch: {branch}\nbuild: {v}\n## Interface: {interface_number(v)}")
    print("(a PTR/beta branch may be ahead of what players run; `live` is retail)")


# --- Lua table literal parser (just enough for the documentation files) ----

TOKEN = re.compile(r"""
    \s+ | --[^\n]*                       # whitespace, comments
  | (?P<str>"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*')
  | (?P<num>-?(?:0x[0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?))
  | (?P<id>[A-Za-z_][A-Za-z0-9_.]*)
  | (?P<sym>[{}=,;])
""", re.X)


def tokenize(src):
    pos, out = 0, []
    while pos < len(src):
        m = TOKEN.match(src, pos)
        if not m:
            pos += 1  # tolerate anything unexpected
            continue
        pos = m.end()
        if m.lastgroup:
            out.append((m.lastgroup, m.group(m.lastgroup)))
    return out


def parse_value(toks, i):
    kind, val = toks[i]
    if kind == "sym" and val == "{":
        return parse_table(toks, i + 1)
    if kind == "str":
        return val[1:-1].replace('\\"', '"').replace("\\'", "'"), i + 1
    if kind == "num":
        try:
            return (int(val, 0) if re.fullmatch(r"-?(0x[0-9a-fA-F]+|\d+)", val) else float(val)), i + 1
        except ValueError:
            return val, i + 1
    if kind == "id":
        return {"true": True, "false": False, "nil": None}.get(val, val), i + 1
    return None, i + 1


def parse_table(toks, i):
    items, fields = [], {}
    while i < len(toks):
        kind, val = toks[i]
        if kind == "sym" and val == "}":
            i += 1
            break
        if kind == "sym" and val in ",;":
            i += 1
            continue
        if kind == "id" and i + 1 < len(toks) and toks[i + 1] == ("sym", "="):
            fields[val], i = parse_value(toks, i + 2)
        else:
            v, i = parse_value(toks, i)
            items.append(v)
    if fields and items:
        fields["_items"] = items
        return fields, i
    return (fields if fields or not items else items), i


def parse_doc_file(path):
    src = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"local\s+\w+\s*=\s*\{", src)
    if not m:
        return None
    toks = tokenize(src[m.end() - 1:])
    table, _ = parse_table(toks, 1)
    return table if isinstance(table, dict) else None


INDEX_VERSION = 2


def build_index():
    need_clone()
    head = git("rev-parse", "HEAD")
    cache = ROOT / ".git" / "wowapi-index.json"
    if cache.exists():
        data = json.loads(cache.read_text())
        if data.get("head") == head and data.get("v") == INDEX_VERSION:
            return data["entries"]
    entries = []
    docdir = ROOT / DOCS
    if not docdir.is_dir():
        sys.exit(f"{DOCS} missing in this branch")
    for f in sorted(docdir.glob("*.lua")):
        t = parse_doc_file(f)
        if not t:
            continue
        ns = t.get("Namespace") or ""
        is_object = t.get("Type") == "ScriptObject"
        owner = t.get("Name", "")
        for kind in ("Functions", "Events"):
            for e in t.get(kind) or []:
                if not isinstance(e, dict) or "Name" not in e:
                    continue
                e_ns = e.get("Namespace", ns)
                if "Environment" in t and "Environment" not in e:
                    e["Environment"] = t["Environment"]
                if kind == "Events":
                    full = e.get("LiteralName", e["Name"])
                elif is_object:
                    # SimpleStatusBarAPI -> StatusBar, FrameAPICooldown -> Cooldown,
                    # LuaDurationObjectAPI -> Duration
                    short = re.sub(r"^(Simple|FrameAPI|Lua)", "", owner)
                    short = re.sub(r"(Object)?API$", "", short) or owner
                    full = f"{short}:{e['Name']}"
                else:
                    full = f"{e_ns}.{e['Name']}" if e_ns else e["Name"]
                entries.append({"kind": kind[:-1], "full": full, "name": e["Name"],
                                "file": f.name, "data": e})
        for e in t.get("Tables") or []:
            if isinstance(e, dict) and "Name" in e:
                entries.append({"kind": "Table", "full": e["Name"], "name": e["Name"],
                                "file": f.name, "data": e})
        for e in t.get("Predicates") or []:
            if isinstance(e, dict) and "Name" in e:
                entries.append({"kind": "Predicate", "full": e["Name"], "name": e["Name"],
                                "file": f.name, "data": e})
    cache.write_text(json.dumps({"head": head, "v": INDEX_VERSION, "entries": entries}))
    return entries


# --- api -------------------------------------------------------------------

def fmt_params(params):
    out = []
    for p in params or []:
        if not isinstance(p, dict):
            continue
        s = f"{p.get('Name')}: {p.get('Type')}"
        if p.get("Nilable"):
            s += "?"
        if "Default" in p:
            s += f" = {json.dumps(p['Default'])}"
        out.append(s)
    return ", ".join(out)


def flag_text(d):
    flags = []
    for k, v in d.items():
        if k.startswith(("Secret", "Requires")) or k in SHOWN_FLAGS:
            if k == "Environment" and v == "All":
                continue
            if v is True:
                flags.append(k)
            elif v is False:
                flags.append(f"{k}=false")
            else:
                flags.append(f"{k}={v if not isinstance(v, list) else ','.join(map(str, v))}")
    return flags


def explain(d):
    notes = []
    sa = d.get("SecretArguments")
    if sa == "AllowedWhenTainted":
        notes.append("addon code MAY pass secret values to this (a safe sink)")
    elif sa == "NotAllowed":
        notes.append("never accepts secret values")
    elif sa == "AllowedWhenUntainted":
        notes.append("addon code may NOT pass secret values to this")
    if d.get("SecretReturns") or any(k.startswith("SecretWhen") for k in d):
        notes.append("return values can be SECRET (display only; no compare/arithmetic/concat)")
    if d.get("SecretPayloads"):
        notes.append("event payload can be SECRET")
    if d.get("IsProtectedFunction"):
        notes.append("PROTECTED: blocked for addon code (for widget methods: on protected "
                     "frames during combat lockdown)")
    env = d.get("Environment")
    if env and env != "All":
        notes.append(f"only exists in the '{env}' environment; if that is not the addon "
                     f"environment, addons cannot call it")
    if d.get("HasRestrictions"):
        notes.append("restricted for addons; check the source/behaviour before relying on it")
    return notes


def print_table(e):
    d = e["data"]
    kind = d.get("Type", "Table")
    if kind == "Enumeration":
        print(f"ENUM Enum.{e['full']}")
        for f in d.get("Fields") or []:
            if isinstance(f, dict):
                doc = "  -- " + " ".join(map(str, f["Documentation"])) if f.get("Documentation") else ""
                print(f"    {f.get('Name')} = {f.get('EnumValue')}{doc}")
    elif kind == "Constants":
        print(f"CONSTANTS Constants.{e['full']}")
        for f in d.get("Values") or []:
            if isinstance(f, dict):
                print(f"    {f.get('Name')} = {f.get('Value')}")
    else:
        print(f"{kind.upper()} {e['full']}")
        for f in d.get("Fields") or []:
            if not isinstance(f, dict):
                continue
            extra = [k for k in f if k.startswith(("Secret", "Never", "Conditional"))]
            doc = "  -- " + " ".join(map(str, f["Documentation"])) if f.get("Documentation") else ""
            print(f"    {f.get('Name')}: {f.get('Type')}{'?' if f.get('Nilable') else ''}"
                  + (f"  [{', '.join(extra)}]" if extra else "") + doc)
        for a_ in d.get("Arguments") or []:
            if isinstance(a_, dict):
                print(f"    arg {a_.get('Name')}: {a_.get('Type')}")
    flags = flag_text(d)
    if flags:
        print("    flags: " + ", ".join(flags))
    print(f"    [{e['file']}]")


def cmd_api(a):
    entries = build_index()
    predicates = {e["name"]: e["data"] for e in entries if e["kind"] == "Predicate"}
    entries = [e for e in entries if e["kind"] != "Predicate"]
    q = a.name.lower()
    if a.exact:
        hits = [e for e in entries if e["name"].lower() == q or e["full"].lower() == q]
        if not hits and ":" in q:
            # Widget methods live on the base type that defines them
            # (Texture:SetDesaturated is documented as TextureBase:SetDesaturated).
            method = q.split(":", 1)[1]
            hits = [e for e in entries if ":" in e["full"] and e["name"].lower() == method]
    else:
        hits = [e for e in entries if q in e["full"].lower()]
    # exact-name matches first, then shorter names
    hits.sort(key=lambda e: (e["name"].lower() != q and e["full"].lower() != q, len(e["full"])))
    if not hits:
        print(f"No documented function, event or type matches '{a.name}' in build {read_version()}.")
        print(f"Lua-defined helpers (Settings.*, MenuUtil.*, mixins) and some engine globals are "
              f"not in the docs; try: wowapi.py exists {a.name}")
        return
    for e in hits[:a.limit]:
        d = e["data"]
        if e["kind"] == "Table":
            print_table(e)
            continue
        if e["kind"] == "Event":
            print(f"EVENT {e['full']}({fmt_params(d.get('Payload'))})")
        else:
            ret = fmt_params(d.get("Returns"))
            print(f"{e['full']}({fmt_params(d.get('Arguments'))})" + (f" -> {ret}" if ret else ""))
        flags = flag_text(d)
        if flags:
            print("    flags: " + ", ".join(flags))
        for n in explain(d):
            print("    * " + n)
        for k in d:
            if k in predicates:
                pd = predicates[k]
                mode = f" (on failure: {pd['FailureMode']})" if pd.get("FailureMode") else ""
                text = " ".join(map(str, pd.get("Documentation") or []))
                if text:
                    print(f"    * {k}{mode}: {text}")
                elif mode:
                    print(f"    * {k}{mode}")
        for line in d.get("Documentation") or []:
            print("    doc: " + str(line))
        print(f"    [{e['file']}]")
    if len(hits) > a.limit:
        print(f"... {len(hits) - a.limit} more; narrow the query, use -x, or raise -n")


# --- grep / exists ---------------------------------------------------------

def cmd_grep(a):
    need_clone()
    args = ["grep", "-n", "-I", "-E", a.pattern, "--", "Interface"]
    if a.glob:
        args[-1:] = [f":(glob)Interface/**/{a.glob}"]
    out = git(*args, check=False)
    every = out.splitlines()
    lines = [l for l in every if a.docs or "APIDocumentationGenerated" not in l]
    if not lines and every:
        print("(matches only in the generated API docs; `wowapi.py api <name>` reads those better)")
        lines = every
    for l in lines[:a.limit]:
        print(l[:240])
    if len(lines) > a.limit:
        print(f"... {len(lines) - a.limit} more lines (raise -n or narrow the pattern)")
    if not lines:
        print("no matches")


# The mirror keeps every game flavor's files in one tree. On a retail branch,
# code under these folders never loads, so a global used only there is gone.
FLAVOR_DIRS = re.compile(r"/(Classic|Vanilla|TBC|Wrath|Cata|Mists|WoWLabs|Camelot)/")


def relevant(lines, retail):
    out = []
    for l in lines:
        path, _, rest = l.partition(":")
        code = rest.partition(":")[2].lstrip()
        if "APIDocumentationGenerated" in path or code.startswith("--"):
            continue
        if retail and FLAVOR_DIRS.search(path):
            continue
        out.append(l)
    return out


def cmd_exists(a):
    entries = build_index()
    documented = {e["full"] for e in entries}
    retail = not git("rev-parse", "--abbrev-ref", "HEAD").startswith("classic")
    missing = 0
    for name in a.names:
        if re.search(r"[\\/]", name) or re.search(r"\.(tga|blp|png|ogg|mp3|ttf)$", name, re.I):
            print(f"{'UNKNOWN':<10} {name}: art, sound and font files are not part of the UI "
                  f"source, so paths cannot be verified here. Check in game or use a file ID.")
            continue
        n = re.escape(name)
        status, detail = "MISSING", ""
        if name in documented:
            status, detail = "OK", "documented API"
        else:
            define = (rf'(name="{n}")|(^\s*function {n}\s*\()|(^\s*{n}\s*=[^=])')
            defs = relevant(git("grep", "-n", "-I", "-E", define, "--", "Interface",
                                check=False).splitlines(), retail)
            live = [l for l in defs if "Deprecated" not in l]
            # Engine-provided globals (colour constants, undocumented C functions)
            # are never defined in Lua, but Blizzard's own code calls them bare.
            bare = rf"(^|[^.:A-Za-z0-9_]){n}([^A-Za-z0-9_]|$)"
            uses = [l for l in relevant(git("grep", "-n", "-I", "-E", bare, "--", "Interface",
                                            check=False).splitlines(), retail)
                    if "Deprecated" not in l]
            if live:
                status, detail = "OK", "defined at " + live[0][:160]
            elif uses:
                weak = " (few callers: weak evidence, confirm in game with /dump)" if len(uses) < 3 else ""
                status, detail = "OK", (f"engine-defined; called by Blizzard in {len(uses)} "
                                        f"places{weak}, e.g. {uses[0][:140]}")
            elif defs:
                status, detail = "DEPRECATED", ("only a compatibility shim, loaded when the "
                                                "loadDeprecationFallbacks CVar is on, and due "
                                                "for removal: " + defs[0][:150])
        if status == "MISSING":
            missing += 1
            detail = (f"not documented, not defined, and never called in Blizzard's UI code "
                      f"for this flavor (build {read_version()}). Treat it as removed or "
                      f"misspelled; `wowapi.py api {name.split('.')[-1]}` may show where it moved.")
        print(f"{status:<10} {name}: {detail}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync"); s.add_argument("--branch", default="live"); s.set_defaults(f=cmd_sync)
    s = sub.add_parser("version"); s.set_defaults(f=cmd_version)
    s = sub.add_parser("api"); s.add_argument("name")
    s.add_argument("-x", "--exact", action="store_true"); s.add_argument("-n", "--limit", type=int, default=12)
    s.set_defaults(f=cmd_api)
    s = sub.add_parser("grep"); s.add_argument("pattern"); s.add_argument("-g", "--glob")
    s.add_argument("-n", "--limit", type=int, default=40)
    s.add_argument("--docs", action="store_true", help="include the generated docs in results")
    s.set_defaults(f=cmd_grep)
    s = sub.add_parser("exists"); s.add_argument("names", nargs="+"); s.set_defaults(f=cmd_exists)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
