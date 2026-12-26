"""Installer integration test. Only copies in a temporary folder are ever swapped."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import updater as u


def exercise(value,root):
    if value=="--feed":
        token = os.environ.pop("RELEASE_READER")
        release = u.check(token,"0.0.0")
        assert release and release.name==u.asset_name()
        u.download(token,release,root/release.name,lambda msg:None)
        print("Verified existing release via authenticated GitHub API",release.version,release.name)
        return
    src = Path(value).resolve()
    target = root/("VRED 测试 Manager.exe" if sys.platform=="win32" else u.BUNDLE)
    cfg = root/"config.json"
    cfg.write_bytes(b'{"target_version":"2026.2"}')
    library = root/"versions/2026.2"
    library.mkdir(parents=True)
    (library/"preserved").write_bytes(b"example")
    work = Path(tempfile.mkdtemp(dir=root,prefix=".vred-update-"))
    package = work/u.asset_name()
    shutil.copyfile(src,package)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    if sys.platform=="darwin":
        target.mkdir()
        (target/"old").touch()
        package = u.unpack(package,work,u.VERSION)
    else:
        target.write_bytes(b"old")
    assert not (work/"go").exists()
    work,proc = u.launch_helper(target,package,digest,testing=True)
    (work/"go").touch()
    assert proc.wait(timeout=160)==0
    assert cfg.read_bytes()==b'{"target_version":"2026.2"}'
    assert (library/"preserved").read_bytes()==b"example"
    if sys.platform=="win32":
        assert hashlib.sha256(target.read_bytes()).hexdigest()==digest
    else:
        assert (target/"Contents/MacOS/VRED API Manager").is_file()
        assert not (target/"old").exists()
    print("Verified replacement, packaged restart and preservation of user files.")
    if sys.platform=="win32":
        work = Path(tempfile.mkdtemp(dir=root,prefix=".vred-update-"))
        broken = work/u.asset_name()
        broken.write_bytes(b"test invalid package")
        work,proc = u.launch_helper(target,broken,hashlib.sha256(broken.read_bytes()).hexdigest(),testing=True)
        (work/"go").touch()
        assert proc.wait(timeout=150)==4
        assert hashlib.sha256(target.read_bytes()).hexdigest()==digest
        print("Verified recovery from a failed Windows restart.")


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="vred test ") as folder:
        exercise(sys.argv[1],Path(folder))
