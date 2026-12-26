"""Standalone VRED API Manager for macOS and Windows."""
import contextlib
import json
import os
import re
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLockFile, QPointF, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
from compare import compare, versions, write_atomic
from tools import lookup
from tools.online import validate_year

import updater
from updater import VERSION
STYLE = """
QWidget {color:#1b2d43; font-size:14px; background:transparent}
QMainWindow, #main {background:#f5f7fb}
#side {background:#14253e}
#brand {color:white; font-size:17px; font-weight:700}
#small {color:#a7b9d2; font-size:12px}
#title {font-size:26px; font-weight:700; color:#11243c}
#sub {color:#596f87; font-size:13px}
#section {font-size:16px; font-weight:600}
#card, QTableWidget, QPlainTextEdit {background:white; border:1px solid #dfe6ef; border-radius:10px}
QLineEdit, QComboBox {background:white; border:1px solid #cbd6e4; padding:6px 10px; border-radius:6px; min-height:20px}
QComboBox QLineEdit {border:0; padding:0}
QLineEdit:focus, QComboBox:focus {border:1px solid #1673e6}
QComboBox QAbstractItemView {background:white; selection-background-color:#e2efff; selection-color:#14253e}
QPushButton {background:white; border:1px solid #d2dce9; border-radius:7px; padding:8px 14px; font-weight:500}
QPushButton:hover {background:#edf4fe}
QPushButton:pressed {background:#dbe8f9}
QPushButton#action {background:#1068dd; border:1px solid #1068dd; color:white; font-weight:600}
QPushButton#action:hover {background:#075ac7}
QPushButton:disabled, QPushButton#action:disabled {background:#e6ebf2; color:#8293a9; border-color:#e6ebf2}
QPushButton#nav {background:transparent; color:#c0cee1; text-align:left; border:none; padding:12px 16px}
QPushButton#nav:hover {background:#203856; color:white}
QPushButton#nav:checked {background:#245285; color:white; font-weight:600}
QHeaderView::section {background:#eff3f9; padding:9px 5px; border:none; color:#50657f; font-size:13px}
QTableWidget {selection-color:#145dbf; selection-background-color:#e3f0ff; alternate-background-color:#f8fafc}
QTableWidget::item {padding:5px; border:0}
QPlainTextEdit {padding:12px; font-family:Menlo,Consolas,monospace; font-size:13px}
QProgressBar {background:#dfe7f1; border:0; border-radius:3px; max-height:6px}
QProgressBar::chunk {background:#1682e8; border-radius:3px}
"""


def logo(size):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 100, size / 100)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1068dd"))
    p.drawRoundedRect(5,5,90,90,21,21)
    for y, color in [(62,"#83caff"),(49,"#b7eaff"),(36,"#ffffff")]:
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(18,y),QPointF(50,y-16),QPointF(82,y),
                                 QPointF(50,y+16)]))
        if y != 36:
            p.setBrush(QColor("#1068dd"))
            p.drawPolygon(QPolygonF([QPointF(18,y-6),QPointF(50,y-23),QPointF(82,y-6),
                                     QPointF(50,y+10)]))
    p.end()
    return pix


