"""VRED API Manager. Keep user data outside the temporary executable bundle."""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))  # support the bundled interpreter's isolated mode
from compare import ID, compare, versions, write_atomic
from tools import added
from tools.discovery import discover, inspect
from tools.extract import extract
from tools.online import Book, validate_year
from tools.web_reference import CONVERTER, convert


def windows_library(executable, home):
    # Avoid saving any data in PyInstaller's temporary extraction directory.
    directory = Path(executable).resolve().parent
    for root in (directory, directory/"VRED API Manager"):
        if (root/"INDEX.md").is_file() and versions(root):
            return root
    return home/"VRED-API-Library"


ROOT = Path.home()/"VRED-API-Library" if sys.platform=="darwin" else APP
if sys.platform=="win32" and getattr(sys,"frozen",False):
    ROOT = windows_library(sys.executable,Path.home())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(folder):
    lines = []
    seen = set()
    for file in sorted(folder.rglob("*")):
        if file.name == ".DS_Store" or file.name.startswith("._") or "__pycache__" in file.relative_to(folder).parts:
            continue
        if file.is_symlink():
            raise ValueError(f"资料中发现符号链接 {file}")
        if not file.is_file() or file.parent == folder and file.name == "SHA256SUMS":
            continue
        path = file.relative_to(folder).as_posix()
        if path.casefold() in seen:
            raise ValueError(f"文件同名 {path}")
        seen.add(path.casefold())
        lines.append(digest(file.read_bytes()) + "  " + path + "\n")
    return "".join(lines)


def snapshot(root, source):
    info = inspect(source)
    release = info["release"]
    if int(release.split(".")[0]) < 2026:
        print(f"跳过 2026 年之前的本机版本 {release}。")
        return None
    parent = root / "versions"
    parent.mkdir(exist_ok=True)
    print(f"\n识别到 VRED {release}　{source}", flush=True)
    if not (source / "doc/_sources").is_dir():
        raise ValueError("缺少 doc/_sources，无法提取该版文档。")
    with tempfile.TemporaryDirectory(dir=root, prefix=".extract-") as work:
        stage = Path(work) / "data"
        stats = extract(source, stage, info)
        if info["identified_by"] == "whatsnew":
            stats["warnings"].append("版本号依据最新本地更新说明推定，请核对。")
            write_atomic(stage/"inventory.json", json.dumps(stats, indent=2) + "\n")
        print(f"  文档 {stats['docs']}，索引 {stats['directives']}，示例代码 {stats['example_blocks']} 段，原始类型文件 {stats['stub_files']}")
        for warning in stats["warnings"][:4]:
            print("  注意　" + warning)
        return save_snapshot(root, stage, release)


def save_snapshot(root, stage, release, older=None):
    if not ID.fullmatch(release):
        raise ValueError("版本标记不正确。")
    parent = root / "versions"
    parent.mkdir(exist_ok=True)
    checks = manifest(stage)
    write_atomic(stage / "SHA256SUMS", checks)
    for name in versions(root):
        if ID.fullmatch(name)[1] != release:
            continue
        refresh_lookup(parent / name)  # A newer search tool alone is no reason for another copy.
        existing = parent / name / "SHA256SUMS"
        if existing.exists() and sorted(existing.read_text("utf8").splitlines()) == sorted(checks.splitlines()):
            print(f"  已收录 {name}，内容未变，跳过写入。")
            return name
    if older and replace_snapshot(parent / older, stage):
        print(f"  官网原文没有变化，已用改进后的索引更新 {older}。")
        return older
    name = release
    revision = 1
    while (parent / name).exists():
        revision += 1
        name = f"{release}-r{revision}"
    stage.rename(parent / name)
    print(f"  保存新快照 versions/{name}")
    return name


def replace_snapshot(folder, stage):
    """Put a better conversion of the same official pages in the place of the old one, so that projects find it."""
    checks = (folder / "SHA256SUMS").read_text("utf8")
    if sorted(checks.splitlines()) != sorted(manifest(folder).splitlines()):
        return False  # Somebody changed it. Keep it and save the new one next to it.
    old = stage.with_name("old")
    try:
        folder.rename(old)
    except OSError:
        return False  # Windows does not move a folder that is in use.
    try:
        stage.rename(folder)
    except OSError:
        old.rename(folder)
        raise
    return True


def outdated(folder):
    """Whether a snapshot of the web pages was made by an older release with known defects."""
    stats = json.loads((folder / "inventory.json").read_text("utf8"))
    return stats.get("source_type") == "autodesk_help" and stats.get("converter", 1) != CONVERTER


def select_year(root):
    print("\n从 Autodesk 官网下载 Python API　·　2021 年及以后")
    print("当前资料库　" + ("、".join(versions(root)) or "空"))
    print("输入年度即可下载该年度最新帮助、示例并生成 Mac 资料包。")
    print("  1  VRED 2026       2  VRED 2027       0  退出")
    print("也可以输入其他四位年份，例如 2023。后续年度在官网发布后可尝试直接输入。")
    while True:
        raw = input("选择序号或年份 > ").strip()
        if raw in ("0","q","Q",""):
            return None
        try:
            return validate_year({"1":"2026","2":"2027"}.get(raw,raw))
        except ValueError as exc:
            print(exc)


