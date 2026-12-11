import json,pathlib,sys,tempfile,unittest,subprocess
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"local-ai"))
import realistic_pipeline as pipeline
import film_service as service
from generate_cast import make_options
from render_film import atomic_json,file_digest
from movie_audio import make_score,scene_cues

def fixture():
    return {"version":2,"title":"Railway","story":"Arjun: Something is wrong.","genre":"Horror","visualStyle":"Action thriller","length":1,"lang":"en-IN",
            "characters":[{"name":"Arjun","clothes":"Dark jacket","hair":"Black short"}],
            "scenes":[{"text":"Arjun walks","speaker":"Arjun","voiceLine":"Something is wrong.","background":"Railway station","shot":"Tracking","detail":"Night"}]}
class FilmTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
        self.uid=str(uuid4());self.other=str(uuid4())
        self.patcher=patch.object(service,"ROOT",self.root);self.patcher.start()
        self.addCleanup(self.patcher.stop);self.addCleanup(self.tmp.cleanup)
    def create(self):
        req=str(uuid4());r=service.create(self.uid,fixture(),req)
        self.assertEqual(service.create(self.uid,fixture(),req)["id"],r["id"])
        return service.project(self.uid,r["id"])
    def candidates(self,root):
        out=root/"cast";out.mkdir()
        options=make_options(fixture(),4,pose="full-body")
        for entry in options:
            p=out/entry["file"];p.write_bytes(("fixture "+str(entry["seed"])).encode())
            entry.update(status="generated",sha256=file_digest(p))
        atomic_json(out/"manifest.json",options)
        service.update(root,status="cast_ready")
        return options
    def test_persistent_approval_and_cross_user_access(self):
        root=self.create();options=self.candidates(root)
        with self.assertRaises(FileNotFoundError):service.project(self.other,root.name)
        with self.assertRaises(FileNotFoundError):service.asset_path(root,"../project.json")
        with self.assertRaises(ValueError):service.approve(root,"approve-cast",{"selection":{"Arjun":"not-a-candidate.png"}})
        asset=options[0]["file"];service.approve(root,"approve-cast",{"selection":{"Arjun":asset}})
        self.assertEqual(service.state(root)["status"],"cast_approved")
        self.assertEqual(pipeline.locked(root)["Arjun"]["file"],asset)
        self.assertEqual(service.asset_path(root,"cast/"+asset).name,asset)
        (root/"cast"/asset).write_bytes(b"modified")
        with self.assertRaises(ValueError):pipeline.locked(root)
    def test_invalid_stage_and_hidden_media(self):
        root=self.create()
        with self.assertRaises(ValueError):service.start(root,"video")
        (root/"movie.mp4").write_bytes(b"not published")
        with self.assertRaises(FileNotFoundError):service.asset_path(root,"movie.mp4")
    def test_multi_character_not_silently_removed(self):
        with self.assertRaises(ValueError):pipeline.shot_actor({"text":"Arjun meets Meera","speaker":"Arjun","voiceLine":"Hello"},{"Arjun":{},"Meera":{}})
    def test_no_static_video(self):
        static=self.root/"still.mp4";moving=self.root/"moving.mp4"
        for target,source in ((static,"color=c=red:s=160x90:r=24"),(moving,"testsrc2=s=160x90:r=24")):
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",source,"-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","3","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(target)],check=True)
        with self.assertRaises(ValueError):pipeline.validate_motion(static)
        pipeline.validate_motion(moving)
    def test_generated_score_and_cues(self):
        from wave import open as wave_open
        cues=scene_cues([{"text":"Arjun walks. Thunder."}],[{"duration":3}])
        self.assertTrue(any(kind=="thunder" for _,kind in cues))
        self.assertTrue(any(kind=="footstep" for _,kind in cues))
        path=self.root/"score.wav";make_score(path,3,"Horror",cues)
        with wave_open(str(path),"rb") as w:self.assertEqual(w.getnframes(),72000);self.assertTrue(any(w.readframes(10000)))
if __name__=="__main__":unittest.main(verbosity=2)
