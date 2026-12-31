"""The four pages: look up, compare, library and settings."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLineEdit, QScrollArea, QSplitter, QVBoxLayout, QWidget,
)

import manager
import updater
from compare import ID, versions, write_atomic
from tools.catalog import GROUPS, Catalog
from . import render
from .theme import Check, Picker, Reader, Results, Segments, button, copy, label, row, rule


def installations(paths):
    result = []
    for source in manager.discover(paths):
        try:
            release = manager.inspect(source)["release"]
            if int(release.split(".")[0]) >= 2026 and (source/"doc/_sources").is_dir():
                result.append((release, source))
        except (OSError, ValueError):
            continue
    return sorted(result, key=lambda entry: tuple(map(int, entry[0].split("."))), reverse=True)


def shown_path(path):
    """A path that can be pasted into a terminal or an instruction file."""
    path = Path(path)
    if sys.platform != "win32" and path.is_relative_to(Path.home()):
        text = "~/" + path.relative_to(Path.home()).as_posix()
        return text if " " not in text else f'"{path}"'
    return f'"{path}"' if " " in str(path) else str(path)


def instructions(root, version):
    python = "python" if sys.platform == "win32" else "python3"
    return (f"VRED API 文档在 {shown_path(root)}，本项目使用 {version}。\n"
            f"写代码前先运行 {python} {shown_path(root/'versions'/version/'lookup.py')} 接口名 --detail 核对。\n"
            "结果里的 new in 是接口开始提供的版本。目标 VRED 比它旧时，不要使用这个接口。\n"
            "查不到时再搜索 docs 文件夹，不要凭记忆编造接口。")


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


class Split(QSplitter):
    """A list on the left, documentation on the right."""
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setHandleWidth(1)
        self.setChildrenCollapsible(False)
        side, body = QWidget(), QWidget()
        body.setObjectName("paper")
        body.setAttribute(Qt.WA_StyledBackground)
        side.setMinimumWidth(300)
        body.setMinimumWidth(480)
        self.addWidget(side)
        self.addWidget(body)
        self.setStretchFactor(1, 1)
        self.setSizes([370, 750])
        self.side, self.body = QVBoxLayout(side), QVBoxLayout(body)
        self.side.setContentsMargins(0, 16, 0, 0)
        self.side.setSpacing(8)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.reader = Reader()


class SearchPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_, self.root = window, window.root
        self.catalogs = {}
        self.default = ""
        self.catalog = self.entry = None
        self.target = -1
        self.past, self.future = [], []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        split = self.split = Split()
        layout.addWidget(split)
        self.version = Picker(numerals=True)
        self.version.setAccessibleName("文档版本")
        self.version.currentTextChanged.connect(self.load)
        self.query = QLineEdit()
        self.query.setObjectName("search")
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("搜索接口、类或示例")
        self.query.setAccessibleName("搜索")
        self.query.installEventFilter(self)
        self.group = Segments((("all", "全部"), ("class", "类"), ("method", "方法"), ("enum", "枚举"), ("signal", "信号"), ("article", "文章")))
        self.count = label("")
        self.results = Results()
        self.results.setAccessibleName("搜索结果")
        box = QVBoxLayout()
        box.setContentsMargins(20, 0, 16, 0)
        box.setSpacing(9)
        row(box, label("VRED", "heading"), self.version, None)
        box.addWidget(self.query)
        box.addWidget(self.group)
        box.addWidget(self.count)
        split.side.addLayout(box)
        split.side.addWidget(self.results, 1)
        self.back = button("‹ 后退", lambda: self.travel(self.past, self.future), "quiet", "回到上一条")
        self.forward = button("前进 ›", lambda: self.travel(self.future, self.past), "quiet", "再到下一条")
        self.official = button("官网原文", self.open_official, "quiet", "在浏览器中打开 Autodesk 的原始页面")
        self.name = button("复制名称", lambda: copy(self.name, self.entry.name), "quiet")
        self.brief = button("复制给 AI", lambda: copy(self.brief, self.briefing()), "", "复制写法、参数和文档位置，可以直接粘贴给 AI")
        bar = QHBoxLayout()
        bar.setContentsMargins(20, 10, 20, 8)
        bar.setSpacing(4)
        for w in (self.back, self.forward):
            bar.addWidget(w)
        bar.addStretch()
        for w in (self.official, self.name, self.brief):
            bar.addWidget(w)
        split.body.addLayout(bar)
        split.body.addWidget(split.reader, 1)
        self.reader = split.reader
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.setInterval(60)
        self.delay.timeout.connect(self.search)
        self.query.textChanged.connect(lambda: self.delay.start())
        self.query.returnPressed.connect(self.search)
        self.group.changed.connect(lambda key: self.search())
        self.results.chosen.connect(self.pick)
        self.reader.anchorClicked.connect(self.follow)

    def eventFilter(self, watched, event):
        if watched is self.query and event.type() == QEvent.KeyPress:
            step = {Qt.Key_Down: 1, Qt.Key_Up: -1, Qt.Key_PageDown: 8, Qt.Key_PageUp: -8}.get(event.key())
            if step:
                self.results.move(step)
                return True
            if event.key() == Qt.Key_Escape and self.query.text():
                self.query.clear()
                return True
        return super().eventFilter(watched, event)

    def refresh(self, names, default):
        """Called when the library changes. Keep the version, query and entry when they still exist."""
        self.catalogs = {k: v for k, v in self.catalogs.items() if k in names}
        chosen = self.version.currentText()
        # Someone who reads the default version moves along when the default changes.
        wanted = chosen if chosen in names and chosen != self.default else default
        self.default = default
        self.version.blockSignals(True)
        self.version.clear()
        self.version.addItems(names[::-1])
        self.version.setCurrentText(wanted)
        self.version.blockSignals(False)
        for control in (self.version, self.query, self.group):
            control.setEnabled(bool(names))
        if not names:
            self.catalog = self.entry = None
            self.results.fill([])
            self.count.setText("")
            self.reader.show_html(render.styled(
                '<p class="name">还没有文档</p><p>先下载一个 VRED 版本的文档，下载后不联网也能查。</p><p><a href="page:library">去资料库下载</a></p>'))
            self.buttons()
        elif self.catalog is None or chosen != self.version.currentText():
            self.load(self.version.currentText())

    def load(self, version):
        if not version:
            return
        try:
            if version not in self.catalogs:
                self.catalogs[version] = Catalog(self.root/"versions"/version)
        except (OSError, ValueError, KeyError) as exc:
            self.window_.say(f"VRED {version} 的文档无法读取，请在资料库重新下载。（{exc}）", bad=True)
            return
        name = self.entry.name if self.entry else ""
        self.catalog, self.entry = self.catalogs[version], None
        self.past, self.future = [], []
        self.search(keep=name)

    def search(self, keep=""):
        self.delay.stop()
        if self.catalog is None:
            return
        text = self.query.text().strip()
        found, total = self.catalog.search(text, self.group.value)
        self.results.fill([self.line(e) for e in found])
        if text:
            self.count.setText(f"{total:,} 项" + (f"，显示前 {len(found)} 项" if total > len(found) else ""))
        else:
            self.count.setText(f"{total:,} 个类与模块" if self.group.value == "all" else f"{total:,} 项" + (
                f"，显示前 {len(found)} 项" if total > len(found) else ""))
        same = next((e for e in self.catalog.entries if e.name == keep), None) if keep else None
        if same:
            self.show_entry(same)
        elif text and found:
            self.show_entry(found[0])
        else:
            self.entry = None
            self.buttons()
            self.reader.show_html(self.page())

    def line(self, e):
        tag = render.kind(e)
        if e.deprecated:
            tag = "已弃用"
        elif "." in e.new:
            tag = e.new + " 新增"
        elif e.api == "v1":
            tag = "v1 " + tag
        detail = "，".join(s for s in (e.owner, e.summary) if s)
        if not detail:
            size = len(self.catalog.members.get((e.api, e.name), []))
            detail = f"包含 {size} 项" if size else "Autodesk 没有写说明" if e.api else "来自 Autodesk 官方文档"
        return e.member, detail, tag, "amber" if e.deprecated else "", e

    def page(self):
        version = self.version.currentText()
        if self.entry:
            if self.entry.kind in GROUPS["article"]:
                return render.article_page(self.catalog, self.entry, self.target)
            return render.entry_page(self.catalog, self.entry)
        text = self.query.text().strip()
        if not text:
            return render.welcome_page(version, json.loads((self.root/"versions"/version/"inventory.json").read_text("utf8")))
        elsewhere = []
        unfiltered = self.catalog.search(text)[1] if self.group.value != "all" else 0
        if not unfiltered and text.isascii() and len(text) > 2:
            for name in reversed(versions(self.root)):
                if name != version:
                    try:
                        if name not in self.catalogs:
                            self.catalogs[name] = Catalog(self.root/"versions"/name)
                        total = self.catalogs[name].search(text, self.group.value)[1]
                    except (OSError, ValueError, KeyError):
                        continue
                    if total:
                        elsewhere.append((name, total))
        return render.missing_page(text, version, elsewhere, unfiltered)

    def show_entry(self, entry, target=-1):
        self.entry, self.target = entry, target
        self.results.mark(entry)
        self.reader.show_html(self.page())
        if target >= 0:
            self.reader.scrollToAnchor("here")
        self.buttons()

    def pick(self, entry):
        """Going through the list with the arrow keys must not fill the history."""
        if QApplication.mouseButtons() == Qt.NoButton:
            self.show_entry(entry)
        else:
            self.open(entry)

    def open(self, entry, target=-1):
        """Open an entry the person picked, and remember the previous one."""
        if entry is self.entry and target == self.target:
            return
        if self.entry:
            self.past.append((self.entry, self.target))
            self.future.clear()
        self.show_entry(entry, target)

    def travel(self, source, other):
        if source:
            if self.entry:
                other.append((self.entry, self.target))
            self.show_entry(*source.pop())

    def follow(self, url):
        kind, _, value = url.toString().partition(":")
        if kind == "api" and self.catalog:
            api, _, name = value.partition(":")
            entry = self.catalog.index.get((api, name)) or self.catalog.resolve(name)
            if entry:
                self.open(entry)
        elif kind == "article":
            at, _, file = value.partition(":")
            entry = next((e for e in self.catalog.entries if e.file == file and e.kind in GROUPS["article"]), None)
            if entry:
                self.open(entry, int(at))
        elif kind == "find":
            self.find(value)
        elif kind == "version":
            self.version.setCurrentText(value)
        elif kind == "group":
            self.group.select(value)
            self.search()
        elif kind == "page":
            self.window_.go(value)

    def find(self, text, version=""):
        """Look something up from another page."""
        self.group.select("all")
        self.query.setText(text)
        if version and version != self.version.currentText():
            self.entry = None
            self.version.setCurrentText(version)
        else:
            self.search()

    def buttons(self):
        self.back.setEnabled(bool(self.past))
        self.forward.setEnabled(bool(self.future))
        api = bool(self.entry and self.entry.api)
        for control, usable in ((self.name, api), (self.brief, bool(self.entry)), (self.official, bool(self.source()))):
            control.setEnabled(usable)
            control.setVisible(usable)

    def source(self):
        url = self.catalog.sources.get(self.entry.file, {}).get("url", "") if self.entry else ""
        return url if url.startswith("https://help.autodesk.com/") else ""

    def open_official(self):
        QDesktopServices.openUrl(QUrl(self.source()))

    def briefing(self):
        e, version = self.entry, self.version.currentText()
        folder = self.root/"versions"/version
        if not e.api:
            return f"请参考 VRED {version} 的官方文章“{e.title}”：\n{shown_path(folder/e.file)}"
        lines = [f"VRED {version} 的接口 {e.name}（{render.kind(e)}）" + ("，已弃用" if e.deprecated else "")]
        for r in e.rows:
            if "(" in r["signature"]:
                lines += [render.spelled(r)]
        lines += [s for s in (e.summary, self.catalog.news(e)) if s]
        at = f"，第 {e.rows[0]['line']} 行" if e.rows else ""
        lines.append(f"文档原文：{shown_path(folder/e.file)}{at}")
        return "\n".join(lines)


class ComparePage(QWidget):
    ORDER = (("removed", "消失"), ("deprecated", "弃用"), ("changed", "变化"), ("added", "新增"))

    def __init__(self, window):
        super().__init__()
        self.window_, self.root = window, window.root
        self.report = self.current = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        split = self.split = Split()
        layout.addWidget(split)
        self.old, self.new = Picker(numerals=True), Picker(numerals=True)
        self.old.setAccessibleName("旧版本")
        self.new.setAccessibleName("新版本")
        self.swap = button("对调", self.exchange, "quiet", "交换两个版本")
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("在差异中筛选")
        self.group = Segments(self.ORDER)
        self.legacy = Check("包括旧版接口（v1）")
        self.legacy.setChecked(True)
        self.results = Results()
        box = QVBoxLayout()
        box.setContentsMargins(20, 0, 16, 0)
        box.setSpacing(9)
        row(box, label("从"), self.old, label("到"), self.new, self.swap, None, spacing=7)
        box.addWidget(self.query)
        box.addWidget(self.group)
        box.addWidget(self.legacy)
        split.side.addLayout(box)
        split.side.addWidget(self.results, 1)
        self.look = button("在文档中查看", self.lookup, "quiet")
        self.files = button("打开完整报告", lambda: self.window_.open(self.report_file()), "quiet", "打开保存在资料库里的 Markdown 报告")
        bar = QHBoxLayout()
        bar.setContentsMargins(20, 10, 20, 8)
        bar.addStretch()
        bar.addWidget(self.look)
        bar.addWidget(self.files)
        split.body.addLayout(bar)
        split.body.addWidget(split.reader, 1)
        self.reader = split.reader
        for picker in (self.old, self.new):
            picker.currentTextChanged.connect(lambda text: self.run())
        self.query.textChanged.connect(lambda text: self.show_rows())
        self.group.changed.connect(lambda key: self.show_rows())
        self.legacy.toggled.connect(lambda on: self.show_rows())
        self.results.chosen.connect(self.show_change)
        self.reader.anchorClicked.connect(lambda url: window.go("library"))

    def refresh(self, names, default):
        before = (self.old.currentText(), self.new.currentText())
        for picker, at in ((self.old, -2), (self.new, -1)):
            chosen = picker.currentText()
            picker.blockSignals(True)
            picker.clear()
            picker.addItems(names[::-1])
            picker.setCurrentText(chosen if chosen in names else names[at] if len(names) > 1 else "")
            picker.blockSignals(False)
        for control in (self.old, self.new, self.swap, self.query, self.group, self.legacy):
            control.setEnabled(len(names) > 1)
        if len(names) < 2:
            self.report = None
            self.message('<p class="name">需要两个版本</p><p>资料库里有两个版本的文档后，就能看出接口有哪些变化。</p><p><a href="page:library">去资料库下载</a></p>')
        elif self.report is None or before != (self.old.currentText(), self.new.currentText()):
            self.report = None
            self.message("")
            if self.isVisible():
                self.run()

    def message(self, html):
        self.results.fill([])
        self.current = None
        self.look.setEnabled(False)
        self.files.setEnabled(False)
        self.reader.show_html(render.styled(html))

    def showEvent(self, event):
        super().showEvent(event)
        if self.report is None:
            QTimer.singleShot(0, self.run)

    def exchange(self):
        old, new = self.old.currentText(), self.new.currentText()
        for picker, text in ((self.old, new), (self.new, old)):
            picker.blockSignals(True)
            picker.setCurrentText(text)
            picker.blockSignals(False)
        self.run()

    def run(self):
        old, new = self.old.currentText(), self.new.currentText()
        if not old or not new or self.report and (self.report["old"], self.report["new"]) == (old, new):
            return
        self.report = None
        if old == new:
            self.message('<p class="name">请选两个不同的版本</p>')
            return
        self.message('<p class="soft">正在对比…</p>')
        self.window_.compare(old, new)

    def receive(self, report, error):
        if error:
            self.message(f'<p class="name">没能完成对比</p><p>{render.escape(error)}</p>')
        elif (report["old"], report["new"]) == (self.old.currentText(), self.new.currentText()):
            self.report = report
            self.files.setEnabled(True)
            self.show_rows()
        else:
            self.run()

    def show_rows(self):
        if not self.report:
            return
        words = self.query.text().casefold().split()
        keep = {key: [e for e in self.report[key] if (self.legacy.isChecked() or e["api"] == "v2")
                      and all(w in e["name"].casefold() for w in words)] for key, _ in self.ORDER}
        for key, text in self.ORDER:
            self.group.buttons[key].setText(f"{text} {len(keep[key]):,}")
        found = sorted(keep[self.group.value], key=lambda e: (e["api"] == "v1", e["name"].casefold()))
        self.results.fill([self.line(e) for e in found])
        if found:
            self.results.move(0)
        else:
            self.current = None
            self.look.setEnabled(False)
            self.reader.show_html(render.styled('<p class="soft">这一类没有差异。</p>' if not words else '<p class="soft">没有符合筛选的差异。</p>'))

    def line(self, e):
        owner, _, name = e["name"].rpartition(".")
        kind = render.KINDS.get((e["after"] or e["before"])[0]["kind"], "")
        return name, owner or ("新版接口" if e["api"] == "v2" else "旧版接口"), ("v1 " if e["api"] == "v1" else "") + kind, "", e

    def show_change(self, entry):
        self.current = entry
        self.look.setEnabled(True)
        self.reader.show_html(render.change_page(self.report, self.group.value, entry))

    def redraw(self):
        if self.report and self.current:
            self.show_change(self.current)
        elif self.report:
            self.show_rows()
        else:
            self.window_.refresh_page(self)

    def lookup(self):
        version = self.report["new"] if self.current["after"] else self.report["old"]
        self.window_.go("search")
        self.window_.search.find(self.current["name"], version)

    def report_file(self):
        return self.root/"changes"/f"{self.report['old']}_to_{self.report['new']}.md"


class LibraryPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_, self.root = window, window.root
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        left = QVBoxLayout()
        left.setContentsMargins(32, 26, 32, 20)
        left.setSpacing(12)
        outer.addLayout(left, 5)
        self.official = []
        self.ask = button("查询官方版本", lambda: window.start("official"), "action", "到 Autodesk 官网查看现在能下载哪些版本")
        row(left, label("从 Autodesk 官网下载", "heading"), None, self.ask).setContentsMargins(0, 0, 8, 0)
        self.hint = label("", wrap=True)
        left.addWidget(self.hint)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        lists = QVBoxLayout(holder)
        lists.setContentsMargins(0, 0, 8, 0)
        lists.setSpacing(12)
        area.setWidget(holder)
        left.addWidget(area, 1)
        self.offers = QVBoxLayout()
        self.offers.setSpacing(4)
        lists.addLayout(self.offers)
        self.downloads = {}
        self.local = sys.platform == "win32"
        if self.local:
            self.install = Picker()
            self.install.setMinimumWidth(170)
            self.install.currentIndexChanged.connect(self.install_changed)
            self.extract = button("提取", lambda: window.start("local", self.install.currentData()))
            self.extract.setToolTip("提取安装包里的文档、类型文件和插件示例。安装目录中的自定义插件也会进入本地离线包。")
            self.browse = button("选择目录…", self.select_install, "quiet")
            lists.addSpacing(8)
            lists.addWidget(label("或从这台电脑安装的 VRED 提取", "heading"))
            row(lists, self.install, self.extract, self.browse, None)
            self.scan_installs()
        lists.addSpacing(8)
        lists.addWidget(label("已有的版本", "heading"))
        self.empty = label("还没有。下载大约需要两三分钟，期间可以继续使用其他功能。", wrap=True)
        lists.addWidget(self.empty)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        lists.addLayout(self.rows, 1)
        self.latest = Check("默认版本总是跟随最新")
        self.latest.setToolTip("默认版本会写进资料库的 INDEX.md，AI 会优先按它写代码")
        self.latest.clicked.connect(self.follow_latest)
        self.pack = button("重新打包", lambda: window.start("pack"), "quiet", "重新生成目录和离线包 VRED-API-Mac.zip")
        row(left, self.latest, None, self.pack)
        paper = QWidget()
        paper.setObjectName("paper")
        paper.setAttribute(Qt.WA_StyledBackground)
        paper.setMinimumWidth(380)
        outer.addWidget(rule(vertical=True))
        outer.addWidget(paper, 4)
        right = QVBoxLayout(paper)
        right.setContentsMargins(32, 26, 32, 20)
        right.setSpacing(12)
        right.addWidget(label("让 AI 按这份文档写代码", "heading"))
        right.addWidget(label("把下面这段话放进脚本项目的 CLAUDE.md 或 AGENTS.md。AI 写代码前会先查这里的文档，不靠记忆猜接口。", wrap=True))
        self.used = Picker()
        self.used.currentTextChanged.connect(self.show_instructions)
        row(right, label("项目使用"), self.used, None)
        self.snippet = label("", "snippet", wrap=True)
        self.snippet.setTextInteractionFlags(Qt.TextSelectableByMouse)
        right.addWidget(self.snippet)
        self.take = button("复制这段话", lambda: copy(self.take, instructions(self.root, self.used.currentText())), "action")
        row(right, self.take, None)
        right.addWidget(label("不用把文档复制到项目里。文档版权归 Autodesk，请不要上传到公开仓库。", wrap=True))
        right.addStretch()

    def show_official(self, found):
        self.official = found
        self.show_offers(versions(self.root))

    def show_offers(self, names):
        """List what Autodesk offers, next to what is already here."""
        clear(self.offers)
        self.downloads = {}
        self.ask.setText("重新查询" if self.official else "查询官方版本")
        self.ask.setObjectName("" if self.official else "action")
        self.ask.style().unpolish(self.ask)
        self.ask.style().polish(self.ask)
        self.hint.setText("官网每个年度只保留最新的一份，旧的小版本会被覆盖，不能单独下载。" if self.official
                          else "先查询官网现在有哪些版本，再选择下载。无需安装 VRED，也不用登录。")
        for offer in self.official:
            local = [ID.fullmatch(n)[1] for n in names if n.split(".")[0].split("-")[0] == offer["year"]]
            here = offer["release"] in local
            # The text is the same, but this release of the app reads more interfaces from it.
            better = here and all(manager.outdated(self.root/"versions"/n) for n in names if ID.fullmatch(n)[1] == offer["release"])
            get = button("更新索引" if better else "检查内容变化" if here else "更新" if local else "下载",
                         lambda year=offer["year"]: self.window_.start("download", year), "quiet" if here and not better else "action",
                         "重新整理同一份官网文档，补上以前查不到的接口" if better else
                         "官网有时会改正文档而不改版本号。有变化才会保存新的一份，旧的保留" if here else "")
            self.downloads[offer["year"]] = get
            date = f"官网更新于 {offer['updated']}" if offer["updated"] else ""
            covers = f"包含 {'、'.join(offer['releases'])} 的全部更新" if len(offer["releases"]) > 1 else ""
            if here:  # One line is enough, so that the versions on this computer stay in view.
                state, more = "，".join(filter(None, ("已下载，索引可以更完整" if better else "已下载", date))), ""
            else:
                state = f"你有 {local[-1]}，可以更新" if local else "还没有下载"
                more = "，".join(filter(None, (date, covers)))
            holder = QWidget()
            box = QVBoxLayout(holder)
            box.setContentsMargins(0, 4, 0, 4)
            box.setSpacing(1)
            row(box, label("VRED " + offer["release"], "offer"), label(state), None, get, spacing=12)
            holder.setToolTip(covers)
            if more:
                box.addWidget(label(more, wrap=True))
            self.offers.addWidget(holder)

    def refresh(self, names, default):
        follow = manager.config(self.root).get("target_version", "latest") == "latest"
        clear(self.rows)
        self.defaults = {}
        for name in reversed(names):
            self.rows.addWidget(self.version_row(name, name == default))
        self.rows.addStretch()
        self.empty.setVisible(not names)
        self.latest.setChecked(follow)
        chosen = self.used.currentText()
        self.used.blockSignals(True)
        self.used.clear()
        self.used.addItems(names[::-1])
        self.used.setCurrentText(chosen if chosen in names else default)
        self.used.blockSignals(False)
        for control in (self.latest, self.pack, self.used, self.take):
            control.setEnabled(bool(names))
        self.show_instructions(self.used.currentText())
        self.show_offers(names)

    def version_row(self, name, default):
        meta = json.loads((self.root/"versions"/name/"inventory.json").read_text("utf8"))
        widget = QWidget()
        box = QVBoxLayout(widget)
        box.setContentsMargins(0, 0, 0, 12)
        box.setSpacing(3)
        box.addWidget(rule())
        box.addSpacing(8)
        choose = button("设为默认", lambda: self.window_.start("default", name), "quiet")
        choose.setVisible(not default)
        self.defaults[name] = choose
        tag = label("默认", "tag")
        tag.setVisible(default)
        row(box, label(name, "numeral"), tag, None, choose,
            button("打开文件夹", lambda: self.window_.open(self.root/"versions"/name), "quiet"))
        source = "官网文档" if meta.get("source_type") == "autodesk_help" else "本机提取"
        box.addWidget(label(f"{source}，{meta['docs']:,} 页，{meta['directives']:,} 条接口，{meta['example_blocks']:,} 段示例"))
        return widget

    def follow_latest(self):
        names = versions(self.root)
        self.window_.start("default", "latest" if self.latest.isChecked() else names[-1])

    def show_instructions(self, version):
        self.snippet.setText(instructions(self.root, version) if version else "下载文档后，这里会给出可以直接复制的内容。")

    def install_changed(self):
        path = self.install.currentData()
        self.install.setToolTip(str(path) if path else "选择包含 doc/_sources 的 VRED 安装目录")
        self.extract.setEnabled(bool(path))

    def scan_installs(self):
        self.install.clear()
        for release, source in installations(manager.config(self.root).get("install_paths", [])):
            self.install.addItem("VRED "+release, str(source.resolve()))
        if not self.install.count():
            self.install.addItem("未找到本机安装")
        self.install_changed()

    def install_index(self, source):
        return next((i for i in range(self.install.count()) if self.install.itemData(i) and Path(self.install.itemData(i)) == source), -1)

    def select_install(self):
        path = QFileDialog.getExistingDirectory(self, "选择 VRED 安装目录")
        if not path:
            return
        source = Path(path).resolve()
        try:
            release = manager.inspect(source)["release"]
            if int(release.split(".")[0]) < 2026 or not (source/"doc/_sources").is_dir():
                raise ValueError("请选择带有 doc/_sources 文档的 VRED 2026 或更高版本安装目录。")
            if self.install_index(source) < 0:
                cfg = manager.config(self.root)
                paths = cfg.setdefault("install_paths", [])
                if str(source) not in paths:
                    paths.append(str(source))
                    write_atomic(self.root/"config.json", json.dumps(cfg, ensure_ascii=False, indent=2)+"\n")
                self.scan_installs()
            self.install.setCurrentIndex(self.install_index(source))
        except (OSError, ValueError) as exc:
            self.window_.say(str(exc), bad=True)


class SettingsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        outer = QHBoxLayout(self)
        outer.setContentsMargins(32, 26, 32, 20)
        body = QWidget()
        body.setMaximumWidth(660)
        outer.addWidget(body, 1)
        outer.addStretch()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label("软件更新", "heading"))
        self.check = button("检查更新", lambda: window.run_update("check"))
        self.upgrade = button("升级并重启", lambda: window.run_update("install"), "action")
        self.upgrade.hide()
        row(layout, label(updater.VERSION, "numeral"), None, self.upgrade, self.check)
        self.message = label("升级会保留资料库和设置。", wrap=True)
        layout.addWidget(self.message)
        self.auto = Check("自动检查更新，每天一次")
        self.auto.setChecked(window.settings.value("automatic", True, type=bool))
        self.auto.toggled.connect(lambda value: window.settings.setValue("automatic", value))
        row(layout, self.auto, None,
            button("查看发布页", lambda: QDesktopServices.openUrl(QUrl(updater.RELEASES)), "quiet"))
        layout.addSpacing(8)
        layout.addWidget(rule())
        layout.addSpacing(8)
        layout.addWidget(label("资料库位置", "heading"))
        place = label(str(window.root), wrap=True)
        place.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(place)
        row(layout, button("打开资料库", lambda: window.open(window.root)),
            button("查看日志", lambda: window.open(window.root/"update.log"), "quiet", "下载或提取失败时，原因记录在这里"), None)
        layout.addSpacing(8)
        layout.addWidget(rule())
        layout.addSpacing(8)
        layout.addWidget(label("快捷键", "heading"))
        for keys, text in window.KEYS:
            key = label(QKeySequence(keys).toString(QKeySequence.NativeText), "tag")
            key.setMinimumWidth(52)
            key.setAlignment(Qt.AlignCenter)
            row(layout, key, label(text), None, spacing=12)
        layout.addStretch()
