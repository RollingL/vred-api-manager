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

from PySide6.QtCore import QLockFile, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QMessageBox, QProgressBar,
    QStackedWidget, QVBoxLayout, QWidget,
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
from compare import compare, versions, write_atomic
from tools import online
from tools.online import validate_year

import updater
from updater import VERSION
from gui import theme
from gui.pages import ComparePage, LibraryPage, SearchPage, SettingsPage
from gui.theme import button, label, logo


def perform(root, kind, args):
    cfg = manager.config(root)
    target = cfg.get("target_version","latest")
    if kind == "official":
        print("正在查询 Autodesk 官网…")
        return online.official()
    if kind == "download":
        name = manager.online_update(root, validate_year(args[0]), target)
        return f"VRED {name} 已是最新，可以查询了。"
    if kind == "local":
        name = manager.snapshot(root,Path(args[0]))
        if not name:
            raise ValueError("请选择 VRED 2026 或更高版本。")
        manager.publish(root,target)
        return f"已提取本机 VRED {name}，可以查询了。"
    if kind == "default":
        manager.publish(root,args[0])
        cfg["target_version"] = args[0]
        write_atomic(root/"config.json",json.dumps(cfg,ensure_ascii=False,indent=2)+"\n")
        return "默认版本已更新。"
    if kind == "pack":
        manager.publish(root,target)
        return "已重新打包。"
    if kind == "compare":
        old,new = args
        compare(root,old,new)
        return json.loads((root/"changes"/f"{old}_to_{new}.json").read_text("utf8"))
    raise ValueError("未知操作。")


def explain(kind, error):
    """Say what failed and what to do. Addresses are of no use here and stay in the log."""
    text = " ".join(re.sub(r"https?://\S+","",error).split())[:300]
    if kind=="download" and "官网未发布" in text:
        return "没有下载：官网还没有发布这个年份的文档，或者网页地址变了。请换一个年份。"
    if kind=="official":
        return "没有查到：连不上 Autodesk 官网，请检查网络后再试。"
    if kind=="download" and text.startswith("下载失败"):
        return "没有下载完：从 Autodesk 官网读取时中断了，请检查网络。已下载的部分会保留，再点一次即可继续。"
    return "没有完成："+text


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

    def __init__(self, action, candidate=None):
        super().__init__()
        self.action, self.candidate = action, candidate
        self.error, self.handoff = "",None

    def run(self):
        try:
            if self.action=="install":
                fresh = updater.check()
                if fresh!=self.candidate:
                    raise updater.UpdateError("发布内容已变化，请重新检查更新。")
                self.handoff = updater.prepare(fresh,self.progress.emit)
            else:
                self.candidate = updater.check()
        except updater.UpdateError as exc:
            self.error = str(exc)
        except Exception:
            self.error = "更新未完成，请检查网络和应用目录的写入权限。当前程序与资料库保持不变。"


