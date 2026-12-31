"""Write documentation entries, articles and version differences as Qt rich text."""
import difflib
import re
from html import escape

from tools.catalog import GROUPS, split_arguments
from .theme import DIN, MONO, colors

KINDS = {"class": "类", "module": "模块", "method": "方法", "function": "函数", "staticmethod": "静态方法", "enum": "枚举",
         "data": "枚举值", "signal": "信号", "attribute": "属性", "guide": "说明文章", "example": "示例"}
TOKEN = re.compile(r"""(?P<comment>\#.*)|(?P<string>[rbfu]{0,2}(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"))"""
                   r"""|(?P<word>\b(?:def|class|return|import|from|as|if|elif|else|for|while|in|not|and|or|is|None|True|False"""
                   r"""|try|except|finally|with|lambda|pass|break|continue|global|raise|yield)\b)""")
NAME = re.compile(r"\bvr[A-Zd]\w+(?:\.\w+)*")


def kind(entry):
    constructor = entry.owner and entry.member == entry.owner.rpartition(".")[2]
    return "构造方法" if constructor else KINDS.get(entry.kind, entry.kind)


def tidy(text):
    """Autodesk writes List[ vrdNode] on some pages."""
    return re.sub(r"\[\s+|\s+(?=\])", lambda m: m[0].strip(), text)


def styled(body):
    css = {k: v.replace('"', "'") for k, v in dict(colors, DIN=DIN, MONO=MONO).items()}
    return """<html><head><style>
body {{color:{ink}; font-size:14px}}
a {{color:{petrol}; text-decoration:none}}
p {{margin:0 0 9px 0; line-height:148%}}
.name {{font-family:{DIN}; font-size:29px; margin:0 0 5px 0; line-height:110%}}
.part {{font-size:16px; font-weight:600; margin:26px 0 7px 0}}
.code {{font-family:{MONO}; font-size:13px; margin:0; line-height:140%; white-space:pre-wrap}}
.mono {{font-family:{MONO}; font-size:13px}}
.soft {{color:{graphite}}}
.small {{color:{graphite}; font-size:12px}}
.amber {{color:{amber}}}
.red {{color:{red}}}
.green {{color:{green}}}
</style></head><body>{0}</body></html>""".format(body, **css)


def block(content, color="code"):
    return (f'<table width="100%" cellspacing="0" cellpadding="14" style="margin:4px 0 12px 0" bgcolor="{colors[color]}">'
            f'<tr><td><p class="code">{content}</p></td></tr></table>')


def python(text):
    """Color comments, strings and keywords of one or more lines."""
    out, last = [], 0
    for m in TOKEN.finditer(text):
        out.append(escape(text[last:m.start()]))
        color = {"comment": "graphite", "string": "green", "word": "petrol"}[m.lastgroup]
        out.append(f'<span style="color:{colors[color]}">{escape(m[0])}</span>')
        last = m.end()
    return "".join(out) + escape(text[last:])


def linked(text, catalog, skip=""):
    """Escape prose and link the VRED names in it that the catalog knows."""
    out, last = [], 0
    for m in NAME.finditer(text):
        entry = catalog.resolve(m[0]) if m[0] != skip else None
        if entry:
            out.append(escape(text[last:m.start()]) + f'<a href="api:{entry.api}:{entry.name}">{escape(m[0])}</a>')
            last = m.end()
    return ("".join(out) + escape(text[last:])).replace("\n", "<br>")


def spelled(row):
    """One declaration as code, with one argument per line when it is long."""
    row = dict(row, returns=tidy(row.get("returns", "")), types=[(a, tidy(b)) for a, b in row.get("types", [])])
    name = row["name"].rpartition(".")[2]
    if "(" not in row["signature"]:
        return name + (f": {row['types'][0][1]}" if row.get("types") else "")
    types = dict(row.get("types", []))
    arguments = [a + (f": {types[a]}" if types.get(a) else "") + (f" = {d}" if d is not None else "")
                 for a, d in split_arguments(row["signature"])]
    tail = f" → {row['returns']}" if row.get("returns") else ""
    text = f"{name}({', '.join(arguments)}){tail}"
    return text if len(text) < 72 else f"{name}(\n    " + ",\n    ".join(arguments) + f"\n){tail}"


