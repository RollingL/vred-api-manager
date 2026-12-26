"""Private GitHub release feed for the desktop application, separate from API updates."""
import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

VERSION = "3.1.0"
REPO = "RollingL/vred-api-manager"
RELEASES = f"https://github.com/{REPO}/releases"
TOKEN_PAGE = ("https://github.com/settings/personal-access-tokens/new?"
              "name=VRED+API+Manager&target_name=RollingL&contents=read")
SERVICE = "com.rollingl.vredapimanager.updates"
ACCOUNT = "github-release-reader"
BASE = f"https://api.github.com/repos/{REPO}/releases"
CDNS = {"objects.githubusercontent.com","release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com"}
MAX_SIZE = 250 * 1024 * 1024
BUNDLE = "VRED API Manager.app"


class UpdateError(Exception):
    pass


def keychain():
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        vault = WinVaultKeyring()
        vault.persist = "local machine"
    elif sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        vault = Keyring()
    else:
        raise UpdateError("仅支持 Windows 和 macOS。")
    if vault.priority <= 0:
        raise UpdateError("系统凭据库不可用。")
    return vault


def credential(action="read", value=None):
    try:
        vault = keychain()
        if action == "save":
            vault.set_password(SERVICE,ACCOUNT,value)
        else:
            token = vault.get_password(SERVICE,ACCOUNT)
            if action=="read":
                return token
            if token and action=="remove":
                vault.delete_password(SERVICE,ACCOUNT)
    except Exception:
        raise UpdateError("系统凭据库不可用，请解锁钥匙串或检查 Windows 凭据管理器。") from None


def asset_name(system=None, machine=None):
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    if system=="win32" and machine in ("amd64","x86_64","arm64"):
        # Only the x64 edition is currently packaged for Windows.
        return "VRED-API-Manager-Windows-x64.exe"
    if system=="darwin" and machine in ("arm64","x86_64"):
        return f"VRED-API-Manager-macOS-{machine}.zip"
    raise UpdateError("此系统没有对应的安装包。")


def parts(text):
    return tuple(map(int,text.split(".")))


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    asset_id: int
    size: int
    digest: str
    checksum_id: int


def choose(rows, name, current=VERSION):
    candidates = []
    for row in rows:
        if row.get("draft") or row.get("prerelease"):
            continue
        match = re.fullmatch(r"v?(\d{1,5}\.\d{1,5}\.\d{1,5})(?:-(?:windows|build)\.(\d+))?",
                             row.get("tag_name",""))
        if not match or parts(match[1]) <= parts(current):
            continue
        assets = {a["name"]:a for a in row.get("assets",[]) if a.get("state")=="uploaded"}
        if name in assets:
            candidates.append((parts(match[1]),int(match[2] or 0),match[1],assets))
    if not candidates:
        return None
    _,_,version,assets = max(candidates,key=lambda entry:entry[:2])
    item = assets[name]
    digest = (item.get("digest") or "").removeprefix("sha256:")
    sidecar = assets.get(name+".sha256",{}).get("id",0)
    if (not 0 < item["size"] <= MAX_SIZE or not (digest or sidecar)
            or digest and not re.fullmatch("[0-9a-f]{64}",digest)):
        raise UpdateError("新版本的文件大小或校验信息不完整，已停止更新。")
    return Release(version,name,int(item["id"]),item["size"],digest,int(sidecar))


@contextmanager
def request(token, asset_id=None, page=1):
    if not token or not re.fullmatch(r"[A-Za-z0-9_.=+-]{12,2048}",token):
        raise UpdateError("请先在软件更新中连接 GitHub，只需此仓库的只读权限。")
    url = BASE + (f"/assets/{int(asset_id)}" if asset_id else f"?per_page=100&page={page}")
    context = ssl.create_default_context()
    for hop in range(4):
        parsed = urlsplit(url)
        if parsed.scheme!="https" or parsed.netloc not in (CDNS if hop else {"api.github.com"}):
            raise UpdateError("GitHub 下载地址异常，已停止。")
        headers = {"User-Agent":f"VRED-API-Manager/{VERSION}",
                   "Accept":"application/octet-stream" if asset_id else "application/vnd.github+json"}
        if not hop:
            headers["Authorization"] = "Bearer "+token
        path = parsed.path + ("?"+parsed.query if parsed.query else "")
        with closing(http.client.HTTPSConnection(parsed.netloc,context=context,timeout=25)) as conn:
            conn.request("GET",path,headers=headers)
            with conn.getresponse() as response:
                if response.status==200:
                    yield response
                    return
                if asset_id and response.status in (301,302,303,307,308):
                    url = response.getheader("Location","")
                    continue
                if response.status in (401,403,404):
                    raise UpdateError(f"GitHub 拒绝访问 ({response.status})。请检查令牌有效期、仓库选择和 Contents 只读权限。")
                raise UpdateError(f"GitHub 暂时无法访问 (HTTP {response.status})。")
    raise UpdateError("GitHub 下载重定向次数过多。")


