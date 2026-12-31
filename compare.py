"""Compare any two local VRED documentation snapshots on Windows or macOS."""
import argparse
import collections
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ID = re.compile(r"(20\d\d(?:\.\d+){0,3})(?:-r([1-9]\d*))?")


def sort_key(name):
    version, revision = ID.fullmatch(name).groups()
    numbers = list(map(int, version.split(".")))
    return (*numbers, *([0] * (4 - len(numbers))), int(revision or 1), name)


def versions(root):
    return sorted((p.name for p in (root / "versions").glob("*")
                   if ID.fullmatch(p.name) and (p / "api.jsonl").is_file()
                   and (p / "inventory.json").is_file()), key=sort_key)


def write_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(content.encode("utf-8"))
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def clean(value):
    value = re.sub(r":(?:py:)?\w+:`([^`<]+)(?:<[^`]*>)?`", r"\1", value)
    return " ".join(value.split())


TYPES = dict(integer="int", boolean="bool", string="str", Bool="bool", Int32="int",
             Real32="float", Real64="float", double="float")


def spelling(value, types=True):
    """Drop differences of notation between two help releases, e.g. List[ vrdNode] or integer for int."""
    value = re.sub(r"\[([\w.]+)\]\(#[^)]*\)", r"\1", clean(value))
    value = re.sub(r"\s*([\[\](){},:=/])\s*", r"\1", value)
    value = re.sub(r"\b0x[0-9a-fA-F]+\b", lambda m: str(int(m[0],16)), value)
    value = re.sub(r"=- (?=\d)", "=-", value).replace("'", '"')
    if types:
        value = re.sub(r"\b(" + "|".join(TYPES) + r")\b", lambda m: TYPES[m[1]], re.sub(r"\((?:32|64)bit\)", "", value))
    return value


def declarations(folder):
    result = collections.defaultdict(dict)
    for line in (folder / "api.jsonl").read_text("utf8").splitlines():
        row = json.loads(line)
        key = (row["api"], row["name"])
        signature = spelling(row["signature"],types=False)
        shape = (row["kind"], signature, spelling(row.get("returns", "")),
                 row.get("base", ""), tuple((name, spelling(t)) for name,t in row.get("types", [])),
                 row.get("deprecated", False))
        result[key][shape] = row
    return result


def label(row, version):
    s = row["kind"] + " " + row["signature"]
    if row.get("types"):
        s += " [" + ", ".join((k + ": " if k else "") + clean(v) for k,v in row["types"]) + "]"
    if row.get("returns"):
        s += " → " + clean(row["returns"])
    if row.get("base"):
        s += " < " + row["base"]
    if row.get("deprecated"):
        s += " (Deprecated)"
    if row.get("summary_only"):
        s += " (仅摘要)"
    source = "../versions/" + version + "/" + row["file"]
    return f"`{s.replace(chr(96), '')}` [原文 L{row['line']}]({source}#L{row['line']})"


def compare(root, old, new, output=None):
    available = versions(root)
    if old not in available or new not in available or old == new:
        raise ValueError("请从本地版本列表中选择两个不同的版本。")
    dirs = [root / "versions" / v for v in (old,new)]
    a, b = map(declarations, dirs)
    groups = {"added": [], "removed": [], "changed": [], "deprecated": []}
    for key in sorted(a.keys() | b.keys()):
        before, after = a.get(key, {}), b.get(key, {})
        if before.keys() == after.keys():
            continue
        entry = dict(api=key[0], name=key[1],
                     before=[before[k] for k in sorted(before.keys() - after.keys())],
                     after=[after[k] for k in sorted(after.keys() - before.keys())])
        category = "added" if not before else "removed" if not after else "changed"
        groups[category].append(entry)
        if before and any(s[-1] for s in after) and not any(s[-1] for s in before):
            groups["deprecated"].append(entry)
    counts = {k: len(v) for k,v in groups.items()}
    titles = dict(added="新增", removed="新版文档中未找到", changed="声明变化", deprecated="新增弃用标记")
    md = [f"# VRED {old} → {new}", "",
          "按 API 代际和限定名分组，只显示有变化的重载。弃用标记属于声明变化的子集。文档缺项、重命名或提取差异也会导致条目消失，请在宿主中复核。", ""]
    for version, folder in zip((old,new), dirs):
        data = json.loads((folder / "inventory.json").read_text("utf8"))
        md.append(f"- [{version}](../versions/{version}/API_MAP.md) · Python {data.get('python')} · Qt {data.get('qt')} · {len(data.get('warnings', []))} 条提取警告")
        if data.get("source_type") == "autodesk_help":
            md.append(f"  - [官网来源清单](../versions/{version}/sources.json) · 网页与安装版的分组、标注和收录范围不同，尤其是 v1 的函数与方法分类。请对照两版原文核实。")
    md.extend(["", "　".join(f"**{titles[k]} {counts[k]}**" for k in groups)])
    for key, entries in groups.items():
        md.extend(["", f"## {titles[key]} ({len(entries)})", ""])
        for entry in entries:
            md.append(f"- {entry['api']} `{entry['name']}`")
            for side, version in (("before",old), ("after",new)):
                for row in entry[side]:
                    md.append("  - " + version + " · " + label(row, version))
    base = f"{old}_to_{new}"
    output = output or root / "changes"
    report = dict(old=old, new=new, counts=counts, **groups)
    write_atomic(output / (base + ".json"), json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_atomic(output / (base + ".md"), "\n".join(md) + "\n")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", nargs="?")
    parser.add_argument("new", nargs="?")
    args = parser.parse_args()
    choices = versions(ROOT)
    print("本地版本　" + "、".join(choices))
    if len(choices) < 2:
        print("需要至少两个版本。下次提取到新版本时将自动对比。")
        return
    old = args.old or input("起始版本（回车选上一个）> ").strip() or choices[-2]
    new = args.new or input("目标版本（回车选最新）> ").strip() or choices[-1]
    try:
        counts = compare(ROOT, old, new)
        print(f"新增 {counts['added']}，未找到 {counts['removed']}，变化 {counts['changed']}，新标弃用 {counts['deprecated']}")
        print(ROOT / "changes" / f"{old}_to_{new}.md")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