def members(catalog, entry):
    found = catalog.members.get((entry.api, entry.name), [])
    html = []
    for title, kinds in (("枚举值", ("data",)), ("方法", GROUPS["method"]), ("信号", ("signal",)), ("枚举", ("enum",)),
                         ("属性", ("attribute",)), ("类", ("class", "module"))):
        listed = [e for e in found if e.kind in kinds]
        if not listed:
            continue
        rows = "".join(
            f'<tr><td width="42%" style="padding:5px 14px 5px 0"><a class="mono" href="api:{e.api}:{e.name}">{escape(e.member)}</a></td>'
            f'<td style="padding:5px 0" class="soft">{"<span class=amber>已弃用。</span>" if e.deprecated else ""}{e.new + " 新增。" if "." in e.new else ""}{escape(e.summary[:180])}</td></tr>'
            for e in listed)
        html.append(f'<p class="part">{title} <span class="soft">{len(listed)}</span></p><table width="100%" cellspacing="0">{rows}</table>')
    return "".join(html)


def heading(entry, extra=""):
    owner = f'<a href="api:{entry.api}:{entry.owner}">{escape(entry.owner)}</a> 的' if entry.owner else ""
    generation = {"v1": "，旧版接口（v1）", "v2": "，新版接口（v2）"}.get(entry.api, "")
    return (f'<p class="name">{escape(entry.member or entry.name)}</p>'
            f'<p class="soft">{owner}{kind(entry)}{generation}{extra}</p>')


def entry_page(catalog, entry):
    html = [heading(entry)]
    if entry.deprecated:
        html.append(f'<table width="100%" cellspacing="0" cellpadding="10" style="margin:4px 0 12px 0" bgcolor="{colors["amber_tint"]}">'
                    '<tr><td class="amber">Autodesk 已弃用它，新脚本请找替代接口。</td></tr></table>')
    news = catalog.news(entry)
    if news:
        html.append(f"<p>{escape(news)}</p>")
    base = catalog.bases.get(entry.name) if entry.kind == "class" else None
    if base:
        html.append(f'<p>继承自 {linked(base, catalog)}，也可以使用它的全部方法。</p>')
    prose = entry.kind in GROUPS["class"] or entry.kind == "enum"
    rows = entry.rows if not prose else [r for r in entry.rows if "(" in r["signature"]] or entry.rows[:1] or [None]
    several = len(rows) > 1
    for number, r in enumerate(rows, 1):
        doc = catalog.doc(entry, r)
        if several:
            html.append(f'<p class="part">第 {number} 种写法</p>')
        if r and (not prose or "(" in r["signature"]):
            shown = dict(r, types=[[p[0], p[1]] for p in doc.parameters if p[1]] or r.get("types", []),
                         returns=doc.returns or r.get("returns", ""))
            html.append(block(python(spelled(shown))))
        for is_code, text in doc.text:
            html.append(block(python(text)) if is_code else f"<p>{linked(text, catalog, entry.name)}</p>")
        if doc.parameters:
            html.append('<table width="100%" cellspacing="0" style="margin:6px 0 10px 0"><tr>' + "".join(
                f'<td width="{w}%" class="small" style="padding:4px 14px 6px 0">{t}</td>'
                for t, w in (("参数", 23), ("类型", 25), ("默认值", 21), ("说明", 31))) + "</tr>")
            for name, form, default, text in doc.parameters:
                value = '<span class="soft">必填</span>' if default is None else f'<span class="mono">{escape(default)}</span>'
                html.append("<tr>" + "".join(f'<td style="padding:6px 14px 6px 0; border-top:1px solid {colors["line"]}">{cell}</td>' for cell in (
                    f'<span class="mono"><b>{escape(name)}</b></span>', f'<span class="mono">{linked(tidy(form), catalog)}</span>',
                    value, linked(text, catalog))) + "</tr>")
            html.append("</table>")
        if doc.returned or doc.returns and doc.parameters:
            html.append(f'<p><span class="soft">返回</span>&nbsp; <span class="mono">{linked(tidy(doc.returns), catalog)}</span>&nbsp; {linked(doc.returned, catalog)}</p>')
    html.append(members(catalog, entry))
    used = catalog.usages(entry) if entry.api else []
    if used:
        html.append('<p class="part">官方示例里的用法</p>')
        for example, at, text in used:
            html.append(f'<p style="margin-bottom:0"><a href="article:{at}:{escape(example.file)}">{escape(example.title)}</a></p>' + block(python(text[:220])))
    return styled("".join(html))


