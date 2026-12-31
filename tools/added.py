"""Find out in which release of a year an interface was added.

Autodesk keeps one help book per year, so the book of 2027.2 also describes what 2027.1 does not have yet.
The release notes are written by hand and use many styles. They only decide between the releases of one year.
Whether an interface is new at all is decided by the snapshot of the year before, not by the wording.
"""
import json
import re

from compare import ID, declarations, write_atomic

RELEASE = re.compile(r"What's New in .*?\b(20\d\d(?:\.\d+)?)")
WORD = re.compile(r"[A-Za-z_]\w*(?:\.\w+)*")
PLAIN = re.compile(r"\w+(?:\.\w+)*(?:\([^()]*\))?(?: \(new \w+\))?(?: →.*)?$")
NEW = re.compile(r"\b(?:new|added|adding)\b", re.I)
OTHER = re.compile(r"\b(?:updated?|changed?|changes|removed|moved|renamed|deprecated|documentation|description)\b", re.I)
UNKNOWN = "?"
# Autodesk filled the book of 2024 with the pages of 2025: every signature is the same in both.
MIXED = {2024: 2025}


def number(release):
    parts = tuple(map(int, release.split(".")))
    return parts + (0,) * (4 - len(parts))


def mentions(text, known):
    """{release: {(api, name): said to be new}} for every interface that the release notes name."""
    owners = {}
    for api, name in known:
        owner, dot, member = name.rpartition(".")
        while dot:  # Notes write the value of an enum below its class, without the name of the enum.
            owners.setdefault((api, owner), {}).setdefault(member, set()).add((api, name))
            owner, dot, _ = owner.rpartition(".")
    result = {}
    found = None
    for line in map(str.strip, text.splitlines()):
        heading = RELEASE.match(line)
        if heading:
            found = result.setdefault(heading[1], {})
            api, owner, group, new, heads = "v2", "", "", False, None
            continue
        if found is None:
            continue
        chapter = re.search(r"\bAPI V([12])\b", line, re.I)
        if chapter and len(line) < 60:
            api, owner, group = "v" + chapter[1], "", ""
        here = False if OTHER.search(line) else True if NEW.search(line) else new
        if not PLAIN.match(line):
            new = here  # A sentence or heading, which also speaks for the names below it.
        # Parameters and return types name other classes, which are not the subject of the line.
        words = WORD.findall(re.sub(r"(?<=\w)\([^()]*\)|→.*", "", line))
        named = {word for word in words if word.startswith("vr") and any((side, word) in owners for side in ("v1", "v2"))}
        if len(named) == 1 and not PLAIN.match(line):  # "Added the cleared signal to vrUndoService" names the class last.
            owner, group, heads = named.pop(), "", None
        for word in words:
            for side in (api, "v1" if api == "v2" else "v2"):
                inside = {(side, word)} if (side, word) in known else ()
                if inside and "." not in word:
                    owner, group = word, ""
                    heads = (side, word), found.get((side, word), False)
                elif not inside and "." not in word and word.startswith("vr") and (side, word) in owners:
                    owner, group, heads = word, "", None  # A module of v1 has no entry of its own.
                    break
                if not inside:
                    first, _, last = word.rpartition(".")
                    for holder in (group, owner, first):  # Also CameraSensorResponse.AgX and vrMaterialTypes.MDL.
                        inside = {key for key in owners.get((side, holder), {}).get(last, ())
                                  if holder == first or key[1].endswith("." + word)}
                        if inside:
                            break
                    if inside and heads:
                        found[heads[0]], heads = heads[1], None  # The class only heads the list of its new members.
                    if len(inside) == 1 and next(iter(inside)) in owners:
                        group = next(iter(inside))[1]
                for key in inside:
                    found[key] = found.get(key, False) or here
                if inside:
                    break
    return result


def notes(folder):
    path = json.loads((folder / "inventory.json").read_text("utf8")).get("release_notes")
    return (folder / path).read_text("utf8") if path and (folder / path).is_file() else ""


def added(root, available):
    """{version: {"previous", "new": {(api, name): release or UNKNOWN}, "changed": {(api, name): release}}}"""
    folders = {v: root / "versions" / v for v in available}
    parts = {v: ID.fullmatch(v)[1] for v in available}
    year = {v: int(parts[v].split(".")[0]) for v in available}
    known = {v: {key: {shape[1] for shape in shapes} for key, shapes in declarations(folders[v]).items()} for v in available}
    text = {v: notes(folders[v]) for v in available}
    result = {}
    for v in available:
        before = [o for o in available if year[o] < year[v]]
        if not text[v] or not before or year[before[-1]] != year[v] - 1:
            continue  # Without the year before, nothing tells new interfaces from old ones.
        here = known[v]
        earlier = [o for o in available if year[o] == year[v] and number(parts[o]) < number(parts[v])]
        told = {}
        for o in (v, *(o for o in available if year[o] == MIXED.get(year[v]))):
            # Read the notes with the names of their own year, or the head of a list looks like the news.
            for release, found in mentions(text[o], known[o].keys() | here.keys()).items():
                told.setdefault(release, found)
        since = number(parts[earlier[-1]]) if earlier else ()
        own = sorted((r for r in told if int(r.split(".")[0]) == year[v] and since < number(r) <= number(parts[v])), key=number)
        later = sorted((r for r in told if int(r.split(".")[0]) == MIXED.get(year[v])), key=number)
        # What the mixed book took from this year is not old.
        old = {key for o in before for key in known[o]} - {key for o in before for key, r in result.get(o, {}).get("new", {}).items()
                                                          if r != UNKNOWN and int(r.split(".")[0]) == year[v]}
        new = {}
        for key in sorted(here.keys() - old, key=lambda k: k[1].count(".")):
            holder = next((o for o in earlier if key in known[o]), None)
            if holder:
                mark = result[holder]["new"].get(key)
            else:
                # Only a clear "new" of the other year counts, any mention is enough in the own year.
                mark = (next((r for r in own if told[r].get(key)), None)
                        or next((r for r in later if told[r].get(key)), None)
                        or next((r for r in own if key in told[r]), None)
                        or new.get((key[0], key[1].rpartition(".")[0]))  # The members of a new class are new with it.
                        or (own[0] if earlier and len(own) == 1 else UNKNOWN))
            if mark:
                new[key] = mark
        last = known[before[-1]]
        changed = {key: r for r in reversed(own) for key, said in told[r].items()
                   if said and key in last and key not in new and "." in key[1] and last[key] != here[key]}
        result[v] = dict(previous=before[-1], new=new, changed=changed)
    return result


def write(root, available, output):
    """changes/new_in_<version>.json is read by lookup.py and the app. The documentation stays as it is."""
    for version, found in added(root, available).items():
        report = dict(version=version, previous=found["previous"])
        for group in ("new", "changed"):
            report[group] = {api: {n: r for (a, n), r in sorted(found[group].items()) if a == api} for api in ("v1", "v2")}
        write_atomic(output / f"new_in_{version}.json", json.dumps(report, ensure_ascii=False, indent=1) + "\n")
