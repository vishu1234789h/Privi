"""Founder-only Ovi clip generation on the public Hugging Face ZeroGPU Space.
No paid inference endpoint, automatic retries or fal.ai fallback.
Jobs are process-local; a server restart invalidates pending receipts.
"""
import hashlib,hmac,json,os,re,threading,time,uuid,logging
from urllib.parse import urlsplit,quote
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
SPACE="https://alexnasa-ovi-zerogpu.hf.space"
ENDPOINT="/gradio_api/call/generate_scene"
KEY=os.environ.get("HF_TOKEN","").strip()
ENABLED=os.environ.get("PRIVI_CLOUD_CLIP_ENABLED","0")=="1"
OWNER_KEY=os.environ.get("PRIVI_OWNER_TOKEN","")
UUID=re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
LOCK=threading.Lock()
JOBS={}
ATTEMPTS=[]
LOG=logging.getLogger("privi.zerogpu")
class Error(Exception):
    def __init__(self,status,message):super().__init__(message);self.status=status
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=build_opener(NoRedirect())
def available():
    return ENABLED and KEY.startswith("hf_") and len(OWNER_KEY)>=24
def request(url,method="GET",data=None,content_type="application/json",accept="application/json",timeout=30):
    if not (url.startswith(SPACE+"/") or url=="https://huggingface.co/api/whoami-v2"):
        raise Error(502,"Invalid inference endpoint")
    auth="Authorization" if url=="https://huggingface.co/api/whoami-v2" else "X-HF-Authorization"
    req=Request(url,headers={auth:"Bearer "+KEY,"Content-Type":content_type,"Accept":accept,"User-Agent":"PRIVI-ZeroGPU/2"},data=data,method=method)
    try:return OPENER.open(req,timeout=timeout)
    except HTTPError as e:
        if e.code in (401,403):raise Error(503,"Hugging Face token or Space access unavailable")
        if e.code in (402,429):raise Error(429,"Free ZeroGPU quota exhausted or busy. No paid fallback.")
        raise Error(502,"Hugging Face Space request failed (HTTP %d)"%e.code)
    except (OSError,ValueError):raise Error(503,"Hugging Face Space unavailable")
def json_request(url,method="GET",data=None,content_type="application/json"):
    with request(url,method,data,content_type) as response:
        raw=response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise Error(502,"Invalid inference response")
        return json.loads(raw)
def check_free_account():
    # Fail closed for accounts eligible for paid ZeroGPU overage.
    info=json_request("https://huggingface.co/api/whoami-v2")
    if not isinstance(info,dict) or info.get("type")!="user" or info.get("isPro") is not False:
        raise Error(403,"A verified free personal Hugging Face account is required")
    if any(isinstance(org,dict) and (org.get("isEnterprise") or org.get("isTeam") or org.get("plan") in ("team","enterprise")) for org in info.get("orgs",[])):
        raise Error(403,"Paid organization accounts are not supported by this free trial")
def sign(uid,jid):
    expiry=str(int(time.time())+7*86400);payload=uid+"."+jid+"."+expiry
    mac=hmac.new(OWNER_KEY.encode(),("zerogpu-clip-v1:"+payload).encode(),hashlib.sha256).hexdigest()
    return jid+"."+expiry+"."+mac
def verify(uid,receipt):
    if not isinstance(receipt,str) or len(receipt)>130:raise Error(400,"Invalid movie receipt")
    try:jid,exp,mac=receipt.split(".")
    except ValueError:raise Error(400,"Invalid movie receipt")
    if not UUID.fullmatch(jid) or not exp.isdigit() or int(exp)<=time.time():raise Error(400,"Expired or invalid movie receipt")
    expected=hmac.new(OWNER_KEY.encode(),("zerogpu-clip-v1:"+uid+"."+jid+"."+exp).encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,mac):raise Error(403,"Movie receipt is not authorized")
    return jid
def media_url(value):
    if not isinstance(value,str) or len(value)>4096:raise Error(502,"No valid MP4 was returned")
    p=urlsplit(value)
    if p.scheme!="https" or p.netloc!=urlsplit(SPACE).netloc or p.fragment or not p.path.startswith(("/gradio_api/file=","/file=")) or not p.path.lower().endswith(".mp4"):
        raise Error(502,"Invalid video URL")
    return value
def output_url(data):
    if not isinstance(data,list) or not data or not isinstance(data[0],dict):raise Error(502,"Space returned no video")
    video=data[0].get("video",data[0])
    if not isinstance(video,dict):raise Error(502,"Space returned no video")
    url=video.get("url")
    if not url and isinstance(video.get("path"),str):
        url=SPACE+"/gradio_api/file="+quote(video["path"],safe="/")
    if isinstance(url,str) and url.startswith(("/gradio_api/file=","/file=")):url=SPACE+url
    return media_url(url)
def set_job(jid,**values):
    with LOCK:JOBS[jid].update(values)