def article_page(catalog, entry, target=-1):
    """Show an example or guide. The target line is marked and carries the anchor "here"."""
    lines = catalog.lines(entry.file)
    html = [heading(entry)]
    code, fence = None, ""
    for i, line in enumerate(lines):
        text = line.strip()
        if code is not None:
            if text == fence:
                html.append(block("\n".join(code)))
                code = None
            else:
                shown = python(line) or " "
                code.append(f'<a name="here"></a><span style="background-color:{colors["tint"]}">{shown}</span>' if i == target else shown)
        elif text.startswith("```"):
            fence, code = re.match("`+", text)[0], []
        elif not text or i < 4 and (text.startswith(("Source: ", "[Autodesk VRED")) or text.lstrip("# ") == entry.title):
            continue
        elif text.startswith("#"):
            html.append(f'<p class="part">{escape(text.lstrip("# "))}</p>')
        else:
            html.append(f"<p>{linked(text, catalog)}</p>")
    if code:
        html.append(block("\n".join(code)))
    return styled("".join(html))


def marked(old, new):
    """Highlight the words that differ between two declarations."""
    words = [re.findall(r"\w+|\s+|[^\w\s]", s) for s in (old, new)]
    result = ["", ""]
    for tag, a, b, c, d in difflib.SequenceMatcher(None, *words, autojunk=False).get_opcodes():
        for side, part in enumerate(("".join(words[0][a:b]), "".join(words[1][c:d]))):
            text = escape(part)
            if tag != "equal" and part.strip():
                text = f'<span style="background-color:{colors["green_tint" if side else "red_tint"]}">{text}</span>'
            result[side] += text
    return result


REASONS = dict(
    removed="{new} 的文档里找不到它。可能是删除或改名，也可能是官网漏写，请在 VRED 里确认。",
    added="{old} 的文档里没有它。脚本要兼容旧版本时，请先判断接口是否存在。",
    deprecated="{new} 把它标成了弃用。现有脚本暂时可用，新脚本请找替代接口。",
    changed="两个版本的写法不同，标出的部分有变化。")


def change_page(report, group, entry):
    old, new = report["old"], report["new"]
    owner, _, name = entry["name"].rpartition(".")
    generation = "新版接口（v2）" if entry["api"] == "v2" else "旧版接口（v1）"
    html = [f'<p class="name">{escape(name)}</p><p class="soft">{escape(owner + "，" if owner else "")}{generation}</p>',
            f"<p>{REASONS[group].format(old=old, new=new)}</p>"]
    before, after = ([spelled(r) for r in entry[side]] for side in ("before", "after"))
    colored = [[escape(s) for s in before], [escape(s) for s in after]]
    if len(before) == len(after) == 1:
        first, second = marked(before[0], after[0])
        colored = [[first], [second]]
    for version, texts, rows in ((old, colored[0], entry["before"]), (new, colored[1], entry["after"])):
        if texts:
            html.append(f'<p class="part">VRED {version}</p>')
        for text, r in zip(texts, rows):
            html.append(block(text + ('\n<span class="amber"># 已弃用</span>' if r.get("deprecated") else "")))
    if before == after and not any(r.get("deprecated") for r in entry["before"] + entry["after"]):
        html.append('<p class="soft">写法相同，差别在分类或继承关系上。</p>')
    return styled("".join(html))


def welcome_page(version, meta):
    examples = ("vrNodeService.findNode", "vrdNode", "vrFileIOService", "vrScenegraphTypes.NodeType", "vrCameraService.createCamera")
    links = "".join(f'<p><a class="mono" href="find:{e}">{e}</a></p>' for e in examples)
    source = "Autodesk 官网" if meta.get("source_type") == "autodesk_help" else "本机安装的 VRED"
    return styled(f'<p class="name">VRED {version}</p><p class="soft">来自 {source}，共 {meta["directives"]:,} 条接口声明和 {meta["example_blocks"]:,} 段示例代码。</p>'
                  f'<p class="part">可以这样搜</p>{links}<p class="soft">不用写全。输入 <span class="mono">select node</span> 这样的几个单词，也能找到相关接口。文档是英文的，请用英文搜索。</p>')


def missing_page(query, version, elsewhere, unfiltered=0):
    text = f'<p class="name">没有找到</p><p class="soft">VRED {version} 的文档里没有与 <span class="mono">{escape(query)}</span> 匹配的内容。</p>'
    if unfiltered:
        text += f'<p>这一类里没有，但全部内容里有 {unfiltered:,} 项匹配。<a href="group:all">查看全部</a></p>'
    elif not query.isascii():
        text += "<p>文档是英文的，请换成英文单词，例如把“节点”换成 node。</p>"
    elif elsewhere:
        text += "".join(f'<p>VRED {v} 里有 {n} 项匹配。<a href="version:{v}">切换到 {v}</a></p>' for v, n in elsewhere)
    else:
        text += "<p>检查一下拼写，或只输入名称中的一部分。</p>"
    return styled(text)