def web_snapshot(root, book):
    fingerprints = book.fingerprints()
    older = None
    for name in reversed(versions(root)):
        if ID.fullmatch(name)[1] != book.release:
            continue
        src = root / "versions" / name / "sources.json"
        if not src.is_file():
            continue
        entries = json.loads(src.read_text("utf8"))
        if {item["url"]:item["sha256_html"] for item in entries.values()} == fingerprints:
            if outdated(src.parent):
                older = older or name
                continue
            print(f"  官网内容与 {name} 相同，保留已有快照。")
            return name
    with tempfile.TemporaryDirectory(dir=root,prefix=".web-") as work:
        stage = Path(work) / "data"
        print("正在整理方法、参数、重载、信号及示例…",flush=True)
        stats = convert(book, stage)
        print(f"  {stats['docs']} 个页面，{stats['directives']} 条声明，{stats['example_blocks']} 段代码")
        for warning in stats["warnings"]:
            print("  注意　" + warning)
        return save_snapshot(root,stage,book.release,older)


def online_update(root, year, target):
    book = Book(root, year).fetch()
    name = web_snapshot(root,book)
    publish(root,target)
    book.complete()
    print(f"官网下载完成。请在项目中指定使用 {name}。")
    return name


def refresh_lookup(folder):
    """Give a snapshot the current search tool. The documentation itself is never touched."""
    tool = (APP / "tools/lookup.py").read_text("utf8")
    file, sums = folder / "lookup.py", folder / "SHA256SUMS"
    if not file.is_file() or not sums.is_file():
        return
    line = digest(tool.encode()) + "  lookup.py"
    lines = sums.read_text("utf8").splitlines()
    if line in lines:
        return
    if file.read_bytes() != tool.encode():
        if digest(file.read_bytes()) + "  lookup.py" not in lines:
            return  # Changed by someone else. The check of the snapshot reports it.
        write_atomic(file, tool)
    write_atomic(sums, "\n".join(line if x.endswith("  lookup.py") else x for x in lines) + "\n")


