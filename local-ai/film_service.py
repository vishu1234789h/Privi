"""Private, persistent PRIVI inference service. Bind to loopback behind operator TLS.
Only the authenticated PRIVI web backend may call this service. No model or
filesystem paths are accepted from customers. One bounded inference stage at a time.
"""
import hmac,json,os,pathlib,re,shutil,signal,subprocess,sys,threading,uuid,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from render_film import atomic_json
from realistic_pipeline import plan,approval_stage,approve_scenes,load
ROOT=pathlib.Path(os.environ.get("PRIVI_FILM_ROOT","./privi-private-films")).resolve()
TOKEN=os.environ.get("PRIVI_FILM_INTERNAL_TOKEN","")
SCRIPT=pathlib.Path(__file__).resolve().with_name("realistic_pipeline.py")
LOCK=threading.RLock()
ACTIVE=None
WAKE=threading.Event()
STAGES={"cast":("created","cast_ready","cast"),"scenes":("cast_approved","scenes_ready","scenes"),
        "video":("scenes_approved","video_ready","video"),"render":("video_ready","completed",None)}
UUID=re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ASSET=re.compile(r"(?:cast/[a-f0-9]{20}-[a-f0-9]{8}-full-body-neutral-[0-9]+\.png|scenes/scene-[0-9]{4}\.png|video/clip-[0-9]{4}\.mp4|movie\.mp4)")
def identifier(x):
    return isinstance(x,str) and UUID.fullmatch(x) is not None
def config():
    keys={"sdxl":"PRIVI_SDXL_MODEL_PATH","adapter":"PRIVI_IP_ADAPTER_PATH","wan":"PRIVI_WAN_PATH","ti2v":"PRIVI_TI2V_MODEL_PATH","s2v":"PRIVI_S2V_MODEL_PATH"}
    paths={}
    for k,v in keys.items():
        raw=os.environ.get(v,"")
        if not raw:raise RuntimeError("Model environment not configured")
        p=pathlib.Path(raw).resolve()
        if not p.is_dir():raise RuntimeError("Model directory unavailable")
        paths[k]=p
    if not (paths["sdxl"]/"model_index.json").is_file() or not (paths["wan"]/"generate.py").is_file() or not (paths["adapter"]/"ip-adapter-plus-face_sdxl_vit-h.safetensors").is_file():raise RuntimeError("Model files unavailable")
    return paths
def state(root):
    return load(root/"state.json")
def update(root,**fields):
    x=state(root);x.update(fields);atomic_json(root/"state.json",x);return x
def project(uid,jid):
    if not identifier(uid) or not identifier(jid):raise ValueError("Invalid project")
    root=ROOT/uid/jid
    if not (root/"state.json").is_file():raise FileNotFoundError()
    return root
def public_state(root):
    x=state(root);result={k:x.get(k) for k in ("id","status","stage","error","automatic")}
    done={"created":0,"cast_ready":1,"cast_approved":1,"scenes_ready":2,"scenes_approved":2,"video_ready":3,"completed":4}
    result["completed_stages"]=done.get(x["status"],{"cast":0,"scenes":1,"video":2,"render":3}.get(x.get("stage"),0));result["total_stages"]=4
    if x["status"]=="queued":result["queue_position"]=1+sum(1 for r in queued_projects() if queue_key(r)<queue_key(root))
    if x["status"]=="running":
        progress=root/"stage-progress.json"
        try:
            detail=load(progress)
            if detail.get("stage")==x["stage"]:result["detail"]=detail
        except (OSError,ValueError):pass
    if (root/"cast"/"manifest.json").is_file() and result["completed_stages"]>=1:
        result["candidates"]=[{"character":c["character"],"file":c["file"],"asset":"cast/"+c["file"]} for c in load(root/"cast"/"manifest.json")]
    if (root/"scenes"/"manifest.json").is_file() and result["completed_stages"]>=2:
        result["scenes"]=[{"index":f["index"],"asset":"scenes/"+f["file"]} for f in load(root/"scenes"/"manifest.json")]
    if result["completed_stages"]>=3:
        result["clips"]=[{"index":f["index"],"duration":f["duration"],"asset":"video/"+f["file"]} for f in load(root/"video"/"manifest.json")]
    if x["status"]=="completed":result["movie"]="movie.mp4"
    return result
def queue_key(root):
    return (state(root).get("queued_at",0),root.name)
def queued_projects():
    return [p.parent for p in ROOT.glob("*/*/state.json") if load(p).get("status")=="queued"]
