"""Search local VRED API documentation. Uses only Python's standard library."""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return (ROOT / name).read_text(encoding="utf8")


def marks():
    """Which interfaces the release notes of the same year added or changed. Written by the manager."""
    path = ROOT.parent.parent / "changes" / ("new_in_" + ROOT.name + ".json")
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}


def search(name, api, members):
    query = name.casefold().strip().removesuffix("()")
    rows = [json.loads(line) for line in read("api.jsonl").splitlines()]
    rows = [r for r in rows if api == "all" or api == r["api"]]
    if members:
        return [r for r in rows if r["name"].casefold().startswith(query + ".")]
    hits = [r for r in rows if r["name"].casefold() == query]
    if not hits and "." in query and api != "v1":
        bases = {k.casefold(): v.casefold() for k, v in json.loads(read("inheritance.json")).items()}
        owner, symbol = query.split(".", 1)
        seen = set()
        while owner and owner not in seen and not hits:
            seen.add(owner)
            # Scripts write vrScenegraphTypes.TransformNode, the index has vrScenegraphTypes.NodeType.TransformNode.
            hits = [r for r in rows if r["api"] == "v2" and (r["name"].casefold() == owner + "." + symbol
                    or r["kind"] == "data" and r["name"].casefold().startswith(owner + ".")
                    and r["name"].casefold().endswith("." + symbol))]
            owner = bases.get(owner)
    if hits:
        return hits
    hits = [r for r in rows if r["name"].casefold().endswith("." + query)]
    return hits or [r for r in rows if query in r["name"].casefold()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", help="e.g. vrNodeService.findNode, vrdNode.isNull, getSelectedNodes")
    p.add_argument("--api", choices=["v1", "v2", "all"], default="all")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--members", action="store_true", help="list declared members of a class or module")
    group.add_argument("--examples", action="store_true", help="find code in examples and plugins")
    group.add_argument("--detail", action="store_true", help="include original documentation")
    p.add_argument("--limit", type=int, default=15)
    p.add_argument("--json", action="store_true", help="emit JSON lines")
    args = p.parse_args()
    if args.limit < 1 or not args.query.strip():
        p.error("Pass a search term and a positive limit.")
    if args.examples:
        found = []
        for folder, pattern in [("plugins", "*.py"), ("examples", "*.md")]:
            for f in sorted((ROOT / folder).rglob(pattern)):
                for line, code in enumerate(f.read_text(encoding="utf8", errors="replace").splitlines(), 1):
                    if args.query.casefold() in code.casefold():
                        found.append(dict(file=f.relative_to(ROOT).as_posix(), line=line, text=code.strip()))
    else:
        found = search(args.query, args.api, args.members)
    if not found:
        print("No matches. Check API_MAP.md or search docs/ for related terms.", file=sys.stderr)
        return 1
    news = {} if args.examples else marks()
    for r in found[:args.limit]:
        new = news.get("new", {}).get(r.get("api"), {}).get(r.get("name"))
        changed = news.get("changed", {}).get(r.get("api"), {}).get(r.get("name"))
        if new:
            r["new_in"] = "unknown release, not in the {} docs".format(news["previous"]) if new == "?" else new
        if changed:
            r["changed_in"] = changed
        if args.detail:
            excerpt = read(r["file"]).splitlines()[r["line"]-1:r["end"]]
            r["text"] = "\n".join(line for line in excerpt if line.strip())
        if args.json:
            print(json.dumps(r, ensure_ascii=False))
            continue
        loc = "{}:{}".format(r["file"], r["line"])
        if args.examples:
            print(loc, r["text"])
            continue
        rest = re.search(r"\(.*| = .*", r["signature"])  # The parameters, or the value of a constant.
        label = r["name"] + (rest[0] if rest else "")
        if "returns" in r:
            label += " -> " + r["returns"]
        if "base" in r:
            label += " (inherits " + r["base"] + ")"
        if r.get("deprecated"):
            label += " [deprecated]"
        if new:
            label += " [new in {}]".format(r["new_in"])
        if changed:
            label += " [parameters or overloads changed in {}]".format(changed)
        print("[{} {}] {}  {}".format(r["api"], r["kind"], label, loc))
        if args.detail:
            print(r["text"], end="\n\n")
    if len(found) > args.limit:
        print("Showing {} of {}. Use --limit for more.".format(args.limit, len(found)), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
