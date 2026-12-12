"""Contract and real synthetic-media checks for the current FLUX/Ovi free pilot."""
import pathlib,sys,tempfile,unittest,uuid,time
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import cloud_clip as c

class CloudClipTests(unittest.TestCase):
    def setUp(self):
        self.uid=str(uuid.uuid4());self.job=str(uuid.uuid4())
    def test_disabled_by_default(self):
        with patch.object(c,"ENABLED",False):
            self.assertFalse(c.available())
            with self.assertRaises(c.Error):c.submit(self.uid,{},pathlib.Path("."))
    def test_receipt_owner_binding(self):
        with patch.object(c,"OWNER_KEY","x"*32):
            receipt=c.sign(self.uid,self.job)
            self.assertEqual(c.verify(self.uid,receipt),self.job)
            with self.assertRaises(c.Error):c.verify(str(uuid.uuid4()),receipt)
    def test_submit_real_model_contract_and_one_request_limit(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(c,"ENABLED",True),patch.object(c,"KEY","hf_test"),patch.object(c,"OWNER_KEY","x"*32),patch.object(c,"FFMPEG","ffmpeg"),patch.object(c,"FFPROBE","ffprobe"),patch.object(c,"JOBS",{}),patch.object(c,"ATTEMPTS",[]),patch.object(c.threading,"Thread") as thread:
            root=pathlib.Path(tmp);(root/"cast-hd-1.png").write_bytes(b"fixture")
            body={"reference":1,"action":"Walk through a station","dialogue":"Something is wrong.","costume":"black jacket","emotion":"afraid","accept_free_quota":True}
            with self.assertRaises(c.Error):c.submit(self.uid,{**body,"accept_free_quota":False},root)
            self.assertEqual(c.ATTEMPTS,[])
            r=c.submit(self.uid,body,root);jid=c.verify(self.uid,r["receipt"])
            args=thread.call_args.kwargs["args"]
            self.assertEqual(args[0],jid)
            self.assertIs(thread.call_args.kwargs["target"],c.worker)
            self.assertIn("black jacket",args[2])
            self.assertIn("<S>Something is wrong.<E>",args[3])
            self.assertEqual(c.job(self.uid,r["receipt"])["status"],"queued")
            with self.assertRaises(c.Error) as exc:c.submit(self.uid,body,root)
            self.assertEqual(exc.exception.status,429)
            thread.assert_called_once()
    def test_worker_two_stage_contract(self):
        ref={"path":"/tmp/reference.png"}
        scene_url=c.SCENE_SPACE+"/gradio_api/file=/tmp/scene.png"
        video_url=c.SPACE+"/gradio_api/file=/tmp/clip.mp4"
        calls=[]
        def queue(space,api,make_data,jid,stage):
            args=make_data(10 if api=="infer" else 3);calls.append((space,api,args))
            return [{"url":scene_url}] if api=="infer" else [{"video":{"url":video_url}}]
        with patch.object(c,"JOBS",{self.job:{"status":"queued","created":time.time()}}),patch.object(c,"check_free_account"),patch.object(c,"upload_image",return_value=ref),patch.object(c,"run_queue",side_effect=queue),patch.object(c,"scene_image",return_value=(b"different","scene.png","image/png")),patch.object(c,"cache_clip",return_value=5.0) as cache:
            c.worker(self.job,b"reference","scene prompt","motion prompt")
            self.assertEqual([x[:2] for x in calls],[(c.SCENE_SPACE,"infer"),(c.SPACE,"generate_scene")])
            self.assertEqual(calls[0][2][0],"scene prompt")
            self.assertEqual(calls[1][2][0],"motion prompt")
            cache.assert_called_once_with(self.job,video_url)
            self.assertEqual(c.JOBS[self.job]["status"],"completed")
    def test_quota_failure_does_not_complete(self):
        with patch.object(c,"JOBS",{self.job:{"status":"queued","created":time.time()}}),patch.object(c,"check_free_account",side_effect=c.Error(429,"Free GPU quota unavailable")),patch.object(c,"upload_image") as upload:
            c.worker(self.job,b"reference","scene prompt","motion prompt")
            self.assertEqual(c.JOBS[self.job]["status"],"failed")
            upload.assert_not_called()
    def test_result_is_provider_host_only(self):
        good=c.SPACE+"/gradio_api/file=/tmp/clip.mp4"
        self.assertEqual(c.output_url([{"video":{"url":good}}]),good)
        for bad in ("http://alexnasa-ovi-zerogpu.hf.space/file=a.mp4","https://127.0.0.1/file=a.mp4",c.SPACE+".evil.test/file=a.mp4","https://user@alexnasa-ovi-zerogpu.hf.space/file=a.mp4",c.SPACE+"/file=a.png",c.SPACE+"/elsewhere.mp4"):
            with self.subTest(bad=bad),self.assertRaises(c.Error):c.media_url(bad)
    @unittest.skipUnless(c.FFMPEG and c.FFPROBE,"FFmpeg required")
    def test_real_media_validation_and_reel_assembly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);paths=[]
            for i in range(2):
                p=root/f"clip{i}.mp4"
                c.run_ff([c.FFMPEG,"-v","error","-y","-f","lavfi","-i","testsrc2=size=96x160:rate=24","-f","lavfi","-i","sine=frequency=440:sample_rate=16000","-t","1.5","-c:v","libx264","-threads","1","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(p)])
                self.assertAlmostEqual(c.inspect_clip(p),1.5,delta=.2);paths.append(p)
            final=root/"reel.mp4";c.render_reel(paths,final)
            self.assertGreater(final.stat().st_size,0)
            silent=root/"silent.mp4";c.run_ff([c.FFMPEG,"-v","error","-y","-i",str(paths[0]),"-an","-c:v","copy",str(silent)])
            with self.assertRaisesRegex(c.Error,"no audio"):c.inspect_clip(silent)
            static=root/"static.mp4";c.run_ff([c.FFMPEG,"-v","error","-y","-f","lavfi","-i","color=black:s=96x160:r=24","-f","lavfi","-i","sine=frequency=440:sample_rate=16000","-t","1.5","-c:v","libx264","-threads","1","-c:a","aac","-shortest",str(static)])
            with self.assertRaisesRegex(c.Error,"static"):c.inspect_clip(static)
if __name__=="__main__":unittest.main(verbosity=2)