def label(text, name="sub"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    return widget


def button(text, callback, name=""):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.clicked.connect(lambda: callback())
    widget.setCursor(Qt.PointingHandCursor)
    return widget


def line(layout, *widgets):
    row = QHBoxLayout()
    row.setSpacing(10)
    for w in widgets:
        if w is None:
            row.addStretch()
        else:
            row.addWidget(w)
    layout.addLayout(row)
    return row


def search(root, version, query):
    if version not in versions(root) or not query.strip():
        raise ValueError("请选择版本并输入 API 名称。")
    lookup.ROOT = root / "versions" / version
    found = lookup.search(query, "all", False)
    lines = [f"VRED {version}   ·   {len(found)} 项匹配" + ("，显示前 30 项" if len(found)>30 else "")]
    for row in found[:30]:
        path = (lookup.ROOT / row["file"]).resolve()
        if not path.is_relative_to(lookup.ROOT.resolve()):
            raise ValueError("索引指向资料库之外。")
        excerpt = path.read_text("utf8").splitlines()[row["line"]-1:row["end"]]
        lines.extend(["", f'{row["api"]}  {row["name"]}    {row["file"]}:{row["line"]}', *excerpt, ""])
    return "\n".join(lines)


def installations(paths):
    result = []
    for source in manager.discover(paths):
        try:
            release = manager.inspect(source)["release"]
            if int(release.split(".")[0]) >= 2026 and (source/"doc/_sources").is_dir():
                result.append((release,source))
        except (OSError, ValueError):
            continue
    return sorted(result,key=lambda entry:tuple(map(int,entry[0].split("."))),reverse=True)


def perform(root, kind, args):
    cfg = manager.config(root)
    target = cfg.get("target_version","latest")
    if kind == "download":
        name = manager.online_update(root, validate_year(args[0]), target)
        return f"VRED {name} 已入库，文档与离线包已更新。"
    if kind == "local":
        name = manager.snapshot(root,Path(args[0]))
        if not name:
            raise ValueError("请选择 VRED 2026 或更高版本。")
        manager.publish(root,target)
        return f"已核对本机 VRED {name}，资料库和离线包已更新。"
    if kind == "default":
        manager.publish(root,args[0])
        cfg["target_version"] = args[0]
        write_atomic(root/"config.json",json.dumps(cfg,ensure_ascii=False,indent=2)+"\n")
        return "默认开发版本已更新。"
    if kind == "pack":
        manager.publish(root,target)
        return "目录与离线包已重建。"
    if kind == "search":
        return search(root,*args)
    if kind == "compare":
        old,new = args
        compare(root,old,new)
        return (root/"changes"/f"{old}_to_{new}.md").read_text("utf8")
    raise ValueError("未知操作。")


class Job(QThread):
    progress = Signal(str)

    def __init__(self, root, kind, args):
        super().__init__()
        self.root, self.kind, self.args = root, kind, args
        self.error = self.result = ""

    def write(self, text):
        self.log.write(text)
        if text.strip():
            self.progress.emit(text.strip().splitlines()[-1])
        return len(text)

    def flush(self):
        self.log.flush()

    def run(self):
        try:
            with (self.root/"update.log").open("a",encoding="utf8") as self.log:
                self.log.write(f"\n{datetime.now().isoformat(timespec='seconds')}  {self.kind}\n")
                with contextlib.redirect_stdout(self):
                    try:
                        self.result = perform(self.root,self.kind,self.args)
                    except Exception:
                        traceback.print_exc(file=self.log)
                        raise
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class UpdateJob(QThread):
    progress = Signal(str)

    def __init__(self, action, candidate=None, secret=""):
        super().__init__()
        self.action, self.candidate, self.secret = action, candidate, secret
        self.error, self.handoff = "",None

    def run(self):
        try:
            if self.action=="remove":
                updater.credential("remove")
                self.candidate = None
                return
            token = self.secret or updater.credential()
            if not token:
                raise updater.UpdateError("请先连接 GitHub。只需为此私有仓库提供只读令牌。")
            if self.action=="install":
                fresh = updater.check(token)
                if fresh!=self.candidate:
                    raise updater.UpdateError("发布内容已变化，请重新检查更新。")
                self.handoff = updater.prepare(token,fresh,self.progress.emit)
            else:
                self.candidate = updater.check(token)
                if self.secret:
                    updater.credential("save",token)
        except updater.UpdateError as exc:
            self.error = str(exc)
        except Exception:
            self.error = "更新未完成，请检查网络和应用目录的写入权限。当前程序与资料库保持不变。"
        finally:
            self.secret = ""


class Window(QMainWindow):
    def __init__(self, root):
        super().__init__()
        self.root, self.job = root, None
        self.update_job = self.candidate = self.handoff = None
        self.settings = QSettings("RollingL","VRED API Manager")
        self.setWindowTitle("VRED API Manager")
        self.setWindowIcon(QIcon(logo(128)))
        self.setMinimumSize(940,620)
        self.resize(1040,690)
        body = QWidget()
        self.setCentralWidget(body)
        layout = QHBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("side")
        sidebar.setFixedWidth(204)
        layout.addWidget(sidebar)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(15,28,15,19)
        side.setSpacing(7)
        icon = QLabel()
        icon.setPixmap(logo(40))
        line(side,icon,label("VRED API\nManager","brand"),None)
        side.addSpacing(30)
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        for i,title in enumerate(("文档资料库","查询 API","版本对比","软件更新")):
            nav = button(title, lambda index=i: self.stack.setCurrentIndex(index),"nav")
            nav.setCheckable(True)
            self.group.addButton(nav,i)
            side.addWidget(nav)
        self.group.button(0).setChecked(True)
        side.addStretch()
        open_library = button("打开资料库",lambda:self.open(root),"nav")
        open_library.setToolTip(str(root))
        side.addWidget(open_library)
        side.addWidget(button("查看日志",lambda:self.open(root/"update.log"),"nav"))
        side.addWidget(label("    v"+VERSION,"small"))
        main = QVBoxLayout()
        main.setContentsMargins(30,26,30,20)
        main.setSpacing(14)
        layout.addLayout(main,1)
        main.addWidget(self.stack,1)
        self.library_page()
        self.search_page()
        self.diff_page()
        self.update_page()
        self.status = label("准备就绪")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0,100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(6)
        main.addWidget(self.status)
        main.addWidget(self.progress)
        self.refresh()

    def page(self,title,description):
        page = QWidget()
        self.stack.addWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(15)
        layout.addWidget(label(title,"title"))
        layout.addWidget(label(description))
        return layout

    def library_page(self):
        layout = self.page("文档资料库","从 Autodesk 下载年度英文帮助，保留每次有变化的版本。")
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(18,16,18,16)
        self.year = QComboBox()
        self.year.setEditable(True)
        self.year.addItems([str(y) for y in range(max(2027,datetime.now().year),2025,-1)])
        self.year.setCurrentText("2027")
        self.year.setFixedWidth(118)
        self.year.lineEdit().setMaxLength(4)
        self.year.setInsertPolicy(QComboBox.NoInsert)
        self.year.setToolTip("可直接输入 2026 起的年份，需官网已发布。")
        self.download = button("下载或更新",lambda:self.start("download",self.year.currentText().strip()),"action")
        line(box,label("VRED 年份","section"),self.year,label("也可输入后续年份"),None,self.download)
        if sys.platform == "win32":
            self.install = QComboBox()
            self.install.setMinimumWidth(167)
            self.install.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.install.currentIndexChanged.connect(self.install_changed)
            self.extract = button("提取本机 API",lambda:self.start("local",self.install.currentData()))
            self.extract.setToolTip("提取安装包中的文档、类型文件和插件示例。安装目录中的自定义插件也会进入本地离线包。")
            self.browse = button("选择目录…",self.select_install)
            line(box,label("本机安装","section"),self.install,None,self.browse,self.extract)
            self.scan_installs()
        layout.addWidget(card)
        self.count = label("本地版本","section")
        self.target = QComboBox()
        self.target.setMinimumWidth(145)
        self.save = button("应用",lambda:self.start("default",self.target.currentData()))
        line(layout,self.count,None,label("默认开发版本"),self.target,self.save)
        self.table = QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(["VRED 版本","来源","文档页数","API 声明","示例代码段"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(43)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.cellDoubleClicked.connect(lambda r,c:self.show_version())
        layout.addWidget(self.table,1)
        self.empty = label("还没有本地文档。选择上方年份，点击「下载或更新」即可开始。")
        self.empty.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty,1)
        self.folder = button("打开所选版本",self.show_version)
        self.pack = button("重建离线包",lambda:self.start("pack"))
        self.active = label("")
        line(layout,self.active,None,self.folder,self.pack)

    def install_changed(self):
        path = self.install.currentData()
        self.install.setToolTip(str(path) if path else "选择包含 doc/_sources 的 VRED 安装目录")
        self.extract.setEnabled(bool(path))

    def scan_installs(self):
        self.install.clear()
        for release,source in installations(manager.config(self.root).get("install_paths",[])):
            self.install.addItem("VRED "+release,str(source.resolve()))
            self.install.setItemData(self.install.count()-1,str(source),Qt.ToolTipRole)
        if not self.install.count():
            self.install.addItem("未找到本机安装")
        self.install_changed()

    def install_index(self,source):
        for i in range(self.install.count()):
            path = self.install.itemData(i)
            if path and Path(path) == source:
                return i
        return -1

    def select_install(self):
        path = QFileDialog.getExistingDirectory(self,"选择 VRED 安装目录")
        if not path:
            return
        source = Path(path).resolve()
        try:
            release = manager.inspect(source)["release"]
            if int(release.split(".")[0]) < 2026 or not (source/"doc/_sources").is_dir():
                raise ValueError("请选择带有 doc/_sources 文档的 VRED 2026 或更高版本安装目录。")
            if self.install_index(source) < 0:
                cfg = manager.config(self.root)
                paths = cfg.setdefault("install_paths",[])
                if str(source) not in paths:
                    paths.append(str(source))
                    write_atomic(self.root/"config.json",json.dumps(cfg,ensure_ascii=False,indent=2)+"\n")
                self.scan_installs()
            self.install.setCurrentIndex(self.install_index(source))
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"无法使用此目录",str(exc))

    def search_page(self):
        layout = self.page("查询 API","输入方法或类名，查看本地文档中的参数、返回值与原文位置。")
        self.version = QComboBox()
        self.query = QLineEdit()
        self.query.setPlaceholderText("例如 vrNodeService.findNode")
        self.find = button("查询",lambda:self.start("search",self.version.currentText(),self.query.text().strip()),"action")
        self.query.returnPressed.connect(self.find.click)
        line(layout,self.version,self.query,self.find).setStretch(1,1)
        self.matches = QPlainTextEdit()
        self.matches.setReadOnly(True)
        layout.addWidget(self.matches,1)

    def diff_page(self):
        layout = self.page("版本对比","比较声明、重载和弃用标记。文档缺项仍需在目标版本中核实。")
        self.old, self.new = QComboBox(),QComboBox()
        self.diff = button("生成对比",lambda:self.start("compare",self.old.currentText(),self.new.currentText()),"action")
        line(layout,label("起始版本"),self.old,label("目标版本"),self.new,None,self.diff)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setPlaceholderText("收录两个版本后，可在此查看差异。完整报告保存在 changes 文件夹。")
        layout.addWidget(self.report,1)
        self.changes = button("打开报告文件夹",lambda:self.open(self.root/"changes"))
        line(layout,None,self.changes)

    def refresh(self):
        names = versions(self.root)
        cfg = manager.config(self.root).get("target_version","latest")
        default = names[-1] if names and cfg=="latest" else cfg
        self.table.setRowCount(len(names))
        self.table.setVisible(bool(names))
        self.empty.setVisible(not names)
        for r,name in enumerate(reversed(names)):
            meta = json.loads((self.root/"versions"/name/"inventory.json").read_text("utf8"))
            cells = [name,"官网" if meta.get("source_type")=="autodesk_help" else "安装包",
                     *[format(meta[k],",") for k in ("docs","directives","example_blocks")]]
            for c,value in enumerate(cells):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r,c,item)
        if names:
            self.table.selectRow(0)
        self.count.setText(f"本地版本  ·  {len(names)}")
        self.active.setText(f"当前默认   {default}" if names else "尚未设置默认版本")
        self.target.clear()
        self.target.addItem("跟随最新版本","latest")
        for name in reversed(names):
            self.target.addItem(name,name)
        self.target.setCurrentIndex(max(0,self.target.findData(cfg)))
        for combo in (self.version,self.old,self.new):
            combo.clear()
            combo.addItems(names[::-1])
            combo.setMinimumWidth(130)
        if names:
            self.version.setCurrentText(default)
        if len(names)>1:
            self.old.setCurrentIndex(1)
        for control in (self.save,self.target,self.pack,self.find,self.folder):
            control.setEnabled(bool(names))
        self.matches.setPlaceholderText("输入关键词开始查询。" if names else "请先在文档资料库下载一个版本。")
        self.diff.setEnabled(len(names)>1)
        self.changes.setEnabled((self.root/"changes").is_dir())
        self.matches.clear()
        self.report.clear()

    def update_page(self):
        layout = self.page("软件更新","从 GitHub 私有仓库检查正式版。升级只替换应用，资料库和设置保留在原处。")
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(18,17,18,17)
        box.setSpacing(12)
        self.check = button("检查更新",lambda:self.run_update("check"))
        self.upgrade = button("升级并重启",lambda:self.run_update("install"),"action")
        self.upgrade.setEnabled(False)
        line(box,label("VRED API Manager   v"+VERSION,"section"),None,self.check,self.upgrade)
        self.auto = QCheckBox("启动时自动检查，使用期间每 24 小时检查一次")
        self.auto.setChecked(self.settings.value("automatic",True,type=bool))
        self.auto.toggled.connect(lambda value:self.settings.setValue("automatic",value))
        box.addWidget(self.auto)
        self.message = label("已连接 GitHub，可检查更新。" if self.authorized() else "首次使用请在下方连接 GitHub。")
        self.message.setWordWrap(True)
        box.addWidget(self.message)
        layout.addWidget(card)
        layout.addWidget(label("GitHub 授权","section"))
        guide = label("创建细粒度令牌，选择 Only select repositories，仅勾选 RollingL/vred-api-manager，授予 Contents 只读权限。令牌保存在系统凭据库，过期后请重新连接。")
        guide.setWordWrap(True)
        layout.addWidget(guide)
        self.secret = QLineEdit()
        self.secret.setEchoMode(QLineEdit.Password)
        self.secret.setPlaceholderText("在此粘贴 GitHub 只读令牌")
        self.connect_token = button("验证并保存",lambda:self.run_update("save"))
        self.secret.returnPressed.connect(self.connect_token.click)
        self.disconnect_token = button("断开连接",lambda:self.run_update("remove"))
        self.disconnect_token.setEnabled(self.authorized())
        line(layout,self.secret,self.connect_token,self.disconnect_token).setStretch(0,1)
        line(layout,button("创建只读令牌",lambda:QDesktopServices.openUrl(QUrl(updater.TOKEN_PAGE))),
             button("查看发布页",lambda:QDesktopServices.openUrl(QUrl(updater.RELEASES))),None)
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.setInterval(24*60*60*1000)
        self.timer.timeout.connect(self.auto_check)

    def authorized(self):
        return self.settings.value("connected",False,type=bool)

    def auto_check(self):
        if self.auto.isChecked() and self.authorized() and not self.job and not self.update_job:
            self.run_update("auto")

    def run_update(self,action):
        if self.job or self.update_job:
            return
        secret = self.secret.text().strip() if action=="save" else ""
        if action=="save" and not secret:
            self.message.setText("请先粘贴有效的只读令牌。")
            return
        if action=="install" and self.candidate is None:
            return
        self.secret.clear()
        self.message.setText("正在检查 GitHub…" if action!="install" else "正在确认发布信息…")
        self.stack.widget(3).setEnabled(False)
        if action=="install":
            self.stack.setEnabled(False)
            self.group.button(3).click()
            self.progress.setRange(0,0)
            self.status.setText("正在准备升级…")
        self.update_job = UpdateJob(action,self.candidate,secret)
        self.update_job.progress.connect(self.update_progress)
        self.update_job.finished.connect(self.update_finished)
        self.update_job.start()

    def update_finished(self):
        worker,self.update_job = self.update_job,None
        worker.deleteLater()
        if worker.handoff:
            self.handoff = worker.handoff
            QApplication.instance().quit()
            return
        if worker.action=="install":
            self.stack.setEnabled(True)
            self.progress.setRange(0,100)
            self.progress.setValue(0)
            self.status.setText("已取消升级，当前版本可继续使用。")
        self.stack.widget(3).setEnabled(True)
        if worker.error:
            self.message.setText(worker.error)
            self.group.button(3).setText("软件更新   !")
            return
        if worker.action in ("save","remove"):
            self.settings.setValue("connected",worker.action=="save")
            self.settings.sync()
        self.disconnect_token.setEnabled(self.authorized())
        self.candidate = worker.candidate
        self.upgrade.setEnabled(bool(self.candidate))
        self.group.button(3).setText("软件更新")
        if worker.action=="remove":
            self.message.setText("已删除本机保存的授权，自动检查已暂停。")
        elif self.candidate:
            self.message.setText(f"有新版本 v{self.candidate.version}，约 {self.candidate.size/1024**2:.1f} MB。点击升级后会自动重启。")
            self.group.button(3).setText("软件更新   ●")
        else:
            self.message.setText("已是最新正式版。上次检查  "+datetime.now().strftime("%Y-%m-%d %H:%M"))

    def show_version(self):
        r = self.table.currentRow()
        if r >= 0:
            self.open(self.root/"versions"/self.table.item(r,0).text())

    def open(self,path):
        if not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.information(self,"打开文件",f"暂时无法打开 {path}")

    def start(self,kind,*args):
        if self.job:
            return
        self.stack.setEnabled(False)
        self.progress.setRange(0,0)
        self.status.setText("处理中，请稍候…")
        self.job = Job(self.root,kind,args)
        self.job.progress.connect(self.update_progress)
        self.job.finished.connect(self.finished)
        self.job.start()

    def update_progress(self,text):
        self.status.setText(text[:64])
        match = re.search(r"(\d+)/(\d+)$",text)
        if match:
            self.progress.setRange(0,int(match[2]))
            self.progress.setValue(int(match[1]))
        else:
            self.progress.setRange(0,0)

    def finished(self):
        job,self.job = self.job,None
        self.stack.setEnabled(True)
        self.progress.setRange(0,100)
        self.progress.setValue(0 if job.error else 100)
        job.deleteLater()
        if job.error:
            self.status.setText("操作失败，可查看日志。下载中断后请重新选择同一年份。")
            QMessageBox.warning(self,"操作失败",job.error[:600])
        elif job.kind=="search":
            self.matches.setPlainText(job.result)
            self.status.setText("查询完成")
        elif job.kind=="compare":
            self.report.setPlainText(job.result[:60000])
            self.status.setText("已生成 Markdown 和 JSON 报告。" + ("这里只预览前 60,000 个字符。" if len(job.result)>60000 else ""))
        else:
            self.refresh()
            self.status.setText(job.result)

    def closeEvent(self,event):
        if self.job or self.update_job:
            self.status.setText("操作尚未结束，请稍后关闭窗口。")
            event.ignore()
        else:
            event.accept()