def publish(root, requested="latest"):
    names = versions(root)
    missing = [f.name for f in (root / "versions").glob("*") if f.is_dir() and ID.fullmatch(f.name) and f.name not in names]
    if missing:
        raise ValueError("已有快照缺少索引或清单，请从备份恢复：" + "、".join(missing))
    if not names:
        raise ValueError("没有可打包的版本。")
    default = names[-1] if requested == "latest" else requested
    if default not in names:
        raise ValueError(f"config.json 中的目标版本 {default} 不在资料库。请选择已收录版本或 latest。")
    intro = ["# VRED API Manager", "", f"默认目标版本 **{default}**　·　已收录 {len(names)} 份快照", "",
             "| VRED | 构建号 | Python | Qt / PySide | 文档 | 声明 | 示例代码段 | 警告 |",
             "|---|---|---|---|---:|---:|---:|---:|"]
    notes = []
    included = {}
    for name in reversed(names):
        folder = root / "versions" / name
        refresh_lookup(folder)
        checks = (folder / "SHA256SUMS").read_text("utf8")
        if sorted(checks.splitlines()) != sorted(manifest(folder).splitlines()):
            raise ValueError(f"快照 {name} 的内容有变化，请移出新增文件或从备份恢复，已保留上次成功生成的 ZIP。")
        for line in checks.splitlines():
            sha, rel = line.split("  ", 1)
            included[folder / rel] = sha
        included[folder / "SHA256SUMS"] = digest(checks.encode())
        s = json.loads((folder / "inventory.json").read_text("utf8"))
        intro.append(f"| [{name}](versions/{name}/API_MAP.md) | {s['build'] or '未知'} | {s['python']} | {s['qt']} | {s['docs']} | {s['directives']} | {s['example_blocks']} | [{len(s['warnings'])}](versions/{name}/inventory.json) |")
        if s.get("release_notes"):
            notes.append(f"- [{name} 官方 API 更新说明](versions/{name}/{s['release_notes']})")
    web_versions = [n for n in names if json.loads((root/"versions"/n/"inventory.json").read_text("utf8")).get("source_type") == "autodesk_help"]
    if web_versions:
        intro += ["", "## 官网资料", ""]
        for v in web_versions:
            intro.append(f"- [{v} 来源与使用说明](versions/{v}/API_MAP.md) · [逐页来源](versions/{v}/sources.json) · 官网年度文档，未附本地安装包的类型声明。")
        intro += ["", "官网与安装包的文档收录范围不同，请按目标版本查看原文，不要直接将文档差异视为运行时变化。"]
    intro += ["", "## 相邻版本对比", ""]
    if len(names) == 1:
        intro.append("当前只有一个版本。收录下一份快照后，会自动生成差异报告。")
    (root / "changes").mkdir(exist_ok=True)
    (root / "projects").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".publish-") as work:
        stage = Path(work)
        for old, new in zip(names, names[1:]):
            counts = compare(root, old, new, stage / "changes")
            text = f"{old} → {new}　新增 {counts['added']}，未找到 {counts['removed']}，声明变化 {counts['changed']}，其中新标弃用 {counts['deprecated']}"
            print(text)
            intro.append(f"- [{text}](changes/{old}_to_{new}.md)")
        added.write(root, names, stage / "changes")
        intro += ["", "在应用的「对比」页查看，或运行 `python3 compare.py` 比较任意两个已收录版本。", "", "## 快速查询", "",
                  "在应用的「查询」页选择版本并输入 `vrNodeService.findNode`。已安装 Python 的用户也可运行以下命令。", "",
                  "```bash", f"python3 versions/{default}/lookup.py vrNodeService.findNode --detail", "```",
                  "", "## 对应版本的更新说明", "", *notes, ""]
        write_atomic(stage / "INDEX.md", "\n".join(intro))
        guide = (APP / "tools/GUIDE.md").read_text("utf8")
        for name in ("AGENTS.md","CLAUDE.md"):
            write_atomic(stage / name, guide)
        standalone_library = root.resolve() != APP and not (root/"manager.py").is_file()
        if standalone_library:
            write_atomic(stage / "compare.py", (APP / "compare.py").read_text("utf8"))
            write_atomic(stage / "README.md", (APP / "tools/MAC.md").read_text("utf8"))
        zip_path = stage / "VRED-API-Mac.zip"
        generated = [p for p in stage.rglob("*") if p.is_file()]
        with zipfile.ZipFile(zip_path,"w",compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f, expected in included.items():
                content = f.read_bytes()
                if digest(content) != expected:
                    raise IOError(f"打包时文件发生变化 {f}")
                z.writestr("VRED-API/" + f.relative_to(root).as_posix(), content)
            for f in generated:
                z.write(f,"VRED-API/" + f.relative_to(stage).as_posix())
            if not standalone_library:
                z.write(APP / "tools/MAC.md","VRED-API/README.md")
                z.write(APP / "compare.py","VRED-API/compare.py")
        with zipfile.ZipFile(zip_path) as z:
            if z.testzip() is not None:
                raise IOError("ZIP 校验失败")
        for f in generated:
            target = root / f.relative_to(stage)
            if not target.exists() or target.read_bytes() != f.read_bytes():
                target.parent.mkdir(exist_ok=True)
                os.replace(f,target)
        os.replace(zip_path, root / zip_path.name)
    print(f"\n已收录 {'、'.join(names)}　默认目标 {default}")
    if len(names) == 1:
        print("目前只有一个版本，新增版本后自动对比。")
    print("离线资料包　" + str(root / "VRED-API-Mac.zip"))
    print("版本目录　" + str(root / "INDEX.md"))


def config(root):
    path = root / "config.json"
    return json.loads(path.read_text("utf-8-sig")) if path.exists() else {}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--source", type=Path, action="append", help="only extract this installation (repeatable)")
    mode.add_argument("--pack-only", action="store_true", help="rebuild from archived versions")
    mode.add_argument("--web",nargs="?",const="menu",metavar="YEAR",help="import Autodesk Help (2021 onward)")
    args = p.parse_args()
    cfg = config(ROOT)
    if sys.platform == "darwin" and not (args.source or args.pack_only or args.web):
        args.web = "menu"
    if args.web is not None:
        year = select_year(ROOT) if args.web=="menu" else validate_year(args.web)
        if year:
            online_update(ROOT,year,cfg.get("target_version","latest"))
        return 0
    warnings = 0
    if not args.pack_only:
        sources = args.source or discover(cfg.get("install_paths", []))
        if not sources:
            print("没有识别到 VRED，请在 config.json 的 install_paths 中填写安装目录。")
            warnings += 1
        for source in sources:
            try:
                snapshot(ROOT,source.resolve())
            except Exception as exc:
                warnings += 1
                print(f"未能提取 {source}　{exc}")
                traceback.print_exc()
    publish(ROOT, cfg.get("target_version","latest"))
    if warnings:
        print("有安装目录未能提取，请核对 update.log。ZIP 仅包含已成功收录的资料。")
        return 1
    print("更新完成。")
    return 0


class Tee:
    def __init__(self, log):
        self.log = log

    def write(self, s):
        self.log.write(s)
        sys.__stdout__.write(s)
        self.flush()
        return len(s)

    def flush(self):
        self.log.flush()
        sys.__stdout__.flush()


if __name__ == "__main__":
    from contextlib import redirect_stdout, redirect_stderr
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "update.log").open("a", encoding="utf8") as log:
        tee = Tee(log)
        with redirect_stdout(tee), redirect_stderr(tee):
            print("\nVRED API Manager   " + datetime.now().isoformat(timespec="seconds"))
            try:
                sys.exit(main())
            except KeyboardInterrupt:
                print("\n操作已取消。中断的官网下载可重新选择同一年份继续。")
                sys.exit(130)
            except Exception as exc:
                traceback.print_exc()
                print("\n更新失败　" + str(exc))
                sys.exit(1)
