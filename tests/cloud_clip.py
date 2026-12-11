import pathlib,sys,tempfile,unittest
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import cloud_clip as c

class CloudClipTests(unittest.TestCase):
    def setUp(self):
        self.uid=str(uuid4());self.job=str(uuid4())
    def test_disabled_by_default(self):
        with patch.object(c,"ENABLED",False):
            self.assertFalse(c.available())
            with self.assertRaises(c.Error):c.submit(self.uid,{},pathlib.Path("."))
    def test_receipt_owner_binding(self):
        with patch.object(c,"OWNER_KEY","x"*32):
            receipt=c.sign(self.uid,self.job)
            self.assertEqual(c.verify(self.uid,receipt),self.job)
            with self.assertRaises(c.Error):c.verify(str(uuid4()),receipt)
    def test_submit_real_model_contract_and_one_request_limit(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(c,"ENABLED",True),patch.object(c,"KEY","test-only"),patch.object(c,"OWNER_KEY","x"*32),patch.object(c,"SUBMITTED",0),patch.object(c,"call",return_value={"request_id":self.job}) as request:
            root=pathlib.Path(tmp);(root/"cast-hd-1.png").write_bytes(b"fixture")
            body={"reference":1,"action":"Walk through a station","dialogue":"Something is wrong.","accept_cost":True}
            with self.assertRaises(c.Error):c.submit(self.uid,{**body,"accept_cost":False},root)
            r=c.submit(self.uid,body,root)
            self.assertEqual(c.verify(self.uid,r["receipt"]),self.job)
            args=request.call_args.args
            self.assertEqual(args[:2],("fal-ai/ovi/image-to-video","POST"))
            self.assertIn("<S>Something is wrong.<E>",args[2]["prompt"])
            self.assertTrue(args[2]["image_url"].startswith("data:image/png;base64,"))
            with self.assertRaises(c.Error):c.submit(self.uid,body,root)
            request.assert_called_once()
    def test_result_is_provider_host_only(self):
        with patch.object(c,"ENABLED",True),patch.object(c,"KEY","test"),patch.object(c,"OWNER_KEY","x"*32),patch.object(c,"call",side_effect=[{"status":"COMPLETED"},{"video":{"url":"https://v3.fal.media/files/clip.mp4"}}]):
            r=c.job(self.uid,c.sign(self.uid,self.job))
            self.assertEqual(r["status"],"completed")
        for bad in ("http://v3.fal.media/a","https://127.0.0.1/a","https://v3.fal.media.evil.test/a","https://user@v3.fal.media/a"):
            with self.assertRaises(c.Error):c.media_url(bad)
if __name__=="__main__":unittest.main(verbosity=2)
