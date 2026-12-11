import json,pathlib,sys,tempfile,unittest,subprocess,http.client,threading
from unittest.mock import patch,Mock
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
    def test_private_service_http_contract(self):
        server=service.ThreadingHTTPServer(("127.0.0.1",0),service.Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        token="x"*48
        def req(method,path,uid,body=None,auth=True):
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            headers={"X-Privi-User":uid,"Content-Type":"application/json"}
            if auth:headers["Authorization"]="Bearer "+token
            try:
                conn.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
                r=conn.getresponse();return r.status,json.loads(r.read())
            finally:conn.close()
        try:
            with patch.object(service,"TOKEN",token):
                self.assertEqual(req("POST","/projects",self.uid,{},False)[0],403)
                status,result=req("POST","/projects",self.uid,{"plan":fixture(),"request_id":str(uuid4())})
                self.assertEqual(status,200)
                path="/projects/"+result["id"]
                self.assertEqual(req("GET",path,self.uid)[0],200)
                self.assertEqual(req("GET",path,self.other)[0],404)
                self.assertEqual(req("POST",path+"/video",self.uid,{})[0],400)
        finally:server.shutdown();server.server_close();thread.join(timeout=3)
    def test_actual_movie_assembly_with_motion_fixture(self):
        root=self.create();out=root/"video";out.mkdir()
        clip=out/"clip-0000.mp4"
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","testsrc2=s=160x90:r=24","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","3","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(clip)],check=True)
        atomic_json(out/"manifest.json",[{"file":clip.name,"sha256":file_digest(clip),"duration":3,"index":1}])
        pipeline.assemble_stage(root)
        self.assertTrue((root/"movie.mp4").is_file())
        pipeline.validate_motion(root/"movie.mp4")
        self.assertTrue((root/"score.wav").is_file())
    def test_persistent_fifo_and_project_list(self):
        a=self.create();b=self.create()
        with patch.object(service,"config",return_value={}):
            self.assertEqual(service.start(a,"cast")["status"],"queued")
            self.assertEqual(service.start(b,"cast")["queue_position"],2)
            self.assertEqual(service.start(a,"cast")["queue_position"],1)
        self.assertEqual(len(service.list_projects(self.uid)),2)
        self.assertEqual(service.list_projects(self.other),[])
        with patch.object(service,"config",return_value={}),patch.object(service.threading,"Thread") as thread,patch.object(service,"ACTIVE",None):
            self.assertTrue(service.dispatch_once())
            self.assertEqual(service.state(a)["status"],"running")
            self.assertEqual(service.state(b)["status"],"queued")
            self.assertFalse(service.dispatch_once())
            thread.assert_called_once()
    def test_automatic_approval_and_real_stage_counts(self):
        root=self.create();options=self.candidates(root)
        with patch.object(service,"config",return_value={}):
            state=service.approve(root,"approve-cast",{"selection":{"Arjun":options[0]["file"]},"automatic":True})
        self.assertEqual(state["status"],"queued")
        self.assertEqual(state["stage"],"scenes")
        self.assertEqual(state["completed_stages"],1)
        self.assertTrue(state["automatic"])
        scene=root/"scenes";scene.mkdir()
        frame=scene/"scene-0001.png";frame.write_bytes(b"fixture")
        atomic_json(scene/"manifest.json",[{"index":1,"file":frame.name,"sha256":file_digest(frame),"status":"generated"}])
        service.update(root,status="running",stage="scenes")
        pipeline.report(root,"scenes","Scene keyframes",1,1)
        self.assertEqual(service.public_state(root)["detail"]["completed"],1)
        fake=Mock();fake.wait.return_value=0
        with patch.object(service.subprocess,"Popen",return_value=fake):
            service.execute(root,"scenes",{})
        self.assertEqual(service.state(root)["stage"],"video")
        self.assertEqual(service.state(root)["status"],"queued")
        self.assertTrue((root/"scenes-approved.json").exists())
        service.update(root,status="running",stage="video")
        with patch.object(service.subprocess,"Popen",return_value=fake):
            service.execute(root,"video",{})
        self.assertEqual(service.state(root)["stage"],"render")
        self.assertEqual(service.state(root)["status"],"queued")
    def test_failed_stage_never_publishes_movie(self):
        root=self.create()
        service.update(root,status="running",stage="render")
        fake=Mock();fake.wait.return_value=1
        with patch.object(service.subprocess,"Popen",return_value=fake):
            service.execute(root,"render",{})
        self.assertEqual(service.state(root)["status"],"failed")
        self.assertFalse((root/"movie.mp4").exists())
    def test_generated_score_and_cues(self):
        from wave import open as wave_open
        cues=scene_cues([{"text":"Arjun walks. Thunder."}],[{"duration":3}])
        self.assertTrue(any(kind=="thunder" for _,kind in cues))
        self.assertTrue(any(kind=="footstep" for _,kind in cues))
        path=self.root/"score.wav";make_score(path,3,"Horror",cues)
        with wave_open(str(path),"rb") as w:self.assertEqual(w.getnframes(),72000);self.assertTrue(any(w.readframes(10000)))
if __name__=="__main__":unittest.main(verbosity=2)
