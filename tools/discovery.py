"""Find local VRED installations without executing any source scripts."""
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path


def registered():
    if os.name != "nt":
        return
    import winreg

    def children(key):
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                    yield sub
            except OSError:
                continue

    def value(key, name):
        try:
            return str(winreg.QueryValueEx(key, name)[0])
        except OSError:
            return ""

    for path in (r"SOFTWARE\Autodesk\VREDPro", r"SOFTWARE\Autodesk\VREDDesign",
                 r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as parent:
                for key in children(parent):
                    if path.endswith("Uninstall"):
                        if "vred" not in value(key, "DisplayName").lower():
                            continue
                        loc = value(key, "InstallLocation")
                        icon = value(key, "DisplayIcon").split(",")[0].strip('"')
                        if icon and Path(icon).is_file():
                            yield Path(icon).parent.parent.parent
                    else:
                        loc = value(key, "Location")
                    if loc:
                        yield Path(loc)
        except OSError:
            continue


def discover(extra):
    candidates = [Path(os.path.expandvars(s)).expanduser() for s in extra]
    candidates.extend(registered())
    candidates.extend(Path(os.environ[key]) / "Autodesk" for key in ("ProgramW6432","ProgramFiles") if key in os.environ)
    if os.environ.get("VRED_ROOT"):
        candidates.append(Path(os.environ["VRED_ROOT"]))
    found = set()
    for base in candidates:
        if not base.is_dir():
            continue
        for folder in (base, *base.glob("VRED*")):
            if folder.is_dir() and ((folder / "doc/_sources").is_dir()
                                    or any(folder.glob("*VRED*.swidtag"))
                                    or (folder / "bin/WIN64/VREDPro.exe").is_file()):
                found.add(folder.resolve())
    return sorted(found, key=str)


def inspect(src):
    info = {"release": "", "build": "", "python": "未知", "qt": "未知"}
    for path in sorted(src.glob("*VRED*.swidtag"), reverse=True):
        try:
            element = ET.parse(path).getroot()
            version = next((node.get("colloquialVersion") for node in element.iter() if node.get("colloquialVersion")), "")
            info["build"] = element.get("version", "")
        except ET.ParseError:
            version = ""
        if not version:
            match = re.search(r"20\d\d(?:\.\d+)*", path.stem)
            version = match[0] if match else ""
        if re.fullmatch(r"20\d\d(?:\.\d+){0,3}", version):
            info.update(release=version, identified_by="swidtag")
            break
    if not info["release"]:
        values = []
        for path in (src/"doc/_sources/whatsnew").glob("whatsnew*.rst.txt"):
            match = re.search(r"(?mi)^API v2 (20\d\d(?:\.\d+){0,3})\s*$", path.read_text("utf8", errors="ignore"))
            if match:
                values.append(match[1])
        if not values:
            raise ValueError("没有可识别的版本标识或更新说明。")
        info.update(release=max(values, key=lambda s: tuple(map(int,s.split(".")))), identified_by="whatsnew")
    for name, rel, pattern in [
        ("python", "include/patchlevel.h", r'(?m)^#define\s+PY_VERSION\s+"([^"]+)"'),
        ("qt", "Lib/site-packages/PySide6/_config.py", r'''(?m)^version\s*=\s*["']([^"']+)''')]:
        p = src / "lib/python" / rel
        if p.is_file():
            m = re.search(pattern, p.read_text("utf8", errors="ignore"))
            if m:
                info[name] = m[1]
    return info