def enqueue(root,stage):
    update(root,status="queued",stage=stage,error=None,queued_at=time.time_ns());WAKE.set()
def list_projects(uid):
    with LOCK:
        items=[]
        for p in (ROOT/uid).glob("*/state.json"):
            st=load(p);project_data=load(p.parent/"project.json")
            items.append({"id":st["id"],"title":str(project_data.get("title") or "Untitled")[:100],"status":st["status"],"stage":st.get("stage"),"created_at":st.get("created_at",0)})
        return sorted(items,key=lambda r:r["created_at"],reverse=True)
def create(uid,p,request_id):
    if not identifier(request_id) or not isinstance(p,dict):raise ValueError("Invalid project request")
    parent=ROOT/uid;parent.mkdir(parents=True,exist_ok=True)
    with LOCK:
        roots=[r for r in parent.iterdir() if r.is_dir() and (r/"state.json").is_file()]
        for r in roots:
            if state(r).get("request_id")==request_id:return public_state(r)
        if len(roots)>=10:raise ValueError("Maximum ten private film projects in this pilot")
        jid=str(uuid.uuid4());root=parent/jid;root.mkdir(mode=0o700)
        try:
            atomic_json(root/"project.json",p);plan(root)
            atomic_json(root/"state.json",{"id":jid,"request_id":request_id,"status":"created","stage":None,"error":None,"automatic":False,"created_at":time.time_ns()})
            return public_state(root)
        except BaseException:
            shutil.rmtree(root);raise
def execute(root,stage,paths):
    global ACTIVE
    before,after,folder=STAGES[stage]
    cmd=[sys.executable,str(SCRIPT),str(root),stage]
    for k,p in paths.items():cmd+=["--"+k,str(p)]
    process=None
    try:
        process=subprocess.Popen(cmd,start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:code=process.wait(timeout=21600)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=30);raise RuntimeError("Stage time limit reached")
        if code:raise RuntimeError("Inference stage failed")
        with LOCK:
            if state(root).get("automatic") and stage=="scenes":
                approve_scenes(root);enqueue(root,"video")
            elif state(root).get("automatic") and stage=="video":enqueue(root,"render")
            else:update(root,status=after,stage=None,error=None)
    except Exception:
        with LOCK:update(root,status="failed",stage=stage,error="Generation failed. Retry this stage; no substitute media was published.")
    finally:
        with LOCK:ACTIVE=None;WAKE.set()
def start(root,stage):
    global ACTIVE
    if stage not in STAGES:raise ValueError("Unknown stage")
    before,after,folder=STAGES[stage]
    with LOCK:
        x=state(root)
        if x["status"] in ("queued","running") and x["stage"]==stage:return public_state(root)
        if x["status"]==after:return public_state(root)
        if x["status"]!=before and not (x["status"]=="failed" and x["stage"]==stage):raise ValueError("Complete previous stage first")
        config()
        if x["status"]=="failed" and folder and (root/folder).exists():shutil.rmtree(root/folder)
        enqueue(root,stage);return public_state(root)
def dispatch_once():
    global ACTIVE
    with LOCK:
        if ACTIVE is not None:return False
        queued=queued_projects()
        if not queued:return False
        root=min(queued,key=queue_key);stage=state(root)["stage"]
        try:paths=config()
        except Exception:
            update(root,status="failed",error="Inference service is not ready. Retry after service recovery.");return False
        (root/"stage-progress.json").unlink(missing_ok=True)
        update(root,status="running",stage=stage,error=None);ACTIVE=root
        threading.Thread(target=execute,args=(root,stage,paths),daemon=True).start();return True
def dispatcher():
    while True:
        WAKE.wait(2);WAKE.clear();dispatch_once()
def approve(root,stage,body):
    with LOCK:
        x=state(root)
        if stage=="approve-cast":
            automatic=body.get("automatic",False)
            if type(automatic) is not bool:raise ValueError("Invalid automatic mode")
            if x["status"]=="cast_approved" or (x.get("automatic") and x["status"] in ("queued","running","completed","failed","scenes_ready","scenes_approved","video_ready")):return public_state(root)
            if x["status"]!="cast_ready":raise ValueError("Generate cast first")
            if automatic:config()
            approval_stage(root,body.get("selection"));update(root,status="cast_approved",automatic=automatic)
            if automatic:enqueue(root,"scenes")
        elif stage=="approve-scenes":
            if x["status"]=="scenes_approved":return public_state(root)
            if x["status"]!="scenes_ready":raise ValueError("Generate scenes first")
            approve_scenes(root);update(root,status="scenes_approved")
        else:raise ValueError("Unknown approval")
        return public_state(root)
