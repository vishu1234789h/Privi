"""Founder-only hosted moving-video inference, with no local GPU dependency.
A fixed fictional reference and short prompt are sent to the documented fal Ovi API.
No automatic paid retry. Receipts are bound to the authenticated user.
"""
import base64,hashlib,hmac,json,os,re,threading,time
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
MODEL="fal-ai/ovi/image-to-video"
QUEUE="https://queue.fal.run/"
KEY=os.environ.get("FAL_KEY","")
ENABLED=os.environ.get("PRIVI_CLOUD_CLIP_ENABLED","0")=="1"
OWNER_KEY=os.environ.get("PRIVI_OWNER_TOKEN","")
UUID=re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
LOCK=threading.Lock()
# Deliberate per-process pilot limit; the real spending ceiling is a dedicated
# prepaid provider account without automatic top-up. Never claim this is durable.
SUBMITTED=0
class Error(Exception):
    def __init__(self,status,message):super().__init__(message);self.status=status
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=build_opener(NoRedirect())
def available():
    return ENABLED and bool(KEY) and len(OWNER_KEY)>=24
def call(path,method="GET",data=None):
    req=Request(QUEUE+path,headers={"Authorization":"Key "+KEY,"Content-Type":"application/json","Accept":"application/json"},data=json.dumps(data).encode() if data is not None else None,method=method)
    try:
        with OPENER.open(req,timeout=15) as r:
            raw=r.read(1024*1024+1)
            if len(raw)>1024*1024:raise Error(502,"Invalid inference response")
            result=json.loads(raw)
            if not isinstance(result,dict):raise Error(502,"Invalid inference response")
            return result
    except HTTPError as e:
        if e.code in (401,403):raise Error(503,"Inference account authorization or credits unavailable")
        if e.code==429:raise Error(429,"Inference provider is busy")
        raise Error(502,"Inference request was not completed")
    except (OSError,ValueError):raise Error(503,"Inference provider unavailable; do not automatically resubmit")
def sign(uid,jid):
    expiry=str(int(time.time())+7*86400);payload=uid+"."+jid+"."+expiry
    mac=hmac.new(OWNER_KEY.encode(),("cloud-clip-v1:"+payload).encode(),hashlib.sha256).hexdigest()
    return jid+"."+expiry+"."+mac
def verify(uid,receipt):
    if not isinstance(receipt,str) or len(receipt)>130:raise Error(400,"Invalid movie receipt")
    try:jid,exp,mac=receipt.split(".")
    except ValueError:raise Error(400,"Invalid movie receipt")
    if not UUID.fullmatch(jid) or not exp.isdigit() or int(exp)<=time.time():raise Error(400,"Expired or invalid movie receipt")
    expected=hmac.new(OWNER_KEY.encode(),("cloud-clip-v1:"+uid+"."+jid+"."+exp).encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,mac):raise Error(403,"Movie receipt is not authorized")
    return jid
def submit(uid,body,root):
    global SUBMITTED
    if not available():raise Error(503,"Cloud inference is not enabled")
    if body.get("accept_cost") is not True:raise Error(400,"Approve the inference charge before generating")
    index=body.get("reference")
    if type(index) is not int or not 1<=index<=8:raise Error(400,"Choose a fictional HD reference")
    action=body.get("action","");dialogue=body.get("dialogue","")
    if not isinstance(action,str) or not 1<=len(action.strip())<=500 or not isinstance(dialogue,str) or not 1<=len(dialogue.strip())<=100:raise Error(400,"Provide a short action and dialogue")
    # Prevent the user from injecting control tags into the model's speech format.
    if any(x in action+dialogue for x in "<>"):raise Error(400,"Remove angle brackets from the prompt")
    path=root/("cast-hd-%d.png"%index)
    img=path.read_bytes()
    if not 0<len(img)<=4*1024*1024:raise Error(503,"Reference unavailable")
    prompt="Live-action cinematic shot. One fictional adult actor; natural human motion, blinking, realistic expression and audible dialogue. "+action.strip()+" The actor says, <S>"+dialogue.strip()+"<E>.<AUDCAP>Natural clear human speech, cinematic scene ambience.<ENDAUDCAP>"
    with LOCK:
        if SUBMITTED>=1:raise Error(429,"This server's single-request founder trial has been used")
        SUBMITTED+=1
    # No retry even if the response is lost: the provider may have accepted it.
    result=call(MODEL,"POST",{"prompt":prompt,"image_url":"data:image/png;base64,"+base64.b64encode(img).decode()})
    jid=result.get("request_id","")
    if not isinstance(jid,str) or not UUID.fullmatch(jid):raise Error(502,"Provider did not return a valid receipt")
    return {"receipt":sign(uid,jid),"status":"queued"}
def media_url(value):
    if not isinstance(value,str) or len(value)>4096:raise Error(502,"Provider did not return valid video")
    parsed=urlsplit(value);host=parsed.hostname or ""
    if parsed.scheme!="https" or parsed.username or parsed.password or parsed.port not in (None,443) or parsed.fragment:raise Error(502,"Invalid video URL")
    if not (host.endswith(".fal.media") or (host=="storage.googleapis.com" and parsed.path.startswith("/falserverless/"))):raise Error(502,"Invalid video host")
    return value
def job(uid,receipt):
    if not available():raise Error(503,"Cloud inference is not enabled")
    jid=verify(uid,receipt);prefix="fal-ai/ovi/requests/"+jid
    status=call(prefix+"/status").get("status")
    if status=="IN_QUEUE":return {"status":"queued"}
    if status=="IN_PROGRESS":return {"status":"running"}
    if status=="COMPLETED":
        result=call(prefix);video=result.get("video")
        if not isinstance(video,dict):raise Error(502,"No moving video returned")
        return {"status":"completed","url":media_url(video.get("url"))}
    raise Error(502,"Video generation did not complete")
