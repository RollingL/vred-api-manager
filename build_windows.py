"""Build one standalone x64 GUI executable from a clean Python environment."""
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
NAME = "VRED API Manager"


def python(*args):
    subprocess.run([sys.executable,"-I","-B","-X","utf8",*args],check=True)


def make_icon(path):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication
    sys.path.insert(0,str(ROOT))
    from desktop import logo
    app = QApplication([])
    images = []
    for n in (16,24,32,48,64,128,256):
        stream = QBuffer()
        stream.open(QIODevice.WriteOnly)
        if not logo(n).save(stream,"PNG"):
            raise RuntimeError("Could not draw the application icon")
        images.append((n,bytes(stream.data())))
    with path.open("wb") as f:
        f.write(struct.pack("<HHH",0,1,len(images)))
        offset = 6+len(images)*16
        for n,data in images:
            f.write(struct.pack("<BBBBHHII",n%256,n%256,0,0,1,32,len(data),offset))
            offset += len(data)
        for _,data in images:
            f.write(data)
    app.quit()


def main():
    if sys.platform!="win32" or sys.maxsize < 2**32:
        raise SystemExit("Use 64-bit Python on Windows")
    os.chdir(ROOT)
    os.environ["QT_QPA_PLATFORM"]="offscreen"
    python("test_manager.py")
    python("test_desktop.py")
    python("test_updates.py")
    Path("build").mkdir(exist_ok=True)
    make_icon(Path("build/app.ico"))
    from updater import VERSION
    numeric = VERSION.replace(".",",")+",0"
    meta = Path("build/win_version.txt")
    meta.write_text(f"""VSVersionInfo(
      ffi=FixedFileInfo(filevers=({numeric}),prodvers=({numeric}),mask=63,flags=0,OS=0x40004,fileType=1,subtype=0,date=(0,0)),
      kids=[StringFileInfo([StringTable('040904B0',[
        StringStruct('FileDescription','VRED API Manager'),
        StringStruct('FileVersion','{VERSION}'),
        StringStruct('ProductName','VRED API Manager'),
        StringStruct('OriginalFilename','VRED API Manager.exe'),
        StringStruct('ProductVersion','{VERSION}')])]),
        VarFileInfo([VarStruct('Translation',[1033,1200])])])""",encoding="utf8")
    python("-m","PyInstaller","--clean","--noconfirm","--onefile","--windowed","--noupx",
           "--name",NAME,"--icon","build/app.ico","--version-file",str(meta),
           "--add-data","tools/GUIDE.md:tools","--add-data","tools/MAC.md:tools",
           "--add-data","tools/lookup.py:tools","--add-data","compare.py:.",
           "--copy-metadata","PySide6-Essentials","--copy-metadata","shiboken6",
           "--copy-metadata","keyring","--copy-metadata","certifi","desktop.py")
    exe = ROOT/"dist"/(NAME+".exe")
    env = {k:v for k,v in os.environ.items() if not k.startswith(("PYTHON","VRED_"))}
    env["PATH"] = os.path.join(os.environ["SystemRoot"],"System32")
    # Exercise inherited output handles as well as the normal windowed launcher.
    subprocess.run([str(exe),"--smoke-test"],env=env,cwd=exe.parent,stdout=subprocess.PIPE,
                   check=True,timeout=120)
    python("test_upgrade_package.py",str(exe))
    checksum = hashlib.sha256(exe.read_bytes()).hexdigest()
    exe.with_suffix(".exe.sha256").write_bytes(f"{checksum}  {exe.name}\n".encode())
    print(exe, checksum)


if __name__=="__main__":
    main()
