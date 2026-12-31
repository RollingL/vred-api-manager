"""Fetch one annual VRED Python book from Autodesk Help. No downloaded code is run."""
import concurrent.futures
import hashlib
import http.client
import json
import os
import re
import ssl
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin

HOST = "help.autodesk.com"
PREFIX = "VRED_Python_Documentation_Python_"
PAGES = {"v1.html": "API_V1_html", "v2.html": "API_V2_html",
         "WhatsNew.html": "WhatsNew", "Examples.html": "Examples"}
TOC = "toctree.json"
GUIDE = re.compile(r"VRED_[A-Za-z0-9_-]+\.html")
FIRST_YEAR = 2021
# The Python chapter was part of other help books before it became a book of its own: (component, folder).
BOOKS = {"2021": ("VRED", "Python-Documentation/"), "2023": ("VRED-Basics", "Python-Documentation/"),
         "2024": ("VRED-Basics", "Python-Documentation/"), "2025": ("VRED-Basics", "Python-Documentation/")}
MAX_BYTES = 12 * 1024 * 1024
AGENT = {"User-Agent": "VRED-API-Manager/2.0 (personal offline reference)"}


def validate_year(year):
    if not re.fullmatch(r"20(?:2[1-9]|[3-9][0-9])", str(year)):
        raise ValueError("请输入 2021 或以后的四位年份，例如 2027。官网不能单独选择小版本。")
    return str(year)


def book_pages(year):
    """The overview pages of one year. Autodesk publishes release notes for the Python API since 2024."""
    return [key for key in PAGES if key != "WhatsNew.html" or int(year) >= 2024]


def checked_path(key, year=""):
    if key == "Examples.html" and year in ("2021", "2022"):
        return PREFIX + "Examples_html.html"
    if key in PAGES:
        return PREFIX + PAGES[key] + ".html"
    if key == TOC or GUIDE.fullmatch(key):
        return key
    if not re.fullmatch(r"Python-(?:API-V[12]|Examples)/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_.-]+\.html", key):
        raise ValueError("目录中的页面路径无效：" + key)
    return key


def parse_page(data, year):
    if len(data) > MAX_BYTES or b"<!ENTITY" in data:
        raise ValueError("文档过大或格式无法识别")
    tree = ET.fromstring(data)
    meta = {m.get("name"): m.get("content") for m in tree.findall("./head/meta")}
    page = tree.find('.//div[@id="body-content"]')
    if (meta.get("release") != year or meta.get("component") != component(year)
            or meta.get("language") != "ENU"
            or page is None or page.find(".//h1") is None):
        raise ValueError("官网返回的文档年份、产品或正文不匹配")
    return page


def children(page, parent, section):
    result = {}
    for element in page.findall(".//li[@class='link ulchildlink']//a"):
        path = urljoin(parent, element.get("href", ""))
        if not path.startswith(section + "/"):
            continue
        checked_path(path)
        result[path] = " ".join("".join(element.itertext()).split())
    return result


def releases_in_notes(page, year):
    """Every release of one year that the release notes describe, oldest first."""
    matches = set()
    for node in page.iter():
        if node.tag not in ("p", "h2", "h3", "h4", "strong", "h5"):
            continue
        heading = " ".join("".join(node.itertext()).split())
        m = re.fullmatch(r"What's New in (?:Python )?API .*?\b(" + year + r"(?:\.\d+){0,2})", heading, re.I)
        if m:
            matches.add(m[1])
    return sorted(matches, key=lambda v: tuple(map(int,v.split("."))))


def release_from_notes(page, year):
    return (releases_in_notes(page, year) or [year])[-1]


def component(year):
    return BOOKS.get(year, ("VRED-Python-Documentation", ""))[0]


def book_path(year):
    """Where Autodesk keeps the Python chapter of one year."""
    return f"/cloudhelp/{year}/ENU/{component(year)}/files/" + BOOKS.get(year, ("", ""))[1]


