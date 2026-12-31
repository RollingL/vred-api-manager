"""Read one local VRED snapshot for the desktop app: instant search and structured documentation."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

GROUPS = {"class": ("class", "module"), "method": ("method", "function", "staticmethod"),
          "enum": ("enum", "data"), "signal": ("signal",), "article": ("guide", "example")}
SECTIONS = ("Summary", "Functions", "Functions:", "Methods", "Classes", "Signals", "Signals:",
            "Attributes", "Instance Variables")
PARAMETER = re.compile(r"^(?:Parameters?:? )?\*{0,2}([\w-]+) \((.+?)\)(?:\s*[–—-]+\s*(.*))?$")


@dataclass
class Entry:
    api: str
    name: str
    kind: str
    rows: list = field(default_factory=list)
    file: str = ""
    title: str = ""
    summary: str = ""
    new: str = ""      # the release that added it, "?" when Autodesk does not say
    changed: str = ""  # the release that changed its parameters or overloads

    def __post_init__(self):
        self.owner, _, self.member = self.name.rpartition(".")
        if self.kind in GROUPS["article"]:
            self.owner, self.member = "", self.title
        self.folded = (self.title or self.name).casefold()
        self.short = self.member.casefold()

    @property
    def deprecated(self):
        return bool(self.rows) and all(r.get("deprecated") for r in self.rows)


@dataclass
class Doc:
    text: list = field(default_factory=list)      # (is_code, content)
    parameters: list = field(default_factory=list)  # [name, type, default, description]
    returns: str = ""
    returned: str = ""


def split_arguments(signature):
    """Return [(name, default)] of a documented signature. Brackets and quotes may contain commas."""
    start = signature.find("(")
    if start < 0:
        return []
    parts, depth, quote, current = [], 0, "", ""
    for char in signature[start+1:]:
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            if not depth:
                break
            depth -= 1
        elif char == "," and not depth:
            parts.append(current)
            current = ""
            continue
        current += char
    parts.append(current)
    result = []
    for part in parts:
        name, equals, default = part.partition("=")
        if name.strip():
            result.append((name.strip(), default.strip() if equals else None))
    return result


def plain(text):
    """Drop the reStructuredText roles found in locally installed documentation."""
    text = re.sub(r":(?:py:)?\w+:`~?\.?([^`<]+?)\s*(?:<[^`]*>)?`", r"\1", text)
    text = re.sub(r"\[([\w. ,]+)\]\(#[^)]*\)", r"\1", text)
    return re.sub(r"\*\*(.+?)\*\*|``(.+?)``", lambda m: m[1] or m[2], text).strip()


def describe(lines, row, rst=False):
    """Turn the original lines below a declaration into description, parameters and return value."""
    doc = Doc()
    values = {name.lstrip("*"): default for name, default in split_arguments(row["signature"])}
    found = {}
    mode = "text"
    code = None

    def parameter(name):
        if name not in found:
            found[name] = [name, "", values.get(name), ""]
        return found[name]

    def finish():
        nonlocal code
        if code and any(line.strip() for line in code):
            doc.text.append((True, "\n".join(code).strip("\n")))
        code = None

    last = None
    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            # Web pages are saved without blank lines, except around code.
            following = next((s.strip() for s in lines[index+1:] if s.strip()), "")
            if rst or not following:
                continue
            prose = following.startswith(("Parameter", "Return")) or re.fullmatch(r"[A-Z][^=()]*[.:]", following)
            if code is None and not prose:
                code = []
            elif code is not None and prose:
                finish()
            elif code is not None:
                code.append("")
            continue
        if code is not None:
            code.append(raw)
            continue
        directive = re.match(r"^:(param|type|returns?|rtype)(?: ([^:]*))?:\s*(.*)$", line)
        if directive:
            what, name, value = directive.groups()
            name = (name or "").split(" ")[-1]
            if what in ("param", "type") and name:
                last = parameter(name)
                last[3 if what == "param" else 1] = plain(value)
                mode = "parameters"
            elif what == "rtype":
                doc.returns = plain(value)
            elif what.startswith("return"):
                doc.returned = plain(value)
                mode = "returns"
            continue
        if rst and line.startswith(".."):
            continue
        if line in ("Parameters", "Parameters:", "Parameter", "Parameter:"):
            mode, last = "parameters", None
            continue
        if re.fullmatch(r"Returns? type:?", line):
            mode = "rtype"
            continue
        if line in ("Returns", "Returns:"):
            mode = "returns"
            continue
        if line.startswith("Returns: "):
            kind, dash, text = re.match(r"^(.*?)(?:( [–—] )(.*))?$", line[9:]).groups()
            doc.returns, doc.returned = (kind, text) if dash else ("", kind)
            if not dash and " " not in kind:
                doc.returns, doc.returned = kind, ""
            mode = "text"
            continue
        match = PARAMETER.match(line)
        if match and (mode == "parameters" and (match[1] in values or not values) or line.startswith("Parameter")):
            last = parameter(match[1])
            last[1], last[3] = match[2], match[3] or ""
            mode = "parameters"
        elif mode == "parameters" and last:
            last[3] = (last[3] + "\n" + line).strip()
        elif mode == "rtype":
            doc.returns = plain(line)
            mode = "text"
        elif mode == "returns":
            doc.returned = (doc.returned + " " + plain(line)).strip()
        elif not re.match(r"^\(?Inherits ", line):
            doc.text.append((False, plain(line)))
    finish()
    for name, kind in row.get("types", []):
        if name and not parameter(name)[1]:
            found[name][1] = plain(kind)
    for name, default in values.items():
        if name.isidentifier():
            parameter(name)
    order = list(values)
    doc.parameters = sorted(found.values(), key=lambda p: order.index(p[0]) if p[0] in order else len(order))
    # Autodesk repeats the type before an empty description when only a summary exists.
    doc.returns = doc.returns or plain(row.get("returns", ""))
    if doc.returned == doc.returns:
        doc.returned = ""
    return doc


class Catalog:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.files = {}
        self.examples = None
        meta = json.loads((self.folder/"inventory.json").read_text("utf8"))
        self.rst = meta.get("source_type") != "autodesk_help"
        source = self.folder/"sources.json"
        self.sources = json.loads(source.read_text("utf8")) if source.is_file() else {}
        self.bases = {}
        if (self.folder/"inheritance.json").is_file():
            self.bases = json.loads((self.folder/"inheritance.json").read_text("utf8"))
        self.entries = []
        self.index = {}
        self.members = {}
        pages = {}
        for line in (self.folder/"api.jsonl").read_text("utf8").splitlines():
            row = json.loads(line)
            key = (row["api"], row["name"])
            entry = self.index.get(key)
            if entry is None:
                entry = self.index[key] = Entry(row["api"], row["name"], row["kind"], file=row["file"])
                self.entries.append(entry)
            if not any(r["signature"] == row["signature"] and r["kind"] == row["kind"] for r in entry.rows):
                entry.rows.append(row)
            pages.setdefault((row["api"], row["name"].split(".")[0]), row["file"])
        # Modules of API v1 are pages without a declaration of their own.
        for (api, owner), file in pages.items():
            if (api, owner) not in self.index:
                self.index[api, owner] = entry = Entry(api, owner, "module", file=file)
                self.entries.append(entry)
        for entry in self.entries:
            entry.summary = self.first_line(entry)
            if entry.owner:
                self.members.setdefault((entry.api, entry.owner), []).append(entry)
        self.articles("docs/guides", "*.txt", "guide")
        self.articles("examples", "*.md", "example")
        news = self.folder.parent.parent/"changes"/f"new_in_{self.folder.name}.json"
        news = json.loads(news.read_text("utf8")) if news.is_file() else {}
        self.previous = news.get("previous", "")
        self.names = {}
        for entry in self.entries:
            if entry.api:
                entry.new = news.get("new", {}).get(entry.api, {}).get(entry.name, "")
                entry.changed = news.get("changed", {}).get(entry.api, {}).get(entry.name, "")
                self.names.setdefault(entry.name, entry)
        for entry in list(self.names.values()):  # Only when the capitals do not match exactly.
            self.names.setdefault(entry.name.casefold(), entry)

    def news(self, entry):
        """Say in which release an interface came, for people whose VRED is older than the documentation."""
        year = self.folder.name[:4]
        if entry.new == "?":
            return f"{self.previous} 的文档里没有它，官方也没有写明从 {year} 的哪个小版本开始提供。"
        if entry.new and entry.new[:4] > year:
            return f"按官方更新说明，它从 {entry.new} 开始提供。Autodesk 把后来的页面放进了 {year} 的文档，VRED {year} 里没有它。"
        if entry.new:
            return f"按官方更新说明，它从 {entry.new} 开始提供，更早的版本里没有。"
        if entry.changed:
            return f"按官方更新说明，{entry.changed} 改过它的参数或写法，更早的版本不一定支持下面的全部写法。"
        return ""

    def lines(self, file):
        if file not in self.files:
            path = (self.folder/file).resolve()
            if not path.is_relative_to(self.folder.resolve()):
                raise ValueError("索引指向资料库之外。")
            self.files[file] = path.read_text("utf8", errors="replace").splitlines()
        return self.files[file]

    def articles(self, folder, pattern, kind):
        for path in sorted((self.folder/folder).rglob(pattern)):
            file = path.relative_to(self.folder).as_posix()
            lines = self.lines(file)
            title = self.sources.get(file, {}).get("title") or next((s.lstrip("# ") for s in lines if s.startswith("# ")), path.stem)
            entry = Entry("", file, kind, file=file, title=title)
            if kind == "example" and len(path.relative_to(self.folder/folder).parts) > 1:
                entry.summary = path.parent.name.replace("-", " ")
            self.entries.append(entry)

    def excerpt(self, entry, row=None):
        """Original lines below the declaration, without the member summary that follows it."""
        lines = self.lines(entry.file)
        if row is None:
            row = entry.rows[0] if entry.rows else None
        if row is None:
            start = next((i for i, s in enumerate(lines) if s.strip().replace("(Deprecated) ", "") == entry.name), 1) + 1
            block = lines[start:start+40]
        else:
            block = lines[row["line"]:row["end"]]
        if entry.kind in GROUPS["class"]:
            block = block[1:] if block[:1] and block[0].strip() in (entry.name, "class " + entry.name) else block
            stop = next((i for i, s in enumerate(block) if s.strip() in SECTIONS), len(block))
            block = block[:stop]
        return block

    def first_line(self, entry):
        for line in self.excerpt(entry):
            line = line.strip()
            if line.startswith((":", "..", "(Inherits", "Parameter", "Return")):
                if line.startswith(("Parameter", "Return")) and entry.kind not in GROUPS["class"]:
                    break
                continue
            if line and line not in SECTIONS and set(line) - set("=-~"):
                return plain(line)
        return ""

    def doc(self, entry, row=None):
        row = row or (entry.rows[0] if entry.rows else {"signature": ""})
        return describe(self.excerpt(entry, row if entry.rows else None), row, self.rst)

    def resolve(self, name):
        """Find an entry by the name used in code, including inherited members and short enum values."""
        name = name.strip().removesuffix("()")
        name = name if name in self.names else name.casefold()  # optimizeMaterials is a function, OptimizeMaterials a constant.
        if name in self.names:
            return self.names[name]
        owner, _, member = name.partition(".")
        bases = {k.casefold(): v.casefold() for k, v in self.bases.items()} if member else {}
        seen = set()
        while member and owner and owner not in seen:
            seen.add(owner)
            if owner + "." + member in self.names:
                return self.names[owner + "." + member]
            for entry in self.entries:
                if entry.kind == "data" and entry.short == member and entry.folded.startswith(owner + "."):
                    return entry
            owner = bases.get(owner)
        return None

    def search(self, query, group="all", limit=400):
        query = " ".join(query.casefold().replace("()", "").split())
        kinds = GROUPS.get(group)
        pool = [e for e in self.entries if kinds is None or e.kind in kinds]
        if not query:
            if kinds is None:
                pool = [e for e in pool if e.kind in GROUPS["class"]]
            pool.sort(key=lambda e: (e.api == "v1", e.deprecated, e.kind == "example",
                                     not e.name.endswith("Service"), e.summary if e.kind == "example" else "", e.folded))
            return pool[:limit], len(pool)
        terms = query.split()
        found = []
        for entry in pool:
            full, short = entry.folded, entry.short
            if full == query:
                score = 0
            elif short == query:
                score = 1
            elif short.startswith(query):
                score = 2
            elif full.startswith(query):
                score = 3
            elif query in short or len(terms) > 1 and all(t in short for t in terms):
                score = 4
            elif query in full or all(t in full for t in terms):
                score = 5
            elif all(t in entry.summary.casefold() or t in full for t in terms):
                score = 7
            else:
                continue
            found.append((score, entry.api == "v1", entry.deprecated, entry.kind == "data",
                          len(short), full, entry))
        found.sort(key=lambda item: item[:-1])
        result = [item[-1] for item in found]
        if "." in query and (not found or found[0][0] > 3):
            exact = self.resolve(query)
            if exact and (kinds is None or exact.kind in kinds):
                result = [exact, *(e for e in result if e is not exact)]
        return result[:limit], len(result)

    def usages(self, entry, limit=6):
        """Lines in Autodesk's examples that use an entry: [(example, line number, text)]."""
        if self.examples is None:
            self.examples = [(e, self.lines(e.file)) for e in self.entries if e.kind == "example"]
        name = entry.name.rpartition(".")[2] if entry.owner else entry.name
        if entry.kind == "data":
            pattern = r"\b%s\.(?:%s\.)?%s\b" % tuple(map(re.escape, (entry.name.split(".")[0], entry.owner.rpartition(".")[2], name)))
        elif entry.owner.endswith("Service"):
            pattern = r"\b%s\.%s\b" % (re.escape(entry.owner), re.escape(name))
        elif entry.kind in GROUPS["method"]:
            pattern = (r"\.%s\(" if entry.api == "v2" else r"(?<![\w.])%s\(") % re.escape(name)
        else:
            pattern = r"\b%s\b" % re.escape(name)
        found = []
        for example, lines in self.examples:
            hit = next((i for i, s in enumerate(lines) if i > 3 and re.search(pattern, s) and not s.lstrip().startswith("#")), None)
            if hit is not None:
                found.append((example, hit, lines[hit].strip()))
                if len(found) == limit:
                    break
        return found