def main():
    if sys.platform=="win32":
        # A GUI launched by another process may inherit an ANSI pipe.
        for stream in (sys.stdout,sys.stderr):
            if hasattr(stream,"reconfigure"):
                stream.reconfigure(encoding="utf-8",errors="backslashreplace")
    app = QApplication(sys.argv)
    app.setApplicationName("VRED API Manager")
    app.setApplicationVersion(VERSION)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    if "--icon" in sys.argv:
        return 0 if logo(1024).save(sys.argv[-1]) else 1
    if getattr(sys,"frozen",False):
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    if "--smoke-test" in sys.argv:
        for argument in sys.argv:
            if argument.startswith("--expect-version=") and argument.split("=",1)[1]!=VERSION:
                return 2
        if getattr(sys,"frozen",False):
            assert updater.keychain().priority>0
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            window = Window(root)
            window.show()
            app.processEvents()
            assert not window.grab().isNull()
            assert all((manager.APP/"tools"/f).is_file() for f in ("lookup.py","GUIDE.md","MAC.md"))
            assert (manager.APP/"compare.py").is_file()
            assert manager.Book(root,"2026").context.get_ca_certs()
            src = root/"VREDTest"
            docs = src/"doc/_sources"
            docs.mkdir(parents=True)
            (src/"autodesk_VRED.swidtag").write_text(
                '<SoftwareIdentity version="1"><Meta colloquialVersion="2026.2"/></SoftwareIdentity>',
                encoding="utf8")
            (docs/"class_Test.rst.txt").write_text(
                ".. py:class:: Test\n\n.. py:method:: Test.lookup(a)\n", encoding="utf8")
            perform(root,"local",(src,))
            window.refresh()
            assert "Test.lookup(a)" in search(root,"2026.2","Test.lookup")
            assert (root/"VRED-API-Mac.zip").is_file()
            if "--check-local" in sys.argv:
                source = Path(sys.argv[sys.argv.index("--check-local")+1]).resolve()
                assert window.install_index(source) >= 0
                perform(root,"local",(source,))
                window.refresh()
                name = versions(root)[-1]
                assert "vrNodeService.findNode(" in search(root,name,"vrNodeService.findNode")
                assert perform(root,"compare",("2026.2",name))
            window.close()
        return 0
    try:
        manager.ROOT.mkdir(parents=True,exist_ok=True)
        lock = QLockFile(str(manager.ROOT/".desktop.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise RuntimeError("请检查资料库是否可写，或切换到已打开的管理器窗口。")
        window = Window(manager.ROOT)
        window.show()
        if os.environ.pop("VRED_UPDATE_FAILED","")=="1":
            window.status.setText("升级未完成，已恢复原版本。请检查应用目录权限。")
        window.timer.start()
        QTimer.singleShot(1800,window.auto_check)
        result = app.exec()
        lock.unlock()
        if window.handoff:
            work,helper = window.handoff
            if helper.poll() is not None:
                raise RuntimeError("升级助手已退出，当前版本仍可使用。")
            (work/"go").touch()
        return result
    except Exception as exc:
        QMessageBox.critical(None,"VRED API Manager",str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