class CompareJob(QThread):
    """Compares beside a running download, so it must not redirect the output of the process."""
    def __init__(self, root, old, new):
        super().__init__()
        self.root, self.args = root, (old, new)
        self.error, self.result = "", None

    def run(self):
        try:
            self.result = perform(self.root,"compare",self.args)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class Window(QMainWindow):
    PAGES = (("search","查询"),("compare","对比"),("library","资料库"),("settings","设置"))
    KEYS = (("Ctrl+F","回到搜索框"),("Ctrl+1","查询，数字 2 到 4 切换到其他页面"),("Ctrl+[","后退"),
            ("Ctrl+]","前进"),("Ctrl+Shift+C","把当前接口复制给 AI"))

    def __init__(self, root, settings=None):
        super().__init__()
        self.root, self.job, self.comparison = root, None, None
        self.update_job = self.candidate = self.handoff = None
        self.settings = settings or QSettings("RollingL","VRED API Manager")
        self.setWindowTitle("VRED API Manager")
        self.setWindowIcon(QIcon(logo(128)))
        self.setMinimumSize(900,600)
        self.resize(1120,740)
        body = QWidget()
        body.setObjectName("studio")
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(20,0,20,0)
        bar.setSpacing(0)
        self.group = QButtonGroup(self)
        self.tabs = {}
        self.stack = QStackedWidget()
        for i,(key,title) in enumerate(self.PAGES):
            tab = button(title,lambda k=key:self.go(k),"tab")
            tab.setCheckable(True)
            self.group.addButton(tab,i)
            self.tabs[key] = tab
            bar.addWidget(tab)
        bar.addStretch()
        self.status = label("")
        bar.addWidget(self.status)
        self.fresh = button("",lambda:self.go("settings"),"quiet")
        self.fresh.hide()
        bar.addWidget(self.fresh)
        layout.addLayout(bar)
        layout.addWidget(theme.rule())
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.notice = QFrame()
        self.notice.setObjectName("notice")
        strip = QHBoxLayout(self.notice)
        strip.setContentsMargins(20,8,12,8)
        self.words = label("","plain",wrap=True)
        self.log = button("查看日志",lambda:self.open(root/"update.log"),"quiet")
        strip.addWidget(self.words,1)
        strip.addWidget(self.log)
        strip.addWidget(button("知道了",self.notice.hide,"quiet"))
        self.notice.hide()
        self.quiet = QTimer(self)
        self.quiet.setSingleShot(True)
        self.quiet.setInterval(8000)
        self.quiet.timeout.connect(self.notice.hide)
        layout.addWidget(self.notice)
        layout.addWidget(self.stack,1)
        self.search, self.diff = SearchPage(self), ComparePage(self)
        self.library, self.options = LibraryPage(self), SettingsPage(self)
        self.pages = dict(zip(self.tabs,(self.search,self.diff,self.library,self.options)))
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.timer = QTimer(self)
        self.timer.setInterval(24*60*60*1000)
        self.timer.timeout.connect(self.auto_check)
        for keys,action in (("Ctrl+F",self.focus_search),("Ctrl+K",self.focus_search),("Ctrl+[",self.search.back.click),
                            ("Ctrl+]",self.search.forward.click),("Ctrl+Shift+C",self.search.brief.click),
                            *((f"Ctrl+{i}",self.tabs[k].click) for i,k in enumerate(self.tabs,1))):
            QShortcut(QKeySequence(keys),self).activated.connect(action)
        self.refresh()
        self.go("search" if versions(root) else "library")
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        QApplication.styleHints().colorSchemeChanged.connect(self.recolor)

    def recolor(self, scheme):
        theme.apply(QApplication.instance(),scheme==Qt.ColorScheme.Dark)
        if self.search.catalog:
            self.search.reader.show_html(self.search.page(),keep=True)
        else:
            self.refresh_page(self.search)
        self.diff.redraw()

    def go(self, key):
        self.tabs[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        if key=="search":
            self.search.query.setFocus()

    def focus_search(self):
        if self.stack.currentWidget() is self.diff:
            self.diff.query.setFocus()
            self.diff.query.selectAll()
            return
        self.go("search")
        self.search.query.selectAll()

    def say(self, text, bad=False, log=False):
        """Tell the person something that must not be missed, without blocking the window."""
        self.words.setText(text)
        self.log.setVisible(log)
        self.notice.setProperty("tone","bad" if bad else "")
        for widget in (self.notice,self.words):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.notice.show()
        self.quiet.stop() if bad else self.quiet.start()

    def default(self, names):
        chosen = manager.config(self.root).get("target_version","latest")
        return chosen if chosen in names else names[-1] if names else ""

    def refresh_page(self, page):
        names = versions(self.root)
        page.refresh(names,self.default(names))

    def refresh(self):
        for page in (self.search,self.diff,self.library):
            self.refresh_page(page)

    def open(self, path):
        if not path.exists():
            self.say("还没有这个文件。" if path.suffix else f"找不到 {path}")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.say(f"系统没能打开它，可以自己到这里查看：{path}",bad=True)

    def busy(self, on):
        """Only library changes wait for a running task. Looking up and comparing stay available."""
        self.library.setEnabled(not on)
        self.progress.setVisible(on)
        self.progress.setRange(0,0)
        if not on:
            self.status.setText("")

    def start(self, kind, *args):
        if self.job or self.update_job and self.update_job.action=="install":
            return
        self.notice.hide()
        self.busy(True)
        self.status.setText("处理中…")
        self.job = Job(self.root,kind,args)
        self.job.progress.connect(self.show_progress)
        self.job.finished.connect(self.finished)
        self.job.start()

    def show_progress(self, text):
        text = " ".join(text.split())
        self.status.setText(text if len(text)<46 else text[:45]+"…")
        match = re.search(r"(\d+)/(\d+)$",text)
        self.progress.setRange(0,int(match[2]) if match else 0)
        if match:
            self.progress.setValue(int(match[1]))

    def finished(self):
        job,self.job = self.job,None
        self.busy(False)
        job.deleteLater()
        if job.error:
            self.refresh_page(self.library)
            self.say(explain(job.kind,job.error),bad=True,log=True)
        elif job.kind=="official":
            self.library.show_official(job.result)
        else:
            self.refresh()
            self.say(job.result)

    def compare(self, old, new):
        if self.comparison:
            return  # The page asks again when the running comparison does not match its choice.
        self.comparison = CompareJob(self.root,old,new)
        self.comparison.finished.connect(self.compared)
        self.comparison.start()

    def compared(self):
        job,self.comparison = self.comparison,None
        job.deleteLater()
        self.diff.receive(job.result,job.error)

    def auto_check(self):
        if self.options.auto.isChecked() and not self.update_job:
            self.run_update("auto")

    def run_update(self, action):
        page = self.options
        if self.update_job or action=="install" and (self.job or self.candidate is None):
            if action=="install" and self.job:
                self.say("资料库还在处理，完成后再升级。")
            return
        page.message.setText("正在检查…" if action!="install" else "正在确认新版本…")
        page.check.setEnabled(False)
        if action=="install":
            self.go("settings")
            self.stack.setEnabled(False)
            self.progress.setRange(0,0)
            self.progress.show()
            self.status.setText("正在准备升级…")
        self.update_job = UpdateJob(action,self.candidate)
        self.update_job.progress.connect(self.show_progress)
        self.update_job.finished.connect(self.update_finished)
        self.update_job.start()

    def update_finished(self):
        worker,self.update_job = self.update_job,None
        worker.deleteLater()
        page = self.options
        if worker.handoff:
            self.handoff = worker.handoff
            QApplication.instance().quit()
            return
        if worker.action=="install":
            self.stack.setEnabled(True)
            self.progress.hide()
            self.status.setText("")
        page.check.setEnabled(True)
        if worker.error:
            page.message.setText(worker.error)
            if worker.action=="install":
                self.say("没有升级，当前版本可以继续使用。"+worker.error,bad=True)
            return
        self.candidate = worker.candidate
        page.upgrade.setVisible(bool(self.candidate))
        self.fresh.setVisible(bool(self.candidate))
        if self.candidate:
            self.fresh.setText(f"有新版本 {self.candidate.version}")
            page.message.setText(f"新版本 {self.candidate.version}，约 {self.candidate.size/1024**2:.1f} MB。升级会保留资料库和设置，完成后自动重启。")
        else:
            page.message.setText("已是最新版本，"+datetime.now().strftime("%H:%M")+" 检查过。")

    def closeEvent(self, event):
        if self.job or self.update_job and self.update_job.action=="install":
            self.say("还在处理，完成后再关闭窗口，以免资料不完整。")
            event.ignore()
            return
        for worker in (self.comparison,self.update_job):
            if worker:
                worker.wait(15000)
        self.settings.setValue("geometry",self.saveGeometry())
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
    theme.apply(app,app.styleHints().colorScheme()==Qt.ColorScheme.Dark)
    if "--icon" in sys.argv:
        return 0 if logo(1024).save(sys.argv[-1]) else 1
    if getattr(sys,"frozen",False):
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    if "--smoke-test" in sys.argv:
        for argument in sys.argv:
            if argument.startswith("--expect-version=") and argument.split("=",1)[1]!=VERSION:
                return 2
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            window = Window(root,QSettings(str(root/"prefs.ini"),QSettings.IniFormat))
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
            window.go("search")
            window.search.find("Test.lookup")
            assert window.search.entry.name=="Test.lookup"
            assert "lookup" in window.search.reader.toPlainText()
            assert (root/"VRED-API-Mac.zip").is_file()
            if "--check-local" in sys.argv:
                source = Path(sys.argv[sys.argv.index("--check-local")+1]).resolve()
                assert window.library.install_index(source) >= 0
                perform(root,"local",(source,))
                window.refresh()
                name = versions(root)[-1]
                window.search.find("vrNodeService.findNode",name)
                assert window.search.entry.name=="vrNodeService.findNode"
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
            window.say("升级没有完成，已恢复原来的版本。请检查应用所在文件夹能否写入。",bad=True)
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