def asset_path(root,name):
    if not ASSET.fullmatch(name):raise FileNotFoundError()
    st=public_state(root)
    allowed={x["asset"] for key in ("candidates","scenes","clips") for x in st.get(key,[])}
    if st.get("movie"):allowed.add(st["movie"])
    if name not in allowed:raise FileNotFoundError()
    p=root/name
    if not p.is_file() or p.stat().st_size>250*1024*1024:raise FileNotFoundError()
    return p
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def setup(self):
        self.request.settimeout(30);super().setup()
    def reply(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def body(self):
        lengths=self.headers.get_all("Content-Length") or []
        if len(lengths)!=1 or self.headers.get("Transfer-Encoding") or not lengths[0].isdigit():raise ValueError("Invalid request")
        n=int(lengths[0])
        if not 0<n<=260000 or self.headers.get_content_type()!="application/json":raise ValueError("Invalid request")
        b=json.loads(self.rfile.read(n))
        if not isinstance(b,dict):raise ValueError("Invalid request")
        return b
    def media(self,p):
        size=p.stat().st_size;start=0;end=size-1;status=200
        h=self.headers.get("Range")
        if h:
            m=re.fullmatch(r"bytes=([0-9]+)-([0-9]*)",h)
            if not m:raise ValueError("Invalid byte range")
            start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
            if start>end:raise ValueError("Invalid byte range")
            status=206
        self.send_response(status);self.send_header("Content-Type","video/mp4" if p.suffix==".mp4" else "image/png");self.send_header("Cache-Control","private, no-store");self.send_header("Accept-Ranges","bytes");self.send_header("Content-Length",str(end-start+1))
        if status==206:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.end_headers()
        with p.open("rb") as f:
            f.seek(start);remaining=end-start+1
            while remaining:
                block=f.read(min(65536,remaining))
                if not block:break
                self.wfile.write(block);remaining-=len(block)
    def route(self,method):
        uid=self.headers.get("X-Privi-User","")
        if len(TOKEN)<32 or not hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+TOKEN) or not identifier(uid):return self.reply(403,{"error":"Private service"})
        try:
            path=urlsplit(self.path).path
            if path=="/capabilities" and method=="GET":
                config();return self.reply(200,{"available":True})
            if path=="/projects" and method=="GET":return self.reply(200,{"projects":list_projects(uid)})
            if path=="/projects" and method=="POST":
                b=self.body();return self.reply(200,create(uid,b.get("plan"),b.get("request_id")))
            m=re.fullmatch(r"/projects/([0-9a-f-]{36})(?:/(.*))?",path)
            if not m:raise FileNotFoundError()
            root=project(uid,m[1]);action=m[2]
            if method=="GET" and not action:return self.reply(200,public_state(root))
            if method=="GET" and action.startswith("assets/"):return self.media(asset_path(root,action[7:]))
            if method=="POST" and action in STAGES:
                self.body();return self.reply(202,start(root,action))
            if method=="POST" and action in ("approve-cast","approve-scenes"):return self.reply(200,approve(root,action,self.body()))
            raise FileNotFoundError()
        except FileNotFoundError:return self.reply(404,{"error":"Project or media unavailable"})
        except (BrokenPipeError,ConnectionResetError):return
        except ValueError as e:return self.reply(400,{"error":str(e)[:180]})
        except Exception:return self.reply(503,{"error":"Private film service unavailable"})
    def do_GET(self):self.route("GET")
    def do_POST(self):self.route("POST")
def main():
    os.umask(0o077)
    if len(TOKEN)<32 or os.environ.get("PRIVI_FILM_RELEASE_APPROVED")!="1":raise SystemExit("Set private secret and approve real inference acceptance before enabling")
    config()
    import torch
    if not torch.cuda.is_available():raise SystemExit("Inference device unavailable")
    ROOT.mkdir(parents=True,exist_ok=True)
    import fcntl
    singleton=(ROOT/".service.lock").open("a")
    try:fcntl.flock(singleton,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit("Another film service owns this storage")
    for p in ROOT.glob("*/*/state.json"):
        x=load(p)
        if x["status"]=="running":update(p.parent,status="failed",error="Worker restarted. Retry this stage.")
        elif x.get("automatic") and x["status"]=="cast_approved":enqueue(p.parent,"scenes")
    threading.Thread(target=dispatcher,daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1",int(os.environ.get("PRIVI_FILM_PORT","8090"))),Handler).serve_forever()
if __name__=="__main__":main()
