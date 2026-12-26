"""Regression tests in temporary directories. No installed VRED needed."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import manager
import mac
import compare
from tools import online


class OnlineTests(unittest.TestCase):
    def test_mac_download_menu(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            menu = mac.Menu(True)
            with patch("builtins.input",side_effect=["1","2","3","2028","3","",""]), \
                    patch.object(manager,"online_update") as fetch, patch.object(mac,"reveal"), \
                    contextlib.redirect_stdout(io.StringIO()):
                mac.run(root,menu)
            self.assertEqual([c.args for c in fetch.call_args_list],
                             [(root,y,"latest") for y in ["2027","2026","2028"]])

    def test_mac_native_dialog_and_fallback(self):
        menu = mac.Menu(False)
        menu.terminal = False
        with patch.object(mac.subprocess,"run") as dialog:
            dialog.return_value.stdout = "2026\n"
            self.assertEqual(menu.choose("VRED",["2027","2026"]),1)
            self.assertEqual(menu.year(),"2026")
            dialog.return_value.stdout = "\n"
            self.assertIsNone(menu.choose("VRED",["2027","2026"]))
            dialog.side_effect = OSError()
            with patch("builtins.input",return_value="1"),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(menu.choose("VRED",["2027","2026"]),0)
            self.assertTrue(menu.terminal)

    def test_year_selection_and_annual_release(self):
        for year in ["2025","2019","2026.2","/2027","2027/.."]:
            with self.assertRaises(ValueError):
                online.validate_year(year)
        self.assertEqual(online.validate_year("2028"),"2028")
        with patch("builtins.input",side_effect=["2024","2"]),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(manager.select_year(ROOT),"2027")
        doc=online.ET.fromstring("<div><p>What's New in API v1 and v2 2027.2</p><p>What's New in API v1 and v2 2027.10</p></div>")
        self.assertEqual(online.release_from_notes(doc,"2027"),"2027.10")
        self.assertEqual(online.release_from_notes(doc,"2028"),"2028")

    def test_reject_wrong_page_and_path(self):
        doc=b'<html><head><meta name="release" content="2026"/><meta name="language" content="ENU"/><meta name="component" content="VRED-Python-Documentation"/></head><body><div id="body-content"><h1>API</h1></div></body></html>'
        self.assertEqual(online.parse_page(doc,"2026").find("h1").text,"API")
        with self.assertRaises(ValueError):
            online.parse_page(doc,"2027")
        for key in ["../local.html","https://example.org/test.html","Python-API-V2/../a.html"]:
            with self.assertRaises(ValueError):
                online.checked_path(key)

    def test_missing_year_keeps_archive(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            (root/"VRED-API-Mac.zip").write_bytes(b"previous")
            with patch.object(online.Book,"request",side_effect=FileNotFoundError("unavailable")),contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(FileNotFoundError):
                    manager.online_update(root,"2099","latest")
            self.assertEqual((root/"VRED-API-Mac.zip").read_bytes(),b"previous")
            self.assertEqual(compare.versions(root),[])

    def test_resume_valid_page(self):
        with tempfile.TemporaryDirectory() as work:
            book=online.Book(Path(work),"2026")
            book.started=0
            book.resume=True
            key="Python-API-V2/vrNodeService.html"
            book.file(key).write_bytes(b'<html><head><meta name="release" content="2026"/><meta name="language" content="ENU"/><meta name="component" content="VRED-Python-Documentation"/></head><body><div id="body-content"><h1>API</h1></div></body></html>')
            with patch.object(book,"request") as mock:
                book.download(key)
                mock.assert_not_called()


def put(path, content):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(content, encoding="utf8")


def fixture(root, version, body):
    p = root / ("VREDTest-" + version)
    put(p / "autodesk_VRED.swidtag", f'<SoftwareIdentity version="1"><Meta colloquialVersion="{version}"/></SoftwareIdentity>')
    put(p / "doc/_sources/class_Test.rst.txt", ".. py:class:: Test\n\nSummary\n=======\n\n" + body)
    return p


class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "资料 库"
        self.root.mkdir()
        for path in ("compare.py","tools/MAC.md","tools/GUIDE.md"):
            put(self.root / path, (ROOT / path).read_text("utf8"))
        self.src = fixture(self.root, "2090.2", """.. py:method:: Test.search(a)
    :type a: int
    :rtype: bool

.. py:method:: Test.legacy()
    Some description.

.. py:method:: Test.gone()

.. py:method:: Test.overloaded(a)

