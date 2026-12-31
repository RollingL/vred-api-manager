"""Regression tests in temporary directories. No installed VRED needed."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import manager
import mac
import compare
from tools import added, lookup, online, web_reference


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
        for year in ["2020","2019","2026.2","/2027","2027/.."]:
            with self.assertRaises(ValueError):
                online.validate_year(year)
        self.assertEqual(online.validate_year("2028"),"2028")
        self.assertEqual(online.validate_year("2021"),"2021")
        with patch("builtins.input",side_effect=["2020","2"]),contextlib.redirect_stdout(io.StringIO()):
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

    def test_older_years_live_in_other_books(self):
        example="VRED_Python_Documentation_Python_Examples"
        with tempfile.TemporaryDirectory() as work:
            paths={y:(book.url+book.path("Examples.html"),"WhatsNew.html" in book.pages)
                   for y in ("2021","2022","2023","2025","2026") for book in [online.Book(Path(work),y)]}
        start="https://help.autodesk.com/cloudhelp/"
        self.assertEqual(paths,{
            "2021":(start+"2021/ENU/VRED/files/Python-Documentation/"+example+"_html.html",False),
            "2022":(start+"2022/ENU/VRED-Python-Documentation/files/"+example+"_html.html",False),
            "2023":(start+"2023/ENU/VRED-Basics/files/Python-Documentation/"+example+".html",False),
            "2025":(start+"2025/ENU/VRED-Basics/files/Python-Documentation/"+example+".html",True),
            "2026":(start+"2026/ENU/VRED-Python-Documentation/files/"+example+".html",True)})
        doc=b'<html><head><meta name="release" content="2023"/><meta name="language" content="ENU"/><meta name="component" content="VRED-Basics"/></head><body><div id="body-content"><h1>API</h1></div></body></html>'
        self.assertEqual(online.parse_page(doc,"2023").find("h1").text,"API")
        with self.assertRaises(ValueError):
            online.parse_page(doc.replace(b"VRED-Basics",b"VRED-Tutorials"),"2023")

    def test_enum_blocks_of_older_years(self):
        def html(body):
            return ('<html><head><meta name="release" content="2021"/><meta name="language" content="ENU"/>'
                    f'<meta name="component" content="VRED"/></head><body><div id="body-content">{body}</div></body></html>').encode()
        key="Python-API-V2/VRED_Python_Documentation_Python_API_V2_class_vrCameraTypes_html.html"
        with tempfile.TemporaryDirectory() as work:
            book=online.Book(Path(work),"2021")
            book.catalog={key:"vrCameraTypes"}
            for page in book.pages:
                book.file(page).write_bytes(html("<h1>Overview</h1>"))
            book.file(key).write_bytes(html("<h1>vrCameraTypes</h1><h3>class vrCameraTypes()</h3>"
                "<h4>class VanishingLinesType()</h4><pre> XYZ()\n\n XY()</pre>"
                "<h4>class Mode()</h4><pre>&gt; Teleport.\n\n&gt; #### OnGeometry()</pre>"))
            out=Path(work)/"out"
            with self.assertRaises(ValueError):  # Far too few declarations for a real year.
                web_reference.convert(book,out)
            names=[json.loads(line)["name"] for line in (out/"api.jsonl").read_text("utf8").splitlines()]
        self.assertEqual(names,["vrCameraTypes","vrCameraTypes.VanishingLinesType","vrCameraTypes.VanishingLinesType.XYZ",
            "vrCameraTypes.VanishingLinesType.XY","vrCameraTypes.Mode","vrCameraTypes.Mode.OnGeometry"])

    def test_wrong_headings_and_deprecation_of_the_official_pages(self):
        def html(body):
            return ('<html><head><meta name="release" content="2025"/><meta name="language" content="ENU"/>'
                    f'<meta name="component" content="VRED-Basics"/></head><body><div id="body-content">{body}</div></body></html>').encode()
        key="Python-API-V2/VRED_Python_Documentation_Python_API_V2_class_vrdCameraNode_html.html"
        with tempfile.TemporaryDirectory() as work:
            book=online.Book(Path(work),"2025")
            book.catalog={key:"vrdCameraNode"}
            for page in book.pages:
                book.file(page).write_bytes(html("<h1>Overview</h1>"))
            book.file(key).write_bytes(html("<h1>vrdCameraNode</h1><h3>class vrdCameraNode()</h3><h3>Functions</h3>"
                "<h4>vrdCameaNode.activate()</h4><p>Activates it. (Deprecated, use another one).</p>"
                "<h4>vrdCameraNode.etAimConstraintSources()</h4><p>This command is deprecated and does nothing.</p>"
                "<h4>vrdCameraNode.setMode(mode)</h4><p>Replaces the deprecated setOld. This parameter is deprecated.</p>"))
            out=Path(work)/"out"
            with self.assertRaises(ValueError):  # Far too few declarations for a real year.
                web_reference.convert(book,out)
            rows=[json.loads(line) for line in (out/"api.jsonl").read_text("utf8").splitlines()]
        self.assertEqual([(r["signature"],r.get("deprecated",False)) for r in rows],[("vrdCameraNode",False),
            ("vrdCameraNode.activate()",True),("vrdCameraNode.getAimConstraintSources()",True),("vrdCameraNode.setMode(mode)",False)])
        self.assertEqual(rows[2]["name"],"vrdCameraNode.getAimConstraintSources")

    def test_interfaces_that_only_the_summary_names(self):
        def html(body):
            return ('<html><head><meta name="release" content="2026"/><meta name="language" content="ENU"/>'
                    f'<meta name="component" content="VRED-Python-Documentation"/></head><body><div id="body-content">{body}</div></body></html>').encode()
        def rows(*cells):
            return "".join(f"<tr><td> </td><td>{cell}</td></tr>" for cell in cells)
        folder="Python-API-V%s/VRED_Python_Documentation_Python_API_V%s_"
        v1=folder%(1,1)+"vrOptimize_module_html.html"
        v2=folder%(2,2)+"class_vrdFog_html.html"
        with tempfile.TemporaryDirectory() as work:
            book=online.Book(Path(work),"2026")
            book.catalog={v1:"vrOptimize",v2:"vrdFog"}
            for page in book.pages:
                book.file(page).write_bytes(html("<h1>Overview</h1>"))
            book.file(v1).write_bytes(html("<h1>vrOptimize</h1><h3>Functions</h3><table><tbody>"
                +rows("cleanUp()Removes empty groups.","merge(node)<br/>Merges it.","startCluster<br/>DEPRECATED. Starts it.")
                +"</tbody></table><ul><li><a class='reference internal' href='#x'><span>share(state)</span></a></li></ul>"
                "<h3>Variables</h3><table>"+rows("CleanUp = 8","&gt;Strips = 128,","_AO_WEIGHTING = 0")+"</table>"
                "<h3>Details</h3><p>mode is one of:</p><ul><li>Fast = 1</li></ul>"))
            book.file(v2).write_bytes(html("<h1>vrdFog</h1><h3>class vrdFog</h3><h3>Summary</h3>"
                "<p>getColor() → QColor</p><p>ngetProjectionCenter()</p><h3>Functions</h3><h4>vrdFog.setColor(c)</h4>"))
            out=Path(work)/"out"
            with self.assertRaises(ValueError):  # Far too few declarations for a real year.
                web_reference.convert(book,out)
            found={r["name"]:r for r in map(json.loads,(out/"api.jsonl").read_text("utf8").splitlines())}
        self.assertEqual({name:r["signature"] for name,r in found.items() if r["api"]=="v1"},{
            "vrOptimize.cleanUp":"cleanUp()","vrOptimize.merge":"merge(node)","vrOptimize.share":"share(state)",
            "vrOptimize.startCluster":"startCluster","vrOptimize.CleanUp":"CleanUp = 8","vrOptimize.Strips":"Strips = 128",
            "vrOptimize.VR_AO_WEIGHTING":"VR_AO_WEIGHTING = 0"})
        self.assertTrue(found["vrOptimize.startCluster"]["deprecated"])
        self.assertEqual([name for name,r in found.items() if r["api"]=="v2"],["vrdFog","vrdFog.setColor","vrdFog.getColor"])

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

    def test_line_numbers_are_not_code(self):
        # Autodesk uses both class names for the line numbers in 2026 examples.
        for name in ("linenos","lineno"):
            block=online.ET.fromstring(f'<div><pre><span class="{name}"> 1</span><span>root</span> = 13\n'
                                       f'<span class="{name}"> 2</span>    <span>value</span>(root)\n</pre></div>')
            self.assertEqual([text for _,text in web_reference.pieces(block)],["root = 13\n    value(root)"])

    def test_official_versions(self):
        def page(year,*releases):
            notes="".join(f"<h2>What's New in API v1 and v2 {r}</h2>" for r in releases)
            return (f'<html><head><meta name="release" content="{year}"/><meta name="language" content="ENU"/>'
                    f'<meta name="component" content="VRED-Python-Documentation"/></head><body>'
                    f'<div id="body-content"><h1>News</h1>{notes}</div></body></html>').encode()
        site={"2026":(200,page("2026","2026.1","2026","2025.3")),"2027":(200,page("2027","2027.10","2027.2","2027"))}
        class Connection:
            def __init__(self,*args,**kwargs): pass
            def close(self): pass
            def request(self,method,path,headers): self.year=path.split("/")[2]
            def getresponse(self):
                status,data=site.get(self.year,(404,b""))
                return SimpleNamespace(status=status,read=lambda size:data,
                                       getheader=lambda name:"Thu, 19 Nov 2026 10:00:00 GMT")
        with patch.object(online.http.client,"HTTPSConnection",Connection),patch.object(online.time,"sleep"):
            found=online.official(2028)
            self.assertEqual([(f["year"],f["release"]) for f in found],[("2027","2027.10"),("2026","2026.1")])
            self.assertEqual(found[0]["releases"],["2027","2027.2","2027.10"])
            self.assertEqual(found[1]["releases"],["2026","2026.1"])
            self.assertEqual(found[0]["updated"],"2026-11-19")
            # A year that cannot be read must never be reported as a year that does not exist.
            for answer in ((503,b""),(200,b"<html>")):
                site["2027"]=answer
                with self.assertRaises(RuntimeError):
                    online.official(2028)

    def test_guides(self):
        def page(title):
            return (f'<html><head><meta name="release" content="2027"/><meta name="language" content="ENU"/>'
                    f'<meta name="component" content="VRED-Python-Documentation"/></head><body>'
                    f'<div id="body-content"><h1>{title}</h1></div></body></html>').encode()
        folder="/cloudhelp/2027/ENU/VRED-Python-Documentation/files/"
        guide="VRED_Python_Documentation_Web_Interface.html"
        entries=[{"ttl":"What's New","ln":folder+online.checked_path("WhatsNew.html")},
                 {"ttl":"Python for Web Interface","ln":folder+guide},
                 {"ttl":"Elsewhere","ln":"https://example.org/files/../secret.html"}]
        toc=json.dumps({"books":[{"children":entries}]}).encode()
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
            book=online.Book(Path(work),"2027")
            with patch.object(book,"request",return_value=toc):
                self.assertEqual(book.guide_links(),{guide:"Python for Web Interface"})
            for broken in (b"<html>",b"{}",b'{"books":[{"children":[]}]}'):
                with patch.object(book,"request",return_value=broken):
                    self.assertEqual(book.guide_links(),{})
            with patch.object(book,"request",side_effect=FileNotFoundError("404")):
                self.assertEqual(book.guide_links(),{})
            with patch.object(book,"request",side_effect=TimeoutError()),patch.object(book.stop,"wait",return_value=False):
                with self.assertRaises(RuntimeError):
                    book.guide_links()
            book.guides={guide:"Python for Web Interface"}
            book.catalog,book.examples={},{}
            for key in [*online.PAGES,guide]:
                book.file(key).write_bytes(page(key))
            self.assertIn(book.url+guide,book.fingerprints())

    def test_old_conversion_is_refreshed(self):
        # The web pages are unchanged, but the snapshot was made by an earlier converter.
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
            root=Path(work)
            book=online.Book(root,"2027")
            def convert(book,out):
                put(out/"api.jsonl","")
                put(out/"sources.json",json.dumps({"a":{"url":"u","sha256_html":"h"}}))
                stats=dict(source_type="autodesk_help",converter=web_reference.CONVERTER,docs=1,directives=0,example_blocks=0,warnings=[])
                put(out/"inventory.json",json.dumps(stats))
                return stats
            old=root/"versions/2027"
            put(old/"api.jsonl","")
            put(old/"inventory.json",json.dumps({"source_type":"autodesk_help"}))
            put(old/"sources.json",json.dumps({"a":{"url":"u","sha256_html":"h"}}))
            put(old/"SHA256SUMS",manager.manifest(old))
            with patch.object(book,"fingerprints",return_value={"u":"h"}),patch.object(manager,"convert",side_effect=convert) as run:
                # Projects point to the folder, so the better index takes its place.
                self.assertTrue(manager.outdated(old))
                self.assertEqual(manager.web_snapshot(root,book),"2027")
                self.assertFalse(manager.outdated(old))
                self.assertEqual((old/"SHA256SUMS").read_text("utf8"),manager.manifest(old))
                self.assertEqual(manager.web_snapshot(root,book),"2027")
                self.assertEqual(run.call_count,1)
                self.assertEqual([p.name for p in root.iterdir() if p.name.startswith(".web")],[])
                # A folder that somebody changed is kept.
                put(old/"inventory.json",json.dumps({"source_type":"autodesk_help"}))
                put(old/"SHA256SUMS",manager.manifest(old))
                put(old/"api.jsonl","edited by hand")
                self.assertEqual(manager.web_snapshot(root,book),"2027-r2")
                self.assertEqual((old/"api.jsonl").read_text("utf8"),"edited by hand")


class LookupTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        names=[("vrTypes","class"),("vrTypes.NodeType","enum"),("vrTypes.NodeType.Transform","data"),
               ("vrTypes.Choice.All","data"),("vrTypes.Flag.All","data"),("vrBase.Mode.On","data"),
               ("vrNode","class"),("vrNode.getName","method")]
        put(Path(d.name)/"api.jsonl","".join(json.dumps(dict(api="v2",name=n,kind=k))+"\n" for n,k in names))
        put(Path(d.name)/"inheritance.json",json.dumps({"vrChild":"vrNode","vrNode":"vrBase"}))
        mock=patch.object(lookup,"ROOT",Path(d.name))
        mock.start()
        self.addCleanup(mock.stop)

    def find(self,query,api="all"):
        return [r["name"] for r in lookup.search(query,api,False)]

    def test_enum_short_form(self):
        self.assertEqual(self.find("vrTypes.Transform"),["vrTypes.NodeType.Transform"])
        self.assertEqual(self.find("vrTypes.NodeType.Transform"),["vrTypes.NodeType.Transform"])
        self.assertEqual(self.find("vrTypes.All"),["vrTypes.Choice.All","vrTypes.Flag.All"])
        self.assertEqual(self.find("vrChild.On"),["vrBase.Mode.On"])
        self.assertEqual(self.find("vrChild.getName"),["vrNode.getName"])
        for missing in ("vrTypes.Missing","vrNode.Transform","vrTypes.form"):
            self.assertEqual(self.find(missing),[])
        self.assertEqual(self.find("vrTypes.Transform","v1"),[])


def put(path, content):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(content, encoding="utf8")


NOTES = """What's New in API v1 and v2 2027.2
API V2
New functions, classes and types
vrPluginService
vrGUIService.getIcon(name) → QIcon
We've updated the description of the following functions:
vrGUIService
getOld
Added overload vrImageService.loadImage(image, path) → vrdImage.
What's New in API v1 and v2 2027.1
API V2
Added the following functions to these classes:
vrGUIService
getFirst
vrTypes
new values in Mode (new sub-class):
Fast
What's New in API v1 and v2 2026.2
Added the following functions to these classes:
vrGUIService
getOld
"""


def two_years(root):
    def source(version, **pages):
        folder = fixture(root, version, "")
        for owner, body in pages.items():
            put(folder/f"doc/_sources/class_{owner}.rst.txt", f".. py:class:: {owner}\n\nSummary\n=======\n\n" + "".join(
                f".. py:{'method' if '(' in name else 'attribute' if '.' in name else 'class'}:: {owner}.{name}\n\n" for name in body))
        return folder
    old = source("2026.2", vrGUIService=["getOld()"], vrImageService=["loadImage(path)"], vrTypes=[])
    new = source("2027.2", vrGUIService=["getOld()","getIcon(name)","getFirst()","getSilent()"], vrPluginService=["reload()"],
                 vrImageService=["loadImage(path)","loadImage(image, path)"], vrTypes=["Mode","Mode.Fast"])
    put(new/"doc/_sources/whatsnew/whatsnew20272.rst.txt", NOTES)
    return [manager.snapshot(root, folder) for folder in (old, new)]


def fixture(root, version, body):
    p = root / ("VREDTest-" + version)
    put(p / "autodesk_VRED.swidtag", f'<SoftwareIdentity version="1"><Meta colloquialVersion="{version}"/></SoftwareIdentity>')
    put(p / "doc/_sources/class_Test.rst.txt", ".. py:class:: Test\n\nSummary\n=======\n\n" + body)
    return p


class AddedTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.log = io.StringIO()
        with contextlib.redirect_stdout(self.log):
            two_years(self.root)
            manager.publish(self.root)

    def lookup(self, *args):
        run = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(self.root/"versions/2027.2/lookup.py"),*args],capture_output=True,encoding="utf8")
        return run.stdout

    def test_releases(self):
        found = added.added(self.root,["2026.2","2027.2"])
        self.assertEqual(list(found),["2027.2"])
        self.assertEqual({name:release for (_,name),release in found["2027.2"]["new"].items()},{
            "vrPluginService":"2027.2","vrPluginService.reload":"2027.2","vrGUIService.getIcon":"2027.2",
            "vrGUIService.getFirst":"2027.1","vrTypes.Mode":"2027.1","vrTypes.Mode.Fast":"2027.1","vrGUIService.getSilent":"?"})
        self.assertEqual({name:release for (_,name),release in found["2027.2"]["changed"].items()},{"vrImageService.loadImage":"2027.2"})
        # Without the year before, nobody can say what is new.
        self.assertEqual(added.added(self.root,["2027.2"]),{})

    def test_styles_of_the_release_notes(self):
        known={("v1","vrOSGWidget.isIdle"),("v1","vrCamera.showLines"),("v2","vrUndoService"),("v2","vrUndoService.cleared"),
               ("v2","vrCameraTypes"),("v2","vrCameraTypes.Response"),("v2","vrCameraTypes.Response.AgX"),
               ("v2","vrMaterialTypes"),("v2","vrMaterialTypes.MaterialType"),("v2","vrMaterialTypes.MaterialType.MDL")}
        found=added.mentions("""What's New in API v1 and v2 2025.1
