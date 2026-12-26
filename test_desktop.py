"""Run with QT_QPA_PLATFORM=offscreen. Uses an isolated, synthetic library."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
sys.path.insert(0,str(Path(__file__).resolve().parent))
from desktop import QApplication, Window, STYLE, manager
from test_manager import fixture
import updater
from PySide6.QtCore import QSettings


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.window = Window(self.root)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def wait(self):
        until = time.monotonic()+30
        while self.window.job and time.monotonic()<until:
            self.app.processEvents()
            time.sleep(.01)
        self.assertIsNone(self.window.job)
        self.assertTrue(self.window.stack.isEnabled())

    def test_download(self):
        win = self.window
        self.assertFalse(win.diff.isEnabled())
        self.assertFalse(win.find.isEnabled())
        with patch.object(manager,"online_update",return_value="2026.2") as fetch:
            win.year.setCurrentText("2026")
            win.download.click()
            self.wait()
            fetch.assert_called_once_with(self.root,"2026","latest")
            self.assertIn("2026.2",win.status.text())

    def test_updates_and_disconnect(self):
        win = self.window
        win.settings = QSettings(str(self.root/"prefs.ini"),QSettings.IniFormat)
        release = updater.Release("99.0.1","example",1,100,"a"*64,2)
        def wait_check():
            until=time.monotonic()+5
            while win.update_job and time.monotonic()<until:
                self.app.processEvents()
                time.sleep(.01)
            self.assertIsNone(win.update_job)
        with patch("updater.check",return_value=release) as check, \
                patch("updater.credential",return_value="dummy_test_value") as vault:
            win.auto.setChecked(True)
            win.auto_check()
            check.assert_not_called()
            win.secret.setText("dummy_test_value")
            win.connect_token.click()
            wait_check()
            vault.assert_called_with("save","dummy_test_value")
            self.assertTrue(win.authorized())
            self.assertEqual(win.secret.text(),"")
            self.assertIn("99.0.1",win.message.text())
            self.assertTrue(win.upgrade.isEnabled())
            win.auto.setChecked(False)
            win.auto_check()
            self.assertEqual(check.call_count,1)
            win.auto.setChecked(True)
            win.auto_check()
            wait_check()
            self.assertEqual(check.call_count,2)
            win.disconnect_token.click()
            wait_check()
            vault.assert_called_with("remove")
            self.assertFalse(win.authorized())
            self.assertFalse(win.upgrade.isEnabled())
            self.assertNotIn("dummy_test_value",(self.root/"prefs.ini").read_text("utf8"))

    @unittest.skipUnless(sys.platform=="win32","Windows installation picker")
    def test_local_picker_and_legacy_files(self):
        win = self.window
        for file in ("manager.py","compare.py","README.md"):
            (self.root/file).write_text("keep me",encoding="utf8")
        src = fixture(self.root,"2027.2",".. py:method:: Test.selected()\n")
        with patch("desktop.QFileDialog.getExistingDirectory",return_value=str(src)), \
                patch.object(manager,"discover",return_value=[src]):
            win.browse.click()
            self.assertEqual(win.install.currentData(),str(src.resolve()))
            win.extract.click()
            self.wait()
        self.assertEqual(win.table.item(0,0).text(),"2027.2")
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

    def test_library(self):
        win = self.window
        for version,method in (("2026.2","old"),("2027.2","new")):
            src = fixture(self.root,version,f".. py:method:: Test.{method}(a)\n    :type a: int\n")
            manager.snapshot(self.root,src)
        win.refresh()
        self.assertEqual(win.table.rowCount(),2)
        win.target.setCurrentText("2026.2")
        win.save.click()
        self.wait()
        self.assertEqual(manager.config(self.root)["target_version"],"2026.2")
        win.group.button(1).click()
        win.query.setText("Test.old")
        win.find.click()
        self.wait()
        self.assertIn("Test.old(a)",win.matches.toPlainText())
        win.group.button(2).click()
        win.diff.click()
        self.wait()
        self.assertIn("Test.new",win.report.toPlainText())
        self.assertTrue((self.root/"changes/2026.2_to_2027.2.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
