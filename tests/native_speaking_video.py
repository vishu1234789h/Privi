import pathlib,sys,unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace
from uuid import uuid4
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"local-ai"))
from speaking_video import approved_reference,speech_command,check_speech_coverage
from native_speaking_movie import validate
import worker

class NativeVideoTests(unittest.TestCase):
    def setUp(self):
        self.plan={"nativeSpeakingVideo":True,"characters":[{"name":"Arjun","photoPreset":"hd1","referenceAttached":False}],"scenes":[{"voiceLine":"Hello there","speaker":"Arjun"}]}
        self.shots=[{"speaker":"Arjun"}]
    def test_approved_reference_is_local_hd(self):
        refs=validate(self.plan,self.shots)
        self.assertEqual(refs[0].name,"cast-hd-1.png")
        self.assertGreater(refs[0].stat().st_size,1000)
    def test_bad_reference_and_narrator_rejected(self):
        for bad in ("../../etc/passwd","sfhq1","hd9",None):
            self.plan["characters"][0]["photoPreset"]=bad
            with self.assertRaises(ValueError):validate(self.plan,self.shots)
        self.plan["characters"][0]["photoPreset"]="hd1"
        with self.assertRaises(ValueError):validate(self.plan,[{"speaker":"Narrator"}])
    def test_unapproved_upload_and_long_dialogue_rejected(self):
        self.plan["characters"][0]["referenceAttached"]=True
        with self.assertRaises(ValueError):validate(self.plan,self.shots)
        self.plan["characters"][0]["referenceAttached"]=False
        self.plan["scenes"][0]["voiceLine"]="x"*161
        with self.assertRaises(ValueError):validate(self.plan,self.shots)
    def test_command_real_audio_conditioning(self):
        p=pathlib.Path("/models")
        cmd=speech_command(p,p/"s2v",p/"reference.png",p/"dialogue.wav",p/"video.mp4","Talk")
        for flag,value in (("--task","s2v-14B"),("--image","/models/reference.png"),("--audio","/models/dialogue.wav")):
            self.assertEqual(cmd[cmd.index(flag)+1],value)
        self.assertIn("--start_from_ref",cmd)
    def test_no_frozen_frame_fallback(self):
        check_speech_coverage(5.0,5.0)
        with self.assertRaises(ValueError):check_speech_coverage(2.0,5.0)
    def test_native_queue_is_separated(self):
        q=worker.Queue("test",native=True)
        with patch.object(q,"call",return_value=[]) as call:
            self.assertIsNone(q.claim())
            call.assert_called_once_with("select * from privi_private.worker_claim_kind(true)",many=True)
    def test_worker_missing_checkpoint_never_calls_legacy_renderer(self):
        q=Mock();q.heartbeat.return_value=True;q.finish.return_value=True
        storage=Mock();row=(uuid4(),uuid4(),uuid4(),self.plan)
        args=SimpleNamespace(wan="/models/wan",weights="/models/ti2v",voice_device="cpu",max_shots=6,resolution="720p",timeout=60,max_output_bytes=1000,s2v_weights=None)
        with patch.object(worker,"run_render") as render:
            self.assertFalse(worker.process_job(q,storage,"private",row,args))
            render.assert_not_called()
        storage.upload_file.assert_not_called()
        q.finish.assert_called_once_with(row[0],row[1],"failed",None,"renderer_or_storage_failed")
if __name__=="__main__":unittest.main(verbosity=2)
