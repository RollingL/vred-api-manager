"""Run with QT_QPA_PLATFORM=offscreen. Uses an isolated, synthetic library."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
sys.path.insert(0,str(Path(__file__).resolve().parent))
from desktop import QApplication, Window, manager, theme
from test_manager import fixture, two_years
import updater
from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtTest import QTest

OLD = """.. py:class:: vrNodeService

    Finds nodes.

.. py:method:: vrNodeService.findNode(name, wildcard=False)

    Finds the node via name.

    :param name: The name of the node.
    :type name: string
    :rtype: vrdNode

.. py:method:: vrNodeService.oldNode()

.. py:class:: vrdNode

.. py:method:: vrdNode.getName()
"""
NEW = OLD.replace("oldNode","newNode").replace("wildcard=False","wildcard=False, root=None")

OFFERS = [dict(year="2027",release="2027.2",releases=["2027","2027.1","2027.2"],updated="2026-11-19"),
          dict(year="2026",release="2026.2",releases=["2026","2026.1","2026.2"],updated="2026-03-05")]


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        theme.apply(cls.app,False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.window = self.open()

    def open(self):
        window = Window(self.root,QSettings(str(self.root/"prefs.ini"),QSettings.IniFormat))
        window.show()
        self.app.processEvents()
        self.addCleanup(window.close)
        return window

    def fill(self):
        for version,text in (("2026.2",OLD),("2027.2",NEW)):
            source = fixture(self.root,version,"")
            (source/"doc/_sources/class_Test.rst.txt").unlink()
            for part in text.split(".. py:class:: ")[1:]:
                (source/f"doc/_sources/class_{part.split()[0]}.rst.txt").write_text(".. py:class:: "+part,encoding="utf8")
            manager.snapshot(self.root,source)
        self.window.refresh()

    def until(self,done):
        end = time.monotonic()+30
        while not done() and time.monotonic()<end:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(done())

    def wait(self):
        self.until(lambda:self.window.job is None)
        self.assertTrue(self.window.library.isEnabled())

    def test_empty_library(self):
        win = self.window
        self.assertIs(win.stack.currentWidget(),win.library)
        self.assertFalse(win.library.take.isEnabled())
        for page,words in ((win.search,"还没有文档"),(win.diff,"需要两个版本")):
            self.assertIn(words,page.reader.toPlainText())
            page.reader.anchorClicked.emit(QUrl("page:library"))
            self.assertIs(win.stack.currentWidget(),win.library)

    def test_download_keeps_search_available(self):
        self.fill()
        win = self.window
        release = threading.Event()
        def fetch(root,year,target):
            print("API 文档　40/449")
            release.wait(20)
            return "2026.2"
        with patch.object(manager,"online_update",side_effect=fetch) as online:
            win.go("library")
            win.library.show_official(OFFERS)
            win.library.downloads["2026"].click()
            self.until(lambda:win.progress.maximum()==449)
            self.assertFalse(win.library.isEnabled())
            win.go("search")
            QTest.keyClicks(win.search.query,"findNode")
            self.until(lambda:win.search.entry is not None)
            self.assertEqual(win.search.entry.name,"vrNodeService.findNode")
            win.go("compare")
            self.until(lambda:win.diff.report is not None)
            self.assertFalse(win.close())
            self.assertTrue(win.notice.isVisible())
            release.set()
            self.wait()
            online.assert_called_once_with(self.root,"2026","latest")
        self.assertIn("2026.2",win.words.text())

    def test_release_of_new_interfaces(self):
        two_years(self.root)
        manager.publish(self.root)
        self.window.refresh()
        page = self.window.search
        page.find("vrGUIService.getIcon")
        self.assertEqual(page.line(page.entry)[2],"2027.2 新增")
        self.assertIn("从 2027.2 开始提供",page.reader.toPlainText())
        self.assertIn("从 2027.2 开始提供",page.briefing())
        page.find("vrGUIService.getSilent")
        self.assertIn("没有写明从 2027 的哪个小版本",page.reader.toPlainText())
        page.find("vrGUIService.getOld")
        self.assertNotIn("更新说明",page.reader.toPlainText())

    def test_names_that_differ_in_capitals(self):
        manager.snapshot(self.root,fixture(self.root,"2026.2",".. py:method:: Test.join(node)\n\n.. py:attribute:: Test.Join\n"))
        self.window.refresh()
        catalog = self.window.search.catalog
        for name in ("Test.join","Test.Join"):
            self.assertEqual(catalog.resolve(name).name,name)
        self.assertEqual(catalog.resolve("test.JOIN").name,"Test.join")

    def test_official_versions(self):
        win, page = self.window, self.window.library
        with patch("tools.online.official",return_value=OFFERS) as ask:
            page.ask.click()
            self.wait()
            ask.assert_called_once_with()
        self.assertFalse(win.notice.isVisible())
        self.assertEqual(list(page.downloads),["2027","2026"])
        self.assertEqual(page.downloads["2027"].text(),"下载")
        self.assertIn("旧的小版本会被覆盖",page.hint.text())
        manager.snapshot(self.root,fixture(self.root,"2027.1",".. py:method:: Test.a()\n"))
        manager.snapshot(self.root,fixture(self.root,"2026.2",".. py:method:: Test.a()\n"))
        win.refresh()
        self.assertEqual(page.downloads["2027"].text(),"更新")
        self.assertEqual(page.downloads["2026"].text(),"检查内容变化")
        # Made from the web pages by an earlier release of the app that read fewer interfaces from them.
        file = self.root/"versions/2026.2/inventory.json"
        file.write_text(json.dumps({**json.loads(file.read_text("utf8")),"source_type":"autodesk_help","converter":2}),"utf8")
        page.show_official(OFFERS)
        self.assertEqual(page.downloads["2026"].text(),"更新索引")
        with patch.object(manager,"online_update",return_value="2027.2") as fetch:
            page.downloads["2027"].click()
            self.wait()
            fetch.assert_called_once_with(self.root,"2027","latest")

    def test_failed_query_keeps_earlier_answer(self):
        page = self.window.library
        page.show_official(OFFERS)
        with patch("tools.online.official",side_effect=RuntimeError("查询失败 2026　timed out")):
            page.ask.click()
            self.wait()
        self.assertEqual(self.window.notice.property("tone"),"bad")
        self.assertIn("检查网络",self.window.words.text())
        self.assertEqual(list(page.downloads),["2027","2026"])

    def test_failed_download_is_explained(self):
        win = self.window
        win.library.show_official(OFFERS)
        for error,words in ((FileNotFoundError("官网未发布或链接已更改　https://help.autodesk.com/x.html"),"还没有发布"),
                            (RuntimeError("下载失败 a/b.html　timed out"),"再点一次即可继续")):
            with patch.object(manager,"online_update",side_effect=error):
                win.library.downloads["2027"].click()
                self.wait()
            self.assertIn(words,win.words.text())
            self.assertNotIn("html",win.words.text())
            self.assertTrue(win.library.downloads["2027"].isEnabled())
            self.assertIn("Error",(self.root/"update.log").read_text("utf8"))

    def test_search(self):
        self.fill()
        win, page = self.window, self.window.search
        self.assertEqual(page.version.currentText(),"2027.2")
        QTest.keyClicks(page.query,"findnode")
        self.until(lambda:page.entry is not None)
        text = page.reader.toPlainText()
        for words in ("findNode","The name of the node.","必填","root"):
            self.assertIn(words,text)
        page.brief.click()
        copied = self.app.clipboard().text()
        self.assertIn("VRED 2027.2 的接口 vrNodeService.findNode",copied)
        self.assertIn("class_vrNodeService.rst.txt",copied)
        page.reader.anchorClicked.emit(QUrl("api:v2:vrdNode"))
        self.assertEqual(page.entry.name,"vrdNode")
        page.back.click()
        self.assertEqual(page.entry.name,"vrNodeService.findNode")
        page.forward.click()
        self.assertEqual(page.entry.name,"vrdNode")
        page.version.setCurrentText("2026.2")
        self.assertEqual(page.entry.name,"vrdNode")
        page.find("oldNode")
        self.assertEqual(page.entry.name,"vrNodeService.oldNode")
        page.find("newNode")
        self.assertIsNone(page.entry)
        self.assertIn("VRED 2027.2 里有 1 项匹配",page.reader.toPlainText())
        page.reader.anchorClicked.emit(QUrl("version:2027.2"))
        self.assertEqual(page.entry.name,"vrNodeService.newNode")

    def test_unusual_queries(self):
        self.fill()
        page = self.window.search
        for query in ("<b>x</b>","((","\\","节点","."*300,"%s {0}"):
            page.find(query)
            self.assertIn(query,page.reader.toPlainText())
        page.group.buttons["signal"].click()
        page.find("findNode")
        page.group.buttons["signal"].click()
        self.assertIn("全部内容里有 1 项匹配",page.reader.toPlainText())
        page.reader.anchorClicked.emit(QUrl("group:all"))
        self.assertEqual(page.entry.name,"vrNodeService.findNode")
        QTest.keyClick(page.query,Qt.Key_Escape)
        page.search()
        self.assertIn("VRED 2027.2",page.reader.toPlainText())

    def test_keyboard(self):
        self.fill()
        page = self.window.search
        page.find("node")
        first = page.entry
        QTest.keyClick(page.query,Qt.Key_Down)
        self.assertIsNot(page.entry,first)
        self.assertFalse(page.back.isEnabled())
        QTest.keyClick(page.query,Qt.Key_Up)
        self.assertIs(page.entry,first)

    def test_compare(self):
        self.fill()
        win, page = self.window, self.window.diff
        win.go("compare")
        self.until(lambda:page.report is not None)
        self.assertEqual(page.current["name"],"vrNodeService.oldNode")
        page.group.buttons["added"].click()
        self.assertEqual(page.current["name"],"vrNodeService.newNode")
        page.group.buttons["changed"].click()
        self.assertIn("root = None",page.reader.toPlainText())
        self.assertTrue((self.root/"changes/2026.2_to_2027.2.json").exists())
        win.refresh()  # A finished library task must not empty the page.
        self.assertEqual(page.current["name"],"vrNodeService.findNode")
        page.look.click()
        self.assertIs(win.stack.currentWidget(),win.search)
        self.assertEqual(win.search.entry.name,"vrNodeService.findNode")
        win.go("compare")
        page.swap.click()
        self.until(lambda:page.report is not None)
        self.assertEqual((page.report["old"],page.report["new"]),("2027.2","2026.2"))
        page.old.setCurrentText("2026.2")
        self.assertIn("两个不同的版本",page.reader.toPlainText())

    def test_default_version(self):
        self.fill()
        win = self.window
        win.library.defaults["2026.2"].click()
        self.wait()
        self.assertEqual(manager.config(self.root)["target_version"],"2026.2")
        self.assertFalse(win.library.latest.isChecked())
        self.assertEqual(win.search.version.currentText(),"2026.2")
        win.library.latest.click()
        self.wait()
        self.assertEqual(manager.config(self.root)["target_version"],"latest")
        win.library.used.setCurrentText("2026.2")
        win.library.take.click()
        copied = self.app.clipboard().text()
        self.assertIn("本项目使用 2026.2",copied)
        self.assertIn(str(Path("versions/2026.2/lookup.py")),copied)

    def test_damaged_version(self):
        self.fill()
        (self.root/"versions/2026.2/api.jsonl").write_text("{broken",encoding="utf8")
        self.window.search.version.setCurrentText("2026.2")
        self.assertEqual(self.window.notice.property("tone"),"bad")
        self.assertIn("2026.2",self.window.words.text())

    def test_dark_mode_keeps_place(self):
        self.fill()
        page = self.window.search
        page.find("findNode")
        self.addCleanup(theme.apply,self.app,False)
        self.window.recolor(Qt.ColorScheme.Dark)
        self.assertEqual(theme.colors["paper"],theme.DARK["paper"])
        self.assertIn(theme.DARK["petrol"],page.reader.toHtml())
        self.assertEqual(page.entry.name,"vrNodeService.findNode")

    def test_updates_without_credentials(self):
        win = self.window
        page = win.options
        release = updater.Release("99.0.1","example",1,100,"a"*64,2)
        def wait_check():
            self.until(lambda:win.update_job is None)
        with patch("updater.check",return_value=release) as check:
            page.auto.setChecked(True)
            win.auto_check()
            wait_check()
            check.assert_called_once_with()
            self.assertIn("99.0.1",page.message.text())
            self.assertIn("99.0.1",win.fresh.text())
            self.assertTrue(page.upgrade.isVisibleTo(page))
            page.auto.setChecked(False)
            win.auto_check()
            self.assertEqual(check.call_count,1)
            check.return_value=None
            page.check.click()
            wait_check()
            self.assertEqual(check.call_count,2)
            self.assertFalse(page.upgrade.isVisibleTo(page))
            check.side_effect=updater.UpdateError("网络不通")
            page.check.click()
            wait_check()
            self.assertIn("网络不通",page.message.text())
            self.assertTrue(page.check.isEnabled())

    @unittest.skipUnless(sys.platform=="win32","Windows installation picker")
    def test_local_picker_and_legacy_files(self):
        win = self.window
        page = win.library
        for file in ("manager.py","compare.py","README.md"):
            (self.root/file).write_text("keep me",encoding="utf8")
        src = fixture(self.root,"2027.2",".. py:method:: Test.selected()\n")
        with patch("gui.pages.QFileDialog.getExistingDirectory",return_value=str(src)), \
                patch.object(manager,"discover",return_value=[src]):
            page.browse.click()
            self.assertEqual(page.install.currentData(),str(src.resolve()))
            page.extract.click()
            self.wait()
        self.assertIn("2027.2",page.defaults)
        for file in ("manager.py","compare.py","README.md"):
            self.assertEqual((self.root/file).read_text("utf8"),"keep me")

    def test_library_selection(self):
        launch = self.root/"VRED API Manager.exe"
        fallback = self.root/"VRED-API-Library"
        self.assertEqual(manager.windows_library(launch,self.root),fallback)
        prev = self.root/"VRED API Manager"
        prev.mkdir()
        src = fixture(prev,"2027.2",".. py:method:: Test.selected()\n")
        manager.snapshot(prev,src)
        manager.publish(prev)
        for path in (launch,prev/"Manager.exe"):
            self.assertEqual(manager.windows_library(path,self.root),prev.resolve())


if __name__ == "__main__":
    unittest.main(verbosity=2)