API V1
We added these functions to the following classes in 2025.1:
vrCamera added showLines
vrOSGWidget
isIdle
API V2
vrCameraTypes:
New in the Response Enum:
Response.AgX
vrMaterialTypes.MDL
Added the cleared signal to vrUndoService.
""",known)["2025.1"]
        for key in (("v1","vrOSGWidget.isIdle"),("v1","vrCamera.showLines"),("v2","vrUndoService.cleared"),
                    ("v2","vrCameraTypes.Response.AgX"),("v2","vrMaterialTypes.MaterialType.MDL")):
            self.assertTrue(found.get(key),key)

    def test_lookup_shows_them(self):
        self.assertIn("[new in 2027.2]",self.lookup("vrGUIService.getIcon"))
        self.assertIn("[new in unknown release, not in the 2026.2 docs]",self.lookup("vrGUIService.getSilent"))
        self.assertIn("changed in 2027.2]",self.lookup("vrImageService.loadImage"))
        self.assertNotIn("[",self.lookup("vrGUIService.getOld").split("]",1)[1])
        self.assertEqual(json.loads(self.lookup("vrGUIService.getFirst","--json"))["new_in"],"2027.1")
        (self.root/"changes/new_in_2027.2.json").unlink()
        self.assertIn("vrGUIService.getIcon",self.lookup("vrGUIService.getIcon"))

    def test_older_snapshots_get_the_current_lookup(self):
        folder = self.root/"versions/2027.2"
        docs = {p:p.read_bytes() for p in folder.rglob("*") if p.is_file() and p.name not in ("lookup.py","SHA256SUMS")}
        put(folder/"lookup.py","print('old tool')\n")
        put(folder/"SHA256SUMS",manager.manifest(folder))
        with contextlib.redirect_stdout(self.log):
            manager.publish(self.root)
        self.assertIn("[new in 2027.2]",self.lookup("vrGUIService.getIcon"))
        self.assertEqual((folder/"SHA256SUMS").read_text("utf8"),manager.manifest(folder))
        self.assertEqual({p:p.read_bytes() for p in docs},docs)
        put(folder/"lookup.py","print('edited by hand')\n")
        with contextlib.redirect_stdout(self.log),self.assertRaises(ValueError):
            manager.publish(self.root)
        self.assertEqual((folder/"lookup.py").read_text("utf8"),"print('edited by hand')\n")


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

    def test_compare_ignores_spelling(self):
        old = fixture(self.root,"2093",""".. py:method:: Test.same(nodes, color=QColor(4294967295), index=- 1, format='png')
    :type nodes: List[vrdNode]
    :type index: Int32
    :rtype: float (32bit)

.. py:method:: Test.real(string)
    :type string: integer

.. py:method:: Test.renamed(string)
""")
        new = fixture(self.root,"2094",""".. py:method:: Test.same(nodes,color=QColor(0xFFFFFFFF), index=-1, format="png")
    :type nodes: List[ vrdNode]
    :type index: integer
    :rtype: float

.. py:method:: Test.real(string)
    :type string: float

.. py:method:: Test.renamed(str)
""")
        for src in (old,new):
            manager.snapshot(self.root,src)
        compare.compare(self.root,"2093","2094")
        report = json.loads((self.root/"changes/2093_to_2094.json").read_text("utf8"))
        self.assertEqual([e["name"] for e in report["changed"]],["Test.real","Test.renamed"])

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