def check(token, current=VERSION, name=None):
    rows = []
    for page in range(1,11):
        with request(token,page=page) as response:
            items = json.loads(response.read(12*1024*1024))
        if not isinstance(items,list):
            raise UpdateError("无法识别 GitHub 版本列表。")
        rows.extend(items)
        if len(items)<100:
            break
    return choose(rows,name or asset_name(),current)


def download(token, release, dest, report):
    expected = release.digest
    if release.checksum_id:
        with request(token,release.checksum_id) as response:
            sidecar = response.read(1024).decode("ascii").strip().split()
        if (not sidecar or not re.fullmatch("[0-9a-fA-F]{64}",sidecar[0])
                or expected and expected!=sidecar[0].lower()):
            raise UpdateError("发布页的校验信息不一致。")
        expected = sidecar[0].lower()
    sha = hashlib.sha256()
    count = 0
    with request(token,release.asset_id) as response, dest.open("xb") as f:
        while chunk := response.read(256*1024):
            count += len(chunk)
            if count>release.size:
                raise UpdateError("安装包超出预期大小。")
            sha.update(chunk)
            f.write(chunk)
            report(f"下载 v{release.version}   {count*100//release.size}/100")
    if count!=release.size or sha.hexdigest()!=expected:
        raise UpdateError("安装包未通过 SHA-256 或大小校验，已取消升级。")
    return expected


def installed_path():
    if not getattr(sys,"frozen",False):
        raise UpdateError("源码模式不支持原位升级，请运行独立应用。")
    binary = Path(sys.executable).resolve()
    if sys.platform=="win32" and binary.suffix.lower()==".exe":
        return binary
    if sys.platform=="darwin" and binary.parents[2].suffix==".app":
        if "AppTranslocation" not in binary.parts and not str(binary).startswith("/Volumes/"):
            return binary.parents[2]
    raise UpdateError("请先把应用移到可写的「应用程序」目录后再升级。")


def unpack(archive, folder, version):
    import plistlib
    with zipfile.ZipFile(archive) as z:
        if sum(p.file_size for p in z.infolist())>1024**3:
            raise UpdateError("解压后的安装包过大。")
        for member in z.namelist():
            p = PurePosixPath(member)
            if not p.parts or p.parts[0] not in (BUNDLE,"__MACOSX") or ".." in p.parts:
                raise UpdateError("安装包目录不符合预期。")
    subprocess.run(["/usr/bin/ditto","-x","-k",archive,folder],check=True,timeout=90)
    app = folder/BUNDLE
    meta = plistlib.loads((app/"Contents/Info.plist").read_bytes())
    if (app.is_symlink() or meta.get("CFBundleIdentifier")!="com.rollingl.vredapimanager"
            or meta.get("CFBundleShortVersionString")!=version):
        raise UpdateError("下载的应用标识或版本不匹配。")
    subprocess.run(["/usr/bin/codesign","--verify","--deep","--strict",app],check=True,timeout=60)
    return app


def prepare(token,release,report):
    target = installed_path()
    if release.name!=asset_name() or parts(release.version)<=parts(VERSION):
        raise UpdateError("此更新与当前应用不匹配。")
    try:
        work = Path(tempfile.mkdtemp(prefix=".vred-update-",dir=target.parent))
    except OSError:
        raise UpdateError("应用所在目录无法写入。请将应用放到当前用户可写的目录后再试。") from None
    try:
        archive = work/release.name
        digest = download(token,release,archive,report)
        report("正在验证安装包和内置运行环境…")
        if sys.platform=="darwin":
            package = unpack(archive,work,release.version)
            executable = package/"Contents/MacOS/VRED API Manager"
        else:
            executable = package = archive
        env = dict(os.environ,QT_QPA_PLATFORM="offscreen",PYINSTALLER_RESET_ENVIRONMENT="1")
        subprocess.run([executable,"--smoke-test","--expect-version="+release.version],
                       cwd=work,env=env,timeout=100,check=True)
        return launch_helper(target,package,digest)
    except Exception:
        shutil.rmtree(work,ignore_errors=True)
        raise


