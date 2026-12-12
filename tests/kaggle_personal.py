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
    def test_remote_states(self):
        with patch.object(k,"call",return_value="has status KernelWorkerStatus.COMPLETE"):self.assertEqual(k.remote_status("a/b"),"output_ready")
if __name__=="__main__":unittest.main()