.. py:method:: Test.overloaded(a, b)
""")
        self.log = contextlib.redirect_stdout(io.StringIO())
        self.log.__enter__()
        self.addCleanup(self.log.__exit__, None, None, None)
        self.first = manager.snapshot(self.root, self.src)

    def test_repeat_revision_and_rollback(self):
        self.assertEqual(manager.snapshot(self.root,self.src),self.first)
        put(self.src / "doc/_sources/index.rst.txt","Notes")
        self.assertEqual(manager.snapshot(self.root,self.src),"2090.2-r2")
        self.assertFalse((self.root/"versions/2090.2/docs/index.rst.txt").exists())
        self.assertEqual(compare.compare(self.root,self.first,"2090.2-r2")["changed"],0)
        manager.publish(self.root, self.first)
        archive = self.root / "VRED-API-Mac.zip"
        original = archive.read_bytes()
        put(self.root / "versions/2090.2/docs/class_Test.rst.txt", "modified")
        with self.assertRaises(ValueError):
            manager.publish(self.root)
        self.assertEqual(original,archive.read_bytes())

    def test_separate_mac_library(self):
        shutil.rmtree(self.root/"tools")
        (self.root/"compare.py").unlink()
        put(self.root/"versions/2090.2/.DS_Store","Finder")
        put(self.root/"versions/2090.2/docs/._notes","Finder")
        put(self.src/"doc/_sources/index.rst.txt","New")
        manager.snapshot(self.root,self.src)
        with patch("builtins.input",side_effect=["5","3","6","7","1","1",""]), \
                patch.object(mac,"reveal") as reveal:
            mac.run(self.root,mac.Menu(True))
        self.assertEqual(manager.config(self.root)["target_version"],"2090.2")
        self.assertIn("**2090.2**",(self.root/"INDEX.md").read_text("utf8"))
        report = self.root/"changes/2090.2-r2_to_2090.2.md"
        self.assertTrue(report.is_file())
        reveal.assert_called_with(report)
        with zipfile.ZipFile(self.root/"VRED-API-Mac.zip") as z:
            self.assertEqual(len(z.namelist()),len(set(z.namelist())))
            self.assertFalse(any(".DS_Store" in f or "._notes" in f for f in z.namelist()))
            for file in ("AGENTS.md","CLAUDE.md","README.md","compare.py"):
                self.assertEqual((self.root/file).read_bytes(),z.read("VRED-API/"+file))

    def test_compare_and_export(self):
        new = fixture(self.root,"2090.10",""".. py:method:: Test.search(a)
    :type a: float
    :rtype: bool

.. py:method:: Test.legacy()
    Deprecated: superseded.

.. py:method:: Test.added()

.. py:method:: Test.overloaded(a)

.. py:method:: Test.overloaded(a, b, c=False)
""")
        self.assertEqual(manager.snapshot(self.root,new),"2090.10")
        self.assertEqual(compare.versions(self.root),["2090.2","2090.10"])
        put(self.root/"projects/private.py","personal")
        manager.publish(self.root)
        with zipfile.ZipFile(self.root/"VRED-API-Mac.zip") as z:
            self.assertIsNone(z.testzip())
            self.assertNotIn("VRED-API/projects/private.py",z.namelist())
            self.assertIn("**2090.10**",z.read("VRED-API/INDEX.md").decode())
            report = json.loads(z.read("VRED-API/changes/2090.2_to_2090.10.json"))
            self.assertEqual(report["counts"], dict(added=1,removed=1,changed=3,deprecated=1))
            self.assertEqual(report["deprecated"][0]["name"],"Test.legacy")
            self.assertEqual(report["removed"][0]["name"],"Test.gone")
            self.assertEqual(report["added"][0]["name"],"Test.added")
            self.assertIn("Test.overloaded(a, b, c=False)",z.read("VRED-API/changes/2090.2_to_2090.10.md").decode())
        with self.assertRaises(ValueError):
            compare.compare(self.root, self.first, "../another")

    def test_documentation_fallback(self):
        p = self.root / "VREDTest-fallback"
        put(p / "doc/_sources/whatsnew/whatsnew2091.rst.txt","API v2 2091\n==========")
        put(p / "doc/_sources/class_Test.rst.txt",".. py:class:: Test\n\n.. py:method:: Test.lookup()\n")
        self.assertIn(p.resolve(),manager.discover([str(self.root)]))
        self.assertEqual(manager.snapshot(self.root,p),"2091")
        data = json.loads((self.root/"versions/2091/inventory.json").read_text("utf8"))
        self.assertEqual(data["identified_by"],"whatsnew")
        self.assertTrue(data["warnings"])
        self.assertEqual(data["stub_files"],0)

    def test_unknown_format_not_published(self):
        src = fixture(self.root, "2092", "Unrecognized")
        with self.assertRaises(ValueError):
            manager.snapshot(self.root,src)
        self.assertEqual(compare.versions(self.root),[self.first])


if __name__ == "__main__":
    unittest.main(verbosity=2)