def official(last=None):
    """Ask Autodesk which annual books exist: [{year, release, releases, updated}], newest first.

    Autodesk replaces the book of a year with every update, so only the latest release can be downloaded.
    A failed request raises, because a silently missing year would look like it does not exist.
    """
    context = ssl.create_default_context()

    def ask(year):
        key = "WhatsNew.html" if "WhatsNew.html" in book_pages(year) else "v2.html"
        for attempt in range(3):
            connection = http.client.HTTPSConnection(HOST, context=context, timeout=20)
            try:
                connection.request("GET", book_path(year) + checked_path(key, year), headers=AGENT)
                response = connection.getresponse()
                data = response.read(MAX_BYTES+1)
                if response.status == 404:
                    return None
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                page = parse_page(data, year)
                releases = key == "WhatsNew.html" and releases_in_notes(page, year) or [year]
                date = response.getheader("Last-Modified")
                return dict(year=year, release=releases[-1], releases=releases,
                            updated=parsedate_to_datetime(date).strftime("%Y-%m-%d") if date else "")
            except ssl.SSLCertVerificationError:
                raise
            except (OSError, http.client.HTTPException, ET.ParseError, ValueError) as exc:
                if attempt == 2:
                    raise RuntimeError(f"查询失败 {year}　{exc}") from exc
                time.sleep(attempt+1)
            finally:
                connection.close()

    years = [str(y) for y in range(FIRST_YEAR, (last or datetime.now().year+2)+1)]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return [found for found in pool.map(ask, years) if found][::-1]