# The helper waits for a hand-off from the exiting GUI. Paths are data, never shell source.
WIN_HELPER = r"""
$ErrorActionPreference = 'Stop'
$target = $env:VRED_TARGET
$file = $env:VRED_PACKAGE
$work = [IO.Path]::GetDirectoryName($file)
$backup = [IO.Path]::Combine($work,'previous.exe')
function Write-Flag($name) { [IO.File]::WriteAllText([IO.Path]::Combine($work,$name),'ok') }
function Start-Manager {
    $info = [System.Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $target
    $info.WorkingDirectory = [IO.Path]::GetDirectoryName($target)
    $info.UseShellExecute = $false
    if ($env:VRED_TEST_RESTART -eq '1') { $info.Arguments = '--smoke-test' }
    $p = [Diagnostics.Process]::Start($info)
    if ($env:VRED_TEST_RESTART -eq '1') {
        if (!$p.WaitForExit(90000) -or $p.ExitCode -ne 0) { throw 'Restart failed' }
    } elseif ($p.WaitForExit(5000) -and $p.ExitCode -ne 0) { throw 'Startup failed' }
}
$sha = [System.Security.Cryptography.SHA256]::Create()
$stream = [IO.File]::OpenRead($file)
try { $actual = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') }
finally { $stream.Dispose(); $sha.Dispose() }
if ($actual -ne $env:VRED_DIGEST) { exit 2 }
Write-Flag 'ready'
for ($i=0; $i -lt 300; $i++) {
    if ([IO.File]::Exists([IO.Path]::Combine($work,'go'))) { break }
    [Threading.Thread]::Sleep(100)
}
if ($i -eq 300) { exit 3 }
try {
    for ($i=0; $i -lt 120; $i++) {
        try { [IO.File]::Replace($file,$target,$backup); break }
        catch {
            if ($i -eq 119 -or [IO.File]::Exists($backup)) { throw }
            [Threading.Thread]::Sleep(250)
        }
    }
    Start-Manager
} catch {
    if ([IO.File]::Exists($backup)) {
        if ([IO.File]::Exists($target)) { [IO.File]::Replace($backup,$target,[IO.Path]::Combine($work,'failed.exe')) }
        else { [IO.File]::Move($backup,$target) }
    }
    $env:VRED_UPDATE_FAILED = '1'
    Start-Manager
    exit 4
}
[IO.File]::Delete($backup)
[IO.File]::Delete([IO.Path]::Combine($work,'ready'))
[IO.File]::Delete([IO.Path]::Combine($work,'go'))
[IO.Directory]::Delete($work)
exit 0
"""

MAC_HELPER = r"""
set -eu
target=$VRED_TARGET
package=$VRED_PACKAGE
work=$(/usr/bin/dirname "$package")
backup="$work/previous.app"
test -d "$target" && test -d "$package" || exit 2
/usr/bin/codesign --verify --deep --strict "$package"
touch "$work/ready"
i=0
while [ ! -f "$work/go" ]; do
    sleep 0.1
    i=$((i+1))
    [ "$i" -lt 300 ] || exit 3
done
sleep 1
launch() {
    if [ "$VRED_TEST_RESTART" = 1 ]; then
        "$target/Contents/MacOS/VRED API Manager" --smoke-test
    else
        /usr/bin/open -n "$target"
    fi
}
if ! /bin/mv "$target" "$backup"; then launch; exit 4; fi
if ! /bin/mv "$package" "$target" || ! launch; then
    if [ -d "$target" ]; then /bin/mv "$target" "$package"; fi
    /bin/mv "$backup" "$target"
    launch
    exit 5
fi
case "$work" in
    */.vred-update-*) /bin/rm -rf "$backup"; /bin/rm -f "$work/ready" "$work/go" "$work"/VRED-API-Manager-macOS-*.zip; /bin/rmdir "$work" || true ;;
esac
"""


def launch_helper(target,package,digest,testing=False):
    work = package.parent
    if (not work.name.startswith(".vred-update-") or work.parent!=target.parent
            or work.is_symlink() or package.is_symlink() or target.is_symlink()
            or not target.exists() or not package.exists()):
        raise UpdateError("更新目录校验失败。")
    env = dict(os.environ,VRED_TARGET=str(target),VRED_PACKAGE=str(package),
               VRED_DIGEST=digest,VRED_TEST_RESTART="1" if testing else "0",
               PYINSTALLER_RESET_ENVIRONMENT="1")
    if sys.platform=="win32":
        shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        cmd = [shell,"-NoProfile","-NonInteractive","-Command",WIN_HELPER]
        flags = subprocess.CREATE_NO_WINDOW
    else:
        env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        cmd = ["/bin/sh","-c",MAC_HELPER]
        flags = 0
    proc = subprocess.Popen(cmd,env=env,creationflags=flags,cwd=target.parent,
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                            stderr=None if testing else subprocess.DEVNULL)
    for _ in range(200):
        if proc.poll() is not None:
            break
        if (work/"ready").exists():
            return work,proc
        time.sleep(.1)
    raise UpdateError("无法启动更新助手，原版本已保留。请检查目录权限或从发布页下载。")
