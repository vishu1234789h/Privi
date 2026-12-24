import json, os, pathlib, tempfile, unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import kaggle_personal as k
class TestPersonal(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"PRIVI_OWNER_TOKEN":"x"*32,"KAGGLE_USERNAME":"testuser"});self.env.start();self.addCleanup(self.env.stop)
    def test_receipt(self):
        r=k.receipt("owner","a"*32,15)
        self.assertEqual(k.identify("owner",r),("a"*32,15))
        with self.assertRaises(k.Error):k.identify("other",r)
    def test_plan_and_injection(self):
        p={"characters":[{"name":"A","clothes":"black jacket"}],"scenes":[{"speaker":"A","text":"walks; '\nimport os"}]}
        prompts=k.plan_shots(p,15);self.assertEqual(len(prompts),3)
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);k.package(root,"testuser/privi-test","a"*32,15,prompts)
            self.assertTrue(json.loads((root/"kernel-metadata.json").read_text())["is_private"])
            compile((root/"render.py").read_text(),"render.py","exec")
        p["characters"][0]["referenceAttached"]=True
        with self.assertRaises(k.Error):k.plan_shots(p,15)
    def test_unconfigured(self):
        with patch.dict(os.environ,{"PRIVI_KAGGLE_PERSONAL_ENABLED":"0"}):self.assertFalse(k.available())
    def test_readiness(self):
        with patch.dict(os.environ,{"PRIVI_KAGGLE_PERSONAL_ENABLED":"1","KAGGLE_USERNAME":"test-user","KAGGLE_API_TOKEN":"fake-test-token"}),patch.object(k.shutil,"which",return_value="/bin/test"):
            self.assertTrue(k.available())
            self.assertTrue(all(k.readiness().values()))
        with patch.dict(os.environ,{"KAGGLE_USERNAME":"email@example.com"}):
            self.assertFalse(k.readiness()["username_valid"])
    def test_short_sample(self):
        p={"characters":[{"name":"A"}],"scenes":[{"text":"scene "+str(i)} for i in range(4)]}
        self.assertEqual(len(k.plan_shots(p,15)),3)
    def test_dialogue_plan(self):
        p={"lang":"en-IN","characters":[{"name":"Arjun"},{"name":"Meera"}],"scenes":[{"speaker":"Arjun","text":"looks around","voiceLine":"Did you hear that sound?"},{"speaker":"Meera","text":"turns","voiceLine":"Yes. Let us leave."}]}
        shots=k.dialogue_shots(p,240)
        self.assertEqual(len(shots),48)
        self.assertEqual([b["line"] for b in shots if b["line"]],["Did you hear that sound?","Yes. Let us leave."])
        self.assertEqual(len(k.dialogue_shots(p,15)),3)
        r=k.receipt("owner","a"*32,240,"dialogue")
        self.assertEqual(k.receipt_mode(r),"dialogue")
        self.assertEqual(k.identify("owner",r),("a"*32,240))
        with self.assertRaises(k.Error):k.identify("owner",r.replace(".d.","."))
        p["lang"]="kn-IN"
        with self.assertRaises(k.Error):k.dialogue_shots(p,240)
    def test_discover_handle(self):
        import subprocess
        result=subprocess.CompletedProcess([],0,"PRIVI_ACCOUNT=demo123\n","")
        with patch.dict(os.environ,{"KAGGLE_API_TOKEN":"KGAT_test","KAGGLE_USERNAME":"invalid@example.com"}),patch.object(k,"_authenticated_name",""),patch.object(k,"_last_lookup",0),patch.object(k,"_lookup_state","not_checked"),patch.object(k.subprocess,"run",return_value=result) as call:
            k.resolve_account()
            self.assertEqual(k.username(),"demo123")
            self.assertEqual(k._lookup_state,"verified")
            env=call.call_args.kwargs["env"]
            self.assertNotIn("PRIVI_OWNER_TOKEN",env)
            self.assertNotIn("KAGGLE_USERNAME",env)
            self.assertNotIn("KGAT_",str(call.call_args.args))
            self.assertTrue(k.kernel("owner","a"*32).startswith("demo123/"))
            k.resolve_account()
            self.assertEqual(call.call_count,1)

    def test_legacy_identity_configuration(self):
        with patch.dict(os.environ,{"KAGGLE_API_TOKEN":json.dumps({"username":"example","key":"a"*32}),"KAGGLE_USERNAME":"example@mail.invalid"}):
            self.assertEqual(k.credentials()["KAGGLE_USERNAME"],"example")
            self.assertNotIn("KAGGLE_API_TOKEN",k.credentials())

    def test_remote_states(self):
        with patch.object(k,"call",return_value="has status KernelWorkerStatus.COMPLETE"):self.assertEqual(k.remote_status("a/b"),"output_ready")

    def test_selected_voice_portrait_and_soundtrack(self):
        import runpy,base64
        p={"lang":"en-IN","characters":[{"name":"Meera","neuralVoice":"bf_lily","photoPreset":"hd2"}],
           "scenes":[{"speaker":"Meera","voiceLine":"Stop the train.","text":"She looks up."}]}
        shots=k.dialogue_shots(p,60)
        self.assertEqual(len(shots),12)
        self.assertEqual(shots[0]["voice"],"bf_lily")
        self.assertEqual({shot["portrait"] for shot in shots},{"hd2"})
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            k.package(root,"testuser/test-shot","c"*32,60,[s["prompt"] for s in shots],"dialogue",shots,score=True,captions=True)
            plan=runpy.run_path(str(root/"render.py"))["PLAN"]
            self.assertTrue(plan["captions"])
            for key,name in [("hd2","cast-hd-2-thumb.jpg"),("score","midnight.mp3")]:
                self.assertEqual(base64.b64decode(plan["assets"][key]),(k.ROOT/"public"/name).read_bytes())
            self.assertNotIn("KAGGLE_API_TOKEN",(root/"render.py").read_text())
        p["characters"][0]["photoPreset"]="../../secret"
        with self.assertRaises(k.Error):k.dialogue_shots(p,15)

    def test_indic_audio_consent(self):
        import base64
        p={"lang":"kn-IN","characters":[{"name":"Meera"}],"scenes":[{"speaker":"Meera","voiceLine":"ಬಾ","text":"Turns"}]}
        pcm=bytes(16000)
        data={"speech":{"0":base64.b64encode(pcm).decode()}}
        with self.assertRaises(k.Error):k.attachments(data,p)
        data["audio_consent"]=True
        with self.assertRaises(k.Error):k.dialogue_shots(p,15)
        clips=k.attachments(data,p)
        self.assertEqual(k.dialogue_shots(p,15,clips)[0]["attachment"],0)
        data["speech"]["0"]="invalid"
        with self.assertRaises(k.Error):k.attachments(data,p)

    def test_new_slug_access_denied_and_recovery(self):
        import uuid
        uid="owner"
        body={"plan":{"lang":"en-IN","characters":[{"name":"M"}],"scenes":[{"speaker":"M","text":"watches"}]},
              "seconds":15,"request_id":str(uuid.uuid4()),"personal_consent":True}
        class Inline:
            def __init__(self,target,daemon):self.run=target
            def start(self):self.run()
        with patch.dict(k.JOBS,{},clear=True),patch.object(k,"available",return_value=True),patch.object(k.threading,"Thread",Inline),patch.object(k,"call",side_effect=[k.Error(403,"missing"),"read ok","pushed",'a/b has status "KernelWorkerStatus.RUNNING"']) as cli:
            ticket=k.submit(uid,body)["receipt"]
            self.assertEqual(k.active_job(uid)["receipt"],ticket)
            self.assertIsNone(k.active_job("other"))
            self.assertEqual(k.submit(uid,body)["receipt"],ticket)
            self.assertEqual(k.status(uid,ticket)["status"],"running")
            self.assertEqual([c.args[0] for c in cli.call_args_list],["status","list","push","status"])

    def test_errors_stay_private(self):
        import subprocess
        result=subprocess.CompletedProcess([],1,"","Permission 'kernels.get' was denied. PRIVATE_TEST")
        with patch.object(k.subprocess,"run",return_value=result),self.assertRaises(k.Error) as e:k.call("status","private")
        self.assertEqual(e.exception.status,403)
        self.assertNotIn("PRIVATE_TEST",str(e.exception))
        with patch.object(k,"call",return_value="PRIVATE_TEST CUDA out of memory"):
            self.assertNotIn("PRIVATE_TEST",k.failure_message("test"))
            self.assertIn("memory",k.failure_message("test"))
        with patch.object(k,"call",return_value='Error warning\nrunning/name has status "KernelWorkerStatus.ERROR"\nFailure message: "complete"'):
            self.assertEqual(k.remote_status("running/name"),"failed")

    def test_rejects_overflow(self):
        p={"lang":"en-IN","characters":[{"name":"A"}],"scenes":[{"text":"looks around","speaker":"A","voiceLine":"hello"}]*13}
        with self.assertRaises(k.Error):k.dialogue_shots(p,60)
        with self.assertRaises(k.Error):k.silent_shots(p,60)
        self.assertEqual(len(k.dialogue_shots(p,15)),3)
        self.assertEqual(len(k.silent_shots(p,240)),48)

if __name__=="__main__":unittest.main()