def worker(jid,img,prompt):
    try:
        check_free_account()
        boundary="privi"+uuid.uuid4().hex
        prefix=("--"+boundary+"\r\nContent-Disposition: form-data; name=\"files\"; filename=\"reference.png\"\r\nContent-Type: image/png\r\n\r\n").encode()
        upload=prefix+img+("\r\n--"+boundary+"--\r\n").encode()
        files=json_request(SPACE+"/gradio_api/upload","POST",upload,"multipart/form-data; boundary="+boundary)
        if not isinstance(files,list) or not files or not isinstance(files[0],str) or not files[0].startswith("/") or len(files[0])>2048:raise Error(502,"Reference upload failed")
        reference={"path":files[0],"orig_name":"reference.png","mime_type":"image/png","meta":{"_type":"gradio.FileData"}}
        config=json_request(SPACE+"/config")
        deps=config.get("dependencies",[]) if isinstance(config,dict) else []
        dep=next((d for d in deps if isinstance(d,dict) and d.get("api_name")=="generate_scene"),None)
        if not dep or type(dep.get("id")) is not int or len(dep.get("inputs",[])) not in (3,4):
            raise Error(502,"Ovi API schema changed; generation disabled until adapter is updated")
        session=uuid.uuid4().hex
        data=[prompt,20,reference]
        if len(dep["inputs"])==4:data.append(None)  # Gradio session State
        payload=json.dumps({"data":data,"fn_index":dep["id"],"session_hash":session}).encode()
        result=json_request(SPACE+"/gradio_api/queue/join","POST",payload)
        event=result.get("event_id","") if isinstance(result,dict) else ""
        if not isinstance(event,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",event):raise Error(502,"Space returned no queue receipt")
        deadline=time.monotonic()+900
        with request(SPACE+"/gradio_api/queue/data?session_hash="+session,accept="text/event-stream",timeout=120) as stream:
            parts=[]
            while time.monotonic()<deadline:
                line=stream.readline(1024*1024+1)
                if not line:break
                if len(line)>1024*1024:raise Error(502,"Invalid inference event")
                line=line.decode("utf-8").rstrip("\r\n")
                if line.startswith("data:"):
                    parts.append(line[5:].lstrip())
                    if sum(map(len,parts))>1024*1024:raise Error(502,"Invalid inference event")
                elif not line and parts:
                    message=json.loads("\n".join(parts));parts=[]
                    if not isinstance(message,dict) or message.get("event_id") not in (None,event):continue
                    kind=message.get("msg")
                    if kind in ("process_starts","process_generating","progress"):set_job(jid,status="running")
                    if kind=="process_completed" and message.get("success") is True:
                        output=message.get("output") or {}
                        url=output_url(output.get("data"))
                        set_job(jid,status="completed",url=url)
                        return
                    if kind in ("process_completed","unexpected_error","queue_full","server_stopped"):
                        detail=json.dumps(message.get("output") or message.get("message") or message).lower()
                        if any(word in detail for word in ("quota","gpu time","credit","rate limit")):raise Error(429,"Free ZeroGPU quota unavailable. No paid fallback.")
                        if any(word in detail for word in ("duration","maximum allowed","illegal duration")):raise Error(503,"Ovi requests more GPU time per clip than this account allows.")
                        if any(word in detail for word in ("login","log in","authentication","unauthorized","sign in")):raise Error(403,"Ovi rejected Hugging Face authentication.")
                        if kind=="queue_full" or any(word in detail for word in ("gpu","cuda","memory","capacity","busy")):raise Error(503,"Ovi GPU is unavailable or overloaded. No paid fallback.")
                        if any(word in detail for word in ("image","filepath","file data","validation","argument")):raise Error(502,"Ovi rejected the image or input format.")
                        LOG.info("Ovi queue failed: %s",kind)
                        raise Error(502,"Ovi Space returned a generation error without a recognized cause. No paid fallback.")
        raise Error(502,"Space queue ended without a completed MP4")
    except Error as e:
        LOG.info("ZeroGPU job failed: %s",str(e))
        set_job(jid,status="failed",error=str(e))
    except Exception as e:
        LOG.warning("ZeroGPU job failed: %s",type(e).__name__)
        set_job(jid,status="failed",error="Hugging Face request failed; no automatic retry")
def submit(uid,body,root):
    if not available():raise Error(503,"Free ZeroGPU inference is not enabled")
    if body.get("accept_cost") is not True and body.get("accept_free_quota") is not True:raise Error(400,"Approve use of free GPU quota first")
    index=body.get("reference")
    if type(index) is not int or not 1<=index<=8:raise Error(400,"Choose a fictional HD reference")
    action=body.get("action","");dialogue=body.get("dialogue","")
    if not isinstance(action,str) or not 1<=len(action.strip())<=500 or not isinstance(dialogue,str) or not 1<=len(dialogue.strip())<=100:raise Error(400,"Provide a short action and dialogue")
    if any(x in action+dialogue for x in "<>"):raise Error(400,"Remove angle brackets from the prompt")
    try:img=(root/("cast-hd-%d.png"%index)).read_bytes()
    except OSError:raise Error(503,"Reference unavailable")
    if not 0<len(img)<=4*1024*1024:raise Error(503,"Reference unavailable")
    prompt="Live-action cinematic shot. One fictional adult actor; natural human motion, blinking, realistic expression and audible dialogue. "+action.strip()+" The actor says, <S>"+dialogue.strip()+"<E>.<AUDCAP>Natural clear human speech, cinematic scene ambience.<ENDAUDCAP>"
    jid=str(uuid.uuid4());now=time.time()
    with LOCK:
        ATTEMPTS[:]=[t for t in ATTEMPTS if now-t<86400]
        if len(ATTEMPTS)>=3:raise Error(429,"Free founder pilot limit reached for this server")
        if any(j["status"] in ("queued","running") for j in JOBS.values()):raise Error(429,"A clip is already being generated")
        for old in list(JOBS):
            if now-JOBS[old]["created"]>86400:del JOBS[old]
        ATTEMPTS.append(now)
        JOBS[jid]={"status":"queued","created":now}
    threading.Thread(target=worker,args=(jid,img,prompt),daemon=True).start()
    return {"receipt":sign(uid,jid),"status":"queued"}
def job(uid,receipt):
    jid=verify(uid,receipt)
    with LOCK:
        j=JOBS.get(jid)
        if not j:raise Error(404,"Clip expired or server restarted. Start a new clip.")
        result={k:v for k,v in j.items() if k!="created"}
    return result
