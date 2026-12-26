"""Convert VRED's local Sphinx sources and optional type hints into an offline reference."""
import ast
import collections
import html
import json
import keyword
import re
import shutil
from pathlib import Path

def extract(SRC, OUT, info):
    DOC = SRC / "doc" / "_sources"
    TYPES = SRC / "lib/python/typings"
    warnings = []
    version = info["release"]
    release_notes = "docs/whatsnew/whatsnew" + version.replace(".", "") + ".rst.txt"
    if not (SRC / "doc/_sources" / release_notes[5:]).exists():
        release_notes = ""


    def write(name, data):
        path = OUT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("utf-8"))


    def copy(src, dest):
        dst = OUT / dest
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if src.read_bytes() != dst.read_bytes():
            raise IOError("复制后校验失败 " + str(src))


    def lines_json(items):
        return "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items)


    def paths(folder, pattern):
        return sorted(folder.rglob(pattern), key=lambda p: p.as_posix().lower())


    def code_samples(f, dest):
        source = SRC / "doc" / f.relative_to(DOC).as_posix().replace(".rst.txt", ".html")
        if not source.is_file():
            warnings.append("缺少示例 HTML " + f.name)
            return 0
        page = source.read_text("utf8", errors="replace")
        blocks = re.findall(r'<div class="highlight-([\w+-]+)[^"]*">\s*<div class="highlight"><pre>(.*?)</pre>', page, re.S)
        if len(blocks) != page.count("<pre>"):
            warnings.append("示例 HTML 格式有变化 " + f.name)
        chunks = ["# " + (f.read_text("utf8").splitlines() or [f.stem])[0].strip(), "", "Source: " + dest.as_posix(), ""]
        for lang, snippet in blocks:
            snippet = re.sub(r'<span class="linenos">.*?</span>', '', snippet)
            code = html.unescape(re.sub('<[^>]+>', '', snippet))
            fence = chr(96) * max(4, 1 + max(map(len, re.findall(chr(96) + '+', code)), default=0))
            chunks.extend([fence + lang, code.rstrip("\n"), fence, ""])
        if blocks:
            write("examples/" + f.relative_to(DOC / "examples").as_posix()[:-8] + ".md", "\n".join(chunks))
        return len(blocks)


    rows, bases, enums, signals = [], {}, collections.defaultdict(dict), set()
    catalog = []
    directives = re.compile(r"^(\s*)\.\. (?:py:)?(method|function|staticmethod|class|attribute|data|module)::\s*(.*)")


    def index_page(f, dest, owner, version):
        lines = f.read_text("utf-8-sig").splitlines()
        page_deprecated = re.search(r"(?im)^\s*\**deprecated\b", "\n".join(lines).partition("\nSummary\n")[0].split(".. method::")[0].split(".. py:method::")[0])
        n0 = len(rows)
        section = nested = v1class = ""
        for line in lines:
            if line.startswith("(Inherits :py:class:"):
                if chr(96) in line:
                    bases[owner] = line.split(chr(96))[1]
                break
        for i, line in enumerate(lines):
            if i+1 < len(lines) and lines[i+1].startswith("===") and line.strip():
                section = line.strip()
            match = directives.match(line)
            if not match:
                continue
            indent, kind, sig = match.groups()
            sig = sig.strip()
            short = sig.partition("(")[0].strip()
            if version == "v1":
                if kind == "class":
                    v1class = short
                elif kind in ("method", "attribute", "staticmethod") and v1class and v1class != owner and short != v1class:
                    short = v1class + "." + short
            if version == "v2" and kind == "class" and indent:
                nested = short
                kind = "enum"
                enums[owner][nested] = []
            if version == "v2" and kind == "data" and nested:
                enums[owner][nested].append(short)
                short = nested + "." + short
            if version == "v2" and kind == "method" and section == "Signals":
                kind = "signal"
                signals.add(short)
            full = short if short == owner or short.startswith(owner + ".") else owner + "." + short
            end = i+1
            while end < len(lines):
                s = lines[end]
                if s.lstrip().startswith(".. _") or directives.match(s) or (s and not s[0].isspace() and kind != "class") or s == "Summary":
                    break
                end += 1
            while end > i+1 and not lines[end-1].strip():
                end -= 1
            block = "\n".join(lines[i+1:end])
            row = dict(api=version, name=full, kind=kind, signature=sig,
                       file=dest.as_posix(), line=i+1, end=end)
            ret = re.search(r"^[ \t]*:rtype:[ \t]*(.+)$", block, re.M)
            if ret:
                row["returns"] = ret[1].strip()
            fields = re.findall(r"^[ \t]*:type(?:[ \t]+([^:\n]+))?:[ \t]*([^\n]+)", block, re.M)
            if fields:
                row["types"] = [[key.strip(), value.strip()] for key, value in fields]
            if page_deprecated or re.search(r"(?im)^[ \t]*(?:\.\. )?\**deprecated\b", block):
                row["deprecated"] = True
            if kind == "class" and owner in bases:
                row["base"] = bases[owner]
            rows.append(row)
        catalog.append((version, owner, dest.as_posix(), len(rows) - n0))


    examples = 0
    docs = paths(DOC, "*.rst.txt")
    for f in docs:
        dest = Path("docs") / f.relative_to(DOC)
        copy(f, dest)
        if f.name.startswith("class_"):
            index_page(f, dest, f.name[6:-8], "v2")
        elif f.name.startswith("module_"):
            index_page(f, dest, f.name[7:-8], "v1")
        elif dest.parts[1] == "examples":
            examples += code_samples(f, dest)
    if not rows or not any(row["api"] == "v2" and row["kind"] == "method" for row in rows):
        raise ValueError("未识别到 API v2 方法，安装不完整或文档格式已改变，未发布。")
    if any(not count for _, _, _, count in catalog):
        warnings.append("部分 API 页未识别到声明，请检查 API_MAP.md 中计数为 0 的页面。")
    if not any(row["api"] == "v1" for row in rows):
        warnings.append("未找到 v1 声明，版本差异可能包含文档缺失。")
    write("api.jsonl", lines_json(rows))
    write("inheritance.json", json.dumps(bases, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    plugins = SRC / "lib/plugins/WIN64/Scripts"
    for f in paths(plugins, "*"):
        if f.suffix in (".py", ".ui"):
            copy(f, Path("plugins") / f.relative_to(plugins))
    for rel in ("lib/python/Lib/uiTools.py", "lib/python/vred_docstrings.py"):
        if (SRC / rel).is_file():
            copy(SRC / rel, "reference/" + Path(rel).name + ".txt")
    copy(Path(__file__).with_name("lookup.py"), "lookup.py")


    def valid(s):
        return s.isidentifier() and not keyword.iskeyword(s)


    changes = []
    enhanced = collections.Counter()


    def stub(f):
        src = f.read_text("utf-8-sig").splitlines()
        for i, old in enumerate(src):
            new = old
            if old.strip().startswith("def "):
                new = old.replace("def ..)(", "def setTessellationOptions(")
                new = new.replace("mime-type,", "mime_type,").replace("import: bool", "import_: bool")
                new = new.replace("node: NodePtr = None, enable: bool)", "node: NodePtr, enable: bool)")
            if old.strip().startswith(("def operator=(", "def ~", "None: str")):
                new = "    # Invalid Python declaration omitted. See original."
            if new != old:
                changes.append(dict(file=f.name, original_line=i+1, original=old, replacement=new))
                src[i] = new
        tree = ast.parse("\n".join(src))
        v2 = f.name == "vrKernelServices.pyi"
        classes = {n.name.lstrip("_"): n.name for n in tree.body if isinstance(n, ast.ClassDef)}
        for cls in [tree] + [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            owner = getattr(cls, "name", "").lstrip("_")
            methods = collections.Counter(n.name for n in cls.body if isinstance(n, ast.FunctionDef))
            for n in cls.body:
                if not isinstance(n, ast.FunctionDef):
                    continue
                indent = " " * n.col_offset
                if v2 and owner + "." + n.name in signals:
                    if n.decorator_list:
                        for dec in n.decorator_list:
                            src[dec.lineno-1] = ""
                    src[n.lineno-1] = indent + n.name + ": _VredSignal"
                    enhanced["signals"] += 1
                elif methods[n.name] > 1 and not n.decorator_list:
                    src[n.lineno-1] = indent + "@overload\n" + src[n.lineno-1]
                    enhanced["overload_decorators"] += 1
            if not (v2 and owner) or cls.bases or src[cls.lineno-1].strip() != "class " + cls.name + ":":
                continue
            header = "class " + cls.name
            if bases.get(owner) in classes:
                header += "(" + classes[bases[owner]] + ")"
                enhanced["bases"] += 1
            extra = []
            if owner == "vrMaterialEntryType":
                attrs = {n.target.id for n in cls.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}
                for row in rows:
                    if row["kind"] == "data" and row["name"].startswith(owner + ".") and row["signature"] not in attrs:
                        extra.append("    " + row["signature"] + ": " + cls.name)
            for name, values in enums.get(owner, {}).items():
                if not valid(name):
                    continue
                for node in cls.body:
                    if isinstance(node, ast.ClassDef) and node.name == name:
                        for i in range(node.lineno-1, node.end_lineno):
                            src[i] = ""
                extra.append("    class " + name + ":")
                vals = list(dict.fromkeys(v for v in values if valid(v)))
                extra.extend(["        " + v + ": " + cls.name + "." + name for v in vals] or ["        ..."])
                enhanced["enum_members"] += len(vals)
            src[cls.lineno-1] = "\n".join([header + ":"] + extra)
        if v2:
            src.insert(2, """from PySide6.QtCore import QByteArray, QDate, QDateTime, QMimeData, QObject, QSize, QSizeF, QTime, QUuid
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QMatrix4x4, QQuaternion, QVector2D, QVector3D, QVector4D
from PySide6.QtWidgets import QToolBar, QWidget

class _VredSignal:
    def connect(self, slot: Callable[..., Any]) -> Any: ...
    def disconnect(self, slot: Callable[..., Any]) -> Any: ...
""")
        result = "# Offline editor copy. See STUBS.md and reference/typings/ for originals.\n" + "\n".join(src) + "\n"
        compile(result, f.name, "exec")
        write("typings/" + f.relative_to(TYPES).as_posix(), result)


    for f in paths(TYPES, "*"):
        if f.is_file() and (f.suffix == ".pyi" or f.name in ("py.typed", "pyrightconfig.json")):
            copy(f, "reference/typings/" + f.relative_to(TYPES).as_posix())
            if f.suffix == ".pyi":
                try:
                    stub(f)
                except (SyntaxError, ValueError, UnicodeError, IndexError) as exc:
                    warnings.append(f"{f.name} 无法生成编辑器副本，已保留原件。{exc}")
    if not any(TYPES.rglob("*.pyi")):
        warnings.append("此安装没有提供 .pyi 类型声明，仍可使用文档和检索。")
    write("STUBS.md", """# 静态声明

安装包原件位于 reference/typings/（若有）。typings/ 为编辑器副本，不能代替 VRED 运行库。
reference/repairs.jsonl 记录语法修正，含源文件行号。非法形参名可能改为占位符，应按位置传参。
编辑器副本还会尝试补充重载、Qt 导入、继承、枚举和简化的信号类型。以对应版本的 docs/ 和宿主实测为准。
inventory.json 记录提取结果和警告。缺少声明的版本可直接查阅 api.jsonl 与原文。
""")
    write("reference/repairs.jsonl", lines_json(changes))
    stats = dict(**info, warnings=warnings, release_notes=release_notes,
                 docs=len(docs), example_blocks=examples,
                 v2_pages=sum(a=="v2" for a,*_ in catalog), v1_pages=sum(a=="v1" for a,*_ in catalog),
                 stub_files=len(list(TYPES.rglob("*.pyi"))), syntax_repairs=len(changes),
                 enhancements=enhanced, directives=len(rows), kinds=collections.Counter(r["kind"] for r in rows))
    write("inventory.json", json.dumps(stats, indent=2) + "\n")
    toc = [f"# VRED {version} · Python API", ""]
    for title, link in [("v2 概览","docs/v2-overview.rst.txt"), ("版本更新", release_notes), ("v1 概览","docs/v1documentation/v1-overview.rst.txt")]:
        if link and (OUT / link).is_file():
            toc.append(f"- [{title}]({link})")
    toc.append("")
    for title, items in [
        ("API v2 服务", [c for c in catalog if c[0]=="v2" and c[1].endswith("Service")]),
        ("API v2 类型及对象", [c for c in catalog if c[0]=="v2" and not c[1].endswith("Service")]),
        ("API v1 模块", [c for c in catalog if c[0]=="v1"])]:
        toc.extend(["## " + title, "", "| 名称 | 直接基类 | 索引条目数 |", "| --- | --- | ---: |"])
        for _, owner, dest, count in items:
            toc.append(f"| [{owner}]({dest}) | {bases.get(owner, '')} | {count} |")
        toc.append("")
    toc.extend(["## 示例代码", ""])
    for f in paths(OUT / "examples", "*.md"):
        toc.append("- [" + f.relative_to(OUT / "examples").as_posix()[:-3] + "](" + f.relative_to(OUT).as_posix() + ")")
    write("API_MAP.md", "\n".join(toc) + "\n")
    return stats