class Book:
    def __init__(self, root, year):
        self.year = validate_year(year)
        self.pages = book_pages(self.year)
        self.base = book_path(self.year)
        self.url = "https://" + HOST + self.base
        self.cache = root / ".downloads" / self.year
        self.cache.mkdir(parents=True, exist_ok=True)
        self.local = threading.local()
        self.context = ssl.create_default_context()
        self.catalog = {}
        self.examples = {}
        self.guides = {}
        self.release = self.year
        self.missing = []
        self.progress = self.cache / "pending.json"
        self.stop = threading.Event()

    def path(self, key):
        return checked_path(key, self.year)

    def file(self, key):
        return self.cache / (hashlib.sha256(self.path(key).encode()).hexdigest() + ".html")

    def read(self, key):
        return self.file(key).read_bytes()

    def page(self, key):
        return parse_page(self.read(key), self.year)

    def request(self, key):
        path = self.base + self.path(key)
        if key == TOC:
            path = path.replace("/files/" + BOOKS.get(self.year, ("", ""))[1], "/files/")
        if not getattr(self.local, "connection", None):
            self.local.connection = http.client.HTTPSConnection(HOST, context=self.context, timeout=28)
        conn = self.local.connection
        conn.request("GET", path, headers=AGENT)
        response = conn.getresponse()
        if response.status != 200:
            conn.close()
            if response.status == 404:
                raise FileNotFoundError(f"官网未发布或链接已更改　https://{HOST}{path}")
            if response.status in (401,403):
                raise PermissionError(f"官网拒绝访问 (HTTP {response.status})")
            raise OSError(f"HTTP {response.status}")
        return response.read(MAX_BYTES+1)

    def download(self, key):
        if self.stop.is_set():
            return
        path = self.file(key)
        if self.resume and key not in self.pages and path.is_file() and path.stat().st_mtime >= self.started:
            try:
                self.page(key)
                return
            except (ET.ParseError, ValueError):
                pass
        data = self.retrieve(key, lambda content: parse_page(content, self.year))
        if data is None:
            return
        with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as f:
            f.write(data)
        os.replace(f.name, path)
        self.stop.wait(.28)

    def retrieve(self, key, check):
        for attempt in range(4):
            try:
                data = self.request(key)
                check(data)
                return data
            except (FileNotFoundError, PermissionError, ssl.SSLCertVerificationError):
                raise
            except (OSError, http.client.HTTPException, ET.ParseError, ValueError) as exc:
                if getattr(self.local,"connection",None):
                    self.local.connection.close()
                if attempt == 3:
                    raise RuntimeError(f"下载失败 {key}　{exc}") from exc
                if self.stop.wait(2**attempt):
                    return None

    def guide_links(self):
        """Top-level articles, listed only in Autodesk's own contents file.

        A missing or changed contents file must not block the API pages. A network failure still
        stops the download, otherwise it would be saved as a new snapshot without the articles.
        """
        result = {}
        known = {self.path(key) for key in self.pages}
        try:
            todo = list(json.loads(self.retrieve(TOC, lambda content: None))["books"])
            while todo:
                node = todo.pop(0)
                todo.extend(node.get("children") or [])
                key = (node.get("ln") or "").removeprefix(self.base)
                if GUIDE.fullmatch(key) and key not in known:
                    result[key] = " ".join(node["ttl"].split())
        except (FileNotFoundError, PermissionError, ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"  注意　无法读取说明文章目录，继续收录 API。{exc}", flush=True)
            return {}
        return result

    def batch(self, pool, keys, title):
        if not keys:
            return
        futures = {pool.submit(self.download,key): key for key in keys}
        try:
            for done, future in enumerate(concurrent.futures.as_completed(futures),1):
                future.result()
                if done % 40 == 0 or done == len(keys):
                    print(f"  {title}　{done}/{len(keys)}", flush=True)
        except BaseException:
            self.stop.set()
            for future in futures:
                future.cancel()
            raise

    def fetch(self):
        print(f"正在读取 Autodesk 官方 VRED {self.year} 英文帮助目录…", flush=True)
        self.started = time.time()
        self.resume = False
        if self.progress.is_file():
            try:
                last = float(self.progress.read_text("utf8"))
                if 0 <= self.started-last < 86400:
                    self.resume = True
                    self.started = last
                    print("发现未完成的下载，正在校验并复用已下载的页面。")
            except ValueError:
                pass
        self.progress.write_text(str(self.started), encoding="utf8")
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.batch(pool,self.pages,"主目录")
            if "WhatsNew.html" in self.pages:
                self.release = release_from_notes(self.page("WhatsNew.html"), self.year)
            for v in ("1","2"):
                key = "v"+v+".html"
                refs = children(self.page(key),key,"Python-API-V"+v)
                if len(refs) < (20 if v=="1" else 100):
                    raise ValueError(f"API v{v} 目录不完整，已停止导入。")
                self.catalog.update(refs)
            print(f"年度帮助 {self.year}　更新记录版本 {self.release}　API 页面 {len(self.catalog)}",flush=True)
            self.batch(pool,self.catalog,"API 文档")
            todo = children(self.page("Examples.html"),"Examples.html","Python-Examples")
            if not todo:
                raise ValueError("官网示例目录为空，请检查网页结构。")
            while todo:
                if len(self.examples)+len(todo)>1500:
                    raise ValueError("示例目录超出预期范围")
                self.batch(pool,todo,"示例")
                self.examples.update(todo)
                todo={key:title for parent in todo for key,title in children(
                    self.page(parent),parent,"Python-Examples").items() if key not in self.examples}
            # Animation links are sometimes omitted from the child navigation.
            known = {Path(k).stem for k in self.examples}
            extra = {}
            for link in self.page("Examples.html").iter("a"):
                guid = link.get("href","").split("guid=")[-1]
                if guid in known or not re.fullmatch(PREFIX+r"Examples_\w+",guid):
                    continue
                if guid.rsplit("_",1)[-1] in ("axisrotation","vertices","interpolate","turntable"):
                    extra["Python-Examples/Animations/"+guid+".html"]="".join(link.itertext()).strip()
                elif guid not in self.missing:
                    self.missing.append(guid)
            self.batch(pool,extra,"补充示例")
            self.examples.update(extra)
            self.guides = self.guide_links()
            self.batch(pool,self.guides,"说明文章")
        return self

    def complete(self):
        self.progress.unlink(missing_ok=True)

    def fingerprints(self):
        return {self.url+self.path(k):hashlib.sha256(self.read(k)).hexdigest()
                for k in [*self.pages,*self.catalog,*self.examples,*self.guides]}
