import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import updater as u

WIN = u.asset_name("win32","AMD64")
ARM = u.asset_name("darwin","arm64")
INTEL = u.asset_name("darwin","x86_64")
DATA = b"example"
SHA = hashlib.sha256(DATA).hexdigest()


def row(tag,name=WIN,**extra):
    return dict(tag_name=tag,assets=[
        dict(id=1,name=name,size=len(DATA),digest="sha256:"+SHA,state="uploaded"),
        dict(id=2,name=name+".sha256",state="uploaded")],**extra)


class Updates(unittest.TestCase):
    def test_public_feed_without_authorization(self):
        with patch.object(u.http.client,"HTTPSConnection") as make:
            connection=make.return_value
            resp=connection.getresponse.return_value.__enter__.return_value
            resp.status=200
            resp.read.return_value=json.dumps([row("v3.2.0-windows.5")]).encode()
            self.assertEqual(u.check("3.1.0",WIN).version,"3.2.0")
            self.assertEqual(set(connection.request.call_args.kwargs["headers"]),{"User-Agent","Accept"})
            resp.status=429
            with self.assertRaises(u.UpdateError):
                u.check()

    def test_platform_and_version(self):
        feed = [row("v3.10.1-windows.4"),row("v3.11.0-build.1",ARM),
                row("v3.12.0-build.2",INTEL),row("v3.20.0",draft=True),
                row("v4.0.0",prerelease=True),row("v5.0.0-beta"),row("3.9.0")]
        for name,v in ((WIN,"3.10.1"),(ARM,"3.11.0"),(INTEL,"3.12.0")):
            self.assertEqual(u.choose(feed,name,"3.1.0").version,v)
            self.assertIsNone(u.choose(feed,name,v))
        self.assertIsNone(u.choose([row("v3.0.0-windows.200")],WIN,"3.0.0"))

    def test_missing_checksum(self):
        item = row("v4.0.0")
        item["assets"].pop()
        item["assets"][0]["digest"] = None
        with self.assertRaises(u.UpdateError):
            u.choose([item],WIN,"3.1.0")

    def test_integrity(self):
        release = u.choose([row("v4.0.0")],WIN,"3.1.0")
        for side,data in ((SHA,DATA),("a"*64,DATA),(SHA,DATA[:-1]),(SHA,b"changed"),(SHA,DATA+b"!")):
            with tempfile.TemporaryDirectory() as tmp,patch.object(u,"request",side_effect=[
                    io.BytesIO(side.encode()),io.BytesIO(data)]):
                if side==SHA and data==DATA:
                    self.assertEqual(u.download(release,Path(tmp)/WIN,lambda _:None),SHA)
                else:
                    with self.assertRaises(u.UpdateError):
                        u.download(release,Path(tmp)/WIN,lambda _:None)

    def test_redirect(self):
        for url in ("https://release-assets.githubusercontent.com/item","https://example.com/file",
                    "http://objects.githubusercontent.com/","https://api.github.com@host.invalid"):
            with patch.object(u.http.client,"HTTPSConnection") as make:
                first,second = MagicMock(),MagicMock()
                make.side_effect=[first,second]
                resp = first.getresponse.return_value.__enter__.return_value
                resp.status,resp.getheader.return_value=302,url
                second.getresponse.return_value.__enter__.return_value.status=200
                if "release-assets" in url:
                    with u.request(1):
                        pass
                    self.assertNotIn("Authorization",first.request.call_args.kwargs["headers"])
                    self.assertNotIn("Authorization",second.request.call_args.kwargs["headers"])
                else:
                    with self.assertRaises(u.UpdateError),u.request(1):
                        pass
                    second.request.assert_not_called()


if __name__=="__main__":
    unittest.main(verbosity=2)
